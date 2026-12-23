import { type ReactNode, useEffect, useRef } from 'react';
import type { IconType } from 'react-icons';
import {
  FiBarChart2,
  FiBookOpen,
  FiHelpCircle,
  FiHome,
  FiMenu,
  FiMic,
  FiPackage,
  FiSettings,
  FiShoppingBag,
  FiUpload,
} from 'react-icons/fi';
import type { UILanguage } from '../../i18n/strings';
import { Badge, Button, pick } from '../../ui/kit';

export type NavView = 'dashboard' | 'billing' | 'maal' | 'shop' | 'insights' | 'data' | 'settings' | 'help';

const MENU: Array<{ view: NavView; agent: string; sarthi: string; label: string; hi: string; en: string; icon: IconType }> = [
  { view: 'dashboard', agent: 'nav-dashboard', sarthi: 'nav.dashboard', label: 'Home', hi: 'होम', en: 'Home', icon: FiHome },
  { view: 'billing', agent: 'nav-billing', sarthi: 'nav.billing', label: 'Bill', hi: 'बिल', en: 'Bill', icon: FiShoppingBag },
  { view: 'maal', agent: 'nav-maal', sarthi: 'nav.maal', label: 'Maal', hi: 'माल', en: 'Inventory', icon: FiPackage },
  { view: 'shop', agent: 'nav-shop', sarthi: 'nav.khata', label: 'Khata', hi: 'खाता', en: 'Customer Credit', icon: FiBookOpen },
  { view: 'insights', agent: 'nav-insights', sarthi: 'nav.insights', label: 'Hisaab', hi: 'हिसाब', en: 'Reports', icon: FiBarChart2 },
];

interface SidebarProps {
  view: NavView;
  onOpen: (view: NavView) => void;
  role: 'owner' | 'staff';
  shopName?: string;
  localMode?: boolean;
  demoOpen: boolean;
  uiLang: UILanguage;
  onLang: (lang: UILanguage) => void;
  largeText: boolean;
  onLargeText: (large: boolean) => void;
  dark: boolean;
  onDark: (dark: boolean) => void;
  onRole: (role: 'owner' | 'staff') => void;
  onLoadDemo: () => void;
  moreOpen: boolean;
  onMoreOpen: (open: boolean) => void;
  /** The assistant is using the menu: clicks elsewhere (such as its confirm button) must not close it. */
  keepMoreOpen: boolean;
  assistantOpen: boolean;
  onAssistant: () => void;
}

