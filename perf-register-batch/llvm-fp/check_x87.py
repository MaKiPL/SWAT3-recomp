"""Compare emitted ARM64 x87 arithmetic with synthetic Unicorn instructions."""
import ctypes as C
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

from lift import lift

disassembler = Cs(CS_ARCH_X86, CS_MODE_32)
disassembler.detail = True
shared_ops = {
    "d9f8dfe0ddd9": ((3.0,11.0),(3.0,-11.0),(-3.0,11.0),(3.0,23.0)),
    "d9fdddd9": ((2.0,3.0),(-3.0,4.0),(0.5,-5.0),(3.0,0.125)),
    "d9f1": ((2.0,4.0),(-3.0,8.0),(0.25,0.5),(7.5,0.125)),
    "d9f2ddd8ddd9": ((2.0,0.25),(-3.0,0.5),(0.25,-0.5),(7.5,0.125)),
}
ops = (
    "dec1", "dec9", "dee1", "dee9", "def1", "def9",
    "d9c9ddd9",  # fxch st(1); fstp st(1)
    "d9e1ddd9",                   # fabs; fstp st(1)
    "d9e1d9faddd9",               # fabs; fsqrt; fstp st(1)
    "d9feddd9",                   # fsin; fstp st(1)
    "d9ffddd9",                   # fcos; fstp st(1)
    "d9fbddd8ddd9",               # fsincos; drop cosine; fstp st(1)
    "dcc1ddd8",                   # fadd st(1),st(0); drop st(0)
    "dce1ddd8",                   # fsubr st(1),st(0); drop st(0)
    "dcf9ddd8",                   # fdiv st(1),st(0); drop st(0)
    "ddd8ddd8d9ec",               # discard operands; fldlg2
) + tuple(shared_ops)
stack, source, output, stop = 0x9000, 0xA000, 0xB000, 0xC000
starts = [0x1000 + i * 0x100 for i in range(len(ops))]
programs = []
for opcode, start in zip(ops, starts):
    code = (
        b"\xd9\x05" + struct.pack("<I", source) +
        b"\xd9\x05" + struct.pack("<I", source + 4) + bytes.fromhex(opcode) +
        b"\xd9\x1d" + struct.pack("<I", output) + b"\xc3"
    )
    programs.append((code, lift(start, {i.address: i for i in disassembler.disasm(code, start)},
                                shared_state=opcode in shared_ops)))

with TemporaryDirectory() as directory:
    ir = Path(directory) / "check.ll"
    dylib = ir.with_suffix(".dylib")
    intrinsics = ("sqrt","sin","cos")
    declarations = "\n".join(f"declare double @llvm.{op}.f64(double)" for op in intrinsics)
    declarations += """
declare double @guest_fp_remainder(double, double, ptr)
declare double @guest_fp_scale(double, double)
declare double @log2(double)
declare double @tan(double)
"""
    ir.write_text(declarations + "\n" + "\n".join(ir for _, ir in programs))
    runtime = Path(__file__).resolve().parents[2] / "recompiler" / "runtime.c"
    subprocess.run(["clang", "-Wno-override-module", "-O2", "-dynamiclib", str(ir),
                    str(runtime), "-o", str(dylib)], check=True)
    lib = C.CDLL(str(dylib))
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    cpu.mem_map(0, 0x10000)
    memory = C.create_string_buffer(0x10000)
    registers = (C.c_uint32 * 34)()

    for opcode, start, (code, _) in zip(ops, starts, programs):
        cpu.mem_write(start, code)
        native = getattr(lib, f"f{start:x}")
        native.argtypes = [C.c_void_p, C.POINTER(C.c_uint32)]
        native.restype = C.c_uint32
        for a, b in shared_ops.get(opcode, ((16.0, 2.0), (-3.0, 4.0), (0.25, -5.0), (7.5, 0.125))):
            cpu.mem_write(source, struct.pack("<ff", a, b))
            cpu.mem_write(stack, struct.pack("<I", stop))
            cpu.reg_write(UC_X86_REG_ESP, stack)
            cpu.emu_start(start, stop)
            struct.pack_into("<ff", memory, source, a, b)
            struct.pack_into("<I", memory, stack, stop)
            registers[4], registers[10], registers[31] = stack, 0, 0
            assert native(memory, registers) == stop
            assert registers[4] == stack + 4 and registers[10] == 0
            assert memory[output:output + 4] == cpu.mem_read(output, 4)
            if opcode=="d9f8dfe0ddd9":
                assert (registers[0]^cpu.reg_read(UC_X86_REG_EAX))&0x4700 == 0

print(f"{len(ops)*4} matching x87 instruction checks")
