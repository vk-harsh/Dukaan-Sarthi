/**
 * Electron Main Process for Dukaan Sarthi + Asistent.
 * Creates:
 *   1) Main BI & Asistent Workspace Window
 *   2) Transparent Click-Through Skydive Overlay Window (only while automating other programs)
 *   3) Embedded Python FastAPI Backend Child Process (packaged & dev)
 *   4) Global Esc-Esc & >6px Mouse-Move Kill Switch
 */

import { app, BrowserWindow, dialog, ipcMain, safeStorage, screen, session, shell } from 'electron';
import { ChildProcess, spawn } from 'child_process';
import crypto from 'crypto';
import fs from 'fs';
import { NoteConflict, saveSyncFolder, syncDailyNote, syncFolder, writeDailyNote, type SyncAction, type SyncStatus } from './obsidian';
import http from 'http';
import net from 'net';
import path from 'path';
import { InputTakeoverWatcher, TakeoverReason } from './input-hooks';

let BACKEND_PORT = Number(process.env.DUKAAN_BACKEND_PORT || 8000);
const LAUNCH_TOKEN = process.env.DUKAAN_LAUNCH_TOKEN || crypto.randomBytes(32).toString('hex');
process.env.DUKAAN_LAUNCH_TOKEN = LAUNCH_TOKEN;
const isDev = !app.isPackaged;
let isQuitting = false;
let crashRestarts = 0;
const STABLE_AFTER_MS = 60_000;

/** Tests set DUKAAN_DATA_DIR so they never touch a real shop. */
const shopDataDir = (): string => process.env.DUKAAN_DATA_DIR || path.join(app.getPath('appData'), 'DukaanSarthi');

function findFreePort(preferred: number): Promise<number> {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', () => {
      const s2 = net.createServer();
      s2.unref();
      s2.listen(0, '127.0.0.1', () => {
        const addr = s2.address();
        const port = typeof addr === 'object' && addr ? addr.port : preferred;
        s2.close(() => resolve(port));
      });
    });
    srv.listen(preferred, '127.0.0.1', () => {
      srv.close(() => resolve(preferred));
    });
  });
}

let mainWindow: BrowserWindow | null = null;
let overlayWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;
let takeoverWatcher: InputTakeoverWatcher | null = null;

function isBackendHealthy(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(
      {
        hostname: '127.0.0.1',
        port: BACKEND_PORT,
        path: '/health',
        headers: { 'X-Dukaan-Token': LAUNCH_TOKEN },
      },
      (res) => {
        resolve(res.statusCode === 200);
      }
    );
    req.on('error', () => resolve(false));
    req.setTimeout(1000, () => {
      req.destroy();
      resolve(false);
    });
  });
}

/** Fixes the port before any window opens. Returns false when a backend of ours already answers there. */
async function chooseBackendPort(): Promise<boolean> {
  const free = await findFreePort(BACKEND_PORT);
  if (free !== BACKEND_PORT && (await isBackendHealthy())) return false;
  BACKEND_PORT = free;
  return true;
}

/** Does not wait for the backend: the window is already open and keeps asking until it answers. */
function startEmbeddedBackend(): void {
  const dataDir = shopDataDir();
  fs.mkdirSync(dataDir, { recursive: true });

  const env = {
    ...process.env,
    DUKAAN_BACKEND_PORT: String(BACKEND_PORT),
    DUKAAN_DATA_DIR: dataDir,
    DUKAAN_LAUNCH_TOKEN: LAUNCH_TOKEN,
  };

  const attachCrashHandler = (proc: ChildProcess) => {
    const startedAt = Date.now();
    proc.on('error', (err) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        dialog.showErrorBox('Dukaan Sarthi', `App ka engine shuru nahi hua. App dobara install karein.\n\n${err.message}`);
      }
    });
    proc.on('exit', (code) => {
      if (Date.now() - startedAt > STABLE_AFTER_MS) crashRestarts = 0;
      if (!isQuitting && code !== 0 && crashRestarts < 2) {
        crashRestarts += 1;
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('backend:crashed', { code, restarting: true, attempt: crashRestarts });
        }
        startEmbeddedBackend();
      }
    });
  };

  if (app.isPackaged) {
    const exePath = path.join(process.resourcesPath, 'backend', 'dukaan-backend.exe');
    if (fs.existsSync(exePath)) {
      backendProcess = spawn(exePath, [], { env, windowsHide: true, stdio: 'ignore' });
      attachCrashHandler(backendProcess);
    }
  } else {
    const repoRoot = path.resolve(__dirname, '..', '..');
    const venvPython = path.join(repoRoot, 'backend', '.venv', 'Scripts', 'python.exe');
    const pythonBin = fs.existsSync(venvPython) ? venvPython : 'python';
    const mainPy = path.join(repoRoot, 'backend', 'main.py');
    if (fs.existsSync(mainPy)) {
      backendProcess = spawn(pythonBin, [mainPy], {
        cwd: path.join(repoRoot, 'backend'),
        env,
        windowsHide: true,
        stdio: 'ignore',
      });
      attachCrashHandler(backendProcess);
    }
  }
}

