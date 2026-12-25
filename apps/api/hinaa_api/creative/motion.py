"""Editable, deterministic motion scenes. No generated code execution or cloud API."""
from __future__ import annotations

from functools import lru_cache
import io
import math
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field
from PIL import Image, ImageDraw, ImageFont


class MotionScene(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=90)
    subtitle: str = Field(default="", max_length=180)
    label: str = Field(default="HINA / MOTION", max_length=40)
    duration: float = Field(default=4, ge=1, le=10)
    accent: str = Field(default="#9f8cff", pattern=r"^#[0-9a-fA-F]{6}$")
    layout: str = Field(default="orbit", pattern=r"^(orbit|bars|steps|helix)$")


@lru_cache(maxsize=96)
def _font(size: int):
    for path in ("C:/Windows/Fonts/segoeuib.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size=size)


def motion_frame(scenes: list[MotionScene], time: float, width: int, height: int) -> Image.Image:
    elapsed = 0.0
    scene = scenes[-1]
    for item in scenes:
        scene = item
        if time < elapsed + item.duration:
            break
        elapsed += item.duration
    local = max(0, time - elapsed)
    progress = min(1, local / .85)
    ease = 1 - (1 - progress) ** 3
    stacked = height >= width
    scale = min(width / 540, height / 800) if stacked else min(width / 960, height / 540)
    image = Image.new("RGB", (width, height), "#0b1121")
    draw = ImageDraw.Draw(image)
    margin = max(4, int(42 * scale))
    accent = scene.accent
    cx, cy = (width // 2, int(height * .67)) if stacked else (int(width * .8), int(height * .48))
    radius = int((120 if stacked else 92) * scale)
    for ring in range(3, 0, -1):
        r = int(radius * (1.2 + ring * .18))
        draw.ellipse((cx-r, cy-r, cx+r, cy+r), outline="#1b2942", width=1)
    draw.line((margin, height-margin, width-margin, height-margin), fill="#303448", width=2)
    draw.line((margin, height-margin, margin + int((width-2*margin)*min(1,time/sum(s.duration for s in scenes))), height-margin), fill=accent, width=3)

    def fit(text, size, limit, max_height):
        # Keep even unbroken identifiers within the text column.
        for px in range(max(8, int(size * scale)), 3, -1):
            font = _font(px)
            lines, line = [], ""
            for word in text.split():
                candidate = (line + " " + word).strip()
                if draw.textlength(candidate, font=font) <= limit:
                    line = candidate
                    continue
                if line:
                    lines.append(line)
                line = ""
                for char in word:
                    if line and draw.textlength(line + char, font=font) > limit:
                        lines.append(line)
                        line = ""
                    line += char
            if line:
                lines.append(line)
            pitch = math.ceil(px * 1.28)
            if pitch * len(lines) <= max_height:
                break
        return font, lines, pitch

    column = width - 2 * margin if stacked else width * .55
    def block(text, size, top, space, color):
        font, lines, pitch = fit(text, size, column, space)
        for line in lines:
            draw.text((margin, top), line, font=font, fill=color, anchor="lt")
            top += pitch
        return top

    block(scene.label, 16, margin, height * .065, accent)
    y = int(height * (.14 if stacked else .24) + (1-ease)*22*scale)
    y = block(scene.title, 52, y, height * (.16 if stacked else .32), "#f5f3ff")
    block(scene.subtitle, 21, y + int(12*scale), height * (.13 if stacked else .24), "#b9c6de")
    if scene.layout == "helix":
        # A rotating double helix with perspective, sorted back to front.
        dots = []
        for row in range(33):
            v = row / 32
            phase = v * math.tau * 1.35 - local * 2.5
            ends = []
            for side in (1, -1):
                z = side * math.cos(phase)
                depth = 1 / (1 - .16 * z)
                x = cx + radius * .75 * side * math.sin(phase) * depth * ease
                y = cy + radius * (v - .5) * 2.25 * depth
                ends.append((x, y))
                dots.append((z, x, y, side))
            if row % 3 == 0:
                draw.line(ends, fill="#38506c", width=max(1, int(2*scale)))
        for z, x, y, side in sorted(dots):
            r = (5 + 2.7 * z) * scale
            color = (accent if side == 1 else "#d7efff") if z > -.35 else "#526886"
            draw.ellipse((x-r, y-r, x+r, y+r), fill=color)
    elif scene.layout == "orbit":
        draw.ellipse((cx-radius,cy-radius,cx+radius,cy+radius),outline="#383b54",width=max(2,int(3*scale)))
        for i in range(3):
            angle = local*.7+i*math.tau/3
            x,y=cx+math.cos(angle)*radius,cy+math.sin(angle)*radius
            r=12*scale*ease
            draw.ellipse((x-r,y-r,x+r,y+r),fill=accent)
        draw.text((cx,cy),"H",font=_font(max(10,int(40*scale))),fill="white",anchor="mm")
    else:
        for i in range(3):
            x=cx+(i-1)*40*scale
            amount=(35+i*27)*scale*max(0,min(1,(local-i*.15)/.8))*(1+.09*math.sin(local*4+i))
            y=cy+(i*16*scale if scene.layout=="steps" else 50*scale)
            draw.rounded_rectangle((x-13*scale,y-amount,x+13*scale,y+1),radius=5*scale,fill=accent)
    # Symmetric fade keeps hard scene boundaries out of the output.
    fade=min(1,local/.25,max(0,(scene.duration-local)/.25))
    return Image.blend(Image.new("RGB",image.size,"#10131e"),image,fade)


def render_motion_frames(scenes: list[MotionScene], width: int, height: int, fps: float) -> list[bytes]:
    duration=sum(s.duration for s in scenes)
    count=math.ceil(duration*fps)
    if not scenes or duration>30 or width*height>1280*720 or width%2 or height%2 or count>900:
        raise ValueError("Motion export requires even dimensions, up to 720p, 30 seconds and 900 frames.")
    frames=[]
    for i in range(count):
        buffer=io.BytesIO()
        motion_frame(scenes,i/fps,width,height).save(buffer,format="PNG")
        frames.append(buffer.getvalue())
    return frames
