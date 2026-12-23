"""
Night 5A/5B Session-Scoped Short-Term Assistant Context & Offline Memory.

Isolated strictly by (session_id, shop_id, role) — zero shared global customer state.
Stores ONLY minimal transient metadata needed for:
  - Bound one-time confirmations (TTL + draft_id + draft_revision + role + shop + action digest)
  - Clarification candidate lists (stable IDs + ordinal resolution)
  - Active drafts (billing / khata / editable unsaved purchase_list) with monotonic revisions
    and out-of-order client_seq rejection
  - Short conversation memory (bounded turn ring, capped result IDs, last time range/metric)
  - Operation-ID cancellation tracking (prevents stale callbacks from executing)

Cleared on Stop, Escape, chat clear, role change, shop switch, logout, or TTL expiry.
Never stores raw audio, passwords, PINs, API keys, or unrestricted history.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from bi_engine.bill_draft import sizes_of, words_of
from bi_engine.spoken import same_goods, sounds_same
from bi_engine.hinglish_lexicon import normalize_devanagari_text
from asistent.contracts import (
    BoundConfirmation,
    ClarificationCandidate,
    ErrorCode,
    args_digest,
    new_id,
)

DEFAULT_CONFIRM_TTL_SEC = 60.0
DEFAULT_CLARIFY_TTL_SEC = 60.0
DEFAULT_SESSION_TTL_SEC = 1800.0
MAX_SESSIONS = 64
MAX_RECENT_TURNS = 8
MAX_RESULT_REFS = 50
MAX_CANCELLED_OPS = 50

_ORDINAL_MAP = {
    "first": 1, "1st": 1, "one": 1, "1": 1, "pehla": 1, "pehle": 1, "pahla": 1, "पहला": 1, "पहले": 1, "एक": 1,
    "second": 2, "2nd": 2, "two": 2, "2": 2, "doosra": 2, "dusra": 2, "doosre": 2, "दूसरा": 2, "दूसरे": 2, "दो": 2,
    "third": 3, "3rd": 3, "three": 3, "3": 3, "teesra": 3, "tisra": 3, "तीसरा": 3, "तीन": 3,
    "fourth": 4, "4th": 4, "four": 4, "4": 4, "chautha": 4, "चौथा": 4,
    "pehli": 1, "pahli": 1, "पहली": 1, "doosri": 2, "dusri": 2, "दूसरी": 2, "teesri": 3, "tisri": 3, "तीसरी": 3, "chauthi": 4, "चौथी": 4,
    "fifth": 5, "5th": 5, "five": 5, "5": 5, "panchwa": 5, "पांचवां": 5,
    **{w: n for n, words in ((6, "sixth 6th six 6 chhe chhathi छठी छह"), (7, "seventh 7th seven 7 saat saatvi सातवीं सात"), (8, "eighth 8th eight 8 aath aathvi आठवीं आठ"))
       for w in words.split()},
    "last": -1, "aakhri": -1, "akhiri": -1, "aakhiri": -1, "आखिरी": -1, "अंतिम": -1,
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5,
}
_TURNS_DOWN = frozenset("nahi nahin na nope arre are".split())
# Words that may come with a choice without making it a new request.
_ANSWER_FILLERS = frozenset(
    "nambar नंबर नम्बर विकल्प क्रमांक "
    "wala wali wale vala vali the that this one option number no ko ka ki ke se hi please ji haan han yes woh wo yeh ye mera "
    "small big large chhota chhoti chhote chota choti bada badi bade छोटा छोटी छोटे बड़ा बड़ी बड़े "
    "select choose pick for of karo kar chahiye kiya kiye kiye liya liye diya diye".split()
)


_NOT_THIS_BUT = re.compile(
    r"^\s*(?:(?:not|no)\s+(?P<a>[^,.;]+?)\s*[,.;]\s*(?:but\s+)?|(?P<b>[^,.;]+?)\s+(?:nahi+n?|nahee|mat|not)\b[\s,.;]*(?:balki\s+)?)(?P<rest>\S.*)$")


def pick_candidate(candidates: List[ClarificationCandidate], reply: str, original_text: str = "") -> Tuple[Optional[ClarificationCandidate], bool]:
    """`_pick`, after "chhota wala nahi, 1 litre wala" is read as its second half. What was turned down is never picked."""
    m = _NOT_THIS_BUT.match(normalize_devanagari_text(reply).lower())
    if m:
        chosen, _ = _pick(candidates, m["rest"], original_text)
        if chosen:
            refused, _ = _pick(candidates, m["a"] or m["b"], original_text)
            return (None, True) if refused is chosen else (chosen, False)
    return _pick(candidates, reply, original_text)


def _pick(candidates: List[ClarificationCandidate], reply: str, original_text: str = "") -> Tuple[Optional[ClarificationCandidate], bool]:
    """
    Read `reply` as an answer to a short list. Returns (choice, still_unclear).
    A sentence that says anything beyond the choice is a new request, so nothing is picked from it.
    """
    text = normalize_devanagari_text(reply).lower()
    tokens = re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", text)
    if not tokens or len(tokens) > 8:
        return None, False
    # "नहीं, दूसरी वाली" turns down the question, not the choice. "मीना नंबर 2" repeats the name it was asked about.
    after_no = tokens[next((i for i, t in enumerate(tokens) if t not in _TURNS_DOWN), len(tokens)):]
    asked_about = set(re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", normalize_devanagari_text(original_text).lower())) - set(_ORDINAL_MAP)
    if any(t in _ORDINAL_MAP for t in after_no) and all(t in _ORDINAL_MAP or t in _ANSWER_FILLERS or t in asked_about for t in after_no):
        tokens = [t for t in after_no if t not in asked_about]
    if all(t in _ORDINAL_MAP or t in _ANSWER_FILLERS for t in tokens):
        said = {_ORDINAL_MAP[t] for t in tokens if t in _ORDINAL_MAP and t != "one"} or {1 for t in tokens if t == "one"}
        if not said and len(candidates) == 1 and {"haan", "han", "yes", "ji"} & set(tokens) and "no" not in tokens:
            return candidates[0], False  # "Did you mean X?" "Haan."
        if len(said) != 1:
            return None, bool(said)
        idx = said.pop()
        if idx == -1:
            return candidates[-1], False
        return (candidates[idx - 1], False) if idx <= len(candidates) else (None, True)

    # An existing account and a new spelling are distinct choices, even if
    # they sound alike. "Old" is only specific with one existing candidate.
    if any(c.stable_id == "cust_new" for c in candidates):
        if re.fullmatch(r"(?:पुराना|purana|existing|old)(?: khata| account)?", text.strip()):
            known = [c for c in candidates if c.stable_id != "cust_new"]
            return (known[0], False) if len(known) == 1 else (None, True)
        if re.fullmatch(r"(?:नया|naya|new)(?: khata| account)?", text.strip()):
            return next(c for c in candidates if c.stable_id == "cust_new"), False

    same = [c for c in candidates if text.strip() == c.label.lower()]
    if len(same) == 1:
        return same[0], False
    # Every word and size of the answer must belong to the choice.
    sizes, words = sizes_of(text), [w for w in words_of(text) if w not in _ANSWER_FILLERS]
    allowed = set(re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", normalize_devanagari_text(original_text).lower()))
    hits = []
    for cand in candidates:
        spoken = " ".join([cand.label, *(str(a) for a in cand.payload.get("aliases") or [] if a)]).lower()
        own = set(re.findall(r"[a-z0-9]+|[\u0900-\u097f]+", spoken))
        # A name on the list said in the other script (शर्मा for Sharma) is that word: one of the choices, never a new name.
        own |= {w for w in words if any(sounds_same(w, o) for o in own) or same_goods(w) & own}  # "kaju wala" is the cashew one
        named = [w for w in words if w in own and w not in allowed]
        if (sizes or named) and sizes <= sizes_of(spoken) and all(w in own or w in allowed for w in words):
            hits.append(cand)
    only_a_number = all(t.isdigit() or t in _ANSWER_FILLERS for t in tokens)  # "9" of a list of three
    return (hits[0], False) if len(hits) == 1 else (None, len(hits) > 1 or only_a_number)


_MATERIAL_DRAFT_KEYS = (
    "amount", "amount_paise", "customer", "customer_id", "customer_name",
    "entry_type", "payment_mode", "direction", "items", "total_paise",
)


@dataclass
class PendingClarification:
    clarification_id: str
    kind: str
    prompt: str
    candidates: List[ClarificationCandidate]
    created_at: float
    expires_at: float
    role: str
    shop_id: str = "default"
    original_text: str = ""
    context_version: int = 0
    # The half-finished request to carry on with once the person has chosen. Never sent to the client.
    resume: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ActiveDraft:
    kind: str  # "billing" | "khata" | "purchase_list"
    draft_id: str = ""
    revision: int = 1
    client_seq: int = 0
    data: Dict[str, Any] = field(default_factory=dict)
    updated_at: float = 0.0


@dataclass
class ConversationMemory:
    """Bounded offline working memory for contextual follow-ups ('those', 'top 3', 'why?')."""
    last_result_kind: str = ""
    last_product_ids: List[int] = field(default_factory=list)
    last_result_order: List[str] = field(default_factory=list)
    last_time_range: str = ""
    last_measurement: str = ""
    last_tool_name: str = ""
    last_summary: str = ""
    recent_turns: List[Dict[str, str]] = field(default_factory=list)
    # Sales periods asked about one after another ("today", then "yesterday"), so "how much did that change?" has two sides.
    sales_periods: List[str] = field(default_factory=list)
    updated_at: float = 0.0


@dataclass
class SessionState:
    session_id: str
    shop_id: str = "default"
    role: str = "staff"
    version: int = 0
    last_touch: float = 0.0
    active_operation_id: Optional[str] = None
    cancelled_operations: List[str] = field(default_factory=list)
    # Sentences that a newer sentence overtook while they were still being worked on.
    overtaken_operations: List[str] = field(default_factory=list)
    completed_operations: List[str] = field(default_factory=list)
    consumed_confirmations: List[str] = field(default_factory=list)
    pending_confirmation: Optional[BoundConfirmation] = None
    # A routed command can prepare a fresh review after form edits, never commit itself.
    review_origin: Optional[BoundConfirmation] = None
    pending_clarification: Optional[PendingClarification] = None
    active_draft: Optional[ActiveDraft] = None
    purchase_list_draft: Optional[ActiveDraft] = None
    memory: ConversationMemory = field(default_factory=ConversationMemory)


class AssistantContextStore:
    """Thread-safe in-memory session context store isolated by (session_id, shop_id, role)."""

    def __init__(self, confirm_ttl: float = DEFAULT_CONFIRM_TTL_SEC, clarify_ttl: float = DEFAULT_CLARIFY_TTL_SEC):
        self._lock = threading.Lock()
        self._sessions: Dict[str, SessionState] = {}
        self.confirm_ttl = confirm_ttl
        self.clarify_ttl = clarify_ttl

    @staticmethod
    def _clean_sid(session_id: str) -> str:
        return (session_id or "default").strip()[:64] or "default"

    @staticmethod
    def _clean_shop(shop_id: str) -> str:
        return (shop_id or "default").strip()[:64] or "default"

    def _evict_expired_locked(self, now: float) -> None:
        stale = [sid for sid, st in self._sessions.items() if (now - st.last_touch) > DEFAULT_SESSION_TTL_SEC]
        for sid in stale:
            self._sessions.pop(sid, None)
        if len(self._sessions) > MAX_SESSIONS:
            oldest = sorted(self._sessions.items(), key=lambda kv: kv[1].last_touch)
            for sid, _ in oldest[: len(self._sessions) - MAX_SESSIONS]:
                self._sessions.pop(sid, None)

    def _reset_sensitive_locked(self, st: SessionState) -> None:
        st.review_origin = None
        st.pending_confirmation = None
        st.pending_clarification = None
        st.memory = ConversationMemory()
        st.version += 1

    def _get_locked(self, session_id: str, role: str, now: float, shop_id: str = "default") -> SessionState:
        self._evict_expired_locked(now)
        sid = self._clean_sid(session_id)
        shid = self._clean_shop(shop_id)
        st = self._sessions.get(sid)
        if st is None:
            st = SessionState(session_id=sid, shop_id=shid, role=role, last_touch=now)
            self._sessions[sid] = st
        elif st.role != role or st.shop_id != shid:
            # Strict security invariant: role or shop switch ALWAYS clears pending confirmations,
            # clarifications, and conversation memory so context never leaks across privilege or shop boundaries.
            st.role = role
            if st.shop_id != shid:
                st.active_draft = None
                st.purchase_list_draft = None
            st.shop_id = shid
            self._reset_sensitive_locked(st)
        st.last_touch = now
        if st.pending_confirmation and now > st.pending_confirmation.expires_at:
            st.pending_confirmation = None
        if st.pending_clarification and now > st.pending_clarification.expires_at:
            st.pending_clarification = None
        if st.memory.updated_at and (now - st.memory.updated_at) > DEFAULT_SESSION_TTL_SEC:
            st.memory = ConversationMemory()
        return st

    def snapshot_version(self, session_id: str, role: str, shop_id: str = "default") -> int:
        with self._lock:
            return self._get_locked(session_id, role, time.time(), shop_id).version

    def begin_operation(self, session_id: str, role: str, operation_id: Optional[str] = None, shop_id: str = "default") -> Tuple[str, int]:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            op_id = operation_id or new_id("op")
            if st.active_operation_id and st.active_operation_id != op_id:
                st.overtaken_operations = [*st.overtaken_operations, st.active_operation_id][-MAX_CANCELLED_OPS:]
            st.active_operation_id = op_id
            st.version += 1
            return op_id, st.version

    def mark_completed(self, session_id: str, role: str, operation_id: str, shop_id: str = "default") -> None:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            if operation_id not in st.completed_operations:
                st.completed_operations.append(operation_id)
                st.completed_operations = st.completed_operations[-MAX_CANCELLED_OPS:]
            if st.active_operation_id == operation_id:
                st.active_operation_id = None
            if st.pending_confirmation and st.pending_confirmation.operation_id == operation_id:
                st.pending_confirmation = None
            st.version += 1

    def cancel_all(
        self, session_id: str, role: str, shop_id: str = "default", clear_memory: bool = False, operation_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """`operation_id` is the sentence the person stopped. It may not have reached the server yet, so it is refused when it does."""
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            cancelled_op = st.active_operation_id
            for op in (cancelled_op, operation_id):
                if op and op not in st.cancelled_operations:
                    st.cancelled_operations = [*st.cancelled_operations, op][-MAX_CANCELLED_OPS:]
            st.review_origin = None
            had_confirm = st.pending_confirmation is not None
            had_clarify = st.pending_clarification is not None
            st.active_operation_id = None
            st.pending_confirmation = None
            st.pending_clarification = None
            if clear_memory:
                st.memory = ConversationMemory()
            st.version += 1
            return {
                "cancelled_operation_id": cancelled_op,
                "had_pending_confirmation": had_confirm,
                "had_pending_clarification": had_clarify,
                "already_completed": bool(cancelled_op and cancelled_op in st.completed_operations),
                "context_version": st.version,
            }

    def forget_everyone(self) -> None:
        """After a restore: every draft, approval, choice and remembered answer belonged to the old records."""
        with self._lock:
            self._sessions.clear()

    def clear_session(self, session_id: str, role: str, shop_id: str = "default") -> None:
        with self._lock:
            sid = self._clean_sid(session_id)
            self._sessions.pop(sid, None)

    def is_cancelled(self, session_id: str, role: str, operation_id: str, shop_id: str = "default") -> bool:
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            return operation_id in st.cancelled_operations

    @staticmethod
    def _too_late(st: SessionState, operation_id: Optional[str]) -> bool:
        """A stopped or overtaken sentence may finish, but it must not leave a question or a review behind."""
        return bool(operation_id) and operation_id in (*st.cancelled_operations, *st.overtaken_operations)

    # ── Conversation Memory (Bounded Offline) ──────────────────────────
    def record_turn(
        self,
        session_id: str,
        role: str,
        user_label: str,
        assistant_label: str,
        shop_id: str = "default",
        result_kind: Optional[str] = None,
        product_ids: Optional[List[int]] = None,
        result_order: Optional[List[str]] = None,
        time_range: Optional[str] = None,
        measurement: Optional[str] = None,
        tool_name: Optional[str] = None,
        sales_periods: Optional[List[str]] = None,
    ) -> None:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            mem = st.memory
            mem.recent_turns.append({
                "role": "user",
                "text": str(user_label or "")[:160],
                "reply": str(assistant_label or "")[:240],
            })
            mem.recent_turns = mem.recent_turns[-MAX_RECENT_TURNS:]
            if result_kind is not None:
                mem.last_result_kind = result_kind
            if product_ids is not None:
                mem.last_product_ids = [int(x) for x in product_ids[:MAX_RESULT_REFS]]
            if result_order is not None:
                mem.last_result_order = [str(x)[:64] for x in result_order[:MAX_RESULT_REFS]]
            if time_range is not None:
                mem.last_time_range = str(time_range)[:40]
            if measurement is not None:
                mem.last_measurement = str(measurement)[:40]
            if tool_name is not None:
                mem.last_tool_name = str(tool_name)[:64]
            mem.sales_periods = list(sales_periods or [])[-2:]
            mem.last_summary = str(assistant_label or "")[:240]
            mem.updated_at = now

    def get_memory(self, session_id: str, role: str, shop_id: str = "default") -> ConversationMemory:
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            m = st.memory
            return ConversationMemory(
                last_result_kind=m.last_result_kind,
                last_product_ids=list(m.last_product_ids),
                last_result_order=list(m.last_result_order),
                last_time_range=m.last_time_range,
                last_measurement=m.last_measurement,
                last_tool_name=m.last_tool_name,
                last_summary=m.last_summary,
                recent_turns=list(m.recent_turns),
                sales_periods=list(m.sales_periods),
                updated_at=m.updated_at,
            )

    def clear_memory(self, session_id: str, role: str, shop_id: str = "default") -> None:
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            st.memory = ConversationMemory()
            st.version += 1

    # ── Draft state (Billing / Khata / Unsaved Purchase List) ──────────
    @staticmethod
    def _is_material_change(prev: Dict[str, Any], nxt: Dict[str, Any]) -> bool:
        for k in _MATERIAL_DRAFT_KEYS:
            if prev.get(k) != nxt.get(k):
                return True
        return False

    def set_draft(
        self,
        session_id: str,
        role: str,
        kind: str,
        data: Dict[str, Any],
        draft_id: Optional[str] = None,
        client_seq: Optional[int] = None,
        shop_id: str = "default",
    ) -> Tuple[ActiveDraft, bool]:
        """Returns (draft, accepted). Rejects out-of-order updates when client_seq < current client_seq."""
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            slot = st.purchase_list_draft if kind == "purchase_list" else st.active_draft
            if slot is not None and client_seq is not None and int(client_seq) < slot.client_seq:
                # Out-of-order stale client update: ignore safely without touching revision or approval.
                return slot, False

            same_kind = slot is not None and slot.kind == kind
            did = (draft_id or (slot.draft_id if same_kind and slot.draft_id else new_id("dft"))).strip()[:64]
            rev = (slot.revision + 1) if slot else 1
            seq = int(client_seq) if client_seq is not None else ((slot.client_seq + 1) if slot else 1)
            material = (slot is None) or (not same_kind) or (slot.draft_id != did) or self._is_material_change(slot.data, data)

            draft = ActiveDraft(kind=kind, draft_id=did, revision=rev, client_seq=seq, data=dict(data), updated_at=now)
            if kind == "purchase_list":
                st.purchase_list_draft = draft
            else:
                st.active_draft = draft
                # Material edit on billing/khata ALWAYS invalidates any pending confirmation!
                if material or (st.pending_confirmation and st.pending_confirmation.draft_revision != rev):
                    st.pending_confirmation = None
            st.version += 1
            return draft, True

    def get_draft(self, session_id: str, role: str, kind: Optional[str] = None, shop_id: str = "default") -> Optional[ActiveDraft]:
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            if kind == "purchase_list":
                return st.purchase_list_draft
            return st.active_draft

    def clear_draft(self, session_id: str, role: str, kind: Optional[str] = None, shop_id: str = "default") -> None:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            if kind == "purchase_list":
                st.purchase_list_draft = None
            else:
                st.active_draft = None
                st.review_origin = None
                st.pending_confirmation = None
            st.version += 1

    def forget_topic(self, session_id: str, role: str, shop_id: str = "default") -> None:
        """A new bill or khata entry was started, so "those" and "that" no longer mean the last answer."""
        with self._lock:
            mem = self._get_locked(session_id, role, time.time(), shop_id).memory
            mem.last_product_ids, mem.sales_periods = [], []

    def renew_review(self, session_id: str, role: str, shop_id: str = "default") -> None:
        """Correcting the open draft is a fresh request, so the changed form may be reviewed again. It approves nothing."""
        from dataclasses import replace

        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            if st.review_origin:
                st.review_origin = replace(st.review_origin, expires_at=now + self.confirm_ttl)

    def drop_draft(self, session_id: str, role: str, draft_id: str, shop_id: str = "default") -> bool:
        """The form that held this draft closed or was saved. A newer draft or a review being prepared is left alone."""
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            if not st.active_draft or st.active_draft.draft_id != draft_id:
                return False
            st.active_draft = None
            if st.pending_confirmation and st.pending_confirmation.payload.get("_draft_id") == draft_id:
                st.pending_confirmation = None
            st.version += 1
            return True

    # ── Bound One-Time Confirmation ────────────────────────────────────
    def bind_confirmation(
        self,
        session_id: str,
        role: str,
        operation_id: str,
        action_type: str,
        target_id: str,
        payload: Dict[str, Any],
        summary: str = "",
        amount_paise: Optional[int] = None,
        customer_key: Optional[str] = None,
        spoken_confirm_allowed: bool = False,
        draft_id: Optional[str] = None,
        shop_id: str = "default",
        now: Optional[float] = None,
    ) -> BoundConfirmation:
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts, shop_id)
            draft_rev = st.active_draft.revision if st.active_draft else 0
            eff_draft_id = draft_id or (st.active_draft.draft_id if st.active_draft else "")
            tok = BoundConfirmation(
                operation_id=operation_id,
                action_type=action_type,
                target_id=target_id,
                role=role,
                session_id=st.session_id,
                digest=args_digest(payload),
                draft_revision=draft_rev,
                created_at=ts,
                expires_at=ts + self.confirm_ttl,
                amount_paise=amount_paise,
                customer_key=(customer_key or "").strip().lower() or None,
                spoken_confirm_allowed=bool(spoken_confirm_allowed),
                summary=summary,
                payload={**dict(payload), "_draft_id": eff_draft_id, "_shop_id": st.shop_id},
            )
            if self._too_late(st, operation_id):
                return tok
            st.pending_confirmation = tok
            st.review_origin = tok
            st.active_operation_id = operation_id
            st.version += 1
            return tok

    def review_draft(self, session_id: str, role: str, shop_id: str, operation_id: str,
                     draft: ActiveDraft, transaction: Dict[str, Any]) -> bool:
        """Bind the *rendered* form after prefill. A command alone cannot authorize a commit."""
        from dataclasses import replace

        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now, shop_id)
            origin = st.review_origin
            action = {"billing": "write_bill", "khata": "write_khata"}.get(draft.kind)
            if (not origin or origin.operation_id != operation_id or origin.action_type != action
                    or origin.expires_at <= now or st.active_draft is not draft
                    or operation_id in st.consumed_confirmations or operation_id in st.cancelled_operations):
                return False
            st.pending_confirmation = replace(
                origin, draft_revision=draft.revision,
                amount_paise=None, customer_key=None,
                payload={"_shop_id": st.shop_id, "_draft_id": draft.draft_id, "_transaction": transaction},
            )
            return True

    def validate_confirmation(
        self,
        session_id: str,
        role: str,
        input_source: str,
        operation_id: Optional[str] = None,
        expected_draft_revision: Optional[int] = None,
        expected_draft_id: Optional[str] = None,
        expected_amount_paise: Optional[int] = None,
        expected_customer: Optional[str] = None,
        expected_transaction: Optional[Dict[str, Any]] = None,
        shop_id: str = "default",
        consume: bool = False,
        now: Optional[float] = None,
    ) -> Tuple[Optional[BoundConfirmation], Optional[ErrorCode]]:
        ts = now if now is not None else time.time()
        sid = self._clean_sid(session_id)
        shid = self._clean_shop(shop_id)
        with self._lock:
            existing = self._sessions.get(sid)
            if existing is not None and (existing.role != role or existing.shop_id != shid):
                had_pending = existing.pending_confirmation is not None
                existing.role = role
                if existing.shop_id != shid:
                    existing.active_draft = None
                    existing.purchase_list_draft = None
                existing.shop_id = shid
                self._reset_sensitive_locked(existing)
                if had_pending:
                    return None, ErrorCode.PERMISSION_REQUIRED
            st = self._get_locked(session_id, role, ts, shop_id)
            if operation_id and operation_id in st.consumed_confirmations:
                return None, ErrorCode.STALE_DRAFT
            tok = st.pending_confirmation
            if tok is None:
                return None, ErrorCode.STALE_DRAFT
            if ts > tok.expires_at:
                st.pending_confirmation = None
                return None, ErrorCode.STALE_DRAFT
            if tok.role != role:
                st.pending_confirmation = None
                return None, ErrorCode.PERMISSION_REQUIRED
            if tok.payload.get("_shop_id") and tok.payload.get("_shop_id") != shid:
                st.pending_confirmation = None
                return None, ErrorCode.PERMISSION_REQUIRED
            if operation_id and tok.operation_id != operation_id:
                return None, ErrorCode.STALE_DRAFT
            if tok.operation_id in st.cancelled_operations:
                st.pending_confirmation = None
                return None, ErrorCode.ACTION_CANCELLED
            cur_rev = st.active_draft.revision if st.active_draft else 0
            if tok.draft_revision != cur_rev:
                st.pending_confirmation = None
                return None, ErrorCode.STALE_DRAFT
            if expected_draft_revision is not None and tok.draft_revision != expected_draft_revision:
                return None, ErrorCode.STALE_DRAFT
            tok_draft_id = str(tok.payload.get("_draft_id") or "")
            if expected_draft_id and tok_draft_id and tok_draft_id != expected_draft_id:
                st.pending_confirmation = None
                return None, ErrorCode.STALE_DRAFT
            if expected_transaction is not None and (
                not expected_draft_id or expected_draft_revision is None
                or tok.payload.get("_transaction") != expected_transaction
            ):
                return None, ErrorCode.STALE_DRAFT
            if expected_amount_paise is not None and tok.amount_paise is not None and int(expected_amount_paise) != int(tok.amount_paise):
                st.pending_confirmation = None
                return None, ErrorCode.STALE_DRAFT
            if expected_customer is not None and tok.customer_key:
                exp_ck = str(expected_customer).strip().lower()
                if exp_ck != tok.customer_key:
                    st.pending_confirmation = None
                    return None, ErrorCode.STALE_DRAFT
            # Hard safety rule: spoken/wake_word inputs can NEVER confirm when spoken_confirm_allowed is False
            if input_source in ("microphone", "wake_word") and not tok.spoken_confirm_allowed:
                return None, ErrorCode.SPOKEN_CONFIRM_FORBIDDEN
            if consume:
                st.review_origin = None
                st.pending_confirmation = None
                st.consumed_confirmations.append(tok.operation_id)
                st.consumed_confirmations = st.consumed_confirmations[-MAX_CANCELLED_OPS:]
                st.version += 1
            return tok, None

    # ── Clarification & Ordinal Resolution ─────────────────────────────
    def set_clarification(
        self,
        session_id: str,
        role: str,
        kind: str,
        prompt: str,
        candidates: List[ClarificationCandidate],
        original_text: str = "",
        shop_id: str = "default",
        now: Optional[float] = None,
        resume: Optional[Dict[str, Any]] = None,
        operation_id: Optional[str] = None,
    ) -> PendingClarification:
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts, shop_id)
            clr = PendingClarification(
                clarification_id=new_id("clr"),
                kind=kind,
                prompt=prompt,
                candidates=list(candidates),
                created_at=ts,
                expires_at=ts + self.clarify_ttl,
                role=role,
                shop_id=st.shop_id,
                original_text=original_text,
                context_version=st.version,
                resume=dict(resume or {}),
            )
            if self._too_late(st, operation_id):
                return clr
            st.pending_clarification = clr
            st.version += 1
            return clr

    def get_clarification(self, session_id: str, role: str, shop_id: str = "default") -> Optional[PendingClarification]:
        with self._lock:
            st = self._get_locked(session_id, role, time.time(), shop_id)
            return st.pending_clarification

    def update_clarification(
        self,
        session_id: str,
        role: str,
        prompt: str,
        resume: Dict[str, Any],
        shop_id: str = "default",
        now: Optional[float] = None,
    ) -> Optional[PendingClarification]:
        """Update an open clarification's prompt/resume while preserving its candidates and invalidating stale approvals."""
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts, shop_id)
            clr = st.pending_clarification
            if not clr or ts > clr.expires_at or not clr.candidates:
                st.pending_clarification = None
                return None
            clr.prompt = prompt
            clr.resume = dict(resume)
            clr.expires_at = ts + self.clarify_ttl
            clr.context_version = st.version + 1
            st.pending_confirmation = None
            st.review_origin = None
            st.version += 1
            return clr

    def resolve_clarification(
        self,
        session_id: str,
        role: str,
        reply_text: str,
        shop_id: str = "default",
        now: Optional[float] = None,
    ) -> Optional[ClarificationCandidate]:
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts, shop_id)
            clr = st.pending_clarification
            if not clr or ts > clr.expires_at or not clr.candidates:
                st.pending_clarification = None
                return None
            chosen, still_unclear = pick_candidate(clr.candidates, str(reply_text or ""), clr.original_text)
            if not still_unclear:
                # Answered, or the person moved on. An old question must not catch a later "do" or "last".
                st.pending_clarification = None
                st.version += 1
            return chosen
