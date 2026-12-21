"""Decode 3DS BFLIM/BCLIM textures (Morton-tiled, bottom-up) to PIL images."""
import struct
import numpy as np
from PIL import Image

BPP = {0: 8, 1: 8, 2: 8, 3: 16, 4: 16, 5: 16, 6: 24, 7: 16, 8: 16, 9: 32, 10: 4, 11: 8, 12: 4, 13: 4}

def morton(n=8):
    m = np.zeros((n, n), int)
    for y in range(n):
        for x in range(n):
            i = 0
            for b in range(3):
                i |= ((x >> b) & 1) << (2 * b) | ((y >> b) & 1) << (2 * b + 1)
            m[y, x] = i
    return m
MORTON = morton()

ETC_MOD = [[2, 8], [5, 17], [9, 29], [13, 42], [18, 60], [24, 80], [33, 106], [47, 183]]

def etc1_block(v):
    """v: 64-bit ETC1 block as an int in standard (big-endian) bit order -> 4x4x3 uint8 [y][x]."""
    hi, lo = v >> 32, v & 0xFFFFFFFF
    flip, diff = hi & 1, (hi >> 1) & 1
    if diff:
        def ch(s):
            a = (hi >> s) & 0x1F
            d = (hi >> (s - 3)) & 0x7
            d = d - 8 if d >= 4 else d
            b = a + d
            return (a << 3) | (a >> 2), (b << 3) | (b >> 2)
        r, g, b = ch(27), ch(19), ch(11)
    else:
        def ch(s):
            a, b = (hi >> s) & 0xF, (hi >> (s - 4)) & 0xF
            return a * 17, b * 17
        r, g, b = ch(28), ch(20), ch(12)
    base = [(r[0], g[0], b[0]), (r[1], g[1], b[1])]
    tables = [(hi >> 5) & 7, (hi >> 2) & 7]
    out = np.zeros((4, 4, 3), np.uint8)
    for x in range(4):
        for y in range(4):
            sub = (y >= 2) if flip else (x >= 2)
            i = x * 4 + y
            msb, lsb = (lo >> (i + 16)) & 1, (lo >> i) & 1
            m = ETC_MOD[tables[sub]][lsb]
            m = -m if msb else m
            out[y, x] = [max(0, min(255, c + m)) for c in base[sub]]
    return out

def decode(data):
    i = data.rindex(b"imag")
    w, h, align = struct.unpack_from("<HHH", data, i + 8)
    fmt, flag = data[i + 14], data[i + 15]
    size = struct.unpack_from("<I", data, i + 16)[0] if len(data) >= i + 20 else None
    raw = data[:i - 0x14] if data[i - 0x14:i - 0x10] == b"FLIM" else data[:i - 0x14]
    bpp = BPP[fmt]
    npx = len(raw) * 8 // bpp
    pot = lambda n: 1 << (n - 1).bit_length()
    cands = [(pot(w), pot(h)), (pot(h), pot(w))]
    rotated = flag & 4
    tw, th = cands[1] if rotated else cands[0]
    while tw * th < npx:
        th *= 2
    img = np.zeros((th, tw, 4), np.uint8)
    if fmt in (10, 11):
        bs = 16 if fmt == 11 else 8
        p = 0
        for ty in range(0, th, 8):
            for tx in range(0, tw, 8):
                for by, bx in ((0, 0), (0, 4), (4, 0), (4, 4)):
                    if fmt == 11:
                        alpha = int.from_bytes(raw[p:p + 8], "little")
                        p += 8
                    v = int.from_bytes(raw[p:p + 8], "little")
                    p += 8
                    blk = etc1_block(v)
                    y0, x0 = ty + by, tx + bx
                    img[y0:y0 + 4, x0:x0 + 4, :3] = blk
                    if fmt == 11:
                        for x in range(4):
                            for y in range(4):
                                a = (alpha >> (4 * (x * 4 + y))) & 0xF
                                img[y0 + y, x0 + x, 3] = a * 17
                    else:
                        img[y0:y0 + 4, x0:x0 + 4, 3] = 255
    else:
        step = bpp // 8 if bpp >= 8 else None
        p = 0
        for ty in range(0, th, 8):
            for tx in range(0, tw, 8):
                for k in range(64):
                    yy, xx = np.argwhere(MORTON == k)[0]
                    if bpp == 4:
                        byte = raw[p // 2]
                        val = (byte >> 4) if p % 2 else (byte & 0xF)
                        p += 1
                        px = (255, 255, 255, val * 17) if fmt == 13 else (val * 17,) * 3 + (255,)
                    else:
                        b = raw[p:p + step]
                        p += step
                        if fmt == 9: px = (b[3], b[2], b[1], b[0])
                        elif fmt == 6: px = (b[2], b[1], b[0], 255)
                        elif fmt in (5, 7, 8, 3, 4):
                            v = b[0] | b[1] << 8
                            if fmt == 5: px = ((v >> 11) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31, 255)
                            elif fmt == 7: px = ((v >> 11) * 255 // 31, ((v >> 6) & 31) * 255 // 31, ((v >> 1) & 31) * 255 // 31, (v & 1) * 255)
                            elif fmt == 8: px = ((v >> 12) * 17, ((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17)
                            elif fmt == 3: px = (b[1], b[1], b[1], b[0])
                            else: px = (b[1], b[0], 0, 255)
                        elif fmt == 0: px = (b[0],) * 3 + (255,)
                        elif fmt == 1: px = (255, 255, 255, b[0])
                        elif fmt == 2: px = ((b[0] >> 4) * 17,) * 3 + ((b[0] & 15) * 17,)
                    img[ty + yy, tx + xx] = px
    if flag & 4:   # stored rotated: top-down rows, turned a quarter
        im = Image.fromarray(img, "RGBA").rotate(90, expand=True)
    else:
        im = Image.fromarray(img[::-1].copy(), "RGBA")   # stored bottom-up
    return im.crop((0, 0, w, h)), (fmt, flag, tw, th)
