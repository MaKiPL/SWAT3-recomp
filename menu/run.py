import sys
if sys.platform != 'win32':
    import resource
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
from native import PORTABLE, runtime_library
import ctypes as C,struct,pefile,hashlib,sqlite3,traceback
from mmap import mmap, ACCESS_WRITE
from pathlib import Path
game=Path(sys.argv[1])
exe=next((path for path in game.iterdir() if path.name.lower()=='swat.exe' and path.is_file()), game/'swat.exe')
raw=exe.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='038bb1ee8f3554e76ae61452ecec122fb86742bf2a75f9121010f96c693b7737'
p=pefile.PE(data=raw)
db=sqlite3.connect('file:../recompiler/recompiler.db?mode=ro',uri=True)
names={a:(name,reason) for a,name,reason in db.execute('select va,name,reason from functions')}
lib=C.CDLL(str(Path(runtime_library('start')).resolve()))
extra=C.CDLL(str(Path(runtime_library('extra')).resolve()))
# Back guest pages on demand. The full address range remains contiguous for the
# native code and Unicorn, including the initially zeroed heap and surfaces.
B=mmap(-1,384<<20,access=ACCESS_WRITE)
image=p.get_memory_mapped_image()
B[0x400000:0x400000+len(image)]=image
M=(C.c_char*len(B)).from_buffer(B)
R=(C.c_uint32*31)()
R[8],R[11],R[29],R[30]=0x10000,0x37f,256<<20,0x800000
def rd(a):return struct.unpack_from('<I',B,a)[0]
def wr(a,v):struct.pack_into('<I',B,a,v&0xffffffff)
def string(a):
    end=B.find(b'\0',a,min(a+4096,len(B)))
    if end<0:raise ValueError("Unterminated guest string")
    return B[a:end]
def put(a,b):
    assert a and a+len(b)<=len(B)
    B[a:a+len(b)]=b
def read_guest(stream, address, count):
    assert 0<address<=len(B)
    with memoryview(B)[address:address+count] as target:
        return stream.readinto(target)
wr(R[8],-1)
imports={}
for t in p.DIRECTORY_ENTRY_IMPORT:
    for s in t.imports:
        if t.dll.lower()==b'dsound.dll' and s.ordinal==1:
            imports[s.address]='DirectSoundCreate'
        else:
            imports[s.address]=s.name.decode() if s.name else str(s.ordinal)
        wr(s.address,s.address)
import d3d;d3d.setup(wr,imports)
import movie;movie.setup(wr,imports)
import screen,dd;dd.setup(wr,imports)
import vfs
dd.extend_display_modes(B)
tls={}; files={}; finders={}; maps={}; views=set(); err=0; map_next=0x10000000
from arena import Arena
arena=Arena(R[30],R[29],rd,wr)
import sound
sound.setup(wr,imports)
sound_device=sound.Sound(B,rd,wr,put,arena)
screen.pump_audio=sound_device.pump
exits=[]
ended=[]
from collections import deque
calls=deque(maxlen=4096)
call_count=0
fields={}
cursor=0
registry={}
environment={}
handles={}
def keypath(h):
    return handles.get(h,b'')
def original(a):
    from fallback import emulate
    return emulate(a,M,R,imports,run)

