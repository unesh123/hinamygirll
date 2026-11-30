import os, subprocess, sys, json, math
ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "v2")
W, H, FPS, END = 1080, 1920, 30, 30.880

from PIL import Image, ImageDraw

# shot durations from build.py
sys.path.insert(0, ROOT)
import importlib.util
spec = importlib.util.spec_from_file_location("b", os.path.join(ROOT, "build.py"))
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
SHOTS = b.SHOTS


def shot_sheet():
    t = 0.0
    frames = []
    for i, s in enumerate(SHOTS, 1):
        mid = t + s[3] * 0.5
        t += s[3]
        p = os.path.join(OUT, "qa", f"sh{i:02d}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.3f}",
                        "-i", os.path.join(OUT, "cut.mp4"), "-frames:v", "1", p],
                       check=True)
        frames.append((i, p))
    cols, tw = 8, 200
    th = int(tw * H / W)
    rows = math.ceil(len(frames) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    for k, (i, p) in enumerate(frames):
        im = Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS)
        x, y = (k % cols) * tw, (k // cols) * th
        sheet.paste(im, (x, y))
        d.rectangle([x + 2, y + 2, x + 34, y + 22], fill=(0, 0, 0))
        d.text((x + 8, y + 6), f"{i}", fill=(255, 220, 120))
        d.rectangle([x, y, x + tw - 1, y + th - 1], outline=(40, 40, 40))
    sheet.save(os.path.join(OUT, "qa", "shots.png"))
    print("shot sheet ->", os.path.join(OUT, "qa", "shots.png"))


LOOKS = {
    # name: (pre-bloom chain, bloom sigma, bloom opacity)
    "v1": dict(
        pre=("eq=contrast=1.045:brightness=0.006:saturation=1.05:gamma=0.985,"
             "curves=master='0/0 0.22/0.185 0.5/0.515 0.78/0.815 1/1':"
             "r='0/0.005 0.5/0.545 1/1':g='0/0.004 0.5/0.505 1/0.985':"
             "b='0/0.028 0.5/0.462 1/0.895',"
             "colorbalance=rs=0.016:gs=-0.004:bs=-0.020:rm=0.010:gm=0.004:bm=-0.014:"
             "rh=0.055:gh=0.018:bh=-0.060,"
             "unsharp=5:5:0.55:5:5:0.0"),
        sig=22, op=0.30, thr="0.55", noise=5),
    "v2": dict(
        pre=("curves=master='0.012/0 0.30/0.235 0.55/0.575 0.85/0.885 1/1':"
             "r='0/0 0.5/0.525 1/0.995':g='0/0.002 0.5/0.500 1/0.985':"
             "b='0/0.030 0.5/0.455 1/0.905',"
             "eq=contrast=1.10:saturation=1.10:gamma=1.02:brightness=-0.004,"
             "colorbalance=rs=0.018:gs=-0.006:bs=-0.024:rh=0.050:gh=0.014:bh=-0.055,"
             "unsharp=5:5:0.75:5:5:0.0"),
        sig=14, op=0.13, thr="0.72", noise=3),
    "v3": dict(
        pre=("curves=master='0.008/0 0.26/0.20 0.52/0.545 0.86/0.90 1/1':"
             "r='0/0 0.5/0.53 1/1':g='0/0.002 0.5/0.503 1/0.985':"
             "b='0/0.035 0.5/0.45 1/0.90',"
             "eq=contrast=1.13:saturation=1.16:gamma=1.04:brightness=-0.006,"
             "colorbalance=rs=0.022:gs=-0.008:bs=-0.030:rh=0.062:gh=0.016:bh=-0.070,"
             "unsharp=7:7:0.85:5:5:0.0"),
        sig=16, op=0.18, thr="0.68", noise=4),
    "v4": dict(
        pre=("curves=master='0/0 0.26/0.245 0.5/0.525 0.80/0.835 1/1':"
             "r='0/0 0.5/0.520 1/0.998':g='0/0.002 0.5/0.498 1/0.988':"
             "b='0/0.024 0.5/0.462 1/0.915',"
             "eq=contrast=1.045:saturation=1.06:gamma=1.025:brightness=0.001,"
             "colorbalance=rs=0.010:gs=-0.004:bs=-0.014:rh=0.032:gh=0.008:bh=-0.038,"
             "unsharp=5:5:0.60:5:5:0.0"),
        sig=13, op=0.12, thr="0.76", noise=3),
    "v5": dict(
        pre=("curves=master='0/0 0.24/0.205 0.5/0.520 0.80/0.845 1/1':"
             "r='0/0 0.5/0.525 1/1':g='0/0.002 0.5/0.498 1/0.985':"
             "b='0/0.028 0.5/0.452 1/0.900',"
             "eq=contrast=1.075:saturation=1.05:gamma=1.035:brightness=0.0,"
             "colorbalance=rs=0.014:gs=-0.006:bs=-0.018:rh=0.042:gh=0.010:bh=-0.048,"
             "unsharp=7:7:0.70:5:5:0.0"),
        sig=15, op=0.16, thr="0.72", noise=4),
    "v6": dict(
        pre=("curves=master='0/0 0.25/0.222 0.5/0.522 0.80/0.840 1/0.995':"
             "r='0/0 0.5/0.522 1/0.995':g='0/0.002 0.5/0.497 1/0.982':"
             "b='0/0.026 0.5/0.455 1/0.902',"
             "eq=contrast=1.07:saturation=1.04:gamma=1.03:brightness=0.0,"
             "colorbalance=rs=0.013:gs=-0.005:bs=-0.017:rh=0.038:gh=0.009:bh=-0.044,"
             "unsharp=7:7:0.70:5:5:0.0"),
        sig=14, op=0.105, thr="0.79", noise=3),
    "v7": dict(
        pre=("curves=all='0/0 0.70/0.672 0.88/0.845 1/0.925',"
             "curves=master='0/0 0.25/0.205 0.5/0.525 0.80/0.855 1/0.995':"
             "r='0/0 0.5/0.523 1/0.995':g='0/0.002 0.5/0.497 1/0.982':"
             "b='0/0.028 0.5/0.452 1/0.900',"
             "eq=contrast=1.10:saturation=1.06:gamma=1.02:brightness=0.0,"
             "colorbalance=rs=0.014:gs=-0.006:bs=-0.018:rh=0.042:gh=0.010:bh=-0.048,"
             "unsharp=7:7:0.72:5:5:0.0"),
        sig=14, op=0.10, thr="0.80", noise=3),
}


def chain(name, fades=True):
    L = LOOKS[name]
    fade_txt = (f"fade=t=in:st=0:d=0.55:color=black,"
                f"fade=t=out:st={END-0.75:.3f}:d=0.75:color=black,") if fades else ""
    return (
        f"[0:v]{L['pre']}[base];"
        f"[base]split=2[b1][b2];"
        f"[b2]gblur=sigma={L['sig']},curves=all='0/{L['thr']} 0.85/0.55 1/1'[bl];"
        f"[b1][bl]blend=all_mode=screen:all_opacity={L['op']}[b4];"
        f"[b4][2:v]overlay=format=auto:shortest=0[wf];"
        f"[wf]curves=all='0/0 0.88/0.915 0.96/0.975 1/0.99',vignette=angle=PI/4.8,"
        f"noise=alls={L['noise']}:allf=t+u,{fade_txt}format=yuv420p[v]"
    )


def render_look(name, stills=(), out_master=True):
    L = LOOKS[name]
    fc = chain(name, fades=True)
    af = (f"[1:a]atrim=0:{END-0.01:.3f},asetpts=PTS-STARTPTS,"
          f"loudnorm=I=-14:TP=-1.1:LRA=11,aresample=48000,"
          f"afade=t=in:st=0:d=0.30,"
          f"afade=t=out:st={END-1.45:.3f}:d=1.40[a]")
    if out_master:
        dst = os.path.join(OUT, f"test_{name}.mp4")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", os.path.join(OUT, "cut.mp4"),
               "-i", "assets/song.wav", "-i", os.path.join(OUT, "flash.mov"),
               "-filter_complex", af + ";" + fc, "-map", "[v]", "-map", "[a]",
               "-c:v", "libx264", "-preset", "slow", "-crf", "17",
               "-profile:v", "high", "-level", "4.2",
               "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60",
               "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
               "-movflags", "+faststart", "-shortest", dst]
        subprocess.run(cmd, check=True)
        print("->", dst)
    if stills:
        for t in stills:
            p = os.path.join(OUT, "qa", f"look_{name}_{t}.png")
            ss = max(0.0, t - 0.0)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ss}",
                            "-i", os.path.join(OUT, "cut.mp4"),
                            "-ss", f"{ss}", "-i", "assets/song.wav",
                            "-ss", f"{ss}", "-i", os.path.join(OUT, "flash.mov"),
                            "-filter_complex", chain(name, fades=False), "-map", "[v]",
                            "-frames:v", "1", p], check=True)
            print("still", p)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "sheet"
    if what == "sheet":
        shot_sheet()
    elif what == "stills":
        name = sys.argv[2]
        ts = [float(x) for x in sys.argv[3].split(",")]
        render_look(name, stills=ts, out_master=False)
    else:
        render_look(what, out_master=True)
