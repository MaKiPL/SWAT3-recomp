"""Measure both raster cores on the same synthetic frame and compare buffers."""
import ctypes as C
from pathlib import Path
from random import Random
import sys
import timeit

class Vertex(C.Structure):
    _fields_ = [(name,C.c_float) for name in ('x','y','z','q')] + [
        ('color',C.c_uint32), ('specular',C.c_uint32), ('u',C.c_float), ('v',C.c_float)]

class Triangle(C.Structure):
    _fields_ = [(name,Vertex) for name in ('a','b','c')] + [
        (name,C.c_uint32) for name in ('flags','texture','tw','th')]

root=Path(__file__).resolve().parent
raster= C.CDLL(str(root/'metal_raster.dylib'))
raster.configure_raster.argtypes = [C.c_char_p]
assert raster.configure_raster(bytes(root/'raster.metal')) == 0
gpu=raster.raster_metal_batch
gpu.argtypes=[C.POINTER(C.c_uint16),C.POINTER(C.c_float),C.c_uint32,C.c_uint32,
              C.POINTER(Triangle),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t]
cpu=C.CDLL(str(Path(sys.argv[1]).resolve())).triangles
cpu.argtypes=[C.POINTER(C.c_uint16),C.POINTER(C.c_float),C.c_int,C.c_int,
              C.POINTER(Vertex),C.c_int,C.POINTER(C.c_uint16),C.c_int,C.c_int,
              C.POINTER(C.c_uint16),C.c_int,C.c_int,C.c_int]
cpu.restype=None

width,height=640,480
count=width*height
rng=Random(2343)
texture=(C.c_uint16*1024)(*(rng.randrange(65536) for _ in range(1024)))
base_pixels=(C.c_uint16*count)(*([0x19a6]*count))
base_depth=(C.c_float*count)(*([1]*count))
out_pixels=(C.c_uint16*count)()
out_depth=(C.c_float*count)()

def generate(num, flags, radius, textured):
    vertices=[]
    for _ in range(num):
        x=rng.uniform(-radius,width+radius)
        y=rng.uniform(-radius,height+radius)
        for _ in range(3):
            vertices.append(Vertex(x+rng.uniform(-radius,radius),y+rng.uniform(-radius,radius),
                rng.random(),rng.uniform(.5,2),rng.getrandbits(32),0,
                rng.uniform(-1,2),rng.uniform(-1,2)))
    packed=(Vertex*len(vertices))(*vertices)
    triangles=(Triangle*num)(*(Triangle(*vertices[i:i+3],flags,0,
        32 if textured else 0,32 if textured else 0) for i in range(0,len(vertices),3)))
    def prepare():
        C.memmove(out_pixels,base_pixels,C.sizeof(base_pixels))
        C.memmove(out_depth,base_depth,C.sizeof(base_depth))

    def run_cpu():
        prepare()
        cpu(out_pixels,out_depth,width,height,packed,len(packed),None,len(packed),4,
            texture if textured else None,32,32,flags)

    def run_gpu():
        prepare()
        assert gpu(out_pixels,out_depth,width,height,triangles,num,texture,len(texture))==0

    return run_cpu,run_gpu

for flags in (0,3,7,31):
    for textured in (False,True):
        run_cpu,run_gpu=generate(1400,flags,40,textured)
        run_cpu()
        expected_pixels,expected_depth=out_pixels[:],out_depth[:]
        run_gpu()
        color_diff=sum(a!=b for a,b in zip(expected_pixels,out_pixels))
        max_depth_diff=max(abs(a-b) for a,b in zip(expected_depth,out_depth))
        timings=[1000*min(timeit.repeat(fn,number=10,repeat=3))/10 for fn in (run_cpu,run_gpu)]
        print(f"flags={flags} textured={textured} color_diff={color_diff} "
              f"max_depth_diff={max_depth_diff:.3g} CPU={timings[0]:.2f}ms GPU={timings[1]:.2f}ms")
