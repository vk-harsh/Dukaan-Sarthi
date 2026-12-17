"""
Step 1 Guard Mutation Self-Tests:
Prove scan_secrets, scan_urls, socket outbound-network guard, and SQLGlot/DuckDB guard
actively fail when real violations are planted.
"""

from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import scan_secrets
import scan_urls
from bi_engine.ingestion import create_ingestion_skill
from bi_engine.nl_to_sql import SQLValidationError, create_nl_to_sql_skill
from tests.test_no_outbound_network import _is_loopback_or_private


def test_mutation_scan_secrets_catches_api_key_and_pem_header(tmp_path: Path):
    # Initialize an isolated temp git repo with planted secret & PKCS#8 PEM header
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@local"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)

    f1 = tmp_path / "leak.py"
    f1.write_text('API_KEY = "sk-' + 'AbCdEfGhIjKlMnOpQrStUvWx1234"\n', encoding="utf-8")
    f2 = tmp_path / "key.txt"
    f2.write_text("-----BEGIN " + "PRIVATE KEY-----\nMIIBVAIBADAN\n", encoding="utf-8")
    subprocess.run(["git", "add", "leak.py", "key.txt"], cwd=tmp_path, check=True)

    res = scan_secrets.scan_repo(root=tmp_path)
    assert res["clean"] is False
    patterns = {(h["file"], h["pattern"]) for h in res["secret_hits"]}
    assert ("leak.py", "openai_key") in patterns
    assert ("key.txt", "private_key_pem") in patterns


def test_mutation_scan_urls_catches_external_url(tmp_path: Path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "desktop" / "src").mkdir(parents=True)
    (tmp_path / "desktop" / "src" / "bad.ts").write_text(
        'export const TRACKER = "https://evil-analytics.example.com/collect";\n',
        encoding="utf-8",
    )
    res = scan_urls.scan_urls(root=tmp_path)
    assert len(res["non_loopback_urls"]) == 1
    assert "evil-analytics.example.com" in res["non_loopback_urls"][0]["url"]


def test_mutation_outbound_network_guard_fails_on_public_ip(monkeypatch):
    def guarded_connect(self, address):
        host = address[0] if isinstance(address, tuple) and address else ""
        if not _is_loopback_or_private(host):
            raise AssertionError(f"Outbound non-loopback socket.connect blocked: {address}")

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    s = socket.socket()
    try:
        with pytest.raises(AssertionError, match="Outbound non-loopback"):
            s.connect(("8.8.8.8", 443))
    finally:
        s.close()


@pytest.mark.parametrize(
    "attack_sql",
    [
        "SELECT * FROM read_parquet('C:/secret/sales.parquet')",
        "SELECT * FROM read_json_auto('/etc/passwd')",
        "SELECT getenv('USERPROFILE')",
        "SELECT 1; CALL duckdb_tables()",
        "WITH d AS (DELETE FROM supermart_2yr_sales RETURNING *) SELECT * FROM d",
        "WITH u AS (UPDATE supermart_2yr_sales SET unit_price = 0) SELECT 1",
        "COPY (SELECT * FROM supermart_2yr_sales) TO 'exfil.csv'",
        "CREATE TABLE pwn AS SELECT 1 AS x",
        "INSTALL httpfs; LOAD httpfs;",
        "sElEcT /*bypass*/ * fRoM read_csv('C:\\Windows\\win.ini')",
    ],
)
def test_mutation_sql_guard_blocks_10_fresh_attacks(tmp_path: Path, attack_sql: str):
    ing = create_ingestion_skill(str(tmp_path / "mut.duckdb"))
    ing.ingest_file(str(ROOT / "backend" / "sample_data" / "supermart_2yr_sales.csv"), table_name="supermart_2yr_sales")
    nl = create_nl_to_sql_skill(ing)
    with pytest.raises(SQLValidationError):
        nl._validate_sql(attack_sql)
