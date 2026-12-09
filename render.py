#!/usr/bin/env python3
"""Story video proof of concept.

scenes.json -> animated SVG frames -> PNG -> FFmpeg -> MP4 (16:9 and 9:16)

Characters are defined once in scenes.json and drawn by the same code in
every scene, so they always look the same. Scenes only pick from a fixed
vocabulary (backgrounds, elements, actions). That is what lets Claude write
scenes.json automatically later.
"""
import json
import math
import os
import random
import shutil
import subprocess
from pathlib import Path

try:
    import cairosvg
except ImportError:  # only used for local testing
    cairosvg = None

ROOT = Path(__file__).parent
OUT = ROOT / "out"
STORY = ROOT / "scenes.json"
AUDIO = ROOT / "input" / "voiceover.mp3"

WORLD = 1600      # every scene is drawn on a 1600 x 1600 canvas
FADE = 0.35       # seconds of dip-to-black at the start/end of each scene
GROUND_Y = 900    # horizon line
FEET_Y = 1050     # where characters stand

# Each output format is a crop window of the world. The windows overlap in
# x 350-1250, y 350-1250: keep characters inside that safe zone.
FORMATS = {
    "16x9": {"w": 1280, "h": 720, "view": (0, 350, 1600, 900), "font": 44, "margin_v": 48},
    "9x16": {"w": 720, "h": 1280, "view": (350, 0, 900, 1600), "font": 40, "margin_v": 230},
}

PRESETS = {
    "day": {
        "sky": ("#6ec6ff", "#e3f7ff"), "ground": ("#7bc96f", "#4f9d45"),
        "hill": ("#92d67d", "#72c065"), "leaf": ("#2f9e44", "#37b24d", "#2b8a3e"),
        "sun": (1000, 470, "#ffd54a"), "window": "#8fd3ff",
    },
    "sunset": {
        "sky": ("#ff7e5f", "#ffdca3"), "ground": ("#6aa84f", "#4a7f3a"),
        "hill": ("#7fae60", "#648f4b"), "leaf": ("#4f8a34", "#5e9a3f", "#437a2d"),
        "sun": (950, 800, "#ff5f3d"), "window": "#ffd27a",
    },
    "night": {
        "sky": ("#080c2b", "#2b2f73"), "ground": ("#2e5a3c", "#224631"),
        "hill": ("#2f5f45", "#244d39"), "leaf": ("#1f5f33", "#246b3a", "#1b5230"),
        "sun": (1020, 520, "#f4f1d0"), "window": "#ffe08a",
    },
}

_rng = random.Random(7)
STARS = [(_rng.uniform(0, WORLD), _rng.uniform(0, 880), _rng.uniform(0, 6.28),
          _rng.uniform(1.6, 3.6)) for _ in range(80)]


def lerp(a, b, p):
    return a + (b - a) * p


def ease(p):
    return p * p * (3 - 2 * p)


# ---------------------------------------------------------------- background
def sky_svg(pre):
    top, bottom = pre["sky"]
    return (
        '<defs>'
        f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
        f'<stop offset="1" stop-color="{bottom}"/></linearGradient>'
        f'<linearGradient id="grd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{pre["ground"][0]}"/>'
        f'<stop offset="1" stop-color="{pre["ground"][1]}"/></linearGradient>'
        '</defs>'
        f'<rect x="0" y="0" width="{WORLD}" height="{GROUND_Y + 20}" fill="url(#sky)"/>'
    )


def land_svg(pre):
    h1, h2 = pre["hill"]
    return (
        f'<ellipse cx="320" cy="935" rx="720" ry="175" fill="{h1}"/>'
        f'<ellipse cx="1260" cy="945" rx="660" ry="135" fill="{h2}"/>'
        f'<rect x="0" y="{GROUND_Y}" width="{WORLD}" height="{WORLD - GROUND_Y}" fill="url(#grd)"/>'
    )


def sun_svg(t, pre):
    x, y, c = pre["sun"]
    rays = ""
    for i in range(12):
        a = i * math.pi / 6 + t * 0.3
        rays += (f'<line x1="{x + 98 * math.cos(a):.1f}" y1="{y + 98 * math.sin(a):.1f}" '
                 f'x2="{x + 132 * math.cos(a):.1f}" y2="{y + 132 * math.sin(a):.1f}" '
                 f'stroke="{c}" stroke-width="8" stroke-linecap="round" opacity="0.7"/>')
    pulse = 6 * math.sin(t * 2)
    return (f'{rays}<circle cx="{x}" cy="{y}" r="{105 + pulse:.1f}" fill="{c}" opacity="0.25"/>'
            f'<circle cx="{x}" cy="{y}" r="72" fill="{c}"/>')


