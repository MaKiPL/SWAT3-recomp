import unittest,struct,tempfile
from pathlib import Path
import vfs,d3d,dd

class Files(unittest.TestCase):
    def test_settings_survive_reopen(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            game = Path(root) / 'game'
            game.mkdir()
            original = game / 'Swat.cfg'
            defaults = b'res=1280 720\r\n'
            original.write_bytes(defaults)
            saved = Path(root) / 'settings' / 'Swat.cfg'
            with patch.object(vfs, 'settings_path', return_value=saved), patch.dict(
                'os.environ', {'SWAT_ISOLATE': '0'}
            ):
                stream, error = vfs.open_virtual(game, b'C:\\Swat3\\.\\SWAT.CFG', 0x80000000, 3)
                self.assertEqual(error, 0)
                with stream:
                    self.assertEqual(stream.read(), defaults)

                changed = defaults + b'changed keyboard mapping\r\n'
                stream, error = vfs.open_virtual(game, b'.\\swat.cfg', 0x40000000, 2)
                self.assertEqual(error, 183)
                with stream:
                    stream.write(changed)
                    self.assertFalse(saved.exists())
                    stream.commit()

                stream, error = vfs.open_virtual(game, b'Swat.cfg', 0x80000000, 3)
                self.assertEqual(error, 0)
                with stream:
                    self.assertEqual(stream.read(), changed)
                self.assertEqual(original.read_bytes(), defaults)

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

    def test_zip_archive_shared_with_independent_readonly_handles(self):
        import io
        import zipfile
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            path = directory / "Scenes.res"
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("scene.txt", b"scene data")
            self.addCleanup(vfs.archive_data.pop, path, None)
            with patch.dict("os.environ", {"SWAT3_RAM_ARCHIVES": "1"}):
                first, error = vfs.open_virtual(directory, b"SCENES.RES", 0x80000000, 3)
                second, _ = vfs.open_virtual(directory, b"Scenes.res", 0x80000000, 3)
            self.assertEqual(error, 0)
            with first, second:
                self.assertIn(path, vfs.archive_data)
                self.assertEqual(first.read(4), b"PK\x03\x04")
                self.assertEqual(second.tell(), 0)
                data = bytearray(4)
                self.assertEqual(second.readinto(data), 4)
                self.assertEqual(data, b"PK\x03\x04")
                self.assertFalse(first.writable())
                with self.assertRaises(io.UnsupportedOperation):
                    first.write(b"changed")
                first.seek(0)
                with zipfile.ZipFile(first) as archive:
                    self.assertEqual(archive.read("scene.txt"), b"scene data")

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
