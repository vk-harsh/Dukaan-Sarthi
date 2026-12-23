import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import type { JobAction, MaalFocus } from './api/contract';
import { AsistentPanel, type CopilotMode, type SpokenCommands } from './components/AsistentPanel/AsistentPanel';
import { useSarthi } from './components/AsistentPanel/useSarthi';
import { BillingPOS } from './components/BillingPOS';
import { useAnalysis } from './components/Dashboard/useAnalysis';
import { HelpScreen } from './components/Shell/HelpScreen';
import { PendingSavesBanner } from './components/Shell/PendingSavesBanner';
import { RestoredNotice } from './components/Shell/RestoredNotice';
import { PinDialog, type PinPurpose, type RoleSession } from './components/Shell/PinDialog';
import { type NavView, Sidebar } from './components/Shell/Sidebar';
import { useOverlayEvents } from './components/Shell/useOverlayEvents';
import { KhataScreen } from './screens/khata/KhataScreen';
import { SkydiveOverlay } from './components/SkydiveOverlay/SkydiveOverlay';
import { VirtualCursor } from './components/SkydiveOverlay/VirtualCursor';
import { useAiConfig, useApi, useAsistent, useHealth, usePrivacy } from './hooks/useApi';
import { SHOP_CHANGED, setShopScope, shopScope } from './hooks/shopDrafts';
import { useObsidianSync } from './hooks/useObsidianSync';
import { useOverlay } from './hooks/useOverlay';
import { htmlLangFor, isUiLanguage, parseSavedUiLang, UI_LANG_STORAGE_KEY, UI_LANGUAGES, type UILanguage } from './i18n/strings';
import { homeOfControl } from './registry/actionRegistry';
import { HomeScreen } from './screens/home/HomeScreen';
import { Button, Notice, pick } from './ui/kit';

const HisaabScreen = lazy(() => import('./screens/hisaab/HisaabScreen').then((m) => ({ default: m.HisaabScreen })));
const MaalScreen = lazy(() => import('./screens/maal/MaalScreen').then((m) => ({ default: m.MaalScreen })));
const DataSources = lazy(() => import('./components/Dashboard/DataSources').then((m) => ({ default: m.DataSources })));
const SettingsScreen = lazy(() => import('./components/Shell/SettingsScreen').then((m) => ({ default: m.SettingsScreen })));

const MODE_STORAGE_KEY = 'dukaan_sarthi_copilot_mode';
const BACKEND_RETRY_MS = 500;
const TOAST_MS = 5000;
/** A screen needs one render before it can hear events meant for it. */
const SCREEN_READY_MS = 40;

const isMode = (value: unknown): value is CopilotMode => value === 'guide' || value === 'approve' || value === 'handsfree';

/** A choice that survives a restart. Without storage it simply lasts until the window closes. */
function useSaved<T extends string>(key: string, options: readonly T[], parse?: (raw: string | null) => T | null) {
  const [saved] = useState(() => {
    try {
      const raw = window.localStorage.getItem(key);
      if (parse) return parse(raw);
      const found = raw as T;
      return options.includes(found) ? found : null;
    } catch {
      return null;
    }
  });
  const [value, setValue] = useState<T>(saved ?? options[0]);
  const save = useCallback(
    (next: T) => {
      setValue(next);
      try {
        window.localStorage.setItem(key, next);
      } catch {
        // storage can be blocked
      }
    },
    [key]
  );
  return [value, save, saved !== null] as const;
}

function OverlayLayer({ overlay, uiLang }: { uiLang: UILanguage; overlay: ReturnType<typeof useOverlay> }) {
  return (
    <SkydiveOverlay uiLang={uiLang}
      spotlights={overlay.spotlights}
      approvalRequest={overlay.approvalRequest}
      takeoverEvent={overlay.takeoverEvent}
      isVisible={overlay.isVisible}
      onDismissSpotlight={overlay.removeSpotlight}
      onApprove={overlay.handleApprove}
      onCancel={overlay.handleCancel}
      onGuide={overlay.handleGuide}
    />
  );
}

