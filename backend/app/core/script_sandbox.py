import logging
import os
import sys
from pathlib import Path
from typing import List, Sequence, Tuple
from app.core.landlock import SYSTEM_READ_PATHS, landlock_version, restrict_this_process
from app.core.seccomp import refuse_network
logger = logging.getLogger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]
READABLE_DEVICES = ("/dev/urandom", "/dev/random", "/dev/zero")
def isolated_command(command: Sequence[str], temporary: str, directory: str) -> Tuple[List[str], str]:
    if sys.platform != "linux":
        return list(command), directory
    if landlock_version() == 0:
        logger.warning("這台主機的核心沒有啟用 Landlock，技能腳本讀得到後端帳號能讀的檔案")
    return [sys.executable, "-m", "app.core.script_sandbox", temporary, directory, *command], str(BACKEND_DIR)
def run(temporary: str, directory: str, *command: str) -> None:
    installed = [path for path in (sys.prefix, sys.base_prefix) if not BACKEND_DIR.is_relative_to(Path(path).resolve())]
    program = str(Path(command[0]).resolve())
    restrict_this_process(READABLE_DEVICES, [temporary, "/dev/null"], [*SYSTEM_READ_PATHS, *installed, program, temporary])
    refuse_network()
    os.chdir(directory)
    os.execv(command[0], command)
if __name__ == "__main__":
    run(*sys.argv[1:])