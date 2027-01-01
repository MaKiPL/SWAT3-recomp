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
            assert function(memory,registers)==0x900
            bits=value&0xffffffff
            signed=bits if bits<0x80000000 else bits-0x100000000
            if address==0x1000:
                assert registers[0]==int(signed>=1)
            elif address==0x1100:
                assert registers[0]==int(signed>=-1)
            elif address==0x1200:
                assert registers[0]==int(bits==1) and registers[10]==0
            else:
                product=bits*0xfedcba98
                assert registers[0]==product&0xffffffff and registers[2]==product>>32

print("32 matching wide multiplication and condition flag checks")
