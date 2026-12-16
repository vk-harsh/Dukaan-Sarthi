/**
 * Electron Main Process for Dukaan Sarthi + Asistent.
 * Creates:
 *   1) Main BI & Asistent Workspace Window
 *   2) Transparent Click-Through Skydive Overlay Window
 *   3) Embedded Python FastAPI Backend Child Process (packaged & dev)
 *   4) Global Esc-Esc & >6px Mouse-Move Kill Switch
 */

import { app, BrowserWindow, dialog, ipcMain, screen, session } from 'electron';
import { ChildProcess, spawn } from 'child_process';
import fs from 'fs';
import http from 'http';
import path from 'path';
import { InputTakeoverWatcher, TakeoverReason } from './input-hooks';

const BACKEND_PORT = Number(process.env.DUKAAN_BACKEND_PORT || 8000);
const isDev = !app.isPackaged;

let mainWindow: BrowserWindow | null = null;
let overlayWindow: BrowserWindow | null = null;
let backendProcess: ChildProcess | null = null;
let takeoverWatcher: InputTakeoverWatcher | null = null;

function isBackendHealthy(): Promise<boolean> {
  return new Promise((resolve) => {
    const req = http.get(`http://127.0.0.1:${BACKEND_PORT}/health`, (res) => {
      resolve(res.statusCode === 200);
    });
    req.on('error', () => resolve(false));
    req.setTimeout(1000, () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function startEmbeddedBackend(): Promise<void> {
  if (await isBackendHealthy()) {
    return;
  }

  const dataDir = path.join(app.getPath('userData'), 'dukaan-data');
  fs.mkdirSync(dataDir, { recursive: true });

  const env = {
    ...process.env,
    DUKAAN_BACKEND_PORT: String(BACKEND_PORT),
    DUKAAN_DATA_DIR: dataDir,
  };

  if (app.isPackaged) {
    const exePath = path.join(process.resourcesPath, 'backend', 'dukaan-backend.exe');
    if (fs.existsSync(exePath)) {
      backendProcess = spawn(exePath, [], { env, windowsHide: true, stdio: 'ignore' });
    }
    return;
  }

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
  }
}

function getAppUrl(query: string = ''): string {
  const devUrl = process.env.VITE_DEV_SERVER_URL || 'http://127.0.0.1:5173';
  if (isDev && process.env.DUKAAN_USE_DIST !== '1') {
    return query ? `${devUrl}?${query}` : devUrl;
  }
  return path.join(__dirname, '..', 'dist', 'index.html');
}

function createMainWindow(): void {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1080,
    minHeight: 720,
    title: 'Dukaan Sarthi + Asistent',
    backgroundColor: '#09090b',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  const target = getAppUrl();
  if (target.startsWith('http')) {
    mainWindow.loadURL(target);
  } else {
    mainWindow.loadFile(target);
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
    if (overlayWindow && !overlayWindow.isDestroyed()) {
      overlayWindow.close();
    }
  });
}

function createOverlayWindow(): void {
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

  // Click-through by default so Skydive overlay never blocks normal desktop interaction
  overlayWindow.setIgnoreMouseEvents(true, { forward: true });

  const target = getAppUrl('overlay=1');
  if (target.startsWith('http')) {
    overlayWindow.loadURL(target);
  } else {
    overlayWindow.loadFile(target, { query: { overlay: '1' } });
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
  });
  req.on('error', () => {});
  req.end();
}

function registerIPC(): void {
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
  });
}

app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_webContents, permission, callback) => {
    callback(permission === 'media' || permission === 'mediaKeySystem');
  });

  await startEmbeddedBackend();
  registerIPC();
  createMainWindow();
  createOverlayWindow();

  takeoverWatcher = new InputTakeoverWatcher(broadcastTakeover);
  takeoverWatcher.start();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
      createOverlayWindow();
    }
  });
});

app.on('will-quit', () => {
  takeoverWatcher?.stop();
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
