"""Test nested identical return PCs and the stack-allocation ABI."""
import ctypes as C
import struct
import sys
import types

import fallback_batch
import fallback_stack

sys.modules["d3d"] = types.SimpleNamespace(fast=False)
memory = (C.c_byte * 0x700000)()
initial_sp = 0x300000
entry = 0x401000
return_pc = 0x401100


def put(address, data):
    C.memmove(C.addressof(memory) + address, data, len(data))


def invoke(emulate, start, return_address, eax=0):
    registers = (C.c_uint32 * 31)()
    registers[0], registers[4] = eax, initial_sp
    put(initial_sp, struct.pack("<I", return_address))

    def unexpected_call(pc):
        raise AssertionError(f"Unexpected call to {pc:#x}")

    result = emulate(start, memory, registers, {}, unexpected_call)
    assert result == return_address
    return registers[0], registers[4]


# "push return_pc; ret" causes the same PC to appear at a deeper stack level.
put(entry, b"\x68" + struct.pack("<I", return_pc) + b"\xc3")
put(return_pc, b"\x40\xc3")  # inc eax; ret
assert invoke(fallback_batch.emulate, entry, return_pc) == (0, initial_sp)
assert invoke(fallback_stack.emulate, entry, return_pc) == (1, initial_sp + 4)

# Synthetic stack probe with the CRT helper's return convention.
probe = 0x62AE30
put(probe, b"\x5a\x29\xc4\x52\xc3")  # pop edx; sub esp,eax; push edx; ret
assert invoke(fallback_stack.emulate, probe, return_pc, 0x80) == (0x80, initial_sp + 4 - 0x80)

put(entry, b"\xc3")
assert invoke(fallback_stack.emulate, entry, 0xDEAD0000) == (0, initial_sp + 4)
print("Głębokość stosu, procedura alokacji i niemapowany wartownik: zgodne")
