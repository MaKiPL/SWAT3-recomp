import sys,json,hashlib,sqlite3,subprocess,collections
from pathlib import Path
import pefile,capstone as cs
from lift import lift,Skip,IMM

raw=Path(sys.argv[1]).read_bytes()
sha=lambda x:hashlib.sha256(x).hexdigest()
if sha(raw)!='038bb1ee8f3554e76ae61452ecec122fb86742bf2a75f9121010f96c693b7737':
    sys.exit('Unknown PE build')
pe=pefile.PE(data=raw)
image=pe.get_memory_mapped_image()
base=pe.OPTIONAL_HEADER.ImageBase
section=next(s for s in pe.sections if s.Name.startswith(b'.text'))
lo=base+section.VirtualAddress
hi=lo+section.Misc_VirtualSize
md=cs.Cs(cs.CS_ARCH_X86,cs.CS_MODE_32)
md.detail=True
index=Path('../recompiler/functions.json').read_bytes()
names={int(a,16):n for a,n in json.loads(index)}
if len(names)!=9264:sys.exit('Incomplete index')
extra={a:'pilot_'+hex(a) for a in (0x43d4c0,0x484100) if a not in names}
names.update(extra)
native={0x62a813:'free',0x62a8fc:'malloc',0x62acf9:'exit_request'}
def inspect(start,jump_targets=None,tail_jumps=None):
    jump_targets=jump_targets or {}
    tail_jumps=tail_jumps or {}
    if start in native:
        return 0,'[]','',f'define i32 @f{start:x}(ptr %m, ptr %r) {{\n %v = call i32 @crt(ptr %m, ptr %r, i32 {start})\n ret i32 %v\n}}'
    pending=[start]
    code={}
    edges=[]
    blockers=set()
    while pending:
        pc=pending.pop()
        while pc not in code:
            if not lo<=pc<hi or (pc in names and pc!=start):
                blockers.add('boundary')
                edges.append((pc,'exit',pc))
                break
            if len(code)>=10000:
                blockers.add('limit')
                pending.clear()
                break
            i=next(md.disasm(image[pc-base:pc-base+15],pc,1),None)
            if i is None:
                blockers.add('decode')
                break
            code[pc]=i
            nxt=pc+i.size
            if i.mnemonic=='ret':break
            if i.group(cs.CS_GRP_CALL) or i.group(cs.CS_GRP_JUMP):
                call=i.group(cs.CS_GRP_CALL)
                dst=i.operands[0].imm if i.operands[0].type==IMM else None
                edges.append((pc,'call' if call else 'jump',dst))
                if call:
                    if dst is None:pass
                    elif dst not in names:blockers.add('unknown-call')
                elif dst is None:
                    if i.mnemonic=='jmp' and pc in jump_targets:
                        pending.extend(jump_targets[pc])
                    elif i.mnemonic=='jmp' and tail_jumps.get(start)==pc:
                        pass
                    else:
                        blockers.add('indirect-jump')
                else:pending.append(dst)
                if i.mnemonic=='jmp':break
            elif i.mnemonic in ('ud2','int3','int','retf','hlt'):
                blockers.add('stop:'+i.mnemonic)
                break
            pc=nxt
    tail_jump=tail_jumps.get(start)
    if tail_jump not in code and not any(i.mnemonic=='ret' for i in code.values()):blockers.add('no-ret')
    ir=None
    if not blockers:
        try:ir=lift(start,code,jump_targets=jump_targets,tail_jump=tail_jump) if jump_targets or tail_jump else lift(start,code)
        except Skip as e:blockers.add(str(e))
    return len(code),json.dumps(edges),','.join(sorted(blockers)),ir

import re,subprocess
out=['declare i32 @crt(ptr,ptr,i32)','declare i32 @strings32(ptr,ptr,i32,i32,i32)','declare i32 @dispatch(i32,ptr,ptr)']
for va in [0x409c30,0x557a20,0x5b93a0,0x4039c0,0x630457]:
    n,e,r,ir=inspect(va)
    if not ir:print(hex(va),r);continue
    out.append(re.sub(r'call i32 @f([0-9a-f]+)\(',lambda g:f'call i32 @dispatch(i32 {int(g[1],16)}, ',ir))
Path('extra.ll').write_text('\n'.join(out))
from native import PORTABLE, build_shared, runtime_library
build_shared(runtime_library("extra"), ["extra.ll", "runtime.c", "bridge.c"],
             args=["-O0"] if PORTABLE else ["-arch", "arm64", "-O0"],
             exports=["bind_start", "bind_native_lookup", *re.findall(r"define i32 @(f[0-9a-f]+)\(", Path("extra.ll").read_text())])
