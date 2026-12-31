"""Read the timestamps of presented test frames, excluding startup."""
from pathlib import Path
lines=Path('../../../work/mission.log').read_text().splitlines()
samples=[]
for line in lines:
    if line.startswith('sample '):
        tag,f,draws,x,y,t=line.split()
        samples.append((int(f),int(draws),float(t)))
def report(a,b):
    f,d,t=a;end,draws,stop=b
    if end<=f or stop<=t:return
    print(f'{f}–{end}  {(end-f)/(stop-t):.2f} FPS  {(stop-t)*1000/(end-f):.1f} ms/frame  {(draws-d)/(end-f):.0f} draws/frame')
for a,b in zip(samples,samples[1:]):report(a,b)
if samples:report(samples[0],samples[-1])
costs=[float(line.split()[2]) for line in lines if line.startswith('cpu_raster ')]
if len(costs)==len(samples) and len(costs)>1:
    print('Raster time %.1f%%'%((costs[-1]-costs[0])*100/(samples[-1][2]-samples[0][2])))
