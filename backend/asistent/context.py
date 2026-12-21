"""
Night 5A Session-Scoped Short-Term Assistant Context.
Stores ONLY minimal transient state needed for:
  - Bound confirmations (TTL + draft revision + role + action digest)
  - Clarification candidate lists (stable IDs + ordinal resolution)
  - Active draft metadata (billing/khata revision)
  - Operation-ID cancellation tracking (prevents stale callbacks from executing)
Cleared automatically on cancel, expiry, role switch, or session reset.
Never stores raw audio, passwords, PINs, API keys, or unrestricted history.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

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

_ORDINAL_MAP = {
    "first": 1, "1st": 1, "one": 1, "1": 1, "pehla": 1, "pehle": 1, "pahla": 1, "पहला": 1, "पहले": 1, "एक": 1,
    "second": 2, "2nd": 2, "two": 2, "2": 2, "doosra": 2, "dusra": 2, "doosre": 2, "दूसरा": 2, "दूसरे": 2, "दो": 2,
    "third": 3, "3rd": 3, "three": 3, "3": 3, "teesra": 3, "tisra": 3, "तीसरा": 3, "तीन": 3,
    "fourth": 4, "4th": 4, "four": 4, "4": 4, "chautha": 4, "चौथा": 4,
    "fifth": 5, "5th": 5, "five": 5, "5": 5, "panchwa": 5, "पांचवां": 5,
    "last": -1, "aakhri": -1, "akhiri": -1, "aakhiri": -1, "आखिरी": -1, "अंतिम": -1,
}


@dataclass
class PendingClarification:
    clarification_id: str
    kind: str
    prompt: str
    candidates: List[ClarificationCandidate]
    created_at: float
    expires_at: float
    role: str
    original_text: str = ""


@dataclass
class ActiveDraft:
    kind: str  # "billing" | "khata"
    revision: int = 1
    data: Dict[str, Any] = field(default_factory=dict)
    updated_at: float = 0.0


@dataclass
class SessionState:
    session_id: str
    role: str = "staff"
    version: int = 0
    last_touch: float = 0.0
    active_operation_id: Optional[str] = None
    cancelled_operations: List[str] = field(default_factory=list)
    completed_operations: List[str] = field(default_factory=list)
    pending_confirmation: Optional[BoundConfirmation] = None
    pending_clarification: Optional[PendingClarification] = None
    active_draft: Optional[ActiveDraft] = None


class AssistantContextStore:
    """Thread-safe in-memory session context store."""

    def __init__(self, confirm_ttl: float = DEFAULT_CONFIRM_TTL_SEC, clarify_ttl: float = DEFAULT_CLARIFY_TTL_SEC):
        self._lock = threading.Lock()
        self._sessions: Dict[str, SessionState] = {}
        self.confirm_ttl = confirm_ttl
        self.clarify_ttl = clarify_ttl

    def _evict_expired_locked(self, now: float) -> None:
        stale = [sid for sid, st in self._sessions.items() if (now - st.last_touch) > DEFAULT_SESSION_TTL_SEC]
        for sid in stale:
            self._sessions.pop(sid, None)
        if len(self._sessions) > MAX_SESSIONS:
            oldest = sorted(self._sessions.items(), key=lambda kv: kv[1].last_touch)
            for sid, _ in oldest[: len(self._sessions) - MAX_SESSIONS]:
                self._sessions.pop(sid, None)

    def _get_locked(self, session_id: str, role: str, now: float) -> SessionState:
        self._evict_expired_locked(now)
        sid = (session_id or "default").strip()[:64] or "default"
        st = self._sessions.get(sid)
        if st is None:
            st = SessionState(session_id=sid, role=role, last_touch=now)
            self._sessions[sid] = st
        elif st.role != role:
            # Strict security invariant: role change ALWAYS clears pending confirmations & clarifications
            st.role = role
            st.pending_confirmation = None
            st.pending_clarification = None
            st.version += 1
        st.last_touch = now
        if st.pending_confirmation and now > st.pending_confirmation.expires_at:
            st.pending_confirmation = None
        if st.pending_clarification and now > st.pending_clarification.expires_at:
            st.pending_clarification = None
        return st

    def snapshot_version(self, session_id: str, role: str) -> int:
        with self._lock:
            return self._get_locked(session_id, role, time.time()).version

    def begin_operation(self, session_id: str, role: str, operation_id: Optional[str] = None) -> Tuple[str, int]:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now)
            op_id = operation_id or new_id("op")
            st.active_operation_id = op_id
            st.version += 1
            return op_id, st.version

    def mark_completed(self, session_id: str, role: str, operation_id: str) -> None:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now)
            if operation_id not in st.completed_operations:
                st.completed_operations.append(operation_id)
                st.completed_operations = st.completed_operations[-50:]
            if st.active_operation_id == operation_id:
                st.active_operation_id = None
            if st.pending_confirmation and st.pending_confirmation.operation_id == operation_id:
                st.pending_confirmation = None
            st.version += 1

    def cancel_all(self, session_id: str, role: str) -> Dict[str, Any]:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now)
            cancelled_op = st.active_operation_id
            if cancelled_op and cancelled_op not in st.cancelled_operations:
                st.cancelled_operations.append(cancelled_op)
                st.cancelled_operations = st.cancelled_operations[-50:]
            had_confirm = st.pending_confirmation is not None
            had_clarify = st.pending_clarification is not None
            st.active_operation_id = None
            st.pending_confirmation = None
            st.pending_clarification = None
            st.version += 1
            return {
                "cancelled_operation_id": cancelled_op,
                "had_pending_confirmation": had_confirm,
                "had_pending_clarification": had_clarify,
                "already_completed": bool(cancelled_op and cancelled_op in st.completed_operations),
                "context_version": st.version,
            }

    def is_cancelled(self, session_id: str, role: str, operation_id: str) -> bool:
        with self._lock:
            st = self._get_locked(session_id, role, time.time())
            return operation_id in st.cancelled_operations

    # ── Draft state ────────────────────────────────────────────────────
    def set_draft(self, session_id: str, role: str, kind: str, data: Dict[str, Any]) -> ActiveDraft:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now)
            rev = (st.active_draft.revision + 1) if st.active_draft else 1
            draft = ActiveDraft(kind=kind, revision=rev, data=dict(data), updated_at=now)
            st.active_draft = draft
            # Changing a draft invalidates any stale confirmation bound to an older revision!
            if st.pending_confirmation and st.pending_confirmation.draft_revision != rev:
                st.pending_confirmation = None
            st.version += 1
            return draft

    def get_draft(self, session_id: str, role: str) -> Optional[ActiveDraft]:
        with self._lock:
            st = self._get_locked(session_id, role, time.time())
            return st.active_draft

    def clear_draft(self, session_id: str, role: str) -> None:
        now = time.time()
        with self._lock:
            st = self._get_locked(session_id, role, now)
            st.active_draft = None
            st.pending_confirmation = None
            st.version += 1

    # ── Bound Confirmation ─────────────────────────────────────────────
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
        now: Optional[float] = None,
    ) -> BoundConfirmation:
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts)
            draft_rev = st.active_draft.revision if st.active_draft else 0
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
                payload=dict(payload),
            )
            st.pending_confirmation = tok
            st.active_operation_id = operation_id
            st.version += 1
            return tok

    def validate_confirmation(
        self,
        session_id: str,
        role: str,
        input_source: str,
        operation_id: Optional[str] = None,
        expected_draft_revision: Optional[int] = None,
        now: Optional[float] = None,
    ) -> Tuple[Optional[BoundConfirmation], Optional[ErrorCode]]:
        ts = now if now is not None else time.time()
        sid = (session_id or "default").strip()[:64] or "default"
        with self._lock:
            existing = self._sessions.get(sid)
            if existing is not None and existing.role != role:
                had_pending = existing.pending_confirmation is not None
                existing.role = role
                existing.pending_confirmation = None
                existing.pending_clarification = None
                existing.version += 1
                if had_pending:
                    return None, ErrorCode.PERMISSION_REQUIRED
            st = self._get_locked(session_id, role, ts)
            tok = st.pending_confirmation
            if tok is None:
                return None, ErrorCode.STALE_DRAFT
            if ts > tok.expires_at:
                st.pending_confirmation = None
                return None, ErrorCode.STALE_DRAFT
            if tok.role != role:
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
            # Hard safety rule: spoken/wake_word inputs can NEVER confirm when spoken_confirm_allowed is False
            if input_source in ("microphone", "wake_word") and not tok.spoken_confirm_allowed:
                return None, ErrorCode.SPOKEN_CONFIRM_FORBIDDEN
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
        now: Optional[float] = None,
    ) -> PendingClarification:
        ts = now if now is not None else time.time()
        with self._lock:
            st = self._get_locked(session_id, role, ts)
            clr = PendingClarification(
                clarification_id=new_id("clr"),
                kind=kind,
                prompt=prompt,
                candidates=list(candidates),
                created_at=ts,
                expires_at=ts + self.clarify_ttl,
                role=role,
                original_text=original_text,
            )
            st.pending_clarification = clr
            st.version += 1
            return clr

    def get_clarification(self, session_id: str, role: str) -> Optional[PendingClarification]:
        with self._lock:
            st = self._get_locked(session_id, role, time.time())
            return st.pending_clarification

    def resolve_clarification(
        self,
        session_id: str,
        role: str,
        reply_text: str,
        now: Optional[float] = None,
    ) -> Optional[ClarificationCandidate]:
        ts = now if now is not None else time.time()
        raw = str(reply_text or "").strip().lower()
        clean = re.sub(r"[.!?,।\s]+", " ", raw).strip()
        with self._lock:
            st = self._get_locked(session_id, role, ts)
            clr = st.pending_clarification
            if not clr or ts > clr.expires_at or not clr.candidates:
                st.pending_clarification = None
                return None

            chosen: Optional[ClarificationCandidate] = None
            # 1. Exact ordinal token ("first", "2nd", "pehla", "doosra", "last", "aakhri", "पहले", "दूसरा")
            tokens = clean.split()
            for tok in tokens:
                if tok in _ORDINAL_MAP:
                    idx = _ORDINAL_MAP[tok]
                    if idx == -1:
                        chosen = clr.candidates[-1]
                    elif 1 <= idx <= len(clr.candidates):
                        chosen = clr.candidates[idx - 1]
                    break
            # 2. Label substring match ("yesterday", "tomorrow", "beete kal", customer name, product name)
            if chosen is None:
                for cand in clr.candidates:
                    cl = cand.label.lower()
                    if clean and (clean in cl or cl in clean):
                        chosen = cand
                        break
                    # Check explicit aliases stored in payload["aliases"]
                    aliases = cand.payload.get("aliases") or []
                    if any(str(a).lower() in clean for a in aliases):
                        chosen = cand
                        break

            if chosen is not None:
                st.pending_clarification = None
                st.version += 1
            return chosen
