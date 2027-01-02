"""Count guest basic blocks within the mission benchmark window."""
import ctypes as C
import sqlite3
from pathlib import Path
from weakref import WeakKeyDictionary

from unicorn import UcError


lib = C.CDLL(str(Path(__file__).with_name("guest_block_time.dylib")))
lib.init_blocks.argtypes = [C.c_uint64, C.c_uint64]
lib.attach_blocks.argtypes = [C.c_void_p, C.POINTER(C.c_size_t)]
lib.detach_blocks.argtypes = [C.c_void_p, C.c_size_t]
lib.sum_function_ticks.argtypes = [C.POINTER(C.c_uint64), C.POINTER(C.c_uint64), C.c_size_t]
lib.sum_function_ticks.restype = None
lib.finish_epoch.argtypes = []
lib.finish_epoch.restype = None
finish_epoch = lib.finish_epoch
lib.enable_block_timing.argtypes = [C.c_int]
lib.enable_block_timing.restype = None
enable = lib.enable_block_timing
hooks = WeakKeyDictionary()

if lib.init_blocks(0x401000, 0x65CFFF):
    raise RuntimeError("Cannot allocate the basic block counters")
enable(0)


def attach(cpu):
    if cpu not in hooks:
        handle = C.c_size_t()
        status = lib.attach_blocks(cpu._uch, C.byref(handle))
        if status:
            raise UcError(status)
        hooks[cpu] = handle


def report(detach=True):
    if detach:
        for cpu, handle in hooks.items():
            status = lib.detach_blocks(cpu._uch, handle)
            if status:
                raise UcError(status)
        hooks.clear()
    database = Path(__file__).resolve().parents[1] / "recompiler" / "recompiler.db"
    with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True) as db:
        functions = db.execute(
            "SELECT va, name, reason, ir IS NOT NULL FROM functions ORDER BY va"
        ).fetchall()
    addresses = (C.c_uint64 * len(functions))(*(f[0] for f in functions))
    ticks = (C.c_uint64 * len(functions))()
    lib.sum_function_ticks(addresses, ticks, len(functions))
    for (address, name, reason, has_ir), elapsed in sorted(
        zip(functions, ticks), key=lambda row: row[1], reverse=True
    )[:800]:
        if elapsed:
            print("profile region", hex(address), elapsed, has_ir, name, reason)
    print("profile region_total", sum(ticks))
