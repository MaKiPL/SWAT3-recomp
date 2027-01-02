"""Binary64 approximation. Guest state words 10,11,12..27: depth,CW,8 doubles."""
from capstone.x86_const import X86_OP_MEM as MEM,X86_OP_REG as REG

def stack_effect(instruction):
    """Return required input slots and a fixed depth delta for straight-line lowering."""
    opcode=instruction.mnemonic
    if opcode in ('fld','fild','fld1','fldz','fldlg2','fldpi'):
        required,delta=0,1
    elif opcode in ('wait','fnstsw','fnstcw','fldcw','fnclex','fxam'):
        required,delta=0,0
    elif opcode in ('fcompp',):
        required,delta=2,-2
    elif opcode in ('fpatan','fyl2x'):
        required,delta=2,-1
    elif opcode in ('fxch','fscale','fprem'):
        required,delta=2,0
    elif opcode in ('fstp','fistp','fcomp','faddp','fsubp','fsubrp','fmulp','fdivp','fdivrp'):
        required,delta=1,-1
    elif opcode in ('fst','fcom','fchs','fabs','fsqrt','fsin','fcos','fiadd','fisub','fisubr',
                    'fimul','fidiv','fidivr','fadd','fsub','fsubr','fmul','fdiv','fdivr'):
        required,delta=1,0
    else:
        return None
    if opcode in ('fcom','fcomp') and not instruction.operands:
        required=2
    for operand in instruction.operands:
        if operand.type==REG:
            name=instruction.reg_name(operand.reg)
            if name.startswith('st('):
                required=max(required,int(name[3])+1)
    return required,delta


def stack_runs(code,targets,transparent):
    """Group fixed-depth x87 operations along a single straight-line path."""
    runs={}
    current={}
    offset,minimum,maximum=0,0,8
    previous_end=None
    for pc,instruction in sorted(code.items()):
        effect=stack_effect(instruction)
        if pc!=previous_end or pc in targets or (effect is None and instruction.mnemonic not in transparent):
            if len(current)>=3 and minimum<=maximum:
                runs[next(iter(current))]=(minimum,maximum,current)
            current={}
            offset,minimum,maximum=0,0,8
        if effect is not None:
            required,delta=effect
            current[pc]=offset
            minimum=max(minimum,required-offset)
            maximum=min(maximum,8-offset,8-offset-delta)
            offset+=delta
        previous_end=pc+instruction.size
    if len(current)>=3 and minimum<=maximum:
        runs[next(iter(current))]=(minimum,maximum,current)
    return runs


