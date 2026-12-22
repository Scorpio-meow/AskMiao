import logging
import os
import pickle
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Tuple
import psutil
from app.core.limits import MAX_IDLE_PARSE_WORKER_BYTES, PARSE_WATCH_INTERVAL_SECONDS, ExtractionLimits
logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
PARSE_STOPPED = "解析這個檔案超過時間或記憶體上限"
PARSE_RESULT_TOO_LARGE = "解析出的內容超過上限"
class DocumentRejected(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason
class DocumentLimitExceeded(DocumentRejected):
    pass
class _Worker:
    def __init__(self):
        self._temp = tempfile.TemporaryDirectory(prefix="askmiao-parse-", ignore_cleanup_errors=True)
        self._process = subprocess.Popen(
            [sys.executable, "-m", "app.services.parse_sandbox"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=BACKEND_DIR,
            env={**os.environ, "TMPDIR": self._temp.name, "TEMP": self._temp.name, "TMP": self._temp.name},
        )
        try:
            self._interpreter = psutil.Process(pickle.load(self._process.stdout))
        except EOFError as e:
            self.stop()
            raise RuntimeError("文件解析行程無法啟動") from e
    def alive(self) -> bool:
        return self._process.poll() is None
    def memory_bytes(self) -> int:
        try:
            return self._interpreter.memory_info().rss
        except psutil.Error:
            return 0
    def stop(self) -> None:
        self._process.kill()
        self._process.communicate()
        self._temp.cleanup()
    def _watch(self, limits: ExtractionLimits, finished: threading.Event) -> None:
        deadline = time.monotonic() + limits.max_parse_seconds
        while not finished.wait(PARSE_WATCH_INTERVAL_SECONDS):
            memory = self.memory_bytes()
            if time.monotonic() > deadline or memory > limits.max_parse_memory_bytes:
                logger.warning(f"文件解析超過上限（{limits.max_parse_seconds} 秒、{limits.max_parse_memory_bytes} bytes），目前使用 {memory} bytes，已強制結束")
                self._process.kill()
                return
    def call(self, function: Callable[..., Any], limits: ExtractionLimits, args: Tuple[Any, ...]) -> Tuple[bool, Any]:
        finished = threading.Event()
        watcher = threading.Thread(target=self._watch, args=(limits, finished), daemon=True)
        watcher.start()
        try:
            pickle.dump((function, args, limits.max_parse_result_bytes), self._process.stdin)
            self._process.stdin.flush()
            return pickle.load(self._process.stdout)
        except (EOFError, OSError, pickle.UnpicklingError) as e:
            raise DocumentLimitExceeded(PARSE_STOPPED) from e
        finally:
            finished.set()
            watcher.join()
inline = False
_idle: "queue.LifoQueue[_Worker]" = queue.LifoQueue()
def _available_worker() -> _Worker:
    while True:
        try:
            worker = _idle.get_nowait()
        except queue.Empty:
            return _Worker()
        if worker.alive():
            return worker
        worker.stop()
def run_isolated(function: Callable[..., Any], limits: ExtractionLimits, *args: Any) -> Any:
    if inline:
        return function(*args)
    worker = _available_worker()
    try:
        succeeded, value = worker.call(function, limits, args)
    except BaseException:
        worker.stop()
        raise
    if worker.memory_bytes() > MAX_IDLE_PARSE_WORKER_BYTES:
        worker.stop()
    else:
        _idle.put(worker)
    if succeeded:
        return value
    raise value
def _packed_error(error: Exception) -> bytes:
    error.add_note(traceback.format_exc())
    try:
        packed = pickle.dumps((False, error))
        pickle.loads(packed)
        return packed
    except Exception:
        return pickle.dumps((False, RuntimeError(f"{type(error).__name__}: {error}")))
def _packed_reply(function: Callable[..., Any], args: Tuple[Any, ...], max_result_bytes: int) -> bytes:
    try:
        reply = pickle.dumps((True, function(*args)))
        if len(reply) > max_result_bytes:
            raise DocumentLimitExceeded(PARSE_RESULT_TOO_LARGE)
        return reply
    except Exception as e:
        return _packed_error(e)
def serve() -> None:
    global inline
    from app.core.config import settings
    from app.core.security_logging import configure_log_handler
    inline = True
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    logging.basicConfig(level=settings.LOG_LEVEL, handlers=[configure_log_handler(logging.StreamHandler())])
    pickle.dump(os.getpid(), replies)
    replies.flush()
    while True:
        try:
            function, args, max_result_bytes = pickle.load(sys.stdin.buffer)
        except EOFError:
            return
        replies.write(_packed_reply(function, args, max_result_bytes))
        replies.flush()
if __name__ == "__main__":
    from app.services import parse_sandbox
    parse_sandbox.serve()