from bisect import bisect_left,insort
class Arena:
    def __init__(self,lo,hi,read,write):
        self.free_by_size=[]
        self.free_blocks={}
        self.ends={}
        self.used={}
        self.rd,self.wr=read,write
        self.add(lo,hi-lo)
    def add(self,p,n):
        self.wr(p,n)
        insort(self.free_by_size,(n,p))
        self.free_blocks[p]=n
        self.ends[p+n]=p
    def remove(self,p):
        n=self.free_blocks.pop(p)
        del self.ends[p+n]
        self.free_by_size.pop(bisect_left(self.free_by_size,(n,p)))
        return n
    def malloc(self,size):
        n=16+((max(size,1)+15)&~15)
        k=bisect_left(self.free_by_size,(n,0))
        if k==len(self.free_by_size):return 0
        total,p=self.free_by_size[k]
        self.remove(p)
        if total-n>=32:self.add(p+n,total-n)
        else:n=total
        self.used[p]=n
        self.wr(p,n|1)
        return p+16
    def free(self,x):
        if not x:return
        p=x-16
        n=self.used.pop(p)
        if self.rd(p)!=n|1:raise RuntimeError('invalid heap span')
        if p+n in self.free_blocks:n+=self.remove(p+n)
        if p in self.ends:
            p=self.ends[p]
            n+=self.remove(p)
        self.add(p,n)
