"""
Phase 9 A2: Deterministic Perturbation Robustness Evaluation on the 100 dev questions.
Applies typos, casing, extra whitespace, fillers ('bhai', 'please', 'yaar'), punctuation,
and roman-Hindi spelling variants; compares actual SQL execution result against baseline.
Writes results/nl2sql_perturbation.json.
"""

import json
import os
import random
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

ROMAN_VARIANTS = {
    "mahine": "maheene",
    "udhaar": "udhar",
    "sabse": "sabsay",
    "zyada": "jyada",
    "bikri": "bikrii",
    "mehenga": "mehanga",
    "batao": "bataoo",
    "dikhao": "dikhaoo",
    "pichle": "pichhle",
    "kiska": "kiskaa",
}


def _apply_typo(text: str, rng: random.Random) -> str:
    words = text.split()
    cands = [i for i, w in enumerate(words) if len(w) >= 5 and w.isalpha()]
    if not cands:
        return text
    idx = rng.choice(cands)
    w = words[idx]
    pos = rng.randint(1, len(w) - 3)
    # adjacent transposition
    w_mut = w[:pos] + w[pos + 1] + w[pos] + w[pos + 2 :]
    words[idx] = w_mut
    return " ".join(words)


def _apply_roman_variant(text: str) -> str:
    out = text
    for src, dst in ROMAN_VARIANTS.items():
        out = re.sub(rf"\b{src}\b", dst, out, flags=re.IGNORECASE)
    if out == text:
        out = text.replace("sales", "sels")
    return out


def perturb_question(q: str, kind: str, rng: random.Random) -> str:
    if kind == "casing":
        return q.upper() if rng.random() < 0.5 else q.title()
    if kind == "spaces":
        return "  " + re.sub(r"\s+", "   ", q.strip()) + "  "
    if kind == "fillers":
        filler = rng.choice(["bhai ", "please ", "yaar ", "ji "])
        tail = rng.choice([" please", " bhai", " na"])
        return f"{filler}{q}{tail}"
    if kind == "punctuation":
        return f"{q}??!!"
    if kind == "roman_variant":
        return _apply_roman_variant(q)
    if kind == "typo":
        return _apply_typo(q, rng)
    return q


def main() -> None:
    rng = random.Random(42)
    eval_path = BACKEND_DIR / "tests" / "nl2sql_eval.jsonl"
    cases = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    tmp = tempfile.mkdtemp(prefix="dukaan_a2_")
    os.environ["DUKAAN_DATA_DIR"] = tmp
    os.environ["DUKAAN_DB_PATH"] = str(Path(tmp) / "a2.duckdb")
    os.environ["DUKAAN_DISABLE_OS_HOOKS"] = "1"
    import main as backend_main
    backend_main.RUNTIME_DIR = Path(tmp)

    kinds = ("casing", "spaces", "fillers", "punctuation", "roman_variant", "typo")
    by_kind = defaultdict(lambda: {"identical": 0, "total": 0})
    mismatches = []

    with TestClient(backend_main.app, headers={"X-Dukaan-Token": backend_main.LAUNCH_TOKEN}) as client:
        tbl = client.post("/api/sample-datasets/load", json={"filename": "supermart_2yr_sales.csv"}).json()["table_name"]
        baselines = {}
        for c in cases:
            r = client.post("/api/nl2sql", json={"question": c["question"], "active_tables": [tbl]})
            b = r.json()
            baselines[c["id"]] = (r.status_code, b.get("rows", []), b.get("sql", ""))

        for c in cases:
            b_status, b_rows, b_sql = baselines[c["id"]]
            for kind in kinds:
                pq = perturb_question(c["question"], kind, rng)
                r = client.post("/api/nl2sql", json={"question": pq, "active_tables": [tbl]})
                pb = r.json()
                p_status, p_rows, p_sql = r.status_code, pb.get("rows", []), pb.get("sql", "")
                same = (p_status == b_status) and (p_rows == b_rows)
                by_kind[kind]["total"] += 1
                if same:
                    by_kind[kind]["identical"] += 1
                else:
                    if len(mismatches) < 30:
                        mismatches.append({
                            "id": c["id"],
                            "kind": kind,
                            "orig": c["question"],
                            "perturbed": pq,
                            "orig_status": b_status,
                            "pert_status": p_status,
                            "orig_sql": b_sql,
                            "pert_sql": p_sql,
                        })

    tot_id = sum(v["identical"] for v in by_kind.values())
    tot_n = sum(v["total"] for v in by_kind.values())
    summary_by_kind = {
        k: {**v, "identical_pct": round(v["identical"] / max(1, v["total"]) * 100.0, 1)}
        for k, v in by_kind.items()
    }
    out = {
        "seed": 42,
        "base_questions": len(cases),
        "total_perturbations": tot_n,
        "identical_answers": tot_id,
        "identical_pct": round(tot_id / max(1, tot_n) * 100.0, 1),
        "by_perturbation_kind": summary_by_kind,
        "sample_mismatches": mismatches,
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "nl2sql_perturbation.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"PERTURBATION IDENTICAL RATE: {tot_id}/{tot_n} ({out['identical_pct']}%)")
    print("BY KIND:", json.dumps(summary_by_kind, indent=2))


if __name__ == "__main__":
    main()
