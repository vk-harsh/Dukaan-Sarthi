import {pick} from '../ui/kit';
import { normalizeUiLang, UI_LANGUAGES, type UILanguage } from '../i18n/strings';
import React, { useEffect, useState } from 'react';
import { FiCpu, FiDownload, FiHardDrive, FiKey, FiMic, FiMicOff, FiRefreshCw, FiShield, FiSmartphone, FiX } from 'react-icons/fi';
import { useAiConfig, useApi } from '../hooks/useApi';

export interface CapabilitiesSnapshot {
  hardware: {
    os_name: string;
    os_build: number;
    bitness: number;
    os_supported: boolean;
    cpu_model: string;
    cpu_cores: number;
    installed_ram_gb: number;
    available_ram_gb: number;
    free_disk_gb: number;
    disk_type: string;
    audio_input_count: number;
    installed_printers: string[];
    private_ipv4_list: string[];
    clock_sane: boolean;
    machine_code: string;
    unsupported_reason?: string | null;
  };
  license: {
    valid: boolean;
    plan: string;
    reason: string;
    is_trial: boolean;
    expires_at?: string | null;
  };
  resolved: {
    plan: string;
    plan_display_name: string;
    hardware_tier: 'S' | 'M' | 'L';
    hardware_label: 'Dhimi' | 'Theek' | 'Tez';
    hardware_reasons: string[];
    recommended_plan: string;
    recommended_shell: string;
    recommended_voice_model: string;
    duckdb_memory_limit: string;
    effective_features: Record<string, boolean>;
    warnings: string[];
  };
  setup_state: {
    completed: boolean;
    language: string;
    mode_choice?: string;
    data_source_choice?: string;
  };
  owner_switches?: Record<string, boolean>;
  wake_word_active?: boolean;
}

interface SetupAssistantProps {
  uiLang: UILanguage;
  submissionMode?: boolean;
  onClose?: () => void;
  onCapabilitiesUpdated?: (snap: CapabilitiesSnapshot) => void;
  onLanguageChange?: (lang: UILanguage) => void;
}

