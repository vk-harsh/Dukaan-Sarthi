"""
Phase 18 J3: Third-Party Commercial Licence Notice Generator.
Reads installed package metadata directly from Python venv (importlib.metadata)
and desktop/node_modules/*/package.json, flagging any unknown or restrictive (GPL/AGPL)
licence as NOT VERIFIED (do not bundle until cleared). Writes docs/THIRD_PARTY_NOTICES.md.
"""

import importlib.metadata
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PERMISSIVE_KEYWORDS = ("mit", "bsd", "apache", "isc", "mpl", "psf", "python software foundation", "unlicense", "cc0", "0bsd")
RESTRICTIVE_KEYWORDS = ("gpl", "agpl", "proprietary", "non-commercial")


def classify_license(lic: str) -> str:
    low = (lic or "").strip().lower()
    if not low or low in ("unknown", "none", "unlicensed"):
        return "NOT VERIFIED (unknown)"
    if any(r in low for r in RESTRICTIVE_KEYWORDS) and "lgpl" not in low:
        return f"NOT VERIFIED (restrictive: {lic})"
    if any(p in low for p in PERMISSIVE_KEYWORDS) or "lgpl" in low:
        return "Permissive / Compatible"
    return f"NOT VERIFIED ({lic})"


def main() -> None:
    py_rows = []
    for dist in sorted(importlib.metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        ver = dist.version
        lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        if not lic:
            for c in dist.metadata.get_all("Classifier") or []:
                if c.startswith("License ::"):
                    lic = c.split("::")[-1].strip()
                    break
        status = classify_license(lic)
        py_rows.append((name, ver, lic or "UNKNOWN", status))

    js_rows = []
    deps = json.loads((ROOT / "desktop" / "package.json").read_text(encoding="utf-8"))
    direct_js = list(deps.get("dependencies", {}).keys()) + list(deps.get("devDependencies", {}).keys())
    for pkg in sorted(set(direct_js)):
        pjson = ROOT / "desktop" / "node_modules" / Path(pkg) / "package.json"
        if pjson.exists():
            meta = json.loads(pjson.read_text(encoding="utf-8"))
            ver = meta.get("version", "?")
            lic = str(meta.get("license") or "UNKNOWN")
        else:
            ver, lic = "?", "UNKNOWN"
        js_rows.append((pkg, ver, lic, classify_license(lic)))

    lines = [
        "# Third-Party Software Licences (`docs/THIRD_PARTY_NOTICES.md`)",
        "",
        "- **Generated directly from installed Python `.venv` and `desktop/package.json` + `node_modules` metadata.**",
        "- Any component marked `NOT VERIFIED` MUST NOT be commercially redistributed without clearing its licence.",
        "- Optional external weights (Faster-Whisper `tiny`/`small` MIT model cards / CTranslate2 MIT; optional Ollama models such as Qwen/Apache-2.0 vs Llama/Meta Community) are excluded from the `Lite` installer; model-weight commercial terms must be checked before bundling.",
        "",
        "## Desktop / Node Direct Dependencies",
        "",
        "| Package | Version | Declared Licence | Commercial Check |",
        "|---|---|---|---|",
    ]
    for name, ver, lic, st in js_rows:
        safe_lic = lic.replace("|", "/").replace("\n", " ")[:60]
        lines.append(f"| `{name}` | `{ver}` | {safe_lic} | {st} |")

    lines += [
        "",
        "## Bundled Typography Assets (Offline)",
        "",
        "| Asset | Path | Licence | Commercial Check |",
        "|---|---|---|---|",
        "| `Noto Sans Devanagari Regular` | `desktop/public/fonts/NotoSansDevanagari-Regular.ttf` | SIL Open Font License 1.1 (`notofonts/noto-fonts`, retrieved 2026-12-17) | VERIFIED (Permissive OFL) |",
        "",
        "## Python Backend Dependencies",
        "",
        "| Package | Version | Declared Licence | Commercial Check |",
        "|---|---|---|---|",
    ]
    for name, ver, lic, st in py_rows:
        safe_lic = lic.replace("|", "/").replace("\n", " ")[:60]
        lines.append(f"| `{name}` | `{ver}` | {safe_lic} | {st} |")

    out = ROOT / "docs" / "THIRD_PARTY_NOTICES.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(js_rows)} JS + {len(py_rows)} Python licence records to {out}")


if __name__ == "__main__":
    main()
