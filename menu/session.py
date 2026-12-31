import os,subprocess,sys,resource,signal
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
from keyfile import payload
for attempt in range(40):
    try:
        p=subprocess.run([sys.executable,'-Bu','run.py',sys.argv[1],'--local','--pipe'],input=payload(),timeout=90)
        print('RUN_STATUS',p.returncode,flush=True)
    except subprocess.TimeoutExpired:print('TIMEOUT',flush=True)
    signal.alarm(1200)
    if input('retry or quit\n').strip()!='retry':break
    signal.alarm(0)
