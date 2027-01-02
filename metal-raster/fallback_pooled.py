"""Reuse initialized Unicorn engines without sharing an active CPU across calls."""
from collections import Counter
import ctypes as C
from pathlib import Path
import struct
import traceback

from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE, UC_PROT_READ, UC_PROT_EXEC, UcError
from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBX,
    UC_X86_REG_ESP, UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI,
    UC_X86_REG_EIP, UC_X86_REG_GDTR, UC_X86_REG_DS, UC_X86_REG_ES,
    UC_X86_REG_SS, UC_X86_REG_FS, UC_X86_REG_FPCW, UC_X86_REG_FPTAG,
)

from register_batch import RegisterBatch

IDS=(UC_X86_REG_EAX,UC_X86_REG_ECX,UC_X86_REG_EDX,UC_X86_REG_EBX,
     UC_X86_REG_ESP,UC_X86_REG_EBP,UC_X86_REG_ESI,UC_X86_REG_EDI)
CRT={0x62a813,0x62a8fc,0x62acf9,0x62a776}
SURFACE_BARRIERS={"DD1_2","DD1_5","DD1_7","DD1_11","DD1_22","DD1_25","DD1_32",
                  "TEX_2","VP_12","VP_20","TextOutA"}
native_targets=()
requires_x87={}
native_hits=Counter()
native_skips=Counter()
owner=None
idle=[]
subroutine_idle=[]
engine_count=0
guest_calls=0
native_library=None
shared_functions={}
shared_active=False
shared_entries=None
requires_eflags=set()
native_crt=None
fast_win32=None
native_arena=None
function_timing=None
execution_trace=None
host_trace=None


class Binding(C.Structure):
    _fields_=[
        ("guest",C.c_void_p),("state",C.POINTER(C.c_uint32)),("routine",C.c_void_p),
        ("requires_x87",C.c_uint32),("failed",C.c_uint32),("hits",C.c_uint64),
        ("skipped",C.c_uint64),
    ]


import sys
sys.path.append(str(Path(__file__).resolve().parents[1] / "menu"))
from native import PORTABLE, runtime_library

bridge=C.CDLL(str(Path(__file__).with_name(runtime_library("mixed_bridge"))))
if PORTABLE:
    from unicorn_api import bind_unicorn
    bind_unicorn(bridge)
bridge.attach_mixed.argtypes=[C.c_void_p,C.POINTER(C.c_size_t),C.c_uint64,C.POINTER(Binding)]
Subroutine=C.CFUNCTYPE(C.c_uint32,C.c_uint32,C.c_void_p,C.POINTER(C.c_uint32))
HostCall=C.CFUNCTYPE(C.c_int,C.c_uint32,C.c_void_p,C.POINTER(C.c_uint32),C.POINTER(C.c_uint32))


def probe_return_sp(address,sp,eax):
    return (sp+4-eax)&0xffffffff if address==0x62ae30 else None


