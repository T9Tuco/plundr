import atexit
import math
import os
import re
import select as _select
import shutil
import signal
import sys
import termios
import threading
import time
import tty

import skull

enabled = sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM", "") not in ("", "dumb")
animated = enabled and not os.environ.get("MOVIE_NOANIM")

GOLD = 220
RED = 160
DARKRED = 88
BONE = 230
TEAL = 37
GREY = 244

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

TAGLINE = "~ plunder the seven seas of streaming ~"
EYE_PULSE = [DARKRED, DARKRED, 124, RED, 196, 196, RED, 124]
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

LOGO_TOP = 1
LOGO_H = 14
STATUS_ROW = 15
CONTENT_ROW = 17
EYE_ROWS = (3, 4, 5, 6, 7)
TITLE_ROWS = (2, 3, 4, 5, 6, 7, 8)
SKULL_PAD = 2 + skull.W + 2
MIN_COLS = 88
MIN_ROWS = 26

status_provider = None

_lock = threading.Lock()
_spinner = None
_row = 1
_section = ""
_in_app = False


def c(code, text, bold=False):
    if not enabled:
        return text
    return f"\x1b[{'1;' if bold else ''}38;5;{code}m{text}\x1b[0m"


def size():
    s = shutil.get_terminal_size((80, 24))
    return s.columns, s.lines


def interactive():
    cols, rows = size()
    return animated and sys.stdin.isatty() and rows >= MIN_ROWS and cols >= MIN_COLS


def fit(text, margin=4):
    cols, _ = size()
    limit = cols - margin
    if len(ANSI.sub("", text)) <= limit:
        return text
    reset = "\x1b[0m" if "\x1b" in text else ""
    out = []
    visible = 0
    pos = 0
    for m in ANSI.finditer(text):
        chunk = text[pos:m.start()]
        take = max(0, min(len(chunk), limit - 1 - visible))
        out.append(chunk[:take])
        visible += take
        if take < len(chunk):
            return "".join(out) + "…" + reset
        out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:][: max(0, limit - 1 - visible)])
    return "".join(out) + "…" + reset


def enter_app():
    global _in_app
    if enabled and not _in_app:
        _in_app = True
        sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H")
        sys.stdout.flush()
        atexit.register(leave_app)
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, _terminate)


def _terminate(signum, frame):
    raise SystemExit(128 + signum)


def leave_app():
    global _in_app
    if _in_app:
        _in_app = False
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


def _skull_lines(eye, jaw_open, reveal=skull.ROWS):
    rgb = skull.rgb_of(eye) if isinstance(eye, int) else eye
    return ["  " + l for l in skull.render(rgb, jaw_open, reveal)]


def _right_block(cols, tag, section, shine=None):
    rows = [""] * LOGO_H
    for i, line in enumerate(skull.title_lines(cols, shine)):
        rows[2 + i] = line
    if cols >= skull.TW:
        rows[10] = c(TEAL, TAGLINE[:tag])
        if section:
            rows[12] = c(RED, "› ", True) + c(BONE, section, True)
    return rows


def _frame(cols, eye, jaw_open, tag=None, section="", reveal=skull.ROWS, shine=None):
    left = _skull_lines(eye, jaw_open, reveal)
    right = _right_block(cols, len(TAGLINE) if tag is None else tag, section, shine)
    out = []
    for i in range(LOGO_H):
        l = left[i] if i < len(left) else ""
        pad = " " * max(0, SKULL_PAD - len(ANSI.sub("", l)))
        out.append(l + pad + right[i])
    return out


def draw_logo(cols=None, eye=RED, jaw=False, tag=None, only=None, reveal=skull.ROWS, shine=None):
    cols = skull.TW if cols is None else cols
    buf = []
    for i, line in enumerate(_frame(cols, eye, jaw, tag, _section, reveal, shine)):
        if only is None or i in only:
            buf.append(f"\x1b[{LOGO_TOP + i};1H{line}\x1b[K")
    sys.stdout.write("".join(buf))
    sys.stdout.flush()


