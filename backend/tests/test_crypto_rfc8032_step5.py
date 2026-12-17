"""
Step 5: RFC 8032 Section 7.1 Ed25519 Test Vectors & Negative Malleability Tests.
Verifies BOTH vetted `cryptography` primary verifier AND `ed25519_pure` fallback.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools" / "licensing"))

from capabilities.ed25519_pure import L as ED25519_L, publickey_from_seed, sign as pure_sign, verify as pure_verify
from capabilities.licensing import verify_ed25519_signature, verify_offline_license
from keygen import generate_ed25519_keypair
from make_license import sign_license_payload

# Official RFC 8032 Section 7.1 test vectors (TEST 1, TEST 2, TEST 3, TEST SHA(abc))
RFC8032_VECTORS = [
    (
        "TEST 1 (empty)",
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "TEST 2 (0x72)",
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "TEST 3 (0xaf82)",
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
    (
        "TEST SHA(abc)",
        "833fe62409237b9d62ec77587520911e9a759cec1d19755b7da901b96dca3d42",
        "ec172b93ad5e563bf4932c70e1245034c35467ef2efd4d64ebf819683467e2bf",
        "ddaf35a193617abacc417349ae20413112e6fa4e89a97ea20a9eeee64b55d39a2192992a274fc1a836ba3c23a3feebbd454d4423643ce80e2a9ac94fa54ca49f",
        "dc2a4459e7369633a52b1bf277839a00201009a3efbf3ecb69bea2186c26b58909351fc9ac90b3ecfdfbc7c66431e0303dca179c138ac17ad9bef1177331a704",
    ),
]


@pytest.mark.parametrize("name,sk_hex,pk_hex,msg_hex,sig_hex", RFC8032_VECTORS)
def test_rfc8032_section_7_1_vectors_both_engines(name: str, sk_hex: str, pk_hex: str, msg_hex: str, sig_hex: str):
    sk = bytes.fromhex(sk_hex)
    pk = bytes.fromhex(pk_hex)
    msg = bytes.fromhex(msg_hex)
    expected_sig = bytes.fromhex(sig_hex)

    assert publickey_from_seed(sk) == pk
    assert pure_sign(sk, msg) == expected_sig
    assert pure_verify(pk, msg, expected_sig) is True
    assert verify_ed25519_signature(pk, msg, expected_sig) is True


def test_ed25519_negative_cases_altered_noncanonical_wrong_key_truncated():
    _, pk_hex, msg_hex, sig_hex = RFC8032_VECTORS[2][1:]
    pk = bytes.fromhex(pk_hex)
    msg = bytes.fromhex(msg_hex)
    sig = bytearray(bytes.fromhex(sig_hex))

    # 1. Altered message
    alt_msg = msg + b"\x00"
    assert verify_ed25519_signature(pk, alt_msg, bytes(sig)) is False
    assert pure_verify(pk, alt_msg, bytes(sig)) is False

    # 2. Altered signature byte
    bad_sig = bytearray(sig)
    bad_sig[0] ^= 0x01
    assert verify_ed25519_signature(pk, msg, bytes(bad_sig)) is False
    assert pure_verify(pk, msg, bytes(bad_sig)) is False

    # 3. Non-canonical S >= L (malleability attack: replace S with L or S + L if < 2^256)
    s_int = int.from_bytes(sig[32:], "little")
    non_canonical_s = (s_int + ED25519_L).to_bytes(32, "little") if (s_int + ED25519_L) < (1 << 256) else ED25519_L.to_bytes(32, "little")
    malleated_sig = bytes(sig[:32]) + non_canonical_s
    assert verify_ed25519_signature(pk, msg, malleated_sig) is False
    assert pure_verify(pk, msg, malleated_sig) is False

    # 4. Wrong key
    other_pk = bytes.fromhex(RFC8032_VECTORS[0][2])
    assert verify_ed25519_signature(other_pk, msg, bytes(sig)) is False
    assert pure_verify(other_pk, msg, bytes(sig)) is False

    # 5. Truncated inputs (pk < 32B, sig < 64B, empty)
    assert verify_ed25519_signature(pk[:31], msg, bytes(sig)) is False
    assert verify_ed25519_signature(pk, msg, bytes(sig)[:63]) is False
    assert verify_ed25519_signature(b"", msg, b"") is False
    assert pure_verify(pk[:31], msg, bytes(sig)) is False
    assert pure_verify(pk, msg, bytes(sig)[:63]) is False


def test_cryptography_signing_interoperates_with_offline_license_verifier():
    sk, pk = generate_ed25519_keypair()
    doc = sign_license_payload(
        sk.hex(),
        {"customer_id": "step5_shop", "plan": "pro", "expires_at": "2030-01-01", "feature_overrides": {}},
    )
    res = verify_offline_license(doc, public_key_hex=pk.hex())
    assert res.valid is True
    assert res.plan == "pro"
