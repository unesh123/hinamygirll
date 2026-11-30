import os, subprocess, sys
from PIL import Image, ImageDraw
clip, t0, t1, fps, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
tmp = "work/pick_"+clip; os.makedirs(tmp, exist_ok=True)
for f in os.listdir(tmp): os.remove(os.path.join(tmp,f))
subprocess.run(["ffmpeg","-v","error","-y","-ss",str(t0),"-t",str(t1-t0),"-i",f"assets/v{clip}.mp4",
                "-vf",f"fps={fps},scale=210:-2", os.path.join(tmp,"f%04d.png")],check=True)
files = sorted(os.listdir(tmp))
step = 1.0/fps
cols = 10; tw = 210
im0 = Image.open(os.path.join(tmp,files[0]))
th = im0.height
rows = (len(files)+cols-1)//cols
sheet = Image.new("RGB",(cols*tw, rows*(th+18)),(0,0,0))
d = ImageDraw.Draw(sheet)
for k,f in enumerate(files):
    t = t0 + (k+0.5)*step
    im = Image.open(os.path.join(tmp,f)).convert("RGB")
    x=(k%cols)*tw; y=(k//cols)*(th+18)
    sheet.paste(im,(x,y+18))
    d.text((x+4,y+4), f"{t:.2f}", fill=(255,220,80))
sheet.save(out); print(out, len(files))
