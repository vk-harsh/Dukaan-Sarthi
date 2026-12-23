import { useEffect, useRef, useState } from 'react';
import { type ClarificationOption, type PurchaseListDraft, numbered, useAsistent } from '../../hooks/useApi';
import { hasOpenForm, useFinancialReview } from '../../hooks/useFinancialReview';
import type { UILanguage } from '../../i18n/strings';
import {
  SARTHI_ACTION_REGISTRY,
  type SarthiActionStep,
  type SarthiDomId,
  type SarthiRole,
  findSarthiElement,
  homeOfControl,
  isRoleAllowedForAction,
} from '../../registry/actionRegistry';
import { type AgentId, isValidAgentId } from '../../registry/semanticIds';
import { pick } from '../../ui/kit';
import type { BillPatch } from '../BillingPOS';
import { type Answer, type Analysis, withoutCostFields } from '../Dashboard/useAnalysis';
import type { VirtualCursorState } from '../SkydiveOverlay/VirtualCursor';
import type { ChatMessage, CopilotMode } from './AsistentPanel';

const IDLE: Omit<VirtualCursorState, 'mode'> = {
  active: false,
  phase: 'idle',
  targetId: null,
  targetRect: null,
  label: '',
  hinglishLabel: '',
};
// A menu, panel or lazily loaded screen may still be opening, so keep looking for its controls for two seconds.
const RETRY_MS = 50;
const RETRIES = 40;
/** Longer than any answer worked out on this computer, short enough that a stuck one does not block the shop. */
const SLOW_REPLY_MS = 1500;
// The command service names a preference; these are the buttons that set it.
const PREFERENCE_BUTTON: Record<string, string> = {
  'font.large': 'text.large', 'theme.light': 'theme.dark', 'home.mode.detailed': 'home.mode.pro',
};

function rectOf(el: HTMLElement) {
  const { left, top, width, height } = el.getBoundingClientRect();
  return { left, top, width, height };
}

interface SarthiOptions {
  mode: CopilotMode;
  role: SarthiRole;
  uiLang: UILanguage;
  analysis: Analysis;
  showSpotlight: (agentId: AgentId, instruction: string) => boolean;
  /** Open the menu, panel or view that holds this control. */
  reveal: (targetId: string) => void;
  /** On a small screen the assistant panel lies over the page. Move it away from the control being pointed at. */
  uncover: (target: { left: number; width: number }) => void;
  onPlanEnd: () => void;
  onReply: () => void;
  onFallback: (reason: string) => void;
  openHome: () => void;
  openKhata: () => void;
  openQuestions: () => void;
}

