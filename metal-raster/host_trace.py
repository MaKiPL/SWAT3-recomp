"""Log only timing and API identity for expensive host callbacks."""
from collections import Counter
import os
from time import perf_counter_ns, thread_time_ns

import screen

first,last=map(int,os.getenv("SWAT_HOST_TRACE_SPAN","5:150").split(":"))
if not 5<=first<last<=150:
    raise ValueError("Invalid host trace span")

wall_by_name=Counter()
count_by_name=Counter()
slow=[]
nested_ns=0


def call(callback,address,name):
    global nested_ns
    frame=screen.mission_frames
    if not first<=frame<last:
        return callback(address)
    wall_start,cpu_start,nested_start=perf_counter_ns(),thread_time_ns(),nested_ns
    try:
        return callback(address)
    finally:
        wall=perf_counter_ns()-wall_start
        cpu=thread_time_ns()-cpu_start
        exclusive=wall-(nested_ns-nested_start)
        nested_ns+=exclusive
        wall_by_name[name]+=exclusive
        count_by_name[name]+=1
        if wall>2_000_000:
            slow.append((wall,cpu,exclusive,frame+1,name))


def report():
    print("profile host_span",first,last)
    for name,value in wall_by_name.most_common(24):
        print("profile host_total",name,count_by_name[name],value)
    for wall,cpu,exclusive,frame,name in sorted(slow,reverse=True)[:30]:
        print("profile host_slow",frame,name,wall,cpu,exclusive)
