"""NOTES_ENABLED flag (Unwritten Notes short-form, 2 Dec 2026).

Default off: the experiment short-form modes (pulse / contrarian /
onchain) keep the JSON short-form path. Set NOTES_ENABLED=true to
route those modes through the Unwritten Notes generator instead.
Rotation is untouched — the day plan still picks the mode; only
the generation changes. Hermetic subprocess checks: config is
read at import, so each case runs a fresh interpreter with a
controlled environment.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _value(env_overrides):
    env = dict(os.environ)
    env.pop("NOTES_ENABLED", None)
    env.update(env_overrides)
    out = subprocess.run(
        [sys.executable, "-c",
         "import config; print(config.NOTES_ENABLED)"],
        env=env, capture_output=True, text=True, cwd=REPO_ROOT,
        timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip() == "True"


@pytest.mark.parametrize("env,expected", [
    ({}, False),                       # default: JSON short-form path
    ({"NOTES_ENABLED": "true"}, True),
    ({"NOTES_ENABLED": "TRUE"}, True),
    ({"NOTES_ENABLED": "1"}, True),
    ({"NOTES_ENABLED": "false"}, False),
    ({"NOTES_ENABLED": "0"}, False),
    ({"NOTES_ENABLED": "no"}, False),
    ({"NOTES_ENABLED": "off"}, False),
])
def test_notes_enabled_parsing(env, expected):
    assert _value(env) is expected
