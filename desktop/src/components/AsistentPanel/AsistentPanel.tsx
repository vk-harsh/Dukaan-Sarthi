import React, { useEffect, useRef, useState } from 'react';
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
  wakeSignal?: number;
  wakeWordEnabled?: boolean;
  onListeningChange?: (listening: boolean) => void;
  onWakeSpot?: (audioBase64: string, language: 'auto' | 'en' | 'hi') => Promise<{
    woken: boolean;
    transcript: string;
    inline_command?: string;
  }>;
  onWakeCommandText?: (command: string) => Promise<void>;
  aiProvider?: 'local' | 'gemini';
  commandCategories?: Array<{ category: string; title: string; examples: string[] }>;
}

function encodePcm16Base64(chunks: Float32Array[]): string {
  const totalLen = chunks.reduce((acc, a) => acc + a.length, 0);
  if (totalLen === 0) return '';
  const merged = new Int16Array(totalLen);
  let offset = 0;
  for (const chunk of chunks) {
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
  return btoa(bin);
}

function playWakeChime(): void {
  try {
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(523.25, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(659.25, ctx.currentTime + 0.12);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.24);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.26);
    window.setTimeout(() => void ctx.close(), 320);
  } catch {
    // Ignore if AudioContext unavailable
  }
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
  wakeSignal = 0,
  aiProvider = 'local',
  commandCategories = [],
  wakeWordEnabled = false,
  onListeningChange,
  onWakeSpot,
  onWakeCommandText,
}) => {
  const [input, setInput] = useState('');
  const [showCheatSheet, setShowCheatSheet] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceLang, setVoiceLang] = useState<'auto' | 'en' | 'hi'>('auto');
  const [orbOffset, setOrbOffset] = useState({ x: 0, y: 0 });
  const [holdPct, setHoldPct] = useState(0);
  const holdTimerRef = useRef<number | null>(null);
  const wakeAutoStopRef = useRef<number | null>(null);
  const silenceIntervalRef = useRef<number | null>(null);
  const speechHeardRef = useRef<boolean>(false);
  const lastSpeechAtRef = useRef<number>(0);
  const recStartedAtRef = useRef<number>(0);
  const toggleVoiceRef = useRef<() => Promise<void>>(async () => {});
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const procRef = useRef<ScriptProcessorNode | null>(null);
  const chunksRef = useRef<Float32Array[]>([]);
  const wakeSpotCbRef = useRef(onWakeSpot);
  wakeSpotCbRef.current = onWakeSpot;
  const wakeCmdCbRef = useRef(onWakeCommandText);
  wakeCmdCbRef.current = onWakeCommandText;
  const listenCbRef = useRef(onListeningChange);
  listenCbRef.current = onListeningChange;

  const updateListening = (val: boolean) => {
    setListening(val);
    listenCbRef.current?.(val);
  };

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages]);

  useEffect(() => {
    if (!wakeSignal) return;
    playWakeChime();
    if (!listening) {
      void toggleVoiceRef.current();
      if (wakeAutoStopRef.current) window.clearTimeout(wakeAutoStopRef.current);
      // Max 10s safety fallback if silence auto-stop hasn't already fired
      wakeAutoStopRef.current = window.setTimeout(() => {
        wakeAutoStopRef.current = null;
        void toggleVoiceRef.current();
      }, 10000);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wakeSignal]);

  // Opt-in 100% offline "Sarthi" wake-word spotter via rolling WebAudio RMS + Faster-Whisper
  useEffect(() => {
    if (!wakeWordEnabled || listening || busy || !wakeSpotCbRef.current) {
      return;
    }
    let cancelled = false;
    let stream: MediaStream | null = null;
    let ctx: AudioContext | null = null;
    let proc: ScriptProcessorNode | null = null;
    let preRoll: Float32Array[] = [];
    let activeChunks: Float32Array[] = [];
    let inSpeech = false;
    let lastVoiceAt = 0;
    let inFlight = false;

    const cleanup = () => {
      try {
        proc?.disconnect();
        stream?.getTracks().forEach((t) => t.stop());
        void ctx?.close();
      } catch {
        // ignore audio cleanup error
      }
      proc = null;
      stream = null;
      ctx = null;
    };

    const startMonitor = async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
        });
        if (cancelled) {
          cleanup();
          return;
        }
        ctx = new AudioContext({ sampleRate: 16000 });
        const src = ctx.createMediaStreamSource(stream);
        proc = ctx.createScriptProcessor(2048, 1, 1);
        const silentGain = ctx.createGain();
        silentGain.gain.value = 0;

        proc.onaudioprocess = (ev) => {
          if (cancelled || inFlight) return;
          const raw = ev.inputBuffer.getChannelData(0);
          const copy = new Float32Array(raw);
          let sumSq = 0;
          for (let i = 0; i < copy.length; i++) sumSq += copy[i] * copy[i];
          const rms = Math.sqrt(sumSq / copy.length);
          const now = performance.now();

          if (!inSpeech) {
            preRoll.push(copy);
            if (preRoll.length > 2) preRoll.shift();
            if (rms >= 0.017) {
              inSpeech = true;
              lastVoiceAt = now;
              activeChunks = [...preRoll, copy];
              preRoll = [];
            }
          } else {
            activeChunks.push(copy);
            if (rms >= 0.014) lastVoiceAt = now;
            const doneUtterance = now - lastVoiceAt >= 240 || activeChunks.length >= 10;
            if (doneUtterance) {
              const clip = activeChunks;
              activeChunks = [];
              inSpeech = false;
              const b64 = encodePcm16Base64(clip);
              if (!b64 || !wakeSpotCbRef.current) return;
              inFlight = true;
              void wakeSpotCbRef
                .current(b64, voiceLang)
                .then(async (res) => {
                  if (cancelled) return;
                  if (res?.woken) {
                    cleanup();
                    playWakeChime();
                    const inlineCmd = (res.inline_command || '').trim();
                    if (inlineCmd && wakeCmdCbRef.current) {
                      listenCbRef.current?.(true);
                      try {
                        await wakeCmdCbRef.current(inlineCmd);
                      } finally {
                        window.setTimeout(() => listenCbRef.current?.(false), 650);
                      }
                    } else {
                      void toggleVoiceRef.current();
                    }
                  }
                })
                .catch(() => {
                  // Ignore transient spot errors while monitoring
                })
                .finally(() => {
                  inFlight = false;
                });
            }
          }
        };

        src.connect(proc);
        proc.connect(silentGain);
        silentGain.connect(ctx.destination);
      } catch {
        // Mic denied or unavailable; wake monitor stays idle silently
      }
    };

    const delayTimer = window.setTimeout(() => void startMonitor(), 350);
    return () => {
      cancelled = true;
      window.clearTimeout(delayTimer);
      cleanup();
    };
  }, [wakeWordEnabled, listening, busy, voiceLang]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || busy) return;
    setInput('');
    await onSendMessage(trimmed);
  };

  const toggleVoice = async () => {
    if (listening) {
      if (wakeAutoStopRef.current) {
        window.clearTimeout(wakeAutoStopRef.current);
        wakeAutoStopRef.current = null;
      }
      if (silenceIntervalRef.current) {
        window.clearInterval(silenceIntervalRef.current);
        silenceIntervalRef.current = null;
      }
      updateListening(false);
      procRef.current?.disconnect();
      procRef.current = null;
      streamRef.current?.getTracks().forEach((t) => t.stop());
      await audioCtxRef.current?.close();
      const b64 = encodePcm16Base64(chunksRef.current);
      if (b64) {
        await onVoiceTranscriptAudio(b64, voiceLang);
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
      updateListening(true);
      speechHeardRef.current = false;
      recStartedAtRef.current = performance.now();
      lastSpeechAtRef.current = recStartedAtRef.current;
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
        const ch = new Float32Array(ev.inputBuffer.getChannelData(0));
        chunksRef.current.push(ch);
        let sumSq = 0;
        for (let i = 0; i < ch.length; i++) sumSq += ch[i] * ch[i];
        const rms = Math.sqrt(sumSq / ch.length);
        if (rms >= 0.015) {
          speechHeardRef.current = true;
          lastSpeechAtRef.current = performance.now();
        }
      };
      src.connect(proc);
      proc.connect(silentGain);
      silentGain.connect(ctx.destination);

      // Auto-stop shortly after user stops speaking (~1.1s silence) or 11s safety cap
      if (silenceIntervalRef.current) window.clearInterval(silenceIntervalRef.current);
      silenceIntervalRef.current = window.setInterval(() => {
        const now = performance.now();
        const silentAfterSpeech = speechHeardRef.current && now - lastSpeechAtRef.current >= 1100;
        const capReached = now - recStartedAtRef.current >= 11000;
        if (silentAfterSpeech || capReached) {
          if (silenceIntervalRef.current) {
            window.clearInterval(silenceIntervalRef.current);
            silenceIntervalRef.current = null;
          }
          void toggleVoiceRef.current();
        }
      }, 220);
    } catch (err) {
      updateListening(false);
      alert(err instanceof Error ? `Microphone access failed: ${err.message}` : 'Microphone access denied or unavailable.');
    }
  };
  toggleVoiceRef.current = toggleVoice;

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
          <span
            data-testid="ai-provider-pill"
            className={aiProvider === 'gemini' ? 'badge-warning' : localMode ? 'badge-success' : 'badge-warning'}
          >
            <FiLock className="mr-1" />
            {aiProvider === 'gemini' ? 'Gemini AI' : 'Local Offline'}
          </span>
        </div>

        <div className="relative grid grid-cols-3 rounded-xl bg-blue-50/80 dark:bg-surface-900/80 border border-blue-100 dark:border-blue-500/20 p-1">
          <span
            aria-hidden="true"
            className="absolute top-1 bottom-1 left-1 w-[calc((100%-8px)/3)] rounded-lg bg-brand-600 shadow-md shadow-brand-500/25 transition-transform duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]"
            style={{
              transform: `translateX(${mode === 'guide' ? 0 : mode === 'approve' ? 100 : 200}%)`,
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
          <button
            type="button"
            data-agent-id="asistent-mode-handsfree"
            title={
              submissionMode
                ? 'In-App Safe Auto: navigates & exports safely; money writes always ask Approve'
                : 'Auto mode'
            }
            onClick={() => void onModeChange('handsfree')}
            className={`relative z-10 py-1.5 text-xs font-semibold rounded-lg transition-colors duration-200 ${
              mode === 'handsfree' ? 'text-white' : 'text-slate-600 dark:text-surface-400 hover:text-slate-900 dark:hover:text-surface-100'
            }`}
          >
            <FiZap className="inline mr-1" />
            Auto
          </button>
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
              <option value="auto">Auto (Smart)</option>
              <option value="hi">हिन्दी (Hindi)</option>
              <option value="en">Hinglish / English</option>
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
            <button
              type="button"
              data-testid="commands-cheatsheet-btn"
              onClick={() => setShowCheatSheet((v) => !v)}
              className="rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-700 hover:bg-emerald-100 dark:border-emerald-700/50 dark:bg-emerald-900/30 dark:text-emerald-300"
            >
              Bolne ke Tarike / Commands
            </button>
          </div>
        </div>
      </div>

      {showCheatSheet && (
        <div
          data-testid="commands-cheatsheet-drawer"
          className="border-b border-blue-100 dark:border-surface-800 bg-blue-50/70 dark:bg-surface-900/70 px-3 py-2.5 max-h-60 overflow-y-auto space-y-2"
        >
          <div className="flex items-center justify-between text-[11px] font-bold text-slate-700 dark:text-slate-200">
            <span>Tap any Hinglish / Hindi command to run</span>
            <button
              type="button"
              onClick={() => setShowCheatSheet(false)}
              className="text-[10px] text-blue-600 underline"
            >
              Close
            </button>
          </div>
          {(commandCategories.length > 0
            ? commandCategories
            : [
                {
                  category: 'navigation',
                  title: 'Navigation',
                  examples: ['dashboard kholo', 'billing kholo', 'khata dikhao', 'insights dikhao'],
                },
                {
                  category: 'billing',
                  title: 'Billing & Counter',
                  examples: ['2 Amul butter aur 1 Fortune tel ka bill banao', 'bill clear karo'],
                },
                {
                  category: 'khata',
                  title: 'Khata & Udhaar',
                  examples: ['Sharma ji ke 500 udhaar likh do', 'Gupta ji ne 1000 jama kar diye'],
                },
                {
                  category: 'analytics',
                  title: 'Business Analytics',
                  examples: ['aaj ki bikri kitni hui', 'sabse zyada kya bika', 'GST kitna bana'],
                },
              ]
          ).map((cat) => (
            <div key={cat.category} className="space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                {cat.title}
              </div>
              <div className="flex flex-wrap gap-1">
                {cat.examples.map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => {
                      setShowCheatSheet(false);
                      void onSendMessage(ex);
                    }}
                    className="rounded-lg border border-blue-200 bg-white px-2 py-0.5 text-[11px] text-slate-700 hover:bg-blue-100 dark:border-surface-700 dark:bg-surface-800 dark:text-slate-200"
                  >
                    {ex}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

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
        <div ref={messagesEndRef} />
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