function getAppUrl(query: string = ''): string {
  const devUrl = process.env.VITE_DEV_SERVER_URL || 'http://127.0.0.1:5173';
  if (isDev && process.env.DUKAAN_USE_DIST !== '1') {
    return query ? `${devUrl}?${query}` : devUrl;
  }
  return path.join(__dirname, '..', 'dist', 'index.html');
}

function hardenWebContents(win: BrowserWindow): void {
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (event, navigationUrl) => {
    try {
      const u = new URL(navigationUrl);
      const isLocalDev = isDev && (u.hostname === '127.0.0.1' || u.hostname === 'localhost');
      const isLocalFile = u.protocol === 'file:';
      if (!isLocalDev && !isLocalFile) {
        event.preventDefault();
      }
    } catch {
      event.preventDefault();
    }
  });
}

function createMainWindow(): void {
  // Old shop computers have 1024x768 or 1366x768 screens, less the taskbar.
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  mainWindow = new BrowserWindow({
    width: Math.min(1440, width),
    height: Math.min(920, height),
    minWidth: Math.min(1000, width),
    minHeight: Math.min(640, height),
    title: 'Dukaan Sarthi + Assistant',
    backgroundColor: '#fafafa',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  if (width <= 1440) mainWindow.maximize();
  hardenWebContents(mainWindow);

  const apiParam = `api_base=${encodeURIComponent(`http://127.0.0.1:${BACKEND_PORT}`)}`;
  const target = getAppUrl(apiParam);
  if (target.startsWith('http')) {
    mainWindow.loadURL(target);
  } else {
    mainWindow.loadFile(target, { query: { api_base: `http://127.0.0.1:${BACKEND_PORT}` } });
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.close();
    }
  });
}

/** A second copy of the app over the whole screen costs a weak PC a lot of memory, so it exists only while needed. */
function createOverlayWindow(): void {
  if (overlayWindow && !overlayWindow.isDestroyed()) return;
  const primary = screen.getPrimaryDisplay();
  const { x, y, width, height } = primary.workArea;

  overlayWindow = new BrowserWindow({
    x,
    y,
    width,
    height,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    focusable: false,
    hasShadow: false,
    resizable: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  hardenWebContents(overlayWindow);

  // Click-through by default so Skydive overlay never blocks normal desktop interaction
  overlayWindow.setIgnoreMouseEvents(true, { forward: true });

  const apiBase = `http://127.0.0.1:${BACKEND_PORT}`;
  const target = getAppUrl(`overlay=1&api_base=${encodeURIComponent(apiBase)}`);
  if (target.startsWith('http')) {
    overlayWindow.loadURL(target);
  } else {
    overlayWindow.loadFile(target, { query: { overlay: '1', api_base: apiBase } });
  }

  overlayWindow.on('closed', () => {
    overlayWindow = null;
  });
}

function broadcastTakeover(reason: TakeoverReason): void {
  const payload = { type: 'takeover', reason, timestamp: Date.now() };
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('overlay:event', payload);
  }
  if (overlayWindow && !overlayWindow.isDestroyed()) {
    overlayWindow.webContents.send('overlay:event', payload);
    overlayWindow.setIgnoreMouseEvents(true, { forward: true });
  }
  // Notify FastAPI backend asynchronously
  const req = http.request({
    hostname: '127.0.0.1',
    port: BACKEND_PORT,
    path: `/api/asistent/takeover/trigger?reason=${encodeURIComponent(reason)}`,
    method: 'POST',
    headers: { 'X-Dukaan-Token': LAUNCH_TOKEN },
  });
  req.on('error', () => {});
  req.end();
}

async function runSync(action: SyncAction, sessionId: string): Promise<SyncStatus | null> {
  const settings = path.join(shopDataDir(), 'obsidian-sync.json');
  let folder: string | null = null;
  if (action === 'sync') {
    folder = await syncFolder(settings);
    if (!folder) return { folder: null };
  }
  let chosen: string | undefined;
  if (action === 'enable' && mainWindow) {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Enable automatic daily reports in this Obsidian folder',
      properties: ['openDirectory', 'createDirectory'],
    });
    if (result.canceled || !result.filePaths.length) return null;
    chosen = result.filePaths[0];
  }
  // Only the backend can authorize the current owner. Never persist a session or accept a path from the renderer.
  const res = await fetch(`http://127.0.0.1:${BACKEND_PORT}/api/obsidian/daily`, {
    headers: { 'X-Dukaan-Token': LAUNCH_TOKEN, 'X-Dukaan-Session': sessionId },
    signal: AbortSignal.timeout(10000), redirect: 'error',
  });
  if (!res.ok) throw new Error('Owner session required');
  if (action === 'disable') {
    await saveSyncFolder(settings, null);
    return { folder: null };
  }
  if (chosen) {
    await saveSyncFolder(settings, chosen);
    folder = chosen;
  }
  if (!folder) throw new Error('No vault configured');
  try {
    await syncDailyNote(folder, await res.json());
    return { folder, checked: Date.now() };
  } catch (error) {
    return { folder, error: error instanceof NoteConflict ? 'conflict' : 'unavailable' };
  }
}

