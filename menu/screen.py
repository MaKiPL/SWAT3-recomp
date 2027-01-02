import atexit
import os
import ctypes as C,time
import dd
from pathlib import Path
from collections import deque
from native import PORTABLE, runtime_library
lib=C.CDLL(str(Path(runtime_library('display')).resolve()))
if PORTABLE:
    lib.load_display_font.argtypes = [C.c_char_p, C.c_long]
    atexit.register(lib.shutdown_display)
    font_data = Path(os.environ["SWAT3_FONT"]).read_bytes()
    if lib.load_display_font(font_data, len(font_data)):
        raise RuntimeError("Cannot load SWAT3_FONT")
lib.frame.argtypes=[C.c_void_p,C.c_int,C.c_int]
lib.set_relative_mouse.argtypes=[C.c_int,C.c_int,C.c_int]
lib.set_relative_mouse.restype=C.c_int
lib.read_relative_mouse.argtypes=[C.POINTER(C.c_int)]
lib.read_relative_mouse.restype=None
camera_position=(C.c_int*2)()
atexit.register(lib.set_relative_mouse,0,0,0)

# Return addresses of GetCursorPos in the three gameplay camera controllers.
CAMERA_CURSOR_READS = {0x4958cc, 0x49701a, 0x49bc77}
MENU_CURSOR_READ = 0x54c16e

def cursor_position(caller,width,height):
    global x,y
    if not os.getenv('SWAT_ISOLATE'):
        if caller == MENU_CURSOR_READ:
            lib.set_relative_mouse(0,0,0)
        elif caller in CAMERA_CURSOR_READS:
            center_x,center_y=width//2,height//2
            if lib.set_relative_mouse(1,center_x,center_y):
                lib.read_relative_mouse(camera_position)
                x,y=camera_position
            else:
                x,y=center_x,center_y
    return x,y

def set_cursor_position(px,py):
    global x,y
    x,y=px,py

events=deque([(28,1,0),(6,1,0),(7,0,0)])
x,y,buttons=320,240,0
frames=0
mission_frames=0
moves={30:(38,72),55:(40,80),80:(37,75),105:(68,32),130:(65,30)}
held=set()
def present(memory,surface):
    global frames,mission_frames
    w,h,p,c=surface
    if not c&512:return
    result=lib.frame(C.addressof(memory)+p,w,h)
    if result<0:raise RuntimeError('Cannot present the game frame')
    if not result:
        # Keep processing focus and input while Metal has no drawable.
        pump()
        return
    frames+=1
    if os.getenv('SWAT_ISOLATE') and (w,h)==dd.mode:
        import d3d
        draws=d3d.raster.count_draws()
        if draws>5000:
            mission_frames+=1
            if mission_frames in (30,55,80,105,130):script[frames]=[(256,*moves[mission_frames])]
            if mission_frames-15 in moves:script[frames]=[(257,*moves[mission_frames-15])]
            if mission_frames%5==0 and mission_frames<=150:
                print("sample",mission_frames,draws,x,y,time.monotonic())
                print("cpu_raster",mission_frames,d3d.raster.draw_seconds())
                capture(memory,w,h,p,'walk'+str(mission_frames))
    if os.getenv("SWAT_PROBE"):
        path=Path('../../../work/probe.txt')
        if frames%5==0 and path.exists():
            cmd=path.read_text().strip()
            if cmd:
                path.unlink()
                if cmd=='quit':events.append((18,0,0))
                elif cmd.startswith('key '):
                    _,vk,scan,span=cmd.split()
                    script[frames]=[(256,int(vk),int(scan))]
                    script[frames+int(span)]=[(257,int(vk),int(scan))]
                elif cmd!='capture':
                    px,py=map(int,cmd.split())
                    for delay,m in [(0,512),(5,513),(10,514)]:
                        script[frames+delay]=[(m,px,py)]
                script.setdefault(frames+35,[])
        if frames%50==0 or frames in script:capture(memory,w,h,p,'latest')
    if script:scripted_input(frames)
    if __import__("os").getenv("SWAT_CAPTURE") and (frames in (1,5,10,20,40,60,90,120,180,240,360) or frames%300==0 and frames<=3000):capture(memory,w,h,p,frames)
    if frames in (1,10,100) or frames%500==0:print('frame',frames,w,h)
    pump()
