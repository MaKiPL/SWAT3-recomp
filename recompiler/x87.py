"""Binary64 approximation. Guest state words 10,11,12..27: depth,CW,8 doubles."""
from capstone.x86_const import X86_OP_MEM as MEM,X86_OP_REG as REG

def translate(i,put,val,loc,op,load,store,Skip):
    m=i.mnemonic
    args=i.operands
    if m=='wait':return
    if i.addr_size!=4:raise Skip('fp-address')
    depth=val('getelementptr i32, ptr %r, i32 10')
    cw=val('getelementptr i32, ptr %r, i32 11')
    n=load(depth)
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
    if m in ('fld','fild','fld1','fldz'):
        x={'fld1':'1.0','fldz':'0.0'}.get(m) or source(args[0],m=='fild')
        guard(val(f'icmp ult i32 {n}, 8'),'push')
        save(slot(n),x)
        store(depth,op('add',n,1))
        return
    status=val('getelementptr i32, ptr %r, i32 28')
    if m=='fnstsw':
        topbits=op('shl',op('and',op('sub',0,n),7),11)
        flags=op('or',load(status),topbits)
        x=val(f'trunc i32 {flags} to i16')
        put(f'store i16 {x}, ptr {loc(args[0])}, align 1')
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
        if m!='fcom':store(depth,op('sub',n,2 if m=='fcompp' else 1))
        return
    if m in ('fst','fstp'):
        o=args[0]
        if o.type==REG:save(st(index(o)),a)
        elif o.size==8:save(mem(o),a)
        elif o.size==4:
            x=val(f'fptrunc double {a} to float')
            put(f'store float {x}, ptr {mem(o)}, align 1')
        else:raise Skip('fp-width')
    elif m=='fistp' and args[0].size==8:
        mode=op('and',load(cw),3072)
        guard(val(f'icmp eq i32 {mode}, 3072'),'round')
        low=val(f'fcmp oge double {a}, 0xC3E0000000000000')
        high=val(f'fcmp olt double {a}, 0x43E0000000000000')
        guard(val(f'and i1 {low}, {high}'),'range')
        x=val(f'fptosi double {a} to i64')
        put(f'store i64 {x}, ptr {mem(args[0])}, align 1')
    elif m=='fchs':save(top,val(f'fneg double {a}'))
    elif m in ('fadd','fsub','fsubr','fmul','fdiv','fdivr') and len(args)==1:
        b=source(args[0])
        if m.endswith('r'):a,b=b,a
        save(top,val(f'{m.rstrip("r")} double {a}, {b}'))
    else:raise Skip('fp:'+m)
    if m in ('fstp','fistp'):store(depth,op('sub',n,1))
