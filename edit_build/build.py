import os, subprocess, math, sys, json
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT  = os.path.join(ROOT, "v2")
SHOT = os.path.join(OUT, "shots")
os.makedirs(SHOT, exist_ok=True)

W, H = 1080, 1920
FPS = 30
END = 30.880

CLIPS = {
    # clip: (file, content_w, content_h, content_x, content_y)
    "A": ("assets/vA.mp4", 1080, 1460, 0, 230),
    "B": ("assets/vB.mp4", 1440, 1440, 0, 560),
}
SRC_DUR = {"A": 14.837, "B": 14.675}

# ---------------------------------------------------------------- shot list
# clip, src_in, speed, dur, zoom(Z), xfrac, drift(px over shot), push, shake, pan_y
SHOTS = [
    ("A", 0.30, 0.85, 1.783, 1.00, 0.50,   0, 0.045, 0, 0),   #  1 open: soft face, slow push
    ("B", 3.50, 1.00, 1.784, 1.00, 0.50,  24, 0.030, 0, 0),   #  2 hands -> two-shot
    ("A", 4.40, 1.00, 1.783, 1.00, 0.50, -16, 0.025, 0, 0),   #  3 face, glow bubbles
    ("B", 4.45, 0.85, 1.783, 1.00, 0.50,  20, 0.025, 0, 0),   #  4 two-shot, on her
    ("A", 5.55, 1.00, 0.892, 1.03, 0.47, -14, 0.020, 0, 0),   #  5 laugh, orange balloon
    ("B", 8.72, 1.00, 0.892, 1.04, 0.52,   0, 0.000, 0, 0),   #  6 him, warm
    ("A", 7.20, 1.00, 0.892, 1.00, 0.50,   0, 0.000, 0, 0),   #  7 eyes closed, smiling
    ("A", 8.80, 1.00, 0.891, 1.00, 0.50,   0, 0.000, 0, 0),   #  8 field -> eye close
    ("A", 13.60, 0.50, 0.446, 1.00, 0.50,  0, 0.000, 0, 0),   #  9 riser -> whiteout
    ("B", 10.62, 1.00, 0.442, 1.00, 0.50, -38, 0.030, 7, 0),  # 10 DROP: her, running
    ("A", 4.20, 1.00, 0.441, 1.02, 0.50,  16, 0.020, 0, 0),   # 11 bloom burst
    ("B", 6.62, 1.00, 0.441, 1.00, 0.54,   0, 0.000, 0, 0),   # 12 shoes
    ("A", 6.05, 1.00, 0.441, 1.03, 0.47,  16, 0.000, 0, 0),   # 13 big smile
    ("B", 13.48, 0.55, 0.882, 1.02, 0.50,   0, 0.000, 0, 0),  # 14 her smile
    ("A", 11.30, 1.00, 0.882, 1.00, 0.50, -18, 0.025, 0, 0),  # 15 full figure
    ("B", 4.90, 1.00, 0.883, 1.02, 0.62, -18, 0.025, 0, 0),   # 16 two-shot, on him
    ("B", 2.55, 0.95, 0.882, 1.06, 0.50,   0, 0.030, 0, 0),   # 17 hands -> him
    ("B", 11.42, 0.50, 0.882, 1.06, 0.40,   0, 0.020, 0, 0),  # 18 night two-shot
    ("A", 1.20, 0.95, 0.882, 1.00, 0.50,   0, 0.030, 0, 0),   # 19 face (motif)
    ("B", 9.50, 0.60, 0.882, 1.00, 0.50,  20, 0.020, 0, 0),   # 20 profile -> run
    ("A", 2.90, 1.00, 0.882, 1.02, 0.50, -16, 0.020, 0, 0),   # 21 arms out, joy
    ("B", 12.68, 0.50, 0.882, 1.03, 0.50,   0, 0.015, 0, 0),  # 22 her, night
    ("A", 9.55, 0.60, 0.675, 1.03, 0.50,   0, 0.000, 0, 0),   # 23 breath: golden face
    ("B", 4.55, 0.80, 0.766, 1.04, 0.48,  20, 0.040, 5, 0),   # 24 HIT: two-shot
    ("A", 5.40, 1.00, 0.882, 1.02, 0.48, -18, 0.025, 0, 0),   # 25 HIT: balloon laugh
    ("B", 10.05, 1.00, 0.882, 1.02, 0.50, -34, 0.030, 0, 0),  # 26 running wide
    ("A", 12.22, 0.50, 0.441, 1.03, 0.50,   0, 0.000, 0, 0),  # 27 blushing
    ("B", 7.50, 0.90, 0.582, 1.03, 0.52,   0, 0.000, 0, 0),   # 28 her, excited
    ("A", 0.95, 0.55, 0.441, 1.03, 0.50,   0, 0.000, 0, 0),   # 29 BREAK: field, slow
    ("B", 14.15, 0.50, 0.882, 1.02, 0.50,   0, 0.015, 0, 0),  # 30 her smile
    ("B", 12.30, 0.50, 0.882, 1.03, 0.50,   0, 0.015, 0, 0),  # 31 blush -> smile
    ("B", 0.30, 1.00, 0.465, 1.00, 0.46,  24, 0.020, 0, 0),   # 32 night talk (build)
    ("A", 3.00, 0.90, 0.441, 1.02, 0.50,   0, 0.035, 8, 0),   # 33 CLIMAX arms out
    ("B", 10.70, 1.00, 0.441, 1.02, 0.50, -36, 0.020, 0, 0),  # 34 her running
    ("A", 11.95, 0.45, 0.882, 1.03, 0.50,   0, 0.015, 0, 0),   # 35 golden smile
    ("B", 12.80, 1.00, 0.441, 1.00, 0.50,   0, 0.000, 0, 0),  # 36 him, night
    ("A", 2.20, 1.00, 0.441, 1.00, 0.50,   0, 0.025, 0, 0),   # 37 face
    ("B", 13.30, 0.55, 0.486, 1.00, 0.50,  12, 0.000, 0, 0),  # 38 end -> fade
]

