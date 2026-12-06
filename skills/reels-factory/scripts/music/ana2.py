import numpy as np, json, sys
from ana import load, envelope, tempo, SR, HOP
out={}
for p in sys.argv[1:]:
    x=load(p); D=len(x)/SR; segs=[]
    for s in range(0,int(D)-20,20):
        w=x[s*SR:(s+20)*SR]; fl,rms=envelope(w); bpm,ph=tempo(fl)
        segs.append({"s":s,"bpm":round(bpm,1),"phase":round(ph,3),"rms":round(float(rms.mean()),4),"rmsstd":round(float(rms.std()),4)})
    out[p]={"dur":D,"segs":segs}; print(p.split("/")[-1][:30], len(segs), flush=True)
json.dump(out,open("ana2.json","w"))
