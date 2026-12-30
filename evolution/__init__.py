"""Self-evolution harness for sq-alpha (GEPA-style prompt evolution).

The persona ("SQ-Alpha, the skeptical market observer") is a frozen
constitution: validators, the voice/rule source files, and the
prompt identity blocks never change from here (see
``evolution/constitution.py``). Only the *distilled* content-brain
digest (``content-brain/distilled.md``) is evolvable: a reflective
optimizer proposes edits, the deterministic gates and the real
validators decide whether a candidate is acceptable, and the result
is written as a human-reviewable proposal — never auto-applied.

Entry point: ``python -m evolution.loop --help``.
"""
