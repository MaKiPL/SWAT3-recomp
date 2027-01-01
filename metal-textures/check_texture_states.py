"""Verify lightmap multiplication, bilinear filtering and clamping on CPU and GPU."""
import ctypes as C
from pathlib import Path

class Vertex(C.Structure):
    _fields_=[(name,C.c_float) for name in ("x","y","z","q")]+[
        ("color",C.c_uint32),("specular",C.c_uint32),("u",C.c_float),("v",C.c_float)
    ]

class Triangle(C.Structure):
    _fields_=[(name,Vertex) for name in ("a","b","c")]+[
        (name,C.c_uint32) for name in ("flags","texture","tw","th")
    ]

location=Path(__file__).resolve().parent
raster=C.CDLL(str(location/"raster-metal-exact.dylib"))
raster.configure_raster.argtypes=[C.c_char_p]
assert raster.configure_raster(bytes(location/"raster.metal"))==0
raster.raster_metal_batch.argtypes=[
    C.POINTER(C.c_uint16),C.POINTER(C.c_float),C.c_uint32,C.c_uint32,
    C.POINTER(Triangle),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t
]
raster.triangles.argtypes=[
    C.POINTER(C.c_uint16),C.POINTER(C.c_float),C.c_int,C.c_int,
    C.POINTER(Vertex),C.c_int,C.POINTER(C.c_uint16),C.c_int,C.c_int,
    C.POINTER(C.c_uint16),C.c_int,C.c_int,C.c_int
]
raster.triangles.restype=None
PIXELS=16

def render(uv,format_flags,texture,source,target,expected):
    vertices=(Vertex*3)(*(Vertex(x,y,.5,1,source,0,uv,.5) for x,y in ((0,0),(4,0),(0,4))))
    triangles=(Triangle*1)(Triangle(*vertices,format_flags,0,len(texture),1 if texture else 0))
    tex=(C.c_uint16*len(texture))(*texture)
    available=tex if texture else None
    depth=(C.c_float*PIXELS)(*([1]*PIXELS))
    pixels=(C.c_uint16*PIXELS)(*([target]*PIXELS))
    raster.triangles(pixels,depth,4,4,vertices,3,None,3,4,available,len(texture),1 if texture else 0,format_flags)
    assert pixels[0]==expected,(hex(pixels[0]),hex(expected),format_flags)
    cpu_colors=bytes(pixels)
    pixels[:]=[target]*PIXELS
    assert raster.raster_metal_batch(pixels,depth,4,4,triangles,1,available,len(texture))==0
    assert bytes(pixels)==cpu_colors,(pixels[0],format_flags)

render(.5,0,(0xffff,0x0000),0xffffffff,0,0)
render(.5,32|64,(0xffff,0x0000),0xffffffff,0,0x7bef)
render(1.25,0,(0xf800,0x001f),0xffffffff,0,0xf800)
render(1.25,1<<7,(0xf800,0x001f),0xffffffff,0,0x001f)
render(.5,16|(1<<11)|(3<<15),(),0xff808080,0xf800,0x8000)
render(.5,16|(2<<11)|(2<<15),(),0xfff80000,0xf800,0xf800)
render(.5,4|8|(1<<20),(0x0fff,),0xffffffff,0,0xffff)
print("7 zgodnych przypadków CPU/Metal: filtrowanie, adresowanie, alpha i mieszanie warstw")
