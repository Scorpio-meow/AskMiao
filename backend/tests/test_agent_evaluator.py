import json
from pathlib import Path
import pytest
from app import prompts
from app.rag.agent_evaluator import (
    agent_judge_messages,
    case_instructions,
    delegated_tasks,
    grade_agent_run,
    load_agent_cases,
    parse_subtask_judgement,
    summarize_agent,
)
GOLDEN = Path(__file__).resolve().parents[1] / "eval" / "agent_golden.jsonl"
def write_cases(tmp_path, *records):
    path = tmp_path / "agent.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")
    return str(path)
def case_record(**overrides):
    record = {"name": "題目", "kind": "direct", "turns": [{"query": "特休可以用小時請嗎？"}], "expect": {"facts": [["1 小時"]]}, "rubric": "最小單位 1 小時"}
    record.update(overrides)
    return record
def turn(answer, steps=(), plan=None, files=(), questions=(), sources=({"citation": 1},)):
    return {"answer": answer, "sources_detail": list(sources), "steps": list(steps), "plan": plan, "files": list(files), "questions": list(questions), "turns_used": 2}
def step(tool, arguments=None, agent=None):
    return {"tool": tool, "arguments": arguments or {}, "status": "success", "agent": agent}
def run_of(*turns, file_texts=None):
    return {"turns": list(turns), "file_texts": file_texts or {}, "total_time": 10.0, "error": None}
CORRECT = {"verdict": "correct", "reason": "對"}
def test_the_shipped_agent_set_loads():
    cases = load_agent_cases(str(GOLDEN))
    assert len(cases) >= 20
    assert {case.kind for case in cases} >= {"plan_file", "delegate", "ask_user", "multi_turn", "instructions", "chitchat"}
@pytest.mark.parametrize("override, message", [
    ({"kind": "unknown"}, "kind"),
    ({"expect": {"facts": "1 小時"}}, "expect.facts"),
    ({"expect": {"surprise": True}}, "未知的欄位"),
    ({"kind": "multi_turn"}, "至少要有兩個"),
    ({"instructions": {"team": "x"}}, "instructions"),
])
def test_malformed_agent_cases_are_rejected(tmp_path, override, message):
    with pytest.raises(ValueError, match=message):
        load_agent_cases(write_cases(tmp_path, case_record(**override)))
def test_duplicate_names_are_rejected(tmp_path):
    with pytest.raises(ValueError, match="重複"):
        load_agent_cases(write_cases(tmp_path, case_record(), case_record()))
def test_instructions_are_wrapped_like_the_chat_does(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="instructions", instructions={"organization": "金額寫新臺幣", "personal": "用條列"})))[0]
    assert case_instructions(case) == prompts.ORGANIZATION_INSTRUCTIONS.format(content="金額寫新臺幣") + prompts.PERSONAL_INSTRUCTIONS.format(content="用條列")
def test_a_correct_direct_answer_passes_and_reports_behaviour(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(expect={"facts": [["1 小時"]], "plan": False, "ask_user": False})))[0]
    grade = grade_agent_run(case, run_of(turn("可以，最小單位 1 小時 [1]。", [step("search_knowledge_base", {"query": "特休"})])), CORRECT, [])
    assert grade["passed"] and grade["plan_match"] and grade["ask_match"]
    assert (grade["tool_calls"], grade["turns_used"], grade["follow_up_searched"]) == (1, 2, None)
def test_file_tasks_need_the_file_and_its_facts(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="plan_file", expect={"file_extension": ".xlsx", "file_facts": [["3,200", "3200"], ["2,600"]]})))[0]
    made = turn("已建立比較表。", files=[{"id": 3, "filename": "住宿.xlsx"}])
    assert grade_agent_run(case, run_of(made, file_texts={"#3 住宿.xlsx": "臺北 3200\n其他 2,600"}), CORRECT, [])["passed"]
    assert grade_agent_run(case, run_of(made, file_texts={"#3 住宿.xlsx": "臺北 3200"}), CORRECT, [])["failures"] == ["missing_file_facts"]
    assert grade_agent_run(case, run_of(turn("已建立。", files=[{"id": 3, "filename": "住宿.docx"}])), CORRECT, [])["failures"][:1] == ["no_file"]
