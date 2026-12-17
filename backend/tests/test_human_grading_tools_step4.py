"""
Step 4: Automated structural tests for human grading scripts & starter files
WITHOUT running interactive grading on real human packs (which remain BLOCKED-ON-HUMAN).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import create_nl_to_sql_skill
import human_review
import human_review_intents


def test_starter_human_files_skip_comments_and_examples():
    q_path = ROOT / "backend" / "tests" / "human_questions.txt"
    i_path = ROOT / "backend" / "tests" / "human_intents.txt"
    assert q_path.exists() and i_path.exists()
    # Starter files contain only # instructions and EXAMPLE: lines until human fills them
    assert human_review.load_questions(q_path) == []
    assert human_review_intents.load_intents(i_path) == []


def test_human_review_evaluators_on_temp_pack(tmp_path: Path):
    q_tmp = tmp_path / "qs.txt"
    q_tmp.write_text("# comment\nEXAMPLE: skip me\ntop 5 selling products\ndrop table supermart_2yr_sales\n", encoding="utf-8")
    qs = human_review.load_questions(q_tmp)
    assert qs == ["top 5 selling products", "drop table supermart_2yr_sales"]

    ing = create_ingestion_skill(str(tmp_path / "hr.duckdb"))
    ing.ingest_file(str(ROOT / "backend" / "sample_data" / "supermart_2yr_sales.csv"), table_name="supermart_2yr_sales")
    nl = create_nl_to_sql_skill(ing)

    ans = human_review.evaluate_single_question(nl, "supermart_2yr_sales", qs[0])
    assert ans["status"] == "answered"
    assert ans["sql"] and ans["samjhao_hinglish"]

    blk = human_review.evaluate_single_question(nl, "supermart_2yr_sales", qs[1])
    assert blk["status"] == "blocked_or_refused"

    r_int = human_review_intents.route_single_utterance("Sharma ji ko 500 udhaar likho")
    assert r_int["intent_type"] == "WRITE"