export const SetupAssistant: React.FC<SetupAssistantProps & { onAiConfigUpdated?: () => void }> = ({
  uiLang, submissionMode = true,
  onClose,
  onCapabilitiesUpdated,
  onLanguageChange,
  onAiConfigUpdated,
}) => {
  const t = (a: string, b: string, c: string) => pick(uiLang, a, b, c);
  const { request, client } = useApi();
  const { getAiConfig, setAiConfig, getOllamaStatus } = useAiConfig();
  const [aiProvider, setAiProvider] = useState<'local' | 'ollama' | 'gemini'>('local');
  const [configuredProvider, setConfiguredProvider] = useState<'local' | 'ollama' | 'gemini'>('local');
  const [strictOffline, setStrictOffline] = useState(false);
  const [ollamaAllowed, setOllamaAllowed] = useState(false);
  const [ollamaModel, setOllamaModel] = useState('');
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);
  const [ollamaStatusMsg, setOllamaStatusMsg] = useState<string | null>(null);
  const [ollamaChecking, setOllamaChecking] = useState(false);
  const [geminiKeyInput, setGeminiKeyInput] = useState('');
  const [maskedKey, setMaskedKey] = useState('');
  const [hasKey, setHasKey] = useState(false);
  const [snap, setSnap] = useState<CapabilitiesSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [language, setLanguage] = useState<UILanguage>(uiLang);
  const [modeChoice, setModeChoice] = useState<'keyboard' | 'voice' | 'all'>('keyboard');
  const [wakeWordEnabled, setWakeWordEnabled] = useState(false);
  const [dataSourceChoice, setDataSourceChoice] = useState<'fresh' | 'import' | 'demo'>('demo');
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [licenseInput, setLicenseInput] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedLanIp, setSelectedLanIp] = useState('');
  const [phoneGateway, setPhoneGateway] = useState<{
    enabled?: boolean;
    connected?: boolean;
    device_label?: string;
    mic_active?: boolean;
    pairing_url?: string;
    cert_fingerprint?: string;
    qr_svg?: string;
    firewall_note?: string;
  }>({});

  useEffect(() => {
    void getAiConfig()
      .then((cfg) => {
        setAiProvider(cfg.effective_provider || cfg.ai_provider || 'local');
        setConfiguredProvider(cfg.ai_provider || 'local');
        setOllamaModel(cfg.ollama_model || '');
        setStrictOffline(Boolean(cfg.strict_offline));
        setOllamaAllowed(Boolean(cfg.ollama_allowed));
        setHasKey(Boolean(cfg.has_key));
        setMaskedKey(cfg.masked_key || '');
      })
      .catch(() => {});
  }, [getAiConfig]);

  const handleCheckOllama = async () => {
    setOllamaChecking(true);
    setErrorMsg(null);
    setOllamaStatusMsg(null);
    try {
      const res = await getOllamaStatus(true);
      setOllamaAllowed(Boolean(res.allowed));
      setOllamaModels(res.eligible_models || []);
      if (res.preferred_model && !ollamaModel) {
        setOllamaModel(res.preferred_model);
      }
      if (!res.allowed) {
        setOllamaStatusMsg(t('Strict offline mode chalu hai — Ollama jaanch band hai.', 'स्ट्रिक्ट ऑफ़लाइन मोड चालू है — Ollama जाँच बंद है।', 'Strict offline mode is on — local Ollama discovery is blocked.'));
      } else if (res.available) {
        const cnt = (res.eligible_models || []).length;
        setOllamaStatusMsg(
          cnt > 0
            ? t(`Ollama taiyaar hai (${cnt} text model mile).`, `Ollama तैयार है (${cnt} टेक्स्ट मॉडल मिले)।`, `Local Ollama is running (${cnt} eligible text ${cnt === 1 ? 'model' : 'models'} found).`)
            : t('Ollama chal raha hai, par koi text model install nahi mila.', 'Ollama चल रहा है, पर कोई टेक्स्ट मॉडल इंस्टॉल नहीं मिला।', 'Local Ollama is running, but no eligible text model is installed.')
        );
      } else {
        setOllamaStatusMsg(t('Local Ollama nahi mila (127.0.0.1:11434). App built-in offline commands par chalta rahega.', 'लोकल Ollama नहीं मिला (127.0.0.1:11434)। ऐप बिल्ट-इन ऑफ़लाइन कमांड से चलता रहेगा।', 'Local Ollama is not running on 127.0.0.1:11434. Built-in offline commands keep working.'));
      }
    } catch (e) {
      setOllamaStatusMsg(e instanceof Error ? e.message : t('Ollama check nahi ho saka.', 'Ollama जाँच नहीं हो सकी।', 'Could not check local Ollama.'));
    } finally {
      setOllamaChecking(false);
    }
  };

  const handleSaveAiConfig = async (
    provider: 'local' | 'ollama' | 'gemini',
    opts?: { clearKey?: boolean; model?: string; strict?: boolean },
  ) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const api = (window as unknown as { dukaanAPI?: { setAiKey?: (k: string) => Promise<unknown> } }).dukaanAPI;
      if (opts?.clearKey) {
        if (api?.setAiKey) await api.setAiKey('');
        const res = await setAiConfig({ ai_provider: 'local', clear_key: true });
        setAiProvider(res.effective_provider);
        setConfiguredProvider(res.ai_provider);
        setHasKey(res.has_key);
        setMaskedKey(res.masked_key);
        setGeminiKeyInput('');
        setStatusMsg(t('Chaabi hata di','कुंजी हटा दी','Key removed'));
      } else {
        const payload: {
          ai_provider: 'local' | 'ollama' | 'gemini';
          api_key?: string;
          ollama_model?: string;
          strict_offline?: boolean;
        } = { ai_provider: provider };
        if (opts?.model !== undefined) payload.ollama_model = opts.model;
        else if (provider === 'ollama' && ollamaModel) payload.ollama_model = ollamaModel;
        if (opts?.strict !== undefined) payload.strict_offline = opts.strict;
        if (geminiKeyInput.trim()) {
          payload.api_key = geminiKeyInput.trim();
          if (api?.setAiKey) await api.setAiKey(geminiKeyInput.trim());
        }
        const res = await setAiConfig(payload);
        setAiProvider(res.effective_provider);
        setConfiguredProvider(res.ai_provider);
        setOllamaModel(res.ollama_model || '');
        setStrictOffline(Boolean(res.strict_offline));
        setOllamaAllowed(Boolean(res.ollama_allowed));
        setHasKey(res.has_key);
        setMaskedKey(res.masked_key);
        setGeminiKeyInput('');
        setStatusMsg(
          res.effective_provider === 'gemini'
            ? t('Gemini chalu hai','Gemini चालू है','Gemini is active')
            : res.effective_provider === 'ollama'
              ? t('Local Ollama chalu hai (sirf isi computer par, read-only).','लोकल Ollama चालू है (सिर्फ़ इसी कंप्यूटर पर, रीड-ओनली)।','Local Ollama is active (loopback only, read-only).')
              : t('Sawaal isi computer par rahenge','सवाल इसी कंप्यूटर पर रहेंगे','Questions stay on this computer')
        );
      }
      onAiConfigUpdated?.();
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    }
  };

  const loadCaps = async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await request<CapabilitiesSnapshot & { success: boolean; submission_mode?: boolean }>('get', '/api/system/capabilities');
      setSnap(res);
      const effectiveSub = typeof res.submission_mode === 'boolean' ? res.submission_mode : submissionMode;
      if (res.hardware?.private_ipv4_list?.length && !selectedLanIp) {
        setSelectedLanIp(res.hardware.private_ipv4_list[0]);
      }
      if (!effectiveSub) {
        const pm = await request<typeof phoneGateway & { success: boolean }>('get', '/api/phone-mic/status').catch(() => null);
        if (pm) setPhoneGateway((prev) => ({ ...prev, ...pm }));
      }
      setLanguage(normalizeUiLang(res.setup_state?.language ?? uiLang));
      const curMode = res.setup_state?.mode_choice;
      if (curMode === 'keyboard' || curMode === 'voice' || curMode === 'all') {
        setModeChoice(curMode);
      } else {
        setModeChoice(res.resolved.effective_features.voice_pc ? 'voice' : 'keyboard');
      }
      setWakeWordEnabled(Boolean(res.owner_switches?.wake_word_enabled));
      onCapabilitiesUpdated?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not check computer capabilities');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCaps();
  }, []);

  const handleSaveSetup = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await request<CapabilitiesSnapshot & { success: boolean }>('post', '/api/system/setup', {
        completed: true,
        language,
        mode_choice: modeChoice,
        data_source_choice: dataSourceChoice,
        wake_word_enabled: modeChoice === 'keyboard' ? false : wakeWordEnabled,
      });
      setSnap(res);
      setWakeWordEnabled(Boolean(res.owner_switches?.wake_word_enabled));
      setStatusMsg(t('Pasand rakh li','पसंद रख ली','Preferences saved'));
      onLanguageChange?.(language);
      onCapabilitiesUpdated?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save setup');
    }
  };

  const handleToggleVoice = async (enable: boolean) => {
    setErrorMsg(null);
    try {
      const res = await request<CapabilitiesSnapshot & { success: boolean }>('post', '/api/system/setup', {
        completed: true,
        mode_choice: enable ? 'voice' : 'keyboard',
        owner_switches: { voice_enabled: enable },
      });
      setSnap(res);
      setModeChoice(enable ? 'voice' : 'keyboard');
      setWakeWordEnabled(Boolean(res.owner_switches?.wake_word_enabled));
      setStatusMsg(enable ? t('Mic chalu hai','माइक चालू है','Microphone is on') : t('Mic band hai','माइक बंद है','Microphone is off'));
      onCapabilitiesUpdated?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to toggle voice');
    }
  };

  const handleToggleWakeWord = async (enable: boolean) => {
    setErrorMsg(null);
    try {
      const res = await request<CapabilitiesSnapshot & { success: boolean }>('post', '/api/system/setup', {
        completed: true,
        wake_word_enabled: enable,
      });
      setSnap(res);
      const saved = Boolean(res.owner_switches?.wake_word_enabled);
      setWakeWordEnabled(saved);
      setStatusMsg(
        saved
          ? t(
              'Local "Sarthi" wake word ON! Bas "Sarthi" bolein -> neeli border light aur chime ke baad apna command bolein.',
              'लोकल "Sarthi" वेक वर्ड चालू है! बस "Sarthi" बोलें -> नीली बॉर्डर और आवाज़ के बाद अपना निर्देश बोलें।',
              'Local "Sarthi" wake word is ON. Say "Sarthi", wait for the blue border and chime, then speak.'
            )
          : t('Awaaz se jagana band hai','आवाज़ से जगाना बंद है','Wake word is off')
      );
      onCapabilitiesUpdated?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to toggle wake word');
    }
  };

  const handleActivateLicense = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const parsed = JSON.parse(licenseInput);
      const res = await request<CapabilitiesSnapshot & { success: boolean }>('post', '/api/license/activate', parsed);
      setSnap(res);
      setStatusMsg(`Licence activated: ${res.resolved.plan_display_name}`);
      onCapabilitiesUpdated?.(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Invalid offline licence JSON');
    }
  };

  const handleDownloadSupportZip = async () => {
    setErrorMsg(null);
    try {
      const resp = await client.get('/api/system/support-report', { responseType: 'blob' });
      const blob = new Blob([resp.data], { type: 'application/zip' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'dukaan_sarthi_support_report.zip';
      a.click();
      URL.revokeObjectURL(url);
      setStatusMsg('Support report zip exported (customer PII excluded).');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Support report export failed');
    }
  };

  const handleStartPhoneMic = async () => {
    setErrorMsg(null);
    if (!selectedLanIp) {
      setErrorMsg('No private Wi-Fi / Hotspot IPv4 found. Turn on Mobile Hotspot first.');
      return;
    }
    try {
      const res = await request<typeof phoneGateway & { success: boolean }>('post', '/api/phone-mic/start', {
        bind_ip: selectedLanIp,
        port: 8443,
      });
      setPhoneGateway(res);
      setStatusMsg(`Phone Mic Gateway started on https://${selectedLanIp}:8443`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start Phone Mic Gateway');
    }
  };

  const handleDisconnectPhone = async () => {
    try {
      await request('post', '/api/phone-mic/disconnect');
      setPhoneGateway((prev) => ({ ...prev, connected: false, device_label: undefined }));
      setStatusMsg('Phone disconnected (token revoked).');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to disconnect phone');
    }
  };

  const handleStopPhoneMic = async () => {
    try {
      await request('post', '/api/phone-mic/stop');
      setPhoneGateway({ enabled: false, connected: false, mic_active: false });
      setStatusMsg('Phone Mic Gateway turned OFF.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to stop Phone Mic Gateway');
    }
  };

  if (loading && !snap) {
    return <div className="p-6 text-sm text-slate-600 dark:text-slate-300">{t('Computer ki jaanch ho rahi hai…','कंप्यूटर की जाँच हो रही है…','Checking this computer…')}</div>;
  }

  const hwLabel = (label: CapabilitiesSnapshot['resolved']['hardware_label']) =>
    uiLang === 'en' ? ({ Dhimi: 'Basic', Theek: 'Good', Tez: 'Fast' }[label] ?? label) : label;

  return (
    <div className="space-y-4 rounded-2xl border border-blue-200/70 bg-white/80 p-5 shadow-sm dark:border-blue-900/60 dark:bg-slate-900/80">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
              {t('Computer ki jaanch','कंप्यूटर की जाँच','Computer check')}
          </h2>
          <p className="text-base text-slate-600 dark:text-slate-300">
              {t('Bhasha aur kaam karne ka tareeka chunein.','भाषा और काम करने का तरीका चुनें।','Choose your language and how you want to work.')}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button" style={{ minHeight: 44 }}
            onClick={loadCaps}
            className="inline-flex items-center gap-1 rounded-lg border border-blue-200 px-3 py-1.5 text-base font-medium text-blue-700 hover:bg-blue-50 dark:border-blue-800 dark:text-blue-300"
          >
            <FiRefreshCw className="h-3.5 w-3.5" /> {t('Phir jaanchein','फिर जाँचें','Check again')}
          </button>
          {onClose && (
            <button type="button" style={{ minHeight: 44 }} onClick={onClose} aria-label="Close setup" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
              <FiX className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {snap && (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-base font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiCpu className="h-4 w-4" /> {t('Computer ki raftaar','कंप्यूटर की रफ़्तार','Computer speed')}
              </div>
              <div className="mt-1 text-xl font-bold text-slate-900 dark:text-white">
              {hwLabel(snap.resolved.hardware_label)}
              </div>
              <ul className="mt-1 space-y-0.5 text-base text-slate-600 dark:text-slate-300">
              {snap.hardware.installed_ram_gb} GB RAM
              </ul>
            </div>

            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-base font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiShield className="h-4 w-4" /> {t('Kaam ka tareeka','काम का तरीका','Work mode')}
              </div>
              {submissionMode ? (
                <>
                  <div className="mt-1 text-base font-bold text-slate-900 dark:text-white">
              {t('Sirf salaah','सिर्फ़ सलाह','Offline guide')}
                  </div>
                  <p className="mt-1 text-base text-slate-600 dark:text-slate-300">
              {t('Is computer par bina internet kaam kar sakte hain.','इस कंप्यूटर पर बिना इंटरनेट काम कर सकते हैं।','Works fully offline on this computer.')}
                  </p>
                </>
              ) : (
                <>
                  <div className="mt-1 text-base font-bold text-slate-900 dark:text-white">{snap.resolved.plan_display_name}</div>
                  <p className="mt-1 text-base text-slate-600 dark:text-slate-300">{snap.license.reason}</p>
                  <p className="mt-1 text-[11px] text-slate-500">Recommended: {snap.resolved.recommended_plan.toUpperCase()} ({snap.resolved.recommended_shell})</p>
                </>
              )}
            </div>

            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-base font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiHardDrive className="h-4 w-4" /> {t('Awaaz','आवाज़','Voice')}
              </div>
              <div className="mt-1 text-base font-bold text-slate-900 dark:text-white">
              {snap.resolved.effective_features.voice_pc?t('Mic chalu','माइक चालू','Mic on'):t('Mic band','माइक बंद','Mic off')}
              </div>
              
              <button
                type="button" style={{ minHeight: 44 }}
                onClick={() => handleToggleVoice(!snap.resolved.effective_features.voice_pc)}
                className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-2.5 py-1 text-base font-medium text-white hover:bg-blue-700"
              >
                {snap.resolved.effective_features.voice_pc ? <><FiMicOff className="h-3.5 w-3.5" /> {t('Mic band karein','माइक बंद करें','Turn mic off')}</> : <><FiMic className="h-3.5 w-3.5" /> {t('Mic chalu karein','माइक चालू करें','Turn mic on')}</>}
              </button>

              <label className="mt-2.5 flex items-start gap-2 rounded-lg border border-blue-200/70 bg-white/70 p-2 text-[11px] dark:border-blue-800/60 dark:bg-slate-900/50">
                <input
                  type="checkbox"
                  data-testid="wake-word-toggle"
                  disabled={!snap.resolved.effective_features.voice_pc}
                  checked={snap.resolved.effective_features.voice_pc && wakeWordEnabled}
                  onChange={(e) => void handleToggleWakeWord(e.target.checked)}
                  className="mt-0.5 rounded border-blue-300 text-blue-600 focus:ring-blue-500 disabled:opacity-50"
                />
                <span>
                  <strong className="block text-slate-800 dark:text-slate-100">
              {t('Sarthi bolkar shuru karein','सारथी बोलकर शुरू करें','Start Sarthi by voice')}
                  </strong>
                  <span className="text-slate-500 dark:text-slate-400">
                    {snap.resolved.effective_features.voice_pc
              ? t('Neeli lakeer dikhe toh bolein.','नीली रेखा दिखे तो बोलें।','Speak when you see the blue border.')
              : t('Pehle mic chalu karein.','पहले माइक चालू करें।','Turn on the mic first.')}
                  </span>
                </span>
              </label>
            </div>
          </div>

          {snap.resolved.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-base text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
              {snap.resolved.warnings.map((w, i) => <div key={i}>⚠ {w}</div>)}
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block text-base font-semibold text-slate-700 dark:text-slate-200">{t('1. Bhasha','1. भाषा','1. Language')}</label>
              <div className="mt-1.5 flex flex-wrap gap-2" role="group" aria-label={t('1. Bhasha','1. भाषा','1. Language')}>
                {UI_LANGUAGES.map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    style={{ minHeight: 44 }}
                    data-sarthi-id={`setup.lang.${lang}`}
                    aria-pressed={language === lang}
                    onClick={() => {
                      setLanguage(lang);
                      onLanguageChange?.(lang);
                    }}
                    className={`rounded-lg px-3 py-1.5 text-base font-medium border ${language === lang ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                  >
                    {lang === 'hinglish' ? 'Hinglish' : lang === 'en' ? 'English' : 'हिन्दी'}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-base font-semibold text-slate-700 dark:text-slate-200">{t('2. Kaise chalana hai?','2. कैसे चलाना है?','2. How to use?')}</label>
              <div className="mt-1.5 flex flex-wrap gap-2">
                <button
                  type="button" style={{ minHeight: 44 }}
                  onClick={() => setModeChoice('keyboard')}
                  className={`rounded-lg px-3 py-1.5 text-base font-medium border ${modeChoice === 'keyboard' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  {t('Mouse aur keyboard','माउस और कीबोर्ड','Mouse & keyboard')}
                </button>
                <button
                  type="button" style={{ minHeight: 44 }}
                  onClick={() => setModeChoice('voice')}
                  className={`rounded-lg px-3 py-1.5 text-base font-medium border ${modeChoice === 'voice' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  {t('Awaaz bhi','आवाज़ भी','With voice')}
                </button>
                <button
                  type="button" style={{ minHeight: 44 }}
                  onClick={() => setModeChoice('all')}
                  className={`rounded-lg px-3 py-1.5 text-base font-medium border ${modeChoice === 'all' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  {t('Sabhi','सभी','All')}
                </button>
              </div>
            </div>

            <div>
              <label className="block text-base font-semibold text-slate-700 dark:text-slate-200">{t('3. Shuruaat','3. शुरुआत','3. Starting point')}</label>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {(['demo', 'import', 'fresh'] as const).map((src) => (
                  <button
                    key={src}
                    type="button" style={{ minHeight: 44 }}
                    onClick={() => setDataSourceChoice(src)}
                    className={`rounded-lg px-3 py-1.5 text-base font-medium border ${dataSourceChoice === src ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                  >
                    {src === 'demo' ? t('Namuna','नमूना','Sample data') : src === 'import' ? 'Tally / Excel' : t('Bilkul naya','बिल्कुल नया','Start fresh')}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <div className="flex flex-wrap gap-2">
              <button
                type="button" style={{ minHeight: 44 }}
                onClick={handleSaveSetup}
                className="rounded-xl bg-blue-600 px-4 py-2 text-base font-semibold text-white hover:bg-blue-700"
              >
                {t('Pasand rakhein','पसंद रखें','Save preferences')}
              </button>
              <button
                type="button" style={{ minHeight: 44 }}
                onClick={() => setShowAdvanced(!showAdvanced)}
                className="rounded-xl border border-slate-300 px-3 py-2 text-base font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
              >
              {showAdvanced?t('Kam dikhayein','कम दिखाएँ','Show less'):t('Aur jaankari','और जानकारी','More details')}
              </button>
              <button
                type="button" style={{ minHeight: 44 }}
                onClick={handleDownloadSupportZip}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-base font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
              >
                <FiDownload className="h-3.5 w-3.5" /> {t('Madad ke liye report banayein','मदद के लिए रिपोर्ट बनाएँ','Create support report')}
              </button>
            </div>
            <span className="text-base font-mono text-slate-500">{t('Computer number','कंप्यूटर नंबर','Computer ID')} {snap.hardware.machine_code}</span>
          </div>

          {showAdvanced && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-base dark:border-slate-800 dark:bg-slate-950/60">
              <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
                <div>OS: {snap.hardware.os_name} Build {snap.hardware.os_build} ({snap.hardware.bitness}-bit)</div>
                <div>RAM: {snap.hardware.available_ram_gb} / {snap.hardware.installed_ram_gb} GB free</div>
                <div>Disk: {snap.hardware.free_disk_gb} GB ({snap.hardware.disk_type})</div>
                <div>Mic / Printers: {snap.hardware.audio_input_count} / {snap.hardware.installed_printers.length}</div>
              </div>
              {!submissionMode && (
                <div className="space-y-1.5">
                  <label className="flex items-center gap-1 font-semibold text-slate-700 dark:text-slate-200">
                    <FiKey className="h-3.5 w-3.5" /> Offline Licence Activation (Paste `.lic` JSON)
                  </label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={licenseInput}
                      onChange={(e) => setLicenseInput(e.target.value)}
                      placeholder='{"payload":{"plan":"pro",...},"signature":"..."}'
                      className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-base dark:border-slate-700 dark:bg-slate-900"
                    />
                    <button
                      type="button" style={{ minHeight: 44 }}
                      onClick={handleActivateLicense}
                      className="rounded-lg bg-slate-800 px-3 py-1.5 text-base font-medium text-white hover:bg-slate-700"
                    >
                      Activate
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {statusMsg && <div className="rounded-lg bg-emerald-50 p-2 text-base text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">{statusMsg}</div>}
          {errorMsg && <div className="rounded-lg bg-rose-50 p-2 text-base text-rose-800 dark:bg-rose-950/40 dark:text-rose-300">{errorMsg}</div>}

          {/* 3-Way AI Switch: Built-in Offline vs Optional Local Ollama vs Optional Gemini AI */}
          <div
            data-testid="ai-provider-settings-card"
            className="rounded-xl border border-blue-200 bg-blue-50/50 p-3 text-base space-y-3 dark:border-blue-800/40 dark:bg-slate-900/60"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-slate-800 dark:text-slate-100">
                <FiKey className="h-4 w-4 text-blue-600 shrink-0" />
                <span>{t('Sawaal kahan bhejein?','सवाल कहाँ भेजें?','Assistant AI engine')}</span>
              </div>
              <span
                data-testid="ai-provider-active-badge"
                className={`rounded-full px-2.5 py-0.5 text-xs font-bold ${
                  aiProvider === 'gemini'
                    ? 'bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-200'
                    : aiProvider === 'ollama'
                      ? 'bg-blue-100 text-blue-800 dark:bg-blue-950/60 dark:text-blue-200'
                      : 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-200'
                }`}
              >
                {aiProvider === 'gemini'
                  ? 'Gemini AI'
                  : aiProvider === 'ollama'
                    ? t('Local Ollama', 'लोकल Ollama', 'Local Ollama')
                    : t('Isi computer par', 'इसी कंप्यूटर पर', 'On this computer')}
              </span>
            </div>

            <p className="text-sm text-slate-600 dark:text-slate-300">
              {submissionMode
                ? t(
                    'Submission mode chalu hai — kisi bhi AI model ko call nahi jaayegi.',
                    'सबमिशन मोड चालू है — किसी भी AI मॉडल को कॉल नहीं जाएगी।',
                    'Submission mode is active — zero AI model calls are permitted.'
                  )
                : strictOffline
                  ? t(
                      'Strict offline mode chalu hai — sirf built-in commands chalenge (Ollama discovery bhi band hai).',
                      'स्ट्रिक्ट ऑफ़लाइन मोड चालू है — सिर्फ़ बिल्ट-इन कमांड चलेंगे (Ollama जाँच भी बंद है)।',
                      'Strict offline mode is active — built-in commands only (Ollama discovery is also blocked).'
                    )
                  : t(
                      'Default: built-in offline commands (0 model calls). Ollama sirf aapke isi computer (127.0.0.1:11434) par read-only chalta hai. Gemini sirf key aur online mode mein chalta hai.',
                      'डिफ़ॉल्ट: बिल्ट-इन ऑफ़लाइन कमांड (0 मॉडल कॉल)। Ollama सिर्फ़ इसी कंप्यूटर (127.0.0.1:11434) पर रीड-ओनली चलता है। Gemini सिर्फ़ कुंजी और ऑनलाइन मोड में चलता है।',
                      'Default: built-in offline commands (0 model calls). Optional Ollama runs read-only on this computer (127.0.0.1:11434). Gemini runs only with your key and online mode.'
                    )}
            </p>

            <div className="flex flex-wrap items-center gap-2" role="group" aria-label={t('AI engine chunein', 'AI इंजन चुनें', 'Choose AI engine')}>
              <button
                type="button" style={{ minHeight: 44 }}
                data-testid="ai-choice-local"
                aria-pressed={configuredProvider === 'local'}
                onClick={() => void handleSaveAiConfig('local')}
                className={`rounded-lg px-3 py-1.5 text-sm font-semibold border ${
                  configuredProvider === 'local'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-white text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-700'
                }`}
              >
                {t('Isi computer par', 'इसी कंप्यूटर पर', 'On this computer')}
              </button>
              {!submissionMode && (
                <button
                  type="button" style={{ minHeight: 44 }}
                  data-testid="ai-choice-ollama"
                  aria-pressed={configuredProvider === 'ollama'}
                  disabled={strictOffline}
                  onClick={() => void handleSaveAiConfig('ollama')}
                  className={`rounded-lg px-3 py-1.5 text-sm font-semibold border disabled:opacity-50 disabled:cursor-not-allowed ${
                    configuredProvider === 'ollama'
                      ? 'bg-blue-600 text-white border-blue-600'
                      : 'bg-white text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-700'
                  }`}
                >
                  {t('Local Ollama (optional)', 'लोकल Ollama (वैकल्पिक)', 'Local Ollama (optional)')}
                </button>
              )}
              <button
                type="button" style={{ minHeight: 44 }}
                data-testid="ai-choice-gemini"
                aria-pressed={configuredProvider === 'gemini'}
                disabled={submissionMode || strictOffline}
                onClick={() => void handleSaveAiConfig('gemini')}
                className={`rounded-lg px-3 py-1.5 text-sm font-semibold border disabled:opacity-50 disabled:cursor-not-allowed ${
                  configuredProvider === 'gemini'
                    ? 'bg-indigo-600 text-white border-indigo-600'
                    : 'bg-white text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-700'
                }`}
              >
                Gemini AI
              </button>
              {!submissionMode && (
                <button
                  type="button" style={{ minHeight: 44 }}
                  data-testid="strict-offline-toggle"
                  aria-pressed={strictOffline}
                  onClick={() => void handleSaveAiConfig(strictOffline ? configuredProvider : 'local', { strict: !strictOffline })}
                  className={`rounded-lg px-3 py-1.5 text-sm font-medium border ${
                    strictOffline
                      ? 'bg-slate-900 text-white border-slate-900 dark:bg-slate-100 dark:text-slate-900'
                      : 'bg-white text-slate-700 border-slate-300 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-700'
                  }`}
                >
                  {strictOffline
                    ? t('Strict offline: ON', 'स्ट्रिक्ट ऑफ़लाइन: चालू', 'Strict offline: ON')
                    : t('Strict offline: OFF', 'स्ट्रिक्ट ऑफ़लाइन: बंद', 'Strict offline: OFF')}
                </button>
              )}
            </div>

            {/* Optional Local Ollama Check & Model Picker (no auto-polling!) */}
            {!submissionMode && (
              <div className="space-y-2 rounded-lg border border-slate-200 bg-white/80 p-2.5 dark:border-slate-700 dark:bg-slate-950/50">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button" style={{ minHeight: 44 }}
                    data-testid="ollama-check-btn"
                    disabled={ollamaChecking || strictOffline || !ollamaAllowed}
                    onClick={() => void handleCheckOllama()}
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
                  >
                    {ollamaChecking
                      ? t('Jaanch rahe hain…', 'जाँच रहे हैं…', 'Checking…')
                      : t('Local Ollama jaanchein', 'लोकल Ollama जाँचें', 'Check local Ollama')}
                  </button>
                  <select
                    aria-label={t('Ollama model chunein', 'Ollama मॉडल चुनें', 'Select local Ollama model')}
                    data-testid="ollama-model-select"
                    disabled={strictOffline || ollamaModels.length === 0}
                    value={ollamaModel}
                    onChange={(e) => {
                      const nextModel = e.target.value;
                      setOllamaModel(nextModel);
                      if (configuredProvider === 'ollama') {
                        void handleSaveAiConfig('ollama', { model: nextModel });
                      }
                    }}
                    style={{ minHeight: 44 }}
                    className="min-w-[180px] flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                  >
                    <option value="">
                      {ollamaModels.length === 0
                        ? t('Auto (qwen2.5:3b pasand)', 'ऑटो (qwen2.5:3b पसंदीदा)', 'Auto (prefers qwen2.5:3b)')
                        : t('Auto chunein', 'ऑटो चुनें', 'Auto-select preferred')}
                    </option>
                    {ollamaModels.map((m) => (
                      <option key={m} value={m}>{m}</option>
                    ))}
                  </select>
                </div>
                {ollamaStatusMsg && (
                  <p data-testid="ollama-status-text" className="text-sm text-slate-700 dark:text-slate-300">
                    {ollamaStatusMsg}
                  </p>
                )}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2">
              <input
                type="password"
                data-testid="gemini-api-key-input"
                value={geminiKeyInput}
                onChange={(e) => setGeminiKeyInput(e.target.value)}
                placeholder={hasKey ? maskedKey : t('Gemini ki chaabi daalein','Gemini की कुंजी डालें','Enter Gemini API key')}
                style={{ minHeight: 44 }}
                className="flex-1 min-w-[200px] rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
              />
              <button
                type="button" style={{ minHeight: 44 }}
                disabled={submissionMode || strictOffline}
                onClick={() => void handleSaveAiConfig('gemini')}
                className="rounded-lg bg-blue-600 hover:bg-blue-700 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50"
              >
                {t('Gemini chalu karein','Gemini चालू करें','Enable Gemini')}
              </button>
              {hasKey && (
                <button
                  type="button" style={{ minHeight: 44 }}
                  onClick={() => void handleSaveAiConfig('local', { clearKey: true })}
                  className="rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-sm font-semibold text-rose-700 hover:bg-rose-100 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200"
                >
                  {t('Chaabi hatayein','कुंजी हटाएँ','Remove key')}
                </button>
              )}
            </div>
          </div>

          {/* Phase 15 G2/G3: Phone as Microphone (Hidden in SUBMISSION_MODE=1) */}
          {!submissionMode && (
          <div className="rounded-xl border border-slate-200 bg-white/70 p-3 text-base dark:border-slate-700 dark:bg-slate-900/60 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-slate-800 dark:text-slate-100">
                <FiSmartphone className="h-4 w-4 text-blue-600" />
                <span>Phone as Microphone (Wi-Fi / Hotspot, Default OFF)</span>
                {phoneGateway.connected && (
                  <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-bold text-emerald-800">
                    Phone connected ({phoneGateway.device_label || 'Mobile'})
                  </span>
                )}
                {phoneGateway.mic_active && (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-bold text-amber-800">
                    MIC ACTIVE
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {snap.hardware.private_ipv4_list.length > 0 && (
                  <select
                    aria-label="Private LAN IP for Phone Mic"
                    value={selectedLanIp}
                    onChange={(e) => setSelectedLanIp(e.target.value)}
                    className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-base dark:border-slate-700 dark:bg-slate-900"
                  >
                    {snap.hardware.private_ipv4_list.map((ip) => (
                      <option key={ip} value={ip}>{ip}</option>
                    ))}
                  </select>
                )}
                {!phoneGateway.enabled ? (
                  <button
                    type="button" style={{ minHeight: 44 }}
                    disabled={!snap.resolved.effective_features.phone_mic}
                    onClick={handleStartPhoneMic}
                    className="rounded-lg bg-blue-600 px-3 py-1.5 font-semibold text-white disabled:opacity-50"
                  >
                    Enable Phone Mic
                  </button>
                ) : (
                  <>
                    {phoneGateway.connected && (
                      <button
                        type="button" style={{ minHeight: 44 }}
                        onClick={handleDisconnectPhone}
                        className="rounded-lg bg-amber-600 px-2.5 py-1 font-semibold text-white"
                      >
                        {t('Phone hatao', 'फ़ोन हटाएँ', 'Disconnect phone')}
                      </button>
                    )}
                    <button
                      type="button" style={{ minHeight: 44 }}
                      onClick={handleStopPhoneMic}
                      className="rounded-lg bg-rose-600 px-2.5 py-1 font-semibold text-white"
                    >
                      Turn OFF
                    </button>
                  </>
                )}
              </div>
            </div>
            {!snap.resolved.effective_features.phone_mic && (
              <p className="text-[11px] text-slate-500">Available on Plus / Pro plans with Voice enabled.</p>
            )}
            {phoneGateway.enabled && phoneGateway.qr_svg && (
              <div className="flex flex-col sm:flex-row items-center gap-4 pt-2 border-t border-slate-200 dark:border-slate-700">
                <img
                  src={`data:image/svg+xml;utf8,${encodeURIComponent(phoneGateway.qr_svg)}`}
                  alt="Phone Mic Pairing QR Code"
                  className="h-32 w-32 rounded-lg border border-slate-200 bg-white p-1"
                />
                <div className="space-y-1 text-[11px] text-slate-600 dark:text-slate-300">
                  <div><strong>1.</strong> {t('Phone browser se QR scan karein (`https` self-signed prompt par Advanced -> Proceed dabayein).', 'फ़ोन ब्राउज़र से QR स्कैन करें (https चेतावनी पर Advanced -> Proceed दबाएँ)।', 'Scan the QR code from your phone browser (accept the local HTTPS warning).')}</div>
                  <div><strong>2.</strong> Cert SHA-256 Fingerprint: <code className="break-all font-mono text-[10px]">{phoneGateway.cert_fingerprint}</code></div>
                  <div><strong>3.</strong> {t('No Wi-Fi router? Windows Mobile Hotspot ON karein ya Phone Hotspot se connect karke private IP chunein. Windows Firewall mein sirf Private networks allow karein.', 'वाई-फ़ाई राउटर नहीं है? Windows Mobile Hotspot चालू करें या फ़ोन हॉटस्पॉट से जुड़कर निजी IP चुनें।', 'No Wi-Fi router? Turn on Windows Mobile Hotspot or connect via phone hotspot and select its private IP. Allow Private networks only in Windows Firewall.')}</div>
                </div>
              </div>
            )}
          </div>
          )}
        </>
      )}
    </div>
  );
};
