"""
Phase 9 A3: Honest Ollama Local Reachability Check.
Probes 127.0.0.1:11434 (Ollama). Never fakes hybrid numbers if Ollama is absent.
Writes results/ollama_hybrid.json.
"""

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    reachable = False
    models = []
    err = None
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            reachable = True
            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
    except Exception as exc:
        err = str(exc)

    out = {
        "status": "REACHABLE" if reachable else "NOT VERIFIED",
        "ollama_reachable": reachable,
        "models_available": models,
        "error": err,
        "repro_commands": [
            "ollama serve",
            "ollama pull qwen2.5-coder:3b",
            "backend\\.venv\\Scripts\\python.exe scripts\\eval_nl2sql.py --hybrid",
        ],
    }
    res_dir = ROOT / "results"
    res_dir.mkdir(exist_ok=True)
    (res_dir / "ollama_hybrid.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
