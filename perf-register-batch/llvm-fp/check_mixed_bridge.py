"""Verify C bridge return, x87 stack gate and shared state preservation."""
import ctypes as C
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from capstone import Cs,CS_ARCH_X86,CS_MODE_32
from unicorn import Uc,UC_ARCH_X86,UC_MODE_32
from unicorn.x86_const import UC_X86_REG_FPCW,UC_X86_REG_FPTAG,UC_X86_REG_ESP
from lift import lift

class Mixed(C.Structure):
    _fields_=[
        ("guest",C.c_void_p),("state",C.POINTER(C.c_uint32)),("routine",C.c_void_p),
        ("requires_x87",C.c_uint32),("failed",C.c_uint32),
        ("hits",C.c_uint64),("skipped",C.c_uint64)]

entry,src,dst,stack,stop=0x1000,0x5000,0x5100,0x8000,0x9000
guest=(C.c_char*0x10000)()
state=(C.c_uint32*31)()
state[10:29]=range(19)
saved=tuple(state[10:29])
cpu=Uc(UC_ARCH_X86,UC_MODE_32)
cpu.mem_map_ptr(0,len(guest),7,C.addressof(guest))
program=(b"\xd9\x05"+struct.pack("<I",src)+b"\xd9\x05"+struct.pack("<I",src+4)+
         bytes.fromhex("dec1")+b"\xd9\x1d"+struct.pack("<I",dst)+b"\xc3")
cpu.mem_write(entry,program)
cpu.mem_write(0x2000,bytes.fromhex("d9e8"))
cpu.reg_write(UC_X86_REG_FPCW,0x37f)
cpu.reg_write(UC_X86_REG_FPTAG,0xffff)
disassembler=Cs(CS_ARCH_X86,CS_MODE_32)
disassembler.detail=True

def invoke(left,right):
    cpu.mem_write(src,struct.pack("<ff",left,right))
    cpu.mem_write(stack,struct.pack("<I",stop))
    cpu.reg_write(UC_X86_REG_ESP,stack)
    cpu.emu_start(entry,stop)
    assert cpu.reg_read(UC_X86_REG_ESP)==stack+4
    return bytes(cpu.mem_read(dst,4))

operands=[(1,2),(-3,4),(1.5,-4),(0.5,0.25)]
expected=[invoke(*values) for values in operands]
with TemporaryDirectory() as directory:
    path=Path(directory)/"bridge.ll"
    path.write_text(lift(entry,{i.address:i for i in disassembler.disasm(program,entry)}))
    library=path.with_suffix(".dylib")
    subprocess.run(["clang","-O2","-dynamiclib","-Wno-override-module",str(path),"-o",str(library)],check=True)
    lib=C.CDLL(str(library))
    bridge=C.CDLL(str(Path(__file__).resolve().parents[2] / "metal-raster" / "mixed_bridge.dylib"))
    bridge.attach_mixed.argtypes=[C.c_void_p,C.POINTER(C.c_size_t),C.c_uint64,C.POINTER(Mixed)]
    binding=Mixed(C.addressof(guest),state,C.cast(lib.f1000,C.c_void_p),1,0,0,0)
    hook=C.c_size_t()
    assert bridge.attach_mixed(cpu._uch,C.byref(hook),entry,C.byref(binding))==0
    cpu.ctl_flush_tb()
    assert [invoke(*values) for values in operands]==expected
    assert binding.hits==len(operands) and not binding.failed
    assert tuple(state[10:29])==saved

    cpu.emu_start(0x2000,0x2002)
    assert cpu.reg_read(UC_X86_REG_FPTAG)!=0xffff
    assert invoke(*operands[0])==expected[0]
    assert binding.skipped==1 and not binding.failed

print("Four matching ARM64 returns, preserved x87 state, and verified rejection of a busy stack")
