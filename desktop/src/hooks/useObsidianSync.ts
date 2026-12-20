import { useCallback, useEffect, useState } from 'react';
import type { SyncAction, SyncStatus } from '../../electron/obsidian';

// Mounted at shop level so sync continues when the owner leaves Settings.
export function useObsidianSync(ownerOnline: boolean) {
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const sync = ownerOnline ? window.dukaanAPI?.obsidianSync : undefined;
  const run = useCallback(async (action: SyncAction, automatic = false) => {
    if (!sync) return;
    if (!automatic) setBusy(true);
    try {
      const next = await sync(action);
      if (next) setStatus(next);
    } catch {
      setStatus((prev) => ({ folder: prev?.folder ?? null, error: 'unavailable' }));
    } finally {
      if (!automatic) setBusy(false);
    }
  }, [sync]);

  useEffect(() => {
    if (sync) void run('sync', true);
    else setStatus(null);
  }, [run, sync]);

  const enabled = Boolean(status?.folder || status?.error);
  useEffect(() => {
    if (!sync || !enabled) return;
    let debounce: number | undefined;
    const refresh = () => void run('sync', true);
    const changed = () => {
      window.clearTimeout(debounce);
      debounce = window.setTimeout(refresh, 500);
    };
    const interval = window.setInterval(refresh, 30_000);
    window.addEventListener('dukaan:ledger-changed', changed);
    return () => {
      window.clearTimeout(debounce);
      window.clearInterval(interval);
      window.removeEventListener('dukaan:ledger-changed', changed);
    };
  }, [enabled, run, sync]);
  return { status, busy, run, available: Boolean(sync) };
}
