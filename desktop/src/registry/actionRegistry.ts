export type SarthiRole = 'owner' | 'staff';
export type SarthiActionRisk = 'safe_read_nav' | 'write_confirm';

export type SarthiDomId =
  | 'nav.dashboard'
  | 'nav.billing'
  | 'nav.maal'
  | 'nav.khata'
  | 'nav.data_sources'
  | 'nav.insights'
  | 'nav.settings'
  | 'nav.help'
  | 'section.dashboard_kpis'
  | 'section.insights_charts'
  | 'billing.pos'
  | 'billing.clear'
  | 'billing.save'
  | 'btn.export_pdf'
  | 'btn.export_excel'
  | 'btn.export_csv'
  | 'btn.print_bill'
  | 'btn.cancel_bill'
  | 'input.ask_business'
  | 'form.khata_add'
  | 'mode.guide'
  | 'mode.approve'
  | 'mode.auto'
  | 'role.staff'
  | 'role.owner'
  | 'lang.hi'
  | 'lang.hinglish'
  | 'lang.en'
  | 'theme.dark'
  | 'text.large'
  | 'home.mode.simple'
  | 'home.mode.pro'
  | 'scroll.main';

export interface SarthiActionStep {
  target_id: SarthiDomId | string;
  action: 'click' | 'scroll' | 'fill' | 'focus' | 'prefill_confirm' | 'submit';
  risk: SarthiActionRisk;
  allowed_roles: SarthiRole[];
  label: string;
  hinglish_label: string;
  payload?: Record<string, unknown>;
}

export interface SarthiActionEntry {
  id: SarthiDomId;
  label: string;
  hinglishLabel: string;
  allowedRoles: SarthiRole[];
  risk: SarthiActionRisk;
  prefill?: (el: HTMLElement, payload?: Record<string, unknown>) => void;
  execute: (el: HTMLElement, payload?: Record<string, unknown>) => void;
}

function dispatchSarthiEvent(name: string, detail?: Record<string, unknown>): void {
  window.dispatchEvent(new CustomEvent(name, { detail: detail ?? {} }));
}

let latestClick = 0;

/** A screen that takes the tab cancels the event. Until one does, the screen may still be loading, so it is told again. */
function openTab(payload: Record<string, unknown>, click: number, until = Date.now() + 10_000): void {
  if (click !== latestClick) return;
  const taken = !window.dispatchEvent(new CustomEvent('sarthi:shop-tab', { detail: payload, cancelable: true }));
  if (!taken && Date.now() < until) window.setTimeout(() => openTab(payload, click, until), 40);
}

function clickElement(el: HTMLElement, payload?: Record<string, unknown>): void {
  el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
  el.click();
  const click = ++latestClick;
  if (payload && typeof payload.tab === 'string') window.setTimeout(() => openTab(payload, click), 40);
}

