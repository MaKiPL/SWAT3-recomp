import x87
from flag_joins import compare_joins
"""Conservative i386 subset. Return the guest continuation PC, not host pointer."""
from capstone.x86_const import X86_OP_MEM as MEM,X86_OP_REG as REG,X86_OP_IMM as IMM

REGS='eax ecx edx ebx esp ebp esi edi'.split()
CC=dict(je='eq',jne='ne',jb='ult',jae='uge',ja='ugt',jbe='ule',jl='slt',jle='sle',jg='sgt',jge='sge')
SET_CC = {'set' + branch[1:]: predicate for branch, predicate in CC.items()}
# x87 operations here affect the FPU status word, not integer condition flags.
FLAG_TRANSPARENT = frozenset(('mov','movsx','movzx','lea','push','pop','nop','wait','xchg','movsb','movsw','movsd',
    'fld','fild','fld1','fldz','fldcw','fnstcw','fnstsw','fst','fstp','fistp',
    'fadd','fsub','fsubr','fmul','fdiv','fdivr','faddp','fsubp','fsubrp',
    'fmulp','fdivp','fdivrp','fcom','fcomp','fcompp','fchs','fabs','fxch',
    'fsqrt','fsin','fcos','fsincos'))
class Skip(Exception):
    def __init__(self, reason, address=None):
        super().__init__(reason)
        self.address = address


