"""Bounded offline inference. No service discovery, remote URLs, tool calls or code output."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time

import httpx
import numpy as np

MODEL = "Spark-X2.5-1.7B"
BEATS = ("opening", "turn", "resolve")
ACTIONS = ("look", "jump", "wave", "sleep", "spin", "walk", "dance")


def analyze(path):
    if path is None:
        return None
    # Sample only the owner's movie, never follow a playlist / external reference.
    raw = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-threads", "2", "-protocol_whitelist", "file",
        "-f", "mov", "-t", "30", "-i", str(path), "-an", "-sn", "-dn",
        "-vf", "fps=3,scale=54:96", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], capture_output=True, timeout=35, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 96, 54, 3).astype(np.float32)
    if len(frames)<3:
        raise ValueError("The MP4 needs at least one second of readable video.")
    delta = np.abs(np.diff(frames, axis=0)).mean(axis=(1,2,3))
    cuts = [0]
    for idx in np.flatnonzero(delta > max(15, np.median(delta)*2.2)):
        if idx+1-cuts[-1] >= 3:
            cuts.append(int(idx+1))
    palette = []
    for part in np.array_split(frames, 3):
        colors = part.reshape(-1, 3)
        vivid = colors[np.ptp(colors, axis=1)>60]
        pool = vivid if len(vivid)>100 else colors
        buckets, counts = np.unique((pool//32).astype(int), axis=0, return_counts=True)
        rgb = (buckets[counts.argmax()]*32+16).tolist()
        palette.append("#%02x%02x%02x" % tuple(rgb))
    return dict(samples=len(frames), palette=palette, motion=round(float(np.mean(delta)),2),
                estimated_cuts=[round(x/3,2) for x in cuts[1:]],
                pace=round(float(np.clip(1+np.mean(delta)/35,1,1.65)),3))


NO_CAPTIONS_RE = re.compile(
    r"\b(?:no|without|zero|hide|skip|omit|avoid|exclude|remove|don'?t\s+add|do\s+not\s+add|free\s+of)"
    r"\s+(?:on[- ]?screen\s+)?(?:any\s+)?(?:text|captions?|subtitles?|overlays?|labels?|words?|titles?)\b"
    r"|\b(?:text|caption|subtitle|overlay|label)[- ]?free\b",
    re.I,
)
WANT_CAPTIONS_RE = re.compile(
    r"\b(?:with|add|include|show|use|put|burn|write|display)\s+(?:on[- ]?screen\s+)?(?:text|captions?|subtitles?|titles?|labels?|overlays?|typography|words?)\b"
    r"|\b(?:captions?|subtitles?|typography|text\s+overlay|kinetic\s+(?:text|type|typography)|title\s+card|random\s+text)\b",
    re.I,
)
UNSUPPORTED_SUBJECT_RE = re.compile(
    r"\b(?:fox|wolf|wolves|bear|deer|stag|rabbit|bunny|hare|squirrel|lion|tiger|leopard|cheetah|panther|"
    r"elephant|giraffe|zebra|monkey|ape|gorilla|panda|koala|penguin|whale|shark|dolphin|octopus|jellyfish|"
    r"turtle|frog|snake|lizard|crocodile|eagle|hawk|falcon|owl|swan|flamingo|duck|crow|raven|parrot|"
    r"butterfly|butterflies|bee|bees|firefly|fireflies|dragon|unicorn|phoenix|griffin|monster|alien|ghost|"
    r"zombie|vampire|dinosaur|dog|cat|puppy|kitten|horse|pony|cow|sheep|goat|pig|chicken|"
    r"human|person|people|man|woman|girl|boy|child|kid|baby|couple|crowd|dancer|singer|actor|hero|warrior|"
    r"knight|samurai|ninja|pirate|wizard|witch|mermaid|fairy|angel|astronaut|explorer|hiker|runner|"
    r"swimmer|cyclist|driver|pilot|soldier|princess|prince|king|queen|radha|krishna|"
    r"car|truck|van|bus|train|tram|subway|airplane|plane|jet|helicopter|rocket|spaceship|ufo|"
    r"ship|boat|yacht|sailboat|canoe|kayak|submarine|bicycle|bike|motorcycle|scooter)\b",
    re.I,
)
ACTION_SUBJECT_RE = re.compile(
    r"\b(?:a|an|the)\s+([a-z]{3,20})\s+(?:runs?|running|walks?|walking|flies?|flying|swims?|swimming|"
    r"chases?|chasing|gallops?|galloping|leaps?|leaping|sprints?|sprinting|rides?|riding|climbs?|climbing|"
    r"fights?|fighting|skates?|skating|prowls?|prowling|hunts?|hunting|soars?|soaring|dances?|dancing|"
    r"jumps?|jumping|waves?|waving)\b",
    re.I,
)
ALLOWED_ACTION_SUBJECTS = frozenset({
    "robot", "bot", "mascot", "sun", "moon", "star", "stars", "cloud", "clouds",
    "wave", "waves", "rain", "raindrop", "raindrops", "drop", "drops", "flower", "flowers",
    "petal", "petals", "leaf", "leaves", "tree", "trees", "shadow", "shadows", "light",
    "camera", "text", "title", "word", "words", "paper", "collage", "card", "shape", "shapes",
    "horizon", "sky", "sea", "ocean", "city", "mountain", "mountains", "sunrise", "sunset",
})


def parse(prompt):
    if re.search(r"\b(?:landscape format|horizontal|widescreen|square|16:9|1:1|4k|photoreal\w*|live.action|voiceover|singing)\b",prompt,re.I):
        raise ValueError("Local film supports vertical 2D animation with instrumental audio and text only.")
    m = re.search(r"(\d+(?:\.\d+)?)\s*[- ]?\s*(?:seconds?|secs?|s)\b",prompt,re.I)
    seconds = float(m[1]) if m else 6
    if not 3 <= seconds <= 15 or re.search(r"\b(minutes?|hours?)\b",prompt,re.I):
        raise ValueError("Choose 3 to 15 seconds for local rendering.")
    setting = next((s for s,pat in (
        ("sunrise",r"sunrise|sun rises|dawn|daybreak"),
        ("sunset",r"sunset|dusk"),
        ("space",r"moon|space|planet|galaxy|orbit|stars?"),
        ("rain",r"rain|storm|drizzle"),
        ("city",r"city|town|skyline|rooftop"),
        ("meadow",r"meadow|field|flowers?|hills?|mountain|forest|grass"),
        ("sea",r"beach|sea\b|ocean|waves?"),
        ("paper",r"kinetic|typography|collage|paper|random text"),
    ) if re.search(pat,prompt,re.I)), None)
    if not setting:
        raise ValueError("Choose a supported scene: sunrise, sunset, sea, meadow, city, rain, space or paper collage.")
    subj_match = UNSUPPORTED_SUBJECT_RE.search(prompt)
    if subj_match:
        raise ValueError(
            f"The local 2D renderer cannot draw '{subj_match.group(0)}'. "
            "It only supports landscapes (sunrise, sunset, sea, meadow, city, rain, space, paper collage) "
            "with an optional small robot. Use a capable provider or adjust the brief."
        )
    for am in ACTION_SUBJECT_RE.finditer(prompt):
        noun = am.group(1).lower()
        if noun not in ALLOWED_ACTION_SUBJECTS:
            raise ValueError(
                f"The local 2D renderer cannot animate '{noun}'. "
                "It only supports landscapes (sunrise, sunset, sea, meadow, city, rain, space, paper collage) "
                "with an optional small robot. Use a capable provider or adjust the brief."
            )
    title = next(iter(re.findall('[“"]([^”"\\n]{1,60})[”"]',prompt)),None)
    if title is not None:
        title = re.sub(r"\s+", " ", "".join(ch for ch in title if ch.isprintable())).strip() or None
    no_captions = bool(NO_CAPTIONS_RE.search(prompt))
    wants_captions = bool(WANT_CAPTIONS_RE.search(prompt) or title is not None)
    captions = wants_captions and not no_captions
    return dict(setting=setting, frames=round(seconds*30), robot=bool(re.search(r"robot|bot\b|mascot",prompt,re.I)),
                water=bool(re.search(r"\b(?:beach|sea|ocean|waves?|lake)\b",prompt,re.I)),
                quiet=bool(re.search(r"silent|no (?:audio|sound)",prompt,re.I)),
                captions=captions,
                title=title if captions else None)


def model_files():
    root = Path.home()/".ollama"/"models"
    manifest = root/"manifests"/"registry.ollama.ai"/"SparkLLM"/MODEL/"latest"
    binary = Path(os.environ["LOCALAPPDATA"])/"Programs/Ollama/lib/ollama/llama-server.exe"
    layer = json.loads(manifest.read_text())["layers"][0]
    if not re.fullmatch("sha256:[0-9a-f]{64}",layer["digest"]):
        raise ValueError("Unexpected local model manifest.")
    blob = root/"blobs"/layer["digest"].replace(":","-")
    if not binary.is_file() or blob.stat().st_size != layer["size"]:
        raise ValueError("Local Spark model or llama-server missing.")
    return binary,blob


@contextlib.contextmanager
def local_model(cancel):
    binary,blob = model_files()
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port = s.getsockname()[1]
    host = f"http://127.0.0.1:{port}"
    env = {k:v for k,v in os.environ.items() if k.upper() in
           {"PATH","TEMP","TMP","USERPROFILE","SYSTEMROOT","LOCALAPPDATA","APPDATA","WINDIR"}}
    cmd = [str(binary),"-m",str(blob),"--offline","--host","127.0.0.1","--port",str(port),
           "--cors-origins",host,"--no-webui","--no-slots","--no-mmproj","--no-warmup",
           "--reasoning","off","--reasoning-budget","0","-ngl","0","-t","4","-tb","4",
           "-c","2048","-np","1","--alias",MODEL]
    p = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        with httpx.Client(base_url=host,trust_env=False,timeout=38) as client:
            for _ in range(80):
                if cancel.wait(.25) or p.poll() is not None:
                    raise RuntimeError("Local model stopped during startup.")
                try:
                    if client.get("/health",timeout=1).status_code==200 and p.poll() is None:
                        break
                except httpx.TransportError:
                    pass
            else:
                raise TimeoutError("Local model load timed out")
            yield client
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(10)


def direct(prompt,reference,cancel):
    spec = parse(prompt)
    properties = {}
    if spec["captions"]:
        for beat in BEATS:
            properties[beat] = {"type":"string","minLength":2,"maxLength":42}
            properties[beat+"_move"] = {"type":"string","enum":list(ACTIONS)}
        directive = (
            "Direct a 3-shot illustrated short. JSON only. Write three DISTINCT English captions, "
            "2 to 5 words each, strictly grounded in the brief's own scene and subject. "
            "Do NOT invent technical jargon, unrelated scientific terms, notes, timestamps, or instructions. "
            "Opening sets the scene, turn introduces a change, resolve shows a payoff. "
            "Choose a different move for each shot. Brief: "+prompt
        )
    else:
        for beat in BEATS:
            properties[beat+"_move"] = {"type":"string","enum":list(ACTIONS)}
        directive = (
            "Direct a 3-shot illustrated short with NO captions or text overlays. JSON only. "
            "Choose a different camera/character move for each shot (opening_move, turn_move, resolve_move). "
            "Brief: "+prompt
        )
    schema = dict(type="object",properties=properties,required=list(properties),additionalProperties=False)
    if reference:
        directive += f" Reference color progression {reference['palette']}, motion {reference['motion']}."
    with local_model(cancel) as client:
        for attempt in range(2):
            r = client.post("/v1/chat/completions",json=dict(model=MODEL,temperature=.45,seed=84+attempt,
                messages=[dict(role="user",content=directive)],max_tokens=180 if spec["captions"] else 90,
                response_format=dict(type="json_object",schema=schema)))
            r.raise_for_status()
            if cancel.is_set():
                raise RuntimeError("Stopped during planning.")
            try:
                plan = json.loads(r.json()["choices"][0]["message"]["content"])
                moves = [plan[b+"_move"] for b in BEATS]
                if not all(x in ACTIONS for x in moves):
                    raise ValueError("Invalid action")
                if spec["captions"]:
                    captions = [re.sub(r"\s+", " ", plan[b]).strip() for b in BEATS]
                    if (len({re.sub(r"\W","",x.lower()) for x in captions})==3
                            and all(1<len(x)<=42 and len(x.split())<=8 and x.isprintable() for x in captions)):
                        break
                else:
                    captions = ["", "", ""]
                    break
            except (ValueError,KeyError,TypeError,AttributeError):
                pass
            directive += (
                " Retry. Use three different original captions grounded in the brief."
                if spec["captions"] else " Retry. Pick valid actions from the enum."
            )
        else:
            raise ValueError("Spark returned an incomplete or repetitive storyboard twice. Try a more specific brief.")
    if spec["captions"] and spec["title"]:
        captions[0]=spec["title"]
    # Anchor motions to explicit verbs, even when the model picked a conflicting pose.
    if spec["robot"]:
        for i,text in enumerate(captions):
            for word,action in (("step","walk"),("danc","dance"),("jump","jump"),("wav","wave"),
                                ("spin","spin"),("leap","jump"),("walk","walk"),("sleep","sleep")):
                if re.search(r"\b"+word,text,re.I):
                    moves[i]=action
                    break
            if moves[i]=="sleep" and not re.search("sleep|nap|rest|dream",text+" "+prompt,re.I):
                moves[i]="look"
        if re.search(r"\bdanc",prompt,re.I):
            moves[1]="dance"
    n=spec["frames"]
    split=[0,round(n*.3),round(n*.67),n]
    if reference and reference["estimated_cuts"]:
        last=reference["samples"]/3
        for i in (1,2):
            near=min(reference["estimated_cuts"],key=lambda t:abs(t/last-split[i]/n))
            if abs(near/last-split[i]/n)<.1:
                split[i]=round(n*near/last)
    return dict(**spec,reference=reference,model=MODEL,attempts=attempt+1,shots=[
        dict(text=captions[i],move=moves[i],start=split[i],end=split[i+1]) for i in range(3)])
