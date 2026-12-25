import ctypes
import platform
import struct
import sys
from errno import EACCES
from app.core.landlock import PR_SET_NO_NEW_PRIVS, checked
SET_MODE_FILTER = 1
FILTER_FLAG_ALL_THREADS = 1
LOAD, JUMP_IF_EQUAL, JUMP_IF_AT_LEAST, RETURN = 0x20, 0x15, 0x35, 0x06
CALL_NUMBER, ARCHITECTURE = 0, 4
ALLOW, REFUSE = 0x7FFF0000, 0x00050000 | EACCES
X32_CALLS = 0x40000000
IO_URING_SETUP = 425
SYSTEMS = {
    "x86_64": {"architecture": 0xC000003E, "seccomp": 317, "socket": 41},
    "aarch64": {"architecture": 0xC00000B7, "seccomp": 277, "socket": 198},
}
def _instruction(code: int, value: int, if_true: int = 0, if_false: int = 0) -> bytes:
    return struct.pack("=HBBI", code, if_true, if_false, value)
def no_network_program(architecture: int, socket: int) -> bytes:
    return b"".join([
        _instruction(LOAD, ARCHITECTURE),
        _instruction(JUMP_IF_EQUAL, architecture, if_false=5),
        _instruction(LOAD, CALL_NUMBER),
        _instruction(JUMP_IF_AT_LEAST, X32_CALLS, if_true=3),
        _instruction(JUMP_IF_EQUAL, socket, if_true=2),
        _instruction(JUMP_IF_EQUAL, IO_URING_SETUP, if_true=1),
        _instruction(RETURN, ALLOW),
        _instruction(RETURN, REFUSE),
    ])
class _Program(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ushort), ("instructions", ctypes.c_char_p)]
def refuse_network() -> bool:
    system = SYSTEMS.get(platform.machine()) if sys.platform == "linux" else None
    if system is None:
        return False
    instructions = no_network_program(system["architecture"], system["socket"])
    program = _Program(len(instructions) // 8, instructions)
    libc = ctypes.CDLL(None, use_errno=True)
    checked(libc.prctl(PR_SET_NO_NEW_PRIVS, ctypes.c_ulong(1), ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0)))
    refused_thread = checked(libc.syscall(system["seccomp"], SET_MODE_FILTER, FILTER_FLAG_ALL_THREADS, ctypes.byref(program)))
    if refused_thread:
        raise RuntimeError("無法對解析行程的所有執行緒套用系統呼叫限制")
    return True