def pump_audio():
    pass

def pump():
    global x,y,buttons
    pump_audio()
    out=(C.c_int*3)()
    for _ in range(64):
        result=lib.poll_event(out)
        if result<0:
            events.append((18,0,0));break
        if not result:break
        msg,w,l=out
        if os.getenv("SWAT_ISOLATE") and mission_frames<155:continue
        if PORTABLE and msg == 8:
            events.extend((257, key, C.c_int(0xc0000001).value) for key in sorted(held))
            held.clear()
            buttons = 0
            continue
        if msg==256:held.add(w)
        if msg==257:held.discard(w)
        if msg>=512:
            x,y,buttons=C.c_int16(l&65535).value,C.c_int16(l>>16).value,w
            if msg==512 and events and events[-1][0]==512:events.pop()
        events.append(tuple(out))
def peek(arg,wr):
    pump()
    for i,(m,w,l) in enumerate(events):
        if m!=18 and (arg(3) or arg(4)) and not arg(3)<=m<=arg(4):continue
        for k,v in enumerate((0 if m==18 else 4096,m,w,l,int(time.monotonic()*1000),x,y)):wr(arg(1)+4*k,v)
        if arg(5)&1:del events[i]
        return 1
    return 0
fonts={1:14}
contexts={}
def gdi(name,arg,back,wr,B,M,surfaces):
    if name=='DD1_17':
        dc=arg(1)+0x100000
        contexts[dc]=[arg(1),1,0xffffff]
        wr(arg(2),dc)
        return back(0,2)
    if name=='CreateFontA':
        handle=1+len(fonts)
        fonts[handle]=min(128,abs(C.c_int(arg(1)).value) or 14)
        return back(handle,14)
    surface,font,color=state=contexts.setdefault(arg(1),[0,1,0xffffff])
    if name=='SelectObject':
        state[1]=arg(2)
        return back(font,2)
    if name=='SetTextColor':
        state[2]=arg(2)
        return back(color,2)
    draw=name=='TextOutA'
    p,n=(arg(4),arg(5)) if draw else (arg(2),arg(3))
    w,h,addr,_=surfaces.get(surface,(0,0,0,0))
    extent=(C.c_int*2)()
    ok=lib.draw_text(C.c_void_p(C.addressof(M)+addr if draw and addr else 0),w,h,arg(2),arg(3),bytes(B[p:p+n]),n,fonts.get(font,14),color,extent)
    if not draw:wr(arg(4),extent[0]);wr(arg(4)+4,extent[1])
    return back(ok,5 if draw else 4)

def capture(memory,w,h,p,number):
    from pathlib import Path
    root=Path('../../../work/menu-frames')
    root.mkdir(exist_ok=True,mode=0o700)
    data=C.string_at(C.addressof(memory)+p,2*w*h)
    (root/f'{number}-{w}x{h}.rgb565').write_bytes(data)

# Reproducible tests through the same message queue used by AppKit.
def scripted_input(frame):
    global x,y,buttons
    for m,px,py in script.get(frame,[]):
        if m in (256,257):
            (held.add if m==256 else held.discard)(px)
            events.append((m,px,1|(py<<16)|(0xc0000000 if m==257 else 0)))
            print('test key',frame,m,px)
            continue
        x,y=px,py
        buttons=int(m==513)
        events.append((m,buttons,x|(y<<16)))
        print('test input',frame,m,x,y)
script={}
for item in os.getenv('SWAT_TEST_EVENTS','').split():
    f,m,px,py=map(int,item.split(','))
    assert m in (256,257,512,513,514) and 0<=px<800 and 0<=py<600
    script.setdefault(f,[]).append((m,px,py))
