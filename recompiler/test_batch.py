import ctypes as C,sys,struct,random,sqlite3
from pathlib import Path
from unicorn import Uc,UC_ARCH_X86,UC_MODE_32
from unicorn.x86_const import *
import pefile
if not __debug__:sys.exit('Disable -O')
pe=pefile.PE(sys.argv[1])
db=sqlite3.connect('recompiler.db')
lib=C.CDLL(str(Path('batch.dylib').resolve()))
u=Uc(UC_ARCH_X86,UC_MODE_32)
u.mem_map(4096,4096)
r=random.Random(9)
ids=[UC_X86_REG_EAX,UC_X86_REG_ECX,UC_X86_REG_EDX,UC_X86_REG_EBX,UC_X86_REG_ESP,UC_X86_REG_EBP,UC_X86_REG_ESI,UC_X86_REG_EDI]
cases=[0x4529b0,0x43d4c0,0x43d4f0,0x484100,0x40e340,0x40e720]
branches={0x4021f0:4,0x4641e0:28,0x473140:16,0x483c90:24,0x54bf70:36}
cases.extend([0x555bd0,0x409830,0x43acd0,0x472580,0x473dd0,0x473150,0x5bf890,0x5d70c0,0x5b8af0,0x55e890])
cases.extend([0x406db0,0x62a262,0x5f9fe0,0x5fab90])
for va in [0x5a4770,0x4711d0,0x5bf850,0x5d48c0,0x5b8b10,0x5b9120,0x562770,0x556070]+cases+list(branches):
    page=va&~4095
    if not any(start==page for start,end,perm in u.mem_regions()):
        u.mem_map(page,4096)
        u.mem_write(page,pe.get_data(page-pe.OPTIONAL_HEADER.ImageBase,4096))
for va in cases+list(branches):
    f=getattr(lib,f'f{va:x}')
    f.argtypes=[C.c_void_p,C.c_void_p]
    f.restype=C.c_uint32
    for i in range(1024):
        buf=bytearray(4096)+bytearray(r.randbytes(4096))
        if va in branches:
            struct.pack_into('<I',buf,0x1300+branches[va],0x1700 if i%2 else 0)
        arg=r.getrandbits(32) if va==0x4529b0 else 0x1500
        struct.pack_into('<III',buf,0x1100,0x3000,arg,0x1900)
        def word(a,v):struct.pack_into('<I',buf,a,v)
        if va==0x555bd0:word(0x1104,[0,1,2,0xffffffff,0x80000000,r.getrandbits(32)][i%6])
        if va==0x43acd0:word(0x110c,0x1800)
        if va==0x5bf890:word(0x13f0,[0x186a4,0x186dd,i][i%3])
        if va==0x5d70c0:
            word(0x1314,0x1600)
            struct.pack_into('<H',buf,0x131a,i%9)
        if va==0x5b8af0:
            word(0x1104,r.getrandbits(32))
            word(0x1108,r.getrandbits(32))
        if va==0x55e890:
            word(0x1104,2)
            word(0x1108,0 if i%7==0 else 0x1900)
            word(0x13f0,0x1400)
            word(0x1408,0x1500)
            word(0x1560,0x1600)
            word(0x1710,0x1800)
            word(0x1714,i%16)
            if i%3:word(0x1800+(i%8)*4,0x1900)
        if va==0x406db0:
            word(0x1300,0x1400)
            word(0x1418,0x5a4770)
        if va==0x62a262:
            if not i:
                u.mem_map(0x4000,4096)
                u.mem_write(0x4008,struct.pack('<HHBBBB',65535,0x1800,0,0x93,0xcf,0))
                u.reg_write(UC_X86_REG_GDTR,(0,0x4000,4095,0))
                u.reg_write(UC_X86_REG_FS,8)
            word(0x1800,0x1400)
            word(0x1404,0x62a1d8 if i%3 else 0)
            word(0x140c,0x1500)
            word(0x1408,i)
            word(0x150c,i if i%2 else 1)
        regs=(C.c_uint32*31)(*[r.getrandbits(32) for _ in ids])
        regs[29]=8192; regs[8]=0x1800; regs[11]=0x37f
        regs[1],regs[4]=0x1300,0x1100
        u.mem_write(4096,bytes(buf[4096:]))
        for k,x in zip(ids,regs):u.reg_write(k,x)
        u.emu_start(va,0x3000,count=512)
        assert u.reg_read(UC_X86_REG_EIP)==0x3000
        pc=f((C.c_char*8192).from_buffer(buf),regs)
        assert pc==u.reg_read(UC_X86_REG_EIP)==0x3000
        assert regs[9]==0 and list(regs)[:8]==[u.reg_read(k) for k in ids] and buf[4096:]==u.mem_read(4096,4096),(va,i)
    print(hex(va),'1024 OK')
buf=bytearray(8192)
struct.pack_into('<I',buf,0x1300,0x1400)
struct.pack_into('<I',buf,0x1418,0xdeadbeef)
regs=(C.c_uint32*31)()
regs[1],regs[4]=0x1300,0x1100
f=lib.f406db0
f.argtypes=[C.c_void_p,C.c_void_p]
f.restype=C.c_uint32
assert f((C.c_char*8192).from_buffer(buf),regs)==0 and regs[9]==0xdeadbeef and regs[4]==0x10fc
print('unresolved target OK')
