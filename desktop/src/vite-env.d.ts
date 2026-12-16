/// <reference types="vite/client" />

export interface DukaanElectronAPI {
  isElectron: boolean;
  openFileDialog: () => Promise<string | null>;
  setOverlayInteractive: (interactive: boolean) => void;
  showExternalSpotlight: (payload: {
    bounds: { x: number; y: number; w: number; h: number };
    stepTitle: string;
    instruction: string;
    style?: 'circle' | 'box' | 'arrow';
  }) => void;
  clearExternalSpotlights: () => void;
  setAutomating: (active: boolean) => void;
  onOverlayEvent: (callback: (event: { type: string; [key: string]: unknown }) => void) => () => void;
  getBackendStatus: () => Promise<{ running: boolean; port: number }>;
}

declare global {
  interface Window {
    dukaanAPI?: DukaanElectronAPI;
  }
}
