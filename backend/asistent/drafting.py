"""Khata and bill drafts prepared from a sentence, the one question asked when something is unclear, and corrections.

Nothing in this file saves. A draft goes to the open form, and only a click or Enter there can save it.
"""

from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from asistent import phrasing
from asistent.context import pick_candidate
from asistent.contracts import (
    AssistantCommand,
    ClarificationCandidate,
    CommandClass,
    ErrorCode,
    ExecutionStatus,
    LangCode,
    RiskCategory,
    localized_error,
)
from asistent.entity_resolution import customer_candidates, has_khata, product_candidates, resolve_party
from bi_engine.bill_draft import fill_line, make_line, match_products, quantity_reply
from bi_engine.hinglish_lexicon import normalize_devanagari_text
from bi_engine.intent_router import khata_party, normalize_indian_numbers_and_units, route_utterance
from bi_engine.spoken import sounds_alike, sounds_same

MOST_CHOICES = 8  # buttons in one question; the rest can be named

Base = Dict[str, Any]  # request_id, operation_id, input_source, language, context_version
Who = Tuple[str, str, str]  # session, role, shop


def msg(lang: LangCode, en: str, hi: str, hinglish: str) -> str:
    return en if lang == "en" else hi if lang == "hi" else hinglish


_PLAIN_NO_RE = re.compile(r"^\s*(?:(?:nahi+n?|no|nope|none)(?:\s+(?:nahi+n?|ji|of\s+(?:these|them)))*|(?:inmein|in\s*mein)\s+se\s+(?:koi\s+)?nahi+n?|koi\s+nahi+n?)[\s.!]*$")


