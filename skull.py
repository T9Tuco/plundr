import math
import os

SW = 28
OX = 3
W = SW + 2 * OX
H = 26
OPEN = 2
ROWS = (H + OPEN) // 2

TRUECOLOR = os.environ.get("COLORTERM", "") in ("truecolor", "24bit")
BONE = (236, 224, 196)
TOOTH = (248, 244, 230)
GROOVE = (46, 36, 30)
SOCKET = (26, 12, 12)
MOUTH = (14, 6, 8)
LIGHT = (-0.52, -0.62, 0.58)

_CUBE = [0, 95, 135, 175, 215, 255]
_TEETH = [1, 0, 1, 1, 0, 1, 1, 0, 1, 1, 0, 1]
_cache = {}


def rgb_of(code):
    if code >= 232:
        v = 8 + 10 * (code - 232)
        return (v, v, v)
    if code >= 16:
        n = code - 16
        return (_CUBE[n // 36], _CUBE[n // 6 % 6], _CUBE[n % 6])
    return (200, 0, 0)


DARK_REDS = [16, 52, 88, 124]
BONE_RAMP = [16, 58, 94, 101, 144, 180, 187, 223, 230, 231] + list(range(232, 256))


def _index(rgb):
    best, best_d = 16, 1e9
    r, g, b = rgb
    if max(rgb) > 30 and (max(rgb) - min(rgb)) / max(rgb) < 0.35:
        pool = BONE_RAMP
    elif 50 <= r <= 140 and r > g * 1.8 and r > b * 1.8:
        pool = DARK_REDS
    else:
        pool = range(16, 256)
    for i in pool:
        cand = rgb_of(i)
        d = sum((a - b) ** 2 for a, b in zip(rgb, cand))
        if d < best_d:
            best, best_d = i, d
    return best


_idx_cache = {}


def _fg(rgb, bg=False):
    base = 48 if bg else 38
    if TRUECOLOR:
        return f"\x1b[{base};2;{rgb[0]};{rgb[1]};{rgb[2]}m"
    key = rgb
    if key not in _idx_cache:
        _idx_cache[key] = _index(rgb)
    return f"\x1b[{base};5;{_idx_cache[key]}m"


def _ell(x, y, cx, cy, rx, ry):
    return 1 - ((x - cx) / rx) ** 2 - ((y - cy) / ry) ** 2


def _smooth(a, b, v):
    t = max(0.0, min(1.0, (v - a) / (b - a)))
    return t * t * (3 - 2 * t)


_BONES = [((1.9, 2.7), (32.1, 23.3)), ((32.1, 2.7), (1.9, 23.3))]


def _bone(px, py):
    best = None
    for (ax, ay), (bx, by) in _BONES:
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        ux, uy = dx / ln, dy / ln
        t = max(0.0, min(ln, (px - ax) * ux + (py - ay) * uy))
        d = math.hypot(px - (ax + ux * t), py - (ay + uy * t))
        if d < 1.9:
            zz = 2.8 * math.sqrt(1 - (d / 1.9) ** 2)
            best = zz if best is None else max(best, zz)
        nx, ny = -uy, ux
        for sx, sy, sg in ((ax, ay, 1), (bx, by, -1)):
            for off in (-1.7, 1.7):
                cx = sx + ux * sg * 0.9 + nx * off
                cy = sy + uy * sg * 0.9 + ny * off
                dd = math.hypot(px - cx, py - cy)
                if dd < 2.2:
                    zz = 3.2 * math.sqrt(1 - (dd / 2.2) ** 2)
                    best = zz if best is None else max(best, zz)
    return best


def _build():
    z = [[None] * W for _ in range(H)]
    kind = [[""] * W for _ in range(H)]
    glow = [[0.0] * W for _ in range(H)]
    part = [["u"] * W for _ in range(H)]
    eyes = [(9.2, 11.6), (18.8, 11.6)]
    for y in range(H):
        for x in range(W):
            px, py = x - OX + 0.5, y + 0.5
            zz = None
            k = "bone"
            e = _ell(px, py, 14, 9.8, 13.3, 9.9)
            if e > 0:
                zz = 9.5 * math.sqrt(e)
            if py < 22:
                ef = 1 - (abs(px - 14) / 9.2) ** 3 - (abs(py - 14.3) / 8.3) ** 3
                if ef > 0:
                    zf = 7.0 * _smooth(0.0, 0.55, ef)
                    zz = zf if zz is None else max(zz, zf)
            if zz is not None:
                for sx in (6.0, 22.0):
                    ec = _ell(px, py, sx, 14.6, 4.4, 3.5)
                    if ec > 0:
                        zz += 3.4 * math.sqrt(ec)
            if 8 <= px < 20 and 19 <= py < 22:
                zt = 5.0 + 3.2 * math.sqrt(max(0.0, 1 - ((px - 14) / 6.6) ** 2))
                zz = zt if zz is None else max(zz, zt)
                k = "tooth" if _TEETH[int(px) - 8] else "groove"
            if py >= 22:
                part[y][x] = "j"
                ej = _ell(px, py, 14, 21.6, 9.2, 4.7)
                zz = None
                if ej > 0:
                    zz = 6.0 * _smooth(0.0, 0.5, ej)
                if 8 <= px < 20 and py < 24:
                    zt = 4.6 + 3.0 * math.sqrt(max(0.0, 1 - ((px - 14) / 6.6) ** 2))
                    zz = zt if zz is None else max(zz, zt)
                    k = "tooth" if _TEETH[int(px) - 8] else "groove"
            if zz is None:
                bz = _bone(x + 0.5, y + 0.5)
                if bz is not None:
                    z[y][x] = bz
                    kind[y][x] = "bone"
                    part[y][x] = "b"
                continue
            for ex, ey in eyes:
                eb = _ell(px, py, ex, ey - 4.2, 5.4, 1.6)
                if eb > 0:
                    zz += 2.6 * math.sqrt(eb)
                es = _ell(px, py, ex, ey, 4.2, 3.4)
                if es > 0:
                    zz -= 8.0 * _smooth(0.0, 0.55, es)
                    if es > 0.1:
                        k = "socket"
                        glow[y][x] = min(1.0, es / 0.75) ** 1.4
            if py < 22:
                en = max(_ell(px, py, 13.0, 17.9, 1.4, 2.3), _ell(px, py, 15.0, 17.9, 1.4, 2.3))
                if en > 0:
                    zz -= 5.0 * _smooth(0.0, 0.5, en)
                    if en > 0.05:
                        k = "nose"
            z[y][x] = zz
            kind[y][x] = k
    pix = [[None] * W for _ in range(H)]
    lx, ly, lz = LIGHT
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ln, ly / ln, lz / ln

    def zat(x, y):
        if 0 <= x < W and 0 <= y < H and z[y][x] is not None:
            return max(0.0, z[y][x])
        return 0.0

    for y in range(H):
        for x in range(W):
            if z[y][x] is None:
                continue
            dx = (zat(x + 1, y) - zat(x - 1, y)) / 2
            dy = (zat(x, y + 1) - zat(x, y - 1)) / 2
            nx, ny, nz = -dx * 0.85, -dy * 0.85, 1.0
            nl = math.sqrt(nx * nx + ny * ny + nz * nz)
            diff = max(0.0, (nx * lx + ny * ly + nz * lz) / nl)
            b = 0.2 + 0.88 * diff
            k = kind[y][x]
            if k == "socket":
                base = tuple(int(c * (0.6 + 0.8 * diff)) for c in SOCKET)
            elif k == "nose":
                base = tuple(int(c * 0.8) for c in SOCKET)
            elif k == "groove":
                base = GROOVE
            else:
                src = TOOTH if k == "tooth" else BONE
                bb = 0.55 + 0.45 * b if k == "tooth" else b
                base = tuple(min(255, int(c * bb)) for c in src)
            if part[y][x] == "b":
                near = 9
                for yy in range(max(0, y - 3), min(H, y + 4)):
                    for xx in range(max(0, x - 3), min(W, x + 4)):
                        if part[yy][xx] != "b" and z[yy][xx] is not None:
                            near = min(near, max(abs(yy - y), abs(xx - x)))
                f = min(1.0, 0.42 + 0.2 * near) if near < 9 else 1.0
                base = tuple(int(c * 0.9 * f) for c in base)
            pix[y][x] = (base, glow[y][x], part[y][x])
    return pix


def _pix():
    if "pix" not in _cache:
        _cache["pix"] = _build()
    return _cache["pix"]


def grid(jaw_open):
    pix = _pix()
    dy = OPEN if jaw_open else 0
    g = [[None] * W for _ in range(H + OPEN)]
    for y in range(H):
        for x in range(W):
            p = pix[y][x]
            if p is None:
                continue
            ty = y + (dy if p[2] == "j" else 0)
            g[ty][x] = p
    if dy:
        for y in range(22, 22 + dy):
            for x in range(8 + OX, 20 + OX):
                if g[y][x] is None:
                    g[y][x] = (MOUTH, 0.0, "m")
    return g


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _color(p, eye):
    base, glow, _ = p
    if glow > 0:
        return _mix(base, eye, min(1.0, glow * 0.95))
    return base


def render(eye, jaw_open, reveal=ROWS, color=True):
    g = grid(jaw_open)
    lines = []
    for r in range(ROWS):
        if r >= reveal:
            lines.append(" " * W)
            continue
        out = []
        for x in range(W):
            top, bot = g[2 * r][x], g[2 * r + 1][x]
            if top is None and bot is None:
                out.append(" ")
            elif bot is None:
                out.append(_fg(_color(top, eye)) + "▀\x1b[0m")
            elif top is None:
                out.append(_fg(_color(bot, eye)) + "▄\x1b[0m")
            else:
                out.append(_fg(_color(top, eye)) + _fg(_color(bot, eye), True) + "▀\x1b[0m")
        lines.append("".join(out))
    return lines


def png(path, eye, jaw_open, scale=14):
    import struct
    import zlib

    g = grid(jaw_open)
    h = len(g)
    w = W
    raw = bytearray()
    for y in range(h):
        row = bytearray()
        for x in range(w):
            p = g[y][x]
            rgb = _color(p, eye) if p else (12, 12, 16)
            row += bytes(rgb) * scale
        for _ in range(scale):
            raw += b"\x00" + row

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w * scale, h * scale, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    open(path, "wb").write(data)


TW = 48
TH = 14
LH = 12
STROKE_R = 0.85
KNOB_R = 1.3
_LETTER_W = 6
_GAP = 2
_SHADOW = (58, 18, 20)

_GLYPHS = {
    "P": [[(1.1, 10.9), (1.1, 1.1), (3.9, 1.1), (4.9, 2.2), (4.9, 4.0), (3.9, 5.2), (1.1, 5.2)]],
    "L": [[(1.1, 1.1), (1.1, 10.9), (4.9, 10.9)]],
    "U": [[(1.1, 1.1), (1.1, 9.0), (2.2, 10.9), (3.8, 10.9), (4.9, 9.0), (4.9, 1.1)]],
    "N": [[(1.1, 10.9), (1.1, 1.1), (4.9, 10.9), (4.9, 1.1)]],
    "D": [[(1.1, 1.1), (1.1, 10.9), (3.2, 10.9), (4.9, 9.0), (4.9, 3.0), (3.2, 1.1), (1.1, 1.1)]],
    "R": [[(1.1, 10.9), (1.1, 1.1), (3.9, 1.1), (4.9, 2.2), (4.9, 4.0), (3.9, 5.2), (1.1, 5.2)], [(3.1, 5.2), (5.0, 10.9)]],
}
NAME = "PLUNDR"


def _glyph_shapes(ox):
    segs = []
    knobs = []
    for ch_index, ch in enumerate(NAME):
        gx = ox + ch_index * (_LETTER_W + _GAP)
        lines = [[(x + gx, y) for x, y in poly] for poly in _GLYPHS[ch]]
        count = {}
        for poly in lines:
            for pt in poly:
                key = (round(pt[0], 1), round(pt[1], 1))
                count[key] = count.get(key, 0) + 1
        for poly in lines:
            for a, b in zip(poly, poly[1:]):
                segs.append((a, b))
            for end, nxt in ((poly[0], poly[1]), (poly[-1], poly[-2])):
                key = (round(end[0], 1), round(end[1], 1))
                if count[key] == 1:
                    dx, dy = end[0] - nxt[0], end[1] - nxt[1]
                    ln = math.hypot(dx, dy)
                    ux, uy = dx / ln, dy / ln
                    for off in (-0.8, 0.8):
                        knobs.append((end[0] + ux * 0.25 - uy * off, end[1] + uy * 0.25 + ux * off))
    return segs, knobs


def _build_title():
    segs, knobs = _glyph_shapes(0)
    z = [[None] * TW for _ in range(TH)]
    for y in range(TH):
        for x in range(TW):
            px, py = x + 0.5, y + 0.5
            best = None
            for (ax, ay), (bx, by) in segs:
                dx, dy = bx - ax, by - ay
                ln2 = dx * dx + dy * dy
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ln2))
                d = math.hypot(px - (ax + dx * t), py - (ay + dy * t))
                if d < STROKE_R:
                    zz = 2.0 * math.sqrt(1 - (d / STROKE_R) ** 2)
                    best = zz if best is None else max(best, zz)
            for kx, ky in knobs:
                d = math.hypot(px - kx, py - ky)
                if d < KNOB_R:
                    zz = 2.6 * math.sqrt(1 - (d / KNOB_R) ** 2)
                    best = zz if best is None else max(best, zz)
            z[y][x] = best
    lx, ly, lz = LIGHT
    ln = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / ln, ly / ln, lz / ln

    def zat(x, y):
        if 0 <= x < TW and 0 <= y < TH and z[y][x] is not None:
            return z[y][x]
        return 0.0

    pix = [[None] * TW for _ in range(TH)]
    for y in range(TH):
        for x in range(TW):
            if z[y][x] is None:
                continue
            dx = (zat(x + 1, y) - zat(x - 1, y)) / 2
            dy = (zat(x, y + 1) - zat(x, y - 1)) / 2
            nx, ny, nz = -dx * 0.9, -dy * 0.9, 1.0
            nl = math.sqrt(nx * nx + ny * ny + nz * nz)
            diff = max(0.0, (nx * lx + ny * ly + nz * lz) / nl)
            b = 0.34 + 0.8 * diff
            pix[y][x] = tuple(min(255, int(c * b)) for c in TOOTH)
    return pix


