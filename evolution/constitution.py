"""Frozen constitution vs evolvable layer.

The persona is not only a prompt string; it is the union of the
identity prompt blocks (`prompts/rebate.py`, `prompts/styles.py`,
`prompts/reactions.py`), the deterministic validators
(`generators/quality_gate.py`, `generators/shortpost.py`,
`generators/notes.py`, `generators/json_validate.py`), the
publication identity (`generators/chronicles_identity.py`), the angle
selection (`processors/angle.py`) and the five human source files of
the content brain. None of those may change from an evolution run.

Only `content-brain/distilled.md` — the digest that is already read
at runtime and re-derived when the source files change — is evolvable.
Every candidate proposed by the harness is checked against a SHA-256
manifest of the frozen files before it is evaluated or applied.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = Path(__file__).resolve().parent / "constitution.json"

FROZEN_FILES: tuple[str, ...] = (
    "generators/quality_gate.py",
    "generators/shortpost.py",
    "generators/notes.py",
    "generators/json_validate.py",
    "generators/chronicles_identity.py",
    "processors/angle.py",
    "prompts/rebate.py",
    "prompts/styles.py",
    "prompts/reactions.py",
    "content-brain/README.md",
    "content-brain/rules.md",
    "content-brain/hooks.md",
    "content-brain/skeletons.md",
    "content-brain/post-patterns.md",
    "content-brain/examples.md",
)
EVOLVABLE_FILES: tuple[str, ...] = ("content-brain/distilled.md",)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(repo_root: Path = REPO_ROOT) -> dict:
    """Hash every frozen file at its current state."""
    repo_root = Path(repo_root)
    return {
        "version": 1,
        "note": ("SHA-256 of the persona constitution. Regenerate only "
                 "with an explicit human decision (init --force) after an "
                 "intentional change to a frozen file."),
        "frozen": {rel: sha256_file(repo_root / rel)
                   for rel in FROZEN_FILES},
        "evolvable": list(EVOLVABLE_FILES),
    }


def init_manifest(repo_root: Path = REPO_ROOT,
                  manifest_path: Path = MANIFEST_PATH,
                  force: bool = False) -> dict:
    """Write the manifest. Refuses to overwrite a different one
    unless ``force`` is given (an intentional constitution change)."""
    manifest_path = Path(manifest_path)
    new = build_manifest(repo_root)
    if manifest_path.exists() and not force:
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("frozen") != new["frozen"]:
            raise RuntimeError(
                "constitution.json does not match the frozen files; a "
                "constitution change needs `init --force` on purpose")
        return old
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(new, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    return new


def verify(repo_root: Path = REPO_ROOT,
           manifest_path: Path = MANIFEST_PATH) -> list[str]:
    """Return a list of constitution violations (empty = intact)."""
    repo_root = Path(repo_root)
    violations: list[str] = []
    if not Path(manifest_path).exists():
        return ["constitution manifest missing; run init"]
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    expected = manifest.get("frozen") or {}
    for rel in FROZEN_FILES:
        path = repo_root / rel
        if not path.exists():
            violations.append(f"frozen file missing: {rel}")
            continue
        actual = sha256_file(path)
        if expected.get(rel) != actual:
            violations.append(f"frozen file modified: {rel}")
    return violations
