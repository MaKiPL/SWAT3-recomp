import unittest,struct,tempfile
from pathlib import Path
import vfs,d3d,dd

class Files(unittest.TestCase):
    def test_temporary_scene(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            stream,err=vfs.open_virtual(p,b'C:\\Swat3\\temp8.$$$',0xc0000000,2)
            self.assertEqual(err,0)
            data=bytes(range(256))*45
            for i in range(0,len(data),4096):stream.write(data[i:i+4096])
            stream.seek(0)
            self.assertEqual(stream.read(),data)
            reopened,_=vfs.open_virtual(p,b'TEMP8.$$$',0x80000000,3)
            self.assertEqual(reopened.read(),data)
            self.assertFalse(list(p.iterdir()))
            vfs.overlay.clear()
    def test_write_isolation(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            path=p/'example.cfg'
            path.write_bytes(b'old')
            stream,_=vfs.open_virtual(p,b'example.cfg',0x40000000,2)
            stream.write(b'new')
            self.assertEqual(path.read_bytes(),b'old')
            vfs.overlay.clear()

class Graphics(unittest.TestCase):
    def test_depth(self):
        buf=bytearray(4096)
        dd.surfaces[1]=(10,10,1024,0)
        self.addCleanup(dd.surfaces.pop,1)
        d3d.target=1
        d3d.state.update({7:1,14:1})
        d3d.depth=None
        for z,color in [(0.5,0xffff0000),(0.75,0xff00ff00)]:
            for i,(x,y) in enumerate([(0,0),(10,0),(0,10)]):
                struct.pack_into('<4fIIff',buf,32+i*32,x,y,z,1,color,0,0,0)
            d3d.primitive(False,[0,0,4,0x1c4,32,3].__getitem__,buf)
        self.assertEqual(buf[1024:1026],bytes([0,248]))
        self.assertFalse(any(buf[1220:1224]))
if __name__=='__main__':unittest.main()
