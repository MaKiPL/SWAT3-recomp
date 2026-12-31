from ctypes import c_uint32
from timeit import repeat

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX,
    UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI,
)

from register_batch import RegisterBatch

cpu = Uc(UC_ARCH_X86, UC_MODE_32)
ids = (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX,
    UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI,
)
expected = tuple(0x87654321 + i for i in range(len(ids)))
values = (c_uint32 * len(ids))(*expected)
batch = RegisterBatch(cpu, ids, values)
batch.write()
assert tuple(cpu.reg_read(reg) for reg in ids) == expected
values[:] = [0] * len(ids)
batch.read()
assert tuple(values) == expected


def individual():
    for i, reg in enumerate(ids):
        values[i] = cpu.reg_read(reg)
    for reg, value in zip(ids, values):
        cpu.reg_write(reg, value)


def batched():
    batch.read()
    batch.write()


for case in (individual, batched):
    print(case.__name__, "%.2f µs" % (min(repeat(case, number=20000, repeat=3)) * 50))
