"""Fixed local graphics, score and container verification."""
import base64
import json
import subprocess
import wave
from pathlib import Path

import numpy as np
from playwright.sync_api import sync_playwright

from ..lyric_video.renderer import RenderCancelled


def score(plan, path):
    sr = 44100
    mix = np.zeros(round(sr*plan["frames"]/30))
    rng = np.random.default_rng(12)
    for index,shot in enumerate(plan["shots"]):
        start, end = [round(sr*shot[k]/30) for k in ("start","end")]
        t = np.arange(end-start)/sr
        fade = np.minimum(1,(len(t)/sr-t)*12)
        phrase = (146.83,196,220) if plan["setting"] in ("rain","space","city") else (174.61,220,261.63)
        root = phrase[index]
        sound = np.zeros_like(t)
        for part,ratio in enumerate([1,1.5,2.5,3,2]):
            u = np.maximum(t-part*min(.24,t[-1]/7),0)
            sound += .104*np.sin(2*np.pi*root*ratio*u)*(1-np.exp(-u*55))*np.exp(-u*2)
        # Air sweep at cut, tuned impact at the peak of the action.
        noise=np.convolve(rng.normal(size=t.size),np.ones(16)/16,'same')
        sound += noise*(.18*np.exp(-t*12)+(.044 if plan["setting"] in ("sea","rain") else .008))
        u=np.maximum(t-t[-1]*.5,0)
        freq={"jump":790,"spin":650,"wave":520,"sleep":221,"walk":330,"look":440,"dance":660}[shot["move"]]
        sound += .086*np.sin(2*np.pi*(freq*u+74*u*u))*np.exp(-u*8)
        mix[start:end] = sound*fade*np.minimum(1,t*200)
    with wave.open(str(path),"wb") as f:
        f.setparams((1,2,sr,0,"NONE","NONE"))
        f.writeframes((mix.clip(-.9,.9)*32767).astype('<i2').tobytes())


def subtitles(plan,path):
    def stamp(n):
        ms=round(1000*n/30)
        return f"00:00:{ms//1000:02},{ms%1000:03}"
    path.write_text("".join(
        f"{i}\n{stamp(s['start'])} --> {stamp(s['end'])}\n{s['text']}\n\n"
        for i,s in enumerate(plan["shots"],1)),encoding="utf8")


def render(plan, folder, update, cancel, draft=False):
    size=(540,960) if draft else (1080,1920)
    output=folder/"film.mp4"
    cmd=["ffmpeg","-v","error","-nostdin","-f","image2pipe","-vcodec","mjpeg","-threads","2",
         "-framerate","30","-i","pipe:0"]
    if not plan["quiet"]:
        score(plan,folder/"score.wav")
        cmd+=["-i",str(folder/"score.wav"),"-c:a","aac","-b:a","160k"]
    if plan["captions"]:
        subtitles(plan,folder/"captions.srt")
    cmd+=["-c:v","libx264","-threads","3","-preset","veryfast","-crf","17","-vf",
          "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p","-colorspace","bt709",
          "-color_primaries","bt709","-color_trc","bt709","-movflags","+faststart",str(output)]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--disable-background-networking","--disable-gpu"])
        try:
            page=browser.new_page(viewport={"width":1080,"height":1920},offline=True)
            page.evaluate(Path(__file__).with_name("studio.js").read_text(encoding="utf8"),dict(plan,draft=draft))
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stderr=subprocess.PIPE) as encoder:
                try:
                    for n in range(plan["frames"]):
                        if cancel.is_set():
                            raise RenderCancelled()
                        jpeg=page.evaluate("n=>{window.paint(n);return document.querySelector('canvas').toDataURL('image/jpeg',0.96).split(',')[1]}",n)
                        encoder.stdin.write(base64.b64decode(jpeg,validate=True))
                        if n%5==0:
                            update("Drawing frame %d of %d"%(n+1,plan["frames"]))
                    encoder.stdin.close()
                    if encoder.wait(timeout=35)!=0:
                        raise RuntimeError("FFmpeg failed to encode MP4")
                except BaseException:
                    if encoder.poll() is None:
                        encoder.kill()
                    raise
        finally:
            browser.close()
    update("Checking decoded frames and audio")
    return verify(output,plan,size)


def verify(path,plan,size):
    meta=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(path)],timeout=10))
    v=next(s for s in meta["streams"] if s["codec_type"]=="video")
    if ((v["width"],v["height"])!=size or v["r_frame_rate"]!="30/1" or
            int(v["nb_frames"])!=plan["frames"] or v["codec_name"]!="h264"):
        raise ValueError("Export does not match requested format")
    def decode(*options):
        return subprocess.check_output(["ffmpeg","-v","error","-xerror","-threads","2","-i",str(path),
                                        *options,"-"],timeout=25)
    frames=np.frombuffer(decode("-an","-vf","scale=54:96","-pix_fmt","rgb24","-f","rawvideo"),np.uint8).reshape(-1,96,54,3)
    changes=np.abs(np.diff(frames.astype(float),axis=0)).mean(axis=(1,2,3))
    if len(frames)!=plan["frames"] or frames.std((1,2)).max(axis=1).min()<4 or changes.mean()<.05:
        raise ValueError("Blank or static video detected")
    rms=None
    if not plan["quiet"]:
        audio=np.frombuffer(decode("-vn","-ac","1","-ar","16000","-f","f32le"),"<f4")
        rms=round(float(np.sqrt(np.mean(audio**2))),5)
        if not .002<rms<.8 or abs(len(audio)/16000-plan["frames"]/30)>.08:
            raise ValueError("Missing, silent or truncated soundtrack")
    return dict(width=size[0],height=size[1],fps=30,duration_seconds=float(v["duration"]),
                frames=len(frames),motion=round(float(changes.mean()),4),audio_rms=rms)
