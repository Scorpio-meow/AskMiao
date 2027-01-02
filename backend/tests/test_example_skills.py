from pathlib import Path
import pytest
from app.core.limits import MAX_SKILL_RESOURCE_CHARS
from app.services.agent_skills import parse_skill_md
from app.rag.tools import ResearchToolRegistry
from app.services.web_page_check import blocked_in_preview
from test_skill_scripts_and_access import env, make_zip
EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "skills"
SKILLS = sorted(path.parent for path in EXAMPLES.glob("*/SKILL.md"))
def test_examples_are_found():
    assert [skill.name for skill in SKILLS] == ["web-page"]
@pytest.mark.parametrize("skill", SKILLS, ids=lambda path: path.name)
def test_example_skills_can_be_installed_and_their_files_read_in_one_go(skill):
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    parsed = parse_skill_md(text)
    assert parsed.name == skill.name and parsed.warnings == []
    for path in skill.glob("assets/*"):
        assert f"assets/{path.name}" in text
        assert len(path.read_text(encoding="utf-8")) < MAX_SKILL_RESOURCE_CHARS
@pytest.mark.parametrize("page", sorted(EXAMPLES.glob("*/assets/*.html")), ids=lambda path: path.stem)
def test_example_pages_work_in_the_preview(page):
    assert blocked_in_preview(page.read_text(encoding="utf-8")) == {}
@pytest.mark.anyio
@pytest.mark.parametrize("skill", SKILLS, ids=lambda path: path.name)
async def test_example_skills_install_and_load(env, skill):
    client, _, _ = env
    files = {path.relative_to(skill).as_posix(): path.read_bytes() for path in skill.rglob("*") if path.is_file()}
    response = client.post("/api/skills/upload", files={"file": ("skill.zip", make_zip(files), "application/zip")})
    assert response.status_code == 200, response.text
    registry = ResearchToolRegistry()
    loaded = await registry.activate_skill(skill.name)
    for name, content in files.items():
        if name != "SKILL.md":
            assert name in loaded["content"]
            read = await registry.read_skill_resource(skill.name, name)
            assert content.decode("utf-8").replace("\r\n", "\n").strip()[-40:] in read["content"].replace("\r\n", "\n")