def moon_svg(t, pre):
    x, y, c = pre["sun"]
    pulse = 5 * math.sin(t * 1.5)
    return (f'<circle cx="{x}" cy="{y}" r="{100 + pulse:.1f}" fill="{c}" opacity="0.18"/>'
            f'<circle cx="{x}" cy="{y}" r="62" fill="{c}"/>'
            f'<circle cx="{x - 20}" cy="{y - 12}" r="11" fill="#d9d5b0"/>'
            f'<circle cx="{x + 18}" cy="{y + 20}" r="8" fill="#d9d5b0"/>')


def stars_svg(t):
    out = ""
    for x, y, ph, r in STARS:
        k = 0.65 + 0.35 * math.sin(t * 2.2 + ph)
        out += f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r * k:.2f}" fill="#fff" opacity="{0.5 + 0.5 * k:.2f}"/>'
    return out


def clouds_svg(t):
    out = ""
    for y, s, speed, x0 in ((450, 1.0, 18, 200), (545, 1.4, 11, 900), (625, 0.8, 25, 1400)):
        x = (x0 + speed * t) % 2000 - 200
        out += (f'<g transform="translate({x:.1f},{y}) scale({s})" fill="#fff" opacity="0.92">'
                '<ellipse cx="0" cy="0" rx="90" ry="34"/><circle cx="-40" cy="-22" r="38"/>'
                '<circle cx="15" cy="-34" r="46"/><circle cx="62" cy="-10" r="30"/></g>')
    return out


def trees_svg(t, pre):
    c1, c2, c3 = pre["leaf"]
    out = ""
    for i, (x, s) in enumerate(((260, 1.0), (430, 0.8), (1180, 0.9), (1360, 1.1))):
        sway = 2.5 * math.sin(t * 1.6 + i * 1.3)
        out += (f'<g transform="translate({x},960) scale({s})">'
                '<rect x="-16" y="-170" width="32" height="170" rx="8" fill="#7a4a2b"/>'
                f'<g transform="rotate({sway:.2f},0,-170)">'
                f'<circle cx="0" cy="-230" r="85" fill="{c1}"/>'
                f'<circle cx="-60" cy="-190" r="60" fill="{c2}"/>'
                f'<circle cx="60" cy="-195" r="62" fill="{c3}"/></g></g>')
    return out


def house_svg(t, pre, x=1100):
    smoke = ""
    for k in range(4):
        ph = (t * 0.35 + k / 4) % 1
        smoke += (f'<circle cx="{x + 59 + ph * 30 + 8 * math.sin(ph * 9):.1f}" cy="{705 - ph * 170:.1f}" '
                  f'r="{12 + ph * 26:.1f}" fill="#fff" opacity="{0.6 * (1 - ph):.2f}"/>')
    win = pre["window"]
    return (f'{smoke}<g transform="translate({x},960)">'
            '<rect x="40" y="-235" width="28" height="70" fill="#8d6e63"/>'
            '<rect x="-110" y="-150" width="220" height="150" fill="#f4d9a8"/>'
            '<polygon points="-135,-150 0,-250 135,-150" fill="#c0392b"/>'
            '<rect x="-25" y="-95" width="50" height="95" rx="4" fill="#6d4c41"/>'
            f'<rect x="-88" y="-120" width="40" height="40" fill="{win}" stroke="#6d4c41" stroke-width="5"/>'
            f'<rect x="48" y="-120" width="40" height="40" fill="{win}" stroke="#6d4c41" stroke-width="5"/>'
            '</g>')


def birds_svg(t):
    out = ""
    for i in range(3):
        x = (100 + i * 260 + 60 * t) % 1900 - 150
        y = 520 + i * 60 + 20 * math.sin(t * 2 + i)
        flap = math.sin(t * 10 + i)
        out += (f'<path d="M-18,0 Q-9,{-14 * flap:.1f} 0,0 Q9,{-14 * flap:.1f} 18,0" '
                f'transform="translate({x:.1f},{y:.1f})" stroke="#2b2b3a" stroke-width="4" '
                'fill="none" stroke-linecap="round"/>')
    return out


