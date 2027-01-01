"""Regression for a guest return to a previously translated block."""
import ctypes as C
import struct
import sys
import types

import fallback_pooled as pooled

sys.modules["d3d"]=types.SimpleNamespace(fast=False,raster=None)
memory=(C.c_byte*0x700000)()
base=C.addressof(memory)
registers=(C.c_uint32*31)()
sp=0x300000
entry=0x401000
return_pc=0x401100
C.memmove(base+entry,b"\xb8\x05\x00\x00\x00\xc3",6)  # mov eax,5; ret
C.memmove(base+return_pc,b"\x40\xc3",2)                  # inc eax; ret

def unexpected_call(address):
    raise AssertionError(hex(address))

def invoke(pc,ret,outer_ret=None):
    registers[0],registers[4]=0,sp
    addresses=(ret,) if outer_ret is None else (ret,outer_ret)
    payload=struct.pack("<"+"I"*len(addresses),*addresses)
    C.memmove(base+sp,payload,len(payload))
    assert pooled.emulate(pc,memory,registers,{},unexpected_call)==ret
    return registers[0],registers[4]

assert invoke(return_pc,0xdead0000)==(1,sp+4)
assert invoke(entry,return_pc,0xdead0000)==(5,sp+4)
assert invoke(entry,return_pc,0xdead0000)==(5,sp+4)
assert pooled.engine_count==1 and pooled.guest_calls==3
print("Three matching returns in one Unicorn instance")
