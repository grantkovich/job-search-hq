"""The development install works on a fresh clone: the committed files alone are enough.

Needs network access to PyPI; skips (never fails) when it is unreachable.
"""
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def pypi_reachable(host="pypi.org", port=443, timeout=5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def run(cmd, cwd, timeout):
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")}
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, f"{' '.join(map(str, cmd))} failed:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
    return result


def test_pypi_check_reports_an_unreachable_address():
    # 192.0.2.0/24 is reserved for documentation: nothing answers there.
    assert pypi_reachable(host="192.0.2.1", port=443, timeout=0.5) is False


def test_development_install_on_a_clean_clone(tmp_path):
    if not pypi_reachable():
        pytest.skip("needs network access to PyPI")
    dest = tmp_path / "clone"
    dest.mkdir()
    assert list(dest.iterdir()) == []
    run(["git", "clone", "--quiet", "--no-hardlinks", str(ROOT), str(dest)], tmp_path, 120)
    assert (dest / "pyproject.toml").is_file()
    assert (dest / "requirements.lock").is_file()
    assert not (dest / ".venv").exists()

    run([sys.executable, "-m", "venv", ".venv"], dest, 120)
    bindir = dest / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    python = bindir / ("python.exe" if os.name == "nt" else "python")
    run([python, "-m", "pip", "install", "--require-hashes", "--no-deps", "-r", "requirements.lock"], dest, 600)
    run([python, "-m", "pip", "install", "-e", ".[dev]"], dest, 600)

    shown = run([python, "-c", "import jobhq, jobhq.app; print(jobhq.__file__)"], dest, 120)
    loaded = Path(shown.stdout.strip().splitlines()[-1]).resolve()
    assert loaded.is_relative_to((dest / "src" / "jobhq").resolve()), loaded
    assert (bindir / ("jobhq.exe" if os.name == "nt" else "jobhq")).exists()
