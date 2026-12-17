"""
Seller Keygen Tool for Offline Ed25519 Licensing (Phase 13 E4 / Phase 20 Step 5).
Uses vetted `cryptography` Ed25519 primarily (with `ed25519_pure` fallback).
NEVER store generated private keys inside the source repository.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from capabilities.ed25519_pure import generate_keypair as _pure_generate

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
except ImportError:
    Ed25519PrivateKey = None


def generate_ed25519_keypair() -> tuple[bytes, bytes]:
    if Ed25519PrivateKey is not None:
        sk_obj = Ed25519PrivateKey.generate()
        sk = sk_obj.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
        pk = sk_obj.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        return sk, pk
    return _pure_generate()


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate Ed25519 vendor signing keypair outside repo")
    ap.add_argument("--out-dir", required=True, help="External secure directory for private key JSON")
    args = ap.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    sk, pk = generate_ed25519_keypair()

    priv_path = out_dir / "vendor_private_key.json"
    pub_path = out_dir / "vendor_public_key.txt"
    priv_path.write_text(json.dumps({"private_seed_hex": sk.hex(), "public_key_hex": pk.hex()}, indent=2), encoding="utf-8")
    pub_path.write_text(pk.hex(), encoding="utf-8")
    print(f"Private key saved safely outside repo: {priv_path}")
    print(f"Public key hex (embed in EMBEDDED_VENDOR_PUBLIC_KEY_HEX): {pk.hex()}")


if __name__ == "__main__":
    main()
