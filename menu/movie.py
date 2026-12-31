# Minimal IAMMultiMediaStream adapter for the launch test, no video decoder.
import dd
def setup(wr,imports):
    for k in range(24):
        wr(0x44000+4*k,0x38400+4*k)
        imports[0x38400+4*k]='Movie'+str(k)
    for k in range(8):wr(0x44100+16*k,0x44000)
def call(name,ret,arg,back,wr,rd,put):
    def obj(i):return 0x44100+16*i
    if name=='CoCreateInstance':
        if ret!=0x57befd:return back(0x80040154,5)
        wr(arg(5),obj(0));return back(0,5)
    k=int(name[5:])
    if k==0:
        if arg(2)==0x66b8f0:
            dd.desc(wr,put,0x45000,96,128)
            wr(0x45000+104,0x840)
            target=dd.create(rd,wr,0x45000)
        else:target=obj(2 if arg(2)==0x66b920 else 5)
        wr(arg(3),target);return back(0,3)
    if k in (1,2):return back(1,1)
    if k==4:wr(arg(3),obj(1));return back(0,3)
    if k==13:
        if arg(1)==obj(0):wr(arg(2),obj(4));return back(0,2)
        wr(arg(5),obj(3));return back(0,5)
    if k==8:wr(arg(2),obj(6));return back(0,3)
    if k==6:
        n=rd(obj(3)+4)
        wr(obj(3)+4,0)
        return back(0 if n else 1,5)
    if k==7 and arg(2):wr(obj(3)+4,1)
    return back(0,{7:2,9:2,12:4,14:5,15:5,16:3}[k])
