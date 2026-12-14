import json
import re
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
DONE_LINE = re.compile(r"^(?:\[\d\d:\d\d:\d\d\] )?DONE: (.*)$")
RESOLVE_KINDS = ("embed", "page")
RESOLVE_ONLY_KEYS = ("url", "kind", "lang_label")


class Cancelled(Exception):
    pass


def validate_subdir(subdir):
    if subdir is None:
        return None
    if not isinstance(subdir, str) or not subdir:
        raise ValueError("subdir must be a non-empty relative path")
    if "\\" in subdir or "\x00" in subdir:
        raise ValueError("subdir contains forbidden characters")
    if subdir.startswith("/"):
        raise ValueError("subdir must not be absolute")
    parts = subdir.split("/")
    for part in parts:
        if not part.strip():
            raise ValueError("subdir has an empty part")
        if part in (".", ".."):
            raise ValueError("subdir must not contain . or ..")
    return "/".join(parts)


def is_queue(spec):
    return isinstance(spec, dict) and isinstance(spec.get("items"), list)


def item_label(item, index, total):
    return f"[{index}/{total}] {item.get('name', '?')}"


def build_kwargs(item, resolver):
    if not isinstance(item, dict):
        raise ValueError("item is not an object")
    if not item.get("name"):
        raise ValueError("item has no name")
    kwargs = {k: v for k, v in item.items() if k not in RESOLVE_ONLY_KEYS}
    if "data" not in kwargs:
        if not item.get("url"):
            raise ValueError("item has neither data nor url")
        if item.get("kind") not in RESOLVE_KINDS:
            raise ValueError(f"kind must be one of {', '.join(RESOLVE_KINDS)}")
        kwargs["data"], kwargs["referer"] = resolver(item)
    elif "referer" not in kwargs:
        raise ValueError("item has data but no referer")
    return kwargs


def run_queue(items, resolver, runner, log=print):
    total = len(items)
    ok = 0
    failed = 0
    for index, item in enumerate(items, 1):
        log(item_label(item if isinstance(item, dict) else {}, index, total))
        try:
            kwargs = build_kwargs(item, resolver)
            success = bool(runner(**kwargs))
        except KeyboardInterrupt:
            log(f"QUEUE CANCELLED: {ok} ok, {failed} failed, {total - index} not started")
            raise Cancelled()
        except Exception as e:
            log(f"ERROR: {e}")
            success = False
        if success:
            ok += 1
        else:
            failed += 1
    log(f"QUEUE DONE: {ok} ok, {failed} failed")
    return ok, failed


def run_spec(spec, resolver, runner, log=print):
    try:
        if is_queue(spec):
            ok, failed = run_queue(spec["items"], resolver, runner, log)
            return failed == 0
        return bool(runner(**spec))
    except Cancelled:
        return False
    except KeyboardInterrupt:
        return False


def done_names(log_path):
    path = Path(log_path)
    if not path.exists():
        return []
    names = []
    for line in path.read_text(errors="replace").splitlines():
        m = DONE_LINE.match(ANSI.sub("", line).strip())
        if m:
            names.append(m.group(1).strip())
    return names


def retry_spec(spec_path, only_failed=True, log_path=None):
    spec_path = Path(spec_path)
    spec = json.loads(spec_path.read_text())
    log_path = Path(log_path) if log_path else spec_path.with_suffix(".log")
    done = done_names(log_path) if only_failed else []
    if not is_queue(spec):
        if spec.get("name") in done:
            return {"items": []}
        return dict(spec)
    pending = list(done)
    remaining = []
    for item in spec["items"]:
        name = item.get("name") if isinstance(item, dict) else None
        if name in pending:
            pending.remove(name)
            continue
        remaining.append(dict(item) if isinstance(item, dict) else item)
    return {**{k: v for k, v in spec.items() if k != "items"}, "items": remaining}