def _title_pix():
    if "title" not in _cache:
        _cache["title"] = _build_title()
    return _cache["title"]


def title_grid():
    pix = _title_pix()
    g = [[None] * TW for _ in range(TH)]
    for y in range(TH):
        for x in range(TW):
            if pix[y][x] is not None:
                g[y][x] = (pix[y][x], 0.0, "t")
    for y in range(TH):
        for x in range(TW):
            if pix[y][x] is None and 0 <= y - 1 and 0 <= x - 1 and pix[y - 1][x - 1] is not None:
                g[y][x] = (_SHADOW, 0.0, "s")
    return g


def title_lines(reveal=TW, shine=None):
    g = title_grid()
    lines = []
    for r in range(TH // 2):
        out = []
        for x in range(TW):
            if x >= reveal:
                out.append(" ")
                continue
            cells = []
            for p in (g[2 * r][x], g[2 * r + 1][x]):
                if p is None:
                    cells.append(None)
                    continue
                rgb = p[0]
                if shine is not None and shine == shine and p[2] == "t":
                    k = math.exp(-(((x - shine) / 2.4) ** 2))
                    rgb = tuple(min(255, int(c + (255 - c) * 0.75 * k)) for c in rgb)
                cells.append(rgb)
            top, bot = cells
            if top is None and bot is None:
                out.append(" ")
            elif bot is None:
                out.append(_fg(top) + "▀\x1b[0m")
            elif top is None:
                out.append(_fg(bot) + "▄\x1b[0m")
            else:
                out.append(_fg(top) + _fg(bot, True) + "▀\x1b[0m")
        lines.append("".join(out))
    return lines


def title_png(path, scale=12, shine=None):
    import struct
    import zlib

    g = title_grid()
    raw = bytearray()
    for y in range(TH):
        row = bytearray()
        for x in range(TW):
            p = g[y][x]
            row += bytes(p[0] if p else (12, 12, 16)) * scale
        for _ in range(scale):
            raw += b"\x00" + row

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", TW * scale, TH * scale, 8, 2, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    open(path, "wb").write(data)
