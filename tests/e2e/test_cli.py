"""CLI smoke tests (no browser): --version and doctor with a throwaway data dir."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("playwright")

from _support import REPO, write_fake_pi

pytestmark = pytest.mark.e2e


def test_cli_doctor_and_version(tmp_path: Path) -> None:
    r = subprocess.run(["uv", "run", "second", "--version"], cwd=REPO,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "second" in r.stdout.lower()
    assert any(ch.isdigit() for ch in r.stdout)

    fake_pi = write_fake_pi(tmp_path)
    env = os.environ.copy()
    env["SECOND_DATA_DIR"] = str(tmp_path / "data")
    env["SECOND_PI"] = str(fake_pi)
    r = subprocess.run(["uv", "run", "second", "doctor"], cwd=REPO, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode in (0, 1), r.stdout + r.stderr
    assert "Data dir" in r.stdout
