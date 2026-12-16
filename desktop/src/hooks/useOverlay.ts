/**
 * Overlay Hook for Skydive-style spotlight, tooltip, approval bar, and takeover indicator.
 */

import { useState, useCallback, useEffect, useRef } from 'react';
import { AgentId } from '../registry/semanticIds';

export interface Spotlight {
  id: string;
  agentId: AgentId;
  bounds: { x: number; y: number; w: number; h: number };
  style: 'circle' | 'box' | 'arrow';
  stepTitle: string;
  instruction: string;
  tooltipPosition: 'top' | 'bottom' | 'left' | 'right';
}

export interface ApprovalRequestState {
  actionSummary: string;
  targetBounds?: { x: number; y: number; w: number; h: number };
  riskLevel: 'low' | 'medium' | 'high';
  onApprove: () => void;
  onCancel: () => void;
  onGuide: () => void;
}

export interface TakeoverEventState {
  reason: 'double_esc' | 'mouse_move';
  timestamp: number;
}

export function useOverlay() {
  const [spotlights, setSpotlights] = useState<Spotlight[]>([]);
  const [approvalRequest, setApprovalRequest] = useState<ApprovalRequestState | null>(null);
  const [takeoverEvent, setTakeoverEvent] = useState<TakeoverEventState | null>(null);
  const [isVisible, setIsVisible] = useState(true);

  const spotlightTimeouts = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());
  const takeoverTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);

  const removeSpotlight = useCallback((id: string) => {
    setSpotlights((prev) => prev.filter((s) => s.id !== id));
    const timeout = spotlightTimeouts.current.get(id);
    if (timeout) {
      clearTimeout(timeout);
      spotlightTimeouts.current.delete(id);
    }
  }, []);

  const showSpotlight = useCallback((
    agentId: AgentId,
    stepTitle: string,
    instruction: string,
    style: 'circle' | 'box' | 'arrow' = 'circle',
    duration: number = 6000
  ) => {
    const element = document.querySelector(`[data-agent-id="${agentId}"]`);
    if (!element) {
      console.warn(`Element with data-agent-id="${agentId}" not found`);
      return undefined;
    }

    element.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    const rect = element.getBoundingClientRect();
    const id = `spotlight-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

    const spotlight: Spotlight = {
      id,
      agentId,
      bounds: { x: rect.left, y: rect.top, w: rect.width, h: rect.height },
      style,
      stepTitle,
      instruction,
      tooltipPosition: getTooltipPosition(rect),
    };

    setSpotlights([spotlight]);

    if (duration > 0) {
      const timeout = setTimeout(() => {
        removeSpotlight(id);
      }, duration);
      spotlightTimeouts.current.set(id, timeout);
    }

    return id;
  }, [removeSpotlight]);

  const clearAllSpotlights = useCallback(() => {
    spotlightTimeouts.current.forEach((timeout) => clearTimeout(timeout));
    spotlightTimeouts.current.clear();
    setSpotlights([]);
  }, []);

  const showApproval = useCallback((
    actionSummary: string,
    targetBounds: { x: number; y: number; w: number; h: number } | undefined,
    riskLevel: 'low' | 'medium' | 'high',
    onApprove: () => void,
    onCancel: () => void,
    onGuide: () => void
  ) => {
    setApprovalRequest({
      actionSummary,
      targetBounds,
      riskLevel,
      onApprove,
      onCancel,
      onGuide,
    });
    window.dukaanAPI?.setOverlayInteractive?.(true);
  }, []);

  const hideApproval = useCallback(() => {
    setApprovalRequest(null);
    window.dukaanAPI?.setOverlayInteractive?.(false);
  }, []);

  const handleApprove = useCallback(() => {
    approvalRequest?.onApprove();
    hideApproval();
  }, [approvalRequest, hideApproval]);

  const handleCancel = useCallback(() => {
    approvalRequest?.onCancel();
    hideApproval();
  }, [approvalRequest, hideApproval]);

  const handleGuide = useCallback(() => {
    approvalRequest?.onGuide();
    hideApproval();
  }, [approvalRequest, hideApproval]);

  const showTakeover = useCallback((reason: 'double_esc' | 'mouse_move') => {
    clearAllSpotlights();
    hideApproval();
    setTakeoverEvent({ reason, timestamp: Date.now() });

    if (takeoverTimeout.current) {
      clearTimeout(takeoverTimeout.current);
    }
    takeoverTimeout.current = setTimeout(() => {
      setTakeoverEvent(null);
    }, 3500);
  }, [clearAllSpotlights, hideApproval]);

  const toggleOverlay = useCallback(() => {
    setIsVisible((prev) => !prev);
  }, []);

  useEffect(() => {
    return () => {
      spotlightTimeouts.current.forEach((timeout) => clearTimeout(timeout));
      if (takeoverTimeout.current) clearTimeout(takeoverTimeout.current);
    };
  }, []);

  return {
    spotlights,
    showSpotlight,
    removeSpotlight,
    clearAllSpotlights,
    approvalRequest,
    showApproval,
    hideApproval,
    handleApprove,
    handleCancel,
    handleGuide,
    takeoverEvent,
    showTakeover,
    isVisible,
    toggleOverlay,
  };
}

function getTooltipPosition(rect: DOMRect): 'top' | 'bottom' | 'left' | 'right' {
  const spaceTop = rect.top;
  const spaceBottom = window.innerHeight - rect.bottom;
  const spaceLeft = rect.left;
  const spaceRight = window.innerWidth - rect.right;
  const maxSpace = Math.max(spaceTop, spaceBottom, spaceLeft, spaceRight);

  if (maxSpace === spaceTop) return 'top';
  if (maxSpace === spaceBottom) return 'bottom';
  if (maxSpace === spaceLeft) return 'left';
  return 'right';
}
