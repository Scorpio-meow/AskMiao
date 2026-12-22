import importlib
import io
import logging
import os
import pickle
import queue
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, BinaryIO, Callable, Dict, List, Optional, Tuple
from cryptography.fernet import Fernet
import psutil
from app.core.config import Settings, settings
from app.core.landlock import restrict_this_process
from app.core.limits import MAX_IDLE_PARSE_WORKER_BYTES, MAX_PARSE_ERROR_BYTES, PARSE_WATCH_INTERVAL_SECONDS, ExtractionLimits
logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
WORKER_LOCALE_VARS = ("TZ", "LANG", "LC_ALL", "PYTHONUTF8")
PARSE_STOPPED = "解析這個檔案超過時間或記憶體上限"
PARSE_RESULT_TOO_LARGE = "解析出的內容超過上限"
REPLY_LENGTH = struct.Struct("<Q")
SYSTEM_READ_PATHS = ("/usr", "/lib", "/lib64", "/etc")
RETURNED_DATA = {
    "ExtractionResult": "app.services.structured_data.models",
    "StructuredRecord": "app.services.structured_data.models",
    "PdfPages": "app.services.pdf_service",
}
RETURNED_ERRORS = {
    "DocumentRejected": "app.services.parse_sandbox",
    "DocumentLimitExceeded": "app.services.parse_sandbox",
    "ImageFileError": "app.services.image_files",
    "ConversationFileError": "app.services.conversation_files",
}
class DocumentRejected(ValueError):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason
class DocumentLimitExceeded(DocumentRejected):
    pass
@dataclass(frozen=True)
class InputFile:
    path: str
@dataclass(frozen=True)
class OutputDirectory:
    path: str
def _error_type(name: str) -> Optional[type]:
    found = getattr(importlib.import_module(RETURNED_ERRORS.get(name, "builtins")), name, None)
    return found if isinstance(found, type) and issubclass(found, Exception) else None
class _ReplyPickler(pickle.Pickler):
    def persistent_id(self, obj: Any) -> Optional[Tuple[str, str, Tuple[Any, ...]]]:
        kind = type(obj)
        if kind.__module__ == RETURNED_DATA.get(kind.__name__):
            return "data", kind.__name__, tuple(getattr(obj, field.name) for field in fields(obj))
        if kind is not str and isinstance(obj, str):
            return "text", "", (str.__str__(obj),)
        if isinstance(obj, Exception):
            base = next(base for base in kind.__mro__ if _error_type(base.__name__) is base)
            return "error", base.__name__, obj.args if base is kind else (f"{kind.__name__}: {obj}",)
        return None
    def reducer_override(self, obj: Any) -> Any:
        raise pickle.PicklingError(f"解析結果不可包含 {type(obj).__module__}.{type(obj).__qualname__}")
class _ReplyUnpickler(pickle.Unpickler):
    def persistent_load(self, reference: Any) -> Any:
        kind, name, values = reference
        if kind == "text":
            return values[0]
        if kind == "data" and name in RETURNED_DATA:
            return getattr(importlib.import_module(RETURNED_DATA[name]), name)(*values)
        error_type = _error_type(name) if kind == "error" else None
        if error_type is None:
            raise pickle.UnpicklingError(f"解析行程不可回傳 {name}")
        return error_type(*values)
    def find_class(self, module: str, name: str) -> Any:
        raise pickle.UnpicklingError(f"解析行程不可回傳 {module}.{name}")
def _packed(*reply: Any) -> bytes:
    buffer = io.BytesIO()
    _ReplyPickler(buffer).dump(reply)
    return buffer.getvalue()
def _unpacked(reply: bytes) -> Tuple[bool, Any, str]:
    succeeded, value, note = _ReplyUnpickler(io.BytesIO(reply)).load()
    return succeeded, value, note
def _send(stream: BinaryIO, reply: bytes) -> None:
    stream.write(REPLY_LENGTH.pack(len(reply)))
    stream.write(reply)
    stream.flush()
def _receive(stream: BinaryIO, max_bytes: int) -> bytes:
    header = stream.read(REPLY_LENGTH.size)
    if len(header) < REPLY_LENGTH.size:
        raise EOFError
    length = REPLY_LENGTH.unpack(header)[0]
    if length > max_bytes:
        raise DocumentLimitExceeded(PARSE_RESULT_TOO_LARGE)
    reply = stream.read(length)
    if len(reply) < length:
        raise EOFError
    return reply
def worker_environment(directory: str) -> Dict[str, str]:
    from app.services.mcp_service import build_stdio_env
    passed_on = {key: value for key, value in os.environ.items() if key in WORKER_LOCALE_VARS or key.upper() in Settings.model_fields}
    unused_secrets = {
        "DATABASE_URL": f"sqlite:///{Path(directory, 'unused.db').as_posix()}",
        "TOOL_SECRETS_KEY": Fernet.generate_key().decode("ascii"),
    }
    without_secrets = {key: value for key, value in passed_on.items() if key.upper() not in unused_secrets}
    return build_stdio_env({**without_secrets, **unused_secrets, "TMPDIR": directory, "TEMP": directory, "TMP": directory})