def fireflies_svg(t):
    out = ""
    for i in range(14):
        ph = i * 1.7
        x = 450 + (i * 83) % 800 + 25 * math.sin(t * 0.9 + ph)
        y = 760 + (i * 47) % 260 + 20 * math.cos(t * 1.1 + ph)
        a = 0.35 + 0.65 * abs(math.sin(t * 2.2 + ph))
        out += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="10" fill="#ffeb7a" opacity="{a * 0.3:.2f}"/>'
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="#fff6b0" opacity="{a:.2f}"/>')
    return out


def balloon_svg(t, held=False):
    x, y = (760, 650) if held else (1010, 565)
    return (
        f'<path d="M{x},{y+35} Q{x-18},{y+90} {x-8},930" '
        'stroke="#555" stroke-width="3" fill="none"/>'
        f'<ellipse cx="{x}" cy="{y}" rx="43" ry="55" fill="#ed3038"/>'
        f'<ellipse cx="{x-13}" cy="{y-19}" rx="10" ry="17" fill="#ff9b9b"/>'
    )---------------------------------------------------------------- characters
def stool_svg(t):
    return (
        '<g transform="translate(680,1010)">'
        '<rect x="-65" y="-95" width="130" height="18" rx="5" fill="#b87538"/>'
        '<path d="M-52,-77 L-42,0 M52,-77 L42,0" stroke="#8b552b" stroke-width="13"/>'
        '</g>'
    )
def helper_bird_svg(t):
    return (
        '<g transform="translate(900,565)">'
        '<ellipse cx="0" cy="0" rx="30" ry="22" fill="#ffd34e"/>'
        '<path d="M-5,0 Q-35,-25 -42,-5 Q-25,18 -5,8Z" fill="#f3ad32"/>'
        '<circle cx="12" cy="-8" r="4" fill="#222"/>'
        '<path d="M28,-2 L45,4 L28,9Z" fill="#f28c28"/>'
        '<path d="M-12,18 L-15,29 M5,18 L8,29" stroke="#a66b25" stroke-width="3"/>'
        '</g>'
    )
def character_svg(c, t, x, action, mood, speaking, face, phase):
    """One character, feet at (x, FEET_Y). Same function for every scene."""
    s = c.get("scale", 1.0)
    skin, hair, shirt, pants = c["skin"], c["hair"], c["shirt"], c["pants"]
    tt = t + phase
    bob = 3 * math.sin(tt * 2.2)
    la = 3 * math.sin(tt * 2.2)
    ra = -la
    ll = rl = 0.0
    if action == "walk":
        sw = math.sin(tt * 7)
        ll, rl, la, ra = 24 * sw, -24 * sw, -20 * sw, 20 * sw
        bob = -6 * abs(math.sin(tt * 7))
    elif action == "wave":
        ra = -150 + 22 * math.sin(tt * 9)

    blink = 0.1 if (tt % 3.4) < 0.12 else 1.0
    leg_color = skin if c.get("dress") else pants

    legs = ""
    for px, a in ((-21, ll), (21, rl)):
        legs += (f'<g transform="rotate({a:.1f},{px},-150)">'
                 f'<rect x="{px - 11}" y="-150" width="22" height="146" rx="10" fill="{leg_color}"/>'
                 f'<ellipse cx="{px + 3}" cy="-4" rx="20" ry="9" fill="#3b2f2f"/></g>')

    arms = ""
    for px, a in ((-51, la), (51, ra)):
        arms += (f'<g transform="rotate({a:.1f},{px},-268)">'
                 f'<rect x="{px - 11}" y="-275" width="22" height="122" rx="11" fill="{shirt}"/>'
                 f'<circle cx="{px}" cy="-152" r="13" fill="{skin}"/></g>')

    hair_back = ""
    if c.get("hair_style") == "long":
        hair_back = f'<rect x="-62" y="-392" width="124" height="150" rx="48" fill="{hair}"/>'

    body = '<rect x="-48" y="-300" width="96" height="165" rx="40" fill="' + shirt + '"/>'
    if c.get("dress"):
        body += f'<path d="M-48,-190 L48,-190 L76,-70 L-76,-70 Z" fill="{shirt}"/>'

    if speaking:
        mouth = f'<ellipse cx="0" cy="-334" rx="11" ry="{4 + 9 * abs(math.sin(tt * 11)):.1f}" fill="#7b2d26"/>'
    elif mood == "sad":
        mouth = '<path d="M-14,-330 Q0,-342 14,-330" stroke="#7b2d26" stroke-width="4" fill="none" stroke-linecap="round"/>'
    else:
        mouth = '<path d="M-17,-340 Q0,-322 17,-340" stroke="#7b2d26" stroke-width="4" fill="none" stroke-linecap="round"/>'

    moustache = ""
    if c.get("moustache"):
        moustache = ('<path d="M-24,-346 Q-12,-356 0,-348 Q12,-356 24,-346 Q12,-338 0,-344 '
                     'Q-12,-338 -24,-346Z" fill="#f2f2f2"/>')

    tilt = 2 * math.sin(tt * 1.8)
    head = (
        f'<g transform="rotate({tilt:.2f},0,-318)">'
        f'<rect x="-12" y="-322" width="24" height="26" fill="{skin}"/>'
        f'<circle cx="0" cy="-362" r="58" fill="{skin}"/>'
        '<circle cx="-34" cy="-342" r="9" fill="#ff8a8a" opacity="0.35"/>'
        '<circle cx="34" cy="-342" r="9" fill="#ff8a8a" opacity="0.35"/>'
        f'<ellipse cx="-21" cy="-360" rx="6.5" ry="{8 * blink:.1f}" fill="#222"/>'
        f'<ellipse cx="21" cy="-360" rx="6.5" ry="{8 * blink:.1f}" fill="#222"/>'
        f'{mouth}{moustache}'
        f'<path d="M-62,-360 A62,62 0 0 1 62,-360 Q0,-388 -62,-360Z" fill="{hair}"/>'
        '</g>'
    )

    flip = -1 if face < 0 else 1
    return (
        f'<g transform="translate({x:.1f},{FEET_Y}) scale({s * flip:.3f},{s:.3f})">'
        '<ellipse cx="0" cy="3" rx="72" ry="13" fill="#000" opacity="0.18"/>'
        f'{legs}<g transform="translate(0,{bob:.1f})">{hair_back}{body}{arms}{head}</g></g>'
    )


