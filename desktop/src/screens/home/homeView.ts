/** Display-only view preference and pure formatting helpers for Home. Never stores shop data or permissions. */

export type HomeViewMode = 'simple' | 'pro';

export const HOME_VIEW_STORAGE_KEY = 'dukaan_home_view_v1';

export function readHomeViewMode(): HomeViewMode {
  try {
    return window.localStorage.getItem(HOME_VIEW_STORAGE_KEY) === 'pro' ? 'pro' : 'simple';
  } catch {
    return 'simple';
  }
}

export function writeHomeViewMode(mode: HomeViewMode): void {
  try {
    window.localStorage.setItem(HOME_VIEW_STORAGE_KEY, mode === 'pro' ? 'pro' : 'simple');
  } catch {
    // storage can be blocked
  }
}