def run(a):
    sp=R[4]
    ret=rd(sp)
    arg=lambda n:rd(sp+4*n)
    name=imports.get(a,names.get(a,('?',))[0])
    global call_count
    call_count+=1
    calls.append(a)
    if name=="ExitProcess":
        print("origin",name,hex(ret),[hex(x) for x in struct.unpack_from("<256I",B,sp) if 0x401000<=x<0x650000][:12])
        if name=="SendMessageA":print("msg",hex(arg(2)))
        if name=="ExitProcess":print("status",arg(1))
    if "--trace" in sys.argv and name not in ("HeapAlloc","HeapFree","EnterCriticalSection","LeaveCriticalSection","lstrcmpiA") and a not in (0x62a8fc,0x62a813):print(hex(a),name,flush=True)

    def back(x,n=0):
        R[0]=x
        R[4]=sp+4+4*n
        return ret
    if name in ("lstrcmpiA","lstrcmpA"):
        left,right=string(arg(1)),string(arg(2))
        if name=="lstrcmpiA":left,right=left.lower(),right.lower()
        return back((left>right)-(left<right),2)
    if a==0x62a8fc:
        ptr=arena.malloc(arg(1))
        if not ptr:print("OOM",arg(1),hex(ret))
        return back(ptr)
    if a==0x62a813:arena.free(arg(1));return back(0)
    if a in (0x557a20,0x557f80):return original(a)
    if a == dd.ENUM_MODES_CALLBACK:
        descriptor = arg(1)
        if (rd(descriptor+12), rd(descriptor+8)) in dd.WIDESCREEN_MODES:
            # The compiled copy still contains the original mode comparisons.
            return original(a)
    if a==0x4039c0 and '--local' in sys.argv:return original(a)
    if name in ('LoadIconA','LoadCursorA','LoadAcceleratorsA'):return back(arg(2),2)
    if name=='GetStockObject':return back(1,1)
    if name=='RegisterClassA':
        global wndproc
        wndproc=rd(arg(1)+4)
        return back(1,1)
    if name=='LoadStringA':
        idx=arg(2)
        e=next((e for t in p.DIRECTORY_ENTRY_RESOURCE.entries if t.id==6 for e in t.directory.entries if e.id==1+(idx>>4)),None)
        if not e:return back(0,4)
        q=e.directory.entries[0].data.struct.OffsetToData+0x400000
        for _ in range(idx%16):q+=2+2*(rd(q)&65535)
        b=B[q+2:q+2+2*(rd(q)&65535)].decode('utf-16le').encode('cp1252','replace')[:arg(4)-1]
        put(arg(3),b+bytes(1));return back(len(b),4)
    if name=='GetSystemMetrics':return back({0:800,1:600,4:22}.get(arg(1),0),1)
    if name=='CreateWindowExA':
        print('Window requested',arg(7),arg(8))
        return back(0x1000,12)
    global cursor
    if name=='ShowCursor':
        cursor+=1 if arg(1) else -1;return back(cursor,1)
    gui={'SendMessageA':4,'SetFocus':1,'UpdateWindow':1,'ShowWindow':2,'SetWindowPos':7,'DefWindowProcA':4,'ShowCursor':1}
    if name in gui:return back(1,gui[name])
    if name in ('GetComputerNameA','GetUserNameA'):
        put(arg(1),b'Mac'+bytes(1));wr(arg(2),3);return back(1,2)
    if name in ('GetCurrentDirectoryA','GetWindowsDirectoryA','GetSystemDirectoryA'):
        path=b'C:\\SWAT3'
        put(arg(2 if name=='GetCurrentDirectoryA' else 1),path+bytes(1));return back(len(path),2)
    if name=='GetModuleFileNameA':
        path=b'C:\\SWAT3\\swat.exe'
        put(arg(2),path+bytes(1));return back(len(path),3)
    if name in ('GetTickCount','timeGetTime'):
        import time
        return back(int(time.monotonic()*1000)&0x7fffffff)
    if name in ('QueryPerformanceFrequency','QueryPerformanceCounter'):
        import time
        put(arg(1),struct.pack('<Q',1000000 if name.endswith('Frequency') else time.monotonic_ns()//1000));return back(1,1)
    if name in ('InitializeCriticalSection','EnterCriticalSection','LeaveCriticalSection','DeleteCriticalSection'):return back(0,1)
    if name=='GetSystemInfo':
        put(arg(1),struct.pack('<8I2H',0,4096,65536,len(B)-1,1,1,586,65536,6,0));return back(0,1)
    if name=='GlobalMemoryStatus':
        put(arg(1),struct.pack('<8I',32,25,512<<20,384<<20,512<<20,384<<20,512<<20,384<<20));return back(0,1)
    if name=='GetVersionExA':
        put(arg(1)+4,struct.pack('<4I',5,1,2600,2)+bytes(128));return back(1,1)
    if name=='GetDriveTypeA':return back(3,1)
    if name=='GetDiskFreeSpaceA':
        for k,v in enumerate([8,512,1000000,2000000],2):wr(arg(k),v)
        return back(1,5)
    if name=='GetDC':return back(1,1)
    if name=='ReleaseDC':return back(1,2)
    if name=='GetDeviceCaps':return back({8:800,10:600,12:16,14:1}.get(arg(2),0),2)
    if name=='CoInitialize':return back(0,1)
    if name=='CoUninitialize':return back(0)
    if name=='GetKeyboardLayout':return back(0x04090409,1)
    if name=='GetCursorPos':
        x,y=screen.cursor_position(ret,*dd.mode)
        wr(arg(1),x);wr(arg(1)+4,y)
        return back(1,1)
    if name in ('GetClientRect','GetWindowRect'):put(arg(2),struct.pack('<4I',0,0,*dd.mode));return back(1,2)
    if name in ('GetKeyState','GetAsyncKeyState'):return back(0x8000 if arg(1) in screen.held or (arg(1) in (1,2) and screen.buttons&arg(1)) else 0,1)
    if name=='gethostname':
        if arg(2)<4:return back(-1,2)
        put(arg(1),b'Mac\0');return back(0,2)
    if name=='gethostbyname':
        q=0x46000
        put(q,struct.pack('<IIHHI3I',q+28,q+20,2,4,q+16,q+24,0,0x0100007f)+b'Mac\0')
        return back(q,1)
    if name=='WSAGetLastError':return back(10093)
    if name in ('htons','ntohs','htonl','ntohl'):
        size=2 if name.endswith('s') else 4
        return back(int.from_bytes(struct.pack('<I',arg(1))[:size],'big'),1)
    if name=='WSAStartup':return back(10091,2)
    if name=='WSACleanup':return back(0)
    if name=='GetModuleHandleA':return back(0 if arg(1) else 0x400000,1)
    if name=='LoadLibraryA':return back(0,1)
    if name=='GetProcAddress':return back(0,2)
    if name=='FreeLibrary':return back(1,1)
    if name in ('timeBeginPeriod','timeEndPeriod'):return back(0,1)
    if name=='CreateEventA':return back(0x2000000+call_count,4)
    global map_next
    if name=='CreateFileMappingA':
        f=files.get(arg(1))
        if not f or arg(4):return back(0,6)
        map_next+=1
        maps[map_next]=f
        return back(map_next,6)
    if name=='MapViewOfFile':
        f=maps.get(arg(1))
        if not f or arg(3):return back(0,5)
        pos=f.tell()
        size=f.seek(0,2)-arg(4)
        n=arg(5) or size
        ptr=arena.malloc(n) if 0<n<=size else 0
        if ptr:
            f.seek(arg(4));read_guest(f,ptr,n);views.add(ptr)
        f.seek(pos)
        return back(ptr,5)
    if name=='UnmapViewOfFile':
        if arg(1) not in views:return back(0,1)
        views.remove(arg(1));arena.free(arg(1));return back(1,1)
    if name=='CloseHandle':
        maps.pop(arg(1),None)
        stream=files.get(arg(1))
        if isinstance(stream,vfs.SettingsWriter):
            try:
                stream.commit()
            except OSError as exc:
                print(f"Could not save SWAT 3 settings: {exc}",file=sys.stderr)
                return back(0,1)
            files[arg(1)]=None
            stream.close()
        return back(1,1)
    if name=='SetEvent':
        sound_device.signal(arg(1))
        return back(1,1)
    if name in ('CloseHandle','ReleaseMutex'):return back(1,1)
    if name in ('WaitForSingleObject','WaitForSingleObjectEx'):return back(sound_device.wait(ret,arg(1)),2 if name=='WaitForSingleObject' else 3)
    if name in ('GetCurrentThread','GetCurrentProcess','GetCurrentThreadId'):return back(1)
    if name in ('SetPriorityClass','SetThreadPriority'):return back(1,2)
    if name in ('Sleep','OutputDebugStringA'):return back(0,1)
    if name in ('GetACP','GetOEMCP'):return back(1252)
    if name=='GetCommandLineA':return back(0x20000)
    if name=='GetSystemTimeAsFileTime':
        import time
        put(arg(1),struct.pack('<Q',time.time_ns()//100+116444736000000000));return back(0,1)
    if name=='DirectSoundCreate' or name.startswith(('SoundDevice_','SoundBuffer_')):
        return sound_device.call(name,arg,back)
    if name=='CoCreateInstance' or name.startswith('Movie'):
        return movie.call(name,ret,arg,back,wr,rd,put,B,game,sound_device.output)
    if name=='MultiByteToWideChar':
        src=string(arg(3))+bytes(1) if arg(4)==0xffffffff else bytes(B[arg(3):arg(3)+arg(4)])
        data=src.decode('cp1252','replace').encode('utf-16le')
        if arg(6):
            if len(data)>arg(6)*2:return back(0,6)
            put(arg(5),data)
        return back(len(data)//2,6)
    if name in ('HeapAlloc','HeapFree'):
        size=arg(3)
        R[4]=sp-8;wr(sp-8,ret);wr(sp-4,size)
        is_alloc=name=='HeapAlloc'
        res=run(0x62a8fc if is_alloc else 0x62a813)
        if res!=ret:return 0
        if is_alloc and R[0] and arg(2)&8:put(R[0],bytes(size))
        return back(R[0] if is_alloc else 1,3)
    if name=='HeapSize':return back((rd(arg(3)-16)&~1)-16,3)
    if name=='GetCPInfo':
        put(arg(2),struct.pack('<I',1)+b'?'+bytes(15));return back(1,2)
    if name in ('GetStringTypeW','GetStringTypeA'):
        ofs=int(name.endswith('A'))
        for i in range(arg(3+ofs)):
            x=B[arg(2+ofs)+i*(2-ofs)]
            mask=(1 if 65<=x<=90 else 2 if 97<=x<=122 else 4 if 48<=x<=57 else 0)
            put(arg(4+ofs)+2*i,struct.pack('<H',mask))
        return back(1,4+ofs)
    if name=='ResumeThread':return back(sound_device.resume_thread(arg(1)),1)
    if name=='CreateThread':
        handle=sound_device.start_thread(arg(3),arg(4),arg(6))
        if handle:return back(handle,6)
        print('thread request',hex(arg(3)))
        return back(0,6)
    if name=='GetFullPathNameA':
        path=string(arg(1))
        if not path[1:2]==b':':path=b'C:'+bytes([92])+b'SWAT3'+bytes([92])+path
        if len(path)>=arg(2):return back(len(path)+1,4)
        put(arg(3),path+bytes(1))
        if arg(4):wr(arg(4),arg(3)+path.rfind(bytes([92]))+1)
        return back(len(path),4)
    def callback(fn,*args,callee_cleans=True):
        save=list(R)
        R[4]=sp-4*(len(args)+1)
        for k,x in enumerate((0xdead2000,)+args):wr(R[4]+k*4,x)
        pc=run(fn)
        expected_sp=sp if callee_cleans else sp-4*len(args)
        if pc!=0xdead2000 or R[4]!=expected_sp:raise RuntimeError('callback failure')
        x=R[0];R[:]=save
        return x
    if name=='DirectDrawEnumerateA':
        put(0x42000,b'Apple Silicon RGB565'+bytes(1))
        callback(arg(1),0,0x42000,0x42000,arg(2))
        return back(0,2)
    if name=='DirectDrawCreate':wr(arg(2),0x41000);return back(0,3)
    if name.startswith(('D3_','DEV_','VP_','TEX_')):
        return d3d.call(name,arg,back,wr,rd,put,callback,B)
    if name=='DD1_3':return back(0,2)
    if name=='DD1_8':return back(0,3)
    if name=='DD1_0':
        ptr=arg(1)+4
        w,h,start,_=dd.surfaces[arg(1)]
        wr(ptr+4,start);wr(ptr+8,w|(h<<16)|(int(d3d.formats.get(arg(1),0))<<31))
        wr(ptr,0x47300);wr(arg(3),ptr);dd.refs[arg(1)]+=1
        return back(0,3)
    if name=='DD0_0':
        if rd(arg(2))==0xbb223240:wr(arg(3),0x48000);return back(0,3)
        if rd(arg(2))==0x9c59509a:wr(arg(3),0x41000);return back(0,3)
        wr(arg(3),0);return back(0x80004002,3)
    if name=='DD1_2':return back(dd.release(arg(1)),1)
    if name=='DD1_1':
        dd.refs[arg(1)]+=1
        return back(dd.refs[arg(1)],1)
    if name in ('DD0_2','DD0_1'):return back(1,1)
    if name=='DD0_27':
        put(arg(2),bytes(1064));put(arg(2),b'SWAT3 ARM64')
        wr(arg(2)+1048,0x1001);return back(0,3)
    if name=='DD0_8':
        for w,h in dd.DISPLAY_MODES:
            dd.desc(wr,put,0x43000,w,h)
            if not callback(arg(5),0x43000,arg(4)):break
        return back(0,5)
    if name=='DD0_12':dd.desc(wr,put,arg(2),800,600);return back(0,2)
    if name=='DD0_11':
        for pcap in (arg(2),arg(3)):
            if pcap:wr(pcap+4,rd(pcap+4)|1)
        return back(0,3)
    if name=='DD0_20':return back(0,3)
    if name=='DD0_21':dd.mode=(arg(2),arg(3));return back(0,6)
    if name in ('SetRect','SetRectEmpty','OffsetRect','InflateRect','IntersectRect','IsRectEmpty','PtInRect'):
        def rect(p):return list(struct.unpack_from('<4i',B,p))
        def signed(i):return C.c_int32(arg(i)).value
        def nonempty(v):return v[0]<v[2] and v[1]<v[3]
        q=arg(1);v=rect(q);res=1
        if name=='IsRectEmpty':return back(not nonempty(v),1)
        if name=='PtInRect':return back(v[0]<=signed(2)<v[2] and v[1]<=signed(3)<v[3],3)
        if name=='SetRect':v=[signed(i) for i in range(2,6)];n=5
        elif name=='SetRectEmpty':v=[0]*4;n=1
        elif name=='IntersectRect':
            l,r=rect(arg(2)),rect(arg(3));n=3
            v=[(max if k<2 else min)(l[k],r[k]) for k in range(4)]
            if not nonempty(v):v=[0]*4;res=0
        else:
            n=3
            v=[x+(-1 if k<2 and name=='InflateRect' else 1)*signed(2+k%2) for k,x in enumerate(v)]
        for k,x in enumerate(v):wr(q+k*4,x)
        return back(res,n)
    if name=='SetCursorPos':
        screen.set_cursor_position(C.c_int32(arg(1)).value,C.c_int32(arg(2)).value)
        return back(1,2)
    if name in ('ScreenToClient','ClientToScreen','ValidateRect'):return back(1,2)
    if name=='WaitMessage':
        sound_device.run_workers(callback)
        screen.pump()
        return back(1)
    if name=='PeekMessageA':
        sound_device.run_workers(callback)
        return back(screen.peek(arg,wr),5)
    if name=='TranslateMessage':return back(0,1)
    if name=='TranslateAcceleratorA':return back(0,3)
    if name=='DispatchMessageA':
        args=[rd(arg(1)+4*k) for k in range(4)]
        if args[1]!=512:print('dispatch',hex(args[1]))
        return back(callback(wndproc,*args) if args[0] else 0,1)
    if name=='DD0_6':
        surface=dd.create(rd,wr,arg(2))
        d3d.formats[surface]=bool(rd(arg(2)+4)&4096 and rd(arg(2)+76)&1)
        wr(arg(3),surface);return back(0 if surface else 0x80070057,4)
    if name in ('DD1_22','DD1_25'):
        w,h,b,c=dd.surfaces[arg(1)]
        out=arg(2 if name=='DD1_22' else 3)
        if name=='DD1_25' and arg(2):b+=2*(rd(arg(2))+w*rd(arg(2)+4))
        dd.desc(wr,put,out,w,h,b);wr(out+104,c)
        return back(0,2 if name=='DD1_22' else 5)
    if name=='DD1_21':
        dd.desc(wr,put,0x43000,*dd.mode);put(arg(2),B[0x43000+72:0x43000+104]);return back(0,2)
    if name=='DD1_12':
        w,h,b,c=dd.surfaces[arg(1)]
        dd.desc(wr,put,0x43000,w,h);wr(0x43000+104,4)
        if arg(1) not in dd.attachments:
            dd.attachments[arg(1)]=dd.create(rd,wr,0x43000)
        child=dd.attachments[arg(1)]
        dd.refs[child]+=1
        wr(arg(3),child);return back(0,3)
    if name=='DD1_29':
        if arg(3):dd.keys[arg(1)]=(rd(arg(3)),rd(arg(3)+4))
        else:dd.keys.pop(arg(1),None)
        return back(0,3)
    if name in ('DD1_32','DD1_24','DD1_27','DD1_29','DD0_19','DD0_22','DD1_26'):
        return back(0,{'DD1_26':2,'DD1_32':2,'DD1_29':3,'DD0_22':3}.get(name,1))
    if name=='IsWindow':return back(arg(1)==0x1000,1)
    if name=='SetWindowTextA':return back(1,2)
    if name=='GetMenu':return back(0,1)
    if name=='GetCommandLineA':return back(0x20000)
    if name=='GetStdHandle':return back(0xffffffff,1)
    if name=='SetUnhandledExceptionFilter':return back(0,1)
    if name=='GetFileType':return back(1,1)
    if name in ('DD1_5','DD1_7'):
        status=dd.blit(B,rd,arg,name=='DD1_7')
        if not status:screen.present(M,dd.surfaces[arg(1)])
        return back(status,6)
    if name=='DD1_11':
        primary=dd.surfaces[arg(1)]
        other=dd.surfaces.get(dd.attachments.get(arg(1)))
        if other:
            w,h,d,_=primary;s=other[2];n=2*w*h
            B[d:d+n],B[s:s+n]=B[s:s+n],B[d:d+n]
            screen.present(M,primary)
        return back(0,3)
    if name=='CreateDialogParamA':
        print('dialog',hex(arg(2)),hex(arg(4)))
        return back(0x1001,5)
    if name=='SendDlgItemMessageA':return back(0,5)
    if name=='DestroyWindow':return back(1,1)
    if name=='SetCapture':return back(0,1)
    if name=='ReleaseCapture':return back(1)
    if name=='GetPrivateProfileStringA':
        print('PROFILE',hex(ret))
        import configparser
        config=configparser.ConfigParser(interpolation=None,strict=False)
        ini=vfs.resolve(game,b'Swat.ini')
        if ini:config.read(ini,encoding='cp1252')
        section=string(arg(1)).decode('cp1252')
        match=next((x for x in config.sections() if x.lower()==section.lower()),section)
        val=config.get(match,string(arg(2)).decode('cp1252'),fallback=string(arg(3)).decode('cp1252')).encode('cp1252')[:arg(5)-1]
        val=vfs.resource_paths(game,section,string(arg(2)),val)[:max(0,arg(5)-1)]
        if arg(5):put(arg(4),val+bytes(1))
        return back(len(val),6)
    global err
    if name=='TlsAlloc':return back(len(tls)+1)
    if name=='TlsSetValue':tls[arg(1)]=arg(2);return back(1,2)
    if name=='TlsGetValue':return back(tls.get(arg(1),0),1)
    if name=='SetLastError':err=arg(1);return back(0,1)
    if name=="SetEnvironmentVariableA":
        k=string(arg(1)).upper()
        if arg(2):environment[k]=string(arg(2))
        else:environment.pop(k,None)
        return back(1,2)
    if name=="GetEnvironmentVariableA":
        val=environment.get(string(arg(1)).upper())
        if val is None:err=203;return back(0,3)
        if len(val)>=arg(3):return back(len(val)+1,3)
        put(arg(2),val+b"\0");return back(len(val),3)
    if name=='SetCurrentDirectoryA':return back(1,1)
    if name in ('GetLocalTime','GetSystemTime'):
        import datetime
        t=datetime.datetime.now()
        put(arg(1),struct.pack('<8H',t.year,t.month,(t.weekday()+1)%7,t.day,t.hour,t.minute,t.second,t.microsecond//1000));return back(0,1)
    if name in ('FindFirstFileA','FindNextFileA'):
        first=name=='FindFirstFileA'
        h=0x10000+len(finders) if first else arg(1)
        if first:finders[h]=vfs.matches(game,string(arg(1)))
        x=next(finders[h],None)
        if not x:
            err=2 if first else 18;return back(-1 if first else 0,2)
        q=arg(2);put(q,bytes(320));wr(q,16 if x.is_dir() else 32)
        wr(q+32,x.stat().st_size);put(q+44,x.name.encode('cp1252','replace')[:259])
        return back(h if first else 1,2)
    if name=='FindClose':return back(1,1)
    if name=='DeleteFileA':
        if vfs.overlay.pop(vfs.relative(string(arg(1))),None) is None:
            err=2;return back(0,1)
        return back(1,1)
    if name=='CreateFileA':
        stream,err=vfs.open_virtual(game,string(arg(1)),arg(2),arg(5))
        if stream is None:return back(-1,7)
        h=0x20000+len(files);files[h]=stream
        return back(h,7)
    if name=='SetEndOfFile':
        f=files.get(arg(1))
        if not f or not f.writable():return back(0,1)
        f.truncate();return back(1,1)
    if name=='GetFileSize':
        f=files[arg(1)];pos=f.tell();n=f.seek(0,2);f.seek(pos)
        if arg(2):wr(arg(2),0)
        return back(n,2)
    if name=='SetFilePointer':return back(files[arg(1)].seek(C.c_int32(arg(2)).value,arg(4)),4)
    if name=='ReadFile':
        count=read_guest(files[arg(1)],arg(2),arg(3))
        wr(arg(4),count);return back(1,5)
    if name=='WriteFile':
        f=files.get(arg(1))
        n=arg(3)
        if f:
            if not f.writable() or arg(2)+n>len(B):return back(0,5)
            n=f.write(B[arg(2):arg(2)+n])
        if arg(4):wr(arg(4),n)
        return back(1,5)
    if name=='DD0_10':return back(0,1)
    if name=='DD0_23':
        if arg(3):wr(arg(3),32<<20)
        if arg(4):wr(arg(4),16<<20)
        return back(0,4)
    if name=='DD1_14':put(arg(2),bytes(16));wr(arg(2),dd.surfaces[arg(1)][3]);return back(0,2)
    if name in ('DD1_17','CreateFontA','SelectObject','SetTextColor','TextOutA','GetTextExtentPoint32A'):
        return screen.gdi(name,arg,back,wr,B,M,dd.surfaces)
    if name=='DD1_18':wr(arg(2),0x1111);return back(0,2)
    if name=='DD1_28':return back(0,2)
    if name=='GetDC':return back(0x1111,1)
    if name in ('SetBkMode','SetBkColor'):return back(1,2)
    if name=='PostQuitMessage':
        screen.events.append((0x12,arg(1),0))
        return back(0,1)
    if name in ('DrawMenuBar','RedrawWindow','SetForegroundWindow','BringWindowToTop','SetCursor'):
        return back(1,4 if name=='RedrawWindow' else 1)
    if name=='CreateDirectoryA':return back(1,2)
    if name=='GetEnvironmentStringsW':return back(0x22000)
    if name in ('FreeEnvironmentStringsW','FreeEnvironmentStringsA'):return back(1,1)
    if name=='GetTimeZoneInformation':put(arg(1),bytes(172));return back(0,1)
    if name=='GetStartupInfoA':put(arg(1),bytes(68));wr(arg(1),68);return back(0,1)
    if name=='SetHandleCount':return back(arg(1),1)
    if name=='FlushFileBuffers':return back(1,1)
    if name=='GetStdHandle':return back(0xffffffff,1)
    if name=='SetStdHandle':return back(1,2)
    if name=='GetFileType':return back(1,1)
    if name in ('FileTimeToLocalFileTime','LocalFileTimeToFileTime'):
        put(arg(2),B[arg(1):arg(1)+8]);return back(1,2)
    if name=='FileTimeToSystemTime':
        put(arg(2),struct.pack('<8H',2001,1,1,1,1,1,1,0));return back(1,2)
    if a==0x5b9130:return back(0x80000000+arg(1) if arg(1)<=6 else 0,1)
    if name in ('RegOpenKeyExA','RegCreateKeyExA'):
        path=string(arg(2)).lower()
        create=name=='RegCreateKeyExA'
        if path not in registry and not create:return back(2,5)
        fresh=path not in registry
        registry.setdefault(path,{})
        h=len(handles)+100
        handles[h]=path
        wr(arg(8 if create else 5),h)
        if create and arg(9):wr(arg(9),1 if fresh else 2)
        return back(0,9 if create else 5)
    if name=='RegSetValueExA':
        registry[keypath(arg(1))][string(arg(2)).lower()]=(arg(4),bytes(B[arg(5):arg(5)+arg(6)]))
        return back(0,6)
    if name=='RegQueryValueExA':
        v=registry.get(keypath(arg(1)),{}).get(string(arg(2)).lower())
        if not v:return back(2,6)
        typ,b=v
        if arg(4):wr(arg(4),typ)
        if arg(5):
            if rd(arg(6))<len(b):return back(234,6)
            put(arg(5),b)
        wr(arg(6),len(b))
        return back(0,6)
    if name=='GetDlgItem':return back(arg(2),2)
    if name=='GetWindowTextA':
        b=fields[arg(1)][:arg(3)-1]
        put(arg(2),b+bytes(1))
        return back(len(b),3)
    if name=='MessageBoxA':
        if ret==0x557069 and fields and not any(x.lower() in string(arg(2)).lower() for x in fields.values()):print('ERROR',string(arg(2))[:150])
        print('message origin',hex(ret));print({0x695d10:'Registry unavailable',0x695d2c:'Invalid key value'}.get(arg(2),'message omitted'))
        return back(1,4)
    if name=='IsCharAlphaNumericA':return back(chr(arg(1)&255).isalnum(),1)
    if a==0x62ab18 and string(arg(2))==b'%s%s%s%s%s':
        b=b''.join(string(arg(i)) for i in range(3,8))
        put(arg(1),b+bytes(1));return back(len(b))
    if a==0x62a3d3 and arg(1) and not string(arg(1)):return back(0)

    if name=='RegCloseKey':return back(0,1)
    if a==0x62a776:exits.append(arg(1));return back(0)
    if a in (0x62b510,0x62e0c0):
        d,s,n=arg(1),arg(2),arg(3)
        assert s+n<=len(B)
        put(d,B[s:s+n]);return back(d)
    if a==0x62b850:
        d,s,n=arg(1),arg(2),arg(3)
        put(d,string(s)[:n].ljust(n,b'\0'));return back(d)
    if name=='HeapCreate':return back(R[30],3)
    if name=='GetVersion':return back(0x0a280105)
    if name=='CreateMutexA':
        print('mutex',string(arg(3)));return back(1,3)
    if name=='GetLastError':return back(183 if '--duplicate' in sys.argv else err)
    if name=='FindWindowA':return back(0,2)
    if name=='DialogBoxParamA':
        import dialog,getpass,json,subprocess
        data=dialog.resource(p,arg(2))
        print('RT_DIALOG',arg(2),data['title'],len(data['controls']))
        def send(msg,wp):
            R[4]=sp-20
            for k,x in enumerate([0xdead1000,0x1234,msg,wp,0]):wr(R[4]+k*4,x)
            assert run(arg(4))==0xdead1000 and R[4]==sp
        send(0x110,0)
        if '--window' in sys.argv:
            subprocess.run(['./window'],input=json.dumps(data).encode(),timeout=8,check=True)
            print('AppKit visible, 9 controls, Cancel')
        if '--local' in sys.argv and not fields:
            print('LOCAL_INPUT',flush=True)
            from keyfile import key_path, payload, save, segments
            keyfile = key_path(exe.parent)
            if '--pipe' in sys.argv:
                fields.update(zip((1043,1048,1049,1050,1051),segments(sys.stdin.buffer.read())))
                send(0x111,1)
                if not ended:send(0x111,2)
            else:
                saved = keyfile.exists() or keyfile.is_symlink()
                while not ended:
                    if saved:
                        saved = False
                        try:
                            parts = segments(payload(keyfile))
                        except (OSError,ValueError):
                            print('Could not read the saved CD key.',flush=True)
                        else:
                            fields.update(zip((1043,1048,1049,1050,1051),parts))
                            send(0x111,1)
                        if not ended:fields.clear()
                        continue
                    try:
                        if PORTABLE:
                            import warnings
                            with warnings.catch_warnings():
                                warnings.simplefilter("error", getpass.GetPassWarning)
                                value = getpass.getpass("SWAT 3 CD key (five groups separated by hyphens): ")
                            data = json.dumps(value.strip().split("-"))
                        else:
                            result = subprocess.run(['./local'], stdout=subprocess.PIPE)
                            if result.returncode:
                                send(0x111,2)
                                break
                            data = result.stdout
                        parts = segments(data)
                    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
                        send(0x111,2)
                        break
                    except (ValueError,UnicodeError):
                        print('Enter five groups of four letters or digits.',flush=True)
                        continue
                    fields.update(zip((1043,1048,1049,1050,1051),parts))
                    send(0x111,1)
                    if ended and ended[-1]==1:
                        try:
                            save(keyfile,parts)
                        except OSError:
                            print('Could not save the CD key for next time.',flush=True)
                    elif not ended:
                        fields.clear()
        else:send(0x111,2)
        if not ended:raise RuntimeError('dialog still active')

        return back(ended.pop(),5)
    if name=='EndDialog':
        ended.append(arg(2))
        return back(1,2)
    if name in ('InterlockedIncrement','InterlockedDecrement'):
        d=arg(1);wr(d,rd(d)+(1 if name.endswith('Increment') else -1));return back(rd(d),1)
    f=getattr(lib,f'f{a:x}',None) or getattr(extra,f'f{a:x}',None)
    if not f:
        if a in names:return original(a)
        print('STOP',hex(a),name);R[9]=a;return 0
    f.argtypes=[C.c_void_p,C.c_void_p];f.restype=C.c_uint32
    return f(M,R)
@C.CFUNCTYPE(C.c_uint32,C.c_uint32)
def invoke(a):
    try:return run(a)
    except BaseException:
        for entry in traceback.extract_tb(sys.exc_info()[2]):print(Path(entry.filename).name,entry.lineno,entry.name)
        print('Exception',type(sys.exc_info()[1]).__name__,hex(a));R[9]=a;return 0
lib.bind_start(invoke);extra.bind_start(invoke)
if '--pe' in sys.argv:
    R[4]=0x300000
    wr(R[4],0xdead0000)
    result=run(p.OPTIONAL_HEADER.ImageBase+p.OPTIONAL_HEADER.AddressOfEntryPoint)
    print('PE result',hex(result),'stop',hex(R[9]))
    sys.exit(2 if R[9] else 0)
constructors=[0x62a48f,0x62ec5c,0x6339c7,0x62da76]+[rd(i) for i in range(0x694004,0x694aec,4)]
assert len(constructors)==702 and all(0x401000<=a<0x65d000 for a in constructors)
R[4]=0x300000
wr(R[4],0xdead0000)
stub=0x100000
for k,addr in enumerate(constructors):
    put(stub+5*k,bytes([232])+struct.pack('<i',addr-stub-5*k-5))
B[stub+5*len(constructors)]=195
if original(stub)!=0xdead0000:sys.exit(2)
print('constructors complete',len(constructors))
for addr,args in [(0x4034d0,[0x400000,0,0x20000,1])]:
    R[4]=0x300000
    for i,x in enumerate([0xdead0000]+args):wr(R[4]+4*i,x)
    result=run(addr)
    print('RESULT',hex(addr),result==0xdead0000,'stop',hex(R[9]))
    if result!=0xdead0000:sys.exit(2)

print('WinMain returned',call_count)
