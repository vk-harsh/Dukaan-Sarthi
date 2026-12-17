import React, { useRef, useState } from 'react';
import {
  FiCompass,
  FiCpu,
  FiLock,
  FiMic,
  FiMicOff,
  FiSend,
  FiShield,
  FiTrash2,
  FiZap,
} from 'react-icons/fi';
import { AgentId } from '../../registry/semanticIds';

export interface ChatMessage {
  id: string;
  sender: 'user' | 'asistent';
  text: string;
  tier?: string;
  executionMs?: number;
}

export interface AsistentPanelProps {
  mode: 'guide' | 'approve' | 'handsfree';
  submissionMode?: boolean;
  onModeChange: (mode: 'guide' | 'approve' | 'handsfree') => Promise<void>;
  localMode: boolean;
  takeoverTriggered: boolean;
  onResetTakeover: () => Promise<void>;
  messages: ChatMessage[];
  onSendMessage: (message: string) => Promise<void>;
  onClearChat: () => void;
  onVoiceTranscriptAudio: (audioBase64: string, language: 'auto' | 'en' | 'hi') => Promise<void>;
  onSpotlightGuide: (agentId: AgentId, title: string, instruction: string) => void;
  onTestApprovalBar: () => void;
  busy: boolean;
}

export const AsistentPanel: React.FC<AsistentPanelProps> = ({
  mode,
  submissionMode = true,
  onModeChange,
  localMode,
  takeoverTriggered,
  onResetTakeover,
  messages,
  onSendMessage,
  onClearChat,
  onVoiceTranscriptAudio,
  onSpotlightGuide,
  busy,
}) => {
  const [input, setInput] = useState('');
  const [listening, setListening] = useState(false);
  const [voiceLang, setVoiceLang] = useState<'auto' | 'en' | 'hi'>('auto');
  const [orbOffset, setOrbOffset] = useState({ x: 0, y: 0 });
  const [holdPct, setHoldPct] = useState(0);
  const holdTimerRef = useRef<number | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || busy) return;
    setInput('');
    await onSendMessage(trimmed);
  };

  const toggleVoice = async () => {
    if (listening) {
      setListening(false);
      procRef.current?.disconnect();
      procRef.current = null;
      streamRef.current?.getTracks().forEach((t) => t.stop());
      await audioCtxRef.current?.close();
      const totalLen = chunksRef.current.reduce((acc, a) => acc + a.length, 0);
      if (totalLen > 0) {
        const merged = new Int16Array(totalLen);
        let offset = 0;
        for (const chunk of chunksRef.current) {
          for (let i = 0; i < chunk.length; i++) {
            const s = Math.max(-1, Math.min(1, chunk[i]));
            merged[offset++] = s < 0 ? s * 0x8000 : s * 0x7fff;
          }
        }
        const bytes = new Uint8Array(merged.buffer);
        let bin = '';
        for (let i = 0; i < bytes.length; i++) {
          bin += String.fromCharCode(bytes[i]);
        }
        await onVoiceTranscriptAudio(btoa(bin), voiceLang);
      } else {
        // Fallback mock 1.2s silent buffer if microphone permission unavailable
        const dummy = new Uint8Array(16000 * 2);
        let bin = '';
        for (let i = 0; i < dummy.length; i++) bin += String.fromCharCode(dummy[i]);
        await onVoiceTranscriptAudio(btoa(bin), voiceLang);
      }
      chunksRef.current = [];
      return;
    }

    try {
      setListening(true);
      chunksRef.current = [];
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      streamRef.current = stream;
      const ctx = new AudioContext({ sampleRate: 16000 });
      audioCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      procRef.current = proc;
      const silentGain = ctx.createGain();
      silentGain.gain.value = 0;
      proc.onaudioprocess = (ev) => {
        chunksRef.current.push(new Float32Array(ev.inputBuffer.getChannelData(0)));
      };
      src.connect(proc);
      proc.connect(silentGain);
      silentGain.connect(ctx.destination);
    } catch (err) {
      setListening(false);
      alert(err instanceof Error ? `Microphone access failed: ${err.message}` : 'Microphone access denied or unavailable.');
    }
  };

  return (
    <aside className="asistent-panel" data-agent-id="asistent-toggle">
      <div className="p-4 border-b border-surface-200 dark:border-surface-800 space-y-3">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-bold flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-brand-500 animate-pulse" />
              Assistant Copilot
            </h2>
            <p className="text-[11px] text-slate-500 dark:text-surface-400">Your Smart Shop Copilot</p>
          </div>
          <span className={localMode ? 'badge-success' : 'badge-warning'}>
            <FiLock className="mr-1" />
            {localMode ? 'Local Mode' : 'Cloud Allowed'}
          </span>
        </div>

        <div className={`relative grid ${submissionMode ? 'grid-cols-2' : 'grid-cols-3'} rounded-xl bg-blue-50/80 dark:bg-surface-900/80 border border-blue-100 dark:border-blue-500/20 p-1`}>
          <span
            aria-hidden="true"
            className={`absolute top-1 bottom-1 left-1 ${submissionMode ? 'w-[calc((100%-8px)/2)]' : 'w-[calc((100%-8px)/3)]'} rounded-lg bg-brand-600 shadow-md shadow-brand-500/25 transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]`}
            style={{
              transform: `translateX(${mode === 'guide' ? 0 : mode === 'approve' ? 100 : submissionMode ? 0 : 200}%)`,
            }}
          />
          <button
            type="button"
            data-agent-id="asistent-mode-guide"
            onClick={() => void onModeChange('guide')}
            className={`relative z-10 py-1.5 text-xs font-semibold rounded-lg transition-colors duration-200 ${
              mode === 'guide' ? 'text-white' : 'text-slate-600 dark:text-surface-400 hover:text-slate-900 dark:hover:text-surface-100'
            }`}
          >
            <FiCompass className="inline mr-1" />
            Guide
          </button>
          <button
            type="button"
            data-agent-id="asistent-mode-approve"
            onClick={() => void onModeChange('approve')}
            className={`relative z-10 py-1.5 text-xs font-semibold rounded-lg transition-colors duration-200 ${
              mode === 'approve' ? 'text-white' : 'text-slate-600 dark:text-surface-400 hover:text-slate-900 dark:hover:text-surface-100'
            }`}
          >
            <FiShield className="inline mr-1" />
            Approve
          </button>
          {!submissionMode && (
            <button
              type="button"
              data-agent-id="asistent-mode-handsfree"
              onClick={() => void onModeChange('handsfree')}
              className={`relative z-10 py-1.5 text-xs font-semibold rounded-lg transition-colors duration-200 ${
                mode === 'handsfree' ? 'text-white' : 'text-slate-600 dark:text-surface-400 hover:text-slate-900 dark:hover:text-surface-100'
              }`}
            >
              <FiZap className="inline mr-1" />
              Auto
            </button>
          )}
        </div>

        {takeoverTriggered && (
          <div
            data-agent-id="takeover-indicator"
            className="flex items-center justify-between rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-300"
          >
            <span>Human Takeover Active</span>
            <button type="button" onClick={() => void onResetTakeover()} className="underline font-semibold">
              Resume
            </button>
          </div>
        )}
      </div>

      <div className="px-4 py-3 border-b border-blue-100 dark:border-surface-800/60 flex items-center justify-between gap-2">
        <button
          type="button"
          data-agent-id="voice-orb"
          onClick={() => void toggleVoice()}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const dx = ((e.clientX - (rect.left + rect.width / 2)) / (rect.width / 2)) * 5;
            const dy = ((e.clientY - (rect.top + rect.height / 2)) / (rect.height / 2)) * 5;
            setOrbOffset({ x: dx, y: dy });
          }}
          onMouseLeave={() => setOrbOffset({ x: 0, y: 0 })}
          style={{ transform: `translate(${orbOffset.x}px, ${orbOffset.y}px)` }}
          className={`${listening ? 'voice-orb-listening' : 'voice-orb'} shrink-0 transition-transform duration-200 ease-[cubic-bezier(0.22,1,0.36,1)]`}
          title="Click to start/stop voice command"
        >
          {listening ? <FiMicOff className="h-6 w-6 text-white" /> : <FiMic className="h-6 w-6 text-white" />}
        </button>

        <div className="flex-1 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-slate-700 dark:text-surface-300">
              {listening ? 'Listening... click orb' : 'Voice & Guides'}
            </span>
            <select
              aria-label="Voice Language"
              value={voiceLang}
              onChange={(e) => setVoiceLang(e.target.value as 'auto' | 'en' | 'hi')}
              className="rounded-lg border border-blue-200 bg-white px-2 py-0.5 text-[11px] text-slate-800 dark:border-surface-700 dark:bg-surface-900 dark:text-surface-200"
            >
              <option value="auto">Auto</option>
              <option value="hi">हिन्दी</option>
              <option value="en">English</option>
            </select>
          </div>
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              data-agent-id="asistent-voice-btn"
              onClick={() =>
                onSpotlightGuide('drop-zone', 'Step 1: Load Data', 'Drop your Excel/CSV/Tally file here.')
              }
              className="rounded-lg border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 dark:border-surface-700 dark:bg-surface-800 dark:text-surface-200 dark:hover:bg-surface-700"
            >
              Guide Upload
            </button>
            <button
              type="button"
              onClick={() =>
                onSpotlightGuide('export-pdf', 'Export PDF', 'Click here to save a PDF report for your shop.')
              }
              className="rounded-lg border border-blue-200 bg-blue-50 px-2 py-1 text-[11px] font-medium text-blue-700 hover:bg-blue-100 dark:border-surface-700 dark:bg-surface-800 dark:text-surface-200 dark:hover:bg-surface-700"
            >
              Guide PDF
            </button>
          </div>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-2xl p-3 text-xs leading-relaxed ${
              msg.sender === 'user'
                ? 'ml-6 bg-blue-600 text-white shadow-sm dark:bg-brand-600/25 dark:border dark:border-brand-500/40 dark:text-surface-100'
                : 'mr-4 bg-blue-50/80 border border-blue-100 text-slate-800 dark:bg-surface-900 dark:border-surface-800 dark:text-surface-200'
            }`}
          >
            <div className={`flex items-center justify-between text-[10px] mb-1 ${
              msg.sender === 'user' ? 'text-blue-100 dark:text-surface-400' : 'text-slate-500 dark:text-surface-400'
            }`}>
              <span className="font-semibold uppercase">
                {msg.sender === 'user' ? 'You' : 'Assistant'}
              </span>
              {msg.executionMs !== undefined && (
                <span className="inline-flex items-center gap-1 text-blue-600 dark:text-brand-400">
                  <FiCpu />
                  {msg.executionMs}ms
                </span>
              )}
            </div>
            <p className="whitespace-pre-wrap">{msg.text}</p>
          </div>
        ))}
      </div>

      <div className="p-3 border-t border-surface-200 dark:border-surface-800 space-y-2">
        <form onSubmit={(e) => void handleSubmit(e)} className="flex gap-2">
          <input
            type="text"
            data-agent-id="asistent-chat-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Command or ask Assistant..."
            className="input-field py-2 text-xs"
          />
          <button
            type="submit"
            data-agent-id="asistent-send-btn"
            disabled={busy || !input.trim()}
            className="btn-primary px-3 py-2"
          >
            <FiSend />
          </button>
        </form>
        <div className="flex items-center justify-between text-[11px] text-surface-500">
          <span>Press Esc twice or move mouse to pause</span>
          <button
            type="button"
            data-agent-id="asistent-clear-chat"
            onPointerDown={() => {
              const started = Date.now();
              if (holdTimerRef.current) window.clearInterval(holdTimerRef.current);
              holdTimerRef.current = window.setInterval(() => {
                const pct = Math.min(100, ((Date.now() - started) / 550) * 100);
                setHoldPct(pct);
                if (pct >= 100) {
                  if (holdTimerRef.current) window.clearInterval(holdTimerRef.current);
                  holdTimerRef.current = null;
                  setHoldPct(0);
                  onClearChat();
                }
              }, 20);
            }}
            onPointerUp={() => {
              if (holdTimerRef.current) window.clearInterval(holdTimerRef.current);
              holdTimerRef.current = null;
              setHoldPct(0);
            }}
            onPointerLeave={() => {
              if (holdTimerRef.current) window.clearInterval(holdTimerRef.current);
              holdTimerRef.current = null;
              setHoldPct(0);
            }}
            title="Hold to clear chat"
            className="relative overflow-hidden rounded-md px-2 py-0.5 inline-flex items-center gap-1 hover:text-slate-800 dark:hover:text-surface-200 transition-colors"
          >
            <span
              className="absolute inset-y-0 left-0 bg-red-500/20 transition-all duration-75"
              style={{ width: `${holdPct}%` }}
            />
            <FiTrash2 className="relative z-10" />
            <span className="relative z-10">{holdPct > 0 ? 'Hold...' : 'Hold to Clear'}</span>
          </button>
        </div>
      </div>
    </aside>
  );
};
