#!/usr/bin/env bash
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${REPO_ROOT}/backend/.venv/bin/python"
if [ ! -x "$PY" ]; then PY="python3"; fi

cd "${REPO_ROOT}/desktop"
npm run lint
npm run build:web
npm run build:electron

cd "${REPO_ROOT}"
"$PY" scripts/generate_demo_data.py --seed 42 --rows 200 --out /tmp/dukaan_demo_chk.csv
"$PY" -m pytest backend/tests/ -v --tb=short
for s in check_ollama.py eval_forecast.py eval_perturbation.py eval_intent.py check_electron_security.py scan_urls.py scan_secrets.py bench_profiles.py bench_shell.py audit_deps.py gen_third_party_notices.py sync_eval.py render_dossier_pdf.py; do
  "$PY" "scripts/${s}"
done
echo "=== verify_all.sh PASSED CLEANLY ==="
