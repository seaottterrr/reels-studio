# 비트컷_드롭몽타주: one long intro shot (2 bars), then a cut on every 8th note after the drop
import os, sys, subprocess, json, wave
import numpy as np
sys.path.insert(0, os.path.expanduser("~/.claude/skills/reels-factory/scripts")); import grade
from PIL import Image, ImageDraw, ImageFont, ImageFilter
WD=os.path.dirname(os.path.abspath(__file__)); TMP=f"{WD}/seg"; os.makedirs(TMP,exist_ok=True)
H=os.path.expanduser("~/Desktop/릴스"); NAME="beatdrop_montage_141bpm"; OUT=f"{H}/_게시/몽타주/{NAME}.mp4"
BPM=140.7; E8=60/BPM/2; INTRO_BEATS=8; FPS=30
SONG='/Users/hikus/Downloads/ADÉLA - Nicole Kidman (Official Music Video).mp3'; SONG_DROP=19.631
LOOK=grade.target_from("cine"); STR=0.55
CUTS=json.load(open(f"{WD}/cuts.json"))
# grid in seconds -> frame boundaries
bounds=[0, INTRO_BEATS*2*E8] + [INTRO_BEATS*2*E8 + (k+1)*E8 for k in range(len(CUTS)-1)]
fb=[round(t*FPS) for t in bounds]
HEAD=["BALI, EGYPT,","DUBAI,","SWITZERLAND."]; SUB="places that slowed me down."
def seg(i,c,nf):
    out=f"{TMP}/{i:02d}.mp4"; d=nf/FPS+0.2
    st=grade.clip_stats(c["src"],c["ss"],max(d,0.6)); g=grade.grade_filter(st,LOOK,STR)
    vf=f"scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps={FPS},setsar=1,{g},format=yuv420p"
    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(c["ss"]),"-t",f"{d:.3f}","-i",c["src"],"-vf",vf,"-an","-frames:v",str(nf),
                    "-c:v","libx264","-crf","12","-g","10","-pix_fmt","yuv420p",out],check=True); return out
def caption_png():
    FD=os.path.expanduser("~/.claude/skills/reels-kit/assets/fonts"); CREAM="#F4EFE3"
    A=lambda z: ImageFont.truetype(f"{FD}/Anton-Regular.ttf",z); Mk=lambda z: ImageFont.truetype(f"{FD}/ShadowsIntoLight.ttf",z)
    lay=Image.new("RGBA",(1080,1920),(0,0,0,0)); d=ImageDraw.Draw(lay); y=230
    for t in HEAD: d.text((60,y),t,font=A(110),fill=CREAM); y+=124
    if SUB: d.text((66,y+14),SUB,font=Mk(80),fill="white")
    sh=Image.new("RGBA",(1080,1920),(0,0,0,0)); sh.putalpha(lay.split()[3].filter(ImageFilter.GaussianBlur(5)).point(lambda v:v*0.75))
    p=f"{WD}/cap.png"; Image.alpha_composite(sh,lay).save(p); return p
def guide_beat(T,path):
    # self-made guide track (no third-party music): soft pulse + riser in the intro, kick/hat on the grid after the drop
    sr=48000; n=int(T*sr); a=np.zeros(n); t=np.arange(int(0.25*sr))/sr
    kick=np.sin(2*np.pi*(50+90*np.exp(-t*30))*t)*np.exp(-t*9)
    hat=np.random.default_rng(1).standard_normal(int(0.04*sr))*np.exp(-np.arange(int(0.04*sr))/sr*90)*0.25
    drop=bounds[1]
    def put(x,at,g=1):
        i=int(at*sr); j=min(n,i+len(x)); a[i:j]+=g*x[:j-i]
    b=0
    while b*2*E8<drop-1e-6: put(kick,b*2*E8,0.25); b+=1
    rn=int(drop*sr); r=np.random.default_rng(2).standard_normal(rn)*np.linspace(0,0.18,rn)**2*4; a[:rn]+=r*0.5
    k=0
    while drop+k*E8<T:
        if k%2==0: put(kick,drop+k*E8,0.9)
        put(hat,drop+k*E8,0.8 if k%2 else 0.4); k+=1
    a=np.tanh(a*1.2)*0.8; s=(a*32767).astype(np.int16)
    w=wave.open(path,"wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(s.tobytes()); w.close()
segs=[seg(i,c,fb[i+1]-fb[i]) for i,c in enumerate(CUTS)]
import lumafix; print('luma', lumafix.smooth(segs))
open(f"{TMP}/list.txt","w").write("".join(f"file '{s}'\n" for s in segs))
T=fb[-1]/FPS; cap=caption_png(); gb=f"{WD}/song.wav"; subprocess.run(["ffmpeg","-v","error","-y","-ss",f"{SONG_DROP-bounds[1]:.3f}","-t",f"{T:.3f}","-i",SONG,"-af",f"afade=t=out:st={T-0.4:.3f}:d=0.4,loudnorm=I=-14:TP=-1.5","-ar","48000",gb],check=True)
def final(audio,out):
    subprocess.run(["ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",f"{TMP}/list.txt","-loop","1","-i",cap]+audio+
        ["-filter_complex","[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[v]","-map","[v]","-map","2:a",
         "-c:v","libx264","-crf","14","-g","10","-pix_fmt","yuv420p","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709",
         "-c:a","aac","-b:a","192k","-t",f"{T:.3f}","-movflags","+faststart",out],check=True)
final(["-f","lavfi","-t",f"{T:.3f}","-i","anullsrc=r=48000:cl=stereo"],OUT)
final(["-i",gb],OUT.replace(".mp4","_음악.mp4"))
print(OUT, round(T,3), "drop at", round(bounds[1],3), "cuts", len(segs))
