import argparse
import asyncio
import gc
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate_answers import EFFORTS, PROVIDERS
SHOWN_QUESTIONS = 5
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="從知識庫的文件自動出檢索評估的題目，輸出可以直接交給 evaluate_retrieval.py")
    parser.add_argument("--output", required=True, help="輸出的 JSONL 檔；檔案已經存在時不覆蓋")
    parser.add_argument("--count", required=True, type=int, help="要幾題")
    parser.add_argument("--corpus", help="改用此目錄的文件在暫存環境建立知識庫，不使用正式資料庫與索引")
    parser.add_argument("--provider", required=True, choices=PROVIDERS)
    parser.add_argument("--api-base", required=True, help="模型 API 位址；抽到的文件片段會送到這裡")
    parser.add_argument("--api-key-env", help="存放 API 金鑰的環境變數名稱；不需要金鑰時省略")
    parser.add_argument("--model", required=True)
    parser.add_argument("--reasoning-effort", required=True, choices=EFFORTS)
    parser.add_argument("--concurrency", required=True, type=int, help="同時出幾題")
    parser.add_argument("--seed", required=True, type=int, help="抽片段的亂數種子；同一個值抽到同樣的片段")
    args = parser.parse_args()
    if args.count < 1 or args.concurrency < 1:
        parser.error("--count 與 --concurrency 必須是正整數")
    if args.api_key_env and not os.environ.get(args.api_key_env):
        parser.error(f"環境變數 {args.api_key_env} 沒有設定")
    if Path(args.output).exists():
        parser.error(f"{args.output} 已經存在，請換檔名")
    return args
def knowledge_base_chunks(corpus: str, work_dir: Path) -> list:
    from app.models.database import SessionLocal
    from app.rag.contextual_rag import HybridContextualRAG
    from evaluate_retrieval import build_corpus_knowledge_base, snapshot_index_files
    if corpus:
        rag = build_corpus_knowledge_base(Path(corpus), work_dir)
    else:
        snapshot_index_files(work_dir)
        rag = HybridContextualRAG(session_factory=SessionLocal, read_only=True)
    with rag.vector_store.lock:
        chunks = [chunk for _, chunk in sorted(rag.vector_store.chunks.items())]
    if rag.bm25_store.bm25_searcher is not None:
        rag.bm25_store.bm25_searcher.close()
    return chunks
def main() -> int:
    args = parse_args()
    from app.core.llm_client import LlmEndpoint, call_llm
    from app.rag.question_generator import generate_questions
    endpoint = LlmEndpoint(
        provider=args.provider,
        api_base=args.api_base,
        api_key=os.environ[args.api_key_env] if args.api_key_env else None,
        max_output_tokens=None,
        public_only=False,
    )
    work_dir = Path(tempfile.mkdtemp(prefix="askmiao_questions_"))
    try:
        chunks = knowledge_base_chunks(args.corpus, work_dir)
    finally:
        gc.collect()
        shutil.rmtree(work_dir, ignore_errors=True)
    async def ask(messages) -> str:
        return await call_llm(messages, endpoint=endpoint, model_name=args.model, reasoning_effort=args.reasoning_effort)
    cases, dropped = asyncio.run(generate_questions(chunks, args.count, args.concurrency, args.seed, ask))
    for reason, number in dropped.most_common():
        print(f"捨棄 {number} 題：{reason}")
    if not cases:
        print("沒有產生任何題目")
        return 1
    with open(args.output, "x", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + "\n")
    sources = {source for case in cases for source in case["relevant_sources"]}
    print(f"產生 {len(cases)} 題，涵蓋 {len(sources)} 份文件，寫入 {args.output}")
    for case in cases[:SHOWN_QUESTIONS]:
        print(f"- {case['query']}（{'、'.join(case['relevant_sources'])}：{case['relevant_passages'][0]}）")
    if len(cases) < args.count:
        print(f"少了 {args.count - len(cases)} 題：片段用完，或模型連續呼叫失敗")
    print("請先看過題目再使用，並自行加上知識庫沒有答案的反例。檔案含有文件原文，不要放進公開的 repo。")
    return 0
if __name__ == "__main__":
    sys.exit(main())