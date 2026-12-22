"""
Exact Integer-Paise & Decimal Money Arithmetic Helpers (Phase 9 A7 / Phase 11 C1).

All money calculations (invoices, GST CGST/SGST splits, khata balances, daybook,
and pricing bounds) convert inputs to integer paise using Decimal ROUND_HALF_UP
to eliminate binary float rounding drift.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, Tuple

PAISE_QUANT = Decimal("1")
RUPEE_QUANT = Decimal("0.01")


def to_decimal(value: float | int | str | Decimal | None) -> Decimal:
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    s = str(value).replace("₹", "").replace(",", "").strip()
    if not s or s.lower() == "nan":
        return Decimal("0")
    try:
        d = Decimal(s)
    except InvalidOperation:
        d = Decimal("Infinity")
    if not d.is_finite():
        raise ValueError("Enter an ordinary number.")
    return d


def to_paise(amount_rupees: float | int | str | Decimal | None) -> int:
    """Convert a rupee amount into integer paise using HALF_UP rounding."""
    d = to_decimal(amount_rupees)
    return int((d * Decimal("100")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))


def to_milli(quantity: float | int | str | Decimal | None) -> int:
    """Convert a quantity into integer thousandths, so 0.1 kg never drifts."""
    return int((to_decimal(quantity) * Decimal("1000")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))


def milli_to_qty(milli: int) -> float:
    return float(Decimal(int(milli)) / Decimal("1000"))


def paise_to_rupees(paise: int) -> float:
    """Convert integer paise cleanly back to 2-decimal rupees."""
    return float((Decimal(int(paise)) / Decimal("100")).quantize(RUPEE_QUANT, rounding=ROUND_HALF_UP))


def paise_to_decimal(paise: int) -> Decimal:
    return (Decimal(int(paise)) / Decimal("100")).quantize(RUPEE_QUANT, rounding=ROUND_HALF_UP)


def compute_invoice_line_paise(
    unit_price_rupees: float | int | str | Decimal,
    quantity: float | int | str | Decimal,
    gst_rate_pct: float | int | str | Decimal,
    discount_pct: float | int | str | Decimal = 0,
    gst_inclusive: bool = False,
) -> Dict[str, int]:
    """
    Compute exact line-item totals in integer paise such that:
    taxable_paise + cgst_paise + sgst_paise == total_paise
    and cgst_paise + sgst_paise == gst_paise.
    """
    up = to_decimal(unit_price_rupees)
    qty = to_decimal(quantity)
    rate = max(Decimal("0"), to_decimal(gst_rate_pct))
    disc = max(Decimal("0"), min(Decimal("100"), to_decimal(discount_pct)))

    gross_dec = up * qty * (Decimal("1") - disc / Decimal("100"))
    if gst_inclusive:
        total_paise = int((gross_dec * Decimal("100")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))
        taxable_dec = gross_dec * Decimal("100") / (Decimal("100") + rate)
        taxable_paise = int((taxable_dec * Decimal("100")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))
        gst_paise = total_paise - taxable_paise
    else:
        taxable_paise = int((gross_dec * Decimal("100")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP))
        gst_paise = int(
            (Decimal(taxable_paise) * rate / Decimal("100")).quantize(PAISE_QUANT, rounding=ROUND_HALF_UP)
        )
        total_paise = taxable_paise + gst_paise

    cgst_paise = gst_paise // 2
    sgst_paise = gst_paise - cgst_paise  # preserves exact cgst + sgst == gst_paise
    return {
        "taxable_paise": taxable_paise,
        "cgst_paise": cgst_paise,
        "sgst_paise": sgst_paise,
        "gst_paise": gst_paise,
        "total_paise": total_paise,
    }


def split_gross_gst_paise(gross_paise: int, gst_paise: int) -> Tuple[int, int, int, int]:
    """Return (taxable_paise, cgst_paise, sgst_paise, gross_paise) with exact sum invariant."""
    cgst_paise = gst_paise // 2
    sgst_paise = gst_paise - cgst_paise
    taxable_paise = gross_paise - gst_paise
    return taxable_paise, cgst_paise, sgst_paise, gross_paise
