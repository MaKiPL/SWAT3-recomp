"""One native arena shared by Python and Unicorn calls."""
import ctypes as C
from pathlib import Path
from unicorn import UcError

from native import PORTABLE, runtime_library

lib=C.CDLL(str(Path(__file__).with_name(runtime_library("arena_native"))))
if PORTABLE:
    from unicorn_api import bind_unicorn
    bind_unicorn(lib)
lib.arena_create.argtypes=[C.c_void_p,C.c_uint32,C.c_uint32]
lib.arena_create.restype=C.c_void_p
lib.arena_destroy.argtypes=[C.c_void_p]
lib.arena_destroy.restype=None
lib.arena_malloc.argtypes=[C.c_void_p,C.c_uint32,C.POINTER(C.c_uint32)]
lib.arena_free.argtypes=[C.c_void_p,C.c_uint32]
active=None


class Binding(C.Structure):
    _fields_=[
        ("arena",C.c_void_p),("memory",C.c_void_p),("size",C.c_uint32),
        ("release",C.c_uint32),("failed",C.c_uint32),
    ]


lib.arena_attach.argtypes=[C.c_void_p,C.POINTER(C.c_size_t),C.c_uint64,C.POINTER(Binding)]


class NativeArena:
    def __init__(self,lo,hi,memory):
        global active
        self.memory=memory
        self.handle=lib.arena_create(C.addressof(memory),lo,hi)
        if not self.handle:
            raise MemoryError("Cannot initialize the native guest heap")
        active=self

    def malloc(self,size):
        value=C.c_uint32()
        if lib.arena_malloc(self.handle,size,C.byref(value)):
            raise MemoryError("Cannot allocate the guest heap span")
        return value.value

    def free(self,address):
        if lib.arena_free(self.handle,address):
            raise RuntimeError("invalid guest heap span")

    def __del__(self):
        if getattr(self,"handle",None):
            lib.arena_destroy(self.handle)


def attach(cpu,memory):
    if not active or active.memory is not memory:
        raise RuntimeError("Native guest heap does not match the mapped memory")
    bindings={}
    for address,is_free in ((0x62a8fc,0),(0x62a813,1)):
        binding=Binding(active.handle,C.addressof(memory),len(memory),is_free,0)
        hook=C.c_size_t()
        status=lib.arena_attach(cpu._uch,C.byref(hook),address,C.byref(binding))
        if status:
            raise UcError(status)
        bindings[address]=binding
    return bindings
