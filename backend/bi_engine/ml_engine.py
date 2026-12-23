"""
Local ML & Decision Engine for Dukaan Sarthi.
Runs 100% offline on CPU using numpy/pandas over DuckDB tables:
  1. Monthly & Seasonal Demand Forecasting (1-2 year history)
  2. Dynamic Stockout Risk & Smart Reorder Prediction
  3. Proactive Alerts (empty/low stock, reorder, overdue payments, margin anomalies)
  4. Supply-Demand Dynamic Pricing Suggestions (increase / decrease / hold)
  5. ABC-XYZ Inventory Segmentation & Market Basket Pairs
"""

import logging
import math
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
import pandas as pd

from bi_engine.ingestion import RESERVED_TABLES, DataIngestionSkill, normalize_records, sanitize_identifier

logger = logging.getLogger(__name__)

MONTH_NAMES = {
    "january": 1, "jan": 1, "जनवरी": 1,
    "february": 2, "feb": 2, "फरवरी": 2,
    "march": 3, "mar": 3, "मार्च": 3,
    "april": 4, "apr": 4, "अप्रैल": 4,
    "may": 5, "मई": 5,
    "june": 6, "jun": 6, "जून": 6,
    "july": 7, "jul": 7, "जुलाई": 7,
    "august": 8, "aug": 8, "अगस्त": 8,
    "september": 9, "sep": 9, "sept": 9, "सितंबर": 9,
    "october": 10, "oct": 10, "अक्टूबर": 10,
    "november": 11, "nov": 11, "नवंबर": 11,
    "december": 12, "dec": 12, "दिसंबर": 12,
}

MONTH_LABELS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _find_col(columns: List[str], hints: List[str]) -> Optional[str]:
    for h in hints:
        for c in columns:
            if h in c.lower():
                return c
    return None