/** The transparent window the desktop shell draws over other programs. */
function OverlayWindow() {
  const [uiLang, setUiLang] = useSaved<UILanguage>(UI_LANG_STORAGE_KEY, UI_LANGUAGES, parseSavedUiLang);
  const overlay = useOverlay();
  useOverlayEvents(overlay);
  useEffect(() => {
    document.documentElement.style.background = 'transparent';
    document.body.style.background = 'transparent';
  }, []);
  useEffect(() => {
    document.documentElement.lang = htmlLangFor(uiLang);
  }, [uiLang]);
  useEffect(() => {
    const onStorage = (ev: StorageEvent) => {
      if (ev.key === UI_LANG_STORAGE_KEY) {
        const parsed = parseSavedUiLang(ev.newValue);
        if (parsed) setUiLang(parsed);
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [setUiLang]);
  return <OverlayLayer uiLang={uiLang} overlay={overlay} />;
}

function Shop() {
  const { request } = useApi();
  const { checkHealth } = useHealth();
  const { getAiConfig } = useAiConfig();
  const asistent = useAsistent();
  const privacy = usePrivacy();
  const overlay = useOverlay();
  const analysis = useAnalysis();

  const [view, setView] = useState<NavView>('dashboard');
  const [maalFocus, setMaalFocus] = useState<MaalFocus>();
  const [advanced, setAdvanced] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [panelOpen, setPanelOpen] = useState(false);
  const [panelMinimized, setPanelMinimized] = useState(false);

  const [homeReady, setHomeReady] = useState(false);
  const [online, setOnline] = useState<boolean | null>(null);
  const [restoreOutcome, setRestoreOutcome] = useState<Awaited<ReturnType<typeof checkHealth>>['restore_outcome']>();
  const [closedReason, setClosedReason] = useState('');
  const [shopChanged, setShopChanged] = useState(false);
  useEffect(() => {
    const stale = () => setShopChanged(true);
    window.addEventListener(SHOP_CHANGED, stale);
    return () => window.removeEventListener(SHOP_CHANGED, stale);
  }, []);
  const [role, setRole] = useState<'owner' | 'staff'>('owner');
  const obsidian = useObsidianSync(online === true && role === 'owner');
  const [uiLang, setUiLang] = useSaved<UILanguage>(UI_LANG_STORAGE_KEY, UI_LANGUAGES, parseSavedUiLang);
  const [theme, setTheme] = useSaved('dukaan_sarthi_theme', ['light', 'dark']);
  const [textSize, setTextSize] = useSaved('dukaan_sarthi_text', ['normal', 'large']);
  const [mode, setMode, modeChosen] = useSaved<CopilotMode>(MODE_STORAGE_KEY, ['guide', 'approve', 'handsfree']);
  const [submissionMode, setSubmissionMode] = useState(import.meta.env.VITE_SUBMISSION_MODE !== '0');
  const [localMode, setLocalMode] = useState(true);
  const [aiProvider, setAiProvider] = useState<'local' | 'ollama' | 'gemini'>('local');
  const [commandCategories, setCommandCategories] = useState<SpokenCommands[]>([]);
  const [takeoverTriggered, setTakeoverTriggered] = useState(false);
  const [shopName, setShopName] = useState('');
  const [wakeSignal, setWakeSignal] = useState(0);
  const [wakeWordEnabled, setWakeWordEnabled] = useState(false);
  const [listening, setListening] = useState(false);
  const [pinFor, setPinFor] = useState<PinPurpose | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const dark = theme === 'dark';
  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);

  const openView = (next: NavView) => {
    setMaalFocus(undefined);
    if (next === 'insights') setAdvanced(false);
    setView(next);
  };

  const openShopTab = (tab: 'khata' | 'daybook', customer?: string) => {
    openView('shop');
    window.setTimeout(() => {
      window.dispatchEvent(new CustomEvent('sarthi:shop-tab', { detail: { tab } }));
      if (customer) {
        window.dispatchEvent(new CustomEvent('sarthi:khata-prefill', { detail: { customer, entry_type: 'credit' } }));
      }
    }, SCREEN_READY_MS);
  };

  const openTarget = (target: Omit<JobAction, 'label'>) => {
    if (target.screen === 'khata') openShopTab('khata', target.customer);
    else {
      openView(({ bill: 'billing', maal: 'maal', hisaab: 'insights', settings: 'settings' } as const)[target.screen]);
      setMaalFocus(target.maal);
    }
  };

  const openQuestions = () => {
    setView('insights');
    setAdvanced(true);
  };

  const reveal = (targetId: string) => {
    const home = homeOfControl(targetId);
    if (home === 'more') setMoreOpen(true);
    else if (home === 'assistant') {
      setPanelMinimized(false);
      setPanelOpen(true);
    }
    else if (home === 'analysis') openQuestions();
  };

  const listen = () => {
    setPanelMinimized(false);
    setPanelOpen(true);
    setWakeSignal((n) => n + 1);
  };

  const sarthi = useSarthi({
    mode,
    role,
    uiLang,
    analysis,
    reveal,
    showSpotlight: (agentId, instruction) => Boolean(overlay.showSpotlight(agentId, 'Sarthi', instruction, 'circle')),
    onPlanEnd: () => setMoreOpen(false),
    onReply: () => setPanelOpen(true),
    uncover: (rect) => {
      const panel = document.querySelector('[data-testid="assistant-panel"]')?.getBoundingClientRect();
      if (panel?.width && rect.left + rect.width / 2 > panel.left) setPanelOpen(false);
    },
    onFallback: setToast,
    openHome: () => openView('dashboard'),
    openKhata: () => setView('shop'),
    openQuestions,
  });

  useOverlayEvents(overlay, {
    onTakeover: () => setTakeoverTriggered(true),
    onWake: () => setWakeSignal((n) => n + 1),
    onSwitchToGuide: () => setMode('guide'),
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);
  useEffect(() => {
    document.documentElement.style.fontSize = textSize === 'large' ? '115%' : '';
  }, [textSize]);
  useEffect(() => {
    document.documentElement.lang = htmlLangFor(uiLang);
  }, [uiLang]);
  useEffect(() => {
    if (!online) return;
    void request<{ categories: SpokenCommands[] }>('get', `/api/intent/commands?lang=${uiLang}`)
      .then((r) => setCommandCategories(r.categories))
      .catch(() => undefined);
  }, [uiLang, online]);
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [view, advanced]);
  const reviewOpen = Boolean(sarthi.cursor.financialReview);
  // The assistant never lies on top of the shop. Its column, or the strip under its small bar, is kept free on every width.
  const beside = reviewOpen || (panelOpen && !panelMinimized);
  const dock = `${reviewOpen ? 'mr-[360px]' : beside ? 'mr-[var(--sarthi-dock)]' : ''} ${
    beside ? 'beside-sarthi max-[1280px]:[&_.khata-editor]:order-first' : panelOpen ? 'pb-24 [&_.sticky.bottom-0]:bottom-20 [&_button]:scroll-mb-24 [&_input]:scroll-mb-24' : ''}`;
  const focusSoon = (selector: string) => window.setTimeout(() => document.querySelector<HTMLElement>(selector)?.focus(), SCREEN_READY_MS);
  useEffect(() => sarthi.realignCursor(), [panelOpen, moreOpen, reviewOpen, panelMinimized]);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), TOAST_MS);
    return () => window.clearTimeout(timer);
  }, [toast]);

  const applyCapabilities = (caps: Awaited<ReturnType<typeof asistent.getCapabilities>>) =>
    setWakeWordEnabled(Boolean(caps.resolved?.effective_features?.voice_pc && caps.owner_switches?.wake_word_enabled));
  const refreshAiConfig = () => getAiConfig().then((cfg) => setAiProvider(cfg.effective_provider || 'local'));

  useEffect(() => {
    let timer: number | undefined;
    let stopped = false;
    const started = Date.now();
    const connect = async () => {
      try {
        const health = await checkHealth();
        if (health.status === 'closed') {
          setClosedReason(health.detail ?? '');
          setOnline(false);
          return;
        }
        setShopScope(health.shop_scope ?? '');
        setRestoreOutcome(health.restore_outcome);
        const session = await request<{ role: 'owner' | 'staff' }>('get', '/api/auth/role');
        if (stopped) return;
        setRole(session.role);
        setLocalMode(health.local_mode);
        if (typeof health.submission_mode === 'boolean') setSubmissionMode(health.submission_mode);
        setOnline(health.status === 'healthy');
      } catch {
        if (stopped) return;
        if (Date.now() - started >= 20_000) setOnline(false);
        timer = window.setTimeout(() => void connect(), BACKEND_RETRY_MS);
        return;
      }
      // None of these may keep the shop from opening.
      void asistent
        .getMode()
        .then(async (m) => {
          if (!modeChosen) setMode(m.mode);
          else if (m.mode !== mode) await asistent.setMode(mode);
        })
        .catch(() => undefined);
      void refreshAiConfig().catch(() => undefined);
      void request<{ categories: SpokenCommands[] }>('get', `/api/intent/commands?lang=${uiLang}`)
        .then((r) => setCommandCategories(r.categories))
        .catch(() => undefined);
      void request<{ shop_name?: string }>('get', '/api/shop/profile')
        .then((p) => { if (!stopped && p.shop_name) setShopName(p.shop_name); })
        .catch(() => undefined);
      void analysis.refreshTables();
    };
    void connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, []);

  // This checks the computer's hardware for about 2 s and the server answers nothing else meanwhile, so Home goes first.
  useEffect(() => {
    if (homeReady) void asistent.getCapabilities().then(applyCapabilities).catch(() => undefined);
  }, [homeReady]);

  // Charts and typed questions read the shop's own bills, so look for them again when such a screen opens.
  useEffect(() => {
    if (online && (view === 'insights' || view === 'data')) void analysis.refreshTables();
  }, [view]);

  const changeMode = async (next: CopilotMode) => {
    setMode(next);
    if (submissionMode) setTakeoverTriggered(false);
    try {
      await asistent.setMode(next);
      // In submission mode Auto stays inside the app and VirtualCursor owns the kill switch,
      // so moving the real mouse never triggers a takeover.
      window.dukaanAPI?.setAutomating?.(!submissionMode && next === 'handsfree');
    } catch {
      // the choice is saved here and sent again at the next start
    }
  };

  const applySession = (session: RoleSession) => {
    if (session.session_id) sessionStorage.setItem('dukaan_session_id', session.session_id);
    setRole(session.role);
    if (session.role === 'staff') {
      analysis.hideCosts();
      if (view === 'settings') openView('dashboard');
    }
  };

  /** Owner to staff is one tap once a PIN exists. Staff to owner always asks for the PIN. */
  const changeRole = async (next: 'owner' | 'staff') => {
    if (next === role) return;
    if (next === 'owner') {
      setPinFor('enter');
      return;
    }
    try {
      const { pin_is_set } = await request<{ pin_is_set: boolean }>('get', '/api/auth/role');
      if (pin_is_set) applySession(await request<RoleSession>('post', '/api/auth/role', { role: 'staff' }));
      else setPinFor('create');
    } catch {
      setToast(t('Abhi badla nahi ja saka. Dobara koshish karein.', 'अभी बदला नहीं जा सका। दोबारा कोशिश करें।', 'Could not switch right now. Please try again.'));
    }
  };

  useEffect(() => {
    const on = (name: string, act: (detail: Record<string, unknown>) => void) => {
      const listener = (ev: Event) => act((ev as CustomEvent<Record<string, unknown>>).detail ?? {});
      window.addEventListener(name, listener);
      return () => window.removeEventListener(name, listener);
    };
    const off = [
      on('sarthi:set-mode', ({ mode: next }) => isMode(next) && void changeMode(next)),
      on('sarthi:set-role', ({ role: next }) => (next === 'owner' || next === 'staff') && void changeRole(next)),
      on('sarthi:set-lang', ({ lang }) => isUiLanguage(lang) && setUiLang(lang)),
    ];
    return () => off.forEach((stop) => stop());
  });

  const screen = () => {
    switch (view) {
      case 'dashboard':
        return (
          <HomeScreen
            role={role}
            uiLang={uiLang}
            dark={dark}
            onOpen={openTarget}
            onOpenDaybook={() => openShopTab('daybook')}
            onSpeak={listen}
            onReady={() => setHomeReady(true)}
            onLoadDemo={() => {
              openQuestions();
              void analysis.loadSample('supermart_2yr_sales.csv');
            }}
          />
        );
      case 'billing':
        return <BillingPOS activeTable={analysis.selectedTable} role={role} uiLang={uiLang} />;
      case 'maal':
        return <MaalScreen role={role} uiLang={uiLang} focus={maalFocus} />;
      case 'shop':
        return (
          <KhataScreen owner={role === 'owner'} uiLang={uiLang} billing={() => openView('billing')} />
        );
      case 'insights':
        return (
          <HisaabScreen
            role={role}
            uiLang={uiLang}
            dark={dark}
            submissionMode={submissionMode}
            analysis={analysis}
            advanced={advanced}
            onAdvancedChange={setAdvanced}
            onOpen={openTarget}
            onOpenDaybook={() => openShopTab('daybook')}
          />
        );
      case 'data':
        return <DataSources analysis={analysis} isStaff={role === 'staff'} uiLang={uiLang} onAnalyse={openQuestions} />;
      case 'settings':
        return (
          <SettingsScreen
            obsidian={obsidian}
            onShopName={setShopName}
            uiLang={uiLang}
            onLang={setUiLang}
            onChangePin={() => setPinFor('change')}
            submissionMode={submissionMode}
            localMode={localMode}
            onLocalMode={(enabled) => {
              privacy
                .setLocalMode(enabled)
                .then((r) => setLocalMode(r.local_mode))
                .catch(() => setToast(t('Yeh badla nahi ja saka.', 'यह बदला नहीं जा सका।', 'Could not change this setting.')));
            }}
            onCapabilitiesUpdated={applyCapabilities}
            onAiConfigUpdated={() => void refreshAiConfig().catch(() => undefined)}
          />
        );
      case 'help':
        return <HelpScreen uiLang={uiLang} />;
    }
  };

  return (
    <div className="min-h-screen">
      <Sidebar
        view={view}
        onOpen={openView}
        role={role}
        shopName={shopName}
        localMode={localMode || submissionMode}
        demoOpen={/supermart|general_store/.test(analysis.selectedTable)}
        uiLang={uiLang}
        onLang={setUiLang}
        largeText={textSize === 'large'}
        onLargeText={(large) => setTextSize(large ? 'large' : 'normal')}
        dark={dark}
        onDark={(on) => setTheme(on ? 'dark' : 'light')}
        onRole={(next) => void changeRole(next)}
        onLoadDemo={() => {
          openQuestions();
          void analysis.loadSample('supermart_2yr_sales.csv');
        }}
        moreOpen={moreOpen}
        onMoreOpen={setMoreOpen}
        keepMoreOpen={sarthi.cursor.active}
        assistantOpen={panelOpen}
        onAssistant={() => {
          setPanelOpen(!panelOpen);
          if (!panelOpen) focusSoon('[data-agent-id="asistent-chat-input"]');
        }}
      />

      <main data-sarthi-id="scroll.main" className={`ml-52 min-h-screen px-4 py-5 sm:px-6 ${dock}`}>
        {online ? (
          <>
            <span className="sr-only">Engine Online</span>
            {shopChanged && (
              <div className="mb-3" data-testid="shop-changed">
                <Notice kind="error">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {t(
                      'Dukaan ka data backup se badla gaya hai. Yahan kuch save nahi hua. Yeh window dobara kholein.',
                      'दुकान का डेटा बैकअप से बदला गया है। यहाँ कुछ सेव नहीं हुआ। यह विंडो दोबारा खोलें।',
                      'The shop data was restored from a backup. Nothing was saved here. Reload this window.'
                    )}
                    <Button onClick={() => window.location.reload()}>{t('Dobara kholein', 'दोबारा खोलें', 'Reload')}</Button>
                  </div>
                </Notice>
              </div>
            )}
            <RestoredNotice uiLang={uiLang} scope={shopScope()} outcome={restoreOutcome} />
            <PendingSavesBanner role={role} uiLang={uiLang} />
            <Suspense fallback={<p className="text-base">{t('Khul raha hai…', 'खुल रहा है…', 'Opening…')}</p>}>{screen()}</Suspense>
          </>
        ) : online === null ? (
          <p className="text-base">{t('Dukaan khul rahi hai…', 'दुकान खुल रही है…', 'Opening your shop…')}</p>
        ) : closedReason ? (
          <Notice kind="error">
            <div data-testid="shop-closed">
              {t(
                'Pichhla restore beech mein ruk gaya, isliye data bachane ke liye dukaan band rakhi hai. Koi file delete na karein. Disk mein jagah banakar app dobara kholein. Phir bhi yahi dikhe to madad lein.',
                'पिछला रीस्टोर बीच में रुक गया, इसलिए डेटा बचाने के लिए दुकान बंद रखी है। कोई फ़ाइल न मिटाएँ। डिस्क में जगह बनाकर ऐप दोबारा खोलें। फिर भी यही दिखे तो मदद लें।',
                'The last restore was cut off, so the shop is kept closed to protect its data. Do not delete any file. Free some disk space and open the app again. If you still see this, ask for help.'
              )}
              <p className="mt-2 break-all text-sm" lang="en">{closedReason}</p>
            </div>
          </Notice>
        ) : (
          <Notice kind="error">
            {t(
              'Dukaan ka data abhi nahi khul raha. Hum apne aap dobara koshish kar rahe hain. Der lage to app band karke phir kholein.',
              'दुकान का डेटा अभी नहीं खुल रहा। हम अपने आप दोबारा कोशिश कर रहे हैं। देर लगे तो ऐप बंद करके फिर खोलें।',
              'Shop data is not loading yet. We are retrying automatically. If this takes long, close and reopen the app.'
            )}
          </Notice>
        )}
      </main>

      <AsistentPanel
        open={panelOpen}
        minimized={panelMinimized}
        onMinimize={() => {
          setPanelMinimized(true);
          focusSoon('[data-testid="assistant-expand-btn"]');
        }}
        onExpand={() => {
          setPanelMinimized(false);
          focusSoon('[data-agent-id="asistent-chat-input"]');
        }}
        awaitingReview={sarthi.cursor.phase === 'waiting_approval'}
        reviewDock={reviewOpen}
        onClose={() => {
          setPanelMinimized(false);
          setPanelOpen(false);
          focusSoon('[data-agent-id="asistent-toggle"]');
        }}
        uiLang={uiLang}
        mode={mode}
        onModeChange={changeMode}
        localMode={localMode}
        aiProvider={aiProvider}
        commandCategories={commandCategories}
        takeoverTriggered={takeoverTriggered}
        onResetTakeover={async () => {
          await asistent.takeoverReset();
          setTakeoverTriggered(false);
        }}
        messages={sarthi.messages}
        onSendMessage={sarthi.send}
        onClearChat={sarthi.clearMessages}
        onVoiceTranscriptAudio={sarthi.hear}
        busy={analysis.loading}
        status={sarthi.assistantStatus}
        lastSource={sarthi.lastSource}
        onStop={sarthi.cancel}
        clarifications={sarthi.clarifications}
        onSelectClarification={sarthi.selectClarification}
        purchaseDraft={sarthi.purchaseDraft}
        purchaseDraftAfter={sarthi.purchaseDraftAfter}
        onUpdateDraftQty={sarthi.updateDraftQty}
        onRemoveDraftItem={sarthi.removeDraftItem}
        onDiscardDraft={sarthi.discardDraft}
        wakeSignal={wakeSignal}
        wakeWordEnabled={wakeWordEnabled}
        onListeningChange={setListening}
        onWakeSpot={asistent.wakeSpot}
        onWakeCommandText={sarthi.hearWakeCommand}
      />

      {pinFor && (
        <PinDialog
          purpose={pinFor}
          uiLang={uiLang}
          onClose={() => setPinFor(null)}
          onDone={(session) => {
            setPinFor(null);
            if (session) applySession(session);
            else if (pinFor === 'create') void changeRole('staff');
          }}
        />
      )}

      {toast && (
        <div className="fixed bottom-4 left-56 z-50">
          <Notice kind="warning">{toast}</Notice>
        </div>
      )}

      {listening && (
        <>
          <div data-testid="sarthi-listening-border" className="sarthi-listening-border" aria-hidden="true" />
          <p
            role="status"
            className="pointer-events-none fixed left-1/2 top-3 z-[61] -translate-x-1/2 rounded-full bg-brand-600 px-4 py-2 text-base font-semibold text-white"
          >
            {t('Sarthi sun raha hai, ab boliye', 'सारथी सुन रहा है, अब बोलिए', 'Sarthi is listening, please speak')}
          </p>
        </>
      )}

      <VirtualCursor uiLang={uiLang}
        cursor={sarthi.cursor}
        onAnimationArrived={sarthi.onCursorArrived}
        onConfirmApproval={sarthi.confirm}
        onCancelApproval={sarthi.cancel}
        onKillSwitch={sarthi.kill}
      />
      <OverlayLayer uiLang={uiLang} overlay={overlay} />
    </div>
  );
}

export function App() {
  const isOverlay = new URLSearchParams(window.location.search).get('overlay') === '1';
  return isOverlay ? <OverlayWindow /> : <Shop />;
}

export default App;