export const SARTHI_ACTION_REGISTRY: Record<SarthiDomId, SarthiActionEntry> = {
  'nav.dashboard': {
    id: 'nav.dashboard',
    label: 'Open Home',
    hinglishLabel: 'Home kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.billing': {
    id: 'nav.billing',
    label: 'Open Billing',
    hinglishLabel: 'Bill kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.maal': {
    id: 'nav.maal',
    label: 'Open Maal',
    hinglishLabel: 'Maal kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.khata': {
    id: 'nav.khata',
    label: 'Open Khata & Udhaar',
    hinglishLabel: 'Khata aur Udhaar kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.data_sources': {
    id: 'nav.data_sources',
    label: 'Open Data Sources',
    hinglishLabel: 'Data Sources kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.insights': {
    id: 'nav.insights',
    label: 'Open Hisaab',
    hinglishLabel: 'Hisaab kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.settings': {
    id: 'nav.settings',
    label: 'Open Settings (Owner Only)',
    hinglishLabel: 'Settings kholein (Sirf Owner)',
    allowedRoles: ['owner'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'nav.help': {
    id: 'nav.help',
    label: 'Open Help & Shortcuts',
    hinglishLabel: 'Madad aur Shortcuts kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'section.dashboard_kpis': {
    id: 'section.dashboard_kpis',
    label: 'Today Shop Command Center',
    hinglishLabel: 'Aaj ki Dukaan KPIs dekhein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.scrollIntoView({ behavior: 'smooth', block: 'start', inline: 'nearest' }),
  },
  'section.insights_charts': {
    id: 'section.insights_charts',
    label: 'Business Analytics & Charts',
    hinglishLabel: 'Vyapaar Analysis aur Charts dekhein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.scrollIntoView({ behavior: 'smooth', block: 'start', inline: 'nearest' }),
  },
  'billing.pos': {
    id: 'billing.pos',
    label: 'Populate Bill Cart',
    hinglishLabel: 'Bill mein item daalein aur Confirm karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'write_confirm',
    prefill: (el, payload) => {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      dispatchSarthiEvent('sarthi:bill-prefill', payload ?? {});
    },
    execute: () => {}, // Only the bound form's manual review can submit.
  },
  'billing.clear': {
    id: 'billing.clear',
    label: 'Clear Current Bill Cart',
    hinglishLabel: 'Bill cart khaali karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'write_confirm',
    execute: () => dispatchSarthiEvent('sarthi:bill-clear', {}),
  },
  'billing.save': {
    id: 'billing.save',
    label: 'Save & Commit Bill',
    hinglishLabel: 'Bill save karne ke liye Confirm karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'write_confirm',
    prefill: (el) => {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    },
    execute: () => {}, // See useFinancialReview.
  },
  'btn.export_pdf': {
    id: 'btn.export_pdf',
    label: 'Export PDF Report',
    hinglishLabel: 'PDF Report download karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'btn.export_excel': {
    id: 'btn.export_excel',
    label: 'Export Excel Sheet',
    hinglishLabel: 'Excel Sheet download karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'btn.export_csv': {
    id: 'btn.export_csv',
    label: 'Export CSV Report',
    hinglishLabel: 'CSV file download karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'btn.print_bill': {
    id: 'btn.print_bill',
    label: 'Print / Preview Bill',
    hinglishLabel: 'Bill print preview kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => clickElement(el, payload),
  },
  'btn.cancel_bill': {
    id: 'btn.cancel_bill',
    label: 'Cancel Saved Bill (Owner Only)',
    hinglishLabel: 'Bill cancel karein (Sirf Owner)',
    allowedRoles: ['owner'],
    risk: 'write_confirm',
    prefill: (el) => {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
    },
    execute: (el, payload) => clickElement(el, payload),
  },
  'input.ask_business': {
    id: 'input.ask_business',
    label: 'Ask Business Question',
    hinglishLabel: 'Yahan apna sawaal poochein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      el.focus();
    },
  },
  'form.khata_add': {
    id: 'form.khata_add',
    label: 'Add Khata / Udhaar Entry',
    hinglishLabel: 'Udhaar / Jama entry bharein aur Confirm karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'write_confirm',
    prefill: (el, payload) => {
      el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' });
      dispatchSarthiEvent('sarthi:khata-prefill', payload ?? {});
    },
    execute: () => {}, // See useFinancialReview.
  },
  'theme.dark': {
    id: 'theme.dark',
    label: 'Switch light or dark',
    hinglishLabel: 'Ujla ya gehra rang',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.click(),
  },
  'text.large': {
    id: 'text.large',
    label: 'Large text',
    hinglishLabel: 'Badi likhai',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.click(),
  },
  'home.mode.simple': {
    id: 'home.mode.simple',
    label: 'Simple Home',
    hinglishLabel: 'Simple Home',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.click(),
  },
  'home.mode.pro': {
    id: 'home.mode.pro',
    label: 'Detailed Home',
    hinglishLabel: 'Detailed Home',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el) => el.click(),
  },
  'mode.guide': {
    id: 'mode.guide',
    label: 'Switch to Guide Mode',
    hinglishLabel: 'Guide mode lagayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-mode', { mode: 'guide' }),
  },
  'mode.approve': {
    id: 'mode.approve',
    label: 'Switch to Approve Mode',
    hinglishLabel: 'Approve mode lagayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-mode', { mode: 'approve' }),
  },
  'mode.auto': {
    id: 'mode.auto',
    label: 'Switch to Auto Mode',
    hinglishLabel: 'Auto mode chalu karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-mode', { mode: 'handsfree' }),
  },
  'role.staff': {
    id: 'role.staff',
    label: 'Switch to Staff Role',
    hinglishLabel: 'Staff mode mein jayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-role', { role: 'staff' }),
  },
  'role.owner': {
    id: 'role.owner',
    label: 'Switch to Owner Role',
    hinglishLabel: 'Owner mode kholein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-role', { role: 'owner' }),
  },
  'lang.hi': {
    id: 'lang.hi',
    label: 'Switch UI to Hindi',
    hinglishLabel: 'Hindi bhasha lagayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-lang', { lang: 'hi' }),
  },
  'lang.hinglish': {
    id: 'lang.hinglish',
    label: 'Switch UI to Hinglish',
    hinglishLabel: 'Hinglish lagayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-lang', { lang: 'hinglish' }),
  },
  'lang.en': {
    id: 'lang.en',
    label: 'Switch UI to English',
    hinglishLabel: 'English bhasha lagayein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: () => dispatchSarthiEvent('sarthi:set-lang', { lang: 'en' }),
  },
  'scroll.main': {
    id: 'scroll.main',
    label: 'Scroll Workspace',
    hinglishLabel: 'Page upar / neeche scroll karein',
    allowedRoles: ['owner', 'staff'],
    risk: 'safe_read_nav',
    execute: (el, payload) => {
      const dir = payload?.direction === 'up' ? -1 : 1;
      const amount = typeof payload?.amount === 'number' ? payload.amount : 480;
      if (el.scrollHeight > el.clientHeight + 8) {
        el.scrollBy({ top: dir * amount, behavior: 'smooth' });
      } else {
        window.scrollBy({ top: dir * amount, behavior: 'smooth' });
      }
    },
  },
};

/** The control, or null when it is absent or inside a closed menu or panel. */
export function findSarthiElement(targetId: string): HTMLElement | null {
  const el = document.querySelector<HTMLElement>(`[data-sarthi-id="${CSS.escape(targetId)}"]`);
  return el && el.getClientRects().length > 0 ? el : null;
}

/** Controls that live in the "Aur" menu, the assistant panel, or the detailed view of Hisaab. */
export function homeOfControl(targetId: string): 'more' | 'assistant' | 'analysis' | null {
  if (/^(nav\.(data_sources|settings|help)|role\.|lang\.|theme\.|text\.)/.test(targetId)) return 'more';
  if (targetId.startsWith('mode.')) return 'assistant';
  if (targetId.startsWith('btn.export_') || targetId === 'input.ask_business') return 'analysis';
  return null;
}

export function isRoleAllowedForAction(
  targetId: string,
  role: SarthiRole,
  stepAllowedRoles?: SarthiRole[]
): boolean {
  const reg = SARTHI_ACTION_REGISTRY[targetId as SarthiDomId];
  const effectiveRoles = stepAllowedRoles ?? reg?.allowedRoles ?? ['owner', 'staff'];
  return effectiveRoles.includes(role);
}
