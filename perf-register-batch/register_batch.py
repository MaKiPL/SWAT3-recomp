"""Reuse register ID and value-pointer arrays for 32-bit Unicorn registers."""
import ctypes as C

from unicorn import UcError
from unicorn.unicorn_py3.unicorn import uclib


class RegisterBatch:
    def __init__(self, cpu, register_ids, values):
        count = len(register_ids)
        if count > len(values) or type(values)._type_ is not C.c_uint32:
            raise ValueError("Expected a writable uint32 array")
        self.cpu = cpu
        self.values = values
        self.count = count
        self.ids = (C.c_int * count)(*register_ids)
        base = C.addressof(values)
        self.pointers = (C.c_void_p * count)(
            *(base + i * C.sizeof(C.c_uint32) for i in range(count))
        )

    def read(self):
        status = uclib.uc_reg_read_batch(
            self.cpu._uch, self.ids, self.pointers, self.count
        )
        if status:
            raise UcError(status)

    def write(self):
        status = uclib.uc_reg_write_batch(
            self.cpu._uch, self.ids, self.pointers, self.count
        )
        if status:
            raise UcError(status)