class _Worker:
    def __init__(self):
        self._temp = tempfile.TemporaryDirectory(prefix="askmiao-parse-", ignore_cleanup_errors=True)
        self._input, self._output, scratch = (Path(self._temp.name, name) for name in ("input", "output", "scratch"))
        for directory in (self._input, self._output, scratch):
            directory.mkdir()
        self._process = subprocess.Popen(
            [sys.executable, "-m", "app.services.parse_sandbox", str(self._input), str(self._output), str(scratch)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            cwd=BACKEND_DIR,
            env=worker_environment(str(scratch)),
        )
        try:
            _, (process_id, restricted), _ = _unpacked(_receive(self._process.stdout, MAX_PARSE_ERROR_BYTES))
        except EOFError as e:
            self.stop()
            raise RuntimeError("文件解析行程無法啟動") from e
        self._interpreter = psutil.Process(process_id)
        if sys.platform == "linux" and not restricted:
            logger.warning("這台主機的核心沒有啟用 Landlock，文件解析行程讀得到後端帳號能讀的檔案")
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
    def _worker_argument(self, value: Any) -> Any:
        if isinstance(value, InputFile):
            return shutil.copyfile(value.path, str(self._input / Path(value.path).name))
        return str(self._output) if isinstance(value, OutputDirectory) else value
    def _collect_output(self, directory: str) -> None:
        for name in os.listdir(self._output):
            collected = Path(directory, name)
            os.rename(self._output / name, collected)
            if collected.is_symlink() or not collected.is_file():
                raise RuntimeError("文件解析行程輸出了不是檔案的項目")
    def clear(self) -> bool:
        try:
            for directory in (self._input, self._output):
                for name in os.listdir(directory):
                    os.unlink(directory / name)
        except OSError:
            return False
        return True
    def call(self, function: Callable[..., Any], limits: ExtractionLimits, args: Tuple[Any, ...]) -> Tuple[bool, Any, str]:
        worker_args = tuple(self._worker_argument(value) for value in args)
        finished = threading.Event()
        watcher = threading.Thread(target=self._watch, args=(limits, finished), daemon=True)
        watcher.start()
        try:
            pickle.dump((function, worker_args, limits.max_parse_result_bytes), self._process.stdin)
            self._process.stdin.flush()
            reply = _receive(self._process.stdout, limits.max_parse_result_bytes + MAX_PARSE_ERROR_BYTES)
        except (EOFError, OSError) as e:
            raise DocumentLimitExceeded(PARSE_STOPPED) from e
        finally:
            finished.set()
            watcher.join()
        outcome = _unpacked(reply)
        for value in args:
            if isinstance(value, OutputDirectory):
                self._collect_output(value.path)
        return outcome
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
        return function(*(value.path if isinstance(value, (InputFile, OutputDirectory)) else value for value in args))
    worker = _available_worker()
    try:
        succeeded, value, note = worker.call(function, limits, args)
    except BaseException:
        worker.stop()
        raise
    if worker.memory_bytes() > MAX_IDLE_PARSE_WORKER_BYTES or not worker.clear():
        worker.stop()
    else:
        _idle.put(worker)
    if succeeded:
        return value
    value.add_note(note)
    raise value
def _packed_error(error: Exception) -> bytes:
    note = traceback.format_exc()
    try:
        packed = _packed(False, error, note)
        _unpacked(packed)
        return packed
    except Exception:
        return _packed(False, RuntimeError(f"{type(error).__name__}: {error}"), note)
def _packed_reply(function: Callable[..., Any], args: Tuple[Any, ...], max_result_bytes: int) -> bytes:
    try:
        reply = _packed(True, function(*args), "")
        if len(reply) > max_result_bytes:
            raise DocumentLimitExceeded(PARSE_RESULT_TOO_LARGE)
        return reply
    except Exception as e:
        return _packed_error(e)
def _worker_read_paths() -> List[str]:
    installed = (path for path in (*sys.path, sys.prefix, sys.base_prefix) if path and not BACKEND_DIR.is_relative_to(Path(path).resolve()))
    return [*SYSTEM_READ_PATHS, *installed, str(BACKEND_DIR / "app"), settings.DOMAIN_PROFILE_PATH]
def serve(input_directory: str, output_directory: str, scratch_directory: str) -> None:
    global inline
    from app.core.security_logging import configure_log_handler
    inline = True
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    replies = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    logging.basicConfig(level=settings.LOG_LEVEL, handlers=[configure_log_handler(logging.StreamHandler())])
    restricted = restrict_this_process([*_worker_read_paths(), input_directory], [output_directory, scratch_directory])
    _send(replies, _packed(True, (os.getpid(), restricted), ""))
    while True:
        try:
            function, args, max_result_bytes = pickle.load(sys.stdin.buffer)
        except EOFError:
            return
        _send(replies, _packed_reply(function, args, max_result_bytes))
if __name__ == "__main__":
    from app.services import parse_sandbox
    parse_sandbox.serve(*sys.argv[1:])