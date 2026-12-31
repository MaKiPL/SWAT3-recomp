"""Install one selected integer leaf compiled by the existing LLVM lifter."""
import ctypes as C
from pathlib import Path

from unicorn import Uc, UcError

here = Path(__file__).resolve().parent
bridge = C.CDLL(str(here / "leaf_bridge.dylib"))
target = C.CDLL(str(here / "leaf-target.dylib"))


class Leaf(C.Structure):
    _fields_ = [
        ("memory", C.c_void_p),
        ("fs", C.c_uint32),
        ("native", C.c_void_p),
    ]


bridge.attach_leaf.argtypes = [C.c_void_p, C.POINTER(C.c_size_t), C.c_uint64, C.POINTER(Leaf)]


def with_native_leaf(*args):
    cpu = Uc(*args)
    original_map = cpu.mem_map_ptr

    def map_memory(address, size, permissions, pointer):
        original_map(address, size, permissions, pointer)
        leaf = Leaf(pointer, 0x10000, C.cast(target.f59d6c0, C.c_void_p))
        hook = C.c_size_t()
        status = bridge.attach_leaf(cpu._uch, C.byref(hook), 0x59D6C0, C.byref(leaf))
        if status:
            raise UcError(status)
        cpu.native_leaf = leaf

    cpu.mem_map_ptr = map_memory
    return cpu
