import React, { Fragment, useEffect, useRef, useState } from 'react';
import { FiMaximize2, FiMic, FiMicOff, FiMinimize2, FiSend, FiSquare, FiX } from 'react-icons/fi';
import type { UILanguage } from '../../i18n/strings';
import { type ClarificationOption, numbered, type PurchaseListDraft } from '../../hooks/useApi';
import { Button, Notice, pick } from '../../ui/kit';
import { REVIEW_HEIGHT } from '../SkydiveOverlay/VirtualCursor';

export type CopilotMode = 'guide' | 'approve' | 'handsfree';
export type VoiceCaptureState =
  | 'idle'
  | 'requesting_permission'
  | 'listening'
  | 'transcribing'
  | 'error';

/** One group of /api/intent/commands. */
export interface SpokenCommands {
  category: string;
  commands: string[];
}

export interface ChatMessage {
  id: string;
  sender: 'user' | 'asistent';
  text: string;
}

interface AsistentPanelProps {
  open: boolean;
  onClose: () => void;
  uiLang: UILanguage;
  mode: CopilotMode;
  onModeChange: (mode: CopilotMode) => Promise<void>;
  localMode: boolean;
  takeoverTriggered: boolean;
  onResetTakeover: () => Promise<void>;
  messages: ChatMessage[];
  onSendMessage: (message: string) => Promise<void>;
  onClearChat: () => void;
  onVoiceTranscriptAudio: (audioBase64: string, language: 'auto' | 'en' | 'hi') => Promise<void>;
  busy: boolean;
  /** Each new value starts listening, as if the mic button was pressed. */
  wakeSignal: number;
  wakeWordEnabled: boolean;
  onListeningChange: (listening: boolean) => void;
  onWakeSpot: (audioBase64: string, language: 'auto' | 'en' | 'hi') => Promise<{
    woken: boolean;
    transcript: string;
    inline_command?: string;
  }>;
  onWakeCommandText: (command: string) => Promise<void>;
  aiProvider: 'local' | 'ollama' | 'gemini';
  commandCategories: SpokenCommands[];
  minimized?: boolean;
  onMinimize?: () => void;
  onExpand?: () => void;
  awaitingReview?: boolean;
  reviewDock?: boolean;
  status?: 'idle' | 'working' | 'partial' | 'unavailable';
  lastSource?: 'local' | 'ollama' | 'gemini';
  onStop?: () => void;
  clarifications?: ClarificationOption[];
  onSelectClarification?: (opt: ClarificationOption) => Promise<void>;
  purchaseDraft?: PurchaseListDraft | null;
  /** Id of the message the list belongs under. Not in the chat any more: the list goes last. */
  purchaseDraftAfter?: string;
  onUpdateDraftQty?: (productId: number, qty: number) => void;
  onRemoveDraftItem?: (productId: number) => void;
  onDiscardDraft?: () => void;
}

const MODES: Array<{ mode: CopilotMode; agent: string; sarthi: string; name: string; text: string; hi: string; en: string }> = [
  {
    mode: 'guide',
    agent: 'asistent-mode-guide',
    sarthi: 'mode.guide',
    name: 'Guide',
    text: 'Sirf dikhata hai, kuch dabata nahi.',
    hi: 'सिर्फ़ दिखाता है, कुछ दबाता नहीं।',
    en: 'Shows where to click, does not click for you.',
  },
  {
    mode: 'approve',
    agent: 'asistent-mode-approve',
    sarthi: 'mode.approve',
    name: 'Approve',
    text: 'Aapke haan kehne par hi karta hai.',
    hi: 'आपके हाँ कहने पर ही करता है।',
    en: 'Waits for your approval before acting.',
  },
  {
    mode: 'handsfree',
    agent: 'asistent-mode-handsfree',
    sarthi: 'mode.auto',
    name: 'Auto',
    text: 'Screen khud kholta hai. Paise likhne se pehle poochhta hai.',
    hi: 'स्क्रीन खुद खोलता है। पैसे लिखने से पहले पूछता है।',
    en: 'Opens screens automatically. Always asks before saving money.',
  },
];

