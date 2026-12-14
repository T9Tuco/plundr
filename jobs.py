#!/usr/bin/env python3
import json
import re
import subprocess
from pathlib import Path

UNIT_RE = re.compile(r"^movie-[A-Za-z0-9][A-Za-z0-9_-]*$")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PROGRESS = re.compile(r"progress\s+(\d+(?:\.\d+)?)\s*%")
QUEUE_DONE = re.compile(r"QUEUE DONE:\s*(\d+)\s*ok,\s*(\d+)\s*failed")
HEADER = re.compile(r"^\s*(?:\[\d\d:\d\d:\d\d\]\s*)?\[(\d+)/(\d+)\]\s*(.*)$")
TAIL_BYTES = 262144
FINISHED = ("done", "failed", "partial", "cancelled")


def valid_unit(unit):
    return isinstance(unit, str) and bool(UNIT_RE.match(unit))


def _lines(text):
    out = []
    for raw in text.splitlines():
        line = ANSI.sub("", raw.split("\r")[-1]).strip()
        if line:
            out.append(line)
    return out


CANCELLED = re.compile(r"^\s*(?:\[[\d:]+\]\s*)?(?:QUEUE CANCELLED|cancelled)\b", re.M)


def job_state(log_text, active):
    if active:
        return "running"
    text = log_text or ""
    if CANCELLED.search(text):
        return "cancelled"
    queue = None
    for m in QUEUE_DONE.finditer(text):
        queue = m
    if queue:
        ok, failed = int(queue.group(1)), int(queue.group(2))
        if failed == 0:
            return "done"
        return "partial" if ok > 0 else "failed"
    if any(HEADER.match(l) for l in _lines(text)):
        return "failed"
    if re.search(r"^\s*(?:\[[\d:]+\]\s*)?DONE:", text, re.M):
        return "done"
    return "failed"


def job_progress(log_text):
    percent = None
    for m in PROGRESS.finditer(log_text or ""):
        percent = float(m.group(1))
    lines = _lines(log_text or "")
    return percent, (lines[-1] if lines else "")


def queue_position(log_text):
    pos = None
    for line in _lines(log_text or ""):
        m = HEADER.match(line)
        if m:
            pos = (int(m.group(1)), int(m.group(2)))
    return pos


def _queue_name(log_text):
    name = ""
    for line in _lines(log_text or ""):
        m = HEADER.match(line)
        if m:
            name = m.group(3).strip()
    return name


def read_tail(path, limit=TAIL_BYTES):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - limit))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return None


def read_spec(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def spec_for_retry(log_dir, unit):
    if not valid_unit(unit):
        return None
    return read_spec(Path(log_dir) / f"{unit}.json")


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def spec_label(spec):
    if isinstance(spec, dict):
        items = spec.get("items")
        if isinstance(items, list):
            return f"queue of {len(items)}"
        name = spec.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return ""


def list_jobs(log_dir, is_active):
    try:
        logs = list(Path(log_dir).glob("movie-*.log"))
    except OSError:
        return []
    jobs = []
    for log in logs:
        unit = log.stem
        when = _mtime(log)
        text = read_tail(log)
        if text is None:
            continue
        try:
            active = bool(is_active(unit))
        except Exception:
            active = False
        spec = read_spec(log.with_suffix(".json"))
        state = job_state(text, active)
        percent, _ = job_progress(text)
        if state == "done":
            percent = 100.0
        label = spec_label(spec) or _queue_name(text) or unit
        jobs.append({"unit": unit, "log": log, "spec": spec, "state": state, "percent": percent, "label": label, "mtime": when})
    jobs.sort(key=lambda j: (j["mtime"], j["unit"]), reverse=True)
    return jobs


def _systemctl_code(result):
    code = getattr(result, "returncode", result)
    return code


def cancel_job(unit, systemctl):
    if not valid_unit(unit):
        return False
    try:
        return _systemctl_code(systemctl(["stop", unit])) == 0
    except Exception:
        return False


def remove_job(unit, log_dir, active=None):
    if not valid_unit(unit):
        return False
    check = active or is_active
    try:
        if check(unit):
            return False
    except Exception:
        return False
    base = Path(log_dir)
    removed = False
    for suffix in (".log", ".json"):
        try:
            (base / f"{unit}{suffix}").unlink()
            removed = True
        except FileNotFoundError:
            pass
        except OSError:
            return False
    return removed


def clear_finished(log_dir, active, keep=10):
    finished = [j for j in list_jobs(log_dir, active) if j["state"] in FINISHED]
    count = 0
    for job in finished[max(0, keep):]:
        if remove_job(job["unit"], log_dir, active):
            count += 1
    return count


def run_systemctl(args):
    return subprocess.run(["systemctl", *args], capture_output=True).returncode


def list_running_text():
    r = subprocess.run(["systemctl", "list-units", "movie-*", "--state=running,activating", "--no-legend", "--plain"], capture_output=True, text=True)
    if r.returncode != 0:
        raise OSError("systemctl failed")
    return r.stdout


def active_checker(lister=None):
    try:
        units = active_units(lister, strict=True)
    except OSError:
        return lambda unit: True
    return units.__contains__


def active_units(lister=None, strict=False):
    units = set()
    try:
        out = (lister or list_running_text)()
    except OSError:
        if strict:
            raise
        return units
    for line in (out or "").splitlines():
        parts = line.split()
        if parts:
            units.add(parts[0].removesuffix(".service"))
    return units


def is_active(unit):
    return unit in active_units()
