"""
Seller Keygen Tool for Offline Ed25519 Licensing (Phase 13 E4).
NEVER store generated private keys inside the source repository.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from capabilities.ed25519_pure import generate_keypair


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate Ed25519 vendor signing keypair outside repo")
    ap.add_argument("--out-dir", required=True, help="External secure directory for private key JSON")
    args = ap.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    sk, pk = generate_keypair()

    priv_path = out_dir / "vendor_private_key.json"
    pub_path = out_dir / "vendor_public_key.txt"
    priv_path.write_text(json.dumps({"private_seed_hex": sk.hex(), "public_key_hex": pk.hex()}, indent=2), encoding="utf-8")
    pub_path.write_text(pk.hex(), encoding="utf-8")
    print(f"Private key saved safely outside repo: {priv_path}")
    print(f"Public key hex (embed in EMBEDDED_VENDOR_PUBLIC_KEY_HEX): {pk.hex()}")


if __name__ == "__main__":
    main()
