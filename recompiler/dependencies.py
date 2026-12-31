"""Rank missing targets by the number of callers with otherwise complete IR."""
import sqlite3,json,collections,csv
db=sqlite3.connect('file:recompiler.db?mode=ro',uri=True)
with open('coverage.tsv') as f:
    state={int(r['address'],16):r['status'] for r in csv.DictReader(f,delimiter='\t')}
pending={}
for a,edges in db.execute('select va,edges from functions'):
    if state[a]=='callee':
        pending[a]={b for _,k,b in json.loads(edges) if k=='call' and b is not None and state.get(b)!='compiled'}
def released(b):
    live={b}
    while True:
        new={a for a,needs in pending.items() if needs<=live}-live
        if not new:return len(live-{b})
        live.update(new)
hits=collections.Counter(b for needs in pending.values() for b in needs)
rows=[(released(b),hits[b],b,state[b]) for b in hits if b not in pending]
with open('priority.tsv','w') as f:
    print('target','potential_additional_callers','direct_users','blocker',sep='\t',file=f)
    for count,h,b,s in sorted(rows,reverse=True):print(hex(b),count,h,s,sep='\t',file=f)