function registerIPC(): void {
  // Serialize periodic checks, transaction refreshes and folder changes.
  let pending = Promise.resolve();
  ipcMain.handle('obsidian:sync', (event, action: SyncAction, sessionId: string) => {
    if (!mainWindow || event.sender !== mainWindow.webContents || !['enable', 'disable', 'sync'].includes(action)) {
      throw new Error('Invalid sync request');
    }
    const task = pending.then(() => runSync(action, sessionId));
    pending = task.then(() => undefined, () => undefined);
    return task;
  });

  ipcMain.handle('obsidian:daily', async (event, summary) => {
    if (!mainWindow || event.sender !== mainWindow.webContents) throw new Error('Main window required');
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Select an Obsidian vault or notes folder',
      properties: ['openDirectory', 'createDirectory'],
    });
    if (result.canceled || !result.filePaths.length) return null;
    return writeDailyNote(result.filePaths[0], summary);
  });

  ipcMain.handle('dialog:open-file', async () => {
    if (!mainWindow) return null;
    const res = await dialog.showOpenDialog(mainWindow, {
      title: 'Select Business Data File',
      properties: ['openFile'],
      filters: [{ name: 'Spreadsheets', extensions: ['csv', 'xlsx', 'xls'] }],
    });
    return res.canceled || res.filePaths.length === 0 ? null : res.filePaths[0];
  });

  ipcMain.handle('backend:status', async () => {
    return { running: await isBackendHealthy(), port: BACKEND_PORT };
  });

  ipcMain.on('auth:launch-token-sync', (event) => {
    event.returnValue = LAUNCH_TOKEN;
  });

  ipcMain.handle('app:open-external', async (_event, url: string) => {
    // B3: restrict openExternal strictly to https://wa.me/ links triggered on user click
    if (typeof url === 'string' && /^https:\/\/wa\.me\//i.test(url.trim())) {
      await shell.openExternal(url.trim());
      return true;
    }
    return false;
  });

  ipcMain.handle('ai:get-key', async () => {
    try {
      const keyFile = path.join(shopDataDir(), 'gemini_key.enc');
      if (!fs.existsSync(keyFile) || !safeStorage.isEncryptionAvailable()) {
        return '';
      }
      const enc = fs.readFileSync(keyFile);
      return safeStorage.decryptString(enc);
    } catch {
      return '';
    }
  });

  ipcMain.handle('ai:set-key', async (_event, apiKey: string) => {
    const dataDir = shopDataDir();
    fs.mkdirSync(dataDir, { recursive: true });
    const keyFile = path.join(dataDir, 'gemini_key.enc');
    const cleaned = typeof apiKey === 'string' ? apiKey.trim() : '';
    if (!cleaned) {
      if (fs.existsSync(keyFile)) fs.unlinkSync(keyFile);
      return { saved: true, encrypted: true };
    }
    if (!safeStorage.isEncryptionAvailable()) {
      return { saved: false, encrypted: false };
    }
    const enc = safeStorage.encryptString(cleaned);
    fs.writeFileSync(keyFile, enc);
    return { saved: true, encrypted: true };
  });

  ipcMain.on('overlay:set-interactive', (_event, interactive: boolean) => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.setIgnoreMouseEvents(!interactive, { forward: true });
    }
  });

  ipcMain.on('overlay:show-spotlight', (_event, payload) => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.webContents.send('overlay:event', { type: 'show_spotlight', ...payload });
    }
  });

  ipcMain.on('overlay:clear-spotlights', () => {
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.webContents.send('overlay:event', { type: 'clear_spotlights' });
    }
  });

  ipcMain.on('safety:set-automating', (_event, active: boolean) => {
    takeoverWatcher?.setAutomating(Boolean(active));
    if (active) createOverlayWindow();
    else overlayWindow?.close();
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
}

app.whenReady().then(async () => {
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    const csp = isDev
      ? "default-src 'self' http://127.0.0.1:* http://localhost:* ws://127.0.0.1:* ws://localhost:*; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; object-src 'none'; base-uri 'self'"
      : "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' http://127.0.0.1:* ws://127.0.0.1:* http://localhost:* ws://localhost:*; object-src 'none'; base-uri 'self'";
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        'Content-Security-Policy': [csp],
      },
    });
  });

  session.defaultSession.setPermissionRequestHandler((_webContents, permission, callback) => {
    callback(permission === 'media' || permission === 'mediaKeySystem');
  });

  takeoverWatcher = new InputTakeoverWatcher(broadcastTakeover);
  const needsBackend = await chooseBackendPort();
  if (needsBackend) startEmbeddedBackend();
  registerIPC();
  createMainWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on('will-quit', () => {
  isQuitting = true;
  takeoverWatcher?.setAutomating(false);
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
