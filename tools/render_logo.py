import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import skull

BACKGROUND = (13, 13, 18)
SCALE = 12
GAP = 4
PAD = 3
EYE = (205, 25, 25)


def compose():
    body = skull.grid(False)
    title = skull.title_grid()
    height = len(body) + 2 * PAD
    width = PAD + skull.W + GAP + skull.TW + PAD
    canvas = [[BACKGROUND] * width for _ in range(height)]
    for y, row in enumerate(body):
        for x, p in enumerate(row):
            if p:
                canvas[PAD + y][PAD + x] = skull._color(p, EYE)
    top = PAD + (len(body) - skull.TH) // 2
    for y, row in enumerate(title):
        for x, p in enumerate(row):
            if p:
                canvas[top + y][PAD + skull.W + GAP + x] = p[0]
    return canvas


def write_png(path, canvas):
    h = len(canvas)
    w = len(canvas[0])
    raw = bytearray()
    for row in canvas:
        line = bytearray()
        for rgb in row:
            line += bytes(rgb) * SCALE
        for _ in range(SCALE):
            raw += b"\x00" + line

    def chunk(kind, data):
        body = struct.pack(">I", len(data)) + kind + data
        return body + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", w * SCALE, h * SCALE, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


if __name__ == "__main__":
    write_png(sys.argv[1] if len(sys.argv) > 1 else "assets/logo.png", compose())