export function Sidebar(props: SidebarProps) {
  const { view, onOpen, role, shopName, localMode, uiLang, moreOpen, onMoreOpen, keepMoreOpen } = props;
  const more = useRef<HTMLDivElement>(null);
  const moreButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!moreOpen || keepMoreOpen) return;
    const onPointerDown = (e: PointerEvent) => {
      if (!more.current?.contains(e.target as Node)) onMoreOpen(false);
    };
    document.addEventListener('pointerdown', onPointerDown);
    return () => document.removeEventListener('pointerdown', onPointerDown);
  }, [moreOpen, keepMoreOpen, onMoreOpen]);

  return (
    <aside className="fixed inset-y-0 left-0 z-40 flex w-52 flex-col gap-3 border-r border-slate-200 bg-white px-3 py-4 dark:border-slate-800 dark:bg-slate-900">
      <div className="border-b border-slate-200/80 px-2 pb-3 dark:border-slate-800">
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-brand-600 text-sm font-bold text-white"
          >
            DS
          </span>
          <div className="min-w-0">
            <p className="truncate text-base font-bold leading-tight text-slate-900 dark:text-slate-50">Dukaan Sarthi</p>
            {shopName && (
              <p data-testid="shop-name" className="line-clamp-2 break-words text-xs text-slate-500 dark:text-slate-400" title={shopName}>
                {shopName}
              </p>
            )}
          </div>
        </div>
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          <span data-testid="role-badge">
            <Badge tone={role === 'staff' ? 'warning' : 'info'}>
              {role === 'staff'
                ? pick(uiLang, 'Staff (munafa chhupa)', 'स्टाफ़ (मुनाफ़ा छुपा)', 'Staff · Profit hidden')
                : pick(uiLang, 'Maalik', 'मालिक', 'Owner')}
            </Badge>
          </span>
          {localMode && (
            <Badge tone="neutral">
              <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              {pick(uiLang, 'Offline', 'ऑफ़लाइन', 'Offline')}
            </Badge>
          )}
        </div>
        {props.demoOpen && (
          <p className="mt-2 rounded-md border border-amber-300 bg-amber-50 px-2 py-1 text-xs font-medium text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
            {pick(uiLang, 'Demo Data khula hai', 'डेमो डेटा खुला है', 'Demo data open')}
          </p>
        )}
      </div>

      <nav className="space-y-1" aria-label={pick(uiLang, 'Mukhya menu', 'मुख्य मेनू', 'Main menu')}>
        {MENU.map(({ view: target, agent, sarthi, label, hi, en, icon: Icon }) => (
          <MenuButton key={target} agent={agent} sarthi={sarthi} current={view === target} onClick={() => onOpen(target)}>
            <Icon aria-hidden="true" className="h-5 w-5 shrink-0" />
            <span className="min-w-0 leading-tight">{pick(uiLang, label, hi, en)}</span>
          </MenuButton>
        ))}
      </nav>

      <div className="mt-auto space-y-2 border-t border-slate-200/80 pt-3 dark:border-slate-800">
        <Button
          tone="primary"
          className="w-full px-2.5 text-sm sm:text-base"
          data-agent-id="asistent-toggle"
          data-sarthi-id="assistant.open"
          aria-expanded={props.assistantOpen}
          onClick={props.onAssistant}
        >
          <FiMic aria-hidden="true" className="h-4 w-4 shrink-0" />
          <span className="min-w-0 leading-tight">{pick(uiLang, 'Sarthi se bolo', 'सारथी से बोलो', 'Talk to Sarthi')}</span>
        </Button>
        <div
          ref={more}
          onKeyDown={(e) => {
            if (e.key !== 'Escape' || !moreOpen || keepMoreOpen) return;
            onMoreOpen(false);
            moreButton.current?.focus();
          }}
        >
          <button
            ref={moreButton}
            type="button"
            data-sarthi-id="nav.more"
            aria-expanded={moreOpen}
            onClick={() => onMoreOpen(!moreOpen)}
            className={`flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-base font-semibold transition-colors ${
              ['data', 'settings', 'help'].includes(view) || moreOpen
                ? 'bg-slate-100 text-slate-900 dark:bg-slate-800 dark:text-slate-50'
                : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
            }`}
          >
            <FiMenu aria-hidden="true" className="h-5 w-5 shrink-0" />
            <span className="min-w-0 leading-tight">{pick(uiLang, 'Aur', 'और', 'More')}</span>
          </button>
          {moreOpen && <MoreMenu {...props} />}
        </div>
      </div>
    </aside>
  );
}

