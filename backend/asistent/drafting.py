"""Khata and bill drafts prepared from a sentence, the one question asked when something is unclear, and corrections.

Nothing in this file saves. A draft goes to the open form, and only a click or Enter there can save it.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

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
from asistent.entity_resolution import customer_candidates, product_candidates, resolve_party
from bi_engine.bill_draft import fill_line, match_products
from bi_engine.intent_router import route_utterance

Base = Dict[str, Any]  # request_id, operation_id, input_source, language, context_version
Who = Tuple[str, str, str]  # session, role, shop


def msg(lang: LangCode, en: str, hi: str, hinglish: str) -> str:
    return en if lang == "en" else hi if lang == "hi" else hinglish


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

    def _ask_which(
        self, base: Base, who: Who, kind: str, prompt: str, cands: List[ClarificationCandidate], resume: Dict[str, Any], original: str,
    ) -> AssistantCommand:
        session, role, shop = who
        self.context.set_clarification(session, role, f"{kind}_ambiguity", prompt, cands, original_text=original, shop_id=shop, resume=resume)
        cmd = self._ask_what(base, prompt, f"clarify_{kind}")
        cmd.clarification_options = cands
        cmd.error_code = {"customer": ErrorCode.CUSTOMER_AMBIGUOUS, "product": ErrorCode.PRODUCT_NOT_FOUND}.get(kind)
        return cmd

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
        return self._ask_which(base, who, "customer", prompt, cands, resume, said)

    def _ask_quantity(self, base: Base, name: str, ops: Any) -> AssistantCommand:
        rows = ops.inventory.list_products(include_cost=False)
        unit = next((p["unit"] for p in rows if p["product_name"] == name), "") or "pcs"
        return self._ask_what(base, msg(
            base["language"],
            f'How many {unit} of {name}? For example: "add 2 {name} to the bill". Nothing was added.',
            f'{name} कितने {unit}? जैसे: "2 {name} जोड़ो"। अभी कुछ नहीं जोड़ा।',
            f'{name} kitne {unit}? Jaise: "2 {name} jodo". Abhi kuch nahi joda.',
        ), "clarify_quantity")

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
        rs = f"₹{amount:g}" if amount else "₹ __"
        step["label"] = f"{name or 'Customer'}: {rs} {'received' if entry == 'credit' else 'on credit'}"
        step["hinglish_label"] = f"{name or 'Customer'} ka {rs} {'jama' if entry == 'credit' else 'udhaar'}"
        legacy["amount_hint"] = amount or None
        if not amount:
            legacy["message"] = msg(lk, "Enter the amount and check the name.", "रकम लिखें और नाम जाँचें।", "Rakam likhein aur naam check karein.")
        elif not name:
            legacy["message"] = msg(lk, "Enter the customer's name.", "ग्राहक का नाम लिखें।", "Grahak ka naam likhein.")
        return self._wrap(base, who, legacy)

    def _draft_bill(self, base: Base, who: Who, legacy: Dict[str, Any], state: Dict[str, Any], ctx: Any) -> AssistantCommand:
        """Everything the bill needs is known, or the first unclear item becomes one question."""
        lk, ops = base["language"], ctx.shop_ops
        if state["unclear"]:
            ask, rest = state["unclear"][0], state["unclear"][1:]
            if ask["why"] == "quantity":
                return self._ask_quantity(base, ask["names"][0], ops)
            by_name = {p["product_name"]: p for p in ops.inventory.list_products(include_cost=False)}
            products = [by_name[n] for n in ask["names"] if n in by_name]
            if products:
                said = ask["said"]
                prompt = (
                    msg(lk, f'Did you mean this for "{said}"?', f'"{said}" से यह मतलब था?', f'"{said}" se yeh matlab tha?') if len(products) == 1
                    else msg(lk, f'Which "{said}"?', f'कौन सा "{said}"?', f'Kaun sa "{said}"?')
                )
                resume = {"kind": "bill", "legacy": legacy, "state": {**state, "unclear": rest}, "want": ask["want"], "at": ask["at"]}
                return self._ask_which(base, who, "product", prompt, product_candidates(products), resume, said)

        payload = legacy["ui_plan"][-1]["payload"]
        payload["items"] = state["items"]
        if state.get("payment_mode"):
            payload["payment_mode"] = state["payment_mode"]
        notes = []
        customer = str(state.get("customer") or "")
        if customer and customer.lower() not in ops.ANONYMOUS_CUSTOMERS:
            name, _people, _new = resolve_party(ops, customer)
            payload["customer_name"] = name or ""
            if name is None:
                notes.append(msg(
                    lk, f'More than one khata could be "{customer}". Choose the name on the bill.',
                    f'"{customer}" एक से ज़्यादा हो सकते हैं। बिल में नाम चुनें।', f'"{customer}" ek se zyada ho sakte hain. Bill mein naam chunein.'))
        unpriced = ", ".join(i["product_name"] for i in state["items"] if not i["unit_price"])
        if unpriced:
            notes.append(msg(
                lk, f"No price in your product list: {unpriced}. Enter it or pick the right item.",
                f"आपके माल में रेट नहीं है: {unpriced}। रेट भरें या सही माल चुनें।",
                f"Aapke maal mein rate nahi hai: {unpriced}. Rate bharein ya sahi maal chunein."))
        if notes:
            legacy["message"] = " ".join(notes)
        shown = ", ".join(f"{i['quantity']:g} x {i['product_name']}" for i in state["items"][:3]) + ("…" if len(state["items"]) > 3 else "")
        legacy["ui_plan"][-1].update(label=f"Bill: {shown}", hinglish_label=f"Bill: {shown}")
        return self._wrap(base, who, legacy)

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
            state = copy.deepcopy(resume["state"])
            meta = ops._load_product_catalog_map().get(picked["product_name"])
            line = fill_line(picked["product_name"], meta, resume["want"]) if meta else None
            if line is None:
                return self._ask_quantity(base, picked["product_name"], ops)
            state["items"].insert(resume["at"], line)
            for later in state["unclear"]:
                later["at"] += 1
            out = self._draft_bill(base, who, copy.deepcopy(resume["legacy"]), state, ctx)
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