def translate(i,put,val,loc,op,load,store,Skip,known_depth=None,shared_state=False):
    m=i.mnemonic
    args=i.operands
    if m=='wait':return
    if i.addr_size!=4:raise Skip('fp-address')
    depth=val('getelementptr i32, ptr %r, i32 10')
    cw=val('getelementptr i32, ptr %r, i32 11')
    n=load(depth) if known_depth is None else known_depth
    top_pointer = val('getelementptr i32, ptr %r, i32 31') if shared_state else None

    def set_depth(new_depth):
        store(depth,new_depth)
        if top_pointer is not None:
            change = op('sub', n, new_depth)
            store(top_pointer, op('and', op('add', load(top_pointer), change), 7))

    tag=f'{i.address:x}'
    def guard(test,s):
        put(f'br i1 {test}, label %ok{tag}_{s}, label %bad{tag}_{s}')
        put(f'bad{tag}_{s}:')
        store(val('getelementptr i32, ptr %r, i32 9'),i.address)
        put('ret i32 0')
        put(f'ok{tag}_{s}:')
    def mem(o):
        if o.type!=MEM or o.size not in (2,4,8):raise Skip('fp-operand:'+m)
        return loc(o)
    def slot(idx):
        offset=op('and',idx,7)
        base=val('getelementptr i32, ptr %r, i32 12')
        return val(f'getelementptr double, ptr {base}, i32 {offset}')
    def st(k):
        if known_depth is None:
            guard(val(f'icmp ugt i32 {n}, {k}'),str(len(guards)))
        guards.append(k)
        return slot(op('sub',n,k+1))
    guards=[]
    def get(p):return val(f'load double, ptr {p}, align 1')
    def save(p,x):put(f'store double {x}, ptr {p}, align 1')
    def index(o):
        name=i.reg_name(o.reg)
        if not name.startswith('st('):raise Skip('fp-reg')
        return int(name[3])
    def source(o,integer=False):
        if o.type==REG:return get(st(index(o)))
        if m=='fld' and o.type==MEM and o.size==10 and shared_state:
            return val(f'call double @load_guest_f80(ptr {loc(o)})')
        p=mem(o)
        if integer:
            t=f'i{o.size*8}'
            a=val(f'load {t}, ptr {p}, align 1')
            return val(f'sitofp {t} {a} to double')
        if o.size==8:return get(p)
        if o.size!=4:raise Skip('fp-width')
        a=val(f'load float, ptr {p}, align 1')
        return val(f'fpext float {a} to double')
    if m=='fnstcw':
        x=val(f'trunc i32 {load(cw)} to i16')
        put(f'store i16 {x}, ptr {mem(args[0])}, align 1')
        return
    if m=='fldcw':
        x=val(f'load i16, ptr {mem(args[0])}, align 1')
        store(cw,val(f'zext i16 {x} to i32'))
        return
    if m in ('fld','fild','fld1','fldz','fldlg2','fldpi'):
        x={'fld1':'1.0','fldz':'0.0','fldlg2':'0x3FD34413509F79FF',
           'fldpi':'0x400921FB54442D18'}.get(m) or source(args[0],m=='fild')
        if known_depth is None:
            guard(val(f'icmp ult i32 {n}, 8'),'push')
        save(slot(n),x)
        set_depth(op('add',n,1))
        return
    status=val('getelementptr i32, ptr %r, i32 28')
    if m=='fnclex':
        store(status,op('and',load(status),0x7f00))
        return
    if m=='fnstsw':
        top=load(top_pointer) if top_pointer is not None else op('and',op('sub',0,n),7)
        topbits=op('shl',top,11)
        flags=op('or',op('and',load(status),0xc7ff),topbits)
        x=val(f'trunc i32 {flags} to i16')
        put(f'store i16 {x}, ptr {loc(args[0])}, align 1')
        return
    if m=='fxam' and shared_state:
        empty=val(f'icmp eq i32 {n}, 0')
        put(f'br i1 {empty}, label %exam_empty_{tag}, label %exam_value_{tag}')
        put(f'exam_empty_{tag}:')
        store(status,op('or',op('and',load(status),~0x4700),0x4100))
        put(f'br label %exam_done_{tag}')
        put(f'exam_value_{tag}:')
        value=get(slot(op('sub',n,1)))
        bits=val(f'bitcast double {value} to i64')
        sign=val(f'trunc i64 {val(f"lshr i64 {bits}, 63")} to i32')
        magnitude=val(f'and i64 {bits}, 9223372036854775807')
        zero=val(f'icmp eq i64 {magnitude}, 0')
        infinity=val(f'icmp eq i64 {magnitude}, 9218868437227405312')
        nan=val(f'icmp ugt i64 {magnitude}, 9218868437227405312')
        classification=val(f'select i1 {zero}, i32 16384, i32 1024')
        classification=val(f'select i1 {infinity}, i32 1280, i32 {classification}')
        classification=val(f'select i1 {nan}, i32 256, i32 {classification}')
        flags=op('or',classification,op('shl',sign,9))
        store(status,op('or',op('and',load(status),~0x4700),flags))
        put(f'br label %exam_done_{tag}')
        put(f'exam_done_{tag}:')
        return
    top=st(0)
    a=get(top)
    if m in ('fcom','fcomp','fcompp'):
        b=source(args[0]) if args else get(st(1))
        lt=val(f'fcmp olt double {a}, {b}')
        eq=val(f'fcmp oeq double {a}, {b}')
        nan=val(f'fcmp uno double {a}, {b}')
        f=val(f'select i1 {lt}, i32 256, i32 0')
        f=val(f'select i1 {eq}, i32 16384, i32 {f}')
        store(status,val(f'select i1 {nan}, i32 17664, i32 {f}'))
        if m!='fcom':set_depth(op('sub',n,2 if m=='fcompp' else 1))
        return
    if m in ('fst','fstp'):
        o=args[0]
        if o.type==REG:save(st(index(o)),a)
        elif o.size==8:save(mem(o),a)
        elif o.size==4:
            x=val(f'fptrunc double {a} to float')
            put(f'store float {x}, ptr {mem(o)}, align 1')
        else:raise Skip('fp-width')
    elif m=='fistp' and args[0].size==4:
        control=load(cw)
        guard(val(f'icmp ne i32 {op("and",control,1)}, 0'),'int-mask')
        mode=op('and',control,3072)
        rounded=val(f'call double @llvm.roundeven.f64(double {a})')
        for bits, fn in ((1024,'floor'),(2048,'ceil'),(3072,'trunc')):
            condition=val(f'icmp eq i32 {mode}, {bits}')
            candidate=val(f'call double @llvm.{fn}.f64(double {a})')
            rounded=val(f'select i1 {condition}, double {candidate}, double {rounded}')
        low=val(f'fcmp oge double {rounded}, 0xC1E0000000000000')
        high=val(f'fcmp olt double {rounded}, 0x41E0000000000000')
        valid=val(f'and i1 {low}, {high}')
        safe=val(f'select i1 {valid}, double {rounded}, double 0.0')
        integer=val(f'fptosi double {safe} to i32')
        result=val(f'select i1 {valid}, i32 {integer}, i32 -2147483648')
        store(mem(args[0]),result)
        invalid=val(f'select i1 {valid}, i32 0, i32 1')
        store(status,op('or',load(status),invalid))
    elif m=='fistp' and args[0].size==8:
        mode=op('and',load(cw),3072)
        guard(val(f'icmp eq i32 {mode}, 3072'),'round')
        low=val(f'fcmp oge double {a}, 0xC3E0000000000000')
        high=val(f'fcmp olt double {a}, 0x43E0000000000000')
        guard(val(f'and i1 {low}, {high}'),'range')
        x=val(f'fptosi double {a} to i64')
        put(f'store i64 {x}, ptr {mem(args[0])}, align 1')
    elif m=='fchs':save(top,val(f'fneg double {a}'))
    elif m=='fxch':
        if len(args)>2 or any(o.type!=REG for o in args):raise Skip('fp-operand:'+m)
        if len(args)==2 and index(args[0])!=0:raise Skip('fp-operand:'+m)
        other=st(index(args[-1]) if args else 1)
        b=get(other)
        save(other,a)
        save(top,b)
    elif m=='fabs':
        bits=val(f'bitcast double {a} to i64')
        magnitude=val(f'and i64 {bits}, 9223372036854775807')
        save(top,val(f'bitcast i64 {magnitude} to double'))
    elif m=='fpatan' and shared_state:
        destination=st(1)
        numerator=get(destination)
        save(destination,val(f'call double @atan2(double {numerator}, double {a})'))
        set_depth(op('sub',n,1))
        return
    elif m=='fyl2x' and shared_state:
        destination=st(1)
        logarithm=val(f'call double @log2(double {a})')
        save(destination,val(f'fmul double {get(destination)}, {logarithm}'))
        set_depth(op('sub',n,1))
        return
    elif m=='fscale' and shared_state:
        exponent=get(st(1))
        save(top,val(f'call double @guest_fp_scale(double {a}, double {exponent})'))
    elif m=='fprem' and shared_state:
        divisor=get(st(1))
        save(top,val(f'call double @guest_fp_remainder(double {a}, double {divisor}, ptr {status})'))
    elif m=='fptan' and shared_state:
        upper=val(f'fcmp olt double {a}, 0x43E0000000000000')
        lower=val(f'fcmp ogt double {a}, 0xC3E0000000000000')
        within=val(f'and i1 {upper}, {lower}')
        put(f'br i1 {within}, label %tan_{tag}, label %tan_range_{tag}')
        put(f'tan_range_{tag}:')
        store(status,op('or',load(status),1024))
        put(f'br label %tan_done_{tag}')
        put(f'tan_{tag}:')
        if known_depth is None:
            guard(val(f'icmp ult i32 {n}, 8'),'tan-push')
        save(top,val(f'call double @tan(double {a})'))
        save(slot(n),'1.0')
        set_depth(op('add',n,1))
        store(status,op('and',load(status),-1025))
        put(f'br label %tan_done_{tag}')
        put(f'tan_done_{tag}:')
        return
    elif m=='fsqrt':
        guard(val(f'fcmp oge double {a}, 0.0'),'sqrt')
        save(top,val(f'call double @llvm.sqrt.f64(double {a})'))
    elif m in ('fsin','fcos','fsincos'):
        upper=val(f'fcmp olt double {a}, 0x43E0000000000000')
        lower=val(f'fcmp ogt double {a}, 0xC3E0000000000000')
        guard(val(f'and i1 {upper}, {lower}'),'trig-range')
        if m=='fsincos' and known_depth is None:
            guard(val(f'icmp ult i32 {n}, 8'),'trig-push')
        if m in ('fsin','fsincos'):
            save(top,val(f'call double @llvm.sin.f64(double {a})'))
        if m in ('fcos','fsincos'):
            target=top if m=='fcos' else slot(n)
            save(target,val(f'call double @llvm.cos.f64(double {a})'))
        if m=='fsincos':
            set_depth(op('add',n,1))
        store(status,op('and',load(status),-1025))
    elif m in ('faddp','fsubp','fsubrp','fmulp','fdivp','fdivrp'):
        if len(args)!=1 or args[0].type!=REG:raise Skip('fp-operand:'+m)
        destination=st(index(args[0]))
        left,right=get(destination),a
        operation=m[:-1]
        if operation.endswith('r'):
            left,right=right,left
            operation=operation[:-1]
        save(destination,val(f'{operation} double {left}, {right}'))
        set_depth(op('sub',n,1))
        return
    elif m in ('fiadd','fisub','fisubr','fimul','fidiv','fidivr') and len(args)==1:
        left,right=a,source(args[0],integer=True)
        if m.endswith('r'):
            left,right=right,left
        operation='f'+m[2:].rstrip('r')
        save(top,val(f'{operation} double {left}, {right}'))
    elif m in ('fadd','fsub','fsubr','fmul','fdiv','fdivr'):
        if len(args)==1:
            destination=top
            left,right=a,source(args[0])
        elif len(args)==2 and all(o.type==REG for o in args):
            destination=st(index(args[0]))
            left,right=get(destination),source(args[1])
        else:
            raise Skip('fp-operand:'+m)
        if m.endswith('r'):
            left,right=right,left
        save(destination,val(f'{m.rstrip("r")} double {left}, {right}'))
    else:raise Skip('fp:'+m)
    if m in ('fstp','fistp'):set_depth(op('sub',n,1))
