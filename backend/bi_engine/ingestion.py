"""
Data Ingestion Skill - Clean and load messy small-business spreadsheets into local DuckDB.
Handles Excel, CSV, and Tally exports with auto-detection of headers, currency normalization, etc.
"""

import csv
import datetime
import decimal
import logging
import math
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import pandas as pd

logger = logging.getLogger(__name__)


# Live views of the shop's own bills and stock (live_analytics.py). An uploaded file may not replace them.
RESERVED_TABLES = ("shop_sales", "shop_stock")


def sanitize_identifier(name: str, fallback: str = "data") -> str:
    """Sanitize a string into a safe DuckDB SQL identifier."""
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "_", str(name or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_").lower()
    if not cleaned:
        cleaned = fallback
    if not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = f"t_{cleaned}"
    return cleaned


def to_json_safe(value: Any) -> Any:
    """Convert pandas/numpy/decimal/date values into strict JSON-serializable Python primitives."""
    if value is None:
        return None
    if isinstance(value, (bool,)):
        return value
    if isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, decimal.Decimal):
        f = float(value)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(value, (pd.Timestamp, datetime.datetime, datetime.date)):
        if pd.isna(value):
            return None
        return value.strftime("%Y-%m-%d") if not isinstance(value, datetime.datetime) or (value.hour == 0 and value.minute == 0 and value.second == 0) else value.isoformat()
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    if isinstance(value, dict):
        return {str(k): to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_safe(v) for v in value]
    if hasattr(value, "item"):
        return to_json_safe(value.item())
    return str(value)


