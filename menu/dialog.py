import struct
def resource(p,key):
    s=next(e.directory.entries[0].data.struct for t in p.DIRECTORY_ENTRY_RESOURCE.entries if t.id==5 for e in t.directory.entries if e.id==key)
    b=p.get_data(s.OffsetToData,s.Size)
    off=0
    def read(fmt):
        nonlocal off
        a=struct.unpack_from('<'+fmt,b,off)
        off+=struct.calcsize('<'+fmt)
        return a
    def field():
        k,=read('H')
        if k==65535:return read('H')[0]
        v=''
        while k:
            v+=chr(k)
            k,=read('H')
        return v
    style,_,n,x,y,w,h=read('IIHhhhh')
    field();field();title=field()
    if style&64:read('H');field()
    controls=[]
    for _ in range(n):
        off=(off+3)&~3
        st,ex,x,y,cw,ch,cid=read('IIhhhhH')
        cls=field();text=field()
        extra,=read('H')
        assert not extra
        controls.append([cls,cid,x,y,cw,ch,text])
    return dict(title=title,w=w,h=h,controls=controls)
