import { useEffect, useRef } from 'react';
import { useAsistent, WS_BASE } from '../../hooks/useApi';
import type { useOverlay } from '../../hooks/useOverlay';
import { type AgentId, isValidAgentId } from '../../registry/semanticIds';

interface Handlers {
  onTakeover?: () => void;
  onWake?: () => void;
  onSwitchToGuide?: () => void;
}

/** Spotlights, approvals, takeover and wake word sent by the backend or the desktop shell. */
export function useOverlayEvents(overlay: ReturnType<typeof useOverlay>, { onTakeover, onWake, onSwitchToGuide }: Handlers = {}) {
  const { approvalResponse } = useAsistent();

  const handle = (payload: { type: string; [key: string]: unknown }) => {
    if (payload.type === 'takeover') {
      onTakeover?.();
      overlay.showTakeover(payload.reason === 'mouse_move' ? 'mouse_move' : 'double_esc');
    } else if (payload.type === 'show_spotlight') {
      const targetId = String(payload.target_agent_id || 'nl-query-input');
      const safeId: AgentId = isValidAgentId(targetId) ? targetId : 'nl-query-input';
      overlay.showSpotlight(
        safeId,
        String(payload.step_title || 'Guide'),
        String(payload.instruction || ''),
        (payload.highlight_style as 'circle' | 'box' | 'arrow') || 'circle'
      );
    } else if (payload.type === 'clear_spotlights') {
      overlay.clearAllSpotlights();
    } else if (payload.type === 'show_approval') {
      overlay.showApproval(
        String(payload.action_summary || 'Confirm action'),
        payload.target_bounds as { x: number; y: number; w: number; h: number } | undefined,
        (payload.risk_level as 'low' | 'medium' | 'high') || 'medium',
        () => void approvalResponse('approved'),
        () => void approvalResponse('cancelled'),
        () => {
          void approvalResponse('switch_to_guide');
          onSwitchToGuide?.();
        }
      );
    } else if (payload.type === 'hide_approval') {
      overlay.hideApproval();
    } else if (payload.type === 'wake_triggered') {
      onWake?.();
    }
  };
  const latest = useRef(handle);
  latest.current = handle;

  useEffect(() => {
    const stopIpc = window.dukaanAPI?.onOverlayEvent?.((payload) => latest.current(payload));
    let ws: WebSocket | undefined;
    try {
      ws = new WebSocket(WS_BASE);
      ws.onmessage = (ev) => {
        try {
          latest.current(JSON.parse(ev.data));
        } catch {
          // Ignore malformed frame
        }
      };
    } catch {
      // WebSocket optional when offline/dev
    }
    return () => {
      stopIpc?.();
      ws?.close();
    };
  }, []);
}
