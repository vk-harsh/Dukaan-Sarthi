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
  submissionMode?: boolean;
  onClose?: () => void;
  onCapabilitiesUpdated?: (snap: CapabilitiesSnapshot) => void;
}

export const SetupAssistant: React.FC<SetupAssistantProps & { onAiConfigUpdated?: () => void }> = ({
  submissionMode = true,
  onClose,
  onCapabilitiesUpdated,
  onAiConfigUpdated,
}) => {
  const { request, client } = useApi();
  const { getAiConfig, setAiConfig } = useAiConfig();
  const [aiProvider, setAiProvider] = useState<'local' | 'gemini'>('local');
  const [geminiKeyInput, setGeminiKeyInput] = useState('');
  const [maskedKey, setMaskedKey] = useState('');
  const [hasKey, setHasKey] = useState(false);
  const [snap, setSnap] = useState<CapabilitiesSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [language, setLanguage] = useState('hinglish');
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
        setHasKey(Boolean(cfg.has_key));
        setMaskedKey(cfg.masked_key || '');
      })
      .catch(() => {});
  }, [getAiConfig]);

  const handleSaveAiConfig = async (provider: 'local' | 'gemini', clearKey = false) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const api = (window as unknown as { dukaanAPI?: { setAiKey?: (k: string) => Promise<unknown> } }).dukaanAPI;
      if (clearKey) {
        if (api?.setAiKey) await api.setAiKey('');
        const res = await setAiConfig({ ai_provider: 'local', clear_key: true });
        setAiProvider(res.effective_provider);
        setHasKey(res.has_key);
        setMaskedKey(res.masked_key);
        setGeminiKeyInput('');
        setStatusMsg('Gemini key cleared. Switched to Local Offline mode.');
      } else {
        const payload: { ai_provider: 'local' | 'gemini'; api_key?: string } = { ai_provider: provider };
        if (geminiKeyInput.trim()) {
          payload.api_key = geminiKeyInput.trim();
          if (api?.setAiKey) await api.setAiKey(geminiKeyInput.trim());
        }
        const res = await setAiConfig(payload);
        setAiProvider(res.effective_provider);
        setHasKey(res.has_key);
        setMaskedKey(res.masked_key);
        setGeminiKeyInput('');
        setStatusMsg(
          res.effective_provider === 'gemini'
            ? 'Gemini AI enabled (BYOK). Safe fallback to Local Offline stays active.'
            : 'Local Offline mode saved (0 cloud calls).'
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
      setLanguage(res.setup_state?.language || 'hinglish');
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
      setStatusMsg('Settings saved! Computer profile & active features updated.');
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
      setStatusMsg(enable ? 'Voice mode enabled (lazy load on mic click).' : 'Voice switched OFF; memory freed.');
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
          ? 'Local "Sarthi" wake word ON! Bas "Sarthi" bolein -> neeli border light aur chime ke baad apna command bolein.'
          : 'Local Wake Word switched OFF.'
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
    return <div className="p-6 text-sm text-slate-600 dark:text-slate-300">Computer check chal raha hai...</div>;
  }

  return (
    <div className="space-y-4 rounded-2xl border border-blue-200/70 bg-white/80 p-5 shadow-sm backdrop-blur dark:border-blue-900/60 dark:bg-slate-900/80">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-white">
            {submissionMode ? 'Computer Check & Setup (Recommendation Only)' : 'Computer aur Plan Setup'}
          </h2>
          <p className="text-xs text-slate-600 dark:text-slate-300">
            Apne PC ki speed ke hisaab se best offline mode chunein (100% local, no internet needed)
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={loadCaps}
            className="inline-flex items-center gap-1 rounded-lg border border-blue-200 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50 dark:border-blue-800 dark:text-blue-300"
          >
            <FiRefreshCw className="h-3.5 w-3.5" /> Re-check PC
          </button>
          {onClose && (
            <button type="button" onClick={onClose} aria-label="Close setup" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100">
              <FiX className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {snap && (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiCpu className="h-4 w-4" /> Computer Speed Check
              </div>
              <div className="mt-1 text-xl font-bold text-slate-900 dark:text-white">
                {snap.resolved.hardware_label} <span className="text-sm font-normal text-slate-500">(Tier {snap.resolved.hardware_tier})</span>
              </div>
              <ul className="mt-1 space-y-0.5 text-xs text-slate-600 dark:text-slate-300">
                {snap.resolved.hardware_reasons.map((r, i) => <li key={i}>• {r}</li>)}
              </ul>
            </div>

            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiShield className="h-4 w-4" /> {submissionMode ? 'Hardware Recommendation' : 'Active Plan & Shell'}
              </div>
              {submissionMode ? (
                <>
                  <div className="mt-1 text-base font-bold text-slate-900 dark:text-white">
                    Recommendation only: {snap.resolved.hardware_label} Profile
                  </div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">
                    Prototype v1.0 runs free locally; hardware check is recommendation only (no licence or plan selling).
                  </p>
                </>
              ) : (
                <>
                  <div className="mt-1 text-base font-bold text-slate-900 dark:text-white">{snap.resolved.plan_display_name}</div>
                  <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">{snap.license.reason}</p>
                  <p className="mt-1 text-[11px] text-slate-500">Recommended: {snap.resolved.recommended_plan.toUpperCase()} ({snap.resolved.recommended_shell})</p>
                </>
              )}
            </div>

            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3 dark:border-blue-900 dark:bg-blue-950/30">
              <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                <FiHardDrive className="h-4 w-4" /> Voice & Memory
              </div>
              <div className="mt-1 text-sm font-bold text-slate-900 dark:text-white">
                Voice Model: {snap.resolved.recommended_voice_model.toUpperCase()}
              </div>
              <p className="mt-1 text-xs text-slate-600 dark:text-slate-300">DuckDB Cap: {snap.resolved.duckdb_memory_limit}</p>
              <button
                type="button"
                onClick={() => handleToggleVoice(!snap.resolved.effective_features.voice_pc)}
                className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-700"
              >
                {snap.resolved.effective_features.voice_pc ? <><FiMicOff className="h-3.5 w-3.5" /> Voice Off (Free RAM)</> : <><FiMic className="h-3.5 w-3.5" /> Try Voice On</>}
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
                    Enable &quot;Sarthi&quot; Wake Word (Local Offline Voice)
                  </strong>
                  <span className="text-slate-500 dark:text-slate-400">
                    {snap.resolved.effective_features.voice_pc
                      ? 'Plus/Pro only (OFF by default). On karne ke baad sirf "Sarthi" bolein -> blue border light aayegi aur command sun kar auto-execute hoga.'
                      : 'Lite mode: Keyboard-only + Virtual Cursor (Enable Plus/Pro Voice first).'}
                  </span>
                </span>
              </label>
            </div>
          </div>

          {snap.resolved.warnings.length > 0 && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
              {snap.resolved.warnings.map((w, i) => <div key={i}>⚠ {w}</div>)}
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200">1. Bhasha (Language)</label>
              <div className="mt-1.5 flex gap-2">
                {(['hinglish', 'english', 'hindi'] as const).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => setLanguage(lang)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${language === lang ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                  >
                    {lang === 'hinglish' ? 'Hinglish' : lang === 'english' ? 'English' : 'हिंदी'}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200">2. Kaise Chalana Hai?</label>
              <div className="mt-1.5 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setModeChoice('keyboard')}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${modeChoice === 'keyboard' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  Sirf Mouse-Keyboard
                </button>
                <button
                  type="button"
                  onClick={() => setModeChoice('voice')}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${modeChoice === 'voice' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  Awaaz Bhi
                </button>
                <button
                  type="button"
                  onClick={() => setModeChoice('all')}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${modeChoice === 'all' ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                >
                  Sab Kuch
                </button>
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-200">3. Shuruaat Data</label>
              <div className="mt-1.5 flex flex-wrap gap-2">
                {(['demo', 'import', 'fresh'] as const).map((src) => (
                  <button
                    key={src}
                    type="button"
                    onClick={() => setDataSourceChoice(src)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium border ${dataSourceChoice === src ? 'border-blue-600 bg-blue-600 text-white' : 'border-slate-300 text-slate-700 dark:border-slate-700 dark:text-slate-300'}`}
                  >
                    {src === 'demo' ? 'Demo Data' : src === 'import' ? 'Tally / Excel' : 'Bilkul Naya'}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSaveSetup}
                className="rounded-xl bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Setup Save Karein
              </button>
              <button
                type="button"
                onClick={() => setShowAdvanced(!showAdvanced)}
                className="rounded-xl border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
              >
                {showAdvanced ? 'Hide Advanced' : 'Advanced Details'}
              </button>
              <button
                type="button"
                onClick={handleDownloadSupportZip}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
              >
                <FiDownload className="h-3.5 w-3.5" /> Export Support Report (.zip)
              </button>
            </div>
            <span className="text-xs font-mono text-slate-500">Machine Code: {snap.hardware.machine_code}</span>
          </div>

          {showAdvanced && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3 text-xs dark:border-slate-800 dark:bg-slate-950/60">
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
                      className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    />
                    <button
                      type="button"
                      onClick={handleActivateLicense}
                      className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700"
                    >
                      Activate
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {statusMsg && <div className="rounded-lg bg-emerald-50 p-2 text-xs text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">{statusMsg}</div>}
          {errorMsg && <div className="rounded-lg bg-rose-50 p-2 text-xs text-rose-800 dark:bg-rose-950/40 dark:text-rose-300">{errorMsg}</div>}

          {/* Dual-Engine AI Switch: Local Offline (Default) vs Optional Gemini AI (BYOK) */}
          <div className="rounded-xl border border-blue-200 bg-blue-50/50 p-3 text-xs space-y-2.5 dark:border-blue-800/40 dark:bg-slate-900/60">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-slate-800 dark:text-slate-100">
                <FiKey className="h-4 w-4 text-blue-600" />
                <span>Connections &rarr; AI Engine (Local Offline Default vs. Optional Gemini BYOK)</span>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                  aiProvider === 'gemini'
                    ? 'bg-amber-100 text-amber-800'
                    : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                Active: {aiProvider === 'gemini' ? 'Gemini AI' : 'Local Offline'}
              </span>
            </div>
            <p className="text-[11px] text-slate-600 dark:text-slate-300">
              Queries are sent to Google Gemini <strong>only while Gemini Mode is ON</strong>. All SQL reads still pass through SQLGlot AST guard, and bills/khata still require Approve confirmation.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleSaveAiConfig('local')}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
                  aiProvider === 'local'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-white text-slate-700 border-slate-300'
                }`}
              >
                Local Offline (Default)
              </button>
              <button
                type="button"
                onClick={() => void handleSaveAiConfig('gemini')}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold border ${
                  aiProvider === 'gemini'
                    ? 'bg-blue-600 text-white border-blue-600'
                    : 'bg-white text-slate-700 border-slate-300'
                }`}
              >
                Gemini AI (BYOK)
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="password"
                data-testid="gemini-api-key-input"
                value={geminiKeyInput}
                onChange={(e) => setGeminiKeyInput(e.target.value)}
                placeholder={hasKey ? `Saved: ${maskedKey} (enter new key to replace)` : 'Paste Gemini API key (AIza...)'}
                className="flex-1 min-w-[200px] rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
              />
              <button
                type="button"
                onClick={() => void handleSaveAiConfig('gemini')}
                className="rounded-lg bg-blue-600 hover:bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white"
              >
                Save &amp; Enable Gemini
              </button>
              {hasKey && (
                <button
                  type="button"
                  onClick={() => void handleSaveAiConfig('local', true)}
                  className="rounded-lg border border-rose-300 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                >
                  Clear Key
                </button>
              )}
            </div>
          </div>

          {/* Phase 15 G2/G3: Phone as Microphone (Hidden in SUBMISSION_MODE=1) */}
          {!submissionMode && (
          <div className="rounded-xl border border-slate-200 bg-white/70 p-3 text-xs dark:border-slate-700 dark:bg-slate-900/60 space-y-2">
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
                    className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-900"
                  >
                    {snap.hardware.private_ipv4_list.map((ip) => (
                      <option key={ip} value={ip}>{ip}</option>
                    ))}
                  </select>
                )}
                {!phoneGateway.enabled ? (
                  <button
                    type="button"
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
                        type="button"
                        onClick={handleDisconnectPhone}
                        className="rounded-lg bg-amber-600 px-2.5 py-1 font-semibold text-white"
                      >
                        Phone hatao
                      </button>
                    )}
                    <button
                      type="button"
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
                  <div><strong>1.</strong> Phone browser se QR scan karein (`https` self-signed prompt par <em>Advanced -&gt; Proceed</em> dabayein).</div>
                  <div><strong>2.</strong> Cert SHA-256 Fingerprint: <code className="break-all font-mono text-[10px]">{phoneGateway.cert_fingerprint}</code></div>
                  <div><strong>3.</strong> No Wi-Fi router? Windows Mobile Hotspot ON karein ya Phone Hotspot se connect karke private IP chunein. Windows Firewall mein sirf Private networks allow karein.</div>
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
