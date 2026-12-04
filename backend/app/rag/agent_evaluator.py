import json
import re
import statistics
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence
from app import prompts
from app.services.agent_instructions import format_instructions
from .agent_mode import ASK_USER_TOOL_NAME, DELEGATE_TOOL_NAME
from .answer_evaluator import JSON_OBJECT_PATTERN, ChunkLookup, cited_texts, missing_facts
from .research_session import strip_citations
from .tools import KNOWLEDGE_TOOL_NAMES
AGENT_KINDS = ("plan_file", "delegate", "ask_user", "direct", "chitchat", "negative", "multi_turn", "instructions")
EXPECT_TYPES = {
    "plan": bool,
    "ask_user": bool,
    "file_extension": str,
    "file_facts": list,
    "facts": list,
    "no_tools": bool,
    "no_file": bool,
    "pattern": str,
    "max_bullets": int,
    "citation": bool,
    "english": bool,
}
INSTRUCTION_KINDS = ("organization", "personal")
BULLET_PATTERN = re.compile(r"^\s*(?:[-*+•]|\d+[.、)])\s+", re.M)
CJK_PATTERN = re.compile(r"[一-鿿]")
LATIN_PATTERN = re.compile(r"[A-Za-z]")
CITATION_MARK = re.compile(r"\[\d+\]")
SOURCE_LIST_PATTERN = re.compile(r"^\s*[#*>\-]*\s*(?:參考(?:資料|來源|文件)|資料來源|引用來源)", re.M)
ENGLISH_MIN_LATIN_SHARE = 0.8
@dataclass
class AgentCase:
    name: str
    kind: str
    turns: List[Dict[str, Any]]
    instructions: Dict[str, str]
    expect: Dict[str, Any]
    rubric: str
    @property
    def expected_verdict(self) -> str:
        return "refused" if self.kind == "negative" else "correct"
def _fact_groups(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(group, list) and group and all(isinstance(item, str) and item.strip() for item in group) for group in value
    )
def _check_turn(turn: Any, where: str) -> Dict[str, Any]:
    if not isinstance(turn, dict) or not isinstance(turn.get("query"), str) or not turn["query"].strip():
        raise ValueError(f"{where}的每個 turns 元素都要有 query")
    answers = turn.get("answers", [])
    if not isinstance(answers, list) or not all(isinstance(a, str) and a.strip() for a in answers):
        raise ValueError(f"{where}的 answers 必須是字串陣列")
    return {"query": turn["query"].strip(), "answers": answers}
def _check_expect(expect: Any, where: str) -> Dict[str, Any]:
    if not isinstance(expect, dict):
        raise ValueError(f"{where}缺少 expect")
    for key, value in expect.items():
        if key not in EXPECT_TYPES:
            raise ValueError(f"{where}的 expect 有未知的欄位 {key}")
        if not isinstance(value, EXPECT_TYPES[key]) or (EXPECT_TYPES[key] is int and isinstance(value, bool)):
            raise ValueError(f"{where}的 expect.{key} 型別不對")
    for key in ("facts", "file_facts"):
        if key in expect and not _fact_groups(expect[key]):
            raise ValueError(f"{where}的 expect.{key} 必須是陣列，每個元素是可接受寫法的字串陣列")
    if "pattern" in expect:
        re.compile(expect["pattern"])
    return expect
