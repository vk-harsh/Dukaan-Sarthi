"""
Night 5A Unified Assistant Contracts.
Single strongly-typed representation of commands, confirmation bindings,
clarification state, error codes, and execution results across typed,
microphone, wake-word, and shortcut inputs.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

InputSource = Literal["typed", "microphone", "wake_word", "shortcut"]
LangCode = Literal["en", "hi", "hinglish"]
VALID_INPUT_SOURCES = frozenset({"typed", "microphone", "wake_word", "shortcut"})


class CommandClass(str, Enum):
    NAVIGATION = "navigation"
    READ = "read"
    PREPARE_DRAFT = "prepare_draft"
    EDIT_DRAFT = "edit_draft"
    FINANCIAL_WRITE = "financial_write"
    SETTINGS_CHANGE = "settings_change"
    EXPORT = "export"
    CLARIFICATION = "clarification"
    CONFIRMATION = "confirmation"
    CANCELLATION = "cancellation"
    UNSUPPORTED = "unsupported"


class ExecutionStatus(str, Enum):
    RECEIVED = "received"
    UNDERSTOOD = "understood"
    NEEDS_CLARIFICATION = "needs_clarification"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class RiskCategory(int, Enum):
    """
    1 = Safe read, navigation, help
    2 = Draft preparation/editing, reversible UI preference toggle
    3 = Export, sensitive settings, clearing unsaved draft
    4 = Reversible financial write (save bill, khata entry, daybook entry)
    5 = High-risk / irreversible / owner-only (cancel bill, delete, restore, role/PIN)
    """
    SAFE_READ_NAV = 1
    DRAFT_OR_UI = 2
    SETTINGS_OR_CLEAR = 3
    FINANCIAL_WRITE = 4
    HIGH_RISK_OWNER = 5


class ErrorCode(str, Enum):
    CUSTOMER_AMBIGUOUS = "CUSTOMER_AMBIGUOUS"
    PRODUCT_NOT_FOUND = "PRODUCT_NOT_FOUND"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    OFFLINE_MODE = "OFFLINE_MODE"
    INVALID_QUANTITY = "INVALID_QUANTITY"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    SPOKEN_CONFIRM_FORBIDDEN = "SPOKEN_CONFIRM_FORBIDDEN"
    STALE_DRAFT = "STALE_DRAFT"
    ACTION_CANCELLED = "ACTION_CANCELLED"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    NEGATED_COMMAND = "NEGATED_COMMAND"
    AMBIGUOUS_TIME_REFERENCE = "AMBIGUOUS_TIME_REFERENCE"
    NO_ACTIVE_DRAFT = "NO_ACTIVE_DRAFT"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    INVALID_TOOL_ARGS = "INVALID_TOOL_ARGS"
    OPERATION_FAILED = "OPERATION_FAILED"
    INVALID_INPUT = "INVALID_INPUT"


_ERROR_MESSAGES: Dict[ErrorCode, Dict[str, str]] = {
    ErrorCode.CUSTOMER_AMBIGUOUS: {
        "en": "Multiple customers matched. Please pick one.",
        "hi": "एक से ज़्यादा ग्राहक मिले। कृपया एक चुनें।",
        "hinglish": "Ek se zyada customer mile. Kripya ek chunein.",
    },
    ErrorCode.PRODUCT_NOT_FOUND: {
        "en": "That product was not found in your inventory.",
        "hi": "यह उत्पाद आपके स्टॉक में नहीं मिला।",
        "hinglish": "Yeh item aapke stock mein nahi mila.",
    },
    ErrorCode.PERMISSION_REQUIRED: {
        "en": "Only the owner can perform this action.",
        "hi": "यह काम सिर्फ़ मालिक कर सकते हैं।",
        "hinglish": "Yeh kaam sirf maalik kar sakte hain.",
    },
    ErrorCode.OFFLINE_MODE: {
        "en": "Offline privacy mode is active. Cloud AI is disabled.",
        "hi": "ऑफ़लाइन गोपनीयता मोड चालू है। क्लाउड AI बंद है।",
        "hinglish": "Offline privacy mode chalu hai. Cloud AI band hai.",
    },
    ErrorCode.INVALID_QUANTITY: {
        "en": "Please enter a valid positive quantity.",
        "hi": "कृपया सही मात्रा लिखें।",
        "hinglish": "Kripya sahi matra likhein.",
    },
    ErrorCode.CONFIRMATION_REQUIRED: {
        "en": "Please review and confirm this action before saving.",
        "hi": "सेव करने से पहले कृपया इसे जाँचकर कन्फर्म करें।",
        "hinglish": "Save karne se pehle kripya check karke confirm karein.",
    },
    ErrorCode.SPOKEN_CONFIRM_FORBIDDEN: {
        "en": "For safety, press the Confirm button or Enter to save financial changes.",
        "hi": "सुरक्षा के लिए पैसे वाले बदलाव सेव करने हेतु Confirm बटन या Enter दबाएँ।",
        "hinglish": "Safety ke liye paise wale badlaav save karne ke liye Confirm button ya Enter dabayein.",
    },
    ErrorCode.STALE_DRAFT: {
        "en": "This draft changed or expired. Please review the latest details and confirm again.",
        "hi": "यह ड्राफ़्ट बदल गया या समय समाप्त हो गया। कृपया दोबारा जाँचकर कन्फर्म करें।",
        "hinglish": "Yeh draft badal gaya ya expire ho gaya. Dobara check karke confirm karein.",
    },
    ErrorCode.ACTION_CANCELLED: {
        "en": "Action cancelled. Nothing was saved.",
        "hi": "काम रद्द कर दिया गया। कुछ सेव नहीं हुआ।",
        "hinglish": "Kaam cancel kar diya. Kuch save nahi hua.",
    },
    ErrorCode.INSUFFICIENT_HISTORY: {
        "en": "Not enough sales history yet to make this forecast.",
        "hi": "इस अनुमान के लिए अभी पर्याप्त बिक्री इतिहास नहीं है।",
        "hinglish": "Is andaze ke liye abhi kaafi bikri history nahi hai.",
    },
    ErrorCode.NEGATED_COMMAND: {
        "en": "Understood. I did not run that action.",
        "hi": "समझ गया। मैंने वह काम नहीं किया।",
        "hinglish": "Samajh gaya. Maine woh kaam nahi kiya.",
    },
    ErrorCode.AMBIGUOUS_TIME_REFERENCE: {
        "en": "Do you mean yesterday's actual sales or tomorrow's forecast?",
        "hi": "क्या आपका मतलब बीते कल की बिक्री है या आने वाले कल का अनुमान?",
        "hinglish": "Aapka matlab beete kal ki bikri hai ya aane wale kal ka andaza?",
    },
    ErrorCode.NO_ACTIVE_DRAFT: {
        "en": "There is no open draft to edit right now.",
        "hi": "अभी बदलने के लिए कोई खुला ड्राफ़्ट नहीं है।",
        "hinglish": "Abhi badalne ke liye koi khula draft nahi hai.",
    },
    ErrorCode.UNKNOWN_TOOL: {
        "en": "That action is not supported by Sarthi.",
        "hi": "यह काम सारथी में उपलब्ध नहीं है।",
        "hinglish": "Yeh kaam Sarthi mein uplabdh nahi hai.",
    },
    ErrorCode.INVALID_TOOL_ARGS: {
        "en": "Could not understand the details for that request.",
        "hi": "इस अनुरोध के विवरण समझ नहीं आए।",
        "hinglish": "Is request ki jaankari samajh nahi aayi.",
    },
    ErrorCode.OPERATION_FAILED: {
        "en": "Could not complete that request right now. Please try again.",
        "hi": "अभी यह काम पूरा नहीं हो सका। कृपया दोबारा कोशिश करें।",
        "hinglish": "Abhi yeh kaam poora nahi ho saka. Dobara koshish karein.",
    },
    ErrorCode.INVALID_INPUT: {
        "en": "Please say or type a short command.",
        "hi": "कृपया एक छोटा निर्देश बोलें या लिखें।",
        "hinglish": "Kripya ek chhota command bolein ya likhein.",
    },
}


def normalize_lang(lang: Optional[str]) -> LangCode:
    val = str(lang or "hinglish").strip().lower()
    if val in ("en", "english"):
        return "en"
    if val in ("hi", "hindi"):
        return "hi"
    return "hinglish"


def normalize_input_source(source: Optional[str]) -> InputSource:
    val = str(source or "typed").strip().lower()
    if val in VALID_INPUT_SOURCES:
        return val  # type: ignore[return-value]
    return "typed"


def localized_error(code: ErrorCode, lang: Optional[str] = "en", detail: str = "") -> str:
    lk = normalize_lang(lang)
    base = _ERROR_MESSAGES.get(code, _ERROR_MESSAGES[ErrorCode.OPERATION_FAILED])[lk]
    return f"{base} {detail}".strip() if detail else base


def new_id(prefix: str = "op") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def args_digest(args: Dict[str, Any]) -> str:
    raw = json.dumps(args or {}, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


@dataclass
class ClarificationCandidate:
    index: int
    stable_id: str
    label: str
    kind: str = "option"
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BoundConfirmation:
    """Short-lived confirmation token bound strictly to action, args, role, and draft revision."""
    operation_id: str
    action_type: str
    target_id: str
    role: str
    session_id: str
    digest: str
    draft_revision: int
    created_at: float
    expires_at: float
    amount_paise: Optional[int] = None
    customer_key: Optional[str] = None
    spoken_confirm_allowed: bool = False
    summary: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "action_type": self.action_type,
            "target_id": self.target_id,
            "role": self.role,
            "digest": self.digest,
            "draft_revision": self.draft_revision,
            "expires_at": self.expires_at,
            "amount_paise": self.amount_paise,
            "customer_key": self.customer_key,
            "spoken_confirm_allowed": self.spoken_confirm_allowed,
            "summary": self.summary,
        }


@dataclass
class AssistantCommand:
    request_id: str
    operation_id: str
    input_source: InputSource
    language: LangCode
    normalized_intent: str
    command_class: CommandClass
    risk_category: RiskCategory
    status: ExecutionStatus
    selected_action: Optional[str] = None
    arguments: Dict[str, Any] = field(default_factory=dict)
    required_roles: List[str] = field(default_factory=lambda: ["owner", "staff"])
    requires_confirmation: bool = False
    spoken_confirm_allowed: bool = False
    confirmation_mode: str = "none"
    allow_ai_fallback: bool = True
    context_version: int = 0
    cancelled: bool = False
    error_code: Optional[ErrorCode] = None
    message: str = ""
    tool_name: Optional[str] = None
    result_data: Optional[Dict[str, Any]] = None
    clarification_options: List[ClarificationCandidate] = field(default_factory=list)
    confirmation_token: Optional[Dict[str, Any]] = None
    legacy_payload: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            **self.legacy_payload,
            "request_id": self.request_id,
            "operation_id": self.operation_id,
            "input_source": self.input_source,
            "language": self.language,
            "normalized_intent": self.normalized_intent,
            "command_class": self.command_class.value,
            "risk_category": int(self.risk_category.value),
            "execution_status": self.status.value,
            "selected_action": self.selected_action,
            "arguments": self.arguments,
            "allowed_roles": list(self.required_roles),
            "requires_confirmation": self.requires_confirmation,
            "spoken_confirm_allowed": self.spoken_confirm_allowed,
            "confirmation_mode": self.confirmation_mode,
            "allow_ai_fallback": self.allow_ai_fallback,
            "context_version": self.context_version,
            "cancelled": self.cancelled,
            "error_code": self.error_code.value if self.error_code else None,
            "message": self.message,
        }
        if self.tool_name is not None:
            out["tool_name"] = self.tool_name
        if self.result_data is not None:
            out["result_data"] = self.result_data
        if self.clarification_options:
            out["clarification_options"] = [c.to_dict() for c in self.clarification_options]
        if self.confirmation_token is not None:
            out["confirmation_token"] = self.confirmation_token
        return out
