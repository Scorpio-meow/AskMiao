import argparse
import asyncio
import gc
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate_answers import ANSWER_PREVIEW_CHARS, EFFORTS, MODES, PROVIDERS, SWITCHES, rate
EVAL_USER_ID = 1
UNSCRIPTED_ANSWER = "沒有其他補充，請依你的判斷繼續。"
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="以真實模型跑代理模式的多步任務、多輪對話與長期指示題，評估任務完成度與代理行為")
    parser.add_argument("--golden", required=True, help="代理題組 JSONL")
    parser.add_argument("--corpus", required=True, help="在暫存環境中建立知識庫的文件目錄")
    parser.add_argument("--provider", required=True, choices=PROVIDERS)
    parser.add_argument("--api-base", required=True, help="模型 API 位址，例如 http://host:8000/v1")
    parser.add_argument("--api-key-env", help="存放 API 金鑰的環境變數名稱；不需要金鑰時省略")
    parser.add_argument("--model", required=True)
    parser.add_argument("--mode", required=True, choices=MODES)
    parser.add_argument("--reasoning-effort", required=True, choices=EFFORTS)
    parser.add_argument("--runs", required=True, type=int, help="每題重跑次數")
    parser.add_argument("--concurrency", required=True, type=int, help="同時進行的題數")
    parser.add_argument("--judge-model", required=True, help="評分用的模型（同一個 API 位址）")
    parser.add_argument("--judge-reasoning-effort", required=True, choices=EFFORTS)
    parser.add_argument("--allow-web", required=True, choices=SWITCHES, help="可不可以上網；true 時使用 .env 或環境變數的 WEB_SEARCH_ENDPOINT")
    parser.add_argument("--block-web-after-kb", required=True, choices=SWITCHES, help="讀過知識庫、附件或對話檔案後是否停用聯網工具（BLOCK_WEB_TOOLS_AFTER_KB）")
    parser.add_argument("--only", nargs="+", help="只跑名稱包含這些字的題目")
    parser.add_argument("--output", help="把完整結果寫成 JSON 檔")
    args = parser.parse_args()
    if args.runs < 1 or args.concurrency < 1:
        parser.error("--runs 與 --concurrency 必須是正整數")
    if args.api_key_env and not os.environ.get(args.api_key_env):
        parser.error(f"環境變數 {args.api_key_env} 沒有設定")
    return args
def create_conversation(title: str) -> int:
    from app.models import Conversation
    from app.models.database import SessionLocal
    with SessionLocal() as db:
        conversation = Conversation(user_id=EVAL_USER_ID, title=title, created_at=datetime.utcnow(), updated_at=datetime.utcnow())
        db.add(conversation)
        db.commit()
        return conversation.id
def read_files(conversation_id: int, files: list) -> dict:
    from app.core.limits import MAX_TOOL_RESULT_CHARS
    from app.models.database import SessionLocal
    from app.services import conversation_files
    from app.services.file_builders import file_text
    texts = {}
    with SessionLocal() as db:
        for file in files:
            stored = conversation_files.get_file(db, file["id"], EVAL_USER_ID, conversation_id, with_data=True)
            texts[f"#{file['id']} {stored.filename}"] = file_text(stored.filename, stored.data)[:MAX_TOOL_RESULT_CHARS]
    return texts
async def run_case(agent, case, args, endpoint) -> dict:
    from app.rag.agent_evaluator import case_instructions
    from app.rag.tool_approval import approval_broker
    conversation_id = await asyncio.to_thread(create_conversation, case.name)
    history, turns = [], []
    started = time.monotonic()
    try:
        for turn_case in case.turns:
            answers = list(turn_case["answers"])
            turn = {"answer": "", "sources_detail": [], "steps": [], "plan": None, "files": [], "questions": [], "turns_used": None}
            async for event in agent.stream_research(
                query=turn_case["query"],
                endpoint=endpoint,
                model_name=args.model,
                conversation_history=list(history),
                reasoning_effort=args.reasoning_effort,
                attachments=None,
                approval_user_id=EVAL_USER_ID,
                conversation_id=conversation_id,
                mode=args.mode,
                instructions=case_instructions(case),
                allow_web=args.allow_web == "true",
            ):
                kind, data = event["event"], event["data"]
                if kind == "question":
                    reply = answers.pop(0) if answers else UNSCRIPTED_ANSWER
                    turn["questions"].append({"question": data["question"], "answer": reply})
                    approval_broker.answer(data["question_id"], EVAL_USER_ID, reply)
                elif kind == "approval_required":
                    approval_broker.resolve(data["approval_id"], EVAL_USER_ID, True, False)
                elif kind == "step_end":
                    turn["steps"].append({"tool": data["tool"], "arguments": data.get("arguments"), "status": data.get("status"), "agent": data.get("agent")})
                elif kind == "plan":
                    turn["plan"] = data["items"]
                elif kind == "file" and data["action"] in ("created", "updated"):
                    turn["files"].append({"id": data["file"]["id"], "filename": data["file"]["filename"]})
                elif kind == "done":
                    turn.update(answer=data["answer"], sources_detail=data["sources_detail"], turns_used=data["turns_used"])
            if turn["turns_used"] is None:
                raise RuntimeError("研究迴圈沒有送出 done 事件")
            turns.append(turn)
            history += [{"role": "user", "content": turn_case["query"]}, {"role": "assistant", "content": turn["answer"]}]
        files = [file for turn in turns for file in turn["files"]]
        file_texts = await asyncio.to_thread(read_files, conversation_id, files)
        return {"turns": turns, "file_texts": file_texts, "total_time": round(time.monotonic() - started, 2), "error": None}
    except Exception as e:
        return {"turns": turns, "file_texts": {}, "total_time": None, "error": f"{type(e).__name__}: {e}"}
