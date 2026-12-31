"""Count guest basic blocks within the mission benchmark window."""
import ctypes as C
from pathlib import Path
from weakref import WeakKeyDictionary

from unicorn import UcError


class Block(C.Structure):
    _fields_ = [
        ("address", C.c_uint64),
        ("hits", C.c_uint64),
        ("executed_bytes", C.c_uint64),
        ("ticks", C.c_uint64),
    ]


lib = C.CDLL(str(Path(__file__).with_suffix(".dylib")))
lib.init_blocks.argtypes = [C.c_uint64, C.c_uint64]
lib.attach_blocks.argtypes = [C.c_void_p, C.POINTER(C.c_size_t)]
lib.detach_blocks.argtypes = [C.c_void_p, C.c_size_t]
lib.top_block.argtypes = [C.POINTER(Block)]
lib.top_block.restype = None
lib.finish_epoch.argtypes = []
lib.finish_epoch.restype = None
finish_epoch = lib.finish_epoch
hooks = WeakKeyDictionary()

if lib.init_blocks(0x401000, 0x65CFFF):
    raise RuntimeError("Cannot allocate the basic block counters")


def attach(cpu):
    if cpu not in hooks:
        handle = C.c_size_t()
        status = lib.attach_blocks(cpu._uch, C.byref(handle))
        if status:
            raise UcError(status)
        hooks[cpu] = handle


def report():
    for cpu, handle in hooks.items():
        status = lib.detach_blocks(cpu._uch, handle)
        if status:
            raise UcError(status)
    hooks.clear()
    block = Block()
    for _ in range(24):
        lib.top_block(C.byref(block))
        if not block.ticks:
            break
        print("profile block", hex(block.address), block.hits, block.executed_bytes, block.ticks)