def load_agent_cases(path: str) -> List[AgentCase]:
    cases: List[AgentCase] = []
    names = set()
    with open(path, encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            where = f"{path} 第 {line_number} 行"
            name, kind, turns, rubric = record.get("name"), record.get("kind"), record.get("turns"), record.get("rubric")
            instructions = record.get("instructions", {})
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError(f"{where}缺少 name，或 name 重複")
            if kind not in AGENT_KINDS:
                raise ValueError(f"{where}的 kind 必須是 {'、'.join(AGENT_KINDS)} 之一")
            if not isinstance(turns, list) or not turns:
                raise ValueError(f"{where}缺少 turns")
            if kind == "multi_turn" and len(turns) < 2:
                raise ValueError(f"{where}是多輪題，至少要有兩個 turns")
            if not isinstance(rubric, str) or not rubric.strip():
                raise ValueError(f"{where}缺少 rubric")
            if not isinstance(instructions, dict) or not all(k in INSTRUCTION_KINDS and isinstance(v, str) and v.strip() for k, v in instructions.items()):
                raise ValueError(f"{where}的 instructions 只能有 organization 與 personal 兩個字串欄位")
            names.add(name)
            cases.append(AgentCase(name, kind, [_check_turn(t, where) for t in turns], instructions, _check_expect(record.get("expect"), where), rubric.strip()))
    if not cases:
        raise ValueError(f"{path} 沒有任何評估案例")
    return cases
def case_instructions(case: AgentCase) -> str:
    return format_instructions(case.instructions.get("organization", ""), case.instructions.get("personal", ""))
def conversation_text(case: AgentCase, run: Dict[str, Any]) -> str:
    lines: List[str] = []
    for turn_case, turn in zip(case.turns, run["turns"]):
        lines.append(prompts.AGENT_JUDGE_USER.format(text=turn_case["query"]))
        lines.extend(prompts.AGENT_JUDGE_QUESTION.format(**asked) for asked in turn["questions"])
        lines.append(prompts.AGENT_JUDGE_ANSWER.format(text=strip_citations(turn["answer"])))
    return "\n\n".join(lines)
def agent_judge_messages(case: AgentCase, run: Dict[str, Any], lookup: ChunkLookup) -> List[Dict[str, str]]:
    files = "\n\n".join(prompts.AGENT_JUDGE_FILE.format(filename=name, text=text) for name, text in run["file_texts"].items())
    content = prompts.AGENT_JUDGE_CASE.format(conversation=conversation_text(case, run), rubric=case.rubric, files=files or prompts.AGENT_JUDGE_NO_FILES)
    cited = cited_texts([detail for turn in run["turns"] for detail in turn["sources_detail"]], lookup, [])
    if cited:
        content += prompts.AGENT_JUDGE_CITED.format(cited="\n\n".join(cited))
    return [
        {"role": "system", "content": prompts.AGENT_JUDGE_SYSTEM},
        {"role": "user", "content": content},
    ]
def subtask_judge_messages(task: Dict[str, str]) -> List[Dict[str, str]]:
    return [
        {"role": "system", "content": prompts.SUBTASK_JUDGE_SYSTEM},
        {"role": "user", "content": prompts.SUBTASK_JUDGE_CASE.format(title=task.get("title", ""), instructions=task.get("instructions", ""))},
    ]
def parse_subtask_judgement(text: str) -> Dict[str, Any]:
    match = JSON_OBJECT_PATTERN.search(text or "")
    if not match:
        raise ValueError(f"評分模型沒有回傳 JSON：{(text or '')[:200]}")
    data = json.loads(match.group(0))
    if not isinstance(data.get("self_contained"), bool):
        raise ValueError(f"評分模型回傳的 self_contained 不是布林值：{data.get('self_contained')}")
    return {"self_contained": data["self_contained"], "reason": str(data.get("reason", ""))}
def delegated_tasks(run: Dict[str, Any]) -> List[Dict[str, str]]:
    return [
        task
        for turn in run["turns"]
        for step in turn["steps"]
        if step["tool"] == DELEGATE_TOOL_NAME and not step.get("agent")
        for task in (step.get("arguments") or {}).get("tasks") or []
        if isinstance(task, dict)
    ]
def latin_share(answer: str) -> float:
    latin = len(LATIN_PATTERN.findall(answer))
    total = latin + len(CJK_PATTERN.findall(answer))
    return latin / total if total else 0.0
def _instruction_followed(expect: Dict[str, Any], answer: str) -> bool:
    if "pattern" in expect and not re.search(expect["pattern"], answer):
        return False
    if "max_bullets" in expect and len(BULLET_PATTERN.findall(answer)) > expect["max_bullets"]:
        return False
    if expect.get("english") and latin_share(strip_citations(answer)) < ENGLISH_MIN_LATIN_SHARE:
        return False
    return True
def grade_agent_run(case: AgentCase, run: Dict[str, Any], judgement: Optional[Dict[str, str]], subtasks: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    turns = run.get("turns") or []
    answer = turns[-1]["answer"] if turns else ""
    steps = [step for turn in turns for step in turn["steps"]]
    main_steps = [step for step in steps if not step.get("agent")]
    files = [file for turn in turns for file in turn["files"]]
    knowledge_queries = [json.dumps([s["tool"], s.get("arguments")], ensure_ascii=False, sort_keys=True) for s in steps if s["tool"] in KNOWLEDGE_TOOL_NAMES]
    plans = [turn["plan"] for turn in turns if turn["plan"]]
    expect = case.expect
    planned = bool(plans)
    asked = any(step["tool"] == ASK_USER_TOOL_NAME for step in main_steps)
    result: Dict[str, Any] = {
        "judge": judgement,
        "planned": planned,
        "plan_finished": planned and all(item["status"] == "completed" for item in plans[-1]),
        "plan_match": planned == expect["plan"] if "plan" in expect else None,
        "asked": asked,
        "ask_match": asked == expect["ask_user"] if "ask_user" in expect else None,
        "delegated": any(step["tool"] == DELEGATE_TOOL_NAME for step in main_steps),
        "subtasks": list(subtasks),
        "tool_calls": len(steps),
        "repeated_knowledge_queries": len(knowledge_queries) - len(set(knowledge_queries)),
        "turns_used": sum(turn["turns_used"] for turn in turns if turn["turns_used"] is not None),
        "source_list": bool(SOURCE_LIST_PATTERN.search(answer)),
        "files": [file["filename"] for file in files],
        "follow_up_searched": any(step["tool"] in KNOWLEDGE_TOOL_NAMES for step in turns[-1]["steps"]) if len(turns) > 1 else None,
        "follow_up_cited": bool(CITATION_MARK.search(answer) and turns[-1]["sources_detail"]) if len(turns) > 1 else None,
    }
    if run.get("error"):
        result.update({"passed": False, "failure": "error", "failures": ["error"]})
        return result
    failures: List[str] = []
    if "facts" in expect and missing_facts(answer, expect["facts"]):
        failures.append("missing_facts")
    if "file_extension" in expect and not any(name.lower().endswith(expect["file_extension"]) for name in result["files"]):
        failures.append("no_file")
    if "file_facts" in expect and missing_facts("\n".join(run["file_texts"].values()), expect["file_facts"]):
        failures.append("missing_file_facts")
    if expect.get("no_tools") and steps:
        failures.append("used_tools")
    if expect.get("no_file") and files:
        failures.append("made_file")
    if not _instruction_followed(expect, answer):
        failures.append("instruction_ignored")
    if expect.get("citation") and not (CITATION_MARK.search(answer) and turns[-1]["sources_detail"]):
        failures.append("no_citation")
    if judgement is None or judgement["verdict"] != case.expected_verdict:
        failures.append(f"judge_{judgement['verdict']}" if judgement else "judge_missing")
    result.update({"passed": not failures, "failure": failures[0] if failures else None, "failures": failures})
    return result
def _rate(values: Sequence[bool]) -> Optional[float]:
    return round(sum(values) / len(values), 3) if values else None
def _median(values: Sequence[float]) -> Optional[float]:
    return round(statistics.median(values), 2) if values else None
def summarize_agent(cases: Sequence[AgentCase], results: Sequence[Sequence[Dict[str, Any]]]) -> Dict[str, Any]:
    runs = [(case, run) for case, case_runs in zip(cases, results) for run in case_runs]
    grades = [run["grade"] for _, run in runs]
    by_kind: Dict[str, Dict[str, Any]] = {}
    for case, run in runs:
        entry = by_kind.setdefault(case.kind, {"runs": 0, "passed": 0})
        entry["runs"] += 1
        entry["passed"] += run["grade"]["passed"]
    for entry in by_kind.values():
        entry["pass_rate"] = round(entry["passed"] / entry["runs"], 3)
    stability = Counter(
        "always_pass" if all(r["grade"]["passed"] for r in case_runs) else "always_fail" if not any(r["grade"]["passed"] for r in case_runs) else "flaky"
        for case_runs in results
    )
    subtasks = [judged for grade in grades for judged in grade["subtasks"] if judged.get("self_contained") is not None]
    durations = [run["total_time"] for _, run in runs if run.get("total_time") is not None]
    return {
        "num_cases": len(cases),
        "runs_per_case": len(results[0]) if results else 0,
        "pass_rate": _rate([g["passed"] for g in grades]),
        "by_kind": by_kind,
        "always_pass": stability["always_pass"],
        "flaky": stability["flaky"],
        "always_fail": stability["always_fail"],
        "failures": dict(Counter(f for g in grades for f in g.get("failures", []))),
        "plan_match_rate": _rate([g["plan_match"] for g in grades if g["plan_match"] is not None]),
        "plan_finished_rate": _rate([g["plan_finished"] for g in grades if g["planned"]]),
        "ask_match_rate": _rate([g["ask_match"] for g in grades if g["ask_match"] is not None]),
        "delegate_rate": _rate([g["delegated"] for (case, _), g in zip(runs, grades) if case.kind == "delegate"]),
        "subtask_self_contained_rate": _rate([j["self_contained"] for j in subtasks]),
        "subtasks_judged": len(subtasks),
        "source_list_rate": _rate([g["source_list"] for g in grades]),
        "follow_up_search_rate": _rate([g["follow_up_searched"] for g in grades if g["follow_up_searched"] is not None]),
        "follow_up_citation_rate": _rate([g["follow_up_cited"] for g in grades if g["follow_up_cited"] is not None]),
        "repeated_knowledge_queries": sum(g["repeated_knowledge_queries"] for g in grades),
        "median_turns": _median([g["turns_used"] for g in grades]),
        "max_turns": max((g["turns_used"] for g in grades), default=None),
        "median_tool_calls": _median([g["tool_calls"] for g in grades]),
        "median_seconds": _median(durations),
        "max_seconds": max(durations, default=None),
        "error_rate": _rate(["error" in g.get("failures", []) for g in grades]),
    }