# whiteout flashes keyed to cut points (seconds, peak alpha, decay seconds)
FLASH = [
    (11.146, 0.80, 0.070),
    (21.525, 0.80, 0.075),
    (22.291, 0.70, 0.070),
    (27.748, 0.85, 0.075),
    (10.700, 0.24, 0.050),
    (8.917,  0.26, 0.055),
    (12.911, 0.20, 0.055),
    (19.968, 0.18, 0.055),
]
SOFT = 0.06   # low-level flash on every Nth cut
SOFT_EVERY = 3


def ff(cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise SystemExit("FAILED:\n" + " ".join(cmd) + "\n" + p.stderr.decode()[-3000:])
    return p


def build_shot(i, s, f0=0, f1=1):
    clip, cin, spd, dur, Z, fx, drift, push, shake, _ = s
    f, cw, ch, cx, cy = CLIPS[clip]
    src_len = dur * spd
    src_in = cin
    if src_in + src_len + 0.05 > SRC_DUR[clip]:
        src_in = max(0.0, SRC_DUR[clip] - src_len - 0.05)
    nframes = f1 - f0
    H2 = int(round(H * Z / 2)) * 2
    W2 = int(round(W * Z / 2)) * 2
    xroom = W2 - W
    xoff = int(round(max(0, min(1, fx)) * xroom))
    d = int(max(-xroom, min(xroom, drift)))
    if d > 0:
        xoff = min(xoff, xroom - d)
    elif d < 0:
        xoff = max(xoff, -d)

    ch_total = int(round(H2 / 2)) * 2
    vf = [
        f"crop={cw}:{ch}:{cx}:{cy}",
        "setsar=1",
    ]
    if spd < 0.9:
        vf.append("minterpolate=fps=30:mi_mode=mci:mc_mode=aobmc:vsbmc=1")
    vf += [
        f"setpts=(PTS-STARTPTS)/{spd:.5f}",
        f"fps={FPS}",
        f"scale={W2}:{H2}:flags=lanczos",
    ]
    if push and push > 0:
        # 9:16 window first, then zoom inside it
        px = xoff
        vf.append(f"crop={W}:{H}:{px}:{int((H2-H)/2)}")
        vf.append(
            f"zoompan=z='1+{push:.4f}*on/{max(1,nframes-1)}'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={W}x{H}:fps={FPS}"
        )
    else:
        xexpr = f"{xoff}+({d})*t/{max(dur,0.01):.4f}" if d else f"{xoff}"
        ybase = int((H2 - H) / 2)
        yexpr = str(ybase)
        if shake:
            yexpr = f"{ybase}+{shake}*exp(-2.6*t)*sin(46*t)"
        vf.append(f"crop={W}:{H}:x='{xexpr}':y='{yexpr}'")
    vf += ["setsar=1", "format=yuv420p"]

    dst = os.path.join(SHOT, f"s{i:02d}.mp4")
    ff(["ffmpeg", "-v", "error", "-y",
        "-ss", f"{src_in:.3f}", "-t", f"{src_len + 0.30:.3f}", "-i", f,
        "-vf", ",".join(vf), "-an",
        "-frames:v", str(nframes),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
        "-pix_fmt", "yuv420p", dst])
    return i, dst, nframes


def main():
    # sanity: total length
    total = sum(s[3] for s in SHOTS)
    print(f"shots={len(SHOTS)} total={total:.3f}s frames={int(round(total*FPS))}")
    assert abs(total - END) < 0.01, total

    # cumulative frame boundaries so rounding never drifts
    bounds, acc = [0], 0.0
    for s in SHOTS:
        acc += s[3]
        bounds.append(int(round(acc * FPS)))
    print("frame boundaries:", bounds[-1])

    jobs = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(build_shot, i, s, bounds[i-1], bounds[i])
                for i, s in enumerate(SHOTS, 1)]
        for fu in futs:
            jobs.append(fu.result())
    jobs.sort()
    print("shots built:", len(jobs))

    # concat
    lst = os.path.join(OUT, "list.txt")
    with open(lst, "w", encoding="utf-8") as fh:
        for _, p, _ in jobs:
            fh.write("file '%s'\n" % p.replace("\\", "/"))
    ff(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
        "-c", "copy", os.path.join(OUT, "cut.mp4")])
    print("concat done")

    # ---- flash / light-bloom mask (tiny, upscaled) ----
    n = int(round(END * FPS))
    cuts, acc = [], 0.0
    for s in SHOTS[:-1]:
        acc += s[3]
        cuts.append(acc)
    peaks = {}
    for t, a, dec in FLASH:
        peaks.setdefault(round(t * FPS), []).append((a, dec))
    for k, t in enumerate(cuts):
        if k % SOFT_EVERY == 0:
            peaks.setdefault(round(t * FPS), []).append((SOFT, 0.08))

    import struct
    raw = bytearray()
    for fr in range(n):
        best = 0.0
        for pk, lst_ in peaks.items():
            for a, dec in lst_:
                dt = (fr - pk) / FPS
                if -0.02 <= dt <= dec * 3:
                    v = a * math.exp(-max(dt, 0) / dec) if dt >= 0 else a
                    if dt < 0:
                        v = a * max(0.0, 1 + dt / 0.05)
                    best = max(best, v)
        av = int(max(0, min(1, best)) * 255)
        raw += bytes([255, 255, 255, av]) * 16  # 4x4 rgba
    open(os.path.join(OUT, "flash.raw"), "wb").write(bytes(raw))
    ff(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba",
        "-s", "4x4", "-r", str(FPS), "-i", os.path.join(OUT, "flash.raw"),
        "-vf", f"scale={W}:{H}:flags=bilinear,format=rgba",
        "-c:v", "qtrle", os.path.join(OUT, "flash.mov")])
    print("flash mask done")

    # ---- final look ----
    look = (
        "eq=contrast=1.045:brightness=0.006:saturation=1.05:gamma=0.985,"
        "curves=master='0/0 0.22/0.185 0.5/0.515 0.78/0.815 1/1':"
        "r='0/0.005 0.5/0.545 1/1':g='0/0.004 0.5/0.505 1/0.985':"
        "b='0/0.028 0.5/0.462 1/0.895',"
        "colorbalance=rs=0.016:gs=-0.004:bs=-0.020:rm=0.010:gm=0.004:bm=-0.014:"
        "rh=0.055:gh=0.018:bh=-0.060,"
        "unsharp=5:5:0.55:5:5:0.0"
    )
    # bloom: split, blur highlights, screen back
    fc = (
        f"[0:v]{look}[base];"
        f"[base]split=2[b1][b2];"
        f"[b2]gblur=sigma=22,curves=all='0/0 0.55/0.35 1/0.95'[bl];"
        f"[b1][bl]blend=all_mode=screen:all_opacity=0.30[b4];"
        f"[b4][2:v]overlay=format=auto:shortest=0[withflash];"
        f"[withflash]vignette=angle=PI/4.6,"
        f"noise=alls=5:allf=t+u,"
        f"fade=t=in:st=0:d=0.55:color=black,"
        f"fade=t=out:st={END-0.75:.3f}:d=0.75:color=black,"
        f"format=yuv420p[v]"
    )
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-i", os.path.join(OUT, "cut.mp4"),
           "-i", "assets/song.wav",
           "-i", os.path.join(OUT, "flash.mov"),
           "-filter_complex",
           f"[1:a]atrim=0:{END:.3f},afade=t=in:st=0:d=0.25,"
           f"afade=t=out:st={END-1.2:.3f}:d=1.2,"
           f"loudnorm=I=-14:TP=-1.2:LRA=11[a];" + fc,
           "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "slow", "-crf", "17",
           "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
           "-r", str(FPS), "-g", "60", "-bf", "2",
           "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
           "-movflags", "+faststart", "-shortest",
           os.path.join(OUT, "CINEMATIC_master.mp4")]
    ff(cmd)
    print("master done")


if __name__ == "__main__":
    main()