class DraftingMixin:
    """Used by AssistantCommandService, which supplies `context` and `_wrap_legacy`."""

    # ── Questions ──────────────────────────────────────────────────────
    def _refuse(self, base: Base, target: str, roles: List[str]) -> AssistantCommand:
        return AssistantCommand(
            **base, normalized_intent="switch_screen", command_class=CommandClass.NAVIGATION,
            risk_category=RiskCategory.HIGH_RISK_OWNER, status=ExecutionStatus.FAILED, selected_action=target,
            required_roles=roles, allow_ai_fallback=False, error_code=ErrorCode.PERMISSION_REQUIRED,
            message=localized_error(ErrorCode.PERMISSION_REQUIRED, base["language"]),
            legacy_payload={"intent_type": "CONTROL", "sub_intent": "switch_screen", "target_id": target, "allowed_roles": roles},
        )

    def _ask_what(self, base: Base, message: str, sub: str = "clarify_context") -> AssistantCommand:
        """One question without choices: the sentence leaves out something only the person knows."""
        return AssistantCommand(
            **base, normalized_intent=sub, command_class=CommandClass.CLARIFICATION, risk_category=RiskCategory.SAFE_READ_NAV,
            status=ExecutionStatus.NEEDS_CLARIFICATION, allow_ai_fallback=False, message=message,
            legacy_payload={"intent_type": "READ", "sub_intent": sub},
        )

    def _ask_again(self, base: Base, asked: Any) -> AssistantCommand:
        cmd = self._ask_what(base, asked.prompt, "clarify_again")
        cmd.clarification_options = asked.candidates
        return cmd

    def _try_clarification_amount_correction(
        self, base: Base, who: Who, asked: Any, raw_input: str,
    ) -> Optional[AssistantCommand]:
        """Handle amount corrections while a khata customer/entry clarification is open.

        Returns an AssistantCommand when the reply looks like a revised (or invalid/ambiguous)
        amount correction, or None when it should be treated as an ordinal pick, candidate name,
        cancellation, or new topic.
        """
        if not asked or (asked.resume or {}).get("kind") != "khata" or not asked.candidates:
            return None
        s_raw = str(raw_input or "").strip()
        if not s_raw:
            return None
        # Convert Devanagari words & digits, normalize Indian word-numbers & commas
        s_norm = normalize_devanagari_text(s_raw)
        s_norm = re.sub(r"(?<=\d),(?=\d{2,3}(?!\d))", "", s_norm)
        s_num = normalize_indian_numbers_and_units(s_norm).lower().replace("’", "'").strip()

        # The cashier can correct the direction before choosing a customer.
        # Keep the identity unresolved and invalidate previous approvals.
        direction = re.fullmatch(r"(udhaar|udhar|jama)\s+nahi[n]?\s*[,।]?\s*(udhaar|udhar|jama)[.।]?", s_num)
        if (asked.kind == "customer_ambiguity" and direction
                and (direction[1] == "jama") != (direction[2] == "jama")):
            resume = copy.deepcopy(asked.resume)
            paid = direction[2] == "jama"
            resume["legacy"].update(entry_type_hint="credit" if paid else "debit", entry_type_unclear=False)
            payload = resume["legacy"]["ui_plan"][-1]["payload"]
            if not paid:
                payload.pop("payment_mode", None)
                resume["legacy"].pop("payment_mode_hint", None)
                if payload.get("note") == "Vasooli / Jama":
                    payload["note"] = ""
            amount = float(resume["legacy"].get("amount_hint") or 0)
            rs = f"₹{amount:g} " if amount else ""
            prompt = msg(base["language"],
                         f"{rs}{'received' if paid else 'on credit'}. Which customer?",
                         f"{rs}{'जमा' if paid else 'उधार'}। किस ग्राहक के लिए?",
                         f"{rs}{'jama' if paid else 'udhaar'}. Kaun se grahak?")
            session, role, shop = who
            self.context.update_clarification(session, role, prompt=prompt, resume=resume, shop_id=shop)
            cmd = self._ask_what(base, prompt, "clarify_customer")
            cmd.clarification_options = list(asked.candidates)
            cmd.error_code = ErrorCode.CUSTOMER_AMBIGUOUS
            return cmd

        # "लक्ष्मी को 90 उधार लिखो" is a whole entry of its own. Its amount must not go to the person asked about before.
        own = route_utterance(raw_input)
        if own.get("sub_intent") in ("write_khata", "write_daybook") and re.search(r"\d", s_num) and (own.get("customer_hint") or khata_party(raw_input)):
            return None

        # Never swallow cancellations, navigation, questions, or new business queries
        if re.search(
            r"\b(?:open|show|go\s+to|billing|inventory|maal|reports|hisaab|settings|dashboard|home|"
            r"sales|bikri|profit|stock|top|forecast|predict|how|what|why|who|when|where|"
            r"kitna|kitni|kaun|kya|stop|cancel|abort|ruk\w*|rehne|chhod\w*|chodo|leave|never\s*mind|forget)\b",
            s_num,
        ):
            return None

        # Never hijack plain ordinal/number-prefix choices like "1", "2", "no 2", "no. 2", "option 2", "pehli wali"
        if re.fullmatch(r"(?:option|number|no\.?)\s+\d{1,2}", s_num):
            return None
        # "मीना नंबर 2", "2 नंबर वाली मीना", "nahi, 2 number wali": the number points at a choice.
        points = re.search(r"\b(?:option|number|nambar|नंबर|नम्बर)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:number|nambar|नंबर|नम्बर|wal[aei])(?=\s|$)", s_num)
        if points and 1 <= int(points.group(1) or points.group(2)) <= len(asked.candidates):
            return None
        if re.fullmatch(r"\d{1,2}", s_num) and 1 <= int(s_num) <= len(asked.candidates):
            return None

        has_dev_neg = bool(re.search(r"(?<![\u0900-\u097f])(?:नहीं|नही|ना|गलत)(?![\u0900-\u097f])", s_raw))  # not the end of मीना
        has_comma_no = bool(re.match(r"^\s*(?:no|nope|nahi|nahin|sorry|actually|oops)\s*[,:]", s_norm, re.I))
        has_currency = bool(re.search(r"(?:₹|\brs\.?\b|\binr\b|\brupees?\b|\brupaye?\b|\brupay\b|रुपये|रुपए|रुपया)", s_raw + " " + s_num, re.I))
        has_verb = bool(re.search(r"\b(?:actually|make\s+it|it\s+was|it\s+is|it'?s|should\s+be|change\s+(?:the\s+)?amount|amount|rakam|likho|likh\s+do|kar\s+do|karo|wrong\s+amount|galat\s+rakam|different\s+amount)\b", s_num))
        has_neg_cue = bool(re.match(r"^\s*(?:no|nope|nahi|nahin|arre|are|oops|sorry|galat|wrong|balki|matlab)\b", s_num))
        corr = phrasing.correction(s_num)
        nums = re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?", s_num)

        # Bare number larger than candidate count (e.g. "350" or "350.50") counts as an amount revision
        bare_large_num = bool(re.fullmatch(r"-?\d+(?:\.\d+)?", s_num)) and (
            len(nums) == 1 and (float(nums[0]) <= 0 or float(nums[0]) > len(asked.candidates) or "." in nums[0])
        )

        # If it matches candidate name words (e.g. "Meena Gupta", "Sharma"), let normal resolution run.
        # "nahi 350, doosri wali": a number too large to be a choice is the new amount, and the name is asked again.
        neg_large_num = has_neg_cue and len(nums) == 1 and float(nums[0]) > len(asked.candidates)
        if not (has_dev_neg or has_comma_no or has_currency or has_verb or corr or bare_large_num or neg_large_num):
            return None
        # Avoid catching e.g. "no, Meena Sharma" or "nahi, dusri wali" as a bad amount
        if not nums and not phrasing.amount_problem(s_raw) and not re.search(
            r"\b(?:three|four|five|six|seven|eight|nine|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|maybe|or|ya|wrong\s+amount|galat\s+rakam|different\s+amount|pata\s+nahi)\b",
            s_num,
        ):
            return None
        # Also ignore "no, second" / "nahi, pehli wali" when a candidate ordinal word is present with no digits
        if not nums and re.search(r"\b(?:first|second|third|fourth|last|pehla|pehli|doosra|doosri|dusra|dusri|teesra|teesri|aakhri)\b", s_num):
            return None

        session, role, shop = who
        lk = base["language"]
        prev_resume = copy.deepcopy(asked.resume)
        prev_legacy = prev_resume.setdefault("legacy", {})
        old_amount = float(prev_legacy.get("amount_hint") or 0)
        said = asked.original_text or ""

        def _keep_clarification(prompt_text: str, new_resume: Dict[str, Any], sub: str = "clarify_customer") -> AssistantCommand:
            updated = self.context.update_clarification(session, role, prompt=prompt_text, resume=new_resume, shop_id=shop)
            cmd = self._ask_what(base, prompt_text, sub)
            cmd.clarification_options = list((updated or asked).candidates)
            cmd.error_code = ErrorCode.CUSTOMER_AMBIGUOUS if asked.kind == "customer_ambiguity" else None
            return cmd

        # Ambiguous small integer like "no, 2" (comma + no currency/verb + <= len(candidates))
        if (
            has_comma_no and len(nums) == 1 and "." not in nums[0] and not has_currency and not has_verb
            and 1 <= int(float(nums[0])) <= len(asked.candidates)
        ):
            n_val = int(float(nums[0]))
            prompt = msg(
                lk,
                f'Did you mean choice {n_val} or ₹{n_val}? Reply "option {n_val}" or "₹{n_val}".',
                f'क्या आपका मतलब विकल्प {n_val} था या ₹{n_val}? "option {n_val}" या "₹{n_val}" लिखें।',
                f'Kya aapka matlab option {n_val} tha ya ₹{n_val}? "option {n_val}" ya "₹{n_val}" likhein.',
            )
            return _keep_clarification(prompt, prev_resume, "clarify_amount_or_choice")

        # Validate amount: reject zero, negative, >2 decimal places, multiple numbers, or word ambiguity
        prob = phrasing.amount_problem(s_raw) or phrasing.amount_problem(s_norm)
        multi_or_ambig = (
            len(nums) != 1
            or bool(re.search(r"\b(?:or|ya|either|maybe)\b", s_num))
            or bool(re.search(
                r"\b(?:one|two|three|four|five|six|seven|eight|nine)\s+(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)\b",
                s_num,
            ))
        )
        parsed_val: Optional[float] = None
        if not prob and not multi_or_ambig:
            try:
                cand_val = float(nums[0])
                if 0 < cand_val <= 10_000_000:
                    parsed_val = round(cand_val, 2)
                else:
                    prob = "zero" if cand_val == 0 else "range"
            except ValueError:
                prob = "invalid"

        if parsed_val is None:
            # Clear the stale amount so a subsequent customer choice can NEVER silently apply the old amount.
            prev_legacy["amount_hint"] = None
            old_note_en = f" I cleared the earlier ₹{old_amount:g}." if old_amount else ""
            old_note_hi = f" मैंने पुरानी रकम ₹{old_amount:g} हटा दी है।" if old_amount else ""
            old_note_hl = f" Maine purani rakam ₹{old_amount:g} hata di hai." if old_amount else ""
            prompt = msg(
                lk,
                f"I could not understand the new amount.{old_note_en} Please enter a valid amount above ₹0 (up to 2 decimal places) and choose which \"{said or 'customer'}\".",
                f"नई रकम समझ नहीं आई।{old_note_hi} कृपया ₹0 से ज़्यादा की सही रकम अंकों में बताएँ और कौन से \"{said or 'ग्राहक'}\" चुनें।",
                f"Nayi rakam samajh nahi aayi.{old_note_hl} Kripya ₹0 se zyada ki sahi rakam ankon mein batayein aur kaun se \"{said or 'grahak'}\" chunein.",
            )
            return _keep_clarification(prompt, prev_resume, "clarify_amount")

        # Valid revised amount — update resume & prompt while keeping all customer choices intact.
        prev_legacy["amount_hint"] = parsed_val
        rs_new = f"₹{parsed_val:g}"
        who_label = said or "customer"
        if old_amount and old_amount != parsed_val:
            rs_old = f"₹{old_amount:g}"
            prompt = msg(
                lk,
                f'Updated to {rs_new} (was {rs_old}). Which "{who_label}"?',
                f'रकम {rs_new} कर दी (पहले {rs_old} थी)। किस "{who_label}" के लिए?',
                f'Rakam {rs_new} kar di (pehle {rs_old} thi). Kis "{who_label}" ke liye?',
            )
        else:
            prompt = msg(
                lk,
                f'{rs_new} for which "{who_label}"?',
                f'{rs_new} किस "{who_label}" के लिए?',
                f'{rs_new} kis "{who_label}" ke liye?',
            )
        return _keep_clarification(prompt, prev_resume, "clarify_customer")

    def _try_person_or_mode(self, base: Base, who: Who, asked: Any, raw: str, ctx: Any) -> Optional[AssistantCommand]:
        """
        "रेखा नहीं, लक्ष्मी" or "UPI से दिए", said about the entry being asked about or the entry on the form.
        The amount and the direction stay. Whose account it is gets worked out again, with the same question as always.
        """
        session, role, shop = who
        pending = asked if asked and asked.candidates and (asked.resume or {}).get("kind") == "khata" else None
        active = None if asked else self.context.get_draft(session, role, shop_id=shop)
        if active is not None and active.kind != "khata" or not (pending or active):
            return None
        lk = base["language"]

        mode = phrasing.mode_reply(raw)
        if mode and active:
            return self._correct_draft(base, who, active, {"payment_mode": mode}, ctx)
        if mode:
            resume = copy.deepcopy(pending.resume)
            legacy, paid = resume["legacy"], resume["legacy"].get("entry_type_hint") == "credit" and not resume["legacy"].get("entry_type_unclear")
            if paid:
                legacy["payment_mode_hint"] = mode
            way = {"cash": msg(lk, "cash", "नकद", "cash"), "upi": "UPI", "bank": msg(lk, "bank", "बैंक", "bank")}[mode]
            rs = f"₹{float(legacy.get('amount_hint') or 0):g}"
            prompt = msg(lk, f"{rs} received, {way}. Which account?", f"{rs} जमा, {way}। किसका खाता?", f"{rs} jama, {way}. Kiska khata?") if paid else (
                self._no_mode_on_credit(lk) + " " + pending.prompt)
            self.context.update_clarification(session, role, prompt=prompt, resume=resume, shop_id=shop)
            cmd = self._ask_what(base, prompt, "clarify_customer")
            cmd.clarification_options = list(pending.candidates)
            return cmd

        change = phrasing.not_that_person(raw)
        if change is None or (pending and any(pick_candidate(pending.candidates, raw, pending.original_text))):
            return None
        old, new = change
        if pending and not old:
            chosen, _ = pick_candidate(pending.candidates, new, pending.original_text)
            if chosen is not None:  # "नहीं, मीना शर्मा": one of the names on the list
                self.context.resolve_clarification(session, role, raw, shop_id=shop)
                return self._carry_on(base, who, pending.resume, chosen, ctx)
        if pending:
            about = " ".join([pending.original_text, *(str(c.payload.get("customer_name") or "") for c in pending.candidates)])
        else:
            about = str(active.data.get("customer") or active.data.get("customer_name") or "")
        known = about.lower().split()
        if not all(w in known or any(sounds_same(w, k) for k in known) for w in old.split()):
            return None
        if not has_khata(ctx.shop_ops, new):
            return None
        if active:
            return self._correct_draft(base, who, active, {"op": "set_customer", "customer": new}, ctx)
        self.context.resolve_clarification(session, role, raw, shop_id=shop)  # the question about the first person is over
        legacy = copy.deepcopy(pending.resume["legacy"])
        legacy["customer_hint"] = new
        return self._draft_khata(base, who, legacy, ctx)

    @staticmethod
    def _no_mode_on_credit(lk: str) -> str:
        return msg(lk, 'This is goods on credit, so no payment is recorded. If they paid, say "not credit, payment".',
                   'यह उधार है, इसमें भुगतान नहीं लिखा जाता। पैसे दिए हों तो "उधार नहीं, जमा" बोलें।',
                   'Yeh udhaar hai, ismein payment nahi likha jata. Paise diye hon to "udhaar nahi, jama" bolein.')

    def _ask_which(
        self, base: Base, who: Who, kind: str, prompt: str, cands: List[ClarificationCandidate], resume: Dict[str, Any], original: str,
    ) -> AssistantCommand:
        session, role, shop = who
        self.context.set_clarification(session, role, f"{kind}_ambiguity", prompt, cands, original_text=original, shop_id=shop, resume=resume, operation_id=base["operation_id"])
        cmd = self._ask_what(base, prompt, f"clarify_{kind}")
        cmd.clarification_options = cands
        cmd.error_code = {"customer": ErrorCode.CUSTOMER_AMBIGUOUS, "product": ErrorCode.PRODUCT_NOT_FOUND}.get(kind)
        return cmd

    def _try_none_of_these(self, base: Base, who: Who, asked: Any, raw: str, ctx: Any) -> Optional[AssistantCommand]:
        """ "Did you mean Dettol?" "Nahi." The rest of the order goes on; this line stays in the person's own words."""
        if not asked or asked.kind != "product_ambiguity" or (asked.resume or {}).get("kind") != "bill":
            return None
        state = asked.resume["state"]
        if not (state["items"] or state["unclear"]) or not _PLAIN_NO_RE.match(normalize_devanagari_text(raw).lower()):
            return None
        session, role, shop = who
        self.context.resolve_clarification(session, role, raw, shop_id=shop)
        none = ClarificationCandidate(index=0, stable_id="prod_none", kind="product", label=asked.original_text, payload={"not_listed": asked.original_text})
        return self._carry_on(base, who, asked.resume, none, ctx)

    def _ask_customer(
        self, base: Base, who: Who, said: str, people: List[Dict[str, Any]], or_new: bool, resume: Dict[str, Any],
    ) -> AssistantCommand:
        lk = base["language"]
        cands = customer_candidates(people)
        if or_new and all(p["name"].strip().lower() != said.lower() for p in people):
            cands.append(ClarificationCandidate(
                index=len(cands) + 1, stable_id="cust_new", kind="customer",
                label=msg(lk, f"New khata: {said}", f"नया खाता: {said}", f"Naya khata: {said}"),
                payload={"customer_name": said, "aliases": ["new", "naya", "nayi"]},
            ))
        amount = float((resume.get("legacy") or {}).get("amount_hint") or 0)
        rs = f"₹{amount:g} " if amount else ""  # the amount stays in the entry while the name is asked
        prompt = msg(lk, f'{rs}for which "{said}"?' if rs else f'Which "{said}"?', f'{rs}किस "{said}" के लिए?' if rs else f'कौन से "{said}"?',
                     f'{rs}kis "{said}" ke liye?' if rs else f'Kaun se "{said}"?')
        if or_new and len(people) == 1 and len(cands) == 2:
            prompt = msg(lk, f'{rs}Existing account "{people[0]["name"]}" or new account "{said}"?',
                         f'{rs}पुराना खाता "{people[0]["name"]}" या नया खाता "{said}"?',
                         f'{rs}Purana khata "{people[0]["name"]}" ya naya khata "{said}"?')
        return self._ask_which(base, who, "customer", prompt, cands, resume, said)

    def _ask_amount(self, base: Base, who: Who, legacy: Dict[str, Any], state: Dict[str, Any], which: int, ctx: Any, again: str = "") -> AssistantCommand:
        """How much of one product. "2 ya 3" gives the choices; any other amount may be said as well."""
        lk, ask = base["language"], state["unclear"][which]
        name = ask["names"][0]
        meta = ctx.shop_ops._load_product_catalog_map()[name]
        unit = str(meta.get("unit") or "pcs")
        lines = [fill_line(name, meta, {"quantity": n, "measure": tuple(m) if m else None}) for n, m in ask["want"].get("choices") or []]
        amounts = [f"{line['quantity']:g}" for line in lines if line]
        cands = [
            ClarificationCandidate(index=i, stable_id=f"quantity_{i}", kind="quantity", label=f"{n} {unit}", payload={"quantity": float(n), "product_name": name})
            for i, n in enumerate(amounts, start=1)
        ] if len(set(amounts)) == len(lines) > 1 else []
        if cands:
            both = [f"{n} {unit}" for n in amounts]
            prompt = msg(lk, f"{name}: {' or '.join(both)}?", f"{name}: {' या '.join(both)}?", f"{name}: {' ya '.join(both)}?")
        else:
            prompt = msg(
                lk, f'How many {unit} of {name}? For example: "2". Nothing was added.', f'{name} कितने {unit}? जैसे: "2"। अभी कुछ नहीं जोड़ा।',
                f'{name} kitne {unit}? Jaise: "2". Abhi kuch nahi joda.')
        out = self._ask_which(base, who, "quantity", again + prompt, cands, {"kind": "bill_quantity", "legacy": legacy, "state": state, "which": which}, ask["said"])
        return out

    def _try_quantity_reply(self, base: Base, who: Who, asked: Any, raw: str, ctx: Any) -> Optional[AssistantCommand]:
        """ "3", "teen packet", "make it 6", said when the quantity of one line was asked."""
        resume = (asked.resume or {}) if asked else {}
        if resume.get("kind") != "bill_quantity":
            return None
        state, which, lk = copy.deepcopy(resume["state"]), resume["which"], base["language"]
        ask = state["unclear"][which]
        name = ask["names"][0]
        meta = ctx.shop_ops._load_product_catalog_map().get(name)
        if meta is None:
            return None
        again = msg(lk, "Please say one amount. ", "एक ही मात्रा बताइए। ", "Ek hi matra batayein. ")
        if _PLAIN_NO_RE.match(normalize_devanagari_text(raw).lower()):
            return self._ask_amount(base, who, resume["legacy"], state, which, ctx, again)
        heard = quantity_reply(raw, name, meta, ctx.shop_ops.product_aliases())
        if heard is None:
            return None
        line = heard["line"]
        listed = [c.payload["quantity"] for c in asked.candidates]
        # "1" after "2 or 3?" may mean the first choice, or one packet. Neither is taken.
        if line is None or (heard["bare"] and listed and line["quantity"] not in listed and line["quantity"] <= len(listed)):
            return self._ask_amount(base, who, resume["legacy"], state, which, ctx, again)
        session, role, shop = who
        self.context.resolve_clarification(session, role, "", shop_id=shop)
        return self._fill_amount(base, who, resume, line, ctx)

    def _fill_amount(self, base: Base, who: Who, resume: Dict[str, Any], line: Dict[str, Any], ctx: Any) -> AssistantCommand:
        state = copy.deepcopy(resume["state"])
        done = state["unclear"].pop(resume["which"])
        state["items"].insert(done["at"], line)
        for later in state["unclear"][resume["which"]:]:
            later["at"] += 1
        return self._draft_bill(base, who, copy.deepcopy(resume["legacy"]), state, ctx)

    def _try_other_product(self, base: Base, who: Who, asked: Any, raw: str, ctx: Any) -> Optional[AssistantCommand]:
        """A product that fits the question but was too far down to be on the buttons."""
        more = (asked.resume or {}).get("more") if asked else None
        if not more or pick_candidate(asked.candidates, raw, asked.original_text) != (None, False):
            return None
        rows = [p for p in ctx.shop_ops.inventory.list_products(include_cost=False) if p["product_name"] in more]
        chosen, _unclear = pick_candidate(product_candidates(rows), raw, asked.original_text)
        if chosen is None or re.fullmatch(r"\W*\d+\W*", raw):
            return None
        session, role, shop = who
        self.context.resolve_clarification(session, role, raw, shop_id=shop)
        return self._carry_on(base, who, asked.resume, chosen, ctx)

    # ── Drafts ─────────────────────────────────────────────────────────
    def _wrap(self, base: Base, who: Who, legacy: Dict[str, Any]) -> AssistantCommand:
        session, role, shop = who
        self.context.forget_topic(session, role, shop_id=shop)
        return self._wrap_legacy(
            base["request_id"], base["operation_id"], base["input_source"], base["language"], role, session, shop, base["context_version"], legacy,
        )

    def _draft_khata(self, base: Base, who: Who, legacy: Dict[str, Any], ctx: Any, customer_known: bool = False) -> AssistantCommand:
        lk = base["language"]
        said = str(legacy.get("customer_hint") or "")
        if customer_known and said and not legacy.get("amount_hint"):
            # A choice is not a replacement amount. Keep the prior form untouched.
            return self._ask_what(base, msg(
                lk, f"How much for {said}? Repeat the name and amount. The form is unchanged.",
                f"{said} के लिए कितने रुपये? नाम और रकम फिर बताइए। फ़ॉर्म नहीं बदला है।",
                f"{said} ke liye kitne rupaye? Naam aur rakam phir batayein. Form nahi badla."
            ), "clarify_amount")
        if not legacy.get("amount_hint"):
            return self._ask_what(base, msg(
                lk, "What amount in rupees? Repeat the name and amount together.",
                "रकम कितने रुपये है? नाम और रकम साथ में बताइए।",
                "Kitne rupaye? Naam aur rakam saath mein batayein."), "clarify_amount")
        if not said:
            return self._ask_what(base, msg(
                lk, "Whose account? Repeat the name and amount together.",
                "किसका खाता? नाम और रकम साथ में बताइए।",
                "Kiska khata? Naam aur rakam saath mein batayein."), "clarify_customer")
        if said and not customer_known:
            name, people, or_new = resolve_party(ctx.shop_ops, said)
            if name is None:
                return self._ask_customer(base, who, said, people, or_new, {"kind": "khata", "legacy": legacy})
            legacy["customer_hint"] = name
        name, amount = str(legacy.get("customer_hint") or ""), float(legacy.get("amount_hint") or 0)

        if legacy.get("entry_type_unclear"):
            rs = f"₹{amount:g}" if amount else ""
            cands = [
                ClarificationCandidate(
                    index=1, stable_id="khata_paid", kind="entry_type",
                    label=msg(lk, f"{name} paid {rs}", f"{name} ने {rs} चुकाए (जमा)", f"{name} ne {rs} chukaye (jama)"),
                    payload={"entry_type": "credit", "aliases": ["paid", "jama", "chukaye", "received", "wapas"]}),
                ClarificationCandidate(
                    index=2, stable_id="khata_took", kind="entry_type",
                    label=msg(lk, f"{name} took {rs} on credit", f"{name} ने {rs} उधार लिया", f"{name} ne {rs} udhaar liya"),
                    payload={"entry_type": "debit", "aliases": ["took", "udhaar", "credit", "liya"]}),
            ]
            prompt = msg(lk, "Did they pay, or take credit?", "पैसे जमा किए या उधार लिया?", "Paise jama kiye ya udhaar liya?")
            return self._ask_which(base, who, "entry_type", prompt, cands, {"kind": "khata", "legacy": legacy}, "")

        entry = str(legacy.get("entry_type_hint") or "debit")
        step = legacy["ui_plan"][-1]
        step["payload"].update(customer=name, amount=amount or None, entry_type=entry)
        if entry == "credit" and legacy.get("payment_mode_hint"):
            step["payload"]["payment_mode"] = legacy["payment_mode_hint"]  # money by UPI is not in the drawer
        rs = f"₹{amount:g}" if amount else "₹ __"
        step["label"] = f"{name or 'Customer'}: {rs} {'received' if entry == 'credit' else 'on credit'}"
        step["hinglish_label"] = f"{name or 'Customer'} ka {rs} {'jama' if entry == 'credit' else 'udhaar'}"
        legacy["amount_hint"] = amount or None
        return self._wrap(base, who, legacy)

    def _draft_bill(self, base: Base, who: Who, legacy: Dict[str, Any], state: Dict[str, Any], ctx: Any) -> AssistantCommand:
        """Everything the bill needs is known, or the first unclear item becomes one question."""
        lk, ops = base["language"], ctx.shop_ops
        catalog = ops._load_product_catalog_map()
        which = next((n for n, u in enumerate(state["unclear"]) if u["why"] == "product"), None)
        if which is not None:
            ask, rest = state["unclear"][which], state["unclear"][:which] + state["unclear"][which + 1:]
            by_name = {p["product_name"]: p for p in ops.inventory.list_products(include_cost=False)}
            every = [by_name[n] for n in ask["names"] if n in by_name]
            products = every[:MOST_CHOICES]
            if products:
                said = ask["said"]
                prompt = (
                    msg(lk, f'Did you mean this for "{said}"?', f'"{said}" से यह मतलब था?', f'"{said}" se yeh matlab tha?') if len(products) == 1
                    else msg(lk, f'Which "{said}"?', f'कौन सा "{said}"?', f'Kaun sa "{said}"?')
                )
                resume = {"kind": "bill", "legacy": legacy, "state": {**state, "unclear": rest}, "want": ask["want"], "at": ask["at"], "after": which,
                          "more": [p["product_name"] for p in every[MOST_CHOICES:]]}
                if resume["more"]:
                    left = len(resume["more"])
                    prompt += msg(lk, f" {left} more: say the brand or size.", f" {left} और हैं: ब्रांड या साइज़ बोलें।", f" {left} aur hain: brand ya size bolein.")
                if state["items"] or rest:  # a wrong suggestion must not cost the rest of the order
                    prompt += msg(lk, ' If not, say "no".', ' नहीं हो तो "नहीं" बोलें।', ' Nahi ho to "nahi" bolein.')
                return self._ask_which(base, who, "product", prompt, product_candidates(products), resume, "" if ask["want"].get("each") else said)
            return self._draft_bill(base, who, legacy, {**state, "unclear": rest}, ctx)

        # "2 ya 3 packet" is asked by itself. The other lines wait in the state and go on the bill once.
        either = next((n for n, u in enumerate(state["unclear"]) if u["want"].get("choices") and u["names"][0] in catalog), None)
        if either is not None:
            return self._ask_amount(base, who, legacy, state, either, ctx)

        # What is known is kept. Nothing opens while part of the order is still open: one question settles all of it.
        open_lines = [(u["at"], u["names"][0]) for u in state["unclear"] if u["names"][0] in catalog]
        no_price = [i["product_name"] for i in state["items"] if not self._is_sold(i, catalog)]
        known = [i for i in state["items"] if self._is_sold(i, catalog)]
        if not known and open_lines:
            return self._ask_amount(base, who, legacy, state, next(n for n, u in enumerate(state["unclear"]) if u["names"][0] in catalog), ctx)
        if known and (open_lines or no_price) and not state.get("settled"):
            return self._ask_rest(base, who, legacy, state, known, no_price, [name for _at, name in open_lines])
        for at, name in reversed(open_lines):  # chosen to be filled in on the bill, which cannot be saved without a quantity
            state["items"].insert(at, make_line(name, catalog[name], 0.0))

        payload = legacy["ui_plan"][-1]["payload"]
        payload["items"] = state["items"]
        if state.get("payment_mode"):
            payload["payment_mode"] = state["payment_mode"]
        notes = []
        customer = str(state.get("customer") or "")
        if customer and customer.lower() not in ops.ANONYMOUS_CUSTOMERS:
            name, people, _new = resolve_party(ops, customer)
            said = customer.lower().split()
            if name is None and len(people) == 1 and len(said) == len(people[0]["name"].split()) and all(
                    sounds_alike(a, b) for a, b in zip(said, people[0]["name"].lower().split())):
                name = people[0]["name"]  # रमेश शर्मा is Ramesh Sharma. The name is on the form to be seen before saving.
            payload["customer_name"] = name or ""
            if name is None:
                notes.append(msg(
                    lk, f'More than one khata could be "{customer}". Choose the name on the bill.',
                    f'"{customer}" एक से ज़्यादा हो सकते हैं। बिल में नाम चुनें।', f'"{customer}" ek se zyada ho sakte hain. Bill mein naam chunein.'))
        unpriced = ", ".join(i["product_name"] for i in state["items"] if not i["unit_price"])
        if unpriced and len(state["items"]) > 1 and not state.get("settled"):
            return self._ask_what(base, msg(
                lk, f"Missing price for {unpriced}. Check the product and price, then repeat the bill. Nothing added.",
                f"{unpriced} का दाम नहीं मिला। नाम और दाम जाँचकर बिल फिर बताइए। अभी कुछ नहीं जोड़ा।",
                f"{unpriced} ka daam nahi mila. Naam aur daam check karke bill phir batayein. Abhi kuch nahi joda."
            ), "clarify_price")
        if unpriced:
            notes.append(msg(
                lk, f"No price in your product list: {unpriced}. Enter it or pick the right item.",
                f"आपके माल में रेट नहीं है: {unpriced}। रेट भरें या सही माल चुनें।",
                f"Aapke maal mein rate nahi hai: {unpriced}. Rate bharein ya sahi maal chunein."))
        no_count = ", ".join(name for _at, name in open_lines)
        if no_count:
            notes.append(msg(lk, f"Enter the quantity: {no_count}.", f"मात्रा भरें: {no_count}।", f"Matra bharein: {no_count}."))
        left_out = ", ".join(f'"{s}"' for s in [*state.get("left_out", []), *state.get("skipped", [])[:3]])
        if left_out:
            notes.append(msg(lk, f"Not on the bill: {left_out}.", f"बिल में नहीं जोड़ा: {left_out}।", f"Bill mein nahi joda: {left_out}."))
        if notes:
            legacy["message"] = " ".join(notes)
        shown = ", ".join(f"{i['quantity']:g} x {i['product_name']}" for i in state["items"][:3]) + ("…" if len(state["items"]) > 3 else "")
        legacy["ui_plan"][-1].update(label=f"Bill: {shown}", hinglish_label=f"Bill: {shown}")
        return self._wrap(base, who, legacy)

    @staticmethod
    def _is_sold(line: Dict[str, Any], catalog: Dict[str, Any]) -> bool:
        """A product of this shop with a price. "10 ka Surf" has a price, but Surf may not be one."""
        return line["product_name"] in catalog and bool(line["unit_price"])

    def _ask_rest(
        self, base: Base, who: Who, legacy: Dict[str, Any], state: Dict[str, Any], known: List[Dict[str, Any]], no_price: List[str], no_count: List[str],
    ) -> AssistantCommand:
        """Part of the order is clear. Leave the rest out, or put it on the bill to be filled in by hand."""
        lk = base["language"]
        have = ", ".join(f"{i['quantity']:g} x {i['product_name']}" for i in known)
        parts = [msg(lk, f"Understood: {have}.", f"समझ आया: {have}।", f"Samajh aaya: {have}.")]
        if no_price:
            these = ", ".join(no_price)
            parts.append(msg(lk, f"No such product or price: {these}.", f"माल या रेट नहीं मिला: {these}।", f"Maal ya rate nahi mila: {these}."))
        if no_count:
            these = ", ".join(no_count)
            parts.append(msg(lk, f"Quantity not clear: {these}.", f"मात्रा साफ़ नहीं: {these}।", f"Matra saaf nahi: {these}."))
        cands = [
            ClarificationCandidate(index=1, stable_id="bill_without", kind="bill_rest", payload={"rest": False}, label=msg(
                lk, "Make the bill without them", "इनके बिना बिल बनाएँ", "Inke bina bill banayein")),
            ClarificationCandidate(index=2, stable_id="bill_with", kind="bill_rest", payload={"rest": True}, label=msg(
                lk, "Add them too, I will fill in what is missing", "इन्हें भी रखें, बाकी मैं भरूँगा", "Inhein bhi rakhein, baaki main bharunga")),
        ]
        resume = {"kind": "bill_rest", "legacy": legacy, "state": state}
        return self._ask_which(base, who, "bill_rest", " ".join(parts), cands, resume, "")

    def _first_of_previous(self, base: Base, who: Who, keep: int, mem: Any, said: str, ctx: Any) -> AssistantCommand:
        """The first few of the products just shown, in the order they were shown."""
        session, role, shop = who
        lk = base["language"]
        if not mem.last_product_ids:
            return self._ask_what(base, msg(
                lk, 'The first of which list? Ask "Which items are about to run out?" first.', 'किस सूची में से? पहले पूछें "कौन सा माल खत्म होने वाला है?"',
                'Kis list mein se? Pehle poochein "Kaunsa maal khatam hone wala hai?"'))
        rows = {int(p["id"]): p for p in ctx.shop_ops.inventory.list_products(include_cost=False)}
        ids = [i for i in mem.last_product_ids if i in rows][:keep]
        text = ", ".join(rows[i]["product_name"] for i in ids)
        self.context.record_turn(
            session, role, said, text, shop_id=shop, result_kind=mem.last_result_kind, product_ids=ids, measurement=mem.last_measurement,
            tool_name=mem.last_tool_name)
        return AssistantCommand(
            **base, normalized_intent="first_of_previous", command_class=CommandClass.READ, risk_category=RiskCategory.SAFE_READ_NAV,
            status=ExecutionStatus.SUCCEEDED, allow_ai_fallback=False, message=text, result_data={"product_ids": ids},
            legacy_payload={"intent_type": "READ", "sub_intent": "first_of_previous"},
        )

    @staticmethod
    def _find_line(items: List[Dict[str, Any]], patch: Dict[str, Any], aliases: Dict[str, str]) -> Optional[int]:
        """Which line of the open bill a correction names, or None when that is not certain."""
        if "line" in patch:
            at = len(items) if patch["line"] < 0 else int(patch["line"])
            return at if 1 <= at <= len(items) else None
        names = [str(i.get("product_name") or "") for i in items]
        found, sure = match_products(str(patch["item"]), {n: {} for n in names}, aliases)
        return names.index(found[0]) + 1 if sure and names.count(found[0]) == 1 else None

    # ── Answers and corrections ────────────────────────────────────────
    def _carry_on(self, base: Base, who: Who, resume: Dict[str, Any], chosen: ClarificationCandidate, ctx: Any) -> AssistantCommand:
        """The person answered the question, so finish the request it belonged to. Still only a draft or an answer."""
        lk, ops, picked = base["language"], ctx.shop_ops, chosen.payload
        out: Optional[AssistantCommand] = None
        if resume["kind"] == "khata":
            legacy = copy.deepcopy(resume["legacy"])
            if "customer_name" in picked:
                legacy["customer_hint"] = picked["customer_name"]
            if "entry_type" in picked:
                legacy.update(entry_type_hint=picked["entry_type"], entry_type_unclear=False)
            out = self._draft_khata(base, who, legacy, ctx, customer_known=True)
        elif resume["kind"] == "bill":
            state, want = copy.deepcopy(resume["state"]), resume["want"]
            if "not_listed" in picked:
                count = 1.0 if want.get("rupees") else float(want.get("quantity") or 0)
                line: Optional[Dict[str, Any]] = make_line(picked["not_listed"], {}, count)
            else:
                meta = ops._load_product_catalog_map().get(picked["product_name"])
                want = (want.get("each") or {}).get(picked["product_name"], want)
                line = fill_line(picked["product_name"], meta, want) if meta else None
            after = int(resume.get("after") or 0)
            if line is None:
                state["unclear"].insert(after, {
                    "said": picked["product_name"], "want": want, "at": resume["at"], "names": [picked["product_name"]], "why": "quantity"})
            else:
                state["items"].insert(resume["at"], line)
                for later in state["unclear"][after:]:
                    later["at"] += 1
            out = self._draft_bill(base, who, copy.deepcopy(resume["legacy"]), state, ctx)
        elif resume["kind"] == "bill_quantity":
            meta = ops._load_product_catalog_map().get(picked["product_name"])
            if meta:
                out = self._fill_amount(base, who, resume, make_line(picked["product_name"], meta, picked["quantity"]), ctx)
        elif resume["kind"] == "bill_rest":
            state = copy.deepcopy(resume["state"])
            if not picked.get("rest"):
                catalog = ops._load_product_catalog_map()
                state["left_out"] = [i["product_name"] for i in state["items"] if not self._is_sold(i, catalog)] + [u["names"][0] for u in state["unclear"]]
                state.update(items=[i for i in state["items"] if self._is_sold(i, catalog)], unclear=[])
            out = self._draft_bill(base, who, copy.deepcopy(resume["legacy"]), {**state, "settled": True}, ctx)
        elif resume["kind"] == "khata_patch":
            return self._patched(base, who, "khata", {"customer": picked["customer_name"]})
        if out is not None:
            if out.command_class == CommandClass.FINANCIAL_WRITE and out.status == ExecutionStatus.AWAITING_CONFIRMATION:
                # The choice itself succeeded; the draft it opens still needs its own click.
                out.normalized_intent, out.status, out.arguments = "clarification_resolved", ExecutionStatus.SUCCEEDED, dict(picked)
            return out

        if resume["kind"] == "balance":
            due = ops.khata_account(picked["customer_name"])["balance"]
            text = (
                msg(lk, f"{chosen.label}: ₹{due:g} pending.", f"{chosen.label}: ₹{due:g} बाकी।", f"{chosen.label}: ₹{due:g} baaki.") if due >= 0
                else msg(lk, f"{chosen.label}: ₹{-due:g} paid in advance.", f"{chosen.label}: ₹{-due:g} पहले से जमा।", f"{chosen.label}: ₹{-due:g} pehle se jama.")
            )
        else:
            row = next((p for p in ops.inventory.list_products(include_cost=False) if int(p["id"]) == int(picked["product_id"])), None) or {}
            stock = f"{row['stock']:g} {row.get('unit') or ''}" if row.get("stock") is not None else msg(lk, "not counted", "गिना नहीं", "gina nahi")
            text = f"{picked['product_name']}: {msg(lk, 'stock', 'स्टॉक', 'stock')} {stock}, ₹{float(row.get('unit_price') or 0):g}"
        return AssistantCommand(
            **base, normalized_intent="clarification_resolved", command_class=CommandClass.CLARIFICATION, risk_category=RiskCategory.SAFE_READ_NAV,
            status=ExecutionStatus.SUCCEEDED, selected_action=chosen.stable_id, arguments=picked, allow_ai_fallback=False, message=text,
            legacy_payload={"intent_type": "CONTROL", "sub_intent": "clarification_resolved", "selected": chosen.to_dict()},
        )

    @staticmethod
    def _blank_write(kind: str) -> Dict[str, Any]:
        """The plan for an empty khata entry or bill, to be filled from a choice."""
        if kind == "bill":
            return route_utterance("2 packet bill mein daalo")
        legacy = route_utterance("X ke 1 udhaar likho")
        legacy.update(customer_hint="", amount_hint=None)
        legacy["ui_plan"][-1]["payload"]["note"] = ""
        return legacy

    def _correct_draft(self, base: Base, who: Who, active: Any, change: Dict[str, Any], ctx: Any) -> AssistantCommand:
        """Tell the open form what to change. The form is the only copy that counts; it sends itself back for review."""
        lk, patch = base["language"], dict(change)
        if active.kind == "khata":
            if "line" in patch or (patch.get("op") == "set_quantity" and "item" in patch):
                return self._ask_what(base, localized_error(ErrorCode.NO_ACTIVE_DRAFT, lk))  # that is about a bill, and none is open
            if patch.get("op") == "set_quantity":  # a khata entry has one number: the amount
                was = float(active.data.get("amount") or 0)
                if patch.get("from_quantity") not in (None, was):
                    return self._ask_what(base, msg(
                        lk, f"The amount is ₹{was:g}. What should it be?", f"रकम ₹{was:g} है। कितनी करनी है?", f"Rakam ₹{was:g} hai. Kitni karni hai?"))
                patch = {"amount": patch["quantity"]}
            elif "payment_mode" in patch:
                if active.data.get("entry_type") != "credit" or patch["payment_mode"] not in ("cash", "upi", "bank"):
                    return self._ask_what(base, self._no_mode_on_credit(lk))
                patch = {"payment_mode": patch["payment_mode"]}
            elif patch.get("op") == "set_customer" and ctx is not None:
                name, people, or_new = resolve_party(ctx.shop_ops, patch["customer"])
                if name is None:
                    return self._ask_customer(base, who, patch["customer"], people, or_new, {"kind": "khata_patch"})
                patch = {"customer": name}
            elif patch.get("op") == "replace_party":
                said = {str(active.data.get(k) or "").lower() for k in ("customer", "customer_name", "note")}
                if not any(str(patch["replace_from"]).lower() in v for v in said if v):
                    return self._ask_what(base, msg(  # the form would change nothing, so saying "changed" would be false
                        lk, f'"{patch["replace_from"]}" is not in this entry. Nothing was changed.',
                        f'"{patch["replace_from"]}" इस एंट्री में नहीं है। कुछ नहीं बदला।',
                        f'"{patch["replace_from"]}" is entry mein nahi hai. Kuch nahi badla.'))
            elif patch.get("op") == "remove_item":
                return self._ask_what(base, msg(
                    lk, 'Say "stop" to drop this entry.', 'यह एंट्री छोड़ने के लिए "रुको" बोलें।', 'Yeh entry chhodne ke liye "ruko" bolein.'))
        elif "line" in patch or "item" in patch:
            items = active.data.get("items") or []
            if patch.get("quantity", 1) <= 0:
                return self._ask_what(base, localized_error(ErrorCode.INVALID_QUANTITY, lk))
            at = self._find_line(items, patch, ctx.shop_ops.product_aliases()) if ctx is not None else None
            if at is None and ctx is not None:
                return self._ask_what(base, msg(
                    lk, "Which item on the bill? Nothing was changed.", "बिल में कौन सा माल? अभी कुछ नहीं बदला।", "Bill mein kaunsa maal? Abhi kuch nahi badla."))
            if at is not None:
                patch.update(line=at, item=str(items[at - 1]["product_name"]))
        elif patch.get("op") == "set_quantity":
            if patch["quantity"] <= 0:
                return self._ask_what(base, localized_error(ErrorCode.INVALID_QUANTITY, lk))
            quantities = [float(i.get("quantity") or i.get("qty") or 0) for i in active.data.get("items") or []]
            if "from_quantity" in patch and quantities.count(patch["from_quantity"]) != 1:
                return self._ask_what(base, msg(
                    lk, "Which item's quantity should change? Change it on the bill.", "किस माल की मात्रा बदलनी है? बिल में बदलें।", "Kis maal ki matra badalni hai? Bill mein badlein."))
        return self._patched(base, who, active.kind, patch, active.revision)

    def _patched(self, base: Base, who: Who, kind: str, patch: Dict[str, Any], revision: int = 0) -> AssistantCommand:
        session, role, shop = who
        self.context.renew_review(session, role, shop_id=shop)
        return AssistantCommand(
            **base, normalized_intent="update_draft", command_class=CommandClass.EDIT_DRAFT, risk_category=RiskCategory.DRAFT_OR_UI,
            status=ExecutionStatus.SUCCEEDED, arguments=patch, allow_ai_fallback=False,
            message=msg(base["language"], "Changed. Check it before saving.", "बदल दिया। सेव करने से पहले जाँच लें।", "Badal diya. Save karne se pehle check karein."),
            legacy_payload={
                "intent_type": "CONTROL", "sub_intent": "update_khata_draft" if kind == "khata" else "update_bill_draft",
                "patch": patch, "draft_revision": revision,
            },
        )
