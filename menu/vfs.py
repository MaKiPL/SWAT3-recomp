from pathlib import Path
import fnmatch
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
import io
overlay={}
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
        stream=path.open('rb')
    return stream,183 if exists and mode in (2,4) else 0