class Engine:
    def __init__(self,memory,registers,imports,call,*,subroutine=False):
        global engine_count
        import d3d
        self.raster=d3d.raster
        self.imports=imports
        self.call=call
        self.memory=memory
        self.registers=registers
        self.cpu=cpu=Uc(UC_ARCH_X86,UC_MODE_32)
        memory_base=C.addressof(memory)
        cpu.mem_map_ptr(0,len(memory),7,memory_base)
        # Shared translation caches are valid only for immutable guest code.
        cpu.mem_protect(0x401000,0x25c000,UC_PROT_READ|UC_PROT_EXEC)
        self.trace_state = None
        if execution_trace and execution_trace.active:
            self.attach_trace()
        if d3d.fast and self.raster.attach(cpu._uch,memory,len(memory)):
            raise RuntimeError("Cannot install raster hook")
        cpu.mem_write(0x8000,bytes(8)+struct.pack("<HHBBBB",65535,0,1,0x93,0xcf,0)
                      +struct.pack("<HHBBBB",65535,0,0,0x93,0xcf,0))
        cpu.reg_write(UC_X86_REG_GDTR,(0,0x8000,24,0))
        for reg in (UC_X86_REG_DS,UC_X86_REG_ES,UC_X86_REG_SS):
            cpu.reg_write(reg,16)
        cpu.reg_write(UC_X86_REG_FS,8)
        cpu.reg_write(UC_X86_REG_FPCW,0x37f)
        cpu.reg_write(UC_X86_REG_FPTAG,0xffff)
        if native_crt:
            status=native_crt.attach_crt(cpu._uch,memory_base,len(memory))
            if status:
                raise UcError(status)
        self.initial=cpu.context_save()
        self.batch=RegisterBatch(cpu,IDS,registers)
        self.fast_calls=fast_win32.attach(cpu,memory,imports) if fast_win32 else {}
        for begin,end in ((0x65d000,0x65d38f),(0x38000,0x38fff),(0,0x7fff)):
            cursor=begin
            for address in sorted(self.fast_calls):
                if cursor<=address<=end:
                    if cursor<address:
                        cpu.hook_add(UC_HOOK_CODE,self.intercept,begin=cursor,end=address-1)
                    cursor=address+1
            if cursor<=end:
                cpu.hook_add(UC_HOOK_CODE,self.intercept,begin=cursor,end=end)
        self.heap_bindings=native_arena.attach(cpu,memory) if native_arena else {}
        for address in CRT-self.heap_bindings.keys():
            cpu.hook_add(UC_HOOK_CODE,self.intercept,begin=address,end=address)
        self.return_hooks=set()
        self.outer_return=None
        self.bindings={}
        for address in native_targets:
            function=getattr(native_library,f"f{address:x}")
            binding=Binding(memory_base,registers,C.cast(function,C.c_void_p),
                            requires_x87[address],0,0,0)
            hook=C.c_size_t()
            status=bridge.attach_mixed(cpu._uch,C.byref(hook),address,C.byref(binding))
            if status:
                raise UcError(status)
            self.bindings[address]=binding
        self.shared_bindings={}
        if shared_active and not subroutine:
            self.attach_shared()
        if function_timing:
            function_timing.attach(cpu)
        engine_count+=1

    def attach_shared(self):
        for address in (None,) if shared_entries is None else shared_entries:
            binding=Binding(C.addressof(self.memory),self.registers,None,2,0,0,0)
            hook=C.c_size_t()
            if address is None:
                status=bridge.attach_shared_mixed(self.cpu._uch,C.byref(hook),C.byref(binding))
            else:
                status=bridge.attach_shared_entry(self.cpu._uch,C.byref(hook),address,C.byref(binding))
            if status:
                raise UcError(status)
            self.shared_bindings[address]=binding
        self.cpu.ctl_flush_tb()

    def attach_trace(self):
        self.trace_state = execution_trace.attach(self.cpu, self.memory, self.registers[8])
        # Present is reached from a host callback that redirects EIP on return.
        # Invalidate translations so the following block includes the trace hook.
        self.cpu.ctl_flush_tb()

    def intercept(self,cpu,address,_size,_data):
        name=self.imports.get(address)
        if name is None and address not in CRT:
            raise RuntimeError(f"unhandled guest call {address:#x}")
        self.batch.read()
        if function_timing:
            function_timing.finish_epoch()
        if host_trace:
            next_pc=host_trace.call(self.call,address,name or hex(address))
        else:
            next_pc=self.call(address)
        if not next_pc:
            self.aborted=True
            cpu.emu_stop()
            return
        self.batch.write()
        cpu.reg_write(UC_X86_REG_EIP,next_pc)

    def return_guard(self,cpu,pc,_size,_data):
        if pc==self.expected_return and self.valid_sp(cpu.reg_read(UC_X86_REG_ESP)):
            cpu.emu_stop()
        elif self.outer_return and pc==self.outer_return.expected_return:
            if self.outer_return.valid_sp(cpu.reg_read(UC_X86_REG_ESP)):
                cpu.emu_stop()

    def valid_sp(self,sp):
        return sp==self.probe_sp if self.probe_sp is not None else sp>self.entry_sp

    def prepare_return(self,address,sp,eax):
        self.entry_sp=sp
        self.probe_sp=probe_return_sp(address,sp,eax)
        ret=struct.unpack_from("<I",self.memory,sp)[0]
        self.expected_return=ret
        self.watch_return(ret)
        if self.outer_return:
            outer_pc=self.outer_return.expected_return
            self.watch_return(outer_pc)
            if ret<len(self.memory)<=outer_pc:
                return outer_pc
        return ret if ret>=len(self.memory) else 0xffffffff

    def watch_return(self,address):
        if address<len(self.memory) and address not in self.return_hooks:
            self.cpu.hook_add(UC_HOOK_CODE,self.return_guard,begin=address,end=address)
            self.cpu.ctl_remove_cache(address,address+1)
            self.return_hooks.add(address)

    def execute(self,address):
        global guest_calls
        guest_calls+=1
        self.entry_address=address
        self.aborted=False
        if self.trace_state is not None:
            execution_trace.entry(address)
        for binding in self.bindings.values():
            binding.failed=0
        for binding in self.shared_bindings.values():
            binding.failed=0
        cpu=self.cpu
        cpu.context_restore(self.initial)
        self.batch.write()
        regs=self.registers
        until=self.prepare_return(address,regs[4],regs[0])
        ret=self.expected_return
        try:
            cpu.emu_start(address,until)
        except UcError as error:
            print("profile pooled_error",hex(cpu.reg_read(UC_X86_REG_EIP)),hex(address),hex(ret),error)
            raise
        finally:
            if function_timing:
                function_timing.finish_epoch()
        pc=cpu.reg_read(UC_X86_REG_EIP)
        self.batch.read()
        if any(binding.failed for binding in self.heap_bindings.values()):
            raise RuntimeError(f"Native heap call failed at {pc:#x}")
        if any(binding.failed for binding in self.shared_bindings.values()):
            raise RuntimeError(f"Trace candidate {pc:#x} stopped at {regs[9]:#x}")
        if self.aborted or any(binding.failed for binding in self.bindings.values()):
            return 0
        if pc!=ret or not self.valid_sp(regs[4]):
            raise RuntimeError(f"unexpected guest exit {pc:#x}, expected {ret:#x}")
        return ret