class LocalMLEngine:
    """Offline ML analytics engine operating directly on DuckDB tables."""

    def __init__(self, ingestion: DataIngestionSkill):
        self.ingestion = ingestion
        self.own_stock: Optional[Callable[[], List[Dict[str, Any]]]] = None  # stock_status items; set by the app

    def _own_advice(self, table_name: str) -> Optional[Dict[str, Dict[str, Any]]]:
        """For the shop's own books, the Inventory page's advice by product name. None for an imported file."""
        if self.own_stock is None or table_name not in RESERVED_TABLES:
            return None
        return {str(i["product_name"]): i for i in self.own_stock()}

    def _load_df(self, table_name: str) -> Tuple[pd.DataFrame, Dict[str, Optional[str]]]:
        safe = sanitize_identifier(table_name)
        conn = getattr(self.ingestion, "conn", None)
        if conn is not None:
            df = conn.execute(f'SELECT * FROM "{safe}"').fetchdf()
        else:
            rows = self.ingestion.execute_query(f'SELECT * FROM "{safe}"')
            df = pd.DataFrame(rows) if rows else pd.DataFrame()
        if df.empty:
            return pd.DataFrame(), {}
        cols = list(df.columns)
        mapping = {
            "date": _find_col(cols, ["date", "bill_date", "order_date", "created_at"]),
            "invoice": _find_col(cols, ["invoice_no", "invoice", "bill_no", "vch_no"]),
            "product": _find_col(cols, ["product_name", "product", "item_name", "item", "particulars", "sku"]),
            "category": _find_col(cols, ["category", "group", "dept"]),
            "customer": _find_col(cols, ["customer_name", "customer", "party", "customer_type"]),
            "qty": _find_col(cols, ["quantity", "qty", "units_sold", "units"]),
            "price": _find_col(cols, ["unit_price", "selling_price", "price", "rate", "mrp"]),
            "amount": _find_col(cols, ["total_amount", "net_amount", "sales_amount", "amount", "sales", "revenue", "credit", "total"]),
            "margin": _find_col(cols, ["margin_pct", "margin", "profit_pct"]),
            "profit": _find_col(cols, ["profit_amount", "profit"]),
            "stock": _find_col(cols, ["current_stock", "stock", "qty_in_hand", "inventory"]),
            "reorder": _find_col(cols, ["reorder_level", "reorder", "min_stock"]),
            "payment_status": _find_col(cols, ["payment_status", "pay_status", "status"]),
            "due_days": _find_col(cols, ["due_days", "overdue_days", "days_due", "pending_days"]),
            "due_amount": _find_col(cols, ["due_amount", "pending_amount", "balance_due", "outstanding"]),
        }
        if mapping["date"]:
            df[mapping["date"]] = pd.to_datetime(df[mapping["date"]], errors="coerce")
        for k in ("qty", "price", "amount", "margin", "profit", "stock", "reorder", "due_days", "due_amount"):
            c = mapping[k]
            if c:
                df[c] = pd.to_numeric(df[c], errors="coerce")
        return df, mapping

    # ------------------------------------------------------------------
    # 1. Monthly & Seasonal Demand Forecasting (1-2 year history)
    # ------------------------------------------------------------------
    def parse_target_month(self, text: str, reference_date: Optional[datetime] = None) -> int:
        ref = reference_date or datetime.now()
        t = text.lower()
        for name, m_num in MONTH_NAMES.items():
            if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", t) or name in t:
                return m_num
        if any(k in t for k in ("next month", "agle mahine", "अगले महीने", "coming month")):
            return (ref.month % 12) + 1
        return (ref.month % 12) + 1

    def _load_lead_times(self) -> Tuple[int, Dict[str, int]]:
        import json
        from pathlib import Path
        lt_path = Path(__file__).resolve().parent.parent / "config" / "lead_times.json"
        default_days = 3
        per_prod: Dict[str, int] = {}
        if lt_path.exists():
            try:
                raw = json.loads(lt_path.read_text(encoding="utf-8"))
                default_days = int(raw.get("_default_lead_time_days", 3))
                for k, v in raw.items():
                    if not k.startswith("_"):
                        per_prod[str(k)] = max(1, int(v))
            except Exception:
                pass
        return default_days, per_prod

    @staticmethod
    def _predict_from_history(hist_series: pd.Series, target_month: int, method: str) -> float:
        """Predict next month units using strictly historical series (< target period) with zero leakage."""
        if hist_series.empty:
            return 0.0
        vals = hist_series.values.astype(float)
        if method == "croston_sba":
            alpha = 0.25
            pos_vals = [(i, float(v)) for i, v in enumerate(vals) if v > 0]
            if not pos_vals:
                return 0.0
            z = pos_vals[0][1]
            p = max(1.0, float(pos_vals[0][0] + 1))
            last_idx = pos_vals[0][0]
            for idx, v in pos_vals[1:]:
                interval = float(idx - last_idx)
                z = alpha * v + (1.0 - alpha) * z
                p = alpha * interval + (1.0 - alpha) * p
                last_idx = idx
            return max(0.0, (1.0 - alpha / 2.0) * (z / max(1.0, p)))
        ma3 = float(np.mean(vals[-3:]))
        same_m = [float(v) for p, v in hist_series.items() if getattr(p, "month", None) == target_month]
        seas = float(np.mean(same_m)) if same_m else float(np.mean(vals))
        if method == "seasonal_naive":
            return max(0.0, seas)
        if method == "moving_avg_3m":
            return max(0.0, ma3)
        # blended_seasonal
        slope = float(np.polyfit(np.arange(len(vals), dtype=float), vals, 1)[0]) if len(vals) >= 3 else 0.0
        if same_m:
            return max(0.0, 0.60 * seas + 0.40 * ma3 + 0.5 * slope)
        return max(0.0, ma3 + 0.5 * slope)

    def backtest_forecast(self, table_name: str, holdout_months: int = 3, folds: int = 3) -> Dict[str, Any]:
        """
        Nested rolling-origin backtest with zero future leakage (Phase 9 A4).
        Evaluates candidate methods (seasonal_naive, moving_avg_3m, blended_seasonal, croston_sba)
        plus nested `auto_select`, computes WAPE, bias, ABC tier WAPE, method wins, and
        empirical 80% prediction interval coverage.
        """
        df, m = self._load_df(table_name)
        if df.empty or not m["product"] or not m["date"]:
            return {"methods": {}, "per_product": {}, "summary": "Insufficient data for backtest."}

        df = df.dropna(subset=[m["date"], m["product"]]).copy()
        df["_ym"] = df[m["date"]].dt.to_period("M")
        all_months = sorted(df["_ym"].unique())
        if len(all_months) <= holdout_months:
            return {"methods": {}, "per_product": {}, "summary": "Need more months than holdout_months for backtest."}

        qty_col = m["qty"]
        base_methods = ("seasonal_naive", "moving_avg_3m", "blended_seasonal", "croston_sba")
        all_methods = base_methods + ("auto_select",)

        # Build full monthly matrix (zeros for zero-sale months)
        product_series: Dict[str, pd.Series] = {}
        period_idx = pd.PeriodIndex(all_months, freq="M")
        for prod, grp in df.groupby(m["product"]):
            raw_series = grp.groupby("_ym")[qty_col].sum() if qty_col else grp.groupby("_ym").size()
            product_series[str(prod)] = pd.Series(
                [float(raw_series.get(ym, 0.0)) for ym in all_months],
                index=period_idx,
            )

        # Construct at least 3 rolling-origin folds when data permits, else walk-forward single-month folds
        n_m = len(all_months)
        fold_windows: List[List[Any]] = []
        if n_m >= 12 and folds >= 3:
            # 3 rolling origins across the last 6 months (2 months per fold)
            span = min(6, n_m - 6)
            step = max(1, span // folds)
            for f_idx in range(folds):
                start = n_m - span + f_idx * step
                end = start + step if f_idx < folds - 1 else n_m
                fold_windows.append(all_months[start:end])
        else:
            eval_slice = all_months[-holdout_months:]
            fold_windows = [[em] for em in eval_slice]

        eval_months = [em for fw in fold_windows for em in fw]
        agg_abs_err = {meth: 0.0 for meth in all_methods}
        agg_signed_err = {meth: 0.0 for meth in all_methods}  # pred - actual
        agg_actual = 0.0

        tier_stats: Dict[str, Dict[str, Dict[str, float]]] = {
            tier: {meth: {"abs_err": 0.0, "signed_err": 0.0, "actual": 0.0} for meth in all_methods}
            for tier in ("A", "B", "C")
        }
        calib_hits = 0
        calib_total = 0
        prior_scores_by_tier: Dict[str, List[float]] = {"A": [], "B": [], "C": []}
        calib_levels = (0.50, 0.80, 0.90)
        cov_hits = {
            lvl: {"all": 0, "A": 0, "B": 0, "C": 0}
            for lvl in calib_levels
        }
        cov_total = {
            lvl: {"all": 0, "A": 0, "B": 0, "C": 0}
            for lvl in calib_levels
        }
        prior_err_sn = 0.0
        prior_err_auto = 0.0
        method_win_counts = {meth: 0 for meth in base_methods}
        fold_summaries: List[Dict[str, Any]] = []

        def _conformal_q(pool: List[float], level: float, fallback: float) -> float:
            if not pool:
                return fallback
            s = sorted(pool)
            idx = min(len(s) - 1, max(0, math.ceil((len(s) + 1) * level) - 1))
            return float(s[idx])

        for f_idx, fw in enumerate(fold_windows):
            cutoff = fw[0]
            # Snapshot frozen conformal quantiles BEFORE processing fold f_idx (strict zero leakage)
            pooled_all = prior_scores_by_tier["A"] + prior_scores_by_tier["B"] + prior_scores_by_tier["C"]
            frozen_q: Dict[str, Dict[float, float]] = {}
            for tr in ("A", "B", "C"):
                src_pool = prior_scores_by_tier[tr] if len(prior_scores_by_tier[tr]) >= 5 else pooled_all
                q50 = _conformal_q(src_pool, 0.50, 0.20)
                q80 = max(q50, _conformal_q(src_pool, 0.80, 0.45))
                q90 = max(q80, _conformal_q(src_pool, 0.90, 0.65))
                frozen_q[tr] = {0.50: q50, 0.80: q80, 0.90: q90}
            use_sn_for_calib = f_idx >= 1 and prior_err_sn <= prior_err_auto
            new_scores_this_fold: Dict[str, List[float]] = {"A": [], "B": [], "C": []}
            new_sn_err = 0.0
            new_auto_err = 0.0

            # ABC tiers computed strictly before cutoff (no leakage)
            train_vols = {p: float(s[s.index < cutoff].sum()) for p, s in product_series.items()}
            tot_vol = max(1e-9, sum(train_vols.values()))
            cum = 0.0
            prod_tiers: Dict[str, str] = {}
            for p, v in sorted(train_vols.items(), key=lambda x: x[1], reverse=True):
                share = cum / tot_vol
                prod_tiers[p] = "A" if share < 0.80 else ("B" if share < 0.95 else "C")
                cum += v

            # Inner validation window strictly < cutoff for nested auto_select & residual quantiles
            train_months = [pm for pm in all_months if pm < cutoff]
            inner_val = train_months[-min(3, max(1, len(train_months) // 3)):] if len(train_months) >= 3 else []

            fold_err = {meth: 0.0 for meth in all_methods}
            fold_act = 0.0

            for prod, full_series in product_series.items():
                tier = prod_tiers.get(prod, "C")
                # Nested method choice using only months < cutoff
                if inner_val:
                    inner_err = {meth: 0.0 for meth in base_methods}
                    inner_resids: Dict[str, List[float]] = {meth: [] for meth in base_methods}
                    for iv in inner_val:
                        ihist = full_series[full_series.index < iv]
                        iact = float(full_series.loc[iv])
                        for meth in base_methods:
                            ipred = self._predict_from_history(ihist, iv.month, meth)
                            inner_err[meth] += abs(iact - ipred)
                            inner_resids[meth].append(iact - ipred)
                    chosen_auto = min(base_methods, key=lambda mname: inner_err[mname])
                    resids_arr = np.array(inner_resids[chosen_auto], dtype=float)
                    iq10 = float(np.percentile(resids_arr, 10)) if len(resids_arr) else 0.0
                    iq90 = float(np.percentile(resids_arr, 90)) if len(resids_arr) else 0.0
                else:
                    chosen_auto = "seasonal_naive"
                    iq10, iq90 = 0.0, 0.0

                for em in fw:
                    hist = full_series[full_series.index < em]
                    actual = float(full_series.loc[em])
                    agg_actual += abs(actual)
                    fold_act += abs(actual)
                    for meth in base_methods:
                        pred = self._predict_from_history(hist, em.month, meth)
                        err = abs(actual - pred)
                        serr = pred - actual
                        agg_abs_err[meth] += err
                        agg_signed_err[meth] += serr
                        fold_err[meth] += err
                        tier_stats[tier][meth]["abs_err"] += err
                        tier_stats[tier][meth]["signed_err"] += serr
                        tier_stats[tier][meth]["actual"] += abs(actual)

                    # auto_select prediction using chosen_auto (chosen strictly before fold cutoff)
                    apred = self._predict_from_history(hist, em.month, chosen_auto)
                    aerr = abs(actual - apred)
                    aserr = apred - actual
                    agg_abs_err["auto_select"] += aerr
                    agg_signed_err["auto_select"] += aserr
                    fold_err["auto_select"] += aerr
                    tier_stats[tier]["auto_select"]["abs_err"] += aerr
                    tier_stats[tier]["auto_select"]["signed_err"] += aserr
                    tier_stats[tier]["auto_select"]["actual"] += abs(actual)

                    sn_pred = self._predict_from_history(hist, em.month, "seasonal_naive")
                    new_sn_err += abs(actual - sn_pred)
                    new_auto_err += aerr

                    cpred = max(0.0, sn_pred if use_sn_for_calib else apred)
                    norm_score = abs(actual - cpred) / max(1.0, abs(cpred))
                    new_scores_this_fold[tier].append(norm_score)

                    # Measure coverage strictly on later folds (f_idx >= 1) not used in calibration pool
                    if f_idx >= 1 and pooled_all:
                        scale = max(1.0, abs(cpred))
                        for lvl in calib_levels:
                            margin = frozen_q[tier][lvl] * scale
                            lo = max(0.0, cpred - margin)
                            hi = cpred + margin
                            cov_total[lvl]["all"] += 1
                            cov_total[lvl][tier] += 1
                            if lo <= actual <= hi:
                                cov_hits[lvl]["all"] += 1
                                cov_hits[lvl][tier] += 1

            # Update prior calibration pools strictly AFTER fold f_idx ends
            prior_err_sn += new_sn_err
            prior_err_auto += new_auto_err
            for tr in ("A", "B", "C"):
                prior_scores_by_tier[tr].extend(new_scores_this_fold[tr])

            fold_summaries.append({
                "fold": f_idx + 1,
                "months": [str(x) for x in fw],
                "wapes": {meth: round(fold_err[meth] / max(1e-9, fold_act) * 100.0, 2) for meth in all_methods},
            })

        # Compute per_product stats on final holdout_months for compatibility + residuals + winner counts
        final_eval = all_months[-holdout_months:]
        per_product: Dict[str, Dict[str, Any]] = {}
        for prod, full_series in product_series.items():
            prod_errs = {meth: [] for meth in base_methods}
            prod_resids = {meth: [] for meth in base_methods}
            prod_actuals = []
            for em in final_eval:
                hist = full_series[full_series.index < em]
                actual = float(full_series.loc[em])
                prod_actuals.append(actual)
                for meth in base_methods:
                    pred = self._predict_from_history(hist, em.month, meth)
                    prod_errs[meth].append(abs(actual - pred))
                    prod_resids[meth].append(actual - pred)
            denom = max(1e-9, sum(abs(a) for a in prod_actuals))
            prod_wapes = {meth: round(sum(prod_errs[meth]) / denom * 100.0, 2) for meth in base_methods}
            best_meth = min(base_methods, key=lambda mname: prod_wapes[mname])
            method_win_counts[best_meth] += 1
            resids = np.array(prod_resids[best_meth], dtype=float)
            q10 = float(np.percentile(resids, 10)) if len(resids) > 0 else 0.0
            q90 = float(np.percentile(resids, 90)) if len(resids) > 0 else 0.0
            per_product[prod] = {
                "best_method": best_meth,
                "tier": prod_tiers.get(prod, "C"),
                "wapes": prod_wapes,
                "best_wape_pct": prod_wapes[best_meth],
                "resid_q10": round(q10, 1),
                "resid_q90": round(q90, 1),
            }

        method_summary = {
            meth: {
                "wape_pct": round(agg_abs_err[meth] / max(1e-9, agg_actual) * 100.0, 2),
                "bias_pct": round(agg_signed_err[meth] / max(1e-9, agg_actual) * 100.0, 2),
                "total_abs_error": round(agg_abs_err[meth], 1),
            }
            for meth in all_methods
        }
        abc_wape = {
            tier: {
                meth: {
                    "wape_pct": round(tier_stats[tier][meth]["abs_err"] / max(1e-9, tier_stats[tier][meth]["actual"]) * 100.0, 2),
                    "bias_pct": round(tier_stats[tier][meth]["signed_err"] / max(1e-9, tier_stats[tier][meth]["actual"]) * 100.0, 2),
                }
                for meth in all_methods
            }
            for tier in ("A", "B", "C")
        }
        best_single = min(base_methods, key=lambda mname: method_summary[mname]["wape_pct"])
        auto_beats_seasonal = method_summary["auto_select"]["wape_pct"] < method_summary["seasonal_naive"]["wape_pct"]
        default_method = "auto_select" if auto_beats_seasonal else "seasonal_naive"

        # Multi-level empirical coverage reported strictly on unseen later folds
        calib_total = cov_total[0.80]["all"]
        calib_hits = cov_hits[0.80]["all"]
        interval_cov_pct = round(calib_hits / max(1, calib_total) * 100.0, 1) if calib_total else None
        calibration_by_level: Dict[str, Any] = {}
        for lvl in calib_levels:
            key = str(int(lvl * 100))
            tot_all = cov_total[lvl]["all"]
            cov_all = round(cov_hits[lvl]["all"] / tot_all * 100.0, 1) if tot_all else None
            calibration_by_level[key] = {
                "nominal_pct": round(lvl * 100.0, 1),
                "overall_pct": cov_all,
                "samples": tot_all,
                "within_10pt": (cov_all is not None and abs(cov_all - lvl * 100.0) <= 10.0),
                "by_tier": {
                    tr: round(cov_hits[lvl][tr] / cov_total[lvl][tr] * 100.0, 1) if cov_total[lvl][tr] else None
                    for tr in ("A", "B", "C")
                },
            }

        pooled_final = prior_scores_by_tier["A"] + prior_scores_by_tier["B"] + prior_scores_by_tier["C"]
        final_quantiles: Dict[str, Dict[str, float]] = {}
        for tr in ("A", "B", "C"):
            pool = prior_scores_by_tier[tr] if len(prior_scores_by_tier[tr]) >= 5 else pooled_final
            q50 = _conformal_q(pool, 0.50, 0.20)
            q80 = max(q50, _conformal_q(pool, 0.80, 0.45))
            q90 = max(q80, _conformal_q(pool, 0.90, 0.65))
            final_quantiles[tr] = {"50": round(q50, 4), "80": round(q80, 4), "90": round(q90, 4)}

        all_levels_ok = bool(calibration_by_level) and all(v["within_10pt"] for v in calibration_by_level.values())
        range_label = "calibrated range (within 10pt at 50/80/90)" if all_levels_ok else "approximate range (not a guarantee)"

        return {
            "holdout_months": [str(x) for x in eval_months],
            "folds_count": len(fold_windows),
            "fold_summaries": fold_summaries,
            "methods": method_summary,
            "abc_tier_metrics": abc_wape,
            "method_win_counts": method_win_counts,
            "best_overall_method": best_single,
            "auto_beats_seasonal_naive": auto_beats_seasonal,
            "default_forecast_method": default_method,
            "interval_80_calibration_pct": interval_cov_pct,
            "calibration_samples": calib_total,
            "calibration_by_level": calibration_by_level,
            "calibrated_quantiles_by_tier": final_quantiles,
            "range_label": range_label,
            "per_product": per_product,
            "summary": (
                f"Rolling {len(fold_windows)}-fold backtest: best single method = {best_single} "
                f"(WAPE {method_summary[best_single]['wape_pct']}%, bias {method_summary[best_single]['bias_pct']}%), "
                f"auto_select WAPE = {method_summary['auto_select']['wape_pct']}% -> default = {default_method}. "
                f"80% range coverage = {interval_cov_pct}% ({range_label})."
            ),
        }

    def forecast_monthly_demand(
        self,
        table_name: str,
        target_month: Optional[int] = None,
        top_n: int = 10,
    ) -> Dict[str, Any]:
        df, m = self._load_df(table_name)
        if df.empty or not m["product"] or not m["date"]:
            return {"target_month": target_month or 1, "target_month_name": "", "predictions": [], "summary": "Dataset needs product and date columns for monthly forecasting."}

        df = df.dropna(subset=[m["date"], m["product"]]).copy()
        if df.empty:
            return {"target_month": target_month or 1, "target_month_name": "", "predictions": [], "summary": "No dated rows available."}

        max_dt = df[m["date"]].max()
        tgt_month = target_month or ((max_dt.month % 12) + 1)
        qty_col = m["qty"]
        amt_col = m["amount"] or m["price"]
        stock_col = m["stock"]
        own = self._own_advice(table_name)

        df["_ym"] = df[m["date"]].dt.to_period("M")
        df["_month_num"] = df[m["date"]].dt.month

        all_months = sorted(df["_ym"].unique())
        recent_months = all_months[-3:]
        month_count = len(all_months)
        bt = self.backtest_forecast(table_name, holdout_months=min(3, max(1, month_count // 4))) if month_count >= 6 else {"per_product": {}}
        default_lt, lead_times = self._load_lead_times()

        predictions: List[Dict[str, Any]] = []
        for prod, grp in df.groupby(m["product"]):
            monthly_qty = grp.groupby("_ym")[qty_col].sum() if qty_col else grp.groupby("_ym").size()
            monthly_amt = grp.groupby("_ym")[amt_col].sum() if amt_col else monthly_qty
            avg_unit_price = float(grp[m["price"]].dropna().mean()) if (m["price"] and grp[m["price"]].dropna().size > 0) else (
                float(monthly_amt.sum() / max(1.0, monthly_qty.sum()))
            )
            cur_stock = int(grp[stock_col].dropna().iloc[-1]) if (stock_col and grp[stock_col].dropna().size > 0) else 0

            # Same-month-last-year seasonal average
            same_month_rows = grp[grp["_month_num"] == tgt_month]
            if not same_month_rows.empty:
                same_ym_qty = same_month_rows.groupby("_ym")[qty_col].sum() if qty_col else same_month_rows.groupby("_ym").size()
                seasonal_qty = float(same_ym_qty.mean())
                has_seasonality = True
            else:
                seasonal_qty = float(monthly_qty.mean())
                has_seasonality = False

            recent_qty_vals = [float(monthly_qty.get(ym, 0.0)) for ym in recent_months]
            recent_qty = float(np.mean(recent_qty_vals)) if recent_qty_vals else seasonal_qty

            bt_prod = bt.get("per_product", {}).get(str(prod), {})
            low_conf = month_count < 12
            default_meth = bt.get("default_forecast_method", "seasonal_naive")
            if low_conf:
                best_meth = "moving_avg_3m" if not has_seasonality else "seasonal_naive"
            elif default_meth == "seasonal_naive":
                best_meth = "seasonal_naive"
            else:
                best_meth = bt_prod.get("best_method", "seasonal_naive")
            full_hist = pd.Series(
                [float(monthly_qty.get(ym, 0.0)) for ym in all_months],
                index=pd.PeriodIndex(all_months, freq="M"),
            )
            pred_qty = max(1.0, self._predict_from_history(full_hist, tgt_month, best_meth))
            pred_amt = max(1.0, pred_qty * avg_unit_price)

            scale = max(1.0, pred_qty)
            tier_name = str(bt_prod.get("tier", "C"))
            tier_qs = bt.get("calibrated_quantiles_by_tier", {}).get(tier_name)
            range_label = str(bt.get("range_label", "approximate range (not a guarantee)"))
            if tier_qs:
                q50 = float(tier_qs.get("50", 0.20))
                q80 = max(q50, float(tier_qs.get("80", 0.45)))
                q90 = max(q80, float(tier_qs.get("90", 0.65)))
            else:
                q50, q80, q90 = 0.20, 0.45, 0.65

            def _bounds(q_val: float) -> Tuple[float, float]:
                lo = max(0.0, round(pred_qty - q_val * scale, 1))
                hi = max(round(pred_qty, 1), round(pred_qty + q_val * scale, 1))
                return lo, hi

            r50_lo, r50_hi = _bounds(q50)
            pred_low, pred_high = _bounds(q80)
            r90_lo, r90_hi = _bounds(q90)

            if bt_prod:
                wape_pct = float(bt_prod.get("wapes", {}).get(best_meth, bt_prod.get("best_wape_pct", 25.0)))
                confidence = max(0.45, min(0.95, 1.0 - wape_pct / 150.0))
            else:
                wape_pct = None
                confidence = 0.75 if has_seasonality else 0.60
            if low_conf:
                confidence = min(confidence, 0.55)

            lt_days = lead_times.get(str(prod), default_lt)
            daily_demand = pred_qty / 30.0
            lead_demand = daily_demand * lt_days
            safety_stock = max(1.0, 0.5 * lead_demand)
            reorder_qty = max(0, int(math.ceil(lead_demand + safety_stock - cur_stock)))
            why_order = f"Lead time {lt_days}d + safety stock {safety_stock:.1f} vs stock {cur_stock} -> reorder +{reorder_qty}."
            if own is not None:
                shelf = own.get(str(prod), {})
                reorder_qty = shelf.get("suggested_order_qty", 0)
                why_order = f"Stock {shelf.get('stock') or 0:g} now -> order {reorder_qty:g}, as on the Inventory page."

            pred_u = round(pred_qty, 1)
            seas_u = round(seasonal_qty, 1)
            rec_u = round(recent_qty, 1)
            conf_pct = round(confidence * 100, 1)
            conf_tag = f"low confidence (<12M history), {range_label}" if low_conf else range_label
            kyun = (
                f"Method '{best_meth}'"
                + (f" (backtest WAPE {wape_pct}%)" if wape_pct is not None else "")
                + f" [{conf_tag}]: seasonal avg {seas_u}, recent 3M avg {rec_u} -> {pred_u} units (range {pred_low} to {pred_high}). "
                + why_order
            )
            predictions.append({
                "product_name": str(prod),
                "predicted_units": pred_u,
                "pred_low": pred_low,
                "pred_high": pred_high,
                "range_50": [r50_lo, r50_hi],
                "range_80": [pred_low, pred_high],
                "range_90": [r90_lo, r90_hi],
                "range_label": range_label,
                "forecast_range": f"{pred_low:.0f} to {pred_high:.0f} units ({range_label})",
                "predicted_sales": round(pred_amt, 2),
                "seasonal_avg_units": seas_u,
                "recent_3m_avg_units": rec_u,
                "best_method": best_meth,
                "wape_pct": wape_pct,
                "confidence_pct": conf_pct,
                "low_confidence": low_conf,
                "confidence_tag": conf_tag,
                "lead_time_days": lt_days,
                "safety_stock": round(safety_stock, 1),
                "recommended_reorder_qty": reorder_qty,
                "used_prior_year_seasonality": has_seasonality,
                "kyun": kyun,
            })

        predictions.sort(key=lambda r: (r["predicted_sales"], r["predicted_units"]), reverse=True)
        top_preds = predictions[:top_n]
        month_label = MONTH_LABELS[tgt_month]
        winner = top_preds[0] if top_preds else None
        low_conf_flag = month_count < 12
        summary = (
            f"Predicted #1 for {month_label}: {winner['product_name']} "
            f"(~{winner['predicted_units']:.0f} units, ~₹{winner['predicted_sales']:,.2f}, "
            f"{winner['confidence_pct']}% confidence{' [Low confidence <12M history]' if low_conf_flag else ''} across {month_count} months of data)"
            if winner else "No predictions generated."
        )
        return {
            "target_month": tgt_month,
            "target_month_name": month_label,
            "months_analyzed": month_count,
            "low_confidence": low_conf_flag,
            "default_forecast_method": bt.get("default_forecast_method", "seasonal_naive"),
            "predictions": normalize_records(top_preds),
            "summary": summary,
        }

    # ------------------------------------------------------------------
    # 2. Proactive Smart Alerts (Stock, Reorder, Overdue Payments, Margin)
    # ------------------------------------------------------------------
    def compute_alerts_and_reorder(self, table_name: str) -> Dict[str, Any]:
        df, m = self._load_df(table_name)
        if df.empty:
            return {"alerts": [], "reorder_suggestions": [], "overdue_payments": [], "counts": {"critical": 0, "high": 0, "medium": 0}}

        alerts: List[Dict[str, Any]] = []
        reorder_suggestions: List[Dict[str, Any]] = []
        overdue_payments: List[Dict[str, Any]] = []

        # Span in days for velocity
        if m["date"] and df[m["date"]].notna().any():
            span_days = max(1, int((df[m["date"]].max() - df[m["date"]].min()).days) + 1)
        else:
            span_days = 30

        # A. Empty / Low Stock & Dynamic Reorder
        own = self._own_advice(table_name)
        if own is not None:
            for prod, i in own.items():
                if i["status"] not in ("out", "low"):
                    continue
                out, stock_now, unit, order = i["status"] == "out", i["stock"], i["unit"], i["suggested_order_qty"]
                left = "" if out or i["days_left"] is None else f" (~{i['days_left']:g} days)"
                sev = "critical" if out else "high" if (i["days_left"] or 99) <= 4 else "medium"
                kyun = f"Stock {stock_now:g} {unit}{left}, roz ~{i['avg_daily_sales']:g} {unit} bikta hai, isliye {order:g} {unit} mangwayein."
                alerts.append({
                    "severity": sev, "category": "out_of_stock" if out else "low_stock",
                    "title": f"{'Out of Stock' if out else 'Low Stock Warning'}: {prod}",
                    "detail": f"{stock_now:g} {unit} left{left}. Suggested reorder: {order:g} {unit}.", "product": prod, "kyun": kyun,
                })
                reorder_suggestions.append({
                    "product_name": prod, "current_stock": stock_now, "daily_velocity": i["avg_daily_sales"],
                    "days_until_stockout": 0.0 if out else i["days_left"], "recommended_reorder_qty": order, "urgency": sev, "kyun": kyun,
                })
        elif m["product"] and m["stock"]:
            qty_col = m["qty"]
            for prod, grp in df.groupby(m["product"]):
                cur_stock = float(grp[m["stock"]].dropna().iloc[-1]) if grp[m["stock"]].dropna().size > 0 else None
                if cur_stock is None:
                    continue
                reorder_lvl = float(grp[m["reorder"]].dropna().iloc[-1]) if (m["reorder"] and grp[m["reorder"]].dropna().size > 0) else 10.0
                total_units = float(grp[qty_col].sum()) if qty_col else float(len(grp))
                daily_vel = max(0.05, total_units / span_days)
                days_left = round(cur_stock / daily_vel, 1) if cur_stock > 0 else 0.0
                suggested_order = max(10, int(math.ceil(daily_vel * 21 - cur_stock)))  # 21-day cover
                runs_out_soon = days_left <= 7.0
                if span_days < 21:  # too few days to project three weeks: never assume more than has already sold
                    suggested_order = max(1, int(math.ceil(min(daily_vel * 21, total_units) - cur_stock)))
                    runs_out_soon = runs_out_soon and cur_stock <= total_units

                if cur_stock <= 0:
                    kyun_stock = f"Stock 0 units bacha hai aur roz ~{daily_vel:.1f} units bikte hain, isliye {suggested_order} units reorder zaroori hai."
                    alerts.append({
                        "severity": "critical",
                        "category": "out_of_stock",
                        "title": f"Out of Stock: {prod}",
                        "detail": f"0 units left (sells ~{daily_vel:.1f}/day). Suggested reorder: {suggested_order} units.",
                        "product": str(prod),
                        "kyun": kyun_stock,
                    })
                    reorder_suggestions.append({
                        "product_name": str(prod),
                        "current_stock": 0,
                        "daily_velocity": round(daily_vel, 2),
                        "days_until_stockout": 0.0,
                        "recommended_reorder_qty": suggested_order,
                        "urgency": "critical",
                        "kyun": kyun_stock,
                    })
                elif cur_stock <= reorder_lvl or runs_out_soon:
                    sev = "high" if days_left <= 4.0 or cur_stock <= 5 else "medium"
                    kyun_low = f"Stock {days_left} din ka bacha hai ({int(cur_stock)} units, ~{daily_vel:.1f}/day), isliye {suggested_order} units reorder karein."
                    alerts.append({
                        "severity": sev,
                        "category": "low_stock",
                        "title": f"Low Stock Warning: {prod}",
                        "detail": f"{int(cur_stock)} units left (~{days_left} days supply). Reorder {suggested_order} units.",
                        "product": str(prod),
                        "kyun": kyun_low,
                    })
                    reorder_suggestions.append({
                        "product_name": str(prod),
                        "current_stock": int(cur_stock),
                        "daily_velocity": round(daily_vel, 2),
                        "days_until_stockout": days_left,
                        "recommended_reorder_qty": suggested_order,
                        "urgency": sev,
                        "kyun": kyun_low,
                    })

        # B. Long-Overdue / Pending Payments (vectorized filtering + top-15 materialization for 500k scale)
        total_due_all = 0.0
        if m["payment_status"] or m["due_days"] or m["due_amount"]:
            pending_mask = pd.Series(False, index=df.index)
            st_lower = df[m["payment_status"]].astype(str).str.lower() if m["payment_status"] else None
            if st_lower is not None:
                pending_mask = pending_mask | st_lower.str.contains("pending|overdue|unpaid|due|credit", na=False)
            days_series = df[m["due_days"]].fillna(0) if m["due_days"] else pd.Series(0, index=df.index)
            if m["due_days"]:
                pending_mask = pending_mask | (days_series >= 15)
            if m["due_amount"]:
                pending_mask = pending_mask | (df[m["due_amount"]].fillna(0) > 0)

            due_df = df[pending_mask].copy()
            if not due_df.empty:
                d_days = due_df[m["due_days"]].fillna(0).astype(float) if m["due_days"] else pd.Series(0.0, index=due_df.index)
                if m["due_days"] and m["payment_status"]:
                    d_st = due_df[m["payment_status"]].astype(str).str.lower()
                    keep = (d_days >= 15) | d_st.str.contains("overdue", na=False)
                    due_df = due_df[keep].copy()
                    d_days = d_days[keep]

            if not due_df.empty:
                amt_col_use = m["due_amount"] if m["due_amount"] else m["amount"]
                d_amt = due_df[amt_col_use].fillna(0).astype(float) if amt_col_use else pd.Series(0.0, index=due_df.index)
                total_due = round(float(d_amt.sum()), 2)
                total_due_all = total_due
                due_count = int(len(due_df))
                due_df = due_df.assign(_days=d_days, _amt=d_amt).sort_values(["_days", "_amt"], ascending=[False, False]).head(15)
                for _, row in due_df.iterrows():
                    days_due = int(row["_days"])
                    amt = float(row["_amt"])
                    party = str(row[m["customer"]]) if m["customer"] and pd.notna(row[m["customer"]]) else "Customer"
                    inv = str(row[m["invoice"]]) if m["invoice"] and pd.notna(row[m["invoice"]]) else ""
                    sev = "critical" if days_due >= 30 else "high"
                    wa_msg = (
                        f"Namaste {party}, gentle reminder from Dukaan Sarthi: "
                        f"Invoice {inv} of ₹{amt:,.0f} is pending for {days_due} days. "
                        f"Please clear at your earliest convenience. Dhanyavaad!"
                    )
                    overdue_payments.append({
                        "invoice_no": inv,
                        "party": party,
                        "due_days": days_due,
                        "due_amount": round(amt, 2),
                        "severity": sev,
                        "whatsapp_message": wa_msg,
                        "whatsapp_url": f"https://wa.me/?text={quote(wa_msg)}",
                    })

                if overdue_payments:
                    max_days = overdue_payments[0]["due_days"]
                    top_party = overdue_payments[0]["party"]
                    alerts.append({
                        "severity": "critical" if max_days >= 30 else "high",
                        "category": "overdue_payment",
                        "title": f"Overdue Payments ({due_count} bills, ₹{total_due:,.2f})",
                        "detail": f"Longest pending: {max_days} days ({top_party}). Follow up for collection.",
                        "product": top_party,
                        "kyun": f"{due_count} bills par ₹{total_due:,.2f} pending hai; sabse purana {max_days} din ({top_party}) se ruka hai.",
                    })

        # C. Margin / Anomaly Alerts
        if m["amount"] and m["product"] and len(df) >= 15:
            amt_s = df[m["amount"]].dropna()
            if not amt_s.empty and amt_s.std() > 0:
                z = (df[m["amount"]] - amt_s.mean()) / amt_s.std()
                outliers = df[z > 3.0]
                if not outliers.empty:
                    alerts.append({
                        "severity": "medium",
                        "category": "anomaly",
                        "title": f"Sales Spike Anomaly ({len(outliers)} transactions)",
                        "detail": f"Unusually high bills detected (>3σ above avg ₹{amt_s.mean():,.0f}). Verify pricing/quantities.",
                        "product": str(outliers.iloc[0][m["product"]]),
                        "kyun": f"{len(outliers)} bills average ₹{amt_s.mean():,.0f} se 3x std-dev zyada hain.",
                    })

        sev_rank = {"critical": 0, "high": 1, "medium": 2}
        alerts.sort(key=lambda a: sev_rank.get(a["severity"], 9))
        reorder_suggestions.sort(key=lambda r: r["days_until_stockout"])

        counts = {
            "critical": sum(1 for a in alerts if a["severity"] == "critical"),
            "high": sum(1 for a in alerts if a["severity"] == "high"),
            "medium": sum(1 for a in alerts if a["severity"] == "medium"),
        }

        latest_date_str = ""
        latest_day_sales = 0.0
        if m["date"] and m["amount"] and not df[m["date"]].dropna().empty:
            max_dt = df[m["date"]].max()
            latest_date_str = str(max_dt.date())
            latest_day_sales = float(df[df[m["date"]] == max_dt][m["amount"]].sum())
        if not total_due_all and overdue_payments:
            total_due_all = sum(p["due_amount"] for p in overdue_payments)
        brief_msg = (
            f"Dukaan Sarthi Daily Briefing ({latest_date_str or 'Latest'}): "
            f"Sales ₹{latest_day_sales:,.0f} | "
            f"Critical Stock Alerts: {counts['critical']} | "
            f"Reorder Needed: {len(reorder_suggestions)} items | "
            f"Overdue Udhaar: ₹{total_due_all:,.0f}"
        )
        morning_briefing = {
            "headline": brief_msg,
            "latest_date": latest_date_str,
            "latest_day_sales": round(latest_day_sales, 2),
            "total_overdue_amount": round(total_due_all, 2),
            "critical_alerts": counts["critical"],
            "whatsapp_message": brief_msg,
            "whatsapp_url": f"https://wa.me/?text={quote(brief_msg)}",
        }

        return {
            "alerts": alerts[:20],
            "reorder_suggestions": normalize_records(reorder_suggestions[:15]),
            "overdue_payments": normalize_records(overdue_payments[:15]),
            "counts": counts,
            "morning_briefing": morning_briefing,
        }

    # ------------------------------------------------------------------
    # 3. Supply-Demand Dynamic Pricing Suggestions
    # ------------------------------------------------------------------
    def suggest_pricing(
        self,
        table_name: str,
        top_n: int = 20,
        max_increase_pct: float = 8.0,
        min_margin_pct: float = 5.0,
    ) -> Dict[str, Any]:
        df, m = self._load_df(table_name)
        if df.empty or not m["product"] or not m["price"]:
            return {"suggestions": [], "summary": "Pricing optimizer requires product and unit_price columns."}

        qty_col = m["qty"]
        stock_col = m["stock"]
        margin_col = m["margin"]
        mrp_col = _find_col(list(df.columns), ["mrp", "max_retail_price"])
        cost_col = _find_col(list(df.columns), ["cost_price", "cost", "purchase_price", "landing_cost"])

        if m["date"] and df[m["date"]].notna().any():
            max_dt = df[m["date"]].max()
            min_dt = df[m["date"]].min()
            span_days = max(1, int((max_dt - min_dt).days) + 1)
            recent_cutoff = max_dt - pd.Timedelta(days=30)
            prev_cutoff = max_dt - pd.Timedelta(days=60)
        else:
            span_days = 30
            recent_cutoff = None
            prev_cutoff = None

        prod_stats: List[Dict[str, Any]] = []
        for prod, grp in df.groupby(m["product"]):
            cur_price = float(grp[m["price"]].dropna().mean())
            total_units = float(grp[qty_col].sum()) if qty_col else float(len(grp))
            daily_vel = total_units / span_days
            cur_stock = float(grp[stock_col].dropna().iloc[-1]) if (stock_col and grp[stock_col].dropna().size > 0) else None
            avg_margin = float(grp[margin_col].dropna().mean()) if (margin_col and grp[margin_col].dropna().size > 0) else 20.0
            mrp_val = float(grp[mrp_col].dropna().max()) if (mrp_col and grp[mrp_col].dropna().size > 0) else None
            cost_val = float(grp[cost_col].dropna().mean()) if (cost_col and grp[cost_col].dropna().size > 0) else None

            if recent_cutoff is not None and m["date"]:
                rec_units = float(grp[grp[m["date"]] >= recent_cutoff][qty_col].sum()) if qty_col else float((grp[m["date"]] >= recent_cutoff).sum())
                prev_mask = (grp[m["date"]] >= prev_cutoff) & (grp[m["date"]] < recent_cutoff)
                prev_units = float(grp[prev_mask][qty_col].sum()) if qty_col else float(prev_mask.sum())
                demand_growth = ((rec_units - prev_units) / prev_units * 100.0) if prev_units > 0 else (15.0 if rec_units > 0 else 0.0)
            else:
                demand_growth = 0.0

            days_of_supply = (cur_stock / max(daily_vel, 0.05)) if cur_stock is not None else 20.0
            prod_stats.append({
                "product_name": str(prod),
                "current_price": cur_price,
                "daily_velocity": daily_vel,
                "demand_growth_pct": demand_growth,
                "current_stock": cur_stock,
                "days_of_supply": days_of_supply,
                "avg_margin": avg_margin,
                "mrp": mrp_val,
                "cost_price": cost_val,
            })

        if not prod_stats:
            return {"suggestions": [], "summary": "No products available for pricing."}

        vel_values = [p["daily_velocity"] for p in prod_stats]
        high_vel_thresh = float(np.percentile(vel_values, 65))
        low_vel_thresh = float(np.percentile(vel_values, 35))

        suggestions: List[Dict[str, Any]] = []
        for p in prod_stats:
            dos = p["days_of_supply"]
            vel = p["daily_velocity"]
            growth = p["demand_growth_pct"]
            cur_p = p["current_price"]

            # High demand + tight/low supply -> INCREASE price
            if (vel >= high_vel_thresh or growth >= 12.0) and dos <= 12.0:
                pct = 8.0 if dos <= 5.0 else 5.0
                action = "increase"
                reason = f"High demand ({vel:.2f}/day, {growth:+.1f}% trend) with tight supply (~{dos:.1f} days stock left)"
            # Overstocked + weak/declining demand -> DECREASE price
            elif dos >= 40.0 and (vel <= low_vel_thresh or growth <= -5.0):
                pct = -10.0 if dos >= 70.0 else -6.0
                action = "decrease"
                reason = f"Excess supply (~{dos:.0f} days stock) with slow demand ({vel:.2f}/day, {growth:+.1f}% trend)"
            # Low margin + strong demand -> small increase
            elif p["avg_margin"] < 14.0 and vel >= high_vel_thresh:
                pct = 4.0
                action = "increase"
                reason = f"Strong demand ({vel:.2f}/day) can support higher margin (currently {p['avg_margin']:.1f}%)"
            else:
                pct = 0.0
                action = "hold"
                reason = f"Balanced supply (~{dos:.1f} days) and steady demand ({vel:.2f}/day)"

            if pct > 0:
                pct = min(pct, max_increase_pct)

            suggested_p = round(cur_p * (1.0 + pct / 100.0), 2)
            mrp_note = ""
            if p["mrp"] is not None:
                if suggested_p > p["mrp"]:
                    suggested_p = round(p["mrp"], 2)
                    pct = round((suggested_p - cur_p) / cur_p * 100.0, 2) if cur_p > 0 else 0.0
                    action = "hold" if abs(pct) < 0.5 else ("increase" if pct > 0 else "decrease")
                    mrp_note = f"Capped at MRP ₹{p['mrp']:.2f}"
                else:
                    mrp_note = f"Within MRP ₹{p['mrp']:.2f}"
            elif pct > 0:
                mrp_note = f"No MRP column (capped at +{max_increase_pct:.0f}% — check MRP)"

            if p["cost_price"] is not None and p["cost_price"] > 0:
                min_allowed = round(p["cost_price"] * (1.0 + min_margin_pct / 100.0), 2)
                if suggested_p < min_allowed:
                    suggested_p = min_allowed
                    pct = round((suggested_p - cur_p) / cur_p * 100.0, 2) if cur_p > 0 else 0.0
                    action = "hold" if abs(pct) < 0.5 else ("increase" if pct > 0 else "decrease")
                    reason = f"{reason}; protected min {min_margin_pct:.0f}% margin over cost ₹{p['cost_price']:.2f}"
                profit_per_unit = round(suggested_p - p["cost_price"], 2)
                proj_margin_pct = round(profit_per_unit / suggested_p * 100.0, 1) if suggested_p > 0 else 0.0
            else:
                profit_per_unit = None
                proj_margin_pct = None

            suggestions.append({
                "product_name": p["product_name"],
                "action": action,
                "current_price": round(cur_p, 2),
                "suggested_price": suggested_p,
                "change_pct": round(pct, 2),
                "mrp": round(p["mrp"], 2) if p["mrp"] is not None else None,
                "cost_price": round(p["cost_price"], 2) if p["cost_price"] is not None else None,
                "projected_profit_per_unit": profit_per_unit,
                "projected_margin_pct": proj_margin_pct,
                "mrp_note": mrp_note,
                "daily_velocity": round(vel, 2),
                "demand_growth_pct": round(growth, 1),
                "days_of_supply": round(dos, 1) if p["current_stock"] is not None else None,
                "current_stock": int(p["current_stock"]) if p["current_stock"] is not None else None,
                "reason": reason,
                "kyun": (
                    f"Bikri {vel:.2f}/day ({growth:+.1f}% trend) aur stock ~{dos:.1f} din ka hai, isliye {action} ({pct:+.1f}%)."
                    if p["current_stock"] is not None
                    else f"Bikri {vel:.2f}/day ({growth:+.1f}% trend) ke hisaab se {action} ({pct:+.1f}%)."
                ),
            })

        # Sort actionable recommendations (increase/decrease) before hold
        suggestions.sort(key=lambda s: (s["action"] == "hold", -abs(s["change_pct"]), -s["daily_velocity"]))
        inc_cnt = sum(1 for s in suggestions if s["action"] == "increase")
        dec_cnt = sum(1 for s in suggestions if s["action"] == "decrease")
        summary = f"Pricing Optimizer: {inc_cnt} price increase & {dec_cnt} discount/clearance suggestions across {len(suggestions)} products."
        return {
            "suggestions": normalize_records(suggestions[:top_n]),
            "counts": {"increase": inc_cnt, "decrease": dec_cnt, "hold": len(suggestions) - inc_cnt - dec_cnt},
            "summary": summary,
        }

    # ------------------------------------------------------------------
    # 4. ABC-XYZ Segmentation & Market Basket Pairs
    # ------------------------------------------------------------------
    def segment_abc_xyz(self, table_name: str) -> Dict[str, Any]:
        df, m = self._load_df(table_name)
        if df.empty or not m["product"] or not (m["amount"] or m["qty"]):
            return {"segments": [], "summary": "Needs product and sales columns."}

        val_col = m["amount"] or m["qty"]
        qty_col = m["qty"] or m["amount"]

        grouped = df.groupby(m["product"]).agg(
            total_sales=(val_col, "sum"),
            total_units=(qty_col, "sum"),
            std_units=(qty_col, "std"),
            avg_units=(qty_col, "mean"),
        ).reset_index()
        grouped = grouped.sort_values("total_sales", ascending=False)
        grand_total = max(float(grouped["total_sales"].sum()), 1.0)
        grouped["cum_share"] = grouped["total_sales"].cumsum() / grand_total

        items: List[Dict[str, Any]] = []
        for _, row in grouped.iterrows():
            share = float(row["cum_share"])
            abc = "A" if share <= 0.75 else ("B" if share <= 0.92 else "C")
            avg_u = float(row["avg_units"]) if pd.notna(row["avg_units"]) else 0.0
            std_u = float(row["std_units"]) if pd.notna(row["std_units"]) else 0.0
            cv = (std_u / avg_u) if avg_u > 0 else 1.0
            xyz = "X" if cv <= 0.45 else ("Y" if cv <= 0.85 else "Z")
            items.append({
                "product_name": str(row[m["product"]]),
                "segment": f"{abc}{xyz}",
                "total_sales": round(float(row["total_sales"]), 2),
                "total_units": round(float(row["total_units"]), 1),
                "revenue_share_pct": round(float(row["total_sales"]) / grand_total * 100.0, 1),
            })

        return {
            "segments": normalize_records(items[:30]),
            "summary": f"ABC-XYZ classified {len(items)} SKUs (A=top 75% revenue, X=steady demand, Z=erratic/slow).",
        }

    def market_basket(self, table_name: str, top_n: int = 10) -> Dict[str, Any]:
        df, m = self._load_df(table_name)
        if df.empty or not m["product"]:
            return {"pairs": [], "summary": "Needs product column."}

        group_col = m["invoice"]
        if not group_col and m["date"] and m["customer"]:
            df["_basket_id"] = df[m["date"]].astype(str) + "|" + df[m["customer"]].astype(str)
            group_col = "_basket_id"
        if not group_col:
            return {"pairs": [], "summary": "Needs invoice_no (or date+customer) to find product combos."}

        baskets = df.groupby(group_col)[m["product"]].apply(lambda s: sorted(set(map(str, s.dropna()))))
        baskets = [b for b in baskets if len(b) >= 2]
        if not baskets:
            return {"pairs": [], "summary": "No multi-item invoices found in this dataset."}

        from collections import Counter
        pair_counts: Counter = Counter()
        for items in baskets:
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    pair_counts[(items[i], items[j])] += 1

        pairs = [
            {
                "item_a": a,
                "item_b": b,
                "co_occurrences": cnt,
                "support_pct": round(cnt / len(baskets) * 100.0, 1),
            }
            for (a, b), cnt in pair_counts.most_common(top_n)
        ]
        return {
            "pairs": pairs,
            "summary": f"Found {len(pairs)} frequent product bundles across {len(baskets)} multi-item bills.",
        }

    def festival_planner(self, table_name: str, target_month: Optional[int] = None, top_n: int = 10) -> Dict[str, Any]:
        """Indian festival & seasonal surge stock planner using historical demand + festival calendar."""
        festivals = {
            1: ("Makar Sankranti / Lohri / Republic Day", 1.25, ("staples", "snacks", "dairy", "oil", "ghee")),
            2: ("Maha Shivratri / Spring Transition", 1.10, ("dairy", "fruits", "beverages")),
            3: ("Holi & Summer Kickoff", 1.45, ("beverages", "snacks", "dairy", "personal care")),
            4: ("Baisakhi / Eid / Peak Summer", 1.35, ("beverages", "dairy", "staples")),
            5: ("Peak Summer & School Holidays", 1.30, ("beverages", "personal care", "snacks")),
            6: ("Monsoon Prep", 1.15, ("tea", "coffee", "snacks", "instant")),
            7: ("Monsoon / Sawan", 1.20, ("beverages", "tea", "snacks", "dairy")),
            8: ("Raksha Bandhan & Independence Day", 1.40, ("snacks", "chocolates", "beverages", "sweets")),
            9: ("Ganesh Chaturthi / Navratri Prep", 1.35, ("dairy", "ghee", "staples", "snacks")),
            10: ("Navratri / Dussehra / Pre-Diwali", 1.65, ("ghee", "oil", "snacks", "beverages", "personal care", "home")),
            11: ("Diwali / Bhai Dooj / Wedding Season", 1.75, ("ghee", "oil", "snacks", "beverages", "staples", "home")),
            12: ("Winter / Christmas / Year-End", 1.35, ("tea", "coffee", "dairy", "snacks", "personal care")),
        }
        month = target_month or ((datetime.now().month % 12) + 1)
        fest_name, base_mult, focus_cats = festivals.get(month, ("Seasonal Peak", 1.20, ("staples",)))
        fc = self.forecast_monthly_demand(table_name, target_month=month, top_n=top_n)
        df, m = self._load_df(table_name)

        cat_map: Dict[str, str] = {}
        stock_map: Dict[str, int] = {}
        if m["product"] and m["category"]:
            for prod, grp in df.groupby(m["product"]):
                cat_map[str(prod)] = str(grp[m["category"]].iloc[0])
        if m["product"] and m["stock"]:
            for prod, grp in df.groupby(m["product"]):
                s_vals = grp[m["stock"]].dropna()
                if not s_vals.empty:
                    stock_map[str(prod)] = int(s_vals.iloc[-1])

        plans = []
        for p in fc["predictions"]:
            name = p["product_name"]
            cat = cat_map.get(name, "").lower()
            is_focus = any(fc_kw in cat or fc_kw in name.lower() for fc_kw in focus_cats)
            mult = base_mult if is_focus else round(1.0 + (base_mult - 1.0) * 0.4, 2)
            fest_units = round(p["predicted_units"] * mult, 1)
            cur_stock = stock_map.get(name, 0)
            extra_needed = max(0, int(math.ceil(fest_units - cur_stock)))
            plans.append({
                "product_name": name,
                "category": cat_map.get(name, "General"),
                "festival_multiplier": mult,
                "festival_demand_units": fest_units,
                "current_stock": cur_stock,
                "recommended_stock_up": extra_needed,
            })

        return {
            "target_month": month,
            "festival": fest_name,
            "plans": plans,
            "summary": f"{fest_name}: Top item {plans[0]['product_name']} (~{plans[0]['festival_demand_units']} units needed, stock up +{plans[0]['recommended_stock_up']})." if plans else f"{fest_name}: No product data found.",
        }

    def clearance_combos(self, table_name: str, top_n: int = 8) -> Dict[str, Any]:
        """Pair slow-moving / high-supply stock with fast-moving staples to unlock trapped cash."""
        pricing = self.suggest_pricing(table_name, top_n=40)["suggestions"]
        slow = [s for s in pricing if s["action"] == "decrease" or (s["days_of_supply"] or 0) > 30]
        fast = [s for s in pricing if s["action"] == "increase" or s["daily_velocity"] >= 1.5]
        if not slow:
            slow = sorted(pricing, key=lambda x: x["daily_velocity"])[:top_n]
        if not fast:
            fast = sorted(pricing, key=lambda x: x["daily_velocity"], reverse=True)[:top_n]

        combos = []
        for idx, s_item in enumerate(slow[:top_n]):
            anchor = fast[idx % len(fast)] if fast else s_item
            if anchor["product_name"] == s_item["product_name"]:
                continue
            combo_mrp = round(s_item["current_price"] + anchor["current_price"], 2)
            discount_pct = 12 if (s_item["days_of_supply"] or 0) > 45 else 10
            combo_price = round(combo_mrp * (1 - discount_pct / 100.0), 2)
            combos.append({
                "slow_mover": s_item["product_name"],
                "fast_anchor": anchor["product_name"],
                "combo_mrp": combo_mrp,
                "suggested_combo_price": combo_price,
                "discount_pct": discount_pct,
                "slow_stock_units": s_item["current_stock"] or 0,
                "reason": f"Unlock cash from {s_item['product_name']} by bundling with high-demand {anchor['product_name']}.",
            })

        return {
            "combos": combos,
            "summary": f"Generated {len(combos)} dead-stock clearance combos pairing slow items with fast-moving anchors.",
        }

    def gst_summary(self, table_name: str) -> Dict[str, Any]:
        """CA-ready GSTR-1 / GSTR-3B slab-wise GST breakdown (CGST + SGST) using exact integer paise."""
        from bi_engine.money import to_paise, paise_to_rupees, split_gross_gst_paise

        df, m = self._load_df(table_name)
        if not m["amount"]:
            return {"slabs": [], "totals": {}, "summary": "No sales amount column found for GST summary."}

        rate_col = _find_col(list(df.columns), ["gst_rate", "tax_rate"])
        gst_col = _find_col(list(df.columns), ["gst_amount", "tax_amount", "gst", "tax"])
        if not rate_col and not gst_col:
            return {"slabs": [], "totals": {}, "summary": "No GST rate or GST amount columns found in this dataset."}

        slabs = []
        tot_taxable_p = 0
        tot_cgst_p = 0
        tot_sgst_p = 0
        tot_gst_p = 0
        tot_gross_p = 0

        if rate_col:
            for rate_val, grp in df.groupby(rate_col):
                try:
                    rate_num = float(str(rate_val).replace("%", "").strip() or 0)
                except ValueError:
                    rate_num = 0.0
                gross_p = sum(to_paise(v) for v in grp[m["amount"]].tolist())
                if gst_col:
                    gst_p = sum(to_paise(v) for v in grp[gst_col].tolist())
                else:
                    gst_p = int(round(gross_p * rate_num / (100.0 + rate_num)))
                taxable_p, cgst_p, sgst_p, _ = split_gross_gst_paise(gross_p, gst_p)
                tot_taxable_p += taxable_p
                tot_cgst_p += cgst_p
                tot_sgst_p += sgst_p
                tot_gst_p += gst_p
                tot_gross_p += gross_p
                slabs.append({
                    "gst_rate_pct": rate_num,
                    "invoices": int(len(grp)),
                    "taxable_value": paise_to_rupees(taxable_p),
                    "cgst": paise_to_rupees(cgst_p),
                    "sgst": paise_to_rupees(sgst_p),
                    "total_gst": paise_to_rupees(gst_p),
                    "gross_sales": paise_to_rupees(gross_p),
                })
            slabs.sort(key=lambda r: r["gst_rate_pct"])
        else:
            gross_p = sum(to_paise(v) for v in df[m["amount"]].tolist())
            gst_p = sum(to_paise(v) for v in df[gst_col].tolist())
            taxable_p, cgst_p, sgst_p, _ = split_gross_gst_paise(gross_p, gst_p)
            tot_taxable_p, tot_cgst_p, tot_sgst_p, tot_gst_p, tot_gross_p = taxable_p, cgst_p, sgst_p, gst_p, gross_p
            slabs.append({
                "gst_rate_pct": 0.0,
                "invoices": int(len(df)),
                "taxable_value": paise_to_rupees(taxable_p),
                "cgst": paise_to_rupees(cgst_p),
                "sgst": paise_to_rupees(sgst_p),
                "total_gst": paise_to_rupees(gst_p),
                "gross_sales": paise_to_rupees(gross_p),
            })

        total_gst = paise_to_rupees(tot_gst_p)
        total_gross = paise_to_rupees(tot_gross_p)
        total_taxable = paise_to_rupees(tot_taxable_p)
        total_cgst = paise_to_rupees(tot_cgst_p)
        total_sgst = paise_to_rupees(tot_sgst_p)
        return {
            "slabs": slabs,
            "totals": {
                "total_taxable": total_taxable,
                "total_gst": total_gst,
                "total_gross": total_gross,
                "cgst": total_cgst,
                "sgst": total_sgst,
            },
            "summary": f"GST Report: ₹{total_gst:,.2f} total GST (CGST ₹{total_cgst:,.2f} + SGST ₹{total_sgst:,.2f}) across ₹{total_gross:,.2f} gross sales.",
        }

    def udhaar_risk(self, table_name: str) -> Dict[str, Any]:
        """
        Transparent customer udhaar risk scoring, overdue buckets (0-15, 15-30, 30+ days),
        30-day cash-in estimate, and 3-tone WhatsApp review templates (never auto-sends).
        """
        df, m = self._load_df(table_name)
        if df.empty or not (m["due_days"] or m["due_amount"] or m["payment_status"]):
            return {
                "customers": [],
                "buckets": {"0_15": {"count": 0, "amount": 0.0}, "15_30": {"count": 0, "amount": 0.0}, "30_plus": {"count": 0, "amount": 0.0}},
                "estimated_30d_cash_in": 0.0,
                "scoring_note": "No due/overdue columns found in this dataset.",
                "summary": "Dataset does not contain udhaar/overdue columns.",
            }

        party_col = m["customer"] or m["product"]
        buckets = {
            "0_15": {"count": 0, "amount": 0.0},
            "15_30": {"count": 0, "amount": 0.0},
            "30_plus": {"count": 0, "amount": 0.0},
        }

        pending_mask = pd.Series(False, index=df.index)
        if m["payment_status"]:
            st = df[m["payment_status"]].astype(str).str.lower()
            pending_mask = pending_mask | st.str.contains("pending|overdue|unpaid|due|credit", na=False)
        if m["due_days"]:
            pending_mask = pending_mask | (df[m["due_days"]].fillna(0) > 0)
        if m["due_amount"]:
            pending_mask = pending_mask | (df[m["due_amount"]].fillna(0) > 0)

        due_df = df[pending_mask].copy()
        for _, row in due_df.iterrows():
            d = int(row[m["due_days"]]) if (m["due_days"] and pd.notna(row[m["due_days"]])) else 0
            amt = float(row[m["due_amount"]]) if (m["due_amount"] and pd.notna(row[m["due_amount"]])) else (
                float(row[m["amount"]]) if (m["amount"] and pd.notna(row[m["amount"]])) else 0.0
            )
            if d <= 15:
                buckets["0_15"]["count"] += 1
                buckets["0_15"]["amount"] = round(buckets["0_15"]["amount"] + amt, 2)
            elif d <= 30:
                buckets["15_30"]["count"] += 1
                buckets["15_30"]["amount"] = round(buckets["15_30"]["amount"] + amt, 2)
            else:
                buckets["30_plus"]["count"] += 1
                buckets["30_plus"]["amount"] = round(buckets["30_plus"]["amount"] + amt, 2)

        est_30d = round(
            0.85 * buckets["0_15"]["amount"] + 0.60 * buckets["15_30"]["amount"] + 0.30 * buckets["30_plus"]["amount"],
            2,
        )

        customers: List[Dict[str, Any]] = []
        if party_col:
            for party, grp in df.groupby(party_col):
                total_bills = int(len(grp))
                p_due = grp.loc[grp.index.isin(due_df.index)]
                if p_due.empty:
                    continue
                due_bills = int(len(p_due))
                freq_pct = round(due_bills / max(1, total_bills) * 100.0, 1)
                delays = p_due[m["due_days"]].fillna(0).astype(float) if m["due_days"] else pd.Series([0.0])
                avg_delay = round(float(delays.mean()), 1)
                max_delay = max(0, int(delays.max()))
                due_amt = max(0.0, float(p_due[m["due_amount"]].fillna(0).sum()) if m["due_amount"] else (
                    float(p_due[m["amount"]].fillna(0).sum()) if m["amount"] else 0.0
                ))

                # Transparent 0-100 heuristic score from delay, amount, and frequency (not a validated predictor)
                delay_pts = min(45.0, max_delay * 0.9)
                freq_pts = min(30.0, freq_pct * 0.4)
                amt_pts = min(25.0, due_amt / 400.0)
                score = round(min(100.0, max(0.0, delay_pts + freq_pts + amt_pts)), 1)
                tier = "Critical" if score >= 75 else "High" if score >= 50 else "Medium" if score >= 25 else "Low"

                inv_ref = str(p_due[m["invoice"]].iloc[0]) if (m["invoice"] and pd.notna(p_due[m["invoice"]].iloc[0])) else "Pending Bills"
                msg_friendly = f"Namaste {party} ji, Dukaan Sarthi se gentle reminder: aapke {due_bills} bill ({inv_ref}) par ₹{due_amt:,.0f} ({max_delay} din) pending hai. Jab suvidha ho clear kar dein. Dhanyavaad!"
                msg_firm = f"Namaste {party} ji, Dukaan Sarthi reminder: ₹{due_amt:,.0f} ({inv_ref}) {max_delay} din se overdue hai. Kripya is hafte payment clear karein."
                msg_final = f"Namaste {party} ji, Dukaan Sarthi se vinamra antim anurodh: aapke {inv_ref} par ₹{due_amt:,.0f} ({max_delay} din) baaki hain. Kripya payment date share karein taaki khata up-to-date rahe. Dhanyavaad!"

                customers.append({
                    "party": str(party),
                    "total_bills": total_bills,
                    "overdue_bills": due_bills,
                    "overdue_frequency_pct": freq_pct,
                    "avg_delay_days": avg_delay,
                    "max_days_overdue": max_delay,
                    "total_due_amount": round(due_amt, 2),
                    "risk_score": score,
                    "risk_tier": tier,
                    "kyun": (
                        f"Score {score}/100 ({tier}): max overdue {max_delay} din (avg {avg_delay}d), "
                        f"overdue frequency {freq_pct}% ({due_bills}/{total_bills} bills), total due ₹{due_amt:,.2f}."
                    ),
                    "whatsapp_templates": {
                        "friendly": {"message": msg_friendly, "url": f"https://wa.me/?text={quote(msg_friendly)}"},
                        "firm": {"message": msg_firm, "url": f"https://wa.me/?text={quote(msg_firm)}"},
                        "final": {"message": msg_final, "url": f"https://wa.me/?text={quote(msg_final)}"},
                    },
                })
            customers.sort(key=lambda c: (c["risk_score"], c["total_due_amount"]), reverse=True)

        total_due = round(sum(b["amount"] for b in buckets.values()), 2)
        return {
            "customers": normalize_records(customers[:20]),
            "buckets": buckets,
            "total_overdue_amount": total_due,
            "estimated_30d_cash_in": est_30d,
            "scoring_note": "Transparent heuristic score (delay + frequency + amount), not a validated predictor. Synthetic demo data has no real default labels for supervised training.",
            "summary": f"Udhaar Risk: ₹{total_due:,.2f} overdue across {sum(b['count'] for b in buckets.values())} bills; estimated 30-day cash-in ₹{est_30d:,.2f}.",
        }


def create_ml_engine(ingestion: DataIngestionSkill) -> LocalMLEngine:
    return LocalMLEngine(ingestion)
