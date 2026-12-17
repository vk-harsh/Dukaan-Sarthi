"""
Seller Offline Licence Generator (Phase 13 E4 / Phase 20 Step 5).
Signs a canonical JSON payload with the vendor's Ed25519 private key via `cryptography`
(with `ed25519_pure` fallback) for activation on a shop PC without internet.
"""

import argparse
import base64
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from capabilities.ed25519_pure import sign as _pure_sign

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ImportError:
    Ed25519PrivateKey = None


def sign_license_payload(private_seed_hex: str, payload: dict) -> dict:
    sk = bytes.fromhex(private_seed_hex.strip())
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if Ed25519PrivateKey is not None:
        sig = Ed25519PrivateKey.from_private_bytes(sk).sign(canonical)
    else:
        sig = _pure_sign(sk, canonical)
    sig_b64 = base64.b64encode(sig).decode("ascii")
    return {"payload": payload, "signature": sig_b64}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True, help="Path to vendor_private_key.json")
    ap.add_argument("--customer", required=True)
    ap.add_argument("--plan", choices=["lite", "plus", "pro"], required=True)
    ap.add_argument("--machine-code", default="")
    ap.add_argument("--expires", default="", help="ISO date YYYY-MM-DD (optional)")
    ap.add_argument("--out", required=True, help="Output .lic JSON path")
    args = ap.parse_args()

    key_data = json.loads(Path(args.key_file).read_text(encoding="utf-8"))
    payload = {
        "customer_id": args.customer,
        "plan": args.plan,
        "issued_at": datetime.now(timezone.utc).date().isoformat(),
        "machine_code": args.machine_code or None,
        "expires_at": args.expires or None,
        "feature_overrides": {},
    }
    doc = sign_license_payload(key_data["private_seed_hex"], payload)
    Path(args.out).write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(f"Issued {args.plan} licence to {args.out}")


if __name__ == "__main__":
    main()