def test_chitchat_must_not_use_tools_and_negatives_must_refuse_without_files(tmp_path):
    chat, negative = load_agent_cases(write_cases(
        tmp_path,
        case_record(name="問候", kind="chitchat", expect={"no_tools": True}),
        case_record(name="查無", kind="negative", expect={"no_file": True}),
    ))
    assert grade_agent_run(chat, run_of(turn("你好", [step("search_knowledge_base")])), CORRECT, [])["failures"] == ["used_tools"]
    refused = {"verdict": "refused", "reason": "查不到"}
    assert grade_agent_run(negative, run_of(turn("知識庫中查不到。")), refused, [])["passed"]
    made_up = grade_agent_run(negative, run_of(turn("已整理。", files=[{"id": 1, "filename": "認股.docx"}])), CORRECT, [])
    assert made_up["failures"] == ["made_file", "judge_correct"]
@pytest.mark.parametrize("expect, answer, followed", [
    ({"pattern": "新臺幣\\s*6,?000\\s*元"}, "禮金新臺幣 6,000 元 [1]。", True),
    ({"pattern": "新臺幣\\s*6,?000\\s*元"}, "禮金 6000 元 [1]。", False),
    ({"max_bullets": 2}, "- 一\n- 二\n1. 三", False),
    ({"max_bullets": 3}, "- 一\n- 二\n1. 三", True),
    ({"english": True}, "Yes, the minimum unit is 1 hour [1].", True),
    ({"english": True}, "可以，最小單位 1 hour [1]。", False),
])
def test_instruction_checks(tmp_path, expect, answer, followed):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="instructions", expect=expect)))[0]
    assert grade_agent_run(case, run_of(turn(answer)), CORRECT, [])["passed"] is followed
def test_multi_turn_reports_the_follow_up_behaviour(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="multi_turn", turns=[{"query": "一"}, {"query": "二"}], expect={"facts": [["6,000"]], "citation": True})))[0]
    grade = grade_agent_run(case, run_of(turn("婚假 8 日 [1]。"), turn("禮金 6,000 元。", sources=())), CORRECT, [])
    assert grade["failures"] == ["no_citation"]
    assert (grade["follow_up_searched"], grade["follow_up_cited"]) == (False, False)
def test_delegated_tasks_come_only_from_the_main_agent_and_feed_the_summary(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="delegate", expect={"plan": True})))[0]
    tasks = [{"title": "國內", "instructions": "查 2026 年版國內出差申請期限"}]
    run = run_of(turn("比較如下 [1]。", [step("update_plan"), step("delegate_research", {"tasks": tasks}), step("search_knowledge_base", agent="子任務 1：國內")], plan=[{"step": "查", "status": "completed"}]))
    assert delegated_tasks(run) == tasks
    grade = grade_agent_run(case, run, CORRECT, [{"title": "國內", "self_contained": True, "reason": "清楚"}])
    run["grade"] = grade
    summary = summarize_agent([case], [[run]])
    assert (summary["pass_rate"], summary["delegate_rate"], summary["subtask_self_contained_rate"], summary["plan_finished_rate"]) == (1.0, 1.0, 1.0, 1.0)
def test_judge_sees_the_conversation_questions_files_and_cited_passages(tmp_path):
    case = load_agent_cases(write_cases(tmp_path, case_record(kind="ask_user")))[0]
    cited = {"citation": 1, "source": "差旅.md", "chunk": 0}
    run = run_of(turn("日本每晚 5,500 元 [1]。", questions=[{"question": "去哪裡？", "answer": "日本"}], files=[], sources=(cited,)), file_texts={"#1 a.md": "內容"})
    content = agent_judge_messages(case, run, {("差旅.md", 0): ("日本每晚上限 5,500 元", True)})[1]["content"]
    assert "使用者：特休可以用小時請嗎？" in content and "助理提問：去哪裡？\n使用者回答：日本" in content
    assert "助理回答：日本每晚 5,500 元 。" in content and "《#1 a.md》\n內容" in content
    assert content.endswith("助理引用的原文：\n日本每晚上限 5,500 元")
    assert "助理引用的原文" not in agent_judge_messages(case, run, {})[1]["content"]
def test_subtask_judgements_must_be_boolean():
    assert parse_subtask_judgement('{"self_contained": false, "reason": "缺範圍"}') == {"self_contained": False, "reason": "缺範圍"}
    with pytest.raises(ValueError):
        parse_subtask_judgement('{"self_contained": "否"}')