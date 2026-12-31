from unicorn import Uc,UC_ARCH_X86,UC_MODE_32,UC_HOOK_CODE
from unicorn.x86_const import *
import struct,ctypes
ids=[UC_X86_REG_EAX,UC_X86_REG_ECX,UC_X86_REG_EDX,UC_X86_REG_EBX,UC_X86_REG_ESP,UC_X86_REG_EBP,UC_X86_REG_ESI,UC_X86_REG_EDI]
def emulate(a,M,R,imports,call):
    u=Uc(UC_ARCH_X86,UC_MODE_32)
    import d3d
    if d3d.fast:
        if d3d.raster.attach(u._uch,M,len(M)):raise RuntimeError('raster hook')
    u.mem_map_ptr(0,len(M),7,ctypes.addressof(M))
    u.mem_write(0x8000,bytes(8)+struct.pack('<HHBBBB',65535,0,1,0x93,0xcf,0)+struct.pack('<HHBBBB',65535,0,0,0x93,0xcf,0))
    u.reg_write(UC_X86_REG_GDTR,(0,0x8000,24,0))
    for k in (UC_X86_REG_DS,UC_X86_REG_ES,UC_X86_REG_SS):u.reg_write(k,16)
    u.reg_write(UC_X86_REG_FS,8)
    u.reg_write(UC_X86_REG_FPCW,0x37f)
    def sync():
        for i,k in enumerate(ids):R[i]=u.reg_read(k)
    def restore():
        for k,v in zip(ids,R):u.reg_write(k,v)
    restore()
    ret=struct.unpack_from('<I',M,R[4])[0]
    def error_trace(cpu,pc,n,data):
        base=cpu.reg_read(UC_X86_REG_ESP)
        print("callers",[hex(x) for x in struct.unpack_from("<512I",M,base) if 0x401000<=x<0x650000][:22])
    u.hook_add(UC_HOOK_CODE,error_trace,begin=0x556e70,end=0x556e70)
    def scene(cpu,pc,n,data):
        bp=cpu.reg_read(UC_X86_REG_EBP);i=cpu.reg_read(UC_X86_REG_EDI)
        get=lambda p:struct.unpack_from("<I",M,p)[0]
        obj=get(get(bp+52)+4*i)
        if not i or pc==0x57de36:print("scene object",i,get(bp+56),hex(get(get(obj)+68)),hex(get(bp+192)))
    for point in (0x57de20,0x57de36):u.hook_add(UC_HOOK_CODE,scene,begin=point,end=point)
    def mark(cpu,pc,n,data):print("TRACE",hex(pc),hex(struct.unpack_from("<I",M,cpu.reg_read(UC_X86_REG_ESP))[0]))
    if "--trace" in __import__("sys").argv:
        for loc in (0x4278f0,0x62ae5f,0x62bc9b,0x556e70,0x639509,0x4274fd,0x42752a,0x62ab6a,0x62bc6a):u.hook_add(UC_HOOK_CODE,mark,begin=loc,end=loc)
    def stop(cpu,pc,n,data):cpu.emu_stop()
    u.hook_add(UC_HOOK_CODE,stop,begin=0x65d000,end=0x65d38f)
    u.hook_add(UC_HOOK_CODE,stop,begin=0x38000,end=0x38fff)
    for x in (0x62a813,0x62a8fc,0x62acf9,0x62a776):
        u.hook_add(UC_HOOK_CODE,stop,begin=x,end=x)
    u.hook_add(UC_HOOK_CODE,stop,begin=0,end=0x7fff)
    while True:
        try:u.emu_start(a,ret,count=0)
        except Exception as e:
            print('execution fault',hex(u.reg_read(UC_X86_REG_EIP)),str(e));raise
        a=u.reg_read(UC_X86_REG_EIP)
        sync()
        if a==ret:return ret
        if a not in imports and a not in (0x62a813,0x62a8fc,0x62acf9,0x62a776):print('limit',hex(a));raise RuntimeError('instruction limit')
        a=call(a)
        if not a:return 0
        restore()
