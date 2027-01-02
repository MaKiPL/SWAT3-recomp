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

decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
decoder.detail = True

class State(C.Structure):
    _fields_ = [('gpr', C.c_uint32*8), ('fs_base', C.c_uint32), ('fault_eip', C.c_uint32),
                ('depth', C.c_uint32), ('cw', C.c_uint32), ('st', C.c_double*8),
                ('sw', C.c_uint32), ('arena_end', C.c_uint32), ('arena_start', C.c_uint32),
                ('top', C.c_uint32)]

blocks = {
    0x1000: 'd9e8ffd0d91d00050000c3', # fld1; call eax; fstp [0x500]; ret
    0x1100: 'd9e8dec1c3',             # fld1; faddp st(1); ret
}
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    (path/'test.ll').write_text('declare i32 @dispatch(i32, ptr, ptr)\n' + '\n'.join(
        lift(pc, {i.address:i for i in decoder.disasm(bytes.fromhex(code),pc)}, shared_state=True)
        for pc,code in blocks.items()))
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
print('Flat indirect hit bypasses fallback and shares ST(0); miss preserves the same CPUState.')
