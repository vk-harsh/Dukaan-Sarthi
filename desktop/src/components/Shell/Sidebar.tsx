import { type ReactNode, useEffect, useRef } from 'react';
import type { IconType } from 'react-icons';
import { FiBarChart2, FiBookOpen, FiHome, FiMenu, FiMic, FiPackage, FiShoppingBag } from 'react-icons/fi';
import type { UILanguage } from '../../i18n/strings';
import { Button, pick } from '../../ui/kit';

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
  const { view, onOpen, role, uiLang, moreOpen, onMoreOpen, keepMoreOpen } = props;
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
    <aside className="fixed inset-y-0 left-0 z-40 flex w-48 flex-col gap-4 border-r border-slate-200 bg-white p-3 dark:border-slate-700 dark:bg-slate-900">
      <div className="px-2 pt-1">
        <p className="text-lg font-bold text-brand-700 dark:text-brand-300">Dukaan Sarthi</p>
        <p data-testid="role-badge" className="text-sm text-slate-600 dark:text-slate-400">
          {role === 'staff'
            ? pick(uiLang, 'Staff (munafa chhupa hai)', 'स्टाफ़ (मुनाफ़ा छुपा है)', 'Staff (profit hidden)')
            : pick(uiLang, 'Maalik', 'मालिक', 'Owner')}
        </p>
        {props.demoOpen && (
          <p className="mt-1 rounded bg-amber-100 px-2 py-1 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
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

      <div className="mt-auto space-y-2">
        <Button
          tone="primary"
          className="w-full px-2"
          data-agent-id="asistent-toggle"
          data-sarthi-id="assistant.open"
          aria-expanded={props.assistantOpen}
          onClick={props.onAssistant}
        >
          <FiMic aria-hidden="true" className="shrink-0" />
          <span className="leading-tight">{pick(uiLang, 'Sarthi se bolo', 'सारथी से बोलो', 'Talk to Sarthi')}</span>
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
            className="flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-base font-semibold text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800"
          >
            <FiMenu aria-hidden="true" className="h-5 w-5" />
            {pick(uiLang, 'Aur', 'और', 'More')}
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
      className="fixed bottom-3 left-[12.5rem] z-40 max-h-[calc(100vh-1.5rem)] w-80 max-w-[calc(100vw-13.5rem)] space-y-3 overflow-y-auto rounded-xl border border-slate-300 bg-white p-3 text-base shadow-lg dark:border-slate-600 dark:bg-slate-900"
    >
      <div>
        <MenuButton agent="nav-data" sarthi="nav.data_sources" current={view === 'data'} onClick={open('data')}>
          {pick(uiLang, 'File laao (Excel, Tally)', 'फ़ाइल लाओ (Excel, Tally)', 'Import file (Excel, Tally)')}
        </MenuButton>
        {role === 'owner' && (
          <MenuButton agent="nav-settings" sarthi="nav.settings" current={view === 'settings'} onClick={open('settings')}>
            {pick(uiLang, 'Settings', 'सेटिंग', 'Settings')}
          </MenuButton>
        )}
        <MenuButton agent="nav-help" sarthi="nav.help" current={view === 'help'} onClick={open('help')}>
          {pick(uiLang, 'Madad', 'मदद', 'Help')}
        </MenuButton>
        <MenuButton
          sarthi="data.demo_reset"
          onClick={() => {
            onLoadDemo();
            onMoreOpen(false);
          }}
        >
          {pick(uiLang, 'Demo Data phir se kholo', 'डेमो डेटा फिर से खोलो', 'Reload demo data')}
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
      className={`flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-left text-base font-semibold ${
        current
          ? 'bg-brand-600 text-white'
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
      <p className="mb-1 text-sm text-slate-600 dark:text-slate-400">{label}</p>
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