/** Turns a typed or spoken sentence into a guided, confirmed or automatic action on the screen. */
export function useSarthi({
  mode,
  role,
  uiLang,
  analysis,
  showSpotlight,
  reveal,
  uncover,
  onPlanEnd,
  onReply,
  onFallback,
  openHome,
  openKhata,
  openQuestions,
}: SarthiOptions) {
  const api = useAsistent();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [cursor, setCursor] = useState<VirtualCursorState>({ ...IDLE, mode: 'guide' });
  const [assistantStatus, setAssistantStatus] = useState<'idle' | 'working' | 'partial' | 'unavailable'>('idle');
  const [lastSource, setLastSource] = useState<'local' | 'ollama' | 'gemini'>('local');
  const [clarifications, setClarifications] = useState<ClarificationOption[]>([]);
  const [purchaseDraft, setPurchaseDraft] = useState<PurchaseListDraft | null>(null);
  /** The list stays under the reply that made it, so that later answers come below it and are seen. */
  const [draftTurn, setDraftTurn] = useState(0);
  const [purchaseDraftAfter, setPurchaseDraftAfter] = useState<string>();
  useEffect(() => setPurchaseDraftAfter(messages[messages.length - 1]?.id), [draftTurn]);
  const plan = useRef<{
    steps: SarthiActionStep[];
    index: number;
    downgradedFromAuto: boolean;
    spokenConfirmAllowed: boolean;
    operationId?: string;
    roleAtBind: SarthiRole;
  }>({
    steps: [],
    index: 0,
    downgradedFromAuto: false,
    spokenConfirmAllowed: false,
    roleAtBind: role,
  });
  const opSeq = useRef(0);
  const cancelSeq = useRef(0);
  /** The sentence being worked on, named here so that Stop reaches it even if it gets to the server first. */
  const sentence = useRef<string>();
  /** Settles when the sentence before this one has been dealt with. */
  const turn = useRef<Promise<void>>(Promise.resolve());
  const askSeq = useRef(0);
  const confirmingRef = useRef(false);
  const reviewing = cursor.phase === 'waiting_approval' && cursor.step?.risk === 'write_confirm' &&
    ['form.khata_add', 'billing.pos', 'billing.save'].includes(cursor.targetId ?? '');
  const review = useFinancialReview(reviewing ? cursor.targetId : null, reviewing ? plan.current.operationId : undefined);
  const roleRef = useRef(role);
  roleRef.current = role;
  const phase = useRef<VirtualCursorState['phase']>('idle');
  phase.current = cursor.phase;
  const timer = useRef<number>();
  const later = (next: () => void, ms: number) => {
    window.clearTimeout(timer.current);
    const seq = cancelSeq.current;
    timer.current = window.setTimeout(() => {
      if (seq === cancelSeq.current) next();
    }, ms);
  };

  const t = (hinglish: string, hi: string, en: string) => pick(uiLang, hinglish, hi, en);
  const stepText = (step: SarthiActionStep) => (uiLang === 'en' ? step.label || step.hinglish_label : step.hinglish_label);

  const add = (sender: ChatMessage['sender'], text: string) => {
    setMessages((prev) => [...prev, { id: `${sender}-${Date.now()}-${prev.length}`, sender, text }]);
    onReply();
  };
  const reply = (text: string) => add('asistent', text);

  const resetCursor = () => {
    window.clearTimeout(timer.current);
    plan.current = { steps: [], index: 0, downgradedFromAuto: false, spokenConfirmAllowed: false, roleAtBind: role };
    setCursor({ ...IDLE, mode });
    onPlanEnd();
  };

  // Security invariant: changing Owner/Staff role immediately invalidates any pending confirmation or active plan.
  // The conversation goes with the person: staff must not read the owner's profit answers, also not one still on its way.
  useEffect(() => {
    cancelSeq.current += 1;
    opSeq.current += 1;
    setMessages([]);
    setPurchaseDraft(null);
    setAssistantStatus('idle');
    setClarifications([]);
    if (plan.current.roleAtBind !== role && plan.current.steps.length > 0) {
      resetCursor();
    }
  }, [role]);

  const launchStep = (
    steps: SarthiActionStep[],
    idx: number,
    tries = 0,
    meta?: { operationId?: string; spokenConfirmAllowed?: boolean },
  ) => {
    if (idx >= steps.length) {
      resetCursor();
      return;
    }
    const step = steps[idx];
    if (!isRoleAllowedForAction(step.target_id, role, step.allowed_roles)) {
      resetCursor();
      reply(t(`"${step.label}" sirf maalik kar sakte hain.`, `"${step.label}" सिर्फ़ मालिक कर सकते हैं।`, `Only the owner can perform "${step.label}".`));
      return;
    }

    // If this is step 0 of a multi-step pre-fill write (e.g. open nav.billing -> form.khata_add)
    // in Approve or Auto mode, navigate safely first so the target form mounts in the DOM.
    const nextStep = steps[idx + 1];
    if (
      (mode === 'approve' || mode === 'handsfree') &&
      step.risk === 'safe_read_nav' &&
      nextStep &&
      nextStep.risk === 'write_confirm'
    ) {
      const navEl = findSarthiElement(step.target_id);
      if (navEl) {
        SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(navEl, step.payload);
      }
      later(() => launchStep(steps, idx + 1, 0, meta), 90);
      return;
    }

    const el = findSarthiElement(step.target_id);
    if (!el) {
      // Guide mode never moves to another screen by itself.
      if (tries === 0 && !(mode === 'guide' && homeOfControl(step.target_id) === 'analysis')) reveal(step.target_id);
      if (tries < RETRIES) {
        later(() => launchStep(steps, idx, tries + 1, meta), RETRY_MS);
        return;
      }
      resetCursor();
      reply(
        homeOfControl(step.target_id) === 'analysis'
          ? t(
              `"${step.hinglish_label}" Hisaab mein hai. Hisaab kholein, phir "Aur jaankari" dabaiye.`,
              `"${step.hinglish_label}" हिसाब में है। हिसाब खोलें, फिर "और जानकारी" दबाइए।`,
              `"${stepText(step)}" is in Reports. Open Reports, then click "More analysis".`
            )
          : t(
              `"${step.hinglish_label}" abhi screen par nahi hai. Pehle sahi screen kholein.`,
              `"${step.hinglish_label}" अभी स्क्रीन पर नहीं है। पहले सही स्क्रीन खोलें।`,
              `"${stepText(step)}" is not on screen right now. Open the matching screen first.`
            )
      );
      return;
    }

    el.scrollIntoView({ block: 'center', inline: 'nearest' });
    const downgraded = mode === 'handsfree' && step.risk === 'write_confirm';
    if (mode === 'approve' || downgraded) {
      SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.prefill?.(el, step.payload);
    }

    const rect = rectOf(el);
    if (homeOfControl(step.target_id) !== 'assistant') uncover(rect);
    const spokenAllowed = step.risk === 'write_confirm' ? false : Boolean(meta?.spokenConfirmAllowed);
    plan.current = {
      steps,
      index: idx,
      downgradedFromAuto: downgraded,
      spokenConfirmAllowed: spokenAllowed,
      operationId: meta?.operationId,
      roleAtBind: role,
    };
    setCursor({
      active: true,
      phase: 'animating',
      mode,
      downgradedFromAuto: downgraded,
      targetId: step.target_id,
      targetRect: rect,
      label: step.label,
      hinglishLabel: step.hinglish_label,
      step,
    });
  };


  const onCursorArrived = () => {
    const { steps, index, downgradedFromAuto } = plan.current;
    const step = steps[index];
    const el = step && findSarthiElement(step.target_id);
    if (!el) {
      resetCursor();
      return;
    }

    if (mode === 'guide') {
      // Guide Mode: highlight with Hinglish tooltip ONLY — NEVER click or submit
      setCursor((prev) => ({ ...prev, phase: 'guiding' }));
      reply(t(`"${step.hinglish_label}": yahan khud dabaiye.`, `"${step.hinglish_label}": यहाँ खुद दबाइए।`, `"${stepText(step)}": click here yourself.`));
      return;
    }

    if (mode === 'approve' || step.risk === 'write_confirm' || downgradedFromAuto) {
      // Approve Mode (or Auto->Approve safety downgrade on writes): wait for Confirm [Enter] / Cancel [Esc]
      setCursor((prev) => ({ ...prev, phase: 'waiting_approval' }));
      return;
    }

    // Auto Mode + safe_read_nav: execute safe click / scroll / export / navigation automatically
    SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(el, step.payload);
    reply(t(`Ho gaya: ${step.hinglish_label}`, `हो गया: ${step.hinglish_label}`, `Done: ${stepText(step)}`));
    continueAfter(steps, index, 120);
  };

  const confirm = async () => {
    // Double-click / duplicate-callback guard: one confirmation executes at most once.
    if (confirmingRef.current) return;
    const { steps, index, roleAtBind, operationId, spokenConfirmAllowed } = plan.current;
    const step = steps[index];
    if (!step) {
      resetCursor();
      return;
    }
    if (roleAtBind !== role || !isRoleAllowedForAction(step.target_id, role, step.allowed_roles)) {
      resetCursor();
      reply(t('Role badal gaya hai. Dobara check karke shuru karein.', 'भूमिका बदल गई है। कृपया दोबारा जाँचकर शुरू करें।', 'Role changed. Please review and start again.'));
      return;
    }
    confirmingRef.current = true;
    const myCancel = cancelSeq.current;
    const isDurableSave = step.target_id === 'form.khata_add' || step.target_id === 'billing.pos' || step.target_id === 'billing.save';
    const el = findSarthiElement(step.target_id);
    if (!el) {
      confirmingRef.current = false;
      resetCursor();
      return;
    }
    if (!isDurableSave) {
      SARTHI_ACTION_REGISTRY[step.target_id as SarthiDomId]?.execute(el, step.payload);
      reply(t(`Aapne haan kaha: ${step.hinglish_label}`, `आपने हाँ कहा: ${step.hinglish_label}`, `Confirmed: ${stepText(step)}`));
      continueAfter(steps, index, 100, { operationId, spokenConfirmAllowed });
      window.setTimeout(() => { confirmingRef.current = false; }, 250);
      return;
    }

    if (!review.submit || !operationId || !reviewing) {
      confirmingRef.current = false;
      return;
    }
    // A private promise for this exact revision. Other saves cannot settle it.
    const submit = review.submit;
    const uncertain = t('Dobara save karne se pehle record dekhein.', 'दोबारा सेव करने से पहले रिकॉर्ड देखें।', 'Check recent records before retrying.');
    const active = () => myCancel === cancelSeq.current && role === roleRef.current;
    let deadline: number | undefined;
    try {
      const result = submit();
      resetCursor();
      const ref = await Promise.race([result, new Promise<undefined>(resolve => {
        deadline = window.setTimeout(() => resolve(undefined), 15000);
      })]);
      if (active()) reply(ref ? t(`Save ho gaya (${ref})`, `सेव हो गया (${ref})`, `Saved (${ref})`) : uncertain);
    } catch {
      if (active()) reply(uncertain);
    } finally {
      window.clearTimeout(deadline);
      confirmingRef.current = false;
    }
  };

  const continueAfter = (
    steps: SarthiActionStep[],
    index: number,
    delayMs: number,
    meta?: { operationId?: string; spokenConfirmAllowed?: boolean },
  ) => {
    if (index + 1 < steps.length) later(() => launchStep(steps, index + 1, 0, meta), delayMs);
    else resetCursor();
  };

  const cancel = () => {
    opSeq.current += 1;
    cancelSeq.current += 1;
    setAssistantStatus('idle');
    setClarifications([]);
    void api.cancelAssistant({ clear_memory: false, operation_id: sentence.current }).catch(() => {});
    resetCursor();
    reply(confirmingRef.current
      ? t('Pehle record dekhein.', 'पहले रिकॉर्ड देखें।', 'Check recent records for the save result.')
      : t('Rok diya.', 'रोक दिया।', 'Stopped.'));
  };

  const kill = () => {
    opSeq.current += 1;
    cancelSeq.current += 1;
    setAssistantStatus('idle');
    setClarifications([]);
    void api.cancelAssistant({ clear_memory: false, operation_id: sentence.current }).catch(() => {});
    resetCursor();
    reply(t('Sarthi turant ruk gaya. Baaki kaam cancel hai.', 'सारथी तुरंत रुक गया। बाकी काम कैंसल है।', 'Sarthi stopped immediately. Remaining steps cancelled.'));
  };

  // Once the person has pressed the button that Guide mode points at, the pointer has done its work.
  useEffect(() => {
    if (cursor.phase !== 'guiding' || !cursor.targetId) return;
    const target = findSarthiElement(cursor.targetId);
    target?.addEventListener('click', resetCursor);
    return () => target?.removeEventListener('click', resetCursor);
  }, [cursor.phase, cursor.targetId]);

  /** Opening or closing a panel moves the controls, so the highlight must follow its target. */
  const realignCursor = () =>
    setCursor((prev) => {
      const el = prev.active && prev.targetId ? findSarthiElement(prev.targetId) : null;
      return el ? { ...prev, targetRect: rectOf(el) } : prev;
    });

  const describeAnswer = (q: string, answer: Answer | null): string => {
    if (!answer || answer.rows.length === 0) return t(`"${q}" ka koi record nahi mila.`, `"${q}" का कोई रिकॉर्ड नहीं मिला।`, `No records found for "${q}".`);
    const lines = answer.rows.slice(0, 5).map((full, i) => {
      const row = role === 'staff' ? withoutCostFields(full) : full;
      const keys = Object.keys(row);
      const labelKey =
        keys.find((k) => /product_name|product|item|customer_name|customer|category|month|slab/i.test(k)) ||
        keys.find((k) => typeof row[k] === 'string') ||
        keys[0];
      const valKey =
        keys.find((k) => /^(total_sales|total_amount|sales|revenue|due_amount)$/i.test(k)) ||
        keys.find((k) => /^(units_sold|quantity|current_stock|unit_price)$/i.test(k));
      const label = labelKey ? String(row[labelKey] ?? '—') : '—';
      if (!valKey || row[valKey] === undefined || row[valKey] === null) return `${i + 1}. ${label}`;
      return `${i + 1}. ${label} (${/sales|amount|revenue|price/i.test(valKey) ? '₹' : ''}${row[valKey]})`;
    });
    return lines.join('\n');
  };

  const answerQuestion = async (q: string) => {
    // A cashier in the middle of a bill or khata entry gets the answer here and stays on the form.
    if (!hasOpenForm()) openQuestions();
    analysis.setQuestion(q);
    reply(describeAnswer(q, await analysis.runQuestion(q)));
  };

  /** True when the sentence was understood and dealt with. */
  const runSentence = async (
    text: string,
    inputSource: 'typed' | 'microphone' | 'wake_word' | 'shortcut' = 'typed',
  ): Promise<{ handled: boolean; allowAiFallback: boolean }> => {
    const myCancel = cancelSeq.current;
    // Two corrections typed quickly are both done, in order. A reply that never comes holds the next one up only briefly.
    const before = turn.current;
    let finish = () => {};
    turn.current = new Promise((resolve) => { finish = resolve; });
    setAssistantStatus('working');
    await Promise.race([before, new Promise((resolve) => window.setTimeout(resolve, SLOW_REPLY_MS))]);
    if (myCancel !== cancelSeq.current) {
      finish();
      return { handled: true, allowAiFallback: false };
    }
    const mine = ++askSeq.current;
    const name = `op_${crypto.randomUUID()}`;
    sentence.current = name;
    try {
      const routed = await api.routeIntent(text, { input_source: inputSource, lang: uiLang, planner_mode: 'bounded', operation_id: name });
      if (sentence.current === name) sentence.current = undefined;
      if (myCancel !== cancelSeq.current) {
        return { handled: true, allowAiFallback: false };
      }
      if (mine !== askSeq.current) {
        // A newer sentence is already being handled. A late answer may still be read, but nothing late may act.
        if (routed.tool_name && routed.execution_status === 'succeeded' && routed.message) reply(routed.message);
        else if (!routed.cancelled) {
          reply(t(
            `"${text}" nahi kiya, kyunki uske baad naya message aa gaya. Zaroorat ho to dobara likhein.`,
            `"${text}" नहीं किया, क्योंकि उसके बाद नया संदेश आ गया। ज़रूरत हो तो दोबारा लिखें।`,
            `I did not do "${text}", because a newer message came after it. Write it again if you still need it.`,
          ));
        }
        return { handled: true, allowAiFallback: false };
      }
      setLastSource(routed.ai_used === 'gemini' ? 'gemini' : routed.ai_used === 'ollama' ? 'ollama' : 'local');
      setAssistantStatus(routed.execution_status === 'partial' ? 'partial' : 'idle');
      if (routed.draft_preview && routed.draft_preview.unsaved) {
        setPurchaseDraft(routed.draft_preview);
        setDraftTurn((n) => n + 1);
      }
      const { fallback_to_local, fallback_reason } = routed as { fallback_to_local?: boolean; fallback_reason?: string };
      if (fallback_to_local) {
        setAssistantStatus('unavailable');
        onFallback(fallback_reason || t('Gemini nahi mila, isi computer se jawab diya.', 'Gemini नहीं मिला, इसी कंप्यूटर से जवाब दिया।', 'Gemini unavailable; answered locally on this computer.'));
      }
      const allowFb = routed.allow_ai_fallback !== false;

      // Negated, quoted, help guidance, or no-active-draft responses — NEVER execute or forward to AI fallback!
      if (
        routed.sub_intent === 'negated_command' ||
        routed.sub_intent === 'quoted_ignored' ||
        routed.sub_intent === 'cannot_send_money' ||
        routed.sub_intent === 'help_guidance' ||
        routed.sub_intent === 'contrastive_edit' ||
        routed.sub_intent === 'no_active_draft' ||
        routed.sub_intent === 'clarification_resolved' ||
        routed.sub_intent === 'clarification_stale' ||
        routed.sub_intent === 'edit_purchase_list_draft'
      ) {
        setClarifications([]);
        if (routed.message) reply(routed.message);
        return { handled: true, allowAiFallback: false };
      }

      // Ambiguous clarification (e.g., tense-ambiguous `kal ki bikri`, duplicate tea or customer)
      if (routed.execution_status === 'needs_clarification' && routed.clarification_options && routed.clarification_options.length > 0) {
        setClarifications(routed.clarification_options);
        const opts = routed.clarification_options.map((o) => numbered(o) + o.label).join('\n');
        reply(`${routed.message || ''}\n${opts}`.trim());
        return { handled: true, allowAiFallback: false };
      }
      setClarifications([]);
      if (routed.execution_status === 'needs_clarification' && routed.message) {
        reply(routed.message);
        return { handled: true, allowAiFallback: false };
      }

      // Allowlisted business / prediction / bounded planner results return exact structured answers right in chat!
      if (
        routed.tool_name &&
        (routed.execution_status === 'succeeded' || routed.execution_status === 'partial') &&
        routed.message
      ) {
        reply(routed.message);
        return { handled: true, allowAiFallback: false };
      }
      if (routed.sub_intent === 'forecast_and_order_list' && routed.message) {
        reply(routed.message);
        return { handled: true, allowAiFallback: false };
      }

      // Hard safety gate: spoken/wake-word/conversational "yes" NEVER confirms when spoken_confirm_allowed === false!
      if (
        routed.intent_type === 'CONTROL' &&
        (routed.sub_intent === 'confirm_pending' || routed.sub_intent === 'confirm_blocked')
      ) {
        if (phase.current === 'waiting_approval' && plan.current.steps.length > 0) {
          const activeStep = plan.current.steps[plan.current.index];
          const isWrite = activeStep?.risk === 'write_confirm';
          if (
            routed.sub_intent === 'confirm_blocked' ||
            inputSource === 'microphone' ||
            inputSource === 'wake_word' ||
            isWrite ||
            !plan.current.spokenConfirmAllowed
          ) {
            reply(
              t(
                'Safety ke liye paise wale badlaav save karne ke liye Confirm button ya Enter dabayein.',
                'सुरक्षा के लिए पैसे वाले बदलाव सेव करने हेतु Confirm बटन या Enter दबाएँ।',
                'For safety, press the Confirm button or Enter to save financial changes.'
              )
            );
            return { handled: true, allowAiFallback: false };
          }
          confirm();
        } else {
          reply(t('Abhi haan karne ke liye kuch baaki nahi hai.', 'अभी हाँ करने के लिए कुछ बाकी नहीं है।', 'Nothing is waiting for confirmation right now.'));
        }
        return { handled: true, allowAiFallback: false };
      }

      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'cancel_pending') {
        if (phase.current !== 'idle') cancel();
        else reply(routed.message || t('Abhi cancel karne ke liye kuch nahi hai.', 'अभी कैंसल करने के लिए कुछ नहीं है।', 'Nothing to cancel right now.'));
        return { handled: true, allowAiFallback: false };
      }
      if (routed.sub_intent === 'update_bill_draft' && routed.patch) {
        const patch: BillPatch = { ...routed.patch };
        window.dispatchEvent(new CustomEvent('sarthi:bill-patch', { detail: patch }));
        reply(
          !patch.result
            ? t('Pehle bill kholein.', 'पहले बिल खोलें।', 'Open the bill first.')
            : patch.result.ok
              ? t(`Bill badal diya: ${patch.result.text}. Save karne se pehle dekhein.`, `बिल बदल दिया: ${patch.result.text}। सेव करने से पहले देखें।`, `Bill changed: ${patch.result.text}. Check it before saving.`)
              : patch.result.text
        );
        return { handled: true, allowAiFallback: false };
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'update_khata_draft' && routed.patch) {
        openKhata();
        const p = routed.patch;
        const cSeq = cancelSeq.current;
        window.setTimeout(() => {
          if (cSeq === cancelSeq.current) {
            window.dispatchEvent(new CustomEvent('sarthi:khata-patch', { detail: p }));
          }
        }, 40);
        const parts: string[] = [];
        if (p.customer) parts.push(p.customer);
        if (p.amount) parts.push(`₹${p.amount}`);
        if (p.entry_type) parts.push(p.entry_type === 'credit' ? t('Jama (lena)', 'जमा (लेना)', 'Payment received') : t('Udhaar (dena)', 'उधार (देना)', 'Credit sale'));
        if (p.payment_mode) parts.push({ cash: t('Cash', 'नकद', 'Cash'), upi: 'UPI', bank: t('Bank', 'बैंक', 'Bank') }[p.payment_mode] ?? p.payment_mode);
        if (p.note) parts.push(p.note);
        if (p.replace_from && p.replace_to) parts.push(`${p.replace_from} → ${p.replace_to}`);
        reply(
          t(
            `Khata badal diya: ${parts.join(' · ')}. Save karne se pehle dekhein.`,
            `खाता बदल दिया: ${parts.join(' · ')}। सेव करने से पहले देखें।`,
            `Updated credit entry: ${parts.join(' · ')}. Check it before saving.`
          )
        );
        return { handled: true, allowAiFallback: false };
      }
      if (routed.intent_type === 'CONTROL' && routed.sub_intent === 'wake_greeting') {
        reply(t('Haan ji, boliye. Kya karna hai?', 'हाँ जी, बोलिए। क्या करना है?', 'Yes, I am listening. How can I help?'));
        return { handled: true, allowAiFallback: false };
      }
      if (routed.sub_intent === 'set_theme' && routed.ui_plan?.[0]) {
        // One button switches both ways, so pressing it when the colour is already right would undo it.
        const wantsDark = routed.ui_plan[0].payload?.theme === 'dark';
        if (wantsDark === document.documentElement.classList.contains('dark')) {
          reply(t('Yeh rang pehle se laga hai.', 'यह रंग पहले से लगा है।', 'That is already on.'));
          return { handled: true, allowAiFallback: false };
        }
      }
      if (routed.sub_intent === 'set_home_mode' && mode !== 'guide') openHome();
      if (routed.ui_plan && routed.ui_plan.length > 0 && (routed.intent_type === 'CONTROL' || routed.intent_type === 'WRITE')) {
        if (routed.message && (routed.sub_intent === 'switch_screen' || routed.intent_type === 'WRITE')) reply(routed.message);
        const steps = (routed.ui_plan as SarthiActionStep[]).map((s) => ({ ...s, target_id: PREFERENCE_BUTTON[s.target_id] ?? s.target_id }));
        launchStep(steps, 0, 0, {
          operationId: routed.operation_id,
          spokenConfirmAllowed: Boolean(routed.spoken_confirm_allowed),
        });
        return { handled: true, allowAiFallback: false };
      }
      if (routed.intent_type === 'READ') {
        if (analysis.tables.length === 0) {
          reply(
            t(
              'Abhi koi data nahi hai. Pehle bill banaiye, ya "Aur" mein se file laaiye.',
              'अभी कोई डेटा नहीं है। पहले बिल बनाइए, या "और" में से फ़ाइल लाइए।',
              'No data yet. Create a bill first, or import a file from "More".'
            )
          );
          return { handled: true, allowAiFallback: false };
        }
        await answerQuestion(routed.clean_text || text);
        return { handled: true, allowAiFallback: false };
      }
      return { handled: false, allowAiFallback: allowFb };
    } catch (err) {
      if (myCancel !== cancelSeq.current) return { handled: true, allowAiFallback: false };
      setAssistantStatus('unavailable');
      if (err instanceof Error && /owner permission required|403/i.test(err.message)) {
        reply(t('Yeh sirf maalik kar sakte hain.', 'यह सिर्फ़ मालिक कर सकते हैं।', 'Only the owner can do this.'));
        return { handled: true, allowAiFallback: false };
      }
      return { handled: false, allowAiFallback: false };
    } finally {
      finish();
    }
  };

  const notUnderstood = (text: string) =>
    reply(
      t(
        `"${text}" samajh nahi aaya. Aise bolein: "billing kholo", "sabse zyada kya bika", "Sharma ji ke 500 udhaar likh do".`,
        `"${text}" समझ नहीं आया। ऐसे बोलें: "billing kholo", "sabse zyada kya bika", "Sharma ji ke 500 udhaar likh do"।`,
        `Did not understand "${text}". Try: "open billing", "what sold the most", or "add 500 credit for Sharma".`
      )
    );

  const send = async (message: string) => {
    add('user', message);
    const resRoute = await runSentence(message, 'typed');
    if (resRoute.handled) return;
    if (!resRoute.allowAiFallback) {
      notUnderstood(message);
      return;
    }
    const mySeq = opSeq.current;
    try {
      const res = await api.chat(message);
      if (mySeq !== opSeq.current) return;
      const action = String(res.result?.action || '');
      const params = (res.result?.params as Record<string, unknown> | undefined) || {};

      if (action === 'in_app_query' && analysis.tables.length > 0) {
        await answerQuestion(String(params.question || message));
        return;
      }
      if (action === 'in_app_guide' && isValidAgentId(String(params.target_agent_id))) {
        const shown = showSpotlight(String(params.target_agent_id) as AgentId, String(params.instruction || message));
        if (shown) {
          reply(t('Screen par dekhiye, wahan gola bana diya hai.', 'स्क्रीन पर देखिए, वहाँ गोला बना दिया है।', 'Look at the screen — I highlighted it for you.'));
          return;
        }
      } else if (action === 'in_app_export') {
        const cmd = String(params.command || '');
        await analysis.exportRows(cmd.includes('pdf') ? 'pdf' : cmd.includes('excel') ? 'xlsx' : 'csv');
        return;
      }
      notUnderstood(message);
    } catch (err) {
      if (mySeq !== opSeq.current) return;
      reply(err instanceof Error ? err.message : t('Sarthi se jawab nahi mila.', 'सारथी से जवाब नहीं मिला।', 'Could not get a reply from Sarthi.'));
    }
  };

  const hear = async (audioBase64: string, language: 'auto' | 'en' | 'hi') => {
    const mySeq = ++opSeq.current;
    try {
      const res = await api.voice(audioBase64, language);
      if (mySeq !== opSeq.current) return;
      if (res.error_code === 'speech_model_missing') {
        reply(t('Bolkar chalane wala model is computer par nahi hai. Neeche likh dein.', 'बोलकर चलाने वाला मॉडल इस कंप्यूटर पर नहीं है। नीचे लिख दें।', 'Speech recognition is not installed on this computer. Please type instead.'));
        return;
      }
      if (!res.transcript) {
        reply(t('Awaaz sunayi nahi di. Mic ke paas saaf bolein.', 'आवाज़ सुनाई नहीं दी। माइक के पास साफ़ बोलें।', 'Could not hear clearly. Please speak closer to the mic.'));
        return;
      }
      add('user', res.transcript);
      // Unified pipeline: ALL voice transcripts flow through runSentence with input_source='microphone'.
      const routeOut = await runSentence(res.transcript, 'microphone');
      if (!routeOut.handled) {
        notUnderstood(res.transcript);
      }
    } catch (err) {
      if (mySeq !== opSeq.current) return;
      reply(err instanceof Error ? err.message : t('Awaaz samajh nahi aayi.', 'आवाज़ समझ नहीं आई।', 'Could not understand the audio.'));
    }
  };

  const hearWakeCommand = async (command: string) => {
    add('user', command);
    const routeOut = await runSentence(command, 'wake_word');
    if (!routeOut.handled) notUnderstood(command);
  };

  const updateDraftQty = (productId: number, qty: number) => {
    setPurchaseDraft((prev) => {
      if (!prev) return prev;
      const cleanQty = Math.max(0.1, Number.isFinite(qty) ? qty : 1);
      const next = {
        ...prev,
        items: prev.items.map((it) => (it.product_id === productId ? { ...it, suggested_qty: cleanQty } : it)),
      };
      void api.syncAssistantDraft({ kind: 'purchase_list', draft_id: next.draft_id, data: next as unknown as Record<string, unknown> }).catch(() => {});
      return next;
    });
  };

  const removeDraftItem = (productId: number) => {
    setPurchaseDraft((prev) => {
      if (!prev) return prev;
      const items = prev.items.filter((it) => it.product_id !== productId);
      if (items.length === 0) {
        void api.syncAssistantDraft({ kind: 'clear_purchase_list' }).catch(() => {});
        return null;
      }
      const next = { ...prev, items, product_ids: items.map((i) => i.product_id) };
      void api.syncAssistantDraft({ kind: 'purchase_list', draft_id: next.draft_id, data: next as unknown as Record<string, unknown> }).catch(() => {});
      return next;
    });
  };

  const discardDraft = () => {
    setPurchaseDraft(null);
    void api.syncAssistantDraft({ kind: 'clear_purchase_list' }).catch(() => {});
    reply(t('Unsaved purchase list hata di. Koi stock ya kharid nahi badli.', 'असहेजी खरीद सूची हटा दी। कोई स्टॉक या खरीद नहीं बदली।', 'Discarded unsaved purchase list. No inventory or purchase changed.'));
  };

  const selectClarification = async (opt: ClarificationOption) => {
    setClarifications([]);
    add('user', opt.label);
    // "2" would be an amount when the question is "2 or 3 packets?". "Option 2" always means the button.
    const res = await runSentence(`option ${opt.index}`, 'typed');
    if (!res.handled) notUnderstood(opt.label);
  };

  const clearMessages = () => {
    setMessages([]);
    setClarifications([]);
    setAssistantStatus('idle');
    void api.cancelAssistant({ clear_memory: true }).catch(() => {});
  };

  return {
    messages,
    clearMessages,
    assistantStatus,
    lastSource,
    clarifications,
    selectClarification,
    purchaseDraft,
    purchaseDraftAfter,
    updateDraftQty,
    removeDraftItem,
    discardDraft,
    cursor: reviewing ? { ...cursor, financialReview: true, reviewSummary: review.summary,
      reviewReady: Boolean(review.submit), reviewFailed: review.failed } : cursor,
    realignCursor,
    onCursorArrived,
    confirm,
    cancel,
    kill,
    send,
    hear,
    hearWakeCommand,
  };
}