def draw_status(tick=0, text=None):
    if text is None:
        text = status_provider() if status_provider else ""
    draw_status.last = text
    _paint_status(tick)


draw_status.last = ""


def _paint_status(tick):
    text = draw_status.last
    if text:
        line = "  " + c(GOLD, SPIN[tick % len(SPIN)], True) + " " + c(TEAL, fit(text, 8))
    else:
        line = ""
    sys.stdout.write(f"\x1b[{STATUS_ROW};1H{line}\x1b[K")
    sys.stdout.flush()


class _SkipBanner(Exception):
    pass


def banner():
    if not interactive():
        return
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    sys.stdout.write("\x1b[?25l\x1b[2J")

    def wait(seconds):
        if _select.select([fd], [], [], seconds)[0]:
            os.read(fd, 4096)
            raise _SkipBanner

    try:
        tty.setcbreak(fd)
        width = skull.TW
        for r in range(0, skull.ROWS + 1):
            draw_logo(0, DARKRED, False, 0, reveal=r)
            wait(0.045)
        for cols in range(0, width + 1, 4):
            draw_logo(cols, DARKRED, False, 0)
            wait(0.04)
        draw_logo(width, DARKRED, False, 0)
        for eye, jaw in ((RED, True), (GOLD, False), (RED, True), (GOLD, False), (RED, True), (RED, False)):
            draw_logo(width, eye, jaw, 0)
            wait(0.13)
        for n in range(0, len(TAGLINE) + 1, 2):
            draw_logo(width, RED, False, n, only=(10,))
            wait(0.015)
        draw_logo(width, RED, False)
        wait(0.25)
    except _SkipBanner:
        draw_logo(skull.TW, RED, False)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write("\x1b[?25h")
        sys.stdout.flush()


def screen(section=""):
    global _row, _section
    _section = section
    if interactive():
        draw_logo()
        draw_status()
        sys.stdout.write(f"\x1b[{STATUS_ROW + 1};1H\x1b[J\x1b[{CONTENT_ROW};1H")
        sys.stdout.flush()
        _row = CONTENT_ROW
    elif enabled:
        sys.stdout.write("\x1b[H\x1b[2J")
        print(c(GOLD, "  ☠  P L U N D R", True) + (c(GREY, "  ›  ") + c(BONE, section, True) if section else ""))
        _row = 2
        if animated and sys.stdin.isatty():
            print(c(GREY, f"  compact mode, the full logo needs {MIN_COLS}x{MIN_ROWS}"))
            _row += 1
        print()
        _row += 1
    else:
        print()


def out(text=""):
    global _row
    lines = text.splitlines() or [""]
    for line in lines:
        print(fit(line, 2) if enabled else line)
    _row = min(_row + len(lines), size()[1])


def info(lines):
    for line in lines:
        out("  " + c(GREY, line))


def pause(text="Press Enter to continue"):
    global _row
    out()
    try:
        input(f"  {text} ")
    finally:
        _row += 1


def title(text):
    print()
    print(c(GOLD, text, True))


def option(i, text):
    print(f"  {c(RED, str(i) + ')', True)} {fit(text, 6)}")


def _option_line(i, label, selected, width=1):
    number = str(i + 1).rjust(width)
    if selected:
        return f"  {c(GOLD, '▸', True)} {c(RED, number, True)}  {c(GOLD, fit(label, 12 + width), True)}"
    return f"    {c(GREY, number)}  {c(BONE, fit(label, 12 + width))}"


KEY_PATTERN = re.compile(rb"\x1b[\[O][0-9;]*[A-Za-z~]|\x1b|[\x00-\x7f]|[\x80-\xff]+")


class Resized(Exception):
    pass


def keys_of(data):
    keys = []
    for token in KEY_PATTERN.findall(data):
        if token in (b"\x1b[A", b"\x1bOA", b"k"):
            keys.append("up")
        elif token in (b"\x1b[B", b"\x1bOB", b"j", b"\t"):
            keys.append("down")
        elif token in (b"\r", b"\n"):
            keys.append("enter")
        elif token in (b"\x1b", b"q"):
            keys.append("esc")
        elif token == b"\x03":
            keys.append("ctrl-c")
        elif token == b"\x04":
            keys.append("ctrl-d")
        elif len(token) == 1 and token.isdigit():
            keys.append(token.decode())
        else:
            keys.append("other")
    return keys


