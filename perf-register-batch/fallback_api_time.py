from collections import Counter
from time import perf_counter_ns
api_ns = Counter()
api_calls = Counter()
sum_ns = [0]

from register_batch import RegisterBatch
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
    registers = RegisterBatch(u, ids, R)
    sync, restore = registers.read, registers.write
    restore()
    ret=struct.unpack_from('<I',M,R[4])[0]

    entry_sp = R[4]
    # The CRT stack-probe helper returns with its allocation below the caller SP.
    probe_sp = (entry_sp + 4 - R[0]) & 0xFFFFFFFF if a == 0x62ae30 else None

    def returned(sp):
        return sp == probe_sp if probe_sp is not None else sp > entry_sp

    def finish(cpu, pc, _size, _data):
        if returned(cpu.reg_read(UC_X86_REG_ESP)):
            cpu.emu_stop()
    until = ret
    if ret < len(M):
        u.hook_add(UC_HOOK_CODE, finish, begin=ret, end=ret)
        until = 0xffffffff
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
    aborted = False

    def stop(cpu, pc, _size, _data):
        nonlocal aborted
        if pc not in imports and pc not in (0x62a813,0x62a8fc,0x62acf9,0x62a776):
            raise RuntimeError(f'unhandled guest call {pc:#x}')
        sync()
        from screen import mission_frames
        measure = 5 <= mission_frames < 150
        if measure:
            start = perf_counter_ns()
            prior_nested = sum_ns[0]
        next_pc = call(pc)
        if measure:
            elapsed = perf_counter_ns() - start
            key = imports.get(pc, hex(pc))
            api_ns[key] += elapsed - (sum_ns[0] - prior_nested)
            api_calls[key] += 1
            sum_ns[0] += elapsed - (sum_ns[0] - prior_nested)
        if not next_pc:
            aborted = True
            cpu.emu_stop()
            return
        restore()
        cpu.reg_write(UC_X86_REG_EIP, next_pc)
    u.hook_add(UC_HOOK_CODE,stop,begin=0x65d000,end=0x65d38f)
    u.hook_add(UC_HOOK_CODE,stop,begin=0x38000,end=0x38fff)
    for x in (0x62a813,0x62a8fc,0x62acf9,0x62a776):
        u.hook_add(UC_HOOK_CODE,stop,begin=x,end=x)
    u.hook_add(UC_HOOK_CODE,stop,begin=0,end=0x7fff)
    try:
        u.emu_start(a, until, count=0)
    except Exception as error:
        print('execution fault', hex(u.reg_read(UC_X86_REG_EIP)), str(error))
        raise
    a = u.reg_read(UC_X86_REG_EIP)
    sync()
    if aborted:
        return 0
    if a == ret and returned(R[4]):
        return ret
    raise RuntimeError(f'unexpected guest exit {a:#x}')