async def judge(messages, args, endpoint, parse):
    from app.core.llm_client import chat_completion
    reply = await chat_completion(messages, endpoint=endpoint, model_name=args.judge_model, reasoning_effort=args.judge_reasoning_effort)
    return parse(reply.get("content") or "")
async def evaluate(cases, agent, lookup, args, endpoint) -> list:
    from app.rag.agent_evaluator import agent_judge_messages, delegated_tasks, grade_agent_run, parse_subtask_judgement, subtask_judge_messages
    from app.rag.answer_evaluator import parse_judgement
    gate = asyncio.Semaphore(args.concurrency)
    results = [[None] * args.runs for _ in cases]
    done = 0
    async def one(index, run_index):
        nonlocal done
        case = cases[index]
        async with gate:
            run = await run_case(agent, case, args, endpoint)
            judgement, subtasks = None, []
            if not run["error"]:
                try:
                    judgement = await judge(agent_judge_messages(case, run, lookup), args, endpoint, parse_judgement)
                    for task in delegated_tasks(run):
                        subtasks.append({"title": task.get("title"), **await judge(subtask_judge_messages(task), args, endpoint, parse_subtask_judgement)})
                except Exception as e:
                    run["error"] = f"評分失敗 {type(e).__name__}: {e}"
        run["grade"] = grade_agent_run(case, run, judgement, subtasks)
        results[index][run_index] = run
        done += 1
        mark = "通過" if run["grade"]["passed"] else f"失敗（{'、'.join(run['grade']['failures'])}）"
        print(f"[{done}/{len(cases) * args.runs}] {case.name}：{mark}", flush=True)
    await asyncio.gather(*(one(i, r) for r in range(args.runs) for i in range(len(cases))))
    return results
def print_report(cases, results, summary) -> None:
    print(f"\n題數：{summary['num_cases']}，每題 {summary['runs_per_case']} 次")
    print(f"整體通過率：{rate(summary['pass_rate'])}　錯誤率：{rate(summary['error_rate'])}")
    print(f"每題穩定度：全過 {summary['always_pass']}、時過時不過 {summary['flaky']}、全不過 {summary['always_fail']}")
    print(f"計畫符合預期：{rate(summary['plan_match_rate'])}　有計畫時最後全部完成：{rate(summary['plan_finished_rate'])}")
    print(f"提問符合預期：{rate(summary['ask_match_rate'])}　委派題有委派：{rate(summary['delegate_rate'])}　子任務說明自足：{rate(summary['subtask_self_contained_rate'])}（{summary['subtasks_judged']} 個）")
    print(f"多輪第二問有查知識庫：{rate(summary['follow_up_search_rate'])}　多輪第二問有引用：{rate(summary['follow_up_citation_rate'])}　回答結尾自列參考來源：{rate(summary['source_list_rate'])}")
    print(f"中位數輪數 {summary['median_turns']}（最多 {summary['max_turns']}），中位數工具呼叫 {summary['median_tool_calls']} 次，重複的知識庫查詢 {summary['repeated_knowledge_queries']} 次")
    print(f"中位數耗時 {summary['median_seconds']} 秒（最長 {summary['max_seconds']} 秒）")
    print("\n各題型通過率：")
    for kind, value in summary["by_kind"].items():
        print(f"- {kind}：{value['pass_rate']:.3f}（{value['passed']}/{value['runs']}）")
    if summary["failures"]:
        print("\n失敗原因：" + "、".join(f"{k} {v}" for k, v in summary["failures"].items()))
    print("\n沒有每次都通過的題目：")
    for case, runs in zip(cases, results):
        passed = sum(r["grade"]["passed"] for r in runs)
        if passed == len(runs):
            continue
        print(f"\n■ {case.name}（{passed}/{len(runs)}，{case.kind}）")
        for index, r in enumerate(runs, start=1):
            g = r["grade"]
            if g["passed"]:
                continue
            extra = f" 評分：{g['judge']['verdict']}（{g['judge']['reason']}）" if g.get("judge") else ""
            if r.get("error"):
                extra += f" 錯誤：{r['error']}"
            print(f"  第 {index} 次 {'、'.join(g['failures'])}{extra}")
            for number, turn in enumerate(r["turns"], start=1):
                tools = "、".join(s["tool"] for s in turn["steps"]) or "（沒有呼叫工具）"
                print(f"    第 {number} 問 工具：{tools}；檔案：{'、'.join(f['filename'] for f in turn['files']) or '（無）'}")
                print(f"    回答：{turn['answer'][:ANSWER_PREVIEW_CHARS].replace(chr(10), ' ')}")
