"""CLI for the sq-alpha self-evolution harness (GEPA-lite).

    python -m evolution.loop init
    python -m evolution.loop collect
    python -m evolution.loop eval [--variant DIR] [--stub]
    python -m evolution.loop propose [--stub] [--notes "..."]
    python -m evolution.loop loop --generations 2 [--stub]
    python -m evolution.loop apply evolution/proposals/<id>
    python -m evolution.loop verify

What the loop does, in order:

  1. evaluate the baseline brain on the fixed eval set with the real
     validators;
  2. reflect on the measured failures + the deployment traces and
     propose a small edit to `content-brain/distilled.md`;
  3. run the deterministic gates (schema, source citation, anchor,
     size budget, retention) — a failing candidate is discarded
     before any evaluation spend;
  4. evaluate the candidate on a minibatch, and if it is not worse
     than baseline on the full set, score it with the blind judge;
  5. keep the best candidate and write a human-reviewable proposal
     under `evolution/proposals/<id>/` — `content-brain/` is NEVER
     touched by `loop`; only `apply` (a deliberate human action)
     writes the winning digest and appends a row to
     `docs/experiments.md`.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import stat
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional

# Production parity: production runs with all three rebuild flags
# on (.env on the VPS), and config.py reads them at import. The
# harness clone's .env carries only provider keys, so without
# this the eval measured a stricter-than-production validator —
# e.g. the minimalist case prompt promises an 18-word floor
# (build_shortpost_prompt) while validate_shortpost enforced 25
# with REBUILD_ANGLES off, manufacturing too_short_words
# failures production would not produce.
#
# Mechanism (audit round 6 A-H1 + A2, round 7 A2-R): the
# expected value of each flag is resolved deterministically
# from BOTH channels — the process environment and the repo
# .env file config.py's load_dotenv() reads — never from
# whichever channel happened to be loaded first. Precedence:
# an explicit operator env value wins over .env, an explicit
# .env value (including a false rollback) wins over the
# production default, and a flag set in neither defaults to
# production (true). Values parse exactly like
# config._rebuild_flag. Resolving from os.environ alone was
# import-order dependent: config-first, load_dotenv() had
# already copied .env into os.environ; loop-first it had not,
# so an explicit .env rollback was silently overridden on
# the normal CLI path. load_dotenv() never overrides an
# existing env var, so an env value that differs from the
# .env value can only be the operator's, and an env value
# equal to the .env value parses the same either way — that
# is what makes the resolution order-independent.
#
# Unset flags are seeded into os.environ (with the resolved
# value, not blindly "true") only for the imports below, then
# removed again so they cannot leak into unrelated
# subprocesses (that broke test_dry_run_pool, which inherits
# the test process env). Seeding alone is still import-order
# dependent for modules imported before this one, so
# _parity_context (below) reconciles every loaded first-party
# module to the expected value for the duration of each
# harness command and restores afterwards. The measured
# validator therefore does not depend on which module the
# operator (or the test suite) imported first, every flag-set
# combination imports cleanly, and parity never leaks into
# unrelated code sharing the process.
_PARITY_FLAGS = ("REBUILD_ANGLES", "REBUILD_SCORING",
                 "REBUILD_SIMILARITY")
# Test/operator hook: point parity at a specific .env file
# instead of the repo-root one config.py loads.
DOTENV_ENV = "SQ_ALPHA_EVOLUTION_DOTENV"

REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_flag(value: str) -> bool:
    # Mirrors config._env_bool fail-closed parsing: only an
    # explicit true value is on; garbage is off, never on.
    return value.strip().lower() in ("true", "1", "yes", "on")


def _dotenv_flag_values() -> dict[str, str]:
    """REBUILD_* values from the .env file, read directly so
    the result does not depend on whether config.py's
    load_dotenv() has already run."""
    path = Path(os.environ.get(DOTENV_ENV)
                or REPO_ROOT / ".env")
    if not path.is_file():
        return {}
    try:
        from dotenv import dotenv_values
        raw = dotenv_values(path)
    except Exception:
        raw = {}
        for line in path.read_text(
                encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            if "=" in line and not line.startswith("#"):
                key, _, val = line.partition("=")
                raw[key.strip()] = val.strip().strip("\"'")
    return {name: raw[name] for name in _PARITY_FLAGS
            if raw.get(name) is not None}


def _parity_expected() -> dict[str, bool]:
    """Resolved parity value per flag, recomputed on every
    call so an env/.env change between commands is honoured
    instead of a stale import-time snapshot."""
    dotenv = _dotenv_flag_values()
    expected: dict[str, bool] = {}
    for name in _PARITY_FLAGS:
        env_val = os.environ.get(name)
        dotenv_val = dotenv.get(name)
        if env_val is not None and env_val != dotenv_val:
            expected[name] = _parse_flag(env_val)
        elif dotenv_val is not None:
            expected[name] = _parse_flag(dotenv_val)
        elif env_val is not None:
            expected[name] = _parse_flag(env_val)
        else:
            expected[name] = True
    return expected


def _natural_flag(name: str, dotenv: dict[str, str]) -> bool:
    """What config.py would capture with no parity at all:
    env, else .env (via load_dotenv), else its false
    default. Used to restore modules first imported inside
    a parity context."""
    if name in os.environ:
        return _parse_flag(os.environ[name])
    if name in dotenv:
        return _parse_flag(dotenv[name])
    return False


_PARITY_SEEDED = [name for name in _PARITY_FLAGS
                  if name not in os.environ]
for _name, _value in _parity_expected().items():
    if _name in _PARITY_SEEDED:
        os.environ[_name] = "true" if _value else "false"

try:
    from evolution import constitution, evalset, evaluate, gates, judge, mutate, traces
finally:
    for _name in _PARITY_SEEDED:
        os.environ.pop(_name, None)
    del _PARITY_SEEDED
BRAIN_DIR = REPO_ROOT / "content-brain"
DISTILLED = BRAIN_DIR / "distilled.md"
EVALSET_PATH = Path(__file__).resolve().parent / "evalset" / "cases.jsonl"
TRACES_PATH = Path(__file__).resolve().parent / "traces" / "failure_stats.json"
PROPOSALS_DIR = Path(__file__).resolve().parent / "proposals"
REFERENCE_PATH = (Path(__file__).resolve().parent / "reference"
                  / "published_examples.json")
EXPERIMENTS_DOC = REPO_ROOT / "docs" / "experiments.md"
LIVE_PROVIDERS = ["deepseek", "coarena_luna", "groq"]

# ---------------------------------------------------------------- stubs
_STUB_BAD_BODY = (
    "Price and volume told two different stories this session, with "
    "7.8% of nothing matching any figure the tape ever printed in the "
    "open record.")
_STUB_GOOD_BODY = (
    "Price and volume told two different stories this session, and the "
    "gap between them is the only record worth keeping while the tape "
    "stays open for anyone reading closely.")


def stub_generate(prompt: str, _system: str) -> Optional[str]:
    """Offline stand-in for the model: emits the dominant failure
    (an invented figure) unless the candidate brain carries the
    stub rule that tells it to cite exactly or omit."""
    return _STUB_GOOD_BODY if mutate.STUB_MARKER in prompt else _STUB_BAD_BODY


def stub_judge(_system: str, _prompt: str) -> Optional[str]:
    return json.dumps({"scores": {"A": 5, "B": 5}, "winner": "tie",
                       "notes": "stub judge"})


def _live_generate(prompt: str, system_prompt: str) -> Optional[str]:
    import llm
    return llm.generate(prompt, system_prompt=system_prompt,
                        output_format="json", max_tokens=2000,
                        temperature=0.75, providers=LIVE_PROVIDERS,
                        thinking="disabled")


def _live_judge(system_prompt: str, prompt: str) -> Optional[str]:
    import llm
    return llm.generate(prompt, system_prompt=system_prompt,
                        output_format="json", max_tokens=600,
                        temperature=0.0, providers=LIVE_PROVIDERS,
                        thinking="disabled")


def _live_reflect(system_prompt: str, prompt: str) -> Optional[str]:
    import llm
    return llm.generate(prompt, system_prompt=system_prompt,
                        output_format="json", max_tokens=1600,
                        temperature=0.3, providers=LIVE_PROVIDERS,
                        thinking="disabled")


# ---------------------------------------------------------------- utils
def _load_cases() -> list[dict[str, Any]]:
    if not EVALSET_PATH.exists():
        raise SystemExit("eval set missing; run `python -m evolution.loop init`")
    return evalset.load_evalset(EVALSET_PATH)


def _load_traces() -> dict[str, Any]:
    if TRACES_PATH.exists():
        return json.loads(TRACES_PATH.read_text(encoding="utf-8"))
    return {}


def _stamp() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d-%H%M%S")


def _reflection_inputs(baseline: dict[str, Any]) -> dict[str, Any]:
    failed = [{"case_id": c["case_id"], "reason": c["reason"]}
              for c in baseline["cases"] if not c["ok"]]
    return {
        "failed_cases": failed,
        "eval_summary": {
            "total": baseline["total"],
            "passed": baseline["passed"],
            "failure_counts": baseline["failure_reasons"],
        },
    }


def select_minibatch(cases: list[dict[str, Any]],
                     size: int) -> list[dict[str, Any]]:
    """First ``size`` cases covering distinct angles, then fill.

    ``cases[:3]`` measured only the head of the seed list (two
    angle-None cases + skeptic), so the minibatch gate never saw
    the minimalist/contrarian/structuralist contracts the full
    eval would judge. Stratify by angle first, preserve seed
    order within each pass.
    """
    if size >= len(cases):
        return list(cases)
    picked: list[dict[str, Any]] = []
    seen_angles: set[Any] = set()
    for case in cases:
        if len(picked) >= size:
            break
        if case.get("angle") not in seen_angles:
            picked.append(case)
            seen_angles.add(case.get("angle"))
    for case in cases:
        if len(picked) >= size:
            break
        if case not in picked:
            picked.append(case)
    return picked


def _baseline_subset_rate(baseline: dict[str, Any],
                          case_ids: set[str]) -> float:
    """Baseline pass rate on a case subset, from the measured run.

    Re-generating the minibatch baseline (the old behaviour)
    compared the candidate against a fresh temperature-0.75
    sample instead of the baseline the verdict uses, and paid
    for the extra calls.
    """
    rows = [c for c in baseline["cases"] if c["case_id"] in case_ids]
    if not rows:
        return 0.0
    return round(sum(1 for c in rows if c["ok"]) / len(rows), 4)


def _judge_variant(cases: list[dict[str, Any]], baseline: dict[str, Any],
                   variant: dict[str, Any],
                   judge_fn: Callable[[str, str], Optional[str]]
                   ) -> dict[str, int]:
    base_text = {c["case_id"]: c["text"] for c in baseline["cases"]}
    var_text = {c["case_id"]: c["text"] for c in variant["cases"]}
    results: list[Optional[int]] = []
    for case in cases:
        b, v = base_text.get(case["id"], ""), var_text.get(case["id"], "")
        if not b or not v or b == v:
            # Not a tie: the judge never saw this pair. Counting it
            # as tie manufactured valid-looking verdicts (audit M1
            # residual: 7 empty baseline texts -> tie:7, judge
            # called 0 times, clean variant). Invalid feeds the
            # fail-closed guard in evaluate.compare instead.
            results.append(None)
            continue
        results.append(judge.judge_pair(case, b, v, judge_fn))
    return judge.tally(results)


# ------------------------------------------------- proposal signing (H2)
# Round 1 bound proposals with a public, unkeyed SHA-256 digest.
# The re-audit rejected that under a deliberate proposal-dir writer:
# anyone can recompute an unkeyed hash, so a wholly fabricated,
# never-evaluated proposal could carry a "valid" digest, and the
# human-reviewed REPORT.md was not bound at all. Round 2 signs with
# HMAC-SHA256 under a key that lives OUTSIDE the repo and outside
# the proposal directory, and the signed payload includes the
# REPORT.md hash. Threat model: proposal-dir / commit / PR writers
# and LLM processes without key access cannot forge or swap a
# proposal. Honest boundary: anyone who can read the key file
# (same OS user) can forge; apply remains a deliberate human action.
KEY_ENV = "SQ_ALPHA_EVOLUTION_KEY"
KEY_FILE_ENV = "SQ_ALPHA_EVOLUTION_KEY_FILE"
# Key hygiene (audit N1): key secrecy is the sole root of the H2
# guarantee, so a loose-permission or weak pre-existing key must
# fail closed with a clear message instead of being silently
# accepted — a 0644 key widens the same-OS-user boundary to any
# local user, and a short key is offline-brute-forceable from any
# signed proposal. The generated key is 64 hex chars.
MIN_KEY_LENGTH = 32


class KeyUnavailable(Exception):
    """No usable signing key; message tells the operator what to do."""


def _key_file_path() -> Path:
    raw = os.environ.get(KEY_FILE_ENV)
    if raw:
        return Path(raw).expanduser()
    return Path.home() / ".config" / "sq-alpha" / "evolution.key"


def _check_key_path_outside_repo(path: Path) -> None:
    resolved = path.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        raise KeyUnavailable(
            f"signing key file must live outside the repo tree: {path}")


def _validate_key_material(value: str, source: str) -> bytes:
    """Strip + minimum-length check; never echoes the value."""
    value = value.strip()
    if len(value) < MIN_KEY_LENGTH:
        raise KeyUnavailable(
            f"evolution signing key from {source} is too weak "
            f"({len(value)} chars, minimum {MIN_KEY_LENGTH}); "
            "generate a strong key with "
            "`python -m evolution.loop init` or set a longer "
            f"{KEY_ENV}")
    return value.encode("utf-8")


def _check_key_parent_dir(path: Path) -> None:
    """Refuse a key whose parent directory is replaceable (A1).

    Directory write permission governs rename: a 0600 key in a
    group/world-writable parent can be renamed aside and replaced
    with an attacker's key, widening the same-OS-user boundary
    exactly as a 0644 key file did. A writable parent WITH the
    sticky bit (e.g. /tmp, 1777) does not let others rename
    entries they do not own, so it is not refused. Scope is the
    immediate parent (auditor acceptance): ancestors above it are
    not checked — a writable grandparent can rename the parent
    directory itself, which remains a documented residual, and
    checking every ancestor false-refuses common group-writable
    home/workspace setups."""
    parent = path.resolve().parent
    try:
        mode = parent.stat().st_mode
    except OSError:
        return
    if mode & 0o022 and not mode & stat.S_ISVTX:
        raise KeyUnavailable(
            f"evolution signing key directory {parent} is "
            f"mode {stat.S_IMODE(mode):04o} (group/world-"
            "writable): the key file could be renamed and "
            "replaced by another local user — refusing. "
            f"`chmod 700 {parent}` or move the key under a "
            "directory only you can write")


def _read_key_file(path: Path) -> bytes:
    """Read an existing key file with hygiene checks (N1/A1):
    regular file, no group/world access, parent not
    group/world-writable, minimum length. Fail closed."""
    try:
        st = path.stat()
    except OSError:
        raise KeyUnavailable(
            f"no evolution signing key found (looked at {path}); "
            "run `python -m evolution.loop init` to generate one, or "
            f"set {KEY_ENV} / {KEY_FILE_ENV}") from None
    if not stat.S_ISREG(st.st_mode):
        raise KeyUnavailable(
            f"evolution signing key path is not a regular file: {path}")
    _check_key_parent_dir(path)
    mode = stat.S_IMODE(st.st_mode)
    if mode & 0o077:
        raise KeyUnavailable(
            f"evolution signing key file {path} is mode {mode:04o}; "
            "refusing a group/world-accessible key — "
            f"`chmod 600 {path}` if it is really yours, or delete it "
            "and regenerate with `python -m evolution.loop init`")
    try:
        value = path.read_text(encoding="utf-8")
    except OSError:
        raise KeyUnavailable(
            f"evolution signing key file unreadable: {path}") from None
    return _validate_key_material(value, f"key file {path}")


def _load_key() -> bytes:
    """Signing key from env, else key file. Never generates one:
    a missing key is an operator error (run `init`), not something
    propose/loop/apply may silently paper over. A weak or
    loose-permission key is refused the same way (N1). An empty or
    whitespace-only env var counts as unset and falls through to
    the key file."""
    env_key = os.environ.get(KEY_ENV, "").strip()
    if env_key:
        return _validate_key_material(env_key, f"{KEY_ENV} env var")
    path = _key_file_path()
    _check_key_path_outside_repo(path)
    return _read_key_file(path)


def _ensure_key_file() -> str:
    """init-only: generate the key file if missing (0600, parent
    0700), never overwrite an existing one. An existing key is
    validated (regular file, 0600-or-tighter, minimum length)
    before being reported as kept — init success must imply a
    usable key (N1). Returns a status line that never contains
    the key value."""
    env_key = os.environ.get(KEY_ENV, "").strip()
    if env_key:
        _validate_key_material(env_key, f"{KEY_ENV} env var")
        return f"signing key: using {KEY_ENV} from environment"
    path = _key_file_path()
    _check_key_path_outside_repo(path)
    if os.path.lexists(path):
        _read_key_file(path)  # raises on loose/weak/empty/directory
        return f"signing key: existing key file kept ({path})"
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, stat.S_IRWXU)
    # The parent was just tightened to 0700; verify it (a shared
    # pre-existing parent is chmodded, per existing behavior).
    _check_key_parent_dir(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, (secrets.token_hex(32) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    return f"signing key: generated {path} (0600, outside repo)"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _signed_core(*, proposal_id: str, summary: str,
                 ops: list[dict[str, Any]], verdict: dict[str, Any],
                 baseline_pass_rate: float,
                 variant_pass_rate: float,
                 baseline_distilled_sha256: str,
                 proposal_distilled_sha256: str,
                 report_sha256: str) -> dict[str, Any]:
    """Everything apply trusts, including the reviewed REPORT.md."""
    return {
        "id": proposal_id,
        "summary": summary,
        "ops": ops,
        "verdict": verdict,
        "pass_rates": {"baseline": baseline_pass_rate,
                       "variant": variant_pass_rate},
        "baseline_distilled_sha256": baseline_distilled_sha256,
        "proposal_distilled_sha256": proposal_distilled_sha256,
        "report_sha256": report_sha256,
    }


def _sign_core(core: dict[str, Any], key: bytes) -> str:
    canonical = json.dumps(core, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hmac.new(key, canonical.encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _require_key() -> bool:
    """propose/loop sign proposals; fail before any eval spend if
    no key is configured. Never generates one implicitly."""
    try:
        _load_key()
    except KeyUnavailable as exc:
        print(f"signing key unavailable: {exc}", file=sys.stderr)
        return False
    return True


def _sanitize_row_field(value: Any) -> str:
    """One experiments-table cell: no newline or '|' can survive."""
    return re.sub(r"[\r\n|]+", " ", str(value)).strip()


def _write_proposal(proposal_id: str, ops: list[dict[str, Any]],
                    summary: str, gate: gates.GateResult,
                    baseline: dict[str, Any], variant: dict[str, Any],
                    verdict: dict[str, Any], mode: str,
                    candidates: list[dict[str, Any]] | None = None,
                    judge_tally: dict[str, int] | None = None,
                    baseline_text: str | None = None
                    ) -> Path:
    if baseline_text is None:
        baseline_text = DISTILLED.read_text(encoding="utf-8")
    key = _load_key()  # raises KeyUnavailable; never auto-generates
    baseline_hash = _sha256_text(baseline_text)
    out = PROPOSALS_DIR / proposal_id
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "id": proposal_id,
        "created_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "mode": mode,
        "summary": summary,
        "ops": ops,
        "gates": {"ok": gate.ok, "errors": gate.errors,
                  "baseline_words": gate.baseline_words,
                  "candidate_words": gate.candidate_words,
                  "retention": gate.retention},
        "eval": {"baseline": baseline, "variant": variant,
                 "verdict": verdict, "judge": judge_tally},
        "candidates": candidates or [],
    }
    report_text = _render_report(payload)
    core = _signed_core(
        proposal_id=proposal_id, summary=summary, ops=ops,
        verdict=verdict,
        baseline_pass_rate=baseline["pass_rate"],
        variant_pass_rate=variant["pass_rate"],
        baseline_distilled_sha256=baseline_hash,
        proposal_distilled_sha256=_sha256_text(gate.new_text),
        report_sha256=_sha256_text(report_text))
    payload["signature"] = {
        "alg": "hmac-sha256",
        "value": _sign_core(core, key),
        "baseline_distilled_sha256": baseline_hash,
        "proposal_distilled_sha256": core["proposal_distilled_sha256"],
        "report_sha256": core["report_sha256"],
    }
    (out / "distilled.md").write_text(gate.new_text, encoding="utf-8")
    (out / "REPORT.md").write_text(report_text, encoding="utf-8")
    (out / "proposal.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return out


def _render_report(p: dict[str, Any]) -> str:
    b, v = p["eval"]["baseline"], p["eval"]["variant"]
    lines = [
        f"# Evolution proposal {p['id']} ({p['mode']})",
        "",
        f"**Summary:** {p['summary'] or '(none)'}",
        "",
        "The persona constitution is untouched. This proposal only edits "
        "`content-brain/distilled.md`; the digest still cites frozen "
        "brain files, and every deterministic validator ran unchanged.",
        "",
        "## Ops",
        "",
    ]
    for i, op in enumerate(p["ops"]):
        lines.append(f"{i + 1}. `{op.get('section')}` / "
                     f"`{op.get('action')}` — source `{op.get('source', '')}`")
        if op.get("old"):
            lines.append(f"   - old: {op['old']}")
        if op.get("new"):
            lines.append(f"   - new: {op['new']}")
        lines.append(f"   - rationale: {op.get('rationale', '')}")
    lines += [
        "",
        "## Gates",
        "",
        f"- ok: **{p['gates']['ok']}**",
        f"- errors: {p['gates']['errors'] or 'none'}",
        f"- words: baseline {p['gates']['baseline_words']} → "
        f"candidate {p['gates']['candidate_words']}",
        f"- retention: {p['gates']['retention']}",
        "",
        "## Eval (same inputs, same validators, one attempt per case)",
        "",
        "| metric | baseline | candidate |",
        "|---|---|---|",
        f"| pass rate | {b['pass_rate']:.2f} ({b['passed']}/{b['total']}) | "
        f"{v['pass_rate']:.2f} ({v['passed']}/{v['total']}) |",
        f"| mean chars | {b['mean_chars']} | {v['mean_chars']} |",
        f"| mean words | {b['mean_words']} | {v['mean_words']} |",
        f"| unique openings | {b['unique_openings']} | {v['unique_openings']} |",
        f"| failure reasons | {b['failure_reasons']} | "
        f"{v['failure_reasons']} |",
        "",
        f"**Verdict:** {p['eval']['verdict']['verdict']} "
        f"(by {p['eval']['verdict']['by']})",
        "",
    ]
    lines += [
        "**Signature:** HMAC-SHA256 over ops, verdict, pass rates, and "
        "the baseline / proposal distilled.md / this REPORT.md hashes, "
        "keyed from outside the repo. `apply` refuses unsigned, "
        "forged, swapped, or baseline-drifted proposals; `--force` "
        "bypasses only the verdict check.",
        "",
    ]
    if p["eval"].get("judge"):
        j = p["eval"]["judge"]
        lines += [f"**Blind judge:** variant {j.get('variant', 0)} · "
                  f"baseline {j.get('baseline', 0)} · "
                  f"tie {j.get('tie', 0)} · invalid {j.get('invalid', 0)}",
                  ""]
    if p.get("candidates"):
        lines += ["## Loop generations", "",
                  "| gen | pass_rate | gates | decision |", "|---|---|---|---|"]
        for c in p["candidates"]:
            lines.append(f"| {c['gen']} | {c['pass_rate']:.2f} | "
                         f"{c['gates_ok']} | {c['decision']} |")
        lines.append("")
    lines += [
        "## Human follow-up before merging",
        "",
        "- Read the ops above; the rationale must match a frozen brain "
        "file's existing rule (the citation is checked).",
        "- If the rule is new in substance, also add it to the cited "
        "source file (`content-brain/<file>.md`) so that distilled stays "
        "derived, per the curator rule in `content-brain/README.md`.",
        "- Apply with `python -m evolution.loop apply "
        f"evolution/proposals/{p['id']}` only after reading this report.",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- cmds
def cmd_init(args: argparse.Namespace) -> int:
    manifest = constitution.init_manifest(REPO_ROOT, force=args.force)
    cases = evalset.build_evalset()
    evalset.save_evalset(cases, EVALSET_PATH)
    print(f"manifest: {len(manifest['frozen'])} frozen files")
    print(f"evalset: {len(cases)} cases -> {EVALSET_PATH}")
    try:
        print(_ensure_key_file())
    except (KeyUnavailable, OSError) as exc:
        print(f"signing key setup FAILED: {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    audit = Path(args.audit_log) if args.audit_log else \
        REPO_ROOT / "logs" / "post_audit.log"
    published = Path(args.published) if args.published else \
        REPO_ROOT / "cache" / "published_texts.json"
    if not audit.exists():
        print(f"audit log not found: {audit}", file=sys.stderr)
        return 2
    written = traces.collect(audit, published if published.exists() else None)
    print(json.dumps(written, indent=2))
    return 0


def _eval_report(variant_dir: str | Path | None, stub: bool,
                 do_judge: bool, cases: list[dict[str, Any]],
                 samples: int = 1
                 ) -> tuple[dict[str, Any], Optional[dict[str, Any]],
                            dict[str, int] | None]:
    gen_fn = stub_generate if stub else _live_generate
    baseline = evaluate.evaluate_brain(cases, gen_fn, BRAIN_DIR,
                                       samples=samples)
    if variant_dir is None:
        return baseline, None, None
    variant = evaluate.evaluate_brain(cases, gen_fn, variant_dir,
                                      samples=samples)
    tally = None
    if do_judge:
        judge_fn = stub_judge if stub else _live_judge
        tally = _judge_variant(cases, baseline, variant, judge_fn)
    return baseline, variant, tally


def cmd_eval(args: argparse.Namespace) -> int:
    violations = constitution.verify(REPO_ROOT)
    if violations:
        print("CONSTITUTION VIOLATION:\n- " + "\n- ".join(violations),
              file=sys.stderr)
        return 2
    cases = _load_cases()
    baseline, variant, tally = _eval_report(
        args.variant, args.stub, args.judge, cases,
        samples=args.samples)
    payload: dict[str, Any] = {"baseline": baseline}
    if variant is not None:
        payload["variant"] = variant
        payload["judge"] = tally
        payload["verdict"] = evaluate.compare(baseline, variant, tally)
    _strip_cases(payload)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def _strip_cases(obj: Any) -> None:
    """Drop per-case text from printed JSON (keeps stdout readable)."""
    if isinstance(obj, dict):
        for key in list(obj):
            if key == "cases":
                obj["cases"] = [{"case_id": c["case_id"], "ok": c["ok"],
                                 "reason": c["reason"]}
                                for c in obj[key]]
            else:
                _strip_cases(obj[key])
    elif isinstance(obj, list):
        for item in obj:
            _strip_cases(item)


def _propose_once(cases: list[dict[str, Any]], traces_data: dict[str, Any],
                  stub: bool, notes: str, baseline_text: str,
                  baseline_eval: dict[str, Any],
                  history: dict[str, list[str]]
                  ) -> tuple[list[dict[str, Any]], str, gates.GateResult]:
    inputs = _reflection_inputs(baseline_eval)
    prompt = mutate.build_reflection_prompt(
        baseline_text, traces_data, inputs["failed_cases"],
        accepted_history=history.get("accepted"),
        rejected_history=history.get("rejected"), notes=notes,
        eval_summary=inputs["eval_summary"])
    if stub:
        reply = mutate.stub_reflect(baseline_text, traces_data,
                                    inputs["failed_cases"])
    else:
        reply = _live_reflect(mutate.REFLECT_SYSTEM, prompt)
    ops, summary = mutate.parse_ops(reply)
    gate = gates.validate_ops(ops, baseline_text, BRAIN_DIR)
    target_errors = mutate.validate_targets(
        ops, inputs["eval_summary"]["failure_counts"])
    if target_errors:
        # Wrong-target reflection is a gate failure: discard
        # before any evaluation spend, exactly like a schema or
        # citation failure.
        gate = gates.GateResult(
            ok=False, errors=gate.errors + target_errors,
            new_text=gate.new_text,
            baseline_words=gate.baseline_words,
            candidate_words=gate.candidate_words,
            retention=gate.retention)
    return ops, summary, gate


def cmd_propose(args: argparse.Namespace) -> int:
    violations = constitution.verify(REPO_ROOT)
    if violations:
        print("CONSTITUTION VIOLATION:\n- " + "\n- ".join(violations),
              file=sys.stderr)
        return 2
    if not _require_key():
        return 2
    cases = _load_cases()
    baseline_text = DISTILLED.read_text(encoding="utf-8")
    gen_fn = stub_generate if args.stub else _live_generate
    baseline_eval = evaluate.evaluate_brain(cases, gen_fn, BRAIN_DIR)
    ops, summary, gate = _propose_once(
        cases, _load_traces(), args.stub, args.notes, baseline_text,
        baseline_eval, {})
    if not gate.ok:
        print("GATE FAILED:\n- " + "\n- ".join(gate.errors), file=sys.stderr)
        return 3
    variant_dir = _write_candidate_dir(gate.new_text, "candidate")
    variant_eval = evaluate.evaluate_brain(cases, gen_fn, variant_dir)
    judge_fn = stub_judge if args.stub else _live_judge
    tally = _judge_variant(cases, baseline_eval, variant_eval, judge_fn)
    verdict = evaluate.compare(baseline_eval, variant_eval, tally)
    pid = _stamp()
    out = _write_proposal(pid, ops, summary, gate, baseline_eval,
                          variant_eval, verdict,
                          "stub" if args.stub else "live",
                          judge_tally=tally,
                          baseline_text=baseline_text)
    shutil.rmtree(variant_dir, ignore_errors=True)
    print(f"proposal written: {out}")
    print(f"verdict: {verdict['verdict']} (by {verdict['by']}), "
          f"pass_rate {baseline_eval['pass_rate']:.2f} -> "
          f"{variant_eval['pass_rate']:.2f}")
    return 0


def _write_candidate_dir(distilled_text: str, name: str) -> Path:
    """Temp brain directory with the candidate distilled.md."""
    base = Path(__file__).resolve().parent / "proposals" / ".work" / name
    base.mkdir(parents=True, exist_ok=True)
    (base / "distilled.md").write_text(distilled_text, encoding="utf-8")
    return base


def cmd_loop(args: argparse.Namespace) -> int:
    violations = constitution.verify(REPO_ROOT)
    if violations:
        print("CONSTITUTION VIOLATION:\n- " + "\n- ".join(violations),
              file=sys.stderr)
        return 2
    if not _require_key():
        return 2
    cases = _load_cases()
    traces_data = _load_traces()
    baseline_text = DISTILLED.read_text(encoding="utf-8")
    gen_fn = stub_generate if args.stub else _live_generate
    judge_fn = stub_judge if args.stub else _live_judge
    samples = max(1, args.samples)
    baseline_eval = evaluate.evaluate_brain(cases, gen_fn, BRAIN_DIR,
                                            samples=samples)
    print(f"baseline: pass_rate {baseline_eval['pass_rate']:.2f} "
          f"({baseline_eval['passed']}/{baseline_eval['total']}) "
          f"reasons={baseline_eval['failure_reasons']}")

    history: dict[str, list[str]] = {"accepted": [], "rejected": []}
    generations: list[dict[str, Any]] = []
    best: Optional[dict[str, Any]] = None

    for gen in range(1, args.generations + 1):
        ops, summary, gate = _propose_once(
            cases, traces_data, args.stub, args.notes, baseline_text,
            baseline_eval, history)
        record: dict[str, Any] = {
            "gen": gen, "summary": summary, "ops": ops,
            "gates_ok": gate.ok, "gate_errors": gate.errors,
            "pass_rate": 0.0, "decision": "gate_failed",
        }
        if not gate.ok:
            print(f"gen {gen}: GATE FAILED: {gate.errors}")
            history["rejected"].append(summary or f"gen {gen} gate failure")
            generations.append(record)
            continue
        variant_dir = _write_candidate_dir(gate.new_text, f"gen{gen}")
        # minibatch first: a candidate that loses on the stratified
        # subset never pays for the full-set evaluation. The
        # baseline side reuses the measured baseline outcomes.
        mini = select_minibatch(cases, args.minibatch)
        mini_base_rate = _baseline_subset_rate(
            baseline_eval, {c["id"] for c in mini})
        mini_var = evaluate.evaluate_brain(mini, gen_fn, variant_dir,
                                           samples=samples)
        targets = [op.get("targets_failure") for op in ops]
        print(f"gen {gen}: minibatch {mini_base_rate:.2f} -> "
              f"{mini_var['pass_rate']:.2f} | targets={targets} "
              f"| {summary}")
        if mini_var["pass_rate"] < mini_base_rate:
            record.update({
                "pass_rate": mini_var["pass_rate"],
                "decision": "rejected_on_minibatch",
            })
            history["rejected"].append(summary or f"gen {gen} minibatch")
            generations.append(record)
            continue
        variant_eval = evaluate.evaluate_brain(cases, gen_fn, variant_dir,
                                               samples=samples)
        tally = _judge_variant(cases, baseline_eval, variant_eval, judge_fn)
        verdict = evaluate.compare(baseline_eval, variant_eval, tally)
        print(f"gen {gen}: full {variant_eval['pass_rate']:.2f} "
              f"reasons={variant_eval['failure_reasons']} judge={tally} "
              f"verdict={verdict['verdict']}")
        record.update({
            "pass_rate": variant_eval["pass_rate"],
            "judge": tally,
            "verdict": verdict,
            "decision": verdict["verdict"],
        })
        generations.append(record)
        if verdict["verdict"] == "variant" and (
                best is None
                or variant_eval["pass_rate"] > best["eval"]["pass_rate"]
                or (variant_eval["pass_rate"] == best["eval"]["pass_rate"]
                    and (tally or {}).get("variant", 0)
                    > (best["tally"] or {}).get("variant", 0))):
            best = {"ops": ops, "summary": summary, "gate": gate,
                    "eval": variant_eval, "tally": tally,
                    "verdict": verdict}
        elif verdict["verdict"] == "variant":
            history["accepted"].append(summary or f"gen {gen}")
        else:
            history["rejected"].append(summary or f"gen {gen} not better")
        shutil.rmtree(variant_dir, ignore_errors=True)
    shutil.rmtree(Path(__file__).resolve().parent / "proposals" / ".work",
                  ignore_errors=True)

    if best is None:
        print("no candidate beat the baseline; nothing proposed")
        return 1
    pid = _stamp()
    out = _write_proposal(pid, best["ops"], best["summary"], best["gate"],
                          baseline_eval, best["eval"], best["verdict"],
                          "stub" if args.stub else "live",
                          candidates=generations,
                          judge_tally=best.get("tally"),
                          baseline_text=baseline_text)
    print(f"proposal written: {out}")
    print(f"pass_rate {baseline_eval['pass_rate']:.2f} -> "
          f"{best['eval']['pass_rate']:.2f}; "
          f"verdict {best['verdict']['verdict']} (by {best['verdict']['by']})")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    violations = constitution.verify(REPO_ROOT)
    if violations:
        print("CONSTITUTION VIOLATION:\n- " + "\n- ".join(violations),
              file=sys.stderr)
        return 2
    proposal_dir = Path(args.proposal)
    try:
        payload = json.loads((proposal_dir / "proposal.json").read_text(
            encoding="utf-8"))
        proposal_text = (proposal_dir / "distilled.md").read_text(
            encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"proposal unreadable: {exc}", file=sys.stderr)
        return 3
    baseline_text = DISTILLED.read_text(encoding="utf-8")

    # Signature (audit H2 round 2): only a proposal signed with the
    # operator key (held outside repo/proposal dir) may apply.
    # Unsigned, old-format (unkeyed digest), wrong-key, swapped, or
    # REPORT-tampered proposals are refused. --force never bypasses
    # this, the REPORT/distilled binding, drift, or the gates.
    signature = payload.get("signature") or {}
    if signature.get("alg") != "hmac-sha256" or not signature.get("value"):
        print("proposal has no valid HMAC signature (unsigned or "
              "old-format); refusing to apply — regenerate it with "
              "the loop", file=sys.stderr)
        return 3
    try:
        key = _load_key()
    except KeyUnavailable as exc:
        print(f"signing key unavailable: {exc}", file=sys.stderr)
        return 3
    try:
        report_text = (proposal_dir / "REPORT.md").read_text(
            encoding="utf-8")
    except OSError:
        print("proposal REPORT.md missing; the reviewed report is "
              "bound to the signed artifact — refusing to apply",
              file=sys.stderr)
        return 3
    try:
        core = _signed_core(
            proposal_id=payload["id"], summary=payload["summary"],
            ops=payload["ops"], verdict=payload["eval"]["verdict"],
            baseline_pass_rate=payload["eval"]["baseline"]["pass_rate"],
            variant_pass_rate=payload["eval"]["variant"]["pass_rate"],
            baseline_distilled_sha256=signature[
                "baseline_distilled_sha256"],
            proposal_distilled_sha256=_sha256_text(proposal_text),
            report_sha256=_sha256_text(report_text))
    except (KeyError, TypeError) as exc:
        print(f"proposal signature data missing/invalid: {exc}",
              file=sys.stderr)
        return 3
    if not hmac.compare_digest(_sign_core(core, key),
                               str(signature["value"])):
        print("proposal signature check FAILED: proposal.json, "
              "distilled.md, or REPORT.md was edited/swapped after "
              "signing (or hand-forged without the operator key); "
              "refusing to apply", file=sys.stderr)
        return 3
    if _sha256_text(report_text) != signature.get("report_sha256"):
        print("proposal REPORT.md does not match the signed report "
              "hash; refusing to apply", file=sys.stderr)
        return 3
    if _sha256_text(proposal_text) != signature.get(
            "proposal_distilled_sha256"):
        print("proposal distilled.md does not match the signed "
              "hash; refusing to apply", file=sys.stderr)
        return 3
    if _sha256_text(baseline_text) != signature[
            "baseline_distilled_sha256"]:
        print("baseline distilled.md has drifted since this proposal "
              "was evaluated; re-run the loop instead of applying a "
              "stale verdict", file=sys.stderr)
        return 3

    gate = gates.validate_ops(payload["ops"], baseline_text, BRAIN_DIR)
    if not gate.ok:
        print("GATE FAILED ON APPLY:\n- " + "\n- ".join(gate.errors),
              file=sys.stderr)
        return 3
    if gate.new_text != proposal_text:
        print("recomputed digest differs from the proposal's "
              "distilled.md the human reviewed; refusing to apply",
              file=sys.stderr)
        return 3
    verdict = payload["eval"]["verdict"]["verdict"]
    if verdict != "variant" and not args.force:
        print(f"proposal verdict is {verdict!r}, not 'variant'; "
              "use --force to apply anyway", file=sys.stderr)
        return 4

    # Build and validate the experiments row BEFORE writing the brain
    # (audit M7): a malformed payload or missing doc must not leave
    # distilled.md changed with no log row.
    if not EXPERIMENTS_DOC.exists():
        print(f"experiments doc missing: {EXPERIMENTS_DOC}",
              file=sys.stderr)
        return 3
    try:
        row = (f"| {_dt.date.today().isoformat()} | "
               f"content_brain_distilled | "
               f"{_sanitize_row_field(payload['id'])} "
               f"(candidate distilled.md) | baseline "
               f"distilled.md | "
               f"{_sanitize_row_field(payload['summary'])} — eval "
               f"pass_rate "
               f"{float(payload['eval']['baseline']['pass_rate']):.2f} -> "
               f"{float(payload['eval']['variant']['pass_rate']):.2f}, "
               f"verdict {_sanitize_row_field(verdict)} |")
    except (KeyError, TypeError, ValueError) as exc:
        print(f"proposal payload malformed: {exc}", file=sys.stderr)
        return 3
    DISTILLED.write_text(gate.new_text, encoding="utf-8")
    with EXPERIMENTS_DOC.open("a", encoding="utf-8") as fh:
        fh.write(row + "\n")
    print(f"applied {payload['id']} to content-brain/distilled.md")
    print("row appended to docs/experiments.md; review and commit by hand.")
    return 0


_PARITY_LOCK = threading.RLock()


@contextmanager
def _parity_context():
    """Reconcile REBUILD_* flags to production parity for the
    duration of one harness command, then restore.

    Import-time seeding (above) only helps when this module is
    imported before config; a config-first import captured the
    pre-seed values in every module that copied a flag by value,
    and parity silently never applied (audit round 6, A2).
    Patching permanently at import would instead flip the flags
    for unrelated code sharing the process (the test suite's
    legacy-path tests). So parity is a property of harness
    execution: every loaded first-party module carrying a
    REBUILD_* attribute is set to the expected value for the
    command, modules imported during the command read the
    reconciled config, os.environ carries the expected values
    so child processes measure the same validator, and every
    original — including modules first imported inside the
    context, restored to their no-parity capture — is put
    back on exit. Expected values are resolved fresh at entry
    (env over .env over production default), so neither
    import order nor an env flip between commands can make
    the measured validator silently differ.
    """
    prefixes = ("generators.", "processors.", "schedulers.",
                "evolution.")

    def _first_party(module: Any) -> bool:
        if module is None:
            return False
        mod_name = getattr(module, "__name__", "") or ""
        return mod_name == "config" or mod_name.startswith(prefixes)

    with _PARITY_LOCK:
        dotenv = _dotenv_flag_values()
        expected = _parity_expected()
        natural = {name: _natural_flag(name, dotenv)
                   for name in _PARITY_FLAGS}
        modules_before = set(sys.modules)
        saved: list[tuple[Any, str, bool]] = []
        env_saved: dict[str, Optional[str]] = {
            name: os.environ.get(name) for name in _PARITY_FLAGS}
        try:
            for module in list(sys.modules.values()):
                if not _first_party(module):
                    continue
                for name, want in expected.items():
                    current = getattr(module, name, None)
                    if isinstance(current, bool) and current != want:
                        saved.append((module, name, current))
                        setattr(module, name, want)
            for name, want in expected.items():
                os.environ[name] = "true" if want else "false"
        except BaseException:
            for module, name, original in saved:
                setattr(module, name, original)
            for name, original in env_saved.items():
                if original is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = original
            raise
        try:
            yield
        finally:
            for module, name, original in saved:
                setattr(module, name, original)
            # Modules first imported inside the context captured
            # the reconciled values; restore them to the
            # no-parity capture so parity does not leak through
            # a fresh import.
            for mod_name in set(sys.modules) - modules_before:
                module = sys.modules.get(mod_name)
                if not _first_party(module):
                    continue
                for name in _PARITY_FLAGS:
                    current = getattr(module, name, None)
                    if isinstance(current, bool) \
                            and current != natural[name]:
                        setattr(module, name, natural[name])
            for name, original in env_saved.items():
                if original is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = original


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="evolution.loop",
                                description=(__doc__ or "").splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("init", help="write constitution manifest + eval set")
    sp.add_argument("--force", action="store_true",
                    help="accept an intentional change to frozen files")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("collect", help="collect traces + published examples")
    sp.add_argument("--audit-log")
    sp.add_argument("--published")
    sp.set_defaults(func=cmd_collect)

    sp = sub.add_parser("eval", help="evaluate baseline (and a variant)")
    sp.add_argument("--variant")
    sp.add_argument("--stub", action="store_true",
                    help="offline deterministic generator (no API calls)")
    sp.add_argument("--judge", action="store_true",
                    help="also run the blind pairwise judge")
    sp.add_argument("--samples", type=int, default=1,
                    help="attempts per case (use 2-3 live, 1 for stub)")
    sp.set_defaults(func=cmd_eval)

    sp = sub.add_parser("propose", help="one reflection -> gated proposal")
    sp.add_argument("--stub", action="store_true")
    sp.add_argument("--notes", default="")
    sp.set_defaults(func=cmd_propose)

    sp = sub.add_parser("loop", help="GEPA-lite loop over N generations")
    sp.add_argument("--generations", type=int, default=1)
    sp.add_argument("--minibatch", type=int, default=6,
                    help="stratified by angle; default 6 sees every "
                         "angle contract (None + 5 angles)")
    sp.add_argument("--stub", action="store_true")
    sp.add_argument("--notes", default="")
    sp.add_argument("--samples", type=int, default=1,
                    help="attempts per case (use 2-3 live, 1 for stub)")
    sp.set_defaults(func=cmd_loop)

    sp = sub.add_parser("apply", help="apply a reviewed proposal by hand")
    sp.add_argument("proposal")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_apply)

    sp = sub.add_parser("verify", help="check the constitution manifest")
    sp.set_defaults(func=cmd_verify)
    return p


def cmd_verify(args: argparse.Namespace) -> int:
    violations = constitution.verify(REPO_ROOT)
    if violations:
        print("CONSTITUTION VIOLATION:\n- " + "\n- ".join(violations),
              file=sys.stderr)
        return 2
    print("constitution intact")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    with _parity_context():
        return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
