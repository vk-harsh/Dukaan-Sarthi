/**
 * Global OS Input Hooks for Human Takeover Kill Switch (Electron main process).
 * Triggers immediately on:
 *   1) Double-Esc within 500ms
 *   2) Physical mouse movement > 6px while automation is armed
 *
 * A global shortcut takes the key away from every program on the computer, including this app's own dialogs.
 * So Escape is taken only while automation is armed.
 */

import { globalShortcut, screen } from 'electron';

export type TakeoverReason = 'double_esc' | 'mouse_move';

export class InputTakeoverWatcher {
  private isAutomating = false;
  private lastEscAt = 0;
  private anchorPoint: { x: number; y: number } = { x: 0, y: 0 };
  private pollTimer: NodeJS.Timeout | null = null;
  private shortcutRegistered = false;
  private readonly doubleEscWindowMs = 500;
  private readonly mouseMoveThresholdPx = 6;
  private readonly onTakeover: (reason: TakeoverReason) => void;

  constructor(onTakeover: (reason: TakeoverReason) => void) {
    this.onTakeover = onTakeover;
  }

  private holdEscape(): void {
    if (!this.shortcutRegistered) {
      try {
        this.shortcutRegistered = globalShortcut.register('Escape', () => {
          this.handleEscapePress();
        });
      } catch {
        this.shortcutRegistered = false;
      }
    }
  }

  private releaseEscape(): void {
    if (this.shortcutRegistered) {
      try {
        globalShortcut.unregister('Escape');
      } catch {
        // Ignore cleanup failure on app quit
      }
      this.shortcutRegistered = false;
    }
  }

  public setAutomating(active: boolean): void {
    this.isAutomating = active;
    if (active) {
      this.lastEscAt = 0;
      this.anchorPoint = screen.getCursorScreenPoint();
      this.startMousePolling();
      this.holdEscape();
    } else {
      this.stopMousePolling();
      this.releaseEscape();
    }
  }

  public handleEscapePress(now: number = Date.now()): boolean {
    if (this.lastEscAt > 0 && now - this.lastEscAt <= this.doubleEscWindowMs) {
      if (this.isAutomating) {
        this.trigger('double_esc');
        this.lastEscAt = now;
        return true;
      }
    }
    this.lastEscAt = now;
    return false;
  }

  private startMousePolling(): void {
    this.stopMousePolling();
    this.pollTimer = setInterval(() => {
      if (!this.isAutomating) return;
      const cur = screen.getCursorScreenPoint();
      const dx = cur.x - this.anchorPoint.x;
      const dy = cur.y - this.anchorPoint.y;
      if (Math.hypot(dx, dy) > this.mouseMoveThresholdPx) {
        this.trigger('mouse_move');
      }
    }, 40);
  }

  private stopMousePolling(): void {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  private trigger(reason: TakeoverReason): void {
    this.setAutomating(false);
    this.onTakeover(reason);
  }
}