def lift(start,code,known_depths=None,jump_targets=None,tail_jump=None,shared_state=False,dispatch_jumps=(),
         full_flags=False,coalesce_x87=False):
    jump_targets = jump_targets or {}

    def reject(reason):
        return Skip(reason, pc)


    lines=[f'define i32 @f{start:x}(ptr %m, ptr noalias %r) {{']
    def put(s):lines.append('  '+s)
    def val(s):
        name='%v'+str(len(lines))
        put(name+' = '+s)
        return name
    def op(name,a,b):return val(f'{name} i32 {a}, {b}')
    def load(p):return val(f'load i32, ptr {p}, align 1')
    def store(p,x):put(f'store i32 {x}, ptr {p}, align 1')
    regs={r:val(f'getelementptr i32, ptr %r, i32 {k}') for k,r in enumerate(REGS)}
    def reg(n):
        r=i.reg_name(n)
        if r in ('ax','bx','cx','dx','si','di','bp','sp'):return regs['e'+r]
        if len(r)==2 and r[0] in 'abcd' and r[1] in 'lh':
            p=regs['e'+r[0]+'x']
            return p if r[1]=='l' else val(f'getelementptr i8, ptr {p}, i32 1')
        if r not in regs:raise reject('register:'+r)
        return regs[r]
    def address(m):
        if m.segment and i.reg_name(m.segment)!='fs':raise reject('segment')
        x=str(m.disp)
        if m.segment:
            fs=val('getelementptr i32, ptr %r, i32 8')
            x=op('add',x,load(fs))
        if m.base:x=op('add',x,load(reg(m.base)))
        if m.index:x=op('add',x,op('mul',load(reg(m.index)),m.scale))
        return x
    def ptr(x):
        z=val(f'zext i32 {x} to i64')
        return val(f'getelementptr i8, ptr %m, i64 {z}')
    def loc(o):
        if o.type==REG:return reg(o.reg)
        if o.type==MEM:return ptr(address(o.mem))
        raise reject('operand')
    def read(o,signed=False):
        if o.type==IMM:return str(o.imm)
        if o.size==4:return load(loc(o))
        t='i'+str(o.size*8)
        x=val(f'load {t}, ptr {loc(o)}, align 1')
        ext='sext' if signed else 'zext'
        return val(f'{ext} {t} {x} to i32')
    def write(o,x):
        if o.size==4:return store(loc(o),x)
        t='i'+str(o.size*8)
        v=val(f'trunc i32 {x} to {t}')
        put(f'store {t} {v}, ptr {loc(o)}, align 1')
    def pop(n):
        x=load(regs['esp'])
        a=load(ptr(x))
        store(regs['esp'],op('add',x,n))
        return a
    def label(a):return f'%b{a:x}'
    targets={i.operands[0].imm for i in code.values() if i.mnemonic.startswith('j') and i.operands[0].type==IMM}
    targets.update(destination for destinations in jump_targets.values() for destination in destinations)
    transparent=frozenset(m for m in FLAG_TRANSPARENT if not m.startswith('f') and m!='wait')
    stack_runs=x87.stack_runs(code,targets|{start},transparent) if coalesce_x87 and full_flags else {}
    if full_flags:
        eflags=val('getelementptr i32, ptr %r, i32 32')
        entry_sp=load(regs['esp']) if jump_targets or stack_runs else None
    def bit(flags,mask):
        return val(f'icmp ne i32 {op("and",flags,mask)}, 0')
    def flag_condition(branch):
        flags=load(eflags)
        cf,zf,sf,of,pf=(bit(flags,mask) for mask in (1,64,128,2048,4))
        signed=val(f'xor i1 {sf}, {of}')
        below_equal=val(f'or i1 {cf}, {zf}')
        less_equal=val(f'or i1 {signed}, {zf}')
        flag,inverted={
            'e':(zf,False),'ne':(zf,True),'b':(cf,False),'ae':(cf,True),
            'be':(below_equal,False),'a':(below_equal,True),'l':(signed,False),'ge':(signed,True),
            'le':(less_equal,False),'g':(less_equal,True),'s':(sf,False),'ns':(sf,True),
            'o':(of,False),'no':(of,True),'p':(pf,False),'np':(pf,True),
        }[branch]
        return val(f'xor i1 {flag}, true') if inverted else flag
    def pack_flag(flag,mask):
        return val(f'select i1 {flag}, i32 {mask}, i32 0')
    def write_flags(result,bits,carry,overflow,aux,old,preserve=0):
        mask=(1<<bits)-1
        low=op('and',result,mask) if bits<32 else result
        zero=val(f'icmp eq i32 {low}, 0')
        sign=bit(low,1<<(bits-1))
        byte=val(f'trunc i32 {low} to i8')
        count=val(f'call i8 @llvm.ctpop.i8(i8 {byte})')
        parity=val(f'icmp eq i8 {val(f"and i8 {count}, 1")}, 0')
        bits_to_set=((carry,1),(parity,4),(aux,16),(zero,64),(sign,128),(overflow,2048))
        result_flags=op('and',old,~(0x8d5&~preserve))
        for flag,mask in bits_to_set:
            if not preserve&mask and flag!='false':
                result_flags=op('or',result_flags,pack_flag(flag,mask))
        return result_flags
    def arithmetic(m,args):
        bits=args[0].size*8
        a=read(args[0])
        b=read(args[1]) if len(args)>1 else '1'
        if bits<32:
            mask=(1<<bits)-1
            a,b=(op('and',integer,mask) for integer in (a,b))
        if m=='neg':
            a,b='0',a
        old=load(eflags)
        if m in ('and','or','xor','test'):
            result=op('and' if m=='test' else m,a,b)
            flags=write_flags(result,bits,'false','false','false',old)
        else:
            subtract=m in ('sub','sbb','cmp','dec','neg')
            carry_in=op('and',old,1) if m in ('adc','sbb') else '0'
            right=val(f'zext i32 {b} to i64')
            if carry_in!='0':
                wide_carry=val(f'zext i32 {carry_in} to i64')
                right=val(f'add i64 {right}, {wide_carry}')
            left=val(f'zext i32 {a} to i64')
            operation='sub' if subtract else 'add'
            wide=val(f'{operation} i64 {left}, {right}')
            result=val(f'trunc i64 {wide} to i32')
            carry=val(f'icmp ult i64 {left}, {right}') if subtract else val(f'icmp ugt i64 {wide}, {(1<<bits)-1}')
            sign_difference=op('xor',a,b)
            if not subtract:
                sign_difference=op('xor',sign_difference,-1)
            overflow=bit(op('and',sign_difference,op('xor',a,result)),1<<(bits-1))
            aux=bit(op('xor',op('xor',a,b),result),16)
            flags=write_flags(result,bits,carry,overflow,aux,old,1 if m in ('inc','dec') else 0)
        if m not in ('cmp','test'):
            write(args[0],result)
        store(eflags,flags)
    joined_inputs, joined_branches = ({},set()) if full_flags else compare_joins(
        start,code,FLAG_TRANSPARENT,CC,jump_targets)
    predicates = {CC[code[address].mnemonic] for address in joined_branches}
    flag_slots = {pred: val('alloca i1') for pred in sorted(predicates)}
    put('br label '+label(start))
    pending={}
    handled={}
    run_depths={}
    for pc,i in sorted(code.items()):

        lines.append(f'b{pc:x}:')
        m=i.mnemonic
        args=i.operands
        nxt=pc+i.size
        if 0x66 in i.prefix and m in ('ret','leave'):raise reject('stack16')
        if pc in joined_branches:
            condition=val(f'load i1, ptr {flag_slots[CC[m]]}, align 1')
            put(f'br i1 {condition}, label {label(args[0].imm)}, label {label(nxt)}')
            continue
        if pc in pending:
            put(f'br i1 {pending[pc]}, label {label(args[0].imm)}, label {label(nxt)}')
            continue
        if pc in handled:
            write(args[0],handled[pc])
            put('br label '+label(nxt))
            continue
        if m=='ret':
            put('ret i32 '+pop(4+(args[0].imm if args else 0)))
            continue
        old_strings=('rep movsd','rep movsw','rep movsb','rep stosd','rep stosw','rep stosb','repne scasb')
        compare_strings=('repe cmpsb','repe cmpsw','repe cmpsd','repne cmpsb','repne cmpsw','repne cmpsd',
                         'repe scasb','repe scasw','repe scasd','repne scasw','repne scasd')
        if m in old_strings or full_flags and m in compare_strings:
            if i.addr_size!=4 or any(x in i.prefix for x in (0x64,0x65)):raise reject('rep-address')
            kind=(0 if 'movs' in m else 1 if 'stos' in m else 2 if m.startswith('repne scas') else
                  3 if m.startswith('repe cmps') else 4 if m.startswith('repne cmps') else 5)
            size={'b':1,'w':2,'d':4}[m[-1]]
            helper='strings32_flags' if full_flags else 'strings32'
            result=val(f'call i32 @{helper}(ptr %m, ptr %r, i32 {kind}, i32 {size}, i32 {pc})')
            ok=val(f'icmp ne i32 {result}, 0')
            put(f'br i1 {ok}, label {label(nxt)}, label %stop{pc:x}')
            lines.append(f'stop{pc:x}:')
            put('ret i32 0')
            continue
        if not full_flags and m=='sbb' and pc not in targets and pc!=start and args[0].type==REG and args[1].type==REG and args[0].reg==args[1].reg:
            prev=next((x for x in code.values() if x.address+x.size==pc),None)
            if not prev or prev.mnemonic!='neg' or prev.operands[0].type!=REG:raise reject('carry')
            c=val(f'icmp ne i32 {read(prev.operands[0])}, 0')
            write(args[0],val(f'sext i1 {c} to i32'))
            put('br label '+label(nxt))
            continue
        if m=='cdq':
            store(regs['edx'],op('ashr',load(regs['eax']),31))
            put('br label '+label(nxt))
            continue
        if m.startswith('f') or m=='wait':
            depth=known_depths.get(pc) if known_depths else None
            if pc in stack_runs:
                minimum,maximum,offsets=stack_runs[pc]
                slot=val('getelementptr i32, ptr %r, i32 10')
                base=load(slot)
                inside=val(f'icmp ule i32 {op("sub",base,minimum)}, {maximum-minimum}')
                put(f'br i1 {inside}, label %x87_run_{pc:x}, label %x87_fallback_{pc:x}')
                lines.append(f'x87_fallback_{pc:x}:')
                result=val(f'call i32 @dispatch_continuation(i32 {pc}, ptr %m, ptr %r, i32 {entry_sp})')
                put('ret i32 '+result)
                lines.append(f'x87_run_{pc:x}:')
                run_depths.update({address:(base,offset) for address,offset in offsets.items()})
            if pc in run_depths:
                base,offset=run_depths[pc]
                depth=op('add',base,offset) if offset else base
            x87.translate(i,put,val,loc,op,load,store,reject,
                          depth, shared_state)
            put('br label '+label(nxt))
            continue
        if m in ('jecxz', 'jcxz'):
            counter = load(regs['ecx'])
            if m == 'jcxz':
                counter = op('and', counter, 0xffff)
            empty = val(f'icmp eq i32 {counter}, 0')
            put(f'br i1 {empty}, label {label(args[0].imm)}, label {label(nxt)}')
            continue
        if i.addr_size!=4 or any(o.size not in (1,2,4) for o in args):raise reject('width:'+m)
        if m in ('call','jmp','pop','push') and args[0].size!=4:raise reject('width:'+m)
        flag_branches=(*CC,'js','jns','jo','jno','jp','jnp')
        if full_flags and m in flag_branches:
            condition=flag_condition(m[1:])
            put(f'br i1 {condition}, label {label(args[0].imm)}, label {label(nxt)}')
            continue
        if full_flags and m.startswith('set') and 'j'+m[3:] in flag_branches:
            condition=flag_condition(m[3:])
            write(args[0],val(f'zext i1 {condition} to i32'))
            put('br label '+label(nxt))
            continue
        if full_flags and m in ('cmp','test','add','adc','sub','sbb','inc','dec','neg','and','or','xor'):
            arithmetic(m,args)
            put('br label '+label(nxt))
            continue
        if full_flags and m in ('clc','stc','cmc','cld','std','sahf'):
            old=load(eflags)
            if m=='sahf':
                high=op('and',op('lshr',load(regs['eax']),8),0xd5)
                flags=op('or',op('and',old,~0xd5),high)
            elif m=='cmc':
                flags=op('xor',old,1)
            else:
                mask=1024 if m in ('cld','std') else 1
                flags=op('or',old,mask) if m in ('stc','std') else op('and',old,~mask)
            store(eflags,flags)
            put('br label '+label(nxt))
            continue
        if m=='call':
            target=read(args[0])
            x=op('sub',load(regs['esp']),4)
            store(regs['esp'],x)
            store(ptr(x),nxt)
            if args[0].type==IMM:
                ret=val(f'call i32 @f{args[0].imm:x}(ptr %m, ptr %r)')
            else:
                ret=val(f'call i32 @dispatch(i32 {target}, ptr %m, ptr %r)')
            ok=val(f'icmp eq i32 {ret}, {nxt}')
            put(f'br i1 {ok}, label {label(nxt)}, label %out{pc:x}')
            lines.append(f'out{pc:x}:')
            put('ret i32 '+ret)
            continue
        if m=='jmp':
            if pc==tail_jump or pc in dispatch_jumps:
                target = read(args[0])
                result=val(f'tail call i32 @dispatch(i32 {target}, ptr %m, ptr %r)')
                put('ret i32 '+result)
            elif args[0].type==IMM:
                put('br label '+label(args[0].imm))
            elif pc in jump_targets:
                target = read(args[0])
                put(f'switch i32 {target}, label %switch_failed_{pc:x} [')
                for destination in jump_targets[pc]:
                    put(f'i32 {destination}, label {label(destination)}')
                put(']')
                lines.append(f'switch_failed_{pc:x}:')
                if full_flags:
                    result=val(f'call i32 @dispatch_continuation(i32 {target}, ptr %m, ptr %r, i32 {entry_sp})')
                    put('ret i32 '+result)
                else:
                    store(val('getelementptr i32, ptr %r, i32 9'),pc)
                    put('ret i32 0')
            else:
                raise reject('indirect-jump')
            continue
        if m in ('cmp','test'):
            dest=nxt
            while dest in code and dest not in targets and dest!=start and code[dest].mnemonic in FLAG_TRANSPARENT:
                dest+=code[dest].size
            j=code.get(dest)
            supported_set = SET_CC if shared_state else ('sete','setne')
            if pc in joined_inputs:
                left,right=map(read,args)
                if m=='test':
                    left,right=op('and',left,right),0
                bits=args[0].size*8
                if bits<32:
                    left,right=[val(f'trunc i32 {operand} to i{bits}') for operand in (left,right)]
                for branch in sorted(joined_inputs[pc]):
                    pred=CC[branch]
                    bit=val(f'icmp {pred} i{bits} {left}, {right}')
                    put(f'store i1 {bit}, ptr {flag_slots[pred]}, align 1')
                if not j or j.mnemonic not in supported_set and j.mnemonic != 'sbb':
                    put('br label '+label(nxt))
                    continue
            if j and j.mnemonic=='sbb' and dest not in targets and dest!=start and (
                j.operands[0].type==REG and j.operands[1].type==REG
                and j.operands[0].reg==j.operands[1].reg
            ):
                left,right=map(read,args)
                bits=args[0].size*8
                if bits<32:
                    left,right=[val(f'trunc i32 {operand} to i{bits}') for operand in (left,right)]
                carry=val(f'icmp ult i{bits} {left}, {right}') if m=='cmp' else 'false'
                handled[dest]=val(f'sext i1 {carry} to i32')
                put('br label '+label(nxt))
                continue
            if shared_state and j and j.mnemonic in SET_CC and dest not in targets and dest!=start:
                left,right=map(read,args)
                if m=='test':
                    left,right=op('and',left,right),0
                bits=args[0].size*8
                if bits<32:
                    left,right=[val(f'trunc i32 {operand} to i{bits}') for operand in (left,right)]
                value=val(f'icmp {SET_CC[j.mnemonic]} i{bits} {left}, {right}')
                handled[dest]=val(f'zext i1 {value} to i32')
                put('br label '+label(nxt))
                continue
            if j and j.mnemonic in ('sete','setne') and dest not in targets and dest!=start and j.operands[0].type==REG:
                x=op('and' if m=='test' else 'xor',*map(read,args))
                x=op('and',x,(1<<(args[0].size*8))-1)
                pred='eq' if j.mnemonic=='sete' else 'ne'
                value=val(f'icmp {pred} i32 {x}, 0')
                handled[dest]=val(f'zext i1 {value} to i32')
                put('br label '+label(nxt))
                continue
            if not j or j.mnemonic not in CC or dest in targets or dest==start:raise reject('flags:'+m)
            a,b=map(read,args)
            if m=='test':

                a,b=op('and',a,b),'0'
            bits=args[0].size*8
            if bits<32:
                a,b=[val(f'trunc i32 {v} to i{bits}') for v in (a,b)]
            cond=val(f'icmp {CC[j.mnemonic]} i{bits} {a}, {b}')
            pending[dest]=cond
            put('br label '+label(nxt))
            continue
        if m in ('add','sub','dec','and','or','xor','inc','neg') and args[0].type in (REG,MEM):
            dest=nxt
            while dest in code and dest not in targets and code[dest].mnemonic in FLAG_TRANSPARENT:
                dest+=code[dest].size
            branch=code[dest].mnemonic if dest in code and dest not in targets else ''
            signed_branch=branch in ('jl','jle','jg','jge') and m in ('sub','dec','inc','neg','and','or','xor')
            unsigned_branch=branch in ('jb','jbe','ja','jae') and m in ('sub','and','or','xor')
            sign_branch=branch in ('js','jns')
            if branch in ('je','jne') or signed_branch or unsigned_branch or sign_branch:
                left=read(args[0])
                right=read(args[1]) if len(args)>1 else 1
                if m=='neg':
                    left,right=0,left
                x=op({'dec':'sub','inc':'add','neg':'sub'}.get(m,m),left,right)
                write(args[0],x)
                bits=args[0].size*8
                if (signed_branch and m in ('sub','dec','inc','neg')) or (unsigned_branch and m=='sub'):
                    first,second=left,(-1 if m=='inc' else right)
                else:
                    first,second=x,0
                if bits<32:
                    first,second=[val(f'trunc i32 {operand} to i{bits}') for operand in (first,second)]
                predicate = ('slt' if branch=='js' else 'sge') if sign_branch else CC[branch]
                pending[dest]=val(f'icmp {predicate} i{bits} {first}, {second}')
                put('br label '+label(nxt))
                continue
        if m in ('mov','movzx','movsx'):
            write(args[0],read(args[1],m=='movsx'))
        elif m=='xchg' and len(args)==2 and all(o.type==REG for o in args):
            left,right=map(read,args)
            write(args[0],right)
            write(args[1],left)
        elif m in ('movsb','movsw','movsd') and len(args)==2 and all(o.type==MEM for o in args):
            if any(prefix in i.prefix for prefix in (0x26,0x2e,0x36,0x3e,0x64,0x65)):
                raise reject('string-segment')
            source,destination=(load(regs[reg]) for reg in ('esi','edi'))
            width=args[0].size
            value=val(f'load i{8*width}, ptr {ptr(source)}, align 1')
            put(f'store i{8*width} {value}, ptr {ptr(destination)}, align 1')
            step=width
            if full_flags:
                reverse=bit(load(eflags),1024)
                step=val(f'select i1 {reverse}, i32 {-width}, i32 {width}')
            store(regs['esi'],op('add',source,step))
            store(regs['edi'],op('add',destination,step))
        elif m in ('shr','shl','sar'):
            a=read(args[0],m=='sar')
            count=op('and',read(args[1]),31)
            result=op(dict(shr='lshr',shl='shl',sar='ashr')[m],a,count)
            write(args[0],result)
            if full_flags:
                bits=args[0].size*8
                shift=op('sub',bits,count) if m=='shl' else op('sub',count,1)
                carry=bit(op('lshr',a,op('and',shift,31)),1)
                overflow=(bit(op('xor',a,result),1<<(bits-1)) if m=='shl'
                          else bit(a,1<<(bits-1)) if m=='shr' else 'false')
                old=load(eflags)
                changed=write_flags(result,bits,carry,overflow,'false',old)
                zero=val(f'icmp eq i32 {count}, 0')
                store(eflags,val(f'select i1 {zero}, i32 {old}, i32 {changed}'))
        elif full_flags and m in ('rcr','rcl','ror','rol'):
            bits=args[0].size*8
            through_carry=m in ('rcr','rcl')
            width=bits+int(through_carry)
            old=load(eflags)
            value=val(f'zext i32 {read(args[0])} to i64')
            word=value
            if through_carry:
                carry=op('and',old,1)
                carry64=val(f'zext i32 {carry} to i64')
                word=val(f'or i64 {value}, {val(f"shl i64 {carry64}, {bits}")}')
            count=op('and',read(args[1]),31)
            if bits<32:
                count=op('urem',count,width)
            amount=val(f'zext i32 {count} to i64')
            inverse=val(f'sub i64 {width}, {amount}')
            right=m in ('rcr','ror')
            primary,secondary=('lshr','shl') if right else ('shl','lshr')
            first=val(f'{primary} i64 {word}, {amount}')
            second=val(f'{secondary} i64 {word}, {inverse}')
            rotated=val(f'or i64 {first}, {second}')
            result=val(f'trunc i64 {rotated} to i32')
            carry_bit=bits if through_carry else bits-1 if right else 0
            carry_word=val(f'lshr i64 {rotated}, {carry_bit}') if carry_bit else rotated
            new_carry=op('and',val(f'trunc i64 {carry_word} to i32'),1)
            high=bit(result,1<<(bits-1))
            next_bit=bit(result,1<<(bits-2)) if right else bit(new_carry,1)
            overflow=val(f'xor i1 {high}, {next_bit}')
            new_flags=op('or',op('and',old,~0x801),
                         op('or',new_carry,pack_flag(overflow,0x800)))
            unchanged=val(f'icmp eq i32 {count}, 0')
            store(eflags,val(f'select i1 {unchanged}, i32 {old}, i32 {new_flags}'))
            write(args[0],result)
        elif full_flags and m in ('lock inc','lock dec') and args[0].type==MEM:
            memory=args[0].mem
            width=args[0].size
            if memory.base or memory.index or memory.segment or memory.disp%width:
                raise reject('atomic-alignment')
            bits=width*8
            operation='add' if m=='lock inc' else 'sub'
            previous=val(f'atomicrmw {operation} ptr {loc(args[0])}, i{bits} 1 seq_cst, align {width}')
            left=val(f'zext i{bits} {previous} to i32') if bits<32 else previous
            result=op(operation,left,1)
            overflow=bit(op('xor',left,result),1<<(bits-1))
            aux=bit(op('xor',op('xor',left,1),result),16)
            store(eflags,write_flags(result,bits,'false',overflow,aux,load(eflags),1))
        elif m=='lea':write(args[0],address(args[1].mem))
        elif full_flags and m=='xlatb':
            if any(prefix in i.prefix for prefix in (0x26,0x2e,0x36,0x3e,0x65)):
                raise reject('string-segment')
            al=val(f'load i8, ptr {regs["eax"]}, align 1')
            index=val(f'zext i8 {al} to i32')
            base=load(regs['ebx'])
            if 0x64 in i.prefix:
                fs=val('getelementptr i32, ptr %r, i32 8')
                base=op('add',base,load(fs))
            byte=val(f'load i8, ptr {ptr(op("add",base,index))}, align 1')
            put(f'store i8 {byte}, ptr {regs["eax"]}, align 1')
        elif m in ('div','idiv') and len(args)==1 and args[0].size==4:
            signed=m=='idiv'
            low=val(f'zext i32 {load(regs["eax"])} to i64')
            high=val(f'zext i32 {load(regs["edx"])} to i64')
            high=val(f'shl i64 {high}, 32')
            dividend=val(f'or i64 {high}, {low}')
            extend='sext' if signed else 'zext'
            divisor=val(f'{extend} i32 {read(args[0])} to i64')
            nonzero=val(f'icmp ne i64 {divisor}, 0')
            if signed:
                min_value=val(f'icmp eq i64 {dividend}, -9223372036854775808')
                minus_one=val(f'icmp eq i64 {divisor}, -1')
                overflow=val(f'and i1 {min_value}, {minus_one}')
                no_overflow=val(f'xor i1 {overflow}, true')
                nonzero=val(f'and i1 {nonzero}, {no_overflow}')
            put(f'br i1 {nonzero}, label %div_ok_{pc:x}, label %div_bad_{pc:x}')
            lines.append(f'div_bad_{pc:x}:')
            store(val('getelementptr i32, ptr %r, i32 9'),pc)
            put('ret i32 0')
            lines.append(f'div_ok_{pc:x}:')
            quotient=val(f'{"sdiv" if signed else "udiv"} i64 {dividend}, {divisor}')
            if signed:
                lower=val(f'icmp sge i64 {quotient}, -2147483648')
                upper=val(f'icmp sle i64 {quotient}, 2147483647')
                fits=val(f'and i1 {lower}, {upper}')
            else:
                fits=val(f'icmp ule i64 {quotient}, 4294967295')
            put(f'br i1 {fits}, label %div_store_{pc:x}, label %div_bad_{pc:x}')
            lines.append(f'div_store_{pc:x}:')
            remaining=val(f'{"srem" if signed else "urem"} i64 {dividend}, {divisor}')
            store(regs['eax'],val(f'trunc i64 {quotient} to i32'))
            store(regs['edx'],val(f'trunc i64 {remaining} to i32'))
        elif m in ('mul','imul') and len(args)==1:
            width=args[0].size
            bits=width*8
            signed=m=='imul'
            extend='sext' if signed else 'zext'
            if width==4:
                left=load(regs['eax'])
                right=read(args[0])
            else:
                left=val(f'load i{bits}, ptr {regs["eax"]}, align 1')
                right=val(f'load i{bits}, ptr {loc(args[0])}, align 1')
            wide=bits*2
            left=val(f'{extend} i{bits} {left} to i{wide}')
            right=val(f'{extend} i{bits} {right} to i{wide}')
            product=val(f'mul i{wide} {left}, {right}')
            if full_flags:
                truncated=val(f'trunc i{wide} {product} to i{bits}')
                extended=val(f'{extend} i{bits} {truncated} to i{wide}')
                overflow=val(f'icmp ne i{wide} {product}, {extended}')
                old=op('and',load(eflags),~0x801)
                store(eflags,op('or',old,pack_flag(overflow,0x801)))
            if width==1:
                put(f'store i16 {product}, ptr {regs["eax"]}, align 1')
            else:
                high=val(f'lshr i{wide} {product}, {bits}')
                for register, half in (('eax',product),('edx',high)):
                    value=val(f'trunc i{wide} {half} to i{bits}')
                    put(f'store i{bits} {value}, ptr {regs[register]}, align 1')
        elif full_flags and m=='imul' and len(args)>=2:
            bits=args[0].size*8
            a,b=(val(f'trunc i32 {read(arg)} to i{bits}') if bits<32 else read(arg) for arg in args[-2:])
            left,right=(val(f'sext i{bits} {integer} to i64') for integer in (a,b))
            product=val(f'mul i64 {left}, {right}')
            result=val(f'trunc i64 {product} to i{bits}')
            extended=val(f'sext i{bits} {result} to i64')
            overflow=val(f'icmp ne i64 {product}, {extended}')
            old=op('and',load(eflags),~0x801)
            store(eflags,op('or',old,pack_flag(overflow,0x801)))
            write(args[0],val(f'zext i{bits} {result} to i32') if bits<32 else result)
        elif m in ('and','or','xor','add','sub','imul') and len(args)>=2:
            write(args[0],op('mul' if m=='imul' else m,*map(read,args[-2:])))
        elif m in ('inc','dec','not','neg'):
            a=read(args[0])
            x=op('sub',0,a) if m=='neg' else op('xor',a,-1) if m=='not' else op('add',a,1 if m=='inc' else -1)
            write(args[0],x)
        elif m=='push':
            a=read(args[0])
            x=op('sub',load(regs['esp']),4)
            store(regs['esp'],x)
            store(ptr(x),a)
        elif m=='pop':
            x=pop(4)
            write(args[0],x)
        elif m=='leave':
            store(regs['esp'],load(regs['ebp']))
            store(regs['ebp'],pop(4))
        elif m=='nop':pass
        else:raise reject('opcode:'+m)
        put('br label '+label(nxt))
    return '\n'.join(lines+['}'])