active=[]


@HostCall
def shared_host_call(target,memory,state,next_pc):
    if not active:
        return 0
    parent=active[-1]
    if target not in parent.imports or memory!=C.addressof(parent.memory):
        return 0
    saved=parent.registers[:]
    try:
        registers=parent.registers
        C.memmove(registers,state,32)
        registers[9]=0
        next_pc[0]=parent.call(target) or 0
        C.memmove(state,registers,32)
        state[9]=registers[9]
    except Exception:
        traceback.print_exc()
        state[9]=target
        next_pc[0]=0
    finally:
        parent.registers[:]=saved
    return 1


@Subroutine
def shared_subroutine(target,memory,state):
    if target in requires_eflags or not active or memory!=C.addressof(active[-1].memory):
        return 0
    parent=active[-1]
    saved=parent.registers[:]
    try:
        engine=subroutine_idle.pop() if subroutine_idle else Engine(
            parent.memory,parent.registers,parent.imports,parent.call,subroutine=True)
        active.append(engine)
        try:
            engine.aborted=False
            for binding in engine.bindings.values():
                binding.failed=0
            engine.cpu.context_restore(engine.initial)
            engine.outer_return=parent
            until=engine.prepare_return(target,state[33] or state[4],state[0])
            result=bridge.run_shared_subroutine(
                engine.cpu._uch,memory,len(parent.memory),target,state,
                -1 if engine.probe_sp is None else engine.probe_sp,until,parent.expected_return)
            if result==parent.expected_return and result!=engine.expected_return and not parent.valid_sp(state[4]):
                return 0
            if engine.aborted or any(binding.failed for binding in engine.bindings.values()) or any(
                binding.failed for binding in engine.heap_bindings.values()
            ):
                return 0
            return result
        finally:
            if function_timing:
                function_timing.finish_epoch()
            engine.outer_return=None
            active.pop()
            subroutine_idle.append(engine)
    except Exception:
        traceback.print_exc()
        return 0
    finally:
        parent.registers[:]=saved


def emulate(a,memory,registers,imports,call):
    global owner
    if owner is not memory:
        if active:
            raise RuntimeError("Guest memory changed in a nested emulator call")
        idle.clear()
        subroutine_idle.clear()
        owner=memory
    engine=idle.pop() if idle else Engine(memory,registers,imports,call)
    active.append(engine)
    try:
        result=engine.execute(a)
    finally:
        active.pop()
    idle.append(engine)
    return result


def report_native():
    print("profile engine_pool",engine_count,guest_calls)
    if shared_functions:
        bindings=[binding for engine in (*active,*idle) for binding in engine.shared_bindings.values()]
        print("profile trace_candidate",len(shared_functions),sum(b.hits for b in bindings),
              sum(b.skipped for b in bindings),bridge.shared_fallback_count())
        for address in shared_entries or ():
            entry_bindings=[engine.shared_bindings[address] for engine in (*active,*idle)
                            if address in engine.shared_bindings]
            print("profile LLVM point hits",hex(address),sum(b.hits for b in entry_bindings),
                  sum(b.skipped for b in entry_bindings))
    for address in native_targets:
        bindings=[engine.bindings[address] for engine in (*active,*idle,*subroutine_idle)]
        print("profile x87_native",hex(address),sum(b.hits for b in bindings),
              sum(b.skipped for b in bindings))
