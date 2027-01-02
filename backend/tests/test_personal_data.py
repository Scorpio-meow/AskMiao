import pytest
from app import prompts
from app.core.personal_data import personal_data
from app.rag.research_session import ResearchSession
@pytest.mark.parametrize("text, found", [
    ("身分證字號 A123456789 格式", {"A123456789"}),
    ("他的身份證是n184726350", {"N184726350"}),
    ("居留證 AC01234567", {"AC01234567"}),
    ("手機0987654321沒人接", {"0987654321"}),
    ("０９１２－３４５－６７８", {"0912345678"}),
    ("+886 921 556 778", {"0921556778"}),
    ("(04)2358-1190", {"0423581190"}),
    ("07 338 2214", {"073382214"}),
    ("03-5782219。", {"035782219"}),
    ("請寄給Wang.Ming@Example.com.tw", {"wang.ming@example.com.tw"}),
    ("4111-1111-1111-1111", {"4111111111111111"}),
])
def test_personal_data_is_found_in_one_form(text, found):
    assert personal_data(text) == found
@pytest.mark.parametrize("text", [
    "勞工請假規則 第 4 條", "特休 2026-01-02 2027-03-04", "Windows 11 24H2 0x80070002", "CVE-2026-31337", "統一編號 04595257",
    "客服 0800-123-456", "ISO 27001:2022 A.5.34", "3,200 元 住宿費", "PostgreSQL 17.12", "條碼 4710088412345", "4111-1111-1111-1112",
    "RTX 5090 24GB", "版本 2026.12.3", "@types/node 24.0.1", "20270102 14300559",
])
def test_ordinary_searches_are_not_mistaken_for_personal_data(text):
    assert personal_data(text) == set()
def search(session, query):
    return session.refuse_tool_call("web_search", {"query": query})
def test_personal_data_the_user_did_not_type_is_not_searched():
    session = ResearchSession(["幫我查這個人"], ["幫我查這個人"])
    session.limit_searches(6, 2)
    assert search(session, "王小明 0912-345-678") == {"error": prompts.WEB_SEARCH_PERSONAL_DATA}
    assert session.branch().refuse_tool_call("web_search", {"query": "A123456789"}) == {"error": prompts.WEB_SEARCH_PERSONAL_DATA}
    assert session.web_searches == 0 and search(session, "特休 天數") is None
def test_the_user_can_search_for_what_they_typed():
    session = ResearchSession(["0912345678 是詐騙嗎"], ["0912345678 是詐騙嗎", "客服信箱 help@example.com"])
    assert search(session, "0912-345-678 詐騙") is None and search(session, "HELP@example.com") is None
    assert search(session, "0912-345-679") == {"error": prompts.WEB_SEARCH_PERSONAL_DATA}
    session.add_user_text("改查 02-2736-5501", typed=True)
    assert search(session, "(02)2736-5501") is None
def test_numbers_from_an_attachment_do_not_count_as_typed():
    session = ResearchSession(["整理附件\n電話 0912-345-678"], ["整理附件"])
    assert search(session, "0912345678") == {"error": prompts.WEB_SEARCH_PERSONAL_DATA}