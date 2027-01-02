import ctypes as C
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import unicorn
from unicorn.x86_const import UC_X86_REG_ESP

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'recompiler'))
from execution_trace import ExecutionTrace

unicorn_dir=Path(unicorn.__file__).parent
with tempfile.TemporaryDirectory() as temp:
    path=Path(temp)
    library=path/'trace.dylib'
    subprocess.run(['clang','-O3','-Wall','-Wextra','-dynamiclib',
                    str(root/'recompiler/execution_trace.c'), '-I'+str(unicorn_dir/'include'),
                    '-L'+str(unicorn_dir/'lib'),'-Wl,-rpath,'+str(unicorn_dir/'lib'),
                    '-lunicorn.2','-o',str(library)],check=True)
    os.environ['SWAT_TRACE_LIBRARY']=str(library)
    trace=ExecutionTrace(path/'trace.tsv')
    guest=(C.c_char*0x4000)()
    code=bytes.fromhex('b800110000ffd0b901000000ff248d00130000')
    C.memmove(C.addressof(guest)+0x1000,code,len(code))
    guest[0x1100]=b'\xc3'
    guest[0x1200]=b'\x90'
    struct.pack_into('<I',guest,0x1304,0x1200)
    cpu=unicorn.Uc(unicorn.UC_ARCH_X86,unicorn.UC_MODE_32)
    cpu.mem_map_ptr(0,len(guest),7,C.addressof(guest))
    cpu.reg_write(UC_X86_REG_ESP,0x2000)
    state=trace.attach(cpu,guest,0)
    trace.start()
    trace.entry(0x1000)
    cpu.emu_start(0x1000,0x1201)
    trace.save()
    assert set(trace.path.read_text().splitlines())=={
        'SWAT3-EIP-TRACE 1','unresolved 0',
        'eip 00001000','eip 00001005','eip 00001007','eip 0000100c','eip 00001100','eip 00001200',
        'entry 00000000 00001000','call 00001005 00001100','jump 0000100c 00001200',
    }
print('Instruction, register-indirect call, indexed jump, and entry trace match.')
