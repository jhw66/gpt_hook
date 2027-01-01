"""Read aggregate-only Work snapshots. Never merge estimates into Codex calls."""

import json
import math
from pathlib import Path
from uuid import UUID


def _value(value, integer=False):
    if value is None:
        return None
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError("invalid Work metric")
    if integer and type(value) is not int:
        raise ValueError("invalid token estimate")
    if not integer and value > 32503680000:
        raise ValueError("invalid date")
    return value


def read_snapshot(path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    thread = str(UUID(doc["thread"]))
    source = doc["source"]
    if source not in ("history", "browser"):
        raise ValueError("unsupported source")
    for index, row in enumerate(doc["turns"]):
        ident = str(UUID(row["id"]))
        start = _value(row.get("start"))
        end = _value(row.get("end"))
        output = _value(row.get("output"), True)
        duration = None
        if output is not None and start is not None and end is not None and end > start:
            duration = end - start
        yield (
            thread,
            ident,
            {
                "id": ident,
                "start": start,
                "end": end,
                "elapsed": duration,
                "input": _value(row.get("input"), True),
                "output": output,
                "source": source,
                "position": index,
                "status": "可见文字估算" if output is not None else "缺少回复",
            },
        )


def attach_work(root, threads):
    errors = []
    grouped = {}
    for path in sorted((Path(root) / "data" / "work-sync").glob("*.json")):
        try:
            rows = list(read_snapshot(path))
        except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError):
            errors.append(path.name)
            continue
        for thread, ident, row in rows:
            if thread not in threads or "catalog_status" not in threads[thread]:
                continue
            turns = grouped.setdefault(thread, {})
            old = turns.get(ident)
            if not old or (row["source"] == "history" and row["output"] is not None) or old["output"] is None:
                row["source_file"] = path
                turns[ident] = row
    for thread, turns in grouped.items():
        chat = threads[thread]
        chat["work_turns"] = sorted(
            turns.values(), key=lambda t: (t["start"] or 0, t["position"]), reverse=True
        )
        chat["last"] = max(chat["last"], *(t["end"] or t["start"] or 0 for t in turns.values()))
    return errors
