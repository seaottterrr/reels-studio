import json, os, subprocess
from PIL import Image, ImageDraw
H=os.path.expanduser("~/Desktop/릴스")
SEQ=[("swiss","IMG_0058",0.0),
 ("swiss","IMG_0282",1.5),("swiss","IMG_0642",2.0),("bali","IMG_7362",None),("swiss","IMG_0276",6.0),("egypt","IMG_3322",None),
 ("bali","IMG_7315",None),("swiss","IMG_0701",3.0),("bali","IMG_7370",None),("swiss","IMG_0802",2.0),("egypt","IMG_3385",1.0),
 ("swiss","IMG_1006",2.0),("bali","IMG_7572",None),("swiss","IMG_0647",3.0),("swiss","IMG_0485",6.0),("bali","IMG_7258",3.0),
 ("bali","IMG_7647",None),("swiss","IMG_1249",11.0),("swiss","IMG_1258",6.0),("bali","IMG_7645",None),("egypt","IMG_9024",6.0),
 ("bali","IMG_7567",5.0),("swiss","IMG_1259",6.0),("dubai","IMG_3602",None),("dubai","IMG_3600",None),("dubai","IMG_3603",None)]
libs={}
out=[]
for f,n,ss in SEQ:
    L=libs.setdefault(f,json.load(open(f"{H}/{f}/릴스작업/library.json")))
    c=L.get("clips",L); x=c[n] if isinstance(c,dict) else next(y for y in c if (y.get("name") or y.get("file","")).startswith(n))
    src=next(os.path.join(H,f,p) for p in os.listdir(f"{H}/{f}") if p.startswith(n+"."))
    if ss is None:
        g=[r for r in (x.get("good") or []) if r[1]-r[0]>=1] or [[0,1]]
        ss=round((g[0][0]+g[0][1])/2-0.15,2)
    out.append({"src":src,"ss":ss})
json.dump(out,open("cuts.json","w"),indent=1)
W=8; tw,th=180,320; sheet=Image.new("RGB",(tw*W,th*((len(out)+W-1)//W)),"black"); d=ImageDraw.Draw(sheet)
for i,c in enumerate(out):
    p=f"/private/tmp/claude-501/s/801364429514/scratchpad/beat/t{i:02d}.jpg"
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(c["ss"]+0.1),"-i",c["src"],"-frames:v","1","-vf",f"scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}",p])
    if os.path.exists(p): sheet.paste(Image.open(p),((i%W)*tw,(i//W)*th))
    d.text(((i%W)*tw+4,(i//W)*th+4),f"{i} {os.path.basename(c['src'])[:8]}",fill="red")
sheet.save("sheet.jpg")