def visible_options(count, top):
    return max(1, min(count, size()[1] - top - 3))


def pick(heading, options, default=0, hint="Esc back"):
    global _row
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    top = _row
    idx = max(0, min(default, len(options) - 1))
    number_width = len(str(len(options)))
    visible = visible_options(len(options), top)
    offset = max(0, min(idx - visible + 1, len(options) - visible)) if idx >= visible else 0
    hint_row = top + visible + 2
    resized = []
    old_winch = signal.signal(signal.SIGWINCH, lambda *_: resized.append(True))
    sys.stdout.write(f"\x1b[{top};1H\x1b[?25l{c(GOLD, heading, True)}\x1b[K")
    result = None

    def repaint():
        nonlocal offset
        if idx < offset:
            offset = idx
        elif idx >= offset + visible:
            offset = idx - visible + 1
        for slot in range(visible):
            i = offset + slot
            sys.stdout.write(f"\x1b[{top + 1 + slot};1H{_option_line(i, options[i], i == idx, number_width)}\x1b[K")
        position = f"   {idx + 1}/{len(options)}" if len(options) > visible else ""
        sys.stdout.write(f"\x1b[{hint_row};1H{c(GREY, f'  ↑ ↓ move   Enter select   {hint}{position}')}\x1b[K")
        sys.stdout.flush()

    try:
        tty.setcbreak(fd)
        for slot in range(visible):
            i = offset + slot
            sys.stdout.write(f"\x1b[{top + 1 + slot};1H{_option_line(i, options[i], i == idx, number_width)}\x1b[K")
            sys.stdout.flush()
            time.sleep(0.025)
        repaint()
        tick = 0
        shine = None
        while True:
            if resized:
                raise Resized
            ready, _, _ = _select.select([fd], [], [], 0.1)
            if not ready:
                tick += 1
                if shine is None and tick % 90 == 45:
                    shine = -3.0
                if shine is not None:
                    draw_logo(only=TITLE_ROWS, eye=EYE_PULSE[tick % len(EYE_PULSE)], shine=shine)
                    shine += 3.0
                    if shine > skull.TW + 3:
                        shine = None
                        draw_logo(only=TITLE_ROWS, eye=EYE_PULSE[tick % len(EYE_PULSE)])
                else:
                    draw_logo(only=EYE_ROWS, eye=EYE_PULSE[tick % len(EYE_PULSE)])
                if tick % 20 == 0:
                    draw_status(tick)
                else:
                    _paint_status(tick)
                if tick % 70 == 0:
                    for jaw in (True, False, True, False):
                        draw_logo(eye=RED, jaw=jaw)
                        time.sleep(0.09)
                continue
            data = os.read(fd, 32)
            if data == b"\x1b" and _select.select([fd], [], [], 0.03)[0]:
                data += os.read(fd, 32)
            for key in keys_of(data):
                if key == "up":
                    idx = (idx - 1) % len(options)
                    repaint()
                elif key == "down":
                    idx = (idx + 1) % len(options)
                    repaint()
                elif key == "enter":
                    result = idx
                    break
                elif key == "esc":
                    break
                elif key == "ctrl-c":
                    raise KeyboardInterrupt
                elif key == "ctrl-d":
                    raise EOFError
                elif key.isdigit() and 1 <= int(key) <= min(9, len(options)):
                    idx = int(key) - 1
                    repaint()
                    result = idx
                    break
            else:
                continue
            break
        if result is not None:
            for _ in range(2):
                row = top + 1 + idx - offset
                sys.stdout.write(f"\x1b[{row};1H{c(BONE, '  ▸ ' + str(idx + 1).rjust(number_width) + '  ' + fit(options[idx], 12 + number_width), True)}\x1b[K")
                sys.stdout.flush()
                time.sleep(0.05)
                repaint()
                time.sleep(0.05)
        sys.stdout.write(f"\x1b[{hint_row + 1};1H")
        _row = hint_row + 1
    finally:
        signal.signal(signal.SIGWINCH, old_winch)
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write("\x1b[?25h")
        sys.stdout.flush()
    return result


