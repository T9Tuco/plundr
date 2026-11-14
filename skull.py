import math
import os

SW = 28
OX = 3
W = SW + 2 * OX
H = 26
OPEN = 2
ROWS = (H + OPEN) // 2

TRUECOLOR = os.environ.get("COLORTERM", "") in ("truecolor", "24bit")
