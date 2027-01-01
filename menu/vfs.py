import fnmatch
import io
import os

def resolve(root,b):
    s=b.decode('cp1252').replace('\\','/')
    if s.lower().startswith('c:/swat3/'):s=s[9:]
    elif s.lower()=='c:/swat3':return root
    path=root
    for part in s.split('/'):
        if part in ('','.'):continue
        if part=='..' or ':' in part or not path.is_dir():return None
        child=next((x for x in path.iterdir() if x.name.casefold()==part.casefold()),None)
        if not child or child.is_symlink():return None
        path=child
    return path
def matches(root,b):
    d,_,mask=b.replace(b'\\',b'/').rpartition(b'/')
    p=resolve(root,d)
    if p and p.is_dir():
        m=mask.decode('cp1252').lower()
        for x in p.iterdir():
            if not x.is_symlink() and (m=='*.*' or fnmatch.fnmatchcase(x.name.lower(),m)):yield x

def resource_paths(root,section,key,configured):
    if configured or section.lower()!='swat' or key.lower()!=b'paths':
        return configured
    return b'.;' + b';'.join(n for n in (b'Swatdata.res',b'Scenes.res',b'Sound.res')
                     if (root/n.decode()).is_file())

# Overlay for temporary scene data and game writes. Never write to the installation.
overlay={}
archive_data={}


class ArchiveReader(io.BytesIO):
    """An independent read-only handle over shared compressed bytes."""

    def writable(self):
        return False

    def write(self, data):
        raise io.UnsupportedOperation("archive is read-only")

    def writelines(self, lines):
        raise io.UnsupportedOperation("archive is read-only")

    def truncate(self, size=None):
        raise io.UnsupportedOperation("archive is read-only")

    def getbuffer(self):
        raise io.UnsupportedOperation("archive is read-only")


def open_readonly(path):
    if path.suffix.casefold() not in (".res", ".zip") or os.getenv("SWAT3_RAM_ARCHIVES") == "0":
        return path.open("rb")
    data = archive_data.get(path)
    if data is not None:
        return ArchiveReader(data)

    stream = path.open("rb")
    try:
        is_zip = stream.read(4) in (b"PK\x03\x04", b"PK\x05\x06")
        stream.seek(0)
        if not is_zip:
            return stream
        try:
            data = stream.read()
        except MemoryError:
            stream.seek(0)
            return stream
        archive_data[path] = data
    except BaseException:
        stream.close()
        raise

    stream.close()
    return ArchiveReader(data)

def relative(name):
    name=name.lower().replace(b'\\',b'/')
    return name[9:] if name.startswith(b'c:/swat3/') else name

def open_virtual(root,name,access,mode):
    path=resolve(root,name)
    key=relative(name)
    exists=key in overlay or bool(path and path.is_file())
    if mode==1 and exists:return None,80
    if mode in (3,5) and not exists:return None,2
    if mode in (1,2,5) or not exists:
        overlay[key]=io.BytesIO()
    elif key not in overlay and access&0x40000000:
        overlay[key]=io.BytesIO(path.read_bytes())
    if key in overlay:
        stream=overlay[key]
        stream.seek(0)
    else:
        stream=open_readonly(path)
    return stream,183 if exists and mode in (2,4) else 0
