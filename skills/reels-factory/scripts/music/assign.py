import json, re, subprocess, numpy as np, os
G="/private/tmp/claude-501/s/801364429514/scratchpad/gallery"
items=json.load(open(f"{G}/data.json")); a2=json.load(open("ana2.json"))
BB=[k for k in a2 if "BOSTON" in k][0]; HH=[k for k in a2 if "X2Download" in k]; AD=[k for k in a2 if "ADÉLA" in k][0]
short={BB:"Boston Bun – Club FG live house mix",HH[0]:"Groovy Hip-Hop Mix Vol.2",HH[1]:"Groovy Hip-Hop Mix Vol.1",AD:"ADÉLA – Nicole Kidman"}
HOUSE={"04","12","21","25","29","31","M3"}; ADELA={"03"}
def cuts(p):
    r=subprocess.run(["ffmpeg","-v","info","-i",p,"-vf","scale=120:-2,select='gt(scene,0.3)',showinfo","-an","-f","null","-"],capture_output=True,text=True).stderr
    return np.array([float(x) for x in re.findall(r"pts_time:([\d.]+)",r)])
def dur(p): return float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p],capture_output=True,text=True).stdout)
def cands(files, top=0.8):
    out=[]
    for f in files:
        segs=a2[f]["segs"]; th=np.quantile([g["rms"] for g in segs],1-top)
        out+= [(f,g) for g in segs if g["rms"]>=th and g["s"]>=20 and g["s"]+40<a2[f]["dur"]]
    return out
used=[]
def free(f,s): return all(not(uf==f and abs(us-s)<140) for uf,us in used)
plan=[]
for it in items:
    if it["id"]=="M2": continue
    p=f"{G}/v/{it['id']}.mp4"; D=dur(p); c=cuts(p); c=c[(c>0.15)&(c<D-0.1)]
    pool=cands([AD]) if it["id"] in ADELA else cands([BB]) if it["id"] in HOUSE else cands(HH)
    if it["id"]=="M3": pool=[(f,g) for f,g in pool if abs(g["bpm"]-126)<1.6] or pool
    best=None
    for f,g in pool:
        if not free(f,g["s"]) and any(free(ff,gg["s"]) for ff,gg in pool): continue
        per=60/g["bpm"]; base=g["s"]+g["phase"]
        for a0 in np.arange(g["s"],g["s"]+12,0.01):
            if len(c)==0: sc=0
            else:
                ph=((a0+c-base)/per)%1; d=np.minimum(ph,1-ph)*per
                sc=float(np.mean(np.exp(-(d/0.05)**2)))
            sc+= 0.15*g["rms"]/0.3
            if best is None or sc>best[0]: best=(sc,f,g,round(float(a0),2))
    sc,f,g,a0=best; used.append((f,g["s"]))
    plan.append({"id":it["id"],"t":it["t"],"dur":round(D,2),"song":short[f],"file":f,"start":a0,"bpm":g["bpm"],"sync":round(sc,2),"ncuts":int(len(c))})
    print(it["id"],it["t"][:18],short[f][:22],f"{int(a0//60)}:{a0%60:05.2f}",g["bpm"],round(sc,2),len(c),flush=True)
json.dump(plan,open("plan.json","w"),ensure_ascii=False,indent=1)
