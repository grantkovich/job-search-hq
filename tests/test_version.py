"""Every place that states the app's version must agree with the newest dated release in CHANGELOG.md."""
import re
import tomllib
from pathlib import Path

from jobhq import __version__
from jobhq.config import load
from jobhq.context import build

from .conftest import FakeClaudeCode, FakeRunner, make_env

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def dated_releases(changelog):
    """Versions of the ``## X.Y.Z (YYYY-MM-DD)`` headings, newest first, compared as numbers."""
    found = re.findall(r"^## (\d+\.\d+\.\d+) \(\d{4}-\d{2}-\d{2}\)\s*$", changelog, re.MULTILINE)
    return sorted(found, key=lambda v: tuple(map(int, v.split("."))), reverse=True)


def image_tag_is_current(changelog, tag):
    """release.env is updated only after a release is published, and the release workflow tests first,
    so the tag may be one release behind."""
    return tag in dated_releases(changelog)[:2]


def test_package_versions_match_the_newest_release():
    newest = dated_releases(read("CHANGELOG.md"))[0]
    locked = [p["version"] for p in tomllib.loads(read("uv.lock"))["package"] if p["name"] == "jobhq"]
    found = {
        "pyproject.toml": tomllib.loads(read("pyproject.toml"))["project"]["version"],
        "src/jobhq/__init__.py": __version__,
        "uv.lock": ", ".join(locked),
    }
    for name, version in found.items():
        assert version == newest, f"{name} says {version}, CHANGELOG.md's newest dated release is {newest}"


def test_release_env_image_is_the_newest_or_previous_release():
    image = re.search(r"^JOBHQ_IMAGE=\S+:([^:\s]+)\s*$", read("deploy/release.env"), re.MULTILINE)
    assert image, "deploy/release.env has no tagged JOBHQ_IMAGE line"
    assert image_tag_is_current(read("CHANGELOG.md"), image[1]), f"deploy/release.env has tag {image[1]}, behind CHANGELOG.md"

    one = "## 0.2.0 (2026-12-05)\n## 0.1.0 (unreleased)\n"
    assert image_tag_is_current(one, "0.2.0")
    assert not image_tag_is_current(one, "0.1.0")
    three = "## 0.4.0 (2027-03-01)\n## 0.3.0 (2027-02-01)\n## 0.2.0 (2026-12-05)\n"
    assert image_tag_is_current(three, "0.4.0")
    assert image_tag_is_current(three, "0.3.0")
    assert not image_tag_is_current(three, "0.2.0")
    assert not image_tag_is_current(three, "0.5.0")


def test_undated_sections_are_not_releases_and_versions_sort_as_numbers():
    changelog = "## Unreleased\n## 0.11.0 (unreleased)\n## 0.9.0 (2027-01-01)\n## 0.10.0 (2027-02-01)\n"
    assert dated_releases(changelog) == ["0.10.0", "0.9.0"]


def test_outgoing_requests_send_the_app_version(tmp_path):
    cfg = load(make_env(tmp_path), scrub=False)
    ctx = build(cfg, runner=FakeRunner(), claude_code=FakeClaudeCode(tmp_path))  # no http: the app builds its own client
    try:
        assert ctx.http.headers["User-Agent"] == f"JobSearchHQ/{__version__} (+self-hosted)"
    finally:
        ctx.http.close()
        ctx.db.close()
