import ctypes as C,struct,random
from pathlib import Path
assert __debug__
lib=C.CDLL(str(Path('batch.dylib').resolve()))
buf=bytearray(0x800000)
mem=(C.c_char*len(buf)).from_buffer(buf)
def read(p):return struct.unpack_from('<I',buf,p)[0]
def run(a,arg,stop=False):
    f=getattr(lib,'f%x'%a)
    f.argtypes=[C.c_void_p,C.c_void_p]
    f.restype=C.c_uint32
    regs=(C.c_uint32*31)()
    regs[1],regs[4],regs[11],regs[29],regs[30]=0x1300,0x1100,0x37f,len(buf),0x780000
    struct.pack_into('<II',buf,0x1100,0x3000,arg)
    pc=f(mem,regs)
    if stop:assert pc==0 and regs[9]==a
    else:assert pc==0x3000 and regs[9]==0 and regs[4]==0x1104+(4 if a==0x460fa0 else 0)
    return regs[0]
r=random.Random(23)
for n in list(range(256))+[r.randrange(4096) for _ in range(768)]:
    s=bytes(r.randrange(1,256) for _ in range(n))+b'\0'
    buf[0x2000:0x2000+len(s)]=s
    run(0x460fa0,0x2000)
    dst=read(0x1300)
    assert read(0x6ca808)==(n+1 if n else 0)
    if n:
        assert dst>=0x780000 and buf[dst:dst+len(s)]==s
        run(0x460fa0,dst)
        assert read(0x1300)==dst
    else:assert dst==0
run(0x460fa0,0)
assert read(0x6ca808)==0 and read(0x1300)==0
print('1024 string replacements, self-assignment, clear OK')
alloc,free=0x62a8fc,0x62a813
blocks={}
for i in range(4096):
    if blocks and r.random()<0.5:
        p=r.choice(list(blocks))
        b=blocks.pop(p)
        assert buf[p:p+len(b)]==b
        run(free,p)
    else:
        n=r.randrange(1,2048)
        p=run(alloc,n)
        assert 0x780010<=p<len(buf)-n+1 and p%16==0
        assert all(p+n<=q or q+len(b)<=p for q,b in blocks.items())
        blocks[p]=r.randbytes(n)
        buf[p:p+n]=blocks[p]
for p,b in blocks.items():
    assert buf[p:p+len(b)]==b
    run(free,p)
assert read(0x780000)==0x80000
p=run(alloc,0x80000-16)
assert p and not run(alloc,1)
run(free,p)
run(free,p,True)
run(free,0)
run(0x62acf9,1,True)
print('4096 heap operations, merge, exhaustion, double-free detection, exit request OK')
