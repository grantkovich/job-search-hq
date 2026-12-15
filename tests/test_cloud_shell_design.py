"""Structure checks for the Cloud Shell button design (docs/cloud-shell-button.md). Offline."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "cloud-shell-button.md"


def _text() -> str:
    return DOC.read_text(encoding="utf-8")


def _section(heading_part: str) -> str:
    """Body of the first '#' heading containing heading_part, up to the next heading of the same or higher level."""
    lines = _text().splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"(#+)\s+(.*)", line)
        if m and heading_part.lower() in m.group(2).lower():
            level = len(m.group(1))
            body = []
            for nxt in lines[i + 1 :]:
                n = re.match(r"(#+)\s", nxt)
                if n and len(n.group(1)) <= level:
                    break
                body.append(nxt)
            return "\n".join(body)
    raise AssertionError(f"no heading containing {heading_part!r}")


def test_design_doc_exists_and_is_linked():
    assert DOC.is_file()
    assert "(cloud-shell-button.md)" in (ROOT / "docs" / "design.md").read_text(encoding="utf-8")


def test_design_doc_weighs_three_options():
    for name in ("Cloud Shell button", "Hosted setup page", "Prebuilt images"):
        body = _section(name)
        assert re.search(r"^Decision:", body, re.M), name
        assert re.search(r"^Why:", body, re.M), name


def test_tutorial_steps_match_installer_stages():
    script = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")
    titles = re.findall(r'say "\d/7\s+([^"]+)"', script)
    assert len(titles) == 7
    steps = _section("Tutorial steps")
    for title in titles:
        # Drop the parenthetical (a shell variable or a time hint) the installer appends.
        core = re.sub(r"\s*\(.*\)$", "", title).strip()
        assert core in steps, core
    text = _text()
    assert "install.sh" in text and "unchanged" in text


def test_design_doc_scope_and_effort():
    placement = _section("Placement")
    assert "README" in placement and "landing page" in placement
    text = _text()
    assert "Chromebook" in text
    assert "git clone https://github.com/grantkovich/job-search-hq.git && cd job-search-hq && bash scripts/install.sh" in text
    assert re.search(r"\d+(\.\d+)?\s+days?", _section("Effort"))


def test_design_doc_links():
    links = re.findall(r"\]\(([^)\s]+)\)", _text())
    external = {link for link in links if re.match(r"[a-z]+://", link)}
    assert len(external) >= 3
    assert all(link.startswith("https://") for link in external)
    for link in set(links) - external:
        path = link.split("#")[0]
        assert (DOC.parent / path).resolve().exists(), link