def main() -> int:
    args = parse_args()
    work_dir = Path(tempfile.mkdtemp(prefix="askmiao_agent_eval_"))
    os.environ["DATABASE_URL"] = f"sqlite:///{(work_dir / 'corpus.db').as_posix()}"
    os.environ["LOG_DIR"] = str(work_dir / "logs")
    os.environ["ENABLE_WEB_SEARCH"] = args.allow_web
    os.environ["BLOCK_WEB_TOOLS_AFTER_KB"] = args.block_web_after_kb
    try:
        from app.core.config import settings
    except ValueError as e:
        shutil.rmtree(work_dir, ignore_errors=True)
        print("後端設定有誤：" + "；".join(error["msg"] for error in e.errors()))
        return 1
    from app.core.llm_client import LlmEndpoint
    from app.models import User
    from app.models.database import SessionLocal, engine
    from app.rag.agent_evaluator import load_agent_cases, summarize_agent
    from app.rag.answer_evaluator import chunk_lookup
    from app.rag.evaluator import format_retrieval_settings, retrieval_settings
    from evaluate_retrieval import build_corpus_knowledge_base
    print(f"檢索設定：{format_retrieval_settings(retrieval_settings(settings))}")
    print(f"聯網：{'開啟，' + settings.WEB_SEARCH_ENDPOINT if settings.ENABLE_WEB_SEARCH else '關閉'}；讀過內部資料後停用聯網：{settings.BLOCK_WEB_TOOLS_AFTER_KB}")
    cases = load_agent_cases(args.golden)
    if args.only:
        cases = [case for case in cases if any(word in case.name for word in args.only)]
        if not cases:
            print("沒有符合 --only 的題目")
            return 1
    endpoint = LlmEndpoint(
        provider=args.provider,
        api_base=args.api_base,
        api_key=os.environ[args.api_key_env] if args.api_key_env else None,
        max_output_tokens=None,
        public_only=False,
    )
    rag = None
    try:
        rag = build_corpus_knowledge_base(Path(args.corpus), work_dir)
        lookup = chunk_lookup(rag.vector_store.chunks.values())
        with SessionLocal() as db:
            db.add(User(id=EVAL_USER_ID, username="agent-eval", email="agent-eval@example.com", hashed_password="x", tokens_valid_after=datetime.utcnow()))
            db.commit()
        started = time.monotonic()
        results = asyncio.run(evaluate(cases, rag.pipeline.agent, lookup, args, endpoint))
        elapsed = round(time.monotonic() - started, 1)
    finally:
        if rag is not None and rag.bm25_store.bm25_searcher is not None:
            rag.bm25_store.bm25_searcher.close()
        rag = None
        gc.collect()
        engine.dispose()
        shutil.rmtree(work_dir, ignore_errors=True)
    summary = summarize_agent(cases, results)
    print_report(cases, results, summary)
    print(f"\n總耗時 {elapsed} 秒")
    if args.output:
        report = {
            "config": {k: v for k, v in vars(args).items() if k not in ("output", "api_key_env")},
            "retrieval_settings": retrieval_settings(settings),
            "summary": summary,
            "cases": [{"name": c.name, "kind": c.kind, "runs": runs} for c, runs in zip(cases, results)],
        }
        Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0
if __name__ == "__main__":
    sys.exit(main())