# --------------------------------------------------------------------- frame
def viewbox(fmt, scene, p):
    bx, by, bw, bh = FORMATS[fmt]["view"]
    cam = scene.get("camera", {})
    z0, z1 = cam.get("zoom", [1.0, 1.0])
    z = lerp(z0, z1, ease(p))
    w, h = bw / z, bh / z
    x = bx + (bw - w) / 2 + cam.get("pan", 0) * (p - 0.5)
    y = by + (bh - h) / 2
    x = max(0, min(x, WORLD - w))
    y = max(0, min(y, WORLD - h))
    return x, y, w, h


def frame_svg(story, scene, fmt, t, dur):
    p = min(1.0, t / dur)
    pre = PRESETS[scene.get("background", "day")]
    els = set(scene.get("elements", []))
    parts = [sky_svg(pre)]
    if "sun" in els:
        parts.append(sun_svg(t, pre))
    if "moon" in els:
        parts.append(moon_svg(t, pre))
    if "stars" in els:
        parts.append(stars_svg(t))
    if "clouds" in els:
        parts.append(clouds_svg(t))
    parts.append(land_svg(pre))
    if "trees" in els:
        parts.append(trees_svg(t, pre))
    if "house" in els:
        parts.append(house_svg(t, pre))
    if "balloon" in els:
        parts.append(balloon_svg(t))

    if "balloon_held" in els:
        parts.append(balloon_svg(t, held=True))

    if "stool" in els:
        parts.append(stool_svg(t))

    if "helper_bird" in els:
        parts.append(helper_bird_svg(t))
    for i, m in enumerate(scene.get("cast", [])):
        c = story["characters"][m["id"]]
        x = lerp(m["x"], m["x_to"], p) if "x_to" in m else m["x"]
        parts.append(character_svg(c, t, x, m.get("action", "idle"), m.get("mood", "happy"),
                                   m.get("speaking", False), m.get("face", 1), i * 0.7))
    if "birds" in els:
        parts.append(birds_svg(t))
    if "fireflies" in els:
        parts.append(fireflies_svg(t))

    fade = max(0.0, 1 - t / FADE, (t - (dur - FADE)) / FADE)
    if fade > 0:
        parts.append(f'<rect x="0" y="0" width="{WORLD}" height="{WORLD}" fill="#000" opacity="{min(1.0, fade):.3f}"/>')

    spec = FORMATS[fmt]
    vx, vy, vw, vh = viewbox(fmt, scene, p)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{spec["w"]}" height="{spec["h"]}" '
            f'viewBox="{vx:.1f} {vy:.1f} {vw:.1f} {vh:.1f}">{"".join(parts)}</svg>')


