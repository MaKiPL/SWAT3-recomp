import ctypes as C
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import capstone

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root / 'perf-register-batch' / 'llvm-fp'))
from lift import lift
from trace_lift import Graph, reads_entry_flags

decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
decoder.detail = True

for assembly, expected in (("9bd93c247400c3", True), ("85c07400c3", False)):
    instructions = {i.address:i for i in decoder.disasm(bytes.fromhex(assembly),0x1000)}
    assert reads_entry_flags(0x1000,instructions,{}) == expected

graph=Graph.__new__(Graph)
graph.base,graph.lo,graph.hi=0x1000,0x1000,0x2000
graph.readonly=[(0x1000,0x2000)]
graph.image=bytearray(0x1000)
graph.image[0x100:0x102]=bytes((0,2))
struct.pack_into('<III',graph.image,0x200,0x1300,0x1310,0x1320)
for remap in ('0fb68800110000','31c98a8800110000'):
    # cmp eax,1; ja default; byte selector indexed by EAX; jmp [ECX*4+0x1200]
    instructions=list(decoder.disasm(bytes.fromhex('83f8017710'+remap+'ff248d00120000'),0x1000))
    by_end={i.address+i.size:i for i in instructions}
    assert graph.switch(instructions[-1],by_end)=={0x1300,0x1320}

class State(C.Structure):
    _fields_ = [('gpr', C.c_uint32*8), ('fs_base', C.c_uint32), ('fault_eip', C.c_uint32),
                ('depth', C.c_uint32), ('cw', C.c_uint32), ('st', C.c_double*8),
                ('sw', C.c_uint32), ('arena_end', C.c_uint32), ('arena_start', C.c_uint32),
                ('top', C.c_uint32), ('eflags', C.c_uint32), ('return_slot', C.c_uint32)]

blocks = {
    0x1000: 'd9e8ffd0d91d00050000c3', # fld1; call eax; fstp [0x500]; ret
    0x1100: 'd9e8dec1c3',             # fld1; faddp st(1); ret
}
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    declaration='declare i32 @dispatch(i32, ptr, ptr)\ndeclare i32 @dispatch_continuation(i32, ptr, ptr, i32)\n'
    switch={i.address:i for i in decoder.disasm(bytes.fromhex('53ffe0'),0x1200)}
    (path/'test.ll').write_text(declaration + '\n'.join(
        lift(pc, {i.address:i for i in decoder.disasm(bytes.fromhex(code),pc)}, shared_state=True)
        for pc,code in blocks.items()) + '\n' +
        lift(0x1200,switch,jump_targets={0x1201:()},shared_state=True,full_flags=True))
    (path/'index.c').write_text('''
#include "cpu_state.h"
extern uint32_t f1100(void *, CPUState *);
const uint32_t swat_text_base = 0x1000, swat_text_size = 0x101;
GuestFunction const swat_guest_functions[0x101] = { [0x100] = f1100 };
''')
    libpath = path/'test.dylib'
    subprocess.run(['clang','-dynamiclib','-O2','-Wno-override-module','-I',str(root/'recompiler'),
                    str(path/'test.ll'),str(path/'index.c'),str(root/'recompiler/flat_dispatch.c'),
                    '-o',str(libpath)],check=True)
    lib=C.CDLL(str(libpath))
    lib.f1000.argtypes=[C.c_void_p,C.POINTER(State)]
    lib.f1000.restype=C.c_uint32
    lib.lookup_guest_function.argtypes=[C.c_uint32]
    lib.lookup_guest_function.restype=C.c_void_p
    assert lib.lookup_guest_function(0x1100)
    assert not lib.lookup_guest_function(0x10ff)
    assert not lib.lookup_guest_function(0xffffffff)
    fallback_type=C.CFUNCTYPE(C.c_uint32,C.c_uint32,C.c_void_p,C.POINTER(State))
    misses=[]
    @fallback_type
    def fallback(target, memory, state_ptr):
        state=state_ptr.contents
        misses.append((target,state.depth,state.top,state.st[0]))
        stack=state.gpr[4]
        if target==0x1300:
            assert stack==0x6fc and state.return_slot==0x700
            state.gpr[4]=state.return_slot+4
            return C.c_uint32.from_address(memory+state.return_slot).value
        state.st[0] += 3
        state.gpr[4] += 4
        return C.c_uint32.from_address(memory+stack).value
    lib.bind_guest_fallback.argtypes=[fallback_type]
    lib.bind_guest_fallback(fallback)
    for target, expected in ((0x1100,2.),(0x1200,4.)):
        memory=bytearray(4096)
        struct.pack_into('<I',memory,0x700,0x800)
        state=State()
        state.gpr[0],state.gpr[4],state.cw=target,0x700,0x37f
        state.top=3
        assert lib.f1000((C.c_char*len(memory)).from_buffer(memory), C.byref(state))==0x800
        assert struct.unpack_from('<f',memory,0x500)[0]==expected
        assert (state.depth,state.top)==(0,3)
    assert misses==[(0x1200,1,2,1.)]
    lib.f1200.argtypes=lib.f1000.argtypes
    lib.f1200.restype=C.c_uint32
    state.gpr[0],state.gpr[4]=0x1300,0x700
    assert lib.f1200((C.c_char*len(memory)).from_buffer(memory), C.byref(state))==0x800
    assert state.gpr[4]==0x704 and state.return_slot==0
    assert misses[-1][0]==0x1300
print('Flat indirect hit and call miss preserve shared state; switch continuation uses the original return slot.')
