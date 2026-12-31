import unittest,dd
class Buffers(unittest.TestCase):
    def test_release(self):
        memory={}
        def wr(addr,value):memory[addr]=value
        def rd(addr):return memory.get(addr,0)
        for width,height in [(640,480),(800,600),(1024,768)]*10:
            wr(4,6);wr(8,height);wr(12,width);wr(104,512)
            front=dd.create(rd,wr,0)
            wr(104,4)
            back=dd.create(rd,wr,0)
            dd.attachments[front]=back
            dd.refs[back]+=1
            self.assertNotEqual(dd.surfaces[front][2],dd.surfaces[back][2])
            self.assertEqual(dd.release(back),1)
            self.assertEqual(dd.release(front),0)
            self.assertEqual(dd.free_pixels,[(256<<20,128<<20)])
            self.assertFalse(dd.surfaces)
if __name__=='__main__':unittest.main()
