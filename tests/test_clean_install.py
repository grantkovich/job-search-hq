"""The development install works on a fresh clone: the committed files alone are enough.

Two real runs, both cloning the committed HEAD of this checkout, so uncommitted edits are not tested:
- the hashed lock file install with pip. Needs network access to PyPI; skips (never fails) when it is unreachable.
- the README's development install line as written. Opt-in (JOBHQ_CLEAN_INSTALL=1 and uv on PATH) because it downloads packages.
"""
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from tests.conftest import make_env

ROOT = Path(__file__).resolve().parents[1]
FLAG = "JOBHQ_CLEAN_INSTALL"


def readme_install_line(readme: str) -> str:
    """The first line of the first code block under '## Development'."""
    section = re.search(r"^## Development\s*$(.*?)(?=^## |\Z)", readme, re.S | re.M)
    block = re.search(r"```[^\n]*\n(.*?)```", section.group(1), re.S) if section else None
    if not block or not block.group(1).strip():
        raise ValueError("README.md has no code block under '## Development'")
    return block.group(1).strip().splitlines()[0]


def run_steps(steps, cwd, env):
    """Run each (name, command) in order; the first failing step raises with its name and output."""
    for name, command in steps:
        done = subprocess.run(command, shell=isinstance(command, str), cwd=cwd, env=env, capture_output=True, text=True, timeout=1800)
        if done.returncode != 0:
            raise AssertionError(f"step '{name}' failed with exit code {done.returncode}:\n{done.stdout}\n{done.stderr}")
        yield name, done


def pypi_reachable(host="pypi.org", port=443, timeout=5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def clean_env():
    return {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "VIRTUAL_ENV", "PYTHONHOME")}


def assert_jobhq_loads_from(python, src_dir, cwd, env):
    """`python` imports jobhq from inside `src_dir`, not from some other install."""
    command = [str(python), "-c", "import jobhq, jobhq.app; print(jobhq.__file__)"]
    shown = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    assert shown.returncode == 0, f"import jobhq failed:\n{shown.stderr[-2000:]}"
    loaded = Path(shown.stdout.strip().splitlines()[-1]).resolve()
    assert loaded.is_relative_to(src_dir.resolve()), f"jobhq loaded from {loaded}, not from {src_dir}"


def run(cmd, cwd, timeout):
    env = clean_env()
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    assert result.returncode == 0, f"{' '.join(map(str, cmd))} failed:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
    return result


def test_readme_parser_returns_the_install_line():
    readme = "# T\n\n```\nnot this\n```\n\n## Development\n\ntext\n\n```bash\nuv venv && uv pip install x\npytest\n```\n\n## Next\n\n```\nno\n```\n"
    assert readme_install_line(readme) == "uv venv && uv pip install x"
    assert "uv pip install" in readme_install_line((ROOT / "README.md").read_text())


def test_readme_parser_rejects_a_missing_block():
    with pytest.raises(ValueError):
        readme_install_line("# T\n\n## Development\n\nno code here\n")


def test_readme_lists_the_clean_install_layer():
    row = next(line for line in (ROOT / "README.md").read_text().splitlines() if line.startswith("| Clean install |"))
    assert "`JOBHQ_CLEAN_INSTALL=1 pytest tests/test_clean_install.py`" in row


def test_a_failing_step_fails_the_run(tmp_path):
    steps = [("install", "false"), ("start", "true")]
    with pytest.raises(AssertionError, match="step 'install' failed"):
        list(run_steps(steps, tmp_path, dict(os.environ)))


def test_a_passing_step_list_runs_every_step(tmp_path):
    assert [n for n, _ in run_steps([("a", "true"), ("b", "true")], tmp_path, dict(os.environ))] == ["a", "b"]


def test_pypi_check_reports_an_unreachable_address():
    # 192.0.2.0/24 is reserved for documentation: nothing answers there.
    assert pypi_reachable(host="192.0.2.1", port=443, timeout=0.5) is False


def test_jobhq_location_check_accepts_the_right_folder_and_rejects_another(tmp_path):
    package = tmp_path / "src" / "jobhq"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "app.py").write_text("")
    env = {**os.environ, "PYTHONPATH": str(tmp_path / "src")}

    assert_jobhq_loads_from(sys.executable, package, tmp_path, env)
    with pytest.raises(AssertionError, match=re.escape(str((package / "__init__.py").resolve()))):
        assert_jobhq_loads_from(sys.executable, tmp_path / "elsewhere", tmp_path, env)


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

    assert_jobhq_loads_from(python, dest / "src" / "jobhq", dest, clean_env())
    assert (bindir / ("jobhq.exe" if os.name == "nt" else "jobhq")).exists()


@pytest.mark.skipif(os.environ.get(FLAG) != "1" or not shutil.which("uv"),
                    reason=f"needs {FLAG}=1 and uv on PATH (missing: "
                           f"{', '.join(x for x, ok in ((FLAG + '=1', os.environ.get(FLAG) == '1'), ('uv', shutil.which('uv'))) if not ok)})")
@pytest.mark.integration
def test_readme_development_install_on_a_clean_clone(tmp_path):
    install = readme_install_line((ROOT / "README.md").read_text())
    clone = tmp_path / "clone"
    clone.mkdir()
    assert not any(clone.iterdir())
    subprocess.run(["git", "clone", "--quiet", str(ROOT), str(clone)], check=True, timeout=300)
    assert readme_install_line((clone / "README.md").read_text()) == install

    env = {k: v for k, v in os.environ.items() if k not in {"VIRTUAL_ENV", "PYTHONPATH", FLAG} and not k.startswith("JOBHQ_")}
    # Drop PATH entries that belong to the Python running this test (its venv's bin), so the clone's own .venv/bin is the only
    # source of jobhq and pytest. If a first real run finds the wrong jobhq, look here.
    env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep) if Path(p).parent != Path(sys.prefix))
    env["UV_PROJECT_ENVIRONMENT"] = str(clone / ".venv")
    venv_bin = clone / ".venv" / "bin"
    app_env = {**env, **make_env(tmp_path)}
    done = dict(run_steps([("install", install)], clone, env))
    assert done["install"].returncode == 0
    assert (venv_bin / "python").exists()
    assert_jobhq_loads_from(venv_bin / "python", clone / "src" / "jobhq", clone, env)
    steps = [("start: jobhq check", [str(venv_bin / "jobhq"), "check"])]
    checked = dict(run_steps(steps, clone, app_env))
    assert checked["start: jobhq check"].stdout.startswith("OK:")
    dict(run_steps([("test command", [str(venv_bin / "pytest"), "tests/test_dependency_locks.py"])], clone, env))
