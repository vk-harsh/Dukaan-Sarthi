/**
 * Safe IPC Bridge exposed via contextBridge to renderer windows.
 */

import { contextBridge, ipcRenderer } from 'electron';
import type { SyncAction } from './obsidian';

contextBridge.exposeInMainWorld('dukaanAPI', {
  isElectron: true,
  obsidianSync: (action: SyncAction) =>
    ipcRenderer.invoke('obsidian:sync', action, window.sessionStorage.getItem('dukaan_session_id') || ''),
  exportDailyNote: (summary: unknown) => ipcRenderer.invoke('obsidian:daily', summary),
  openFileDialog: (): Promise<string | null> => ipcRenderer.invoke('dialog:open-file'),
  setOverlayInteractive: (interactive: boolean): void => {
    ipcRenderer.send('overlay:set-interactive', interactive);
  },
  showExternalSpotlight: (payload: {
    bounds: { x: number; y: number; w: number; h: number };
    stepTitle: string;
    instruction: string;
    style?: 'circle' | 'box' | 'arrow';
  }): void => {
    ipcRenderer.send('overlay:show-spotlight', payload);
  },
  clearExternalSpotlights: (): void => {
    ipcRenderer.send('overlay:clear-spotlights');
  },
  setAutomating: (active: boolean): void => {
    ipcRenderer.send('safety:set-automating', active);
  },
  onOverlayEvent: (callback: (event: { type: string; [key: string]: unknown }) => void): (() => void) => {
    const handler = (_event: Electron.IpcRendererEvent, data: { type: string; [key: string]: unknown }) => {
      callback(data);
    };
    ipcRenderer.on('overlay:event', handler);
    return () => {
      ipcRenderer.removeListener('overlay:event', handler);
    };
  },
  getBackendStatus: (): Promise<{ running: boolean; port: number }> => {
    return ipcRenderer.invoke('backend:status');
  },
  getLaunchToken: (): string => {
    return ipcRenderer.sendSync('auth:launch-token-sync') || '';
  },
  openExternalSafe: (url: string): Promise<boolean> => {
    return ipcRenderer.invoke('app:open-external', url);
  },
  getAiKey: (): Promise<string> => {
    return ipcRenderer.invoke('ai:get-key');
  },
  setAiKey: (apiKey: string): Promise<{ saved: boolean; encrypted: boolean }> => {
    return ipcRenderer.invoke('ai:set-key', apiKey);
  },
});
