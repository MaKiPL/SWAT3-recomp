"""Opt-in native instruction trace for the Mission N benchmark."""
import ctypes as C
import os
from pathlib import Path
import tempfile

from unicorn import UcError


class TraceCPU(C.Structure):
    _fields_ = [("memory", C.c_void_p), ("size", C.c_uint32),
                ("fs_base", C.c_uint32)]


class ExecutionTrace:
    def __init__(self, path):
        self.path = Path(path).resolve()
        if self.path.exists():
            raise FileExistsError(self.path)
        library = os.environ.get("SWAT_TRACE_LIBRARY")
        self.lib = C.CDLL(library or str(Path(__file__).with_name("execution_trace.dylib")))
        self.lib.attach_execution_trace.argtypes = [C.c_void_p, C.POINTER(C.c_size_t), C.POINTER(TraceCPU)]
        self.lib.save_execution_trace.argtypes = [C.c_char_p]
        self.lib.start_execution_trace.argtypes = []
        self.lib.start_execution_trace.restype = None
        self.lib.trace_execution_entry.argtypes = [C.c_uint32]
        self.lib.trace_execution_entry.restype = None
        self.active = False

    def start(self):
        self.lib.start_execution_trace()
        self.active = True

    def entry(self, address):
        self.lib.trace_execution_entry(address)

    def attach(self, cpu, memory, fs_base):
        state = TraceCPU(C.addressof(memory), len(memory), fs_base)
        hook = C.c_size_t()
        status = self.lib.attach_execution_trace(cpu._uch, C.byref(hook), C.byref(state))
        if status:
            raise UcError(status)
        return state

    def save(self):
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            temporary = Path(file.name)
        try:
            if self.lib.save_execution_trace(os.fsencode(temporary)):
                raise RuntimeError("Could not save complete execution trace")
            os.link(temporary, self.path)
        finally:
            temporary.unlink()