def success(text, lines=()):
    global _row
    if not animated:
        out(text)
        info(lines)
        return
    width = 36
    sys.stdout.write("\x1b[?25l")
    try:
        for i in range(width + 1):
            bar = c(GOLD, "━" * i, True) + c(DARKRED, "─" * (width - i))
            sys.stdout.write(f"\r  {bar}\x1b[K")
            sys.stdout.flush()
            time.sleep(0.012)
        sys.stdout.write("\r\x1b[K")
        print("  " + c(GOLD, "✓ ", True) + c(BONE, text, True))
        _row += 1
        info(lines)
        sys.stdout.flush()
        time.sleep(1.6)
    finally:
        sys.stdout.write("\x1b[?25h")
        sys.stdout.flush()


def say(line):
    with _lock:
        if _spinner:
            return
        print(line, flush=True)


def stamp(msg):
    stamp_text = f"[{time.strftime('%H:%M:%S')}]"
    if not enabled:
        return f"{stamp_text} {msg}"
    if msg.startswith("ERROR") or msg.startswith("WARNING"):
        body = c(RED, msg, True)
    elif msg.startswith("DONE"):
        body = c(GOLD, msg, True)
    elif msg.startswith("progress") or msg.startswith("download finished"):
        body = c(TEAL, msg)
    else:
        body = msg
    return f"{c(GREY, stamp_text)} {body}"


def log_line(line):
    if not enabled:
        return line
    if "ERROR" in line or "WARNING" in line:
        return c(RED, line, True)
    if "DONE:" in line:
        return c(GOLD, line, True)
    if "progress" in line or "download finished" in line:
        return c(TEAL, line)
    return c(BONE, line)


def progress_bar(pct, size_text, speed, eta):
    try:
        raw = float(pct.rstrip("%"))
    except ValueError:
        raw = 0.0
    p = max(0.0, min(100.0, raw)) if math.isfinite(raw) else 0.0
    width = 30
    fill = int(width * p / 100)
    if not enabled:
        bar = "#" * fill + "-" * (width - fill)
        return f"[{bar}] {pct:>7}  {size_text:>10}  {speed:>12}  ETA {eta:<8}"
    head = "☠" if fill < width else "$"
    done = c(GOLD, "≈" * max(0, fill - 1) + (head if fill else ""), True) if fill else ""
    rest = c(DARKRED, "." * (width - fill))
    return f"{c(GREY, '[')}{done}{rest}{c(GREY, ']')} {c(GOLD, f'{pct:>7}', True)}  {c(BONE, f'{size_text:>10}')}  {c(TEAL, f'{speed:>12}')}  ETA {c(BONE, f'{eta:<8}')}"


class Spinner:
    def __init__(self, text):
        self.text = text
        self.stop = threading.Event()
        self.thread = None

    def __enter__(self):
        global _spinner
        if not animated:
            print(f"{self.text}...")
            return self
        _spinner = self
        sys.stdout.write("\x1b[?25l")
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        return self

    def run(self):
        i = 0
        start = time.time()
        while not self.stop.is_set():
            dots = "." * (i // 3 % 4)
            with _lock:
                sys.stdout.write(f"\r  {c(GOLD, SPIN[i % len(SPIN)], True)} {c(BONE, self.text + dots)}{c(GREY, f'  {time.time() - start:.0f}s')}\x1b[K")
                sys.stdout.flush()
            i += 1
            self.stop.wait(0.08)

    def __exit__(self, *exc):
        global _spinner
        if self.thread:
            self.stop.set()
            self.thread.join()
            with _lock:
                _spinner = None
                sys.stdout.write("\r\x1b[K\x1b[?25h")
                sys.stdout.flush()
        return False