// Shown until the full list arrives from the server.
const FIRST_COMMANDS: SpokenCommands[] = [
  {
    category: 'Sarthi',
    commands: ['billing kholo', 'Sharma ji ke 500 udhaar likh do', 'sabse zyada kya bika'],
  },
];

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

/** The box can be empty while a new number is typed. Only a real quantity reaches the list. */
function DraftQuantity({ label, value, onChange }: { label: string; value: number; onChange: (qty: number) => void }) {
  const [text, setText] = useState(String(value));
  useEffect(() => {
    setText((now) => (Number(now) === value ? now : String(value)));
  }, [value]);
  return (
    <input
      type="number"
      min="0.1"
      step="any"
      aria-label={label}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        if (Number(e.target.value) > 0) onChange(Number(e.target.value));
      }}
      onBlur={() => setText(String(value))}
      className="min-h-[44px] w-16 rounded border border-slate-300 px-1 text-right text-sm dark:border-slate-600 dark:bg-slate-800"
    />
  );
}

export function AsistentPanel({
  open,
  onClose,
  uiLang,
  mode,
  onModeChange,
  localMode,
  takeoverTriggered,
  onResetTakeover,
  messages,
  onSendMessage,
  onClearChat,
  onVoiceTranscriptAudio,
  busy,
  wakeSignal,
  wakeWordEnabled,
  onListeningChange,
  onWakeSpot,
  onWakeCommandText,
  aiProvider,
  commandCategories,
  minimized = false,
  onMinimize,
  onExpand,
  awaitingReview = false,
  reviewDock = false,
  status = 'idle',
  lastSource = 'local',
  onStop,
  clarifications = [],
  onSelectClarification,
  purchaseDraft = null,
  purchaseDraftAfter,
  onUpdateDraftQty,
  onRemoveDraftItem,
  onDiscardDraft,
}: AsistentPanelProps) {
  const [input, setInput] = useState('');
  const [showCheatSheet, setShowCheatSheet] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceCaptureState>('idle');
  const [micLevel, setMicLevel] = useState(0);
  const captureGenRef = useRef(0);
  const [voiceLang, setVoiceLang] = useState<'auto' | 'en' | 'hi'>('auto');
  const [micError, setMicError] = useState(false);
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
    messagesEndRef.current?.scrollIntoView({ block: 'end' });
  }, [messages, open]);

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

  const releaseCapture = () => {
    captureGenRef.current += 1;
    if (wakeAutoStopRef.current) {
      window.clearTimeout(wakeAutoStopRef.current);
      wakeAutoStopRef.current = null;
    }
    if (silenceIntervalRef.current) {
      window.clearInterval(silenceIntervalRef.current);
      silenceIntervalRef.current = null;
    }
    try { procRef.current?.disconnect(); } catch { /* ignore */ }
    procRef.current = null;
    try { streamRef.current?.getTracks().forEach((tr) => tr.stop()); } catch { /* ignore */ }
    streamRef.current = null;
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    chunksRef.current = [];
    setMicLevel(0);
    updateListening(false);
  };

  const discardVoiceCapture = () => {
    releaseCapture();
    setVoiceState('idle');
    onStop?.();
  };

  const lastEscape = useRef(-Infinity);
  const handleClosePanel = () => {
    // Closing MUST stop active mic capture and prevent invisible pending approvals.
    if (listening || voiceState !== 'idle') {
      releaseCapture();
      setVoiceState('idle');
    }
    if (awaitingReview || status === 'working') {
      onStop?.();
    }
    onClose();
  };

  useEffect(() => () => { releaseCapture(); }, []);

  const toggleVoice = async () => {
    if (listening) {
      const captured = chunksRef.current;
      releaseCapture();
      const b64 = encodePcm16Base64(captured);
      if (b64) {
        setVoiceState('transcribing');
        try {
          await onVoiceTranscriptAudio(b64, voiceLang);
        } finally {
          setVoiceState('idle');
        }
      } else {
        setVoiceState('idle');
      }
      return;
    }

    const myGen = ++captureGenRef.current;
    setMicError(false);
    setVoiceState('requesting_permission');
    try {
      speechHeardRef.current = false;
      recStartedAtRef.current = performance.now();
      lastSpeechAtRef.current = recStartedAtRef.current;
      chunksRef.current = [];
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Microphone unavailable');
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
          channelCount: 1,
        },
      });
      // Permission race guard: if cancelled/closed while awaiting permission, release tracks immediately!
      if (myGen !== captureGenRef.current) {
        stream.getTracks().forEach((tr) => tr.stop());
        return;
      }
      streamRef.current = stream;
      updateListening(true);
      setVoiceState('listening');
      const ctx = new AudioContext({ sampleRate: 16000 });
      audioCtxRef.current = ctx;
      const src = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor(4096, 1, 1);
      procRef.current = proc;
      const silentGain = ctx.createGain();
      silentGain.gain.value = 0;
      proc.onaudioprocess = (ev) => {
        if (myGen !== captureGenRef.current) return;
        const ch = new Float32Array(ev.inputBuffer.getChannelData(0));
        chunksRef.current.push(ch);
        let sumSq = 0;
        for (let i = 0; i < ch.length; i++) sumSq += ch[i] * ch[i];
        const rms = Math.sqrt(sumSq / ch.length);
        setMicLevel(Math.min(100, Math.round(rms * 400)));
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
    } catch {
      updateListening(false);
      setVoiceState('error');
      setMicError(true);
    }
  };
  toggleVoiceRef.current = toggleVoice;

  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const current = MODES.find((m) => m.mode === mode)!;

  const statusText =
    voiceState === 'requesting_permission'
      ? t('Mic permission…', 'माइक अनुमति…', 'Mic permission…')
      : voiceState === 'listening'
        ? t('Sun raha hoon', 'सुन रहा हूँ', 'Listening')
        : voiceState === 'transcribing'
          ? t('Samajh raha hoon…', 'लिख रहा हूँ…', 'Transcribing…')
          : awaitingReview
            ? t('Review baaki hai', 'समीक्षा बाकी है', 'Awaiting review')
            : status === 'working'
              ? t('Kaam chal raha hai…', 'काम चल रहा है…', 'Working…')
              : status === 'partial'
                ? t('Aadhura jawab', 'आंशिक परिणाम', 'Partial')
                : status === 'unavailable'
                  ? t('Local jawab', 'लोकल जवाब', 'Fallback local')
                  : lastSource === 'gemini' || aiProvider === 'gemini'
                    ? t('Gemini-sahit', 'Gemini-सहायित', 'Gemini-assisted')
                    : lastSource === 'ollama' || aiProvider === 'ollama'
                      ? t('Local Ollama', 'लोकल Ollama', 'Local Ollama')
                      : localMode
                        ? t('Bina internet', 'बिना इंटरनेट', 'Offline')
                        : t('Local', 'लोकल', 'Local');

  const isBusyActive = status === 'working' || voiceState === 'listening' || voiceState === 'transcribing' || voiceState === 'requesting_permission';
  const latestReply = [...messages].reverse().find((m) => m.sender === 'asistent')?.text || '';

  // Compact docked capsule (minimized state — single React tree, zero duplicate mics, quiet when idle).
  if (open && minimized) {
    return (
      <div
        data-testid="assistant-compact-capsule"
        aria-label={t('Sarthi compact view', 'सारथी संक्षिप्त दृश्य', 'Sarthi compact view')}
        style={reviewDock ? { top: 12, bottom: 'auto', maxWidth: 332 } : undefined}
        className="fixed bottom-4 right-4 z-40 flex max-w-[min(360px,calc(100vw-24px))] items-center gap-2 rounded-full border border-slate-300 bg-white px-3 py-1.5 shadow-lg transition-transform duration-150 motion-reduce:transition-none dark:border-slate-700 dark:bg-slate-900"
      >
        <FiMic
          aria-hidden="true"
          className={`shrink-0 ${voiceState === 'listening' ? 'text-red-600' : 'text-brand-600 dark:text-brand-400'}`}
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900 dark:text-slate-100">
            <span>Sarthi</span>
            <span className="font-normal text-slate-600 dark:text-slate-400">· {statusText}</span>
            {wakeWordEnabled && voiceState === 'idle' && (
              <span className="text-[10px] text-emerald-700 dark:text-emerald-400">
                ({t('Wake on', 'वेक चालू', 'Wake on')})
              </span>
            )}
          </div>
          {latestReply && (
            <p className="truncate text-xs text-slate-600 dark:text-slate-300">{latestReply}</p>
          )}
        </div>
        {isBusyActive && (
          <button
            type="button"
            data-testid="assistant-compact-stop"
            aria-label={t('Roko', 'रोको', 'Stop')}
            onClick={discardVoiceCapture}
            className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-red-700 hover:bg-red-50 dark:text-red-300 dark:hover:bg-red-950/40"
          >
            <FiSquare aria-hidden="true" />
          </button>
        )}
        <button
          type="button"
          data-testid="assistant-expand-btn"
          aria-label={t('Sarthi bada karo', 'सारथी बड़ा करो', 'Expand Sarthi')}
          onClick={onExpand}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <FiMaximize2 aria-hidden="true" />
        </button>
      </div>
    );
  }

  const draftCard = purchaseDraft && purchaseDraft.items.length > 0 && (
    <div data-testid="purchase-draft-card" className="space-y-2 rounded-lg border border-blue-200 bg-blue-50/70 p-2.5 dark:border-blue-800 dark:bg-blue-950/30">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-blue-900 dark:text-blue-200">
          {t('Kharid ki list (save nahi hui)', 'असहेजी खरीद सूची', 'Unsaved Purchase Draft')}
        </span>
        {onDiscardDraft && (
          <button
            type="button"
            data-testid="purchase-draft-discard"
            onClick={onDiscardDraft}
            className="min-h-[44px] px-2 text-xs text-red-700 underline dark:text-red-300"
          >
            {t('Hatao', 'हटाओ', 'Discard')}
          </button>
        )}
      </div>
      <ul className="space-y-1.5">
        {purchaseDraft.items.map((it) => (
          <li
            key={it.product_id}
            data-testid={`draft-item-${it.product_id}`}
            className="flex items-center gap-1.5 rounded border border-blue-100 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900"
          >
            <span className="min-w-0 flex-1 break-words font-medium">
              {it.product_name}
            </span>
            <DraftQuantity
              label={t(`${it.product_name}: kitna`, `${it.product_name}: कितना`, `${it.product_name}: quantity`)}
              value={it.suggested_qty}
              onChange={(qty) => onUpdateDraftQty?.(it.product_id, qty)}
            />
            <span className="shrink-0 text-slate-600 dark:text-slate-400">{it.unit}</span>
            {onRemoveDraftItem && (
              <button
                type="button"
                aria-label={t(`${it.product_name} hatao`, `${it.product_name} हटाओ`, `Remove ${it.product_name}`)}
                onClick={() => onRemoveDraftItem(it.product_id)}
                className="min-h-[44px] min-w-[28px] text-base text-slate-600 hover:text-red-600 dark:text-slate-300"
              >
                ×
              </button>
            )}
          </li>
        ))}
      </ul>
      {purchaseDraft.assumptions && (
        <p className="text-[11px] leading-snug text-slate-600 dark:text-slate-400">
          {purchaseDraft.assumptions}
        </p>
      )}
    </div>
  );

  // Stays mounted while closed, so the wake word keeps working.
  return (
    <aside
      data-testid="assistant-panel"
      style={reviewDock ? { width: 360, bottom: `calc(${REVIEW_HEIGHT} + 16px)`, overflowY: 'auto' } : undefined}
      aria-label={t('Sarthi se baat', 'सारथी से बात', 'Talk to Sarthi')}
      onKeyDown={(e) => {
        if (e.key !== 'Escape') return;
        // Nothing running and nothing asked: Escape puts Sarthi away. What is typed stays in the box.
        // The second Escape of "Esc twice" means stop, and its answer must stay in view.
        const again = e.timeStamp - lastEscape.current < 1000;
        lastEscape.current = e.timeStamp;
        if (again || e.defaultPrevented || isBusyActive || awaitingReview || clarifications.length > 0) return;
        handleClosePanel();
      }}
      className={`fixed inset-y-0 right-0 z-40 w-[var(--sarthi-dock)] flex-col border-l border-slate-200 bg-white text-base text-slate-900 shadow-xl transition-transform duration-150 motion-reduce:transition-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100 ${
        open ? 'flex' : 'hidden'
      }`}
    >
      <div className="space-y-3 border-b border-slate-200 p-3 dark:border-slate-700">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">Sarthi</h2>
          <span data-testid="ai-provider-pill" data-voice-state={voiceState} className="ml-auto text-xs text-slate-600 dark:text-slate-400">
            {statusText}
          </span>
          {isBusyActive && (
            <Button data-testid="assistant-stop-btn" onClick={discardVoiceCapture} className="min-h-[44px] px-2.5 text-xs">
              {t('Roko', 'रोको', 'Stop')}
            </Button>
          )}
          {onMinimize && (
            <Button
              className="min-h-[44px] px-2.5"
              data-testid="assistant-minimize-btn"
              aria-label={t('Chhota karo', 'छोटा करो', 'Minimize Sarthi')}
              onClick={onMinimize}
            >
              <FiMinimize2 aria-hidden="true" />
            </Button>
          )}
          <Button
            className="min-h-[44px] px-2.5"
            data-sarthi-id="assistant.close"
            aria-label={t('Sarthi band karo', 'सारथी बंद करो', 'Close Sarthi')}
            onClick={handleClosePanel}
          >
            <FiX aria-hidden="true" />
          </Button>
        </div>
        <div className="grid grid-cols-3 gap-1" role="group" aria-label={t('Sarthi kaise kaam kare', 'सारथी कैसे काम करे', 'How Sarthi works')}>
          {MODES.map((m) => (
            <Button
              key={m.mode}
              className="px-1"
              data-agent-id={m.agent}
              data-sarthi-id={m.sarthi}
              aria-pressed={mode === m.mode}
              tone={mode === m.mode ? 'primary' : 'secondary'}
              onClick={() => void onModeChange(m.mode)}
            >
              {m.name}
            </Button>
          ))}
        </div>
        {/* While a review shares the screen, the latest reply matters more than these hints. */}
        {!reviewDock && <p className="text-sm text-slate-600 dark:text-slate-400">{t(current.text, current.hi, current.en)}</p>}
        {takeoverTriggered && (
          <div data-agent-id="takeover-indicator">
            <Notice kind="warning">
              <span className="mr-3">{t('Aapne khud control le liya hai.', 'आपने खुद कंट्रोल ले लिया है।', 'You took back control.')}</span>
              <Button data-sarthi-id="assistant.resume" onClick={() => void onResetTakeover()}>
                {t('Sarthi phir se chalu karo', 'सारथी फिर से चालू करो', 'Resume Sarthi')}
              </Button>
            </Notice>
          </div>
        )}
      </div>

      <div className="space-y-2 border-b border-slate-200 p-3 dark:border-slate-700">
        <div className="flex gap-2" data-agent-id="asistent-voice-btn">
          <Button
            tone="primary"
            className="flex-1 px-2"
            data-agent-id="voice-orb"
            data-sarthi-id="assistant.mic"
            aria-pressed={listening}
            onClick={() => void toggleVoice()}
          >
            {listening ? <FiMicOff aria-hidden="true" /> : <FiMic aria-hidden="true" />}
            {listening ? t('Bas, sun liya', 'बस, सुन लिया', 'Stop listening') : t('Bolkar batao', 'बोलकर बताओ', 'Speak')}
          </Button>
          <select
            aria-label={t('Kis bhasha mein bolenge', 'किस भाषा में बोलेंगे', 'Speech recognition language')}
            data-sarthi-id="assistant.voice_lang"
            value={voiceLang}
            onChange={(e) => setVoiceLang(e.target.value as 'auto' | 'en' | 'hi')}
            className="min-h-[44px] w-28 rounded-lg border border-slate-300 bg-white px-2 text-base dark:border-slate-600 dark:bg-slate-800"
          >
            <option value="auto">{t('Koi bhi', 'कोई भी', 'Auto')}</option>
            <option value="hi">हिन्दी</option>
            <option value="en">{t('Hinglish', 'Hinglish', 'English')}</option>
          </select>
        </div>
        {micError && (
          <Notice kind="error">
            {t(
              'Mic nahi chala. Mic laga hai aur ijazat di hai, yeh dekh lein. Aap neeche likh bhi sakte hain.',
              'माइक नहीं चला। माइक लगा है और इजाज़त दी है, यह देख लें। आप नीचे लिख भी सकते हैं।',
              'Could not start the microphone. Check that it is connected and permitted, or type below.'
            )}
          </Notice>
        )}
        <Button
          className={reviewDock ? 'hidden' : 'w-full'}
          data-testid="commands-cheatsheet-btn"
          data-sarthi-id="assistant.commands"
          aria-expanded={showCheatSheet}
          onClick={() => setShowCheatSheet((v) => !v)}
        >
          {t('Kya bol sakte hain?', 'क्या बोल सकते हैं?', 'What can I say?')}
        </Button>
      </div>

      {showCheatSheet && (
        <div data-testid="commands-cheatsheet-drawer" className="max-h-72 shrink-0 space-y-3 overflow-y-auto border-b border-slate-200 p-3 dark:border-slate-700">
          {(commandCategories.length > 0 ? commandCategories : FIRST_COMMANDS).map((cat) => (
            <div key={cat.category} className="space-y-1">
              <p className="text-sm font-semibold">{cat.category}</p>
              {cat.commands.map((ex) => (
                <Button
                  key={ex}
                  className="w-full justify-start py-1 text-left font-normal"
                  onClick={() => {
                    setShowCheatSheet(false);
                    void onSendMessage(ex);
                  }}
                >
                  {ex}
                </Button>
              ))}
            </div>
          ))}
          <Button className="w-full" onClick={() => setShowCheatSheet(false)}>
            {t('List band karo', 'लिस्ट बंद करो', 'Close list')}
          </Button>
        </div>
      )}

      <div className="flex-1 space-y-3 overflow-y-auto p-3" aria-live="polite">
        {messages.length === 0 && (
          <div className="space-y-2.5">
            <p className="text-sm text-slate-700 dark:text-slate-300">
              {t(
                'Namaste! Boliye ya likhiye, ya neeche se shuru karein:',
                'नमस्ते! बोलिए या लिखिए, या नीचे से शुरू करें:',
                'Hello! Speak or type a command, or start with:'
              )}
            </p>
            <div className="flex flex-wrap gap-1.5" data-testid="assistant-empty-actions">
              {[
                { label: t('Aaj ki bikri', 'आज की बिक्री', "Today's sales"), cmd: "How much did I sell today?" },
                { label: t('Kam stock', 'कम स्टॉक', 'Low stock'), cmd: 'Which products are low in stock?' },
                { label: t('Kal ka andaza', 'कल का अनुमान', "Tomorrow's forecast"), cmd: "What are tomorrow's expected sales?" },
              ].map((qa) => (
                <button
                  key={qa.cmd}
                  type="button"
                  data-testid="assistant-quick-action"
                  onClick={() => void onSendMessage(qa.cmd)}
                  className="min-h-[44px] rounded-lg border border-slate-300 bg-slate-50 px-3 text-xs font-medium text-slate-800 hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700"
                >
                  {qa.label}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages.map((msg) => (
          <Fragment key={msg.id}>
            <p
              className={`whitespace-pre-wrap break-words rounded-lg p-3 ${
                msg.sender === 'user' ? 'ml-6 bg-brand-600 text-white' : 'mr-4 bg-slate-100 dark:bg-slate-800'
              }`}
            >
              <span className="sr-only">{msg.sender === 'user' ? t('Aap: ', 'आप: ', 'You: ') : 'Sarthi: '}</span>
              {msg.text}
            </p>
            {msg.id === purchaseDraftAfter && draftCard}
          </Fragment>
        ))}
        {clarifications.length > 0 && onSelectClarification && (
          <div data-testid="clarification-options" className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50 p-2.5 dark:border-amber-800 dark:bg-amber-950/30">
            <p className="text-xs font-medium text-amber-900 dark:text-amber-200">
              {t('Ek chunein:', 'एक चुनें:', 'Choose one:')}
            </p>
            {clarifications.map((opt) => (
              <Button
                key={opt.stable_id}
                data-testid={`clarify-opt-${opt.index}`}
                className="w-full justify-start text-left text-sm"
                onClick={() => void onSelectClarification(opt)}
              >
                {numbered(opt)}{opt.label}
              </Button>
            ))}
          </div>
        )}
        {!messages.some((msg) => msg.id === purchaseDraftAfter) && draftCard}
        <div ref={messagesEndRef} />
      </div>

      <div className="space-y-2 border-t border-slate-200 p-3 dark:border-slate-700">
        {voiceState === 'listening' && (
          <div className="flex items-center gap-2 rounded-lg bg-red-50 px-2.5 py-1.5 dark:bg-red-950/30" data-testid="mic-level-bar">
            <span className="text-xs font-medium text-red-700 dark:text-red-300">{t('Sun raha hoon', 'सुन रहा हूँ', 'Listening')}</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-red-200 dark:bg-red-900">
              <div className="h-full bg-red-600 transition-all duration-75 motion-reduce:transition-none" style={{ width: `${micLevel}%` }} />
            </div>
            <button
              type="button"
              onClick={discardVoiceCapture}
              className="text-xs font-medium text-red-700 underline dark:text-red-300"
            >
              {t('Roko', 'रोको', 'Discard')}
            </button>
          </div>
        )}
        <form onSubmit={(e) => void handleSubmit(e)} className="flex gap-2">
          <input
            type="text"
            data-agent-id="asistent-chat-input"
            data-sarthi-id="assistant.input"
            aria-label={t('Sarthi ko likhein', 'सारथी को लिखें', 'Message Sarthi')}
            placeholder={t('Yahan likhein', 'यहाँ लिखें', 'Type here')}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            className="min-h-[44px] w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 text-base dark:border-slate-600 dark:bg-slate-800"
          />
          <Button
            type="submit"
            tone="primary"
            className="px-3"
            data-agent-id="asistent-send-btn"
            data-sarthi-id="assistant.send"
            aria-label={t('Bhejo', 'भेजो', 'Send')}
            disabled={busy || !input.trim()}
          >
            <FiSend aria-hidden="true" />
          </Button>
        </form>
        <div className="flex items-center justify-between gap-2 text-sm text-slate-600 dark:text-slate-400">
          <span>{t('Rokne ke liye Esc do baar', 'रोकने के लिए Esc दो बार', 'Press Esc twice to stop')}</span>
          {messages.length > 0 && (
            <button
              type="button"
              data-agent-id="asistent-clear-chat"
              data-sarthi-id="assistant.clear"
              onClick={onClearChat}
              className="min-h-[44px] px-2 underline"
            >
              {t('Baatein mitao', 'बातें मिटाओ', 'Clear chat')}
            </button>
          )}
        </div>
      </div>
    </aside>
  );
}
