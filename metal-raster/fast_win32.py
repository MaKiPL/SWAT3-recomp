"""Shared state for the optional native TLS and LastError handlers."""
import ctypes as C
import os
from pathlib import Path
import sys
from unicorn import UcError

operations={"GetLastError":0,"SetLastError":1,"TlsGetValue":2}
misc_operations={"SetRect":5,"IntersectRect":6,"InitializeCriticalSection":7,
                 "EnterCriticalSection":7,"LeaveCriticalSection":7,"DeleteCriticalSection":7,
                 "DEV_40":8}
Lookup=C.CFUNCTYPE(C.c_uint32,C.c_uint32)


class FastCall(C.Structure):
    _fields_=[
        ("memory",C.c_void_p),("size",C.c_uint32),("error",C.POINTER(C.c_uint32)),
        ("tls",C.POINTER(C.c_uint32)),("tls_count",C.c_uint32),("lookup",Lookup),
        ("operation",C.c_uint32),
    ]


from native import PORTABLE, runtime_library

lib=C.CDLL(str(Path(__file__).with_name(runtime_library("fast_win32"))))
if PORTABLE:
    from unicorn_api import bind_unicorn
    bind_unicorn(lib)
lib.attach_fast_call.argtypes=[C.c_void_p,C.POINTER(C.c_size_t),C.c_uint64,C.POINTER(FastCall)]
lib.register_fast_call.argtypes=[C.c_uint64,C.POINTER(FastCall)]
lib.register_fast_call.restype=C.c_int
if hasattr(lib, "fast_tick_count"):
    operations.update({"GetTickCount": 9, "timeGetTime": 9})
last_error=C.c_uint32()
tls_values=(C.c_uint32*4096)()
lookup=None


def attach(cpu,memory,imports):
    entries={}
    candidates={address: operations[name] for address,name in imports.items()
                if name in operations and not (name=="GetLastError" and "--duplicate" in sys.argv)}
    if os.getenv("SWAT_FAST_MISC")=="1":
        candidates.update({address:misc_operations[name] for address,name in imports.items()
                           if name in misc_operations})
    if os.getenv("SWAT_CRT_TLS")=="1":
        candidates.update({0x62ecc3:3,0x62a3d3:4})
    for address,operation in candidates.items():
        entry=FastCall(C.addressof(memory),len(memory),C.pointer(last_error),
                       tls_values,len(tls_values),lookup,operation)
        hook=C.c_size_t()
        status=lib.attach_fast_call(cpu._uch,C.byref(hook),address,C.byref(entry))
        if status:
            raise UcError(status)
        if lib.register_fast_call(address,C.byref(entry)):
            raise RuntimeError("The native Win32 dispatch table is full")
        entries[address]=entry
    return entries


def patch_source(source):
    substitutions={
        "err=0; map_next":"err_shadow.value=0; map_next",
        "    global err\n":"",
        "if name=='TlsSetValue':tls[arg(1)]=arg(2);return back(1,2)":
        """if name=='TlsSetValue':
        key,value=arg(1),arg(2)
        tls[key]=value
        if key<len(tls_shadow):
            tls_shadow[key]=value
        return back(1,2)""",
        "err=arg(1);return back":"err_shadow.value=arg(1);return back",
        "err=203;return back":"err_shadow.value=203;return back",
        "err=2 if first else 18;return back":"err_shadow.value=2 if first else 18;return back",
        "err=2;return back":"err_shadow.value=2;return back",
        "stream,err=vfs.open_virtual":"stream,err_shadow.value=vfs.open_virtual",
        "else err)":"else err_shadow.value)",
        "lib.bind_start(invoke);extra.bind_start(invoke)":
            "lib.bind_start(invoke);extra.bind_start(invoke)\nfast_win32.lookup=fast_win32.Lookup(lambda key:tls.get(key,0))",
    }
    for old,new in substitutions.items():
        if source.count(old)!=1:
            raise RuntimeError(f"The reference Win32 setup has changed at {old}")
        source=source.replace(old,new)
    return source
