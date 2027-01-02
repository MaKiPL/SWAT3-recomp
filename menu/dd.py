import struct


DISPLAY_MODES = ((640, 480), (800, 600), (1024, 768), (1280, 720), (1920, 1080))
WIDESCREEN_MODES = DISPLAY_MODES[-2:]
ENUM_MODES_CALLBACK = 0x55cfa0


def extend_display_modes(memory):
    """Update the two high-resolution entries this GOG build checks in its callback."""
    # The port advertised only the first three entries. Reuse the two unused
    # comparisons for widescreen modes while retaining the original mode probing.
    changes = (
        (0x55d027, 1024, 720),  # height tested after width 1280
        (0x55d02f, 1600, 1920),
        (0x55d03a, 1200, 1080),
    )
    for address, expected, _ in changes:
        if struct.unpack_from("<I", memory, address)[0] != expected:
            raise RuntimeError("The guest display mode callback does not match the supported GOG build")
    for address, _, replacement in changes:
        struct.pack_into("<I", memory, address, replacement)


def setup(wr,imports):
    for kind in range(3):
        v=0x40000+kind*256
        for i in range(56):
            fn=0x38000+kind*256+4*i
            imports[fn]='DD%d_%d'%(kind,i)
            wr(v+4*i,fn)
    wr(0x41000,0x40000)
def desc(wr,put,p,w,h,bits=0):
    put(p,bytes(124))
    for k,v in {0:124,4:0x100f,8:h,12:w,16:2*w,36:bits,72:32,76:64,84:16,88:0xf800,92:0x7e0,96:31}.items():wr(p+k,v)
surfaces={}
attachments={}
refs={}
keys={}
free_pixels=[(256<<20,128<<20)]
next_addr=0x50000
def release(addr):
    if addr not in refs:return 0
    refs[addr]-=1
    if refs[addr]:return refs[addr]
    del refs[addr]
    keys.pop(addr,None)
    child=attachments.pop(addr,None)
    if child:release(child)
    w,h,start,_=surfaces.pop(addr)
    blocks=sorted(free_pixels+[(start,2*w*h)])
    free_pixels.clear()
    for pos,size in blocks:
        if free_pixels and sum(free_pixels[-1])==pos:
            a,n=free_pixels.pop()
            pos,size=a,n+size
        free_pixels.append((pos,size))
    return 0
mode=(800,600)
def create(rd,wr,d):
    global next_addr
    flags=rd(d+4)
    w=rd(d+12) if flags&4 else mode[0]
    h=rd(d+8) if flags&2 else mode[1]
    if not (0<w<=65535 and 0<h<=65535 and w*h<=16<<20):
        print("unsupported surface",w,h)
        return 0
    size=2*w*h
    for i,(cursor,n) in enumerate(free_pixels):
        if n>=size:
            free_pixels[i:i+1]=[(cursor+size,n-size)] if n>size else []
            break
    else:raise MemoryError("DirectDraw")
    addr=next_addr
    next_addr+=16
    assert addr<0x90000
    refs[addr]=1
    wr(addr,0x40100)
    caps=rd(d+104)
    surfaces[addr]=(w,h,cursor,caps)
    print('surface',hex(addr),w,h,hex(caps))

    return addr
def blit(buf,rd,arg,fast=False):
    dw,dh,d,cap=surfaces[arg(1)]
    rect=lambda p,w,h:struct.unpack_from('<4i',buf,p) if p else (0,0,w,h)
    src=arg(4 if fast else 3)
    if src:
        sw,sh,s,_=surfaces[src]
        x,y,x1,y1=rect(arg(5 if fast else 4),sw,sh)
    if fast:l,t=arg(2),arg(3);r,b=l+x1-x,t+y1-y
    else:l,t,r,b=rect(arg(2),dw,dh)
    if not (0<=l<r<=dw and 0<=t<b<=dh):return 0x80070057
    if src and not (0<=x<x1<=sw and 0<=y<y1<=sh):return 0x80070057
    keyed = src in keys and (arg(6)&1 if fast else arg(5)&0x8000)
    if src and not keyed and s!=d and l==x==0 and r==dw==x1==sw and b-t==y1-y:
        # Full-width, unscaled rows in distinct surfaces are contiguous.
        buf[d+2*t*dw:d+2*b*dw]=buf[s+2*y*sw:s+2*y1*sw]
        return 0
    if keyed and r-l==x1-x and b-t==y1-y and s!=d:
        import ctypes as C
        from screen import lib
        addr=C.addressof(C.c_char.from_buffer(buf))
        lib.keyed_copy(C.c_void_p(addr+d+2*(t*dw+l)),C.c_void_p(addr+s+2*(y*sw+x)),r-l,b-t,dw,sw,*keys[src])
        return 0
    if not src:
        color=rd(arg(6)+80)&65535 if arg(6) else 0
        pixel=struct.pack('<H',color)
        if l==0 and r==dw:
            buf[d+2*t*dw:d+2*b*dw]=pixel*(dw*(b-t))
            return 0
        row=pixel*(r-l)
    for j in range(t,b):
        if src:
            start=s+2*(sw*(y+(j-t)*(y1-y)//(b-t))+x)
            row=buf[start:start+2*(x1-x)]
            if r-l!=x1-x:
                row=b''.join(row[k:k+2] for k in (2*(i*(x1-x)//(r-l)) for i in range(r-l)))
        a=d+2*(j*dw+l)
        if keyed:
            lo,hi=keys[src]
            pixels=memoryview(row).cast("H")
            old=memoryview(buf)[a:a+len(row)].cast("H")
            for i,v in enumerate(pixels):
                if lo<=v<=hi:pixels[i]=old[i]
        assert len(row)==2*(r-l)
        buf[a:a+len(row)]=row
    return 0