def normalize_records(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize a list of row dicts so every value is JSON-safe."""
    return [{k: to_json_safe(v) for k, v in row.items()} for row in records]


@dataclass
class IngestionResult:
    table_name: str
    row_count: int
    columns: List[Dict[str, str]]
    sample_rows: List[Dict[str, Any]]
    health_report: Optional[Dict[str, Any]] = None


class DataIngestionSkill:
    """Skill for ingesting CSV, Excel, and Tally export files into DuckDB."""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(db_path)
        self._apply_security_config()

    def _apply_security_config(self) -> None:
        """Disable external file/network access inside SQL and lock DuckDB configuration (Phase 10 B1)."""
        mem_limit = os.getenv("DUKAAN_DUCKDB_MEM_LIMIT", "512MB")
        threads = max(1, int(os.getenv("DUKAAN_DUCKDB_THREADS", "2")))
        try:
            self.conn.execute(f"SET memory_limit='{mem_limit}';")
            self.conn.execute(f"SET threads={threads};")
            self.conn.execute("SET enable_external_access=false;")
            self.conn.execute("SET allow_unsigned_extensions=false;")
            self.conn.execute("SET lock_configuration=true;")
        except Exception as e:
            logger.warning(f"Could not apply full DuckDB isolation config: {e}")

    def detect_header_row(self, df: pd.DataFrame, max_check: int = 10) -> int:
        """Auto-detect the header row by finding the row with most non-null unique string labels."""
        best_row = 0
        best_score = -1.0

        for i in range(min(max_check, len(df))):
            row = df.iloc[i]
            non_null_vals = [v for v in row.tolist() if pd.notna(v) and str(v).strip() != ""]
            non_null = len(non_null_vals)
            if non_null == 0:
                continue
            unique_ratio = len(set(str(v).strip().lower() for v in non_null_vals)) / non_null
            # Prefer rows that contain text labels rather than pure numbers
            alpha_count = sum(1 for v in non_null_vals if re.search(r"[a-zA-Z]", str(v)))
            alpha_bonus = 1.0 + (alpha_count / non_null)
            score = non_null * unique_ratio * alpha_bonus

            if score > best_score:
                best_score = score
                best_row = i

        return best_row

    def _detect_csv_header_row(self, file_path: str, encoding: str, max_check: int = 12) -> int:
        """Inspect raw CSV rows via csv.reader so jagged Tally banners before headers never fail."""
        rows: List[List[str]] = []
        with open(file_path, "r", encoding=encoding, errors="replace", newline="") as f:
            reader = csv.reader(f)
            for idx, row in enumerate(reader):
                if idx >= max_check:
                    break
                rows.append(row)

        if not rows:
            return 0
        max_cols = max((len(r) for r in rows), default=1)
        padded = [r + [None] * (max_cols - len(r)) for r in rows]
        probe_df = pd.DataFrame(padded)
        return self.detect_header_row(probe_df, max_check=max_check)

    def clean_column_name(self, name: str) -> str:
        """Clean column name to be DuckDB-compatible."""
        if pd.isna(name):
            return "unnamed_col"
        cleaned = str(name).strip()
        cleaned = re.sub(r"[^\w\s]", "_", cleaned)
        cleaned = re.sub(r"\s+", "_", cleaned)
        cleaned = re.sub(r"_+", "_", cleaned).strip("_").lower()
        if cleaned and not (cleaned[0].isalpha() or cleaned[0] == "_"):
            cleaned = f"col_{cleaned}"
        return cleaned or "unnamed_col"

    def clean_currency_value(self, val: Any) -> Any:
        """Strip currency symbols (₹, $, ,) and convert to float."""
        if pd.isna(val):
            return None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)

        val_str = str(val).strip()
        if not val_str:
            return None
        # Remove currency symbols, spaces, and thousands/European separators cleanly
        cleaned = re.sub(r"[₹$€£¥\s]", "", val_str)
        if cleaned.startswith("(") and cleaned.endswith(")"):
            cleaned = "-" + cleaned[1:-1]

        # Handle European comma decimal like "50,00" vs thousands "1,200.50"
        if "," in cleaned and "." not in cleaned:
            parts = cleaned.split(",")
            if len(parts) == 2 and len(parts[1]) == 2:
                cleaned = f"{parts[0]}.{parts[1]}"
            else:
                cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", "")

        try:
            return float(cleaned)
        except ValueError:
            return val_str

    def normalize_date(self, val: Any) -> Any:
        """Normalize date formats (including Excel serial numbers) to ISO YYYY-MM-DD."""
        if pd.isna(val):
            return None
        if isinstance(val, (pd.Timestamp, datetime.datetime, datetime.date)):
            return val.strftime("%Y-%m-%d")

        # Excel 1900-epoch serial dates (approx years 1954..2119)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and 20000 <= float(val) <= 80000:
            try:
                return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(round(float(val))))).strftime("%Y-%m-%d")
            except Exception:
                pass

        val_str = str(val).strip()
        if not val_str:
            return None
        if re.fullmatch(r"\d{5}(?:\.0+)?", val_str):
            num = float(val_str)
            if 20000 <= num <= 80000:
                return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=int(round(num)))).strftime("%Y-%m-%d")

        date_formats = [
            "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y",
            "%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d",
            "%d/%m/%y", "%d-%m-%y",
            "%b %d, %Y", "%d %b %Y",
        ]
        for fmt in date_formats:
            try:
                return pd.to_datetime(val_str, format=fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue

        try:
            return pd.to_datetime(val_str, dayfirst=True).strftime("%Y-%m-%d")
        except Exception:
            return val_str

    def _count_unparseable_dates(self, values: pd.Series) -> int:
        """Count date strings that normalize_date cannot turn into a real date (day-first, like storage)."""
        parsed = pd.to_datetime(values, format="mixed", dayfirst=True, errors="coerce", utc=True)
        # Leftovers may still be valid Excel serials, which only normalize_date understands.
        leftovers = values[parsed.isna()].map(self.normalize_date)
        return int(pd.to_datetime(leftovers, format="%Y-%m-%d", errors="coerce").isna().sum())

    def infer_and_convert_types(self, df: pd.DataFrame) -> pd.DataFrame:
        """Infer and convert numeric/currency and date columns cleanly."""
        df = df.copy()

        for col in df.columns:
            # Fast path: columns already parsed as numeric (except date columns that might hold Excel serial dates)
            if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col]) and "date" not in col.lower():
                continue

            sample = df[col].dropna().head(25)
            if len(sample) == 0:
                continue

            # Skip columns that are clearly dates before trying numeric conversion
            date_count = 0
            for v in sample:
                if isinstance(v, (pd.Timestamp, datetime.datetime, datetime.date)):
                    date_count += 1
                elif isinstance(v, (int, float)) and not isinstance(v, bool) and 20000 <= float(v) <= 80000 and "date" in col.lower():
                    date_count += 1
                elif isinstance(v, str):
                    s = v.strip()
                    if re.fullmatch(r"\d{5}(?:\.0+)?", s) and 20000 <= float(s) <= 80000 and "date" in col.lower():
                        date_count += 1
                    elif re.search(r"^\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}$", s) or re.search(r"[a-zA-Z]{3}", s):
                        for fmt in ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%y", "%d-%m-%y", "%b %d, %Y", "%d %b %Y"]:
                            try:
                                pd.to_datetime(s, format=fmt)
                                date_count += 1
                                break
                            except ValueError:
                                continue

            if date_count / len(sample) > 0.5:
                # Vectorized ISO fast-path, falling back per element only for unparsed non-nulls
                iso_parsed = pd.to_datetime(df[col], format="%Y-%m-%d", errors="coerce")
                out_dates = iso_parsed.dt.strftime("%Y-%m-%d")
                needs_fallback = df[col].notna() & iso_parsed.isna()
                if needs_fallback.any():
                    out_dates = out_dates.astype(object)
                    out_dates.loc[needs_fallback] = df.loc[needs_fallback, col].apply(self.normalize_date)
                df[col] = out_dates.where(df[col].notna(), None)
                continue

            cleaned_sample = sample.apply(self.clean_currency_value)
            numeric_count = sum(1 for v in cleaned_sample if isinstance(v, (int, float)))
            if numeric_count / len(sample) > 0.7:
                coerced = pd.to_numeric(df[col].apply(self.clean_currency_value), errors="coerce")
                # Keep integer dtype when all non-null numbers are exact whole integers
                non_null = coerced.dropna()
                if len(non_null) > 0 and (non_null % 1 == 0).all() and (not df[col].dropna().astype(str).str.contains(r"\.", regex=True).any()):
                    df[col] = coerced.astype("Int64")
                else:
                    df[col] = coerced.astype("float64")
                continue

        return df

    def ingest_file(
        self,
        file_path: str,
        table_name: Optional[str] = None,
        sheet_name: Optional[str] = None
    ) -> IngestionResult:
        """Ingest a CSV, Excel, or Tally export file into DuckDB."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        safe_table = sanitize_identifier(table_name if table_name else path.stem, fallback="dataset")
        if safe_table in RESERVED_TABLES:
            safe_table = f"{safe_table}_import"
        suffix = path.suffix.lower()

        if suffix == ".csv":
            if path.stat().st_size == 0:
                raise ValueError(f"CSV file is empty (0 bytes): {path.name}")
            df = None
            last_err: Optional[Exception] = None
            for encoding in ["utf-8-sig", "utf-8", "cp1252", "latin-1"]:
                try:
                    header_row = self._detect_csv_header_row(str(path), encoding)
                    df = pd.read_csv(str(path), encoding=encoding, header=header_row)
                    break
                except (UnicodeDecodeError, pd.errors.EmptyDataError) as e:
                    last_err = e
                    continue
            if df is None:
                raise ValueError(f"Could not read CSV file '{path.name}': {last_err or 'empty or malformed CSV'}")

        elif suffix in (".xlsx", ".xls"):
            target_sheet: Any = sheet_name if sheet_name else 0
            probe_df = pd.read_excel(str(path), sheet_name=target_sheet, header=None)
            header_row = self.detect_header_row(probe_df)
            df = pd.read_excel(str(path), sheet_name=target_sheet, header=header_row)
        else:
            raise ValueError(f"Unsupported file format '{suffix}'. Please select a .csv, .xlsx, or .xls file.")

        # Drop completely empty rows/columns before naming
        pre_rows = len(df)
        df = df.dropna(how="all").dropna(axis=1, how="all")
        dropped_empty_rows = pre_rows - len(df)
        if df.empty:
            raise ValueError("No data rows found in file after removing blank rows.")

        # Clean and deduplicate column names
        raw_cols = [self.clean_column_name(c) for c in df.columns]
        cols_series = pd.Series(raw_cols)
        for dup in cols_series[cols_series.duplicated()].unique():
            dup_indices = cols_series[cols_series == dup].index.tolist()
            for i, idx in enumerate(dup_indices[1:], 1):
                cols_series[idx] = f"{dup}_{i}"
        df.columns = cols_series.tolist()

        # Infer and convert types
        # Capture raw non-empty date strings before conversion to detect bad dates
        date_cols_pre = [c for c in df.columns if any(k in c.lower() for k in ("date", "bill_date", "order_date", "created_at"))]
        bad_date_count = 0
        for dc in date_cols_pre:
            raw_non_null = df[dc].dropna().astype(str).str.strip()
            raw_non_null = raw_non_null[raw_non_null != ""]
            if not raw_non_null.empty:
                bad_date_count += self._count_unparseable_dates(raw_non_null)

        df = self.infer_and_convert_types(df)
        df = df.dropna(how="all")

        if df.empty:
            raise ValueError("No data found after cleaning")

        duplicate_rows = int(df.duplicated().sum())
        stock_cols = [c for c in df.columns if any(k in c.lower() for k in ("stock", "qty_in_hand", "inventory"))]
        negative_stock_rows = 0
        for sc in stock_cols:
            if pd.api.types.is_numeric_dtype(df[sc]):
                negative_stock_rows += int((df[sc] < 0).sum())

        price_cols = [c for c in df.columns if any(k in c.lower() for k in ("unit_price", "selling_price", "price", "mrp"))]
        missing_price_rows = 0
        if price_cols:
            pc = price_cols[0]
            missing_price_rows = int(df[pc].isna().sum())
            if pd.api.types.is_numeric_dtype(df[pc]):
                missing_price_rows += int((df[pc] <= 0).sum())

        warnings: List[str] = []
        if duplicate_rows > 0:
            warnings.append(f"{duplicate_rows} duplicate rows found")
        if negative_stock_rows > 0:
            warnings.append(f"{negative_stock_rows} rows with negative stock")
        if missing_price_rows > 0:
            warnings.append(f"{missing_price_rows} rows with missing/zero price")
        if bad_date_count > 0:
            warnings.append(f"{bad_date_count} unparseable date values")

        health_report = {
            "duplicate_rows": duplicate_rows,
            "negative_stock_rows": negative_stock_rows,
            "missing_price_rows": missing_price_rows,
            "bad_date_rows": bad_date_count,
            "dropped_empty_rows": dropped_empty_rows,
            "warnings": warnings,
            "status": "warnings" if warnings else "clean",
        }

        temp_name = f"temp_{safe_table}"
        self.conn.register(temp_name, df)
        try:
            self.conn.execute(f'CREATE OR REPLACE TABLE "{safe_table}" AS SELECT * FROM "{temp_name}"')
        finally:
            try:
                self.conn.unregister(temp_name)
            except Exception:
                pass

        columns_info: List[Dict[str, str]] = []
        for col in df.columns:
            dtype = str(df[col].dtype).lower()
            if "int" in dtype:
                col_type = "INTEGER"
            elif "float" in dtype:
                col_type = "DOUBLE"
            elif "bool" in dtype:
                col_type = "BOOLEAN"
            elif "datetime" in dtype or "date" in dtype:
                col_type = "DATE"
            else:
                col_type = "VARCHAR"
            columns_info.append({"name": col, "type": col_type})

        sample_rows = normalize_records(df.head(5).to_dict("records"))

        return IngestionResult(
            table_name=safe_table,
            row_count=len(df),
            columns=columns_info,
            sample_rows=sample_rows,
            health_report=health_report,
        )

    def list_tables(self) -> List[str]:
        """List all tables in the database."""
        result = self.conn.execute("SHOW TABLES").fetchall()
        return [row[0] for row in result]

    def get_table_schema(self, table_name: str) -> List[Dict[str, str]]:
        """Get schema for a specific table."""
        safe_table = sanitize_identifier(table_name)
        result = self.conn.execute(f'DESCRIBE "{safe_table}"').fetchall()
        return [{"name": row[0], "type": row[1]} for row in result]

    def execute_query(self, sql: str) -> List[Dict[str, Any]]:
        """Execute a SQL query via restricted cursor with interrupt timeout and return JSON-safe list of dicts."""
        return self.execute_restricted_query(sql, timeout_s=float(os.getenv("DUKAAN_SQL_TIMEOUT_S", "5.0")))

    def execute_restricted_query(self, sql: str, timeout_s: float = 3.0) -> List[Dict[str, Any]]:
        """
        Execute a validated read-only query on an isolated cursor with statement timeout via DuckDB interrupt().
        DuckDB external access & configuration are locked at connection init.
        """
        cursor = self.conn.cursor()
        timer = threading.Timer(timeout_s, lambda: cursor.interrupt())
        timer.daemon = True
        timer.start()
        try:
            result = cursor.execute(sql).fetchall()
            columns = [desc[0] for desc in cursor.description] if cursor.description else []
        finally:
            timer.cancel()
            try:
                cursor.close()
            except Exception:
                pass
        rows = [dict(zip(columns, row)) for row in result]
        return normalize_records(rows)

    def close(self):
        """Close the database connection."""
        self.conn.close()


def create_ingestion_skill(db_path: str = ":memory:") -> DataIngestionSkill:
    """Factory function to create a DataIngestionSkill instance."""
    return DataIngestionSkill(db_path)
