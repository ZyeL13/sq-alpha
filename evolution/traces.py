"""Collect real failure traces + published examples from a deployment.

Reads `logs/post_audit.log` and `cache/published_texts.json` from a
running sq-alpha checkout (read-only) and writes:

  * `evolution/traces/failure_stats.json` — reason counts for every
    validation / repair / rejection path, plus a bounded sample of
    concrete failures. This is the evidence the reflector reads.
  * `evolution/reference/published_examples.json` — the recent
    published short posts (text only) kept as voice references.

Nothing here interprets the data; counts are exact string parses of
audit lines, and unparseable lines are counted under `"?"` rather
than guessed.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

_OUT_ROOT = Path(__file__).resolve().parent


def _reason(line: str) -> str:
    m = re.search(r"reason=([A-Za-z_]+)", line)
    if m:
        return m.group(1)
    return "?"


def parse_audit_lines(lines: Iterable[str]) -> dict[str, Any]:
    """Aggregate audit log lines into counts + bounded samples."""
    counts: dict[str, Counter] = {
        "shortpost_validation": Counter(),
        "article_validation": Counter(),
        "repair_requests": Counter(),
        "rejected": Counter(),
        "events": Counter(),
    }
    samples: dict[str, list[dict[str, str]]] = {
        "shortpost_validation": [],
        "article_validation": [],
        "repair_requests": [],
        "rejected": [],
    }

    def _sample(kind: str, symbol: str, category: str, reason: str,
                cap: int = 25) -> None:
        bucket = samples[kind]
        if len(bucket) < cap:
            bucket.append({"symbol": symbol, "category": category,
                           "reason": reason})

    for raw in lines:
        line = raw.strip()
        if not line or "|" not in line:
            continue
        parts = line.split("|")
        event = parts[1] if len(parts) > 1 else ""
        if event == "VALIDATION_FAILED_SHORTPOST":
            reason = _reason(line)
            counts["shortpost_validation"][reason] += 1
            _sample("shortpost_validation",
                    parts[2] if len(parts) > 2 else "",
                    parts[3] if len(parts) > 3 else "", reason)
        elif event == "VALIDATION_FAILED":
            reason = _reason(line)
            counts["article_validation"][reason] += 1
            _sample("article_validation",
                    parts[2] if len(parts) > 2 else "",
                    parts[3] if len(parts) > 3 else "", reason)
        elif event == "REPAIR_REQUESTED":
            m = re.search(r"reasons=(.*)", line)
            if m:
                for item in m.group(1).strip().split(";"):
                    reason = item.split(":")[0].strip()
                    if reason:
                        counts["repair_requests"][reason] += 1
                        _sample("repair_requests",
                                parts[2] if len(parts) > 2 else "",
                                parts[3] if len(parts) > 3 else "", reason)
        elif event == "REJECTED" or event.startswith("REJECTED"):
            if event != "REJECTED":
                reason = event
            else:
                reason = parts[-1][:80]
            counts["rejected"][reason] += 1
            _sample("rejected",
                    parts[2] if len(parts) > 2 else "",
                    parts[3] if len(parts) > 3 else "", reason)
        counts["events"][event] += 1

    return {
        "counts": {k: dict(v.most_common()) for k, v in counts.items()},
        "samples": samples,
    }


def collect(audit_log: str | Path,
            published_texts: str | Path | None,
            out_root: str | Path = _OUT_ROOT) -> dict[str, Any]:
    """Write traces + reference files; return what was written."""
    out_root = Path(out_root)
    audit_path = Path(audit_log)
    lines = audit_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    stats = parse_audit_lines(lines)
    stats["source"] = {"audit_log": str(audit_path), "lines": len(lines)}
    traces_path = out_root / "traces" / "failure_stats.json"
    traces_path.parent.mkdir(parents=True, exist_ok=True)
    traces_path.write_text(
        json.dumps(stats, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    written: dict[str, Any] = {"traces": str(traces_path)}
    if published_texts and Path(published_texts).exists():
        try:
            data = json.loads(Path(published_texts).read_text(
                encoding="utf-8"))
        except ValueError:
            data = []
        examples = [{"format": d.get("format"), "symbol": d.get("symbol"),
                     "angle": d.get("angle"), "text": d.get("text")}
                    for d in data if isinstance(d, dict) and d.get("text")]
        ref_path = out_root / "reference" / "published_examples.json"
        ref_path.parent.mkdir(parents=True, exist_ok=True)
        ref_path.write_text(
            json.dumps(examples, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")
        written["reference"] = str(ref_path)
        written["reference_count"] = len(examples)
    return written
