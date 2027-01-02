"""Regression checks for signed flags, x87 adjacency, and wide multiplication."""
from ctypes import CDLL, POINTER, c_uint32, c_void_p, create_string_buffer
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from lift import lift

disassembler=Cs(CS_ARCH_X86,CS_MODE_32)
disassembler.detail=True
tail=bytes.fromhex("06b801000000c331c0c3")
cases={
    0x1000:bytes.fromhex("487c")+tail,          # dec eax; jl
    0x1100:bytes.fromhex("407c")+tail,          # inc eax; jl
    0x1200:bytes.fromhex("83f801d9eeddd875")+tail, # cmp eax,1; fldz; fstp st(0); jne
    0x1300:bytes.fromhex("f7e1c3"),            # mul ecx; ret
    0x1400:bytes.fromhex("4879")+tail,          # dec eax; jns
    0x1500:bytes.fromhex("83f801770b740331c0c3b801000000c3b802000000c3"), # cmp; ja; je
    0x1600:bytes.fromhex("e3")+tail,          # jecxz
    0x1700:bytes.fromhex("67e3")+tail,        # jcxz
}

with TemporaryDirectory() as directory:
    path=Path(directory)/"check.ll"
    path.write_text("\n".join(lift(pc,{i.address:i for i in disassembler.disasm(code,pc)})
                              for pc,code in cases.items()))
    binary=path.with_suffix(".dylib")
    subprocess.run(["clang","-Wno-override-module","-O2","-dynamiclib",str(path),"-o",str(binary)],check=True)
    lib=CDLL(str(binary))
    memory=create_string_buffer(0x2000)
    struct.pack_into("<I",memory,0x1000,0x900)
    for address in cases:
        function=getattr(lib,f"f{address:x}")
        function.argtypes=[c_void_p,POINTER(c_uint32)]
        function.restype=c_uint32
        for value in (0x80000000,-2,-1,0,1,2,0x7fffffff,0xffffffff):
            registers=(c_uint32*31)()
            registers[0],registers[1],registers[4]=value&0xffffffff,0xfedcba98,0x1000
            if address in (0x1600,0x1700):
                registers[1]=value&0xffffffff
            assert function(memory,registers)==0x900
            bits=value&0xffffffff
            signed=bits if bits<0x80000000 else bits-0x100000000
            if address==0x1000:
                assert registers[0]==int(signed>=1)
            elif address==0x1100:
                assert registers[0]==int(signed>=-1)
            elif address==0x1200:
                assert registers[0]==int(bits==1) and registers[10]==0
            elif address==0x1400:
                assert registers[0]==int(bool(((bits-1)&0xffffffff) & 0x80000000))
            elif address==0x1500:
                assert registers[0]==min(bits,2)
            elif address in (0x1600,0x1700):
                mask=0xffffffff if address==0x1600 else 0xffff
                assert registers[0]==bool(bits&mask) and registers[1]==bits
            else:
                product=bits*0xfedcba98
                assert registers[0]==product&0xffffffff and registers[2]==product>>32

print(f"{len(cases)*8} matching wide multiplication and condition flag checks")

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EFLAGS, UC_X86_REG_ESP

forms={
    0x1800:bytes.fromhex("11c8c3"),       # adc eax, ecx
    0x1810:bytes.fromhex("19c8c3"),       # sbb eax, ecx
    0x1820:bytes.fromhex("6611c8c3"),     # adc ax, cx
    0x1830:bytes.fromhex("18c8c3"),       # sbb al, cl
    0x1840:bytes.fromhex("39c819c0c3"),   # cmp eax, ecx; sbb eax, eax
    0x1850:bytes.fromhex("d1d8c3"),       # rcr eax, 1
    0x1860:bytes.fromhex("d1d0c3"),       # rcl eax, 1
    0x1870:bytes.fromhex("66d1d8c3"),     # rcr ax, 1
    0x1880:bytes.fromhex("d0d8c3"),       # rcr al, 1
    0x1890:bytes.fromhex("d1c0c3"),       # rol eax, 1
    0x18a0:bytes.fromhex("d0c8c3"),       # ror al, 1
}
cpu=Uc(UC_ARCH_X86,UC_MODE_32)
cpu.mem_map(0,0x4000)
cpu.mem_write(0x2000,struct.pack("<I",0x900))
with TemporaryDirectory() as directory:
    path=Path(directory)/"flags.ll"
    path.write_text("declare i8 @llvm.ctpop.i8(i8)\n"+"\n".join(
        lift(pc,{i.address:i for i in disassembler.disasm(code,pc)},full_flags=True)
        for pc,code in forms.items()))
    binary=path.with_suffix(".dylib")
    subprocess.run(["clang","-Wno-override-module","-O2","-dynamiclib",str(path),"-o",str(binary)],check=True)
    lib=CDLL(str(binary))
    memory=create_string_buffer(0x4000)
    struct.pack_into("<I",memory,0x2000,0x900)
    values=(0,1,0x7f,0x80,0xff,0x7fff,0x8000,0x7fffffff,0x80000000,0xffffffff)
    for pc,code in forms.items():
        cpu.mem_write(pc,code)
        function=getattr(lib,f"f{pc:x}")
        function.argtypes=[c_void_p,POINTER(c_uint32)]
        function.restype=c_uint32
        for left in values:
            for right in values:
                for carry in (0,1):
                    for register,value in ((UC_X86_REG_EAX,left),(UC_X86_REG_ECX,right),
                                           (UC_X86_REG_ESP,0x2000),(UC_X86_REG_EFLAGS,2|carry)):
                        cpu.reg_write(register,value)
                    cpu.emu_start(pc,0x900)
                    words=(c_uint32*34)()
                    words[0],words[1],words[4],words[32]=left,right,0x2000,2|carry
                    assert function(memory,words)==0x900
                    assert words[0]==cpu.reg_read(UC_X86_REG_EAX)
                    assert (words[32]^cpu.reg_read(UC_X86_REG_EFLAGS))&0x8d5==0
print("2,200 matching ADC/SBB and rotate register and EFLAGS results")
