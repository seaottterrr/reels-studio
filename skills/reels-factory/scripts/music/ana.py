import numpy as np, subprocess, json, sys
SR=22050; HOP=220  # ~100 fps envelope
def load(p):
    r=subprocess.run(["ffmpeg","-v","error","-i",p,"-ac","1","-ar",str(SR),"-f","f32le","-"],capture_output=True); return np.frombuffer(r.stdout,np.float32)
def envelope(x):
    n=len(x)//HOP; fr=x[:n*HOP].reshape(n,HOP)
    win=1024; out=[];prev=None
    # spectral flux on 1024-sample frames hopped by HOP
    pad=np.concatenate([x,np.zeros(win)])
    idx=np.arange(n)*HOP
    F=np.abs(np.fft.rfft(np.stack([pad[i:i+win]*np.hanning(win) for i in idx]),axis=1))
    F=np.log1p(F*10); fl=np.maximum(0,np.diff(F,axis=0,prepend=F[:1])).sum(1)
    rms=np.sqrt((fr**2).mean(1))
    return fl,rms
def tempo(fl):
    f=fl-np.convolve(fl,np.ones(50)/50,"same"); f=np.maximum(f,0)
    ac=np.correlate(f,f,"full")[len(f)-1:]
    fps=SR/HOP; best=None
    for bpm10 in range(800,1800):
        bpm=bpm10/10; lag=60*fps/bpm
        s=0
        for k in (1,2,4):
            L=lag*k; i=int(L); s+=ac[i]*(1-(L-i))+ac[i+1]*(L-i) if i+1<len(ac) else 0
        if best is None or s>best[0]: best=(s,bpm)
    bpm=best[1]
    if bpm<95: bpm*=2 if bpm*2<=180 else 1
    # phase: beat offset with max summed flux
    per=60*fps/bpm; ph=max(range(int(per)),key=lambda p:f[np.round(np.arange(p,len(f)-1,per)).astype(int)].sum())
    return bpm, ph/fps
if __name__=="__main__":
    out={}
    for p in sys.argv[1:]:
        x=load(p); fl,rms=envelope(x); fps=SR/HOP; W=30
        segs=[]
        for s in range(0,int(len(x)/SR)-W+1,W if len(x)/SR>400 else 10):
            a,b=int(s*fps),int((s+W)*fps); bpm,ph=tempo(fl[a:b]); segs.append({"s":s,"bpm":round(bpm,1),"phase":round(ph,3),"rms":round(float(rms[a:b].mean()),4)})
        out[p]={"dur":len(x)/SR,"segs":segs,"rms100":[round(float(v),4) for v in rms.reshape(-1)[:].tolist()[::10]]}
        print(p.split("/")[-1][:40], len(segs), [ (g["s"],g["bpm"]) for g in segs][:12], flush=True)
    json.dump(out,open("ana.json","w"))