def rasterize(svg, png_path):
    if cairosvg:
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png_path))
    else:  # fallback for local testing only
        svg_path = png_path.with_suffix(".svg")
        svg_path.write_text(svg, encoding="utf-8")
        subprocess.run(["convert", str(svg_path), str(png_path)], check=True)
        svg_path.unlink()


# ------------------------------------------------------- timing and subtitles
def audio_seconds(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], text=True)
    return float(out.strip())


def scene_durations(scenes, audio):
    """With a voiceover, split its length across scenes by text length.
    This is an approximation. Exact sync needs word timestamps (later step)."""
    if audio:
        total = audio_seconds(audio)
        weights = [max(1, len(s["text"])) for s in scenes]
        return [total * w / sum(weights) for w in weights]
    return [float(s.get("duration", 5)) for s in scenes]


def font_for(lang):
    query = {"hi": ":lang=hi", "or": ":lang=or"}.get(lang, ":lang=en")
    try:
        family = subprocess.check_output(["fc-match", "-f", "%{family}", query], text=True)
        return family.split(",")[0].strip() or "DejaVu Sans"
    except Exception:
        return "DejaVu Sans"


def ass_time(sec):
    cs = int(round(sec * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(path, fmt, scenes, starts, durs):
    spec = FORMATS[fmt]
    langs = sorted({s.get("lang", "hi") for s in scenes})
    lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {spec['w']}", f"PlayResY: {spec['h']}",
        "WrapStyle: 0", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
    ]
    for lang in langs:
        font = font_for(lang)
        print(f"  subtitle font for '{lang}': {font}")
    
        if lang == "hi":
            lines.append(
                f"Style: {lang},{font},{spec['font']},&H00FFFFFF,&H0000D7FF,&H00101010,&H99000000,"
                f"-1,0,0,0,100,100,0,0,1,3,1,2,50,50,{spec['margin_v']},1"
            )
        else:
            lines.append(
                f"Style: {lang},{font},{spec['font']},&H0000D7FF,&H0000D7FF,&H00FFFFFF,&H99000000,"
                f"1,0,0,0,100,100,0,0,3,2,2,2,50,50,{spec['margin_v']},1"
            )

    lines += ["", "[Events]",
              "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for s, st, d in zip(scenes, starts, durs):
        text = s["text"].replace("\n", "\\N")
        lines.append(f"Dialogue: 0,{ass_time(st + 0.2)},{ass_time(st + d - 0.2)},{s.get('lang', 'hi')},,0,0,0,,{text}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------- main
def render_format(fmt, story, durs, starts, audio):
    scenes = story["scenes"]
    fps = story.get("fps", 24)
    total_frames = round(sum(durs) * fps)
    frames = OUT / f"frames_{fmt}"
    frames.mkdir(parents=True)
    print(f"[{fmt}] rendering {total_frames} frames at {FORMATS[fmt]['w']}x{FORMATS[fmt]['h']}")

    idx = 0
    for i in range(total_frames):
        now = i / fps
        while idx < len(scenes) - 1 and now >= starts[idx + 1]:
            idx += 1
        svg = frame_svg(story, scenes[idx], fmt, now - starts[idx], durs[idx])
        rasterize(svg, frames / f"{i:05d}.png")
        if i % 60 == 0:
            print(f"  frame {i}/{total_frames}")

    ass = OUT / f"subs_{fmt}.ass"
    write_ass(ass, fmt, scenes, starts, durs)

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps),
           "-i", str(frames / "%05d.png")]
    if audio:
        cmd += ["-i", str(audio)]
    else:  # silent track so every player accepts the file
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    out_file = OUT / f"story_{fmt}.mp4"
    cmd += ["-vf", f"ass={ass}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-crf", "23", "-preset", "fast", "-c:a", "aac", "-b:a", "160k",
            "-shortest", "-movflags", "+faststart", str(out_file)]
    subprocess.run(cmd, check=True)
    shutil.rmtree(frames)
    print(f"[{fmt}] wrote {out_file.name} ({out_file.stat().st_size // 1024} KB)")


def main():
    story = json.loads(STORY.read_text(encoding="utf-8"))
    audio = AUDIO if AUDIO.exists() else None
    print("voiceover:", audio if audio else "none (silent track)")
    durs = scene_durations(story["scenes"], audio)
    starts = [sum(durs[:i]) for i in range(len(durs))]
    print("scene lengths (s):", [round(d, 2) for d in durs])

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    wanted = os.environ.get("FORMATS", "16x9,9x16").split(",")
    for fmt in wanted:
        render_format(fmt.strip(), story, durs, starts, audio)


if __name__ == "__main__":
    main()
