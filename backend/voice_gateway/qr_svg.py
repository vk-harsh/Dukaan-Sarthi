"""
Pure-Python ISO/IEC 18004 QR Code SVG Generator (EC Level L, Byte Mode, Versions 2-6).
Zero external dependencies (Rule R6). Supports pairing URLs up to 134 bytes.
"""

from __future__ import annotations

from html import escape
from typing import List

# GF(256) with primitive polynomial 0x11D
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_encode(data: List[int], ec_count: int) -> List[int]:
    gen = [1]
    for i in range(ec_count):
        nxt = [0] * (len(gen) + 1)
        root = _EXP[i]
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _gf_mul(g, root)
        gen = nxt
    buf = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data):]


# Single-block EC Level L parameters for Versions 2..6: (version, size, data_cw, ec_cw, align_pos)
_VERSIONS = [
    (2, 25, 34, 10, [6, 18]),
    (3, 29, 55, 15, [6, 22]),
    (4, 33, 80, 20, [6, 26]),
    (5, 37, 108, 26, [6, 30]),
    (6, 41, 136, 18, [6, 34]),  # note v6 uses 2 blocks of 68 data + 18 ec
]


def encode_qr_matrix(text: str) -> List[List[bool]]:
    payload = text.encode("utf-8")
    chosen = None
    for v, sz, dcw, ecw, align in _VERSIONS:
        # 4 bits mode + 8 bits len + data bytes fits in dcw*8 bits
        max_bytes = dcw - 2
        if len(payload) <= max_bytes:
            chosen = (v, sz, dcw, ecw, align)
            break
    if chosen is None:
        raise ValueError(f"QR payload too long ({len(payload)} bytes > 134)")

    ver, size, data_cw, ec_cw, align_centers = chosen
    bits: List[int] = [0, 1, 0, 0]  # Byte mode (0100)
    for b in range(7, -1, -1):
        bits.append((len(payload) >> b) & 1)
    for ch in payload:
        for b in range(7, -1, -1):
            bits.append((ch >> b) & 1)
    # Terminator up to 4 zeros
    for _ in range(min(4, data_cw * 8 - len(bits))):
        bits.append(0)
    while len(bits) % 8 != 0:
        bits.append(0)
    pad_bytes = [0xEC, 0x11]
    idx = 0
    while len(bits) < data_cw * 8:
        pb = pad_bytes[idx % 2]
        for b in range(7, -1, -1):
            bits.append((pb >> b) & 1)
        idx += 1

    codewords = [sum(bits[i + b] << (7 - b) for b in range(8)) for i in range(0, len(bits), 8)]
    if ver == 6:
        b1, b2 = codewords[:68], codewords[68:]
        ec1, ec2 = _rs_encode(b1, 18), _rs_encode(b2, 18)
        final_bytes = []
        for i in range(68):
            final_bytes.extend([b1[i], b2[i]])
        for i in range(18):
            final_bytes.extend([ec1[i], ec2[i]])
    else:
        ec = _rs_encode(codewords, ec_cw)
        final_bytes = codewords + ec

    final_bits: List[int] = []
    for byte in final_bytes:
        for b in range(7, -1, -1):
            final_bits.append((byte >> b) & 1)

    grid: List[List[int]] = [[-1] * size for _ in range(size)]

    def draw_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        dark = (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                        grid[r][c] = 1 if dark else 0
                    else:
                        grid[r][c] = 0

    draw_finder(0, 0)
    draw_finder(0, size - 7)
    draw_finder(size - 7, 0)

    # Alignment pattern (version >= 2)
    ac = align_centers[-1]
    for dr in range(-2, 3):
        for dc in range(-2, 3):
            dark = (abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0))
            grid[ac + dr][ac + dc] = 1 if dark else 0

    # Timing patterns
    for i in range(8, size - 8):
        val = 1 if i % 2 == 0 else 0
        if grid[6][i] == -1:
            grid[6][i] = val
        if grid[i][6] == -1:
            grid[i][6] = val

    # Dark module & reserve format strips
    grid[size - 8][8] = 1
    format_coords = []
    for i in range(9):
        if i != 6:
            format_coords.append((8, i))
            format_coords.append((i, 8))
    for r, c in format_coords:
        if grid[r][c] == -1:
            grid[r][c] = 0
    for i in range(8):
        if grid[8][size - 1 - i] == -1:
            grid[8][size - 1 - i] = 0
        if grid[size - 1 - i][8] == -1:
            grid[size - 1 - i][8] = 0

    # Place data bits upward/downward zigzag with Mask 0: (r + c) % 2 == 0
    bit_idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if grid[r][c] == -1:
                    bit = final_bits[bit_idx] if bit_idx < len(final_bits) else 0
                    bit_idx += 1
                    masked = bit ^ (1 if (r + c) % 2 == 0 else 0)
                    grid[r][c] = masked
        up = not up
        col -= 2

    # Format info for EC Level L (01) + Mask 0 (000) -> masked BCH = 111011111000100
    fmt = "111011111000100"
    fmt_bits = [int(ch) for ch in fmt]
    # Vertical + horizontal primary strip
    for i in range(6):
        grid[8][i] = fmt_bits[i]
    grid[8][7] = fmt_bits[6]
    grid[8][8] = fmt_bits[7]
    grid[7][8] = fmt_bits[8]
    for i in range(6):
        grid[5 - i][8] = fmt_bits[9 + i]
    # Secondary strip
    for i in range(8):
        grid[8][size - 1 - i] = fmt_bits[14 - i]
    for i in range(7):
        grid[size - 7 + i][8] = fmt_bits[6 - i]

    return [[bool(cell) for cell in row] for row in grid]


def generate_qr_svg(text: str, box_size: int = 6, border: int = 4) -> str:
    matrix = encode_qr_matrix(text)
    n = len(matrix)
    dim = (n + 2 * border) * box_size
    rects = []
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                x = (c + border) * box_size
                y = (r + border) * box_size
                rects.append(f'<rect x="{x}" y="{y}" width="{box_size}" height="{box_size}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" '
        f'width="{dim}" height="{dim}" role="img" aria-label="QR code for {escape(text)}">'
        f'<rect width="100%" height="100%" fill="#ffffff"/>'
        f'<g fill="#0f172a">{"".join(rects)}</g></svg>'
    )
