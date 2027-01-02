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
index=Path('functions.json').read_bytes()
names={int(a,16):n for a,n in json.loads(index)}
if len(names)!=9264:sys.exit('Incomplete index')
extra={a:'pilot_'+hex(a) for a in (0x43d4c0,0x484100) if a not in names}
names.update(extra)
native={0x62a813:'free',0x62a8fc:'malloc',0x62acf9:'exit_request'}
def inspect(start):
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
                elif dst is None:blockers.add('indirect-jump')
                else:pending.append(dst)
                if i.mnemonic=='jmp':break
            elif i.mnemonic in ('ud2','int3','int','retf','hlt'):
                blockers.add('stop:'+i.mnemonic)
                break
            pc=nxt
    if not any(i.mnemonic=='ret' for i in code.values()):blockers.add('no-ret')
    ir=None
    if not blockers:
        try:ir=lift(start,code)
        except Skip as e:blockers.add(str(e))
    return len(code),json.dumps(edges),','.join(sorted(blockers)),ir

db=sqlite3.connect('recompiler.db')
db.execute('create table if not exists functions(va integer primary key,name text,n integer,edges text,reason text,ir text)')
db.execute('create table if not exists meta(version text)')
version=sha(Path('x87.py').read_bytes()+index+raw+Path('lift.py').read_bytes()+Path(__file__).read_bytes()+cs.__version__.encode())
if db.execute('select version from meta').fetchone()!=(version,):
    with db:
        db.execute('delete from functions')
        db.execute('delete from meta')
        db.execute('insert into meta values(?)',(version,))
done={x for x, in db.execute('select va from functions')}
print('cached',len(done),flush=True)
for k,(a,name) in enumerate(names.items()):
    if a in done:continue
    db.execute('insert into functions values(?,?,?,?,?,?)',(a,name,*inspect(a)))
    if k%100==99:db.commit()
db.commit()
if "--database-only" in sys.argv[2:]:
    sys.exit(0)
rows=list(db.execute('select va,name,n,reason,ir from functions order by va'))
deps={a:{d for _,kind,d in json.loads(edges) if kind=='call'} for a,edges in db.execute('select va,edges from functions')}
live={a for a,_,_,_,ir in rows if ir}
while True:
    missing={a for a in live if not deps[a]-{None}<=live}
    if not missing:break
    live-=missing
rows=[(a,name,n,r or ('callee' if a not in live else ''),ir if a in live else None) for a,name,n,r,ir in rows]
with open('calls.tsv','w') as f:
    print('caller','target','resolved',sep='\t',file=f)
    for a in sorted(deps):
        for d in sorted(deps[a]-{None}):print(hex(a),hex(d),int(d in live),sep='\t',file=f)
ir='\n'.join(r[4] for r in rows if r[4])+'\n'
dynamic={a for a in live if None in deps[a]}
while True:
    more={a for a in live if deps[a]&dynamic}-dynamic
    if not more:break
    dynamic.update(more)
dispatch=['define internal i32 @dispatch(i32 %pc, ptr %m, ptr %r) noinline {','switch i32 %pc, label %miss [']
for a in sorted(live):dispatch.append(f'i32 {a}, label %d{a}')
dispatch+= [']','miss:', 'store i32 %pc, ptr %r_miss, align 1','ret i32 0']
dispatch.insert(-2,'%r_miss = getelementptr i32, ptr %r, i32 9')
for a in sorted(live):dispatch.extend([f'd{a}:',f'%x{a} = tail call i32 @f{a:x}(ptr %m, ptr %r)',f'ret i32 %x{a}'])
ir+='declare i32 @crt(ptr,ptr,i32)\ndeclare i32 @strings32(ptr,ptr,i32,i32,i32)\n'
ir+='\n'.join(dispatch+['}'])+'\n'
Path('dynamic.txt').write_text(''.join(hex(a)+'\n' for a in sorted(dynamic)))
if not Path('batch.ll').exists() or Path('batch.ll').read_text()!=ir:Path('batch.ll').write_text(ir)
key=sha(Path('runtime.c').read_bytes()+ir.encode()+subprocess.check_output(['clang','--version']))
if not Path('batch.dylib').exists() or not Path('build.key').exists() or Path('build.key').read_text()!=key+sha(Path('batch.dylib').read_bytes()):
    subprocess.run(['clang','-Wno-override-module','-O2','-arch','arm64','-dynamiclib','batch.ll','runtime.c','-o','batch.dylib'],check=True)
    Path('build.key').write_text(key+sha(Path('batch.dylib').read_bytes()))
exports=set(subprocess.check_output(['nm','-gjU','batch.dylib'],text=True).split())
if exports!={f'_f{a:x}' for a,_,_,_,ir in rows if ir}:sys.exit('Symbol mismatch')
errors=collections.Counter()
with open('coverage.tsv','w') as f:
    print('address','name','instructions','status',sep='\t',file=f)
    for a,name,n,r,ir in rows:
        if r:errors.update(r.split(','))
        print(hex(a),name,n,r or 'compiled',sep='\t',file=f)
supp=sum(1 for a,_,_,_,ir in rows if a in extra and ir)
summary=dict(crt_replacements=len(native),translated_ida=len(live-set(extra)-set(native)),dynamic=len(dynamic),static_ida=len(live-dynamic-set(extra)),callers=sum(bool(deps[a]) for a in live),ida_total=len(rows)-len(extra),ida_compiled=len(exports)-supp,ida_skipped=len(rows)-len(extra)-len(exports)+supp,pilot_extra=supp,reasons=dict(errors.most_common()))
Path('report.json').write_text(json.dumps(summary,indent=2))
print(str(summary)[:460])
