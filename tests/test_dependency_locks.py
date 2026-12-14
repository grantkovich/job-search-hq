"""The README installs with requirements.lock, so its pins must be the ones pyproject.toml asks for."""
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]


def project_dependencies():
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]


def lock_text():
    return (ROOT / "requirements.lock").read_text()


def lock_problems(dependencies, lock):
    """One message for each ``name==version`` dependency that the lock is missing or pins differently."""
    locked = {}
    for line in lock.splitlines():
        if "==" in line and not line.startswith((" ", "#", "-")):
            pin = Requirement(line.rstrip(" \\"))
            locked.setdefault(canonicalize_name(pin.name), set()).update(s.version for s in pin.specifier)
    problems = []
    for wanted in map(Requirement, dependencies):
        name = canonicalize_name(wanted.name)
        for version in (s.version for s in wanted.specifier if s.operator == "=="):
            found = locked.get(name)
            if found != {version}:
                state = f"pins {', '.join(sorted(found))}" if found else "has no pin"
                problems.append(f"{name}: pyproject.toml pins {version}, requirements.lock {state}")
    return problems


def test_pypdf_is_7_1_1_in_both_files():
    assert "pypdf==7.1.1" in project_dependencies()
    assert any(line.startswith("pypdf==7.1.1 ") for line in lock_text().splitlines())


def test_lock_matches_every_exact_pin_in_pyproject():
    assert lock_problems(project_dependencies(), lock_text()) == []


def test_reports_a_version_mismatch():
    assert lock_problems(["pypdf==7.1.1"], "pypdf==6.21.4 \\\n") == ["pypdf: pyproject.toml pins 7.1.1, requirements.lock pins 6.21.4"]


def test_reports_a_package_missing_from_the_lock():
    assert lock_problems(["pypdf==7.1.1"], "httpx==0.28.1 \\\n") == ["pypdf: pyproject.toml pins 7.1.1, requirements.lock has no pin"]


def test_ignores_extras_case_and_separators():
    lock = "python-multipart==0.0.33 \\\nuvicorn==0.54.0 \\\n"
    assert lock_problems(["Python_Multipart==0.0.33", "uvicorn[standard]==0.54.0"], lock) == []
    assert len(lock_problems(["uvicorn[standard]==0.55.0"], lock)) == 1
