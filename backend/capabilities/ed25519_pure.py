"""
Pure-Python stdlib RFC 8032 Ed25519 Sign & Verify (zero external dependencies, Rule R6).
Used cleanly for offline software licence verification without bloating installer size.
"""

from __future__ import annotations

import hashlib
import secrets

B = 256
Q = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493


def _H(m: bytes) -> bytes:
    return hashlib.sha512(m).digest()


def _inv(x: int) -> int:
    return pow(x, Q - 2, Q)


D = (-121665 * _inv(121666)) % Q
I = pow(2, (Q - 1) // 4, Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(D * y * y + 1)
    x = pow(xx, (Q + 3) // 8, Q)
    if (x * x - xx) % Q != 0:
        x = (x * I) % Q
    if x % 2 != 0:
        x = Q - x
    return x


BY = (4 * _inv(5)) % Q
BX = _xrecover(BY)
BP = (BX % Q, BY % Q, 1, (BX * BY) % Q)


def _edwards_add(P1, P2):
    x1, y1, z1, t1 = P1
    x2, y2, z2, t2 = P2
    a = ((y1 - x1) * (y2 - x2)) % Q
    b = ((y1 + x1) * (y2 + x2)) % Q
    c = (t1 * 2 * D * t2) % Q
    d = (z1 * 2 * z2) % Q
    e = b - a
    f = d - c
    g = d + c
    h = b + a
    return ((e * f) % Q, (g * h) % Q, (f * g) % Q, (e * h) % Q)


def _scalarmult(P, e: int):
    R = (0, 1, 1, 0)
    Q_pt = P
    while e > 0:
        if e & 1:
            R = _edwards_add(R, Q_pt)
        Q_pt = _edwards_add(Q_pt, Q_pt)
        e >>= 1
    return R


def _encodepoint(P) -> bytes:
    x, y, z, _ = P
    zi = _inv(z)
    xp = (x * zi) % Q
    yp = (y * zi) % Q
    bits = yp | ((xp & 1) << 255)
    return bits.to_bytes(32, "little")


def _decodepoint(s: bytes):
    if len(s) != 32:
        raise ValueError("Invalid Ed25519 point length")
    y_int = int.from_bytes(s, "little")
    sign = y_int >> 255
    y = y_int & ((1 << 255) - 1)
    if y >= Q:
        raise ValueError("Invalid Ed25519 y-coordinate")
    x = _xrecover(y)
    if x & 1 != sign:
        x = Q - x
    if (-x * x + y * y - 1 - D * x * x * y * y) % Q != 0:
        raise ValueError("Point not on Ed25519 curve")
    return (x, y, 1, (x * y) % Q)


def _clamp_scalar(a_bytes: bytes) -> int:
    a = bytearray(a_bytes)
    a[0] &= 248
    a[31] &= 127
    a[31] |= 64
    return int.from_bytes(a, "little")


def generate_keypair() -> tuple[bytes, bytes]:
    """Return (private_seed_32B, public_key_32B)."""
    sk = secrets.token_bytes(32)
    return sk, publickey_from_seed(sk)


def publickey_from_seed(sk: bytes) -> bytes:
    if len(sk) != 32:
        raise ValueError("Ed25519 private seed must be 32 bytes")
    h = _H(sk)
    a = _clamp_scalar(h[:32])
    return _encodepoint(_scalarmult(BP, a))


def sign(sk: bytes, message: bytes) -> bytes:
    h = _H(sk)
    a = _clamp_scalar(h[:32])
    prefix = h[32:]
    pk = _encodepoint(_scalarmult(BP, a))
    r = int.from_bytes(_H(prefix + message), "little") % L
    R = _encodepoint(_scalarmult(BP, r))
    k = int.from_bytes(_H(R + pk + message), "little") % L
    S = (r + k * a) % L
    return R + S.to_bytes(32, "little")


def verify(pk: bytes, message: bytes, signature: bytes) -> bool:
    if len(pk) != 32 or len(signature) != 64:
        return False
    try:
        A = _decodepoint(pk)
        R_bytes = signature[:32]
        R = _decodepoint(R_bytes)
        S = int.from_bytes(signature[32:], "little")
        if S >= L:
            return False
        k = int.from_bytes(_H(R_bytes + pk + message), "little") % L
        lhs = _scalarmult(BP, S)
        rhs = _edwards_add(R, _scalarmult(A, k))
        return _encodepoint(lhs) == _encodepoint(rhs)
    except Exception:
        return False
