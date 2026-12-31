from test_batch import *
import re
image=pe.get_memory_mapped_image()
base=pe.OPTIONAL_HEADER.ImageBase
u=Uc(UC_ARCH_X86,UC_MODE_32)
u.mem_map(0,0x800000)
u.mem_write(base,image)
buf=bytearray(0x800000)
buf[base:base+len(image)]=image
mem=(C.c_char*len(buf)).from_buffer(buf)
def compare(a,dst=None):
    f=getattr(lib,f'f{a:x}')
    f.argtypes=[C.c_void_p,C.c_void_p]
    f.restype=C.c_uint32
    regs=(C.c_uint32*31)()
    regs[29]=len(buf)
    regs[1],regs[4],regs[11]=0x1300,0x1100,0x37f
    struct.pack_into('<III',buf,0x1100,0x3000,0x1500,0x1900)
    u.mem_write(4096,bytes(buf[4096:8192]))
    for k,x in zip(ids,regs):u.reg_write(k,x)
    u.reg_write(UC_X86_REG_FPCW,0x37f)
    u.reg_write(UC_X86_REG_FPTAG,0xffff)
    u.reg_write(UC_X86_REG_FPSW,0)
    u.emu_start(a,0x3000,count=2048)
    assert u.reg_read(UC_X86_REG_EIP)==0x3000
    assert f(mem,regs)==0x3000 and regs[9]==regs[10]==0
    assert regs[11]==u.reg_read(UC_X86_REG_FPCW)==0x37f
    assert (u.reg_read(UC_X86_REG_FPSW)&0x3800)==0
    assert list(regs)[:8]==[u.reg_read(k) for k in ids],hex(a)
    assert buf[4096:8192]==u.mem_read(4096,4096),hex(a)
    if dst:assert buf[dst:dst+4]==u.mem_read(dst,4),hex(a)
for a in [0x420b30,0x469ce0,0x5ef9c0,0x615100]:
    for j in range(1024):
        for addr in [0x1300,0x1500,0x1900]:
            struct.pack_into('<3f',buf,addr,*[r.uniform(-10000,10000) for _ in range(3)])
        compare(a)
    print(hex(a),'1024 vector OK')
n=0
for line in Path('coverage.tsv').read_text().splitlines():
    if not line.endswith('compiled'):continue
    a=int(line.split()[0],16)
    code=image[a-base:a-base+23]
    if not re.fullmatch(rb'\xd9\x05....\xd8\x35....\xe8....\xa3....\xc3',code,re.S):continue
    if a+17+struct.unpack_from('<i',code,13)[0]!=0x62a7ec:continue
    dst=struct.unpack_from('<I',code,18)[0]
    compare(a,dst)
    n+=1
print(n,'PE constants through __ftol OK')
assert n>0
for a in [0x41d3b0,0x46fa70]:
    for j in range(1024):
        x=r.uniform(-1024,1024)
        y=[x,x-2,x+2,float('nan')][j%4]
        struct.pack_into('<ff',buf,0x1310,x,y)
        struct.pack_into('<f',buf,0x1504,x)
        struct.pack_into('<f',buf,0x1904,y)
        compare(a)
    print(hex(a),'1024 compare OK')
for j in range(1024):
    b=b'A'*j+b'\0'
    buf[0x1200:0x1200+len(b)]=b
    struct.pack_into('<I',buf,0x6b3634,0x1200)
    u.mem_write(0x6b3634,struct.pack('<I',0x1200))
    compare(0x5a35e0,0x73f748)
    assert struct.unpack_from('<I',buf,0x73f748)[0]==j
    b=r.randbytes(260)
    buf[0x6cc308:0x6cc40c]=b
    u.mem_write(0x6cc308,b)
    compare(0x55fd40,0x6cc408)
    assert buf[0x6cc308:0x6cc408]==u.mem_read(0x6cc308,256)==bytes(256)
print('REPNE SCASB, REP STOSD: 1024 each OK')
