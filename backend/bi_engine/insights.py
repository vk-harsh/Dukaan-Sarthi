"""
Insight and Export Skill - Turn query results into visual charts, plain-language business takeaways,
and exportable reports (PDF / Excel / CSV).
"""

import html
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass
class InsightResult:
    chart_spec: Dict[str, Any]
    kpi_cards: List[Dict[str, Any]]
    insights: List[str]
    export_path: Optional[str] = None


class InsightAndExportSkill:
    """Skill for generating charts, KPIs, insights, and exports from query results."""

    CURRENCY_SYMBOLS = {
        "INR": "₹",
        "USD": "$",
        "EUR": "€",
        "GBP": "£",
    }

    MONETARY_COL_HINTS = (
        "sales", "revenue", "amount", "total", "price", "income",
        "cost", "profit", "gst", "tax", "credit", "debit", "value",
    )
    NON_MONETARY_HINTS = (
        "stock", "qty", "quantity", "count", "units", "reorder",
        "margin", "pct", "percent", "rate",
    )
    ID_WORDS = {"id", "no", "num"}  # whole words only: "paid_amount" is money

    def __init__(self, export_dir: str = "./exports"):
        self.export_dir = Path(export_dir)
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def _get_currency_symbol(self, currency: str) -> str:
        return self.CURRENCY_SYMBOLS.get(currency.upper(), currency)

    def _is_monetary_column(self, col_name: str) -> bool:
        col_l = col_name.lower()
        if any(k in col_l for k in self.NON_MONETARY_HINTS) or self.ID_WORDS & set(re.split(r"[^a-z]+", col_l)):
            return False
        return any(k in col_l for k in self.MONETARY_COL_HINTS)

    def _is_percentage_column(self, col_name: str) -> bool:
        col_l = col_name.lower()
        return any(k in col_l for k in ("margin", "pct", "percent", "rate")) and "amount" not in col_l

    def _format_currency(self, value: float, currency: str = "INR") -> str:
        if currency == "INR":
            from bi_engine.intent_router import format_inr
            if abs(value) >= 1e7:
                return f"₹{value / 1e7:.2f} Cr"
            if abs(value) >= 1e5:
                return f"₹{value / 1e5:.2f} L"
            if abs(value) >= 1e3:
                return f"₹{value / 1e3:.2f} K"
            return format_inr(value).replace("Rs ", "₹")
        symbol = self._get_currency_symbol(currency)
        if abs(value) >= 1e7:
            return f"{symbol}{value / 1e7:.2f} Cr"
        if abs(value) >= 1e5:
            return f"{symbol}{value / 1e5:.2f} L"
        if abs(value) >= 1e3:
            return f"{symbol}{value / 1e3:.2f} K"
        return f"{symbol}{value:,.2f}"

    def _format_metric_value(self, value: float, col_name: str, currency: str = "INR") -> str:
        if self._is_percentage_column(col_name):
            return f"{value:.1f}%"
        if self._is_monetary_column(col_name):
            return self._format_currency(value, currency)
        if currency == "INR" and abs(value - round(value)) < 1e-6:
            from bi_engine.intent_router import format_inr
            return format_inr(int(round(value))).replace("Rs ", "").replace(".00", "")
        if abs(value - round(value)) < 1e-6:
            return f"{int(round(value)):,}"
        return f"{value:,.2f}"

    def _detect_chart_type(self, rows: List[Dict[str, Any]], question: str) -> str:
        if not rows:
            return "kpi"

        df = pd.DataFrame(rows)
        num_cols = df.select_dtypes(include=["number"]).columns.tolist()
        cat_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
        date_cols = [c for c in df.columns if "date" in c.lower() or "time" in c.lower() or "month" in c.lower()]
        question_lower = question.lower()

        if len(num_cols) == 1 and len(df) == 1 and not cat_cols and not date_cols:
            return "kpi"

        if date_cols and num_cols:
            if any(kw in question_lower for kw in ["trend", "over time", "daily", "monthly", "yearly", "by date"]):
                return "line"

        if cat_cols and num_cols:
            if any(kw in question_lower for kw in ["top", "best", "worst", "compare", "by category", "by store"]):
                return "bar"
            if len(cat_cols) == 1 and len(num_cols) == 1 and len(df) <= 7:
                return "pie"
            return "bar"

        if len(num_cols) > 1:
            return "grouped_bar"

        return "bar"

    def _pick_primary_metric(self, df: pd.DataFrame, num_cols: List[str], question: str = "") -> str:
        """Pick the most meaningful numeric column for charts and top-performer insights."""
        q_l = question.lower()
        preferred_order = (
            "total_sales", "predicted_sales", "total_amount", "net_amount",
            "sales", "revenue", "predicted_units", "units_sold", "quantity",
            "unit_price", "price", "avg_margin", "margin_pct", "total_gst", "gst_amount",
        )
        deprioritized = ("due_days", "due_amount", "gst_rate", "discount_pct", "reorder_level")

        # If user explicitly asked about due/overdue, allow due columns first
        if any(k in q_l for k in ("due", "overdue", "pending", "udhaar")):
            for c in num_cols:
                if "due" in c.lower():
                    return c

        if re.search(r"\bgst\b|\btax\b|जीएसटी|टैक्स", q_l):
            preferred_order = ("total_gst", "gst_amount") + preferred_order
        elif any(k in q_l for k in ("margin", "profit", "munafa", "मुनाफ", "लाभ")):
            preferred_order = (("margin_pct", "avg_margin", "total_profit") if "margin" in q_l else ("total_profit", "profit_amount")) + preferred_order

        # Prefer non-zero columns matching preferred_order
        for pref in preferred_order:
            for c in num_cols:
                if c.lower() == pref or pref in c.lower():
                    if not df[c].dropna().eq(0).all():
                        return c

        # Otherwise pick first non-deprioritized non-zero column
        for c in num_cols:
            if not any(d in c.lower() for d in deprioritized) and not df[c].dropna().eq(0).all():
                return c

        return num_cols[0]

    def _pick_display_category(self, cat_cols: List[str]) -> Optional[str]:
        """Prefer product/category/party names over invoice IDs or raw dates."""
        non_date = [c for c in cat_cols if not any(t in c.lower() for t in ("date", "time", "month"))]
        if not non_date:
            return cat_cols[0] if cat_cols else None
        for hint in ("product_name", "product", "item", "category", "party", "customer", "store"):
            for c in non_date:
                if hint in c.lower():
                    return c
        non_id = [c for c in non_date if not any(i in c.lower() for i in ("invoice", "bill_no", "_id", "id"))]
        return non_id[0] if non_id else non_date[0]

    def _generate_echarts_config(
        self,
        rows: List[Dict[str, Any]],
        chart_type: str,
        question: str,
        currency: str = "INR",
    ) -> Dict[str, Any]:
        if not rows:
            return self._empty_chart_config()

        df = pd.DataFrame(rows)
        symbol = self._get_currency_symbol(currency)

        num_cols = df.select_dtypes(include=["number"]).columns.tolist()
        cat_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
        date_cols = [c for c in df.columns if "date" in c.lower() or "time" in c.lower() or "month" in c.lower()]

        if not num_cols:
            return self._empty_chart_config()

        primary_y = self._pick_primary_metric(df, num_cols, question)
        is_money = self._is_monetary_column(primary_y)
        axis_prefix = symbol if is_money else ""
        axis_suffix = "%" if self._is_percentage_column(primary_y) else ""

        config: Dict[str, Any] = {
            "animation": True,
            "animationDuration": 600,
            "tooltip": {
                "trigger": "axis" if chart_type in ["line", "bar", "grouped_bar"] else "item",
                "formatter": self._get_tooltip_formatter(chart_type, axis_prefix, axis_suffix),
                "backgroundColor": "rgba(9, 9, 11, 0.92)",
                "borderColor": "#27272a",
                "textStyle": {"color": "#fafafa"},
            },
            "legend": {
                "show": chart_type in ["bar", "grouped_bar", "pie", "line"],
                "top": "4%",
                "textStyle": {"color": "#a1a1aa"},
            },
            "grid": {"left": "4%", "right": "4%", "bottom": "8%", "containLabel": True},
            "xAxis": {
                "type": "category",
                "axisLine": {"lineStyle": {"color": "#475569"}},
                "axisLabel": {"color": "#64748b", "fontSize": 11},
                "splitLine": {"show": False},
            },
            "yAxis": {
                "type": "value",
                "axisLine": {"lineStyle": {"color": "#475569"}},
                "axisLabel": {
                    "color": "#64748b",
                    "fontSize": 11,
                    "formatter": f"{axis_prefix}{{value}}{axis_suffix}",
                },
                "splitLine": {"lineStyle": {"color": "rgba(100, 116, 139, 0.2)"}},
            },
            "series": [],
        }

        if chart_type == "kpi":
            raw_val = df[primary_y].dropna().iloc[0] if not df[primary_y].dropna().empty else 0
            val = float(raw_val)
            formatted = self._format_metric_value(val, primary_y, currency)
            return {
                "series": [{
                    "type": "gauge",
                    "min": 0,
                    "max": max(abs(val) * 2, 100),
                    "splitNumber": 5,
                    "axisLine": {"lineStyle": {"width": 18, "color": [[1, "#3b82f6"]]}},
                    "pointer": {"show": False},
                    "detail": {
                        "formatter": formatted,
                        "fontSize": 22,
                        "fontWeight": "bold",
                        "color": "#3b82f6",
                    },
                    "data": [{"value": val, "name": primary_y.replace("_", " ").title()}],
                }]
            }

        if chart_type == "line":
            x_col = date_cols[0] if date_cols else (cat_cols[0] if cat_cols else df.columns[0])
            config["xAxis"]["data"] = df[x_col].astype(str).tolist()
            config["series"] = [{
                "name": primary_y.replace("_", " ").title(),
                "type": "line",
                "data": [None if pd.isna(v) else float(v) for v in df[primary_y].tolist()],
                "smooth": True,
                "symbol": "circle",
                "symbolSize": 6,
                "lineStyle": {"width": 3, "color": "#3b82f6"},
                "itemStyle": {"color": "#3b82f6"},
                "areaStyle": {"color": "rgba(59, 130, 246, 0.18)"},
            }]
            return config

        if chart_type == "bar":
            x_col = cat_cols[0] if cat_cols else (date_cols[0] if date_cols else df.columns[0])
            config["xAxis"]["data"] = df[x_col].astype(str).tolist()
            config["series"] = [{
                "name": primary_y.replace("_", " ").title(),
                "type": "bar",
                "data": [0 if pd.isna(v) else float(v) for v in df[primary_y].tolist()],
                "itemStyle": {"color": "#3b82f6", "borderRadius": [6, 6, 0, 0]},
                "label": {
                    "show": len(df) <= 12,
                    "position": "top",
                    "formatter": f"{axis_prefix}{{c}}{axis_suffix}",
                    "color": "#64748b",
                    "fontSize": 11,
                },
            }]
            return config

        if chart_type == "grouped_bar":
            x_col = cat_cols[0] if cat_cols else (date_cols[0] if date_cols else df.columns[0])
            config["xAxis"]["data"] = df[x_col].astype(str).tolist()
            colors = ["#3b82f6", "#2563eb", "#60a5fa", "#0ea5e9", "#6366f1"]
            for i, col in enumerate(num_cols[:5]):
                config["series"].append({
                    "name": col.replace("_", " ").title(),
                    "type": "bar",
                    "data": [0 if pd.isna(v) else float(v) for v in df[col].tolist()],
                    "itemStyle": {"color": colors[i % len(colors)]},
                })
            return config

        if chart_type == "pie":
            x_col = cat_cols[0] if cat_cols else df.columns[0]
            return {
                "tooltip": {"trigger": "item", "formatter": f"{{b}}: {axis_prefix}{{c}}{axis_suffix} ({{d}}%)"},
                "legend": {"show": True, "bottom": "4%", "textStyle": {"color": "#a1a1aa"}},
                "series": [{
                    "name": primary_y.replace("_", " ").title(),
                    "type": "pie",
                    "radius": ["40%", "70%"],
                    "itemStyle": {"borderRadius": 6, "borderColor": "#18181b", "borderWidth": 2},
                    "label": {"show": False},
                    "emphasis": {"label": {"show": True, "fontSize": 14, "fontWeight": "bold"}},
                    "data": [
                        {"name": str(row[x_col]), "value": 0.0 if pd.isna(row[primary_y]) else float(row[primary_y])}
                        for _, row in df.iterrows()
                    ],
                }],
            }

        return config

    def _get_tooltip_formatter(self, chart_type: str, prefix: str, suffix: str) -> str:
        if chart_type == "pie":
            return f"{{b}}: {prefix}{{c}}{suffix} ({{d}}%)"
        return f"{{b}}: {prefix}{{c}}{suffix}"

    def _empty_chart_config(self) -> Dict[str, Any]:
        return {
            "series": [{
                "type": "pie",
                "data": [{"value": 1, "name": "No Data"}],
                "label": {"show": True, "formatter": "No data available"},
                "itemStyle": {"color": "#3f3f46"},
            }]
        }

    @staticmethod
    def _overall_margin(df: pd.DataFrame) -> Optional[float]:
        """Profit as a share of the sales it came from. An average of each product's margin would count a ₹20 item like a ₹40,000 one."""
        if not {"total_profit", "total_sales"} <= set(df.columns):
            return None
        known = df[df["total_profit"].notna()]
        sold = float(known["total_sales"].sum())
        return 100.0 * float(known["total_profit"].sum()) / sold if sold > 0 else None

    def _generate_kpi_cards(self, rows: List[Dict[str, Any]], currency: str = "INR") -> List[Dict[str, Any]]:
        if not rows:
            return []

        df = pd.DataFrame(rows)
        num_cols = df.select_dtypes(include=["number"]).columns.tolist()
        kpi_cards: List[Dict[str, Any]] = []

        for col in num_cols[:6]:
            values = df[col].dropna()
            if values.empty:
                continue

            total = float(values.sum())
            avg = float(values.mean())
            count = len(values)
            col_lower = col.lower()
            if "gst_rate" in col_lower or "tax_rate" in col_lower or col_lower == "invoices":
                continue  # slabs have no useful average, and a bill with two slabs would be counted twice

            if self._is_percentage_column(col):
                card_type, icon = "profit", "📈"
                overall = self._overall_margin(df) if "margin" in col_lower else None
                display_value = f"{avg if overall is None else overall:.1f}%"
                subtitle = f"Average across {count} records" if overall is None else f"Profit ÷ sales of {count} items"
            elif self._is_monetary_column(col):
                if "gst" in col_lower or "tax" in col_lower:
                    card_type, icon = "tax", "🧾"
                elif "profit" in col_lower:
                    card_type, icon = "profit", "📈"
                else:
                    card_type, icon = "revenue", "💰"
                if any(k in col_lower for k in ("unit_price", "selling_price", "mrp", "avg_price", "price")) and count > 1:
                    display_value = self._format_currency(avg, currency)
                    subtitle = f"Avg across {count} items"
                else:
                    display_value = self._format_currency(total, currency)
                    subtitle = f"Total across {count} items (Avg: {self._format_currency(avg, currency)})"
            elif any(kw in col_lower for kw in ["stock", "quantity", "qty", "inventory", "reorder", "units"]):
                card_type, icon = "stock", "📦"
                display_value = f"{int(round(total)):,}"
                subtitle = f"Total across {count} items (Avg: {avg:,.1f})"
            else:
                card_type, icon = "metric", "📊"
                display_value = f"{total:,.2f}" if abs(total - round(total)) >= 1e-6 else f"{int(round(total)):,}"
                subtitle = f"Avg: {avg:,.2f} × {count} records"

            kpi_cards.append({
                "id": col,
                "title": col.replace("_", " ").title(),
                "value": display_value,
                "subtitle": subtitle,
                "type": card_type,
                "icon": icon,
                "trend": "up" if avg > 0 else "neutral",
            })

        return kpi_cards

    def _generate_insights(self, rows: List[Dict[str, Any]], question: str, currency: str = "INR") -> List[str]:
        if not rows:
            return ["No data available for analysis."]

        df = pd.DataFrame(rows)
        num_cols = df.select_dtypes(include=["number"]).columns.tolist()
        cat_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
        insights: List[str] = []

        display_cat = self._pick_display_category(cat_cols)
        q_lower = question.lower()

        if display_cat and num_cols:
            cat_col = display_cat
            num_col = self._pick_primary_metric(df, num_cols, question)

            valid_series = df[num_col].dropna()
            if not valid_series.empty:
                is_lowest_q = any(k in q_lower for k in [
                    "least", "lowest", "worst", "bottom", "cheapest", "slowest",
                    "kam", "sasta", "सबसे कम", "कम बिक", "सबसे सस्ता",
                ])

                def _build_detail_suffix(row_idx: Any) -> str:
                    details: List[str] = []
                    for extra_c in num_cols:
                        if extra_c == num_col:
                            continue
                        val = df.loc[row_idx, extra_c]
                        if pd.notna(val):
                            label = extra_c.replace("_", " ")
                            details.append(f"{label}: {self._format_metric_value(float(val), extra_c, currency)}")
                    for extra_s in df.columns:
                        if "date" in extra_s.lower():
                            dval = df.loc[row_idx, extra_s]
                            if pd.notna(dval):
                                details.append(f"last date: {dval}")
                            break
                    return f" ({', '.join(details[:3])})" if details else ""

                is_lowest_q = is_lowest_q or "low stock" in q_lower or "low-stock" in q_lower
                if is_lowest_q:
                    min_idx = valid_series.idxmin()
                    min_item = df.loc[min_idx, cat_col]
                    min_value = float(df.loc[min_idx, num_col])
                    formatted_min = self._format_metric_value(min_value, num_col, currency)
                    insights.append(
                        f"Direct Answer (Lowest): **{min_item}** — {num_col.replace('_', ' ')}: {formatted_min}{_build_detail_suffix(min_idx)}"
                    )

                top_idx = valid_series.idxmax()
                top_item = df.loc[top_idx, cat_col]
                top_value = float(df.loc[top_idx, num_col])
                total_sum = float(valid_series.sum())
                share = f" ({(top_value / total_sum * 100):.1f}% of total)" if total_sum > 0 and len(df) > 1 and not self._is_percentage_column(num_col) else ""
                formatted_top = self._format_metric_value(top_value, num_col, currency)
                if is_lowest_q:
                    pass
                elif len(df) == 1:
                    insights.append(f"Summary: **{top_item}** — {num_col.replace('_', ' ')}: {formatted_top}{_build_detail_suffix(top_idx)}")
                else:
                    prefix = "Direct Answer (Highest)" if any(k in q_lower for k in ["most", "top", "best", "highest", "expensive", "सबसे ज्यादा", "सबसे महंगा"]) else "Top performer"
                    insights.append(f"{prefix}: **{top_item}** with {formatted_top}{share}{_build_detail_suffix(top_idx)}")

            # The shelf count against the shop's own reorder level. "safety_stock" is not a shelf count, and 10 is not low for every item.
            stock_col = next((c for c in num_cols if c.lower() in ("stock", "current_stock")), None)
            if stock_col:
                low_stock = df[df[stock_col] <= (df["reorder_level"] if "reorder_level" in df.columns else 0)]
                if not low_stock.empty:
                    items = low_stock[cat_col].tolist()[:3]
                    insights.append(f"Low stock alert: {len(low_stock)} {'item needs' if len(low_stock) == 1 else 'items need'} reorder — {', '.join(map(str, items))}")

        margin_cols = [c for c in num_cols if ("margin" in c.lower() or "profit" in c.lower()) and "gst" not in c.lower() and "tax" not in c.lower()]
        margin_cols = [c for c in margin_cols if self._is_percentage_column(c)]  # rupees are never shown as a percentage
        overall = self._overall_margin(df)
        if overall is not None:
            insights.append(f"Overall **margin: {overall:.1f}%** (profit ÷ sales of these {len(df)} items)")
        elif margin_cols and not df[margin_cols[0]].dropna().empty:
            avg_margin = float(df[margin_cols[0]].dropna().mean())
            health = "healthy" if avg_margin > 20 else "moderate" if avg_margin > 10 else "low"
            insights.append(f"Average **margin: {avg_margin:.1f}%** ({health})")

        gst_cols = [c for c in num_cols if ("gst" in c.lower() or "tax" in c.lower()) and "taxable" not in c.lower() and not self._is_percentage_column(c)]
        gst_cols.sort(key=lambda c: c.lower() != "total_gst")
        if gst_cols and not df[gst_cols[0]].dropna().empty:
            total_tax = float(df[gst_cols[0]].dropna().sum())
            insights.append(f"Total GST/Tax: {self._format_currency(total_tax, currency)}")

        date_cols = [c for c in df.columns if "date" in c.lower() or "month" in c.lower()]
        # Only a plain time series has a trend. Products that happen to carry a date each do not.
        other_text = [c for c in cat_cols if c not in date_cols]
        if date_cols and num_cols and not other_text and df[date_cols[0]].is_unique:
            df_sorted = df.sort_values(date_cols[0])
            unit = "months" if "month" in date_cols[0].lower() else "days"
            if unit == "months":
                df_sorted = df_sorted.iloc[1:-1]  # the first and the running month are usually part months
            span = 7 if len(df_sorted) >= 14 else 3 if len(df_sorted) >= 6 else 0  # two stretches that do not share a day
            recent = float(df_sorted.tail(span)[num_cols[0]].mean()) if span else 0.0
            older = float(df_sorted.head(span)[num_cols[0]].mean()) if span else 0.0
            if older > 0:
                change = ((recent - older) / older) * 100
                direction = "Growing" if change >= 0 else "Declining"
                insights.append(
                    f"{direction} **{abs(change):.1f}%**: last {span} {unit} against the first {span} "
                    f"(recent avg: {self._format_metric_value(recent, num_cols[0], currency)})"
                )

        if not insights:
            if len(df) > 1:
                insights.append(f"Analyzed **{len(df)} records** from your dataset.")
            if num_cols and not df[num_cols[0]].dropna().empty:
                total_val = float(df[num_cols[0]].dropna().sum())
                label = num_cols[0].replace("_", " ")
                if len(df) > 1 and not label.startswith("total "):
                    label = f"total {label}"
                insights.append(f"{label[0].upper()}{label[1:]}: {self._format_metric_value(total_val, num_cols[0], currency)}")

        return insights[:3]

    def _export_pdf_fpdf(self, pdf_path: Path, df: pd.DataFrame, question: str, currency: str, kpis: List[Dict[str, Any]], insights: List[str]) -> None:
        """Pure-Python PDF export using fpdf2 (zero external DLL dependencies on Windows)."""
        from fpdf import FPDF

        def ascii_safe(text: str) -> str:
            return str(text).replace("₹", "Rs.").encode("latin-1", errors="replace").decode("latin-1")

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 10, "Dukaan Sarthi Business Report", new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, ascii_safe(f"Question: {question}"), new_x="LMARGIN", new_y="NEXT")
        pdf.cell(0, 6, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)

        if kpis:
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 8, "Key Metrics", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
            for kpi in kpis:
                pdf.cell(0, 6, ascii_safe(f"- {kpi['title']}: {kpi['value']} ({kpi['subtitle']})"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)

        if insights:
            pdf.set_font("Helvetica", "B", 12)
            pdf.set_x(pdf.l_margin)
            pdf.cell(pdf.epw, 8, "Insights", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
            for item in insights:
                clean_item = item.replace("**", "")
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(pdf.epw, 6, ascii_safe(f"* {clean_item}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(3)

        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Data Preview", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "B", 8)
        cols = list(df.columns)[:6]
        col_w = max(25, int(180 / max(len(cols), 1)))
        for c in cols:
            pdf.cell(col_w, 6, ascii_safe(c[:18]), border=1)
        pdf.ln()

        pdf.set_font("Helvetica", "", 8)
        for _, row in df.head(40).iterrows():
            for c in cols:
                val = row[c]
                txt = "" if pd.isna(val) else str(val)[:18]
                pdf.cell(col_w, 6, ascii_safe(txt), border=1)
            pdf.ln()

        pdf.output(str(pdf_path))

    def _export_data(
        self,
        rows: List[Dict[str, Any]],
        export_format: Literal["pdf", "xlsx", "csv"],
        question: str,
        currency: str = "INR",
    ) -> str:
        if not rows:
            raise ValueError("No data to export")

        df = pd.DataFrame(rows)
        for col in df.select_dtypes("float").columns:  # 1.8599999999999994 is 1.86; the books keep whole paise
            df[col] = df[col].round(2 if self._is_monetary_column(str(col)) or self._is_percentage_column(str(col)) else 3)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        if export_format in ("csv", "xlsx"):
            def literal(value):
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    return "'" + value
                return value
            df = df.apply(lambda column: column.map(literal))
            df.columns = [literal(c) for c in df.columns]
        base_name = f"export_{timestamp}"

        if export_format == "csv":
            path = self.export_dir / f"{base_name}.csv"
            df.to_csv(path, index=False)
            return str(path)

        if export_format == "xlsx":
            path = self.export_dir / f"{base_name}.xlsx"
            with pd.ExcelWriter(path, engine="openpyxl") as writer:
                df.to_excel(writer, sheet_name="Data", index=False)
                # I1: Apply Indian number format on monetary columns in Excel sheet
                ws = writer.sheets["Data"]
                for col_idx, col_name in enumerate(df.columns, start=1):
                    if self._is_monetary_column(str(col_name)):
                        for row_idx in range(2, len(df) + 2):
                            ws.cell(row=row_idx, column=col_idx).number_format = '"₹"##,##0.00'
                insights = self._generate_insights(rows, question, currency)
                pd.DataFrame({"Insights": insights}).to_excel(writer, sheet_name="Insights", index=False)
                kpis = self._generate_kpi_cards(rows, currency)
                pd.DataFrame(kpis).to_excel(writer, sheet_name="KPIs", index=False)
            return str(path)

        if export_format == "pdf":
            pdf_path = self.export_dir / f"{base_name}.pdf"
            insights = self._generate_insights(rows, question, currency)
            kpis = self._generate_kpi_cards(rows, currency)
            try:
                from weasyprint import HTML
                html_content = self._generate_report_html(rows, question, currency)
                HTML(string=html_content).write_pdf(str(pdf_path))
                return str(pdf_path)
            except Exception:
                self._export_pdf_fpdf(pdf_path, df, question, currency, kpis, insights)
                return str(pdf_path)

        raise ValueError(f"Unsupported export format: {export_format}")

    def _generate_report_html(self, rows: List[Dict[str, Any]], question: str, currency: str) -> str:
        df = pd.DataFrame(rows)
        symbol = self._get_currency_symbol(currency)
        insights = self._generate_insights(rows, question, currency)
        kpis = self._generate_kpi_cards(rows, currency)

        parts = [
            "<!DOCTYPE html><html><head><meta charset='UTF-8'><title>Dukaan Sarthi Report</title>",
            "<style>body{font-family:sans-serif;margin:40px;color:#18181b}table{width:100%;border-collapse:collapse}th,td{padding:8px;border-bottom:1px solid #e4e4e7;text-align:left}</style>",
            f"</head><body><h1>Dukaan Sarthi Report</h1><p><strong>Question:</strong> {html.escape(question)}</p>",
        ]
        for kpi in kpis:
            parts.append(f"<div><strong>{html.escape(kpi['title'])}:</strong> {html.escape(str(kpi['value']))}</div>")
        for ins in insights:
            parts.append(f"<p>{html.escape(ins)}</p>")
        parts.append("<table><thead><tr>")
        for col in df.columns:
            parts.append(f"<th>{html.escape(col.replace('_', ' ').title())}</th>")
        parts.append("</tr></thead><tbody>")
        for _, row in df.head(50).iterrows():
            parts.append("<tr>")
            for col in df.columns:
                val = row[col]
                if pd.isna(val):
                    cell = "—"
                elif isinstance(val, (int, float)) and self._is_monetary_column(col):
                    cell = f"{symbol}{float(val):,.2f}"
                else:
                    cell = str(val)
                parts.append(f"<td>{html.escape(cell)}</td>")
            parts.append("</tr>")
        parts.append("</tbody></table></body></html>")
        return "".join(parts)

    def generate_insights(
        self,
        rows: List[Dict[str, Any]],
        question: str,
        currency: str = "INR",
        export_format: Literal["none", "pdf", "xlsx", "csv"] = "none",
    ) -> InsightResult:
        chart_type = self._detect_chart_type(rows, question)
        chart_spec = self._generate_echarts_config(rows, chart_type, question, currency)
        kpi_cards = self._generate_kpi_cards(rows, currency)
        insights = self._generate_insights(rows, question, currency)

        export_path = None
        if export_format != "none":
            export_path = self._export_data(rows, export_format, question, currency)

        return InsightResult(
            chart_spec=chart_spec,
            kpi_cards=kpi_cards,
            insights=insights,
            export_path=export_path,
        )


def create_insight_skill(export_dir: str = "./exports") -> InsightAndExportSkill:
    return InsightAndExportSkill(export_dir)
