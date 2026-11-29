"""VISUALS_ENABLED flag (PIL retirement, 29 Nov 2026).

Default off: no bot-generated visuals at all. Set
VISUALS_ENABLED=true to restore pre-retirement rendering.
Hermetic subprocess checks: config is read at import, so each
case runs a fresh interpreter with a controlled environment.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _value(env_overrides):
    env = dict(os.environ)
    env.pop("VISUALS_ENABLED", None)
    env.update(env_overrides)
    out = subprocess.run(
        [sys.executable, "-c",
         "import config; print(config.VISUALS_ENABLED)"],
        env=env, capture_output=True, text=True, cwd=REPO_ROOT,
        timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip() == "True"


@pytest.mark.parametrize("env,expected", [
    ({}, False),                       # default: retired
    ({"VISUALS_ENABLED": "true"}, True),
    ({"VISUALS_ENABLED": "TRUE"}, True),
    ({"VISUALS_ENABLED": "1"}, True),
    ({"VISUALS_ENABLED": "false"}, False),
    ({"VISUALS_ENABLED": "0"}, False),
    ({"VISUALS_ENABLED": "no"}, False),
    ({"VISUALS_ENABLED": "off"}, False),
])
def test_visuals_enabled_parsing(env, expected):
    assert _value(env) is expected
