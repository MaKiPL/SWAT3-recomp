import struct,dd
state={}
target=0
def setup(wr,imports):
    for i,kind in enumerate(('D3','DEV','VP','TEX')):
        table=0x47000+i*256
        wr(0x48000+i*16,table)
        for k in range(48):
            fn=0x38800+i*256+4*k
            wr(table+4*k,fn)
            imports[fn]=kind+'_'+str(k)
    if fast:
        for i,(k,n) in enumerate(((22,3),(38,3),(28,6),(29,8))):
            pc=0x90000+16*i
            wr(0x47100+4*k,pc)
            wr(pc,0xc2c031)
            wr(pc+3,4*n)
def call(name,arg,back,wr,rd,put,callback,B):
    global target,depth
    if name in ('DEV_28','DEV_29'):
        primitive(k_indexed:=name=='DEV_29',arg,B)
        return back(0,8 if k_indexed else 6)
    if name in ('VP_20','VP_12'):
        depth=None
        if fast and arg(4)&2:raster.clear_z()
        if arg(4)&1 and target in dd.surfaces:
            w,h,start,_=dd.surfaces[target]
            color=arg(5) if name=='VP_20' else 0
            put(start,struct.pack('<H',((color>>8)&0xf800)|((color>>5)&0x7e0)|((color>>3)&31))*(w*h))
        return back(0,7 if name=='VP_20' else 4)
    kind,num=name.split('_')
    k=int(num)
    if k in (1,2):
        if kind=='TEX':
            addr=arg(1)-4
            if k==2:return back(dd.release(addr),1)
            dd.refs[addr]+=1
        return back(1,1)
    if name=='D3_6':wr(arg(2),0x48020);return back(0,3)
    if name=='D3_8':
        target=arg(3)
        w,h,p,_=dd.surfaces[target]
        if fast:
            assert w*h<=2048**2
            raster.raster_target(p,w,h)
            raster.clear_z()
        wr(arg(4),0x48010);print('device',hex(target));return back(0,5)
    if name=='D3_10':
        put(0x49000,struct.pack('<8I',32,1024,0,16,0,65535,0,0))
        callback(arg(3),0x49000,arg(4));return back(0,4)
    if name=='DEV_3':
        for p in (arg(2),arg(3)):
            if not p:continue
            put(p,bytes(252))
            for offset,val in [(0,252),(4,0x1ff),(8,2),(80,56),(116,0x110),(120,0x24),(132,0x20),(136,1024),(140,1024),(152,1),(156,1),(160,2048),(164,2048)]:wr(p+offset,val)
        return back(0,3)
    if name=='DEV_8':
        for fmt in [(64,0xf800,0x7e0,31,0),(65,3840,240,15,61440)]:
            put(0x49000,struct.pack('<8I',32,fmt[0],0,16,*fmt[1:]))
            if not callback(arg(2),0x49000,arg(3)):break
        return back(0,3)
    if name=='DEV_22':state[arg(2)]=arg(3);return back(0,3)
    if name=='DEV_21':wr(arg(3),state.get(arg(2),0));return back(0,3)
    if name=='DEV_38':state['texture']=arg(3);return back(0,3)
    n={'D3_11':1,'DEV_5':2,'DEV_6':2,'DEV_9':1,'DEV_10':1,'DEV_12':2,'DEV_25':3,'DEV_40':4,'VP_17':2,'VP_20':7,'VP_12':4}.get(name)
    if n:return back(0,n)
    print('unsupported',name)
    raise NotImplementedError(name)

import ctypes as C
from pathlib import Path
from native import PORTABLE, runtime_library
raster=C.CDLL(str(Path(runtime_library('raster')).resolve()))
if PORTABLE:
    from unicorn_api import bind_unicorn
    bind_unicorn(raster)
raster.triangles.restype=None
depth=None
formats={}
draws=0
def primitive(indexed,arg,B):
    global depth,draws
    w,h,start,_=dd.surfaces[target]
    if depth is None or len(depth)!=4*w*h:depth=C.create_string_buffer(struct.pack('<f',1.)*(w*h),4*w*h)
    base=C.addressof(C.c_char.from_buffer(B))
    mode,fvf,p,n=[arg(i) for i in range(2,6)]
    ip,count=(arg(6),arg(7)) if indexed else (0,n)
    if draws<4:print('primitive',mode,hex(fvf),n,count)
    draws+=1
    if mode not in (4,5,6) or fvf!=0x1c4:return
    if p+n*32>len(B) or ip+count*2>len(B) or (indexed and not ip):return
    tex=state.get('texture',0)-4
    tw,th,tp,_=dd.surfaces.get(tex,(0,0,0,0))
    flags=int(bool(state.get(7)))+2*bool(state.get(14))+4*bool(formats.get(tex))+8*bool(state.get(15))+16*bool(state.get(27))
    ptr=lambda x:C.c_void_p(base+x if x else 0)
    raster.triangles(ptr(start),depth,w,h,ptr(p),n,ptr(ip),count,mode,ptr(tp),tw,th,flags)

import os
fast=not os.getenv("SWAT_SLOW_D3D")
raster.draw_seconds.restype=C.c_double