function MoreMenu({
  view,
  onOpen,
  role,
  uiLang,
  onLang,
  largeText,
  onLargeText,
  dark,
  onDark,
  onRole,
  onLoadDemo,
  onMoreOpen,
}: SidebarProps) {
  const open = (target: NavView) => () => {
    onOpen(target);
    onMoreOpen(false);
  };
  return (
    <div
      data-testid="more-menu"
      className="fixed bottom-3 left-[13.5rem] z-40 max-h-[calc(100vh-1.5rem)] w-80 max-w-[calc(100vw-14.5rem)] space-y-3 overflow-y-auto rounded-xl border border-slate-300 bg-white p-3 text-base shadow-lg dark:border-slate-700 dark:bg-slate-900"
    >
      <div className="space-y-1 border-b border-slate-200 pb-2 dark:border-slate-700">
        <MenuButton agent="nav-data" sarthi="nav.data_sources" current={view === 'data'} onClick={open('data')}>
          <FiUpload aria-hidden="true" className="h-4 w-4 shrink-0" />
          <span className="min-w-0 leading-tight">{pick(uiLang, 'File laao (Excel, Tally)', 'फ़ाइल लाओ (Excel, Tally)', 'Import file (Excel, Tally)')}</span>
        </MenuButton>
        {role === 'owner' && (
          <MenuButton agent="nav-settings" sarthi="nav.settings" current={view === 'settings'} onClick={open('settings')}>
            <FiSettings aria-hidden="true" className="h-4 w-4 shrink-0" />
            <span className="min-w-0 leading-tight">{pick(uiLang, 'Settings', 'सेटिंग', 'Settings')}</span>
          </MenuButton>
        )}
        <MenuButton agent="nav-help" sarthi="nav.help" current={view === 'help'} onClick={open('help')}>
          <FiHelpCircle aria-hidden="true" className="h-4 w-4 shrink-0" />
          <span className="min-w-0 leading-tight">{pick(uiLang, 'Madad', 'मदद', 'Help')}</span>
        </MenuButton>
        <MenuButton
          sarthi="data.demo_reset"
          onClick={() => {
            onLoadDemo();
            onMoreOpen(false);
          }}
        >
          <span className="min-w-0 leading-tight">{pick(uiLang, 'Demo Data phir se kholo', 'डेमो डेटा फिर से खोलो', 'Reload demo data')}</span>
        </MenuButton>
      </div>
      <Choice
        label={pick(uiLang, 'Bhasha', 'भाषा', 'Language')}
        options={[
          { id: 'lang.hinglish', text: 'Hinglish', on: uiLang === 'hinglish', choose: () => onLang('hinglish') },
          { id: 'lang.hi', text: 'हिन्दी', on: uiLang === 'hi', choose: () => onLang('hi') },
          { id: 'lang.en', text: 'English', on: uiLang === 'en', choose: () => onLang('en') },
        ]}
      />
      <Choice
        label={pick(uiLang, 'Kaun chala raha hai', 'कौन चला रहा है', 'Role')}
        options={[
          { id: 'role.owner', text: pick(uiLang, 'Maalik', 'मालिक', 'Owner'), on: role === 'owner', choose: () => onRole('owner') },
          { id: 'role.staff', text: pick(uiLang, 'Staff', 'स्टाफ़', 'Staff'), on: role === 'staff', choose: () => onRole('staff') },
        ]}
      />
      <Choice
        label={pick(uiLang, 'Likhai', 'लिखाई', 'Text size')}
        options={[
          { id: 'text.normal', text: pick(uiLang, 'Aam', 'आम', 'Normal'), on: !largeText, choose: () => onLargeText(false) },
          { id: 'text.large', text: pick(uiLang, 'Badi', 'बड़ी', 'Large'), on: largeText, choose: () => onLargeText(true) },
        ]}
      />
      <Button
        className="w-full"
        data-agent-id="settings-theme"
        data-sarthi-id="theme.dark"
        onClick={() => onDark(!dark)}
      >
        {dark
          ? pick(uiLang, 'Ujla rang karo', 'उजला रंग करो', 'Light mode')
          : pick(uiLang, 'Gehra rang karo', 'गहरा रंग करो', 'Dark mode')}
      </Button>
    </div>
  );
}

function MenuButton({
  agent,
  sarthi,
  current = false,
  onClick,
  children,
}: {
  agent?: string;
  sarthi: string;
  current?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      data-agent-id={agent}
      data-sarthi-id={sarthi}
      aria-current={current ? 'page' : undefined}
      onClick={onClick}
      className={`relative flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-left text-base font-semibold transition-colors ${
        current
          ? 'bg-brand-600 text-white shadow-sm'
          : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800'
      }`}
    >
      {children}
    </button>
  );
}

function Choice({
  label,
  options,
}: {
  label: string;
  options: Array<{ id: string; text: string; on: boolean; choose: () => void }>;
}) {
  return (
    <div role="group" aria-label={label}>
      <p className="mb-1 text-xs font-medium text-slate-600 dark:text-slate-400">{label}</p>
      <div className={options.length === 3 ? 'grid grid-cols-3 gap-2' : 'grid grid-cols-2 gap-2'}>
        {options.map((o) => (
          <Button
            key={o.id}
            data-sarthi-id={o.id}
            aria-pressed={o.on}
            tone={o.on ? 'primary' : 'secondary'}
            className="min-w-0 px-2 text-sm"
            onClick={o.choose}
          >
            {o.text}
          </Button>
        ))}
      </div>
    </div>
  );
}
