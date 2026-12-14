"""The files behind the GitHub repo page: contributor guide, issue forms and the paste-ready page sheet."""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
# GitHub only reads the forms from .github/ISSUE_TEMPLATE. Until the maintainer moves them there (docs/repo-page.md, step 1),
# they wait in docs/issue-forms, so check whichever of the two holds them.
LIVE_FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"
FORMS = LIVE_FORMS if LIVE_FORMS.is_dir() else ROOT / "docs" / "issue-forms"


def relative_links(path):
    targets = re.findall(r"\]\(([^)\s]+)\)", path.read_text())
    return [t.split("#")[0] for t in targets if not re.match(r"(https?:|mailto:|#)", t)]


def section(text, heading):
    match = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match, f"no '## {heading}' section"
    return match.group(1).strip()


def form(name):
    return yaml.safe_load((FORMS / name).read_text())


def fields(name):
    return {item["id"]: item for item in form(name)["body"] if "id" in item}


def test_contributing():
    guide = ROOT / "CONTRIBUTING.md"
    text = guide.read_text()
    for needed in ("SECURITY.md", "CHANGELOG.md", "MIT", "Grant Kovich", "Mads Lorentzen", "pytest", "ruff check src tests"):
        assert needed in text
    assert relative_links(guide)
    for target in relative_links(guide):
        assert (guide.parent / target).exists(), target


def test_issue_forms():
    files = sorted(FORMS.iterdir())
    assert [f.name for f in files] == ["bug_report.yml", "config.yml", "feature_request.yml"]
    for path in files:
        data = yaml.safe_load(path.read_text())
        if path.name == "config.yml":
            continue
        assert data["name"] and data["description"] and data["body"], path.name
        ids = []
        for item in data["body"]:
            assert item["type"] in {"markdown", "textarea", "input", "dropdown", "checkboxes"}, path.name
            if item["type"] == "markdown":
                assert item["attributes"]["value"]
                continue
            ids.append(item["id"])
            assert re.fullmatch(r"[A-Za-z0-9_-]+", item["id"])
            assert item["attributes"]["label"]
            if item["type"] in {"dropdown", "checkboxes"}:
                assert item["attributes"]["options"]
        assert ids and len(ids) == len(set(ids)), path.name


def test_no_blank_issues_and_security_goes_to_private_reporting():
    config = form("config.yml")
    assert config["blank_issues_enabled"] is False
    assert any(link["url"].endswith("/security/advisories/new") for link in config["contact_links"])


def test_bug_report_asks_what_we_need_and_warns_about_personal_data():
    asked = fields("bug_report.yml")
    assert {"where", "version", "ai", "device", "what_happened"} <= set(asked)
    for key in ("where", "version", "ai", "device", "what_happened"):
        assert asked[key]["validations"]["required"] is True, key
    assert asked["ai"]["attributes"]["options"][:2] == ["Claude", "ChatGPT"]
    warning = " ".join(i["attributes"]["value"] for i in form("bug_report.yml")["body"] if i["type"] == "markdown").lower()
    for word in ("personal", "token", "key"):
        assert word in warning


def test_feature_request_asks_for_the_problem_and_the_idea():
    asked = fields("feature_request.yml")
    assert asked["problem"]["validations"]["required"] is True
    assert "idea" in asked


def test_repo_page_sheet():
    text = (ROOT / "docs" / "repo-page.md").read_text()
    description = section(text, "Description")
    assert 0 < len(description) <= 350 and "\n" not in description
    promise = re.search(r"^\*\*(.+?)\*\*", (ROOT / "README.md").read_text(), re.M).group(1)
    assert description.startswith(promise)
    topics = re.findall(r"^- (\S+)$", section(text, "Topics"), re.M)
    assert 1 <= len(topics) <= 20 and len(topics) == len(set(topics))
    for topic in topics:
        assert re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", topic), topic
    for needed in ("1280", "640", "CHANGELOG.md"):
        assert needed in text


def test_readme_links_contributing():
    assert "(CONTRIBUTING.md)" in (ROOT / "README.md").read_text()
