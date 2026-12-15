#!/usr/bin/env python3
"""Story video renderer with articulated 2D actions and prop timelines.
Scene elements may include stool_carried; stool_attach_start controls when
the stool moves from the ground to the active character during the scene.
"""
import base64, json, math, random, shutil, subprocess
from pathlib import Path
try:
    import cairosvg
except ImportError:
    cairosvg = None

ROOT=Path(__file__).parent
OUT=ROOT/"out"
STORY=ROOT/"scenes.json"
AUDIO=ROOT/"input"/"voiceover.mp3"
WORLD,FADE,GROUND_Y,FEET_Y=1600,.35,900,1050
FORMATS={"16x9":{"w":1280,"h":720,"view":(0,350,1600,900),"font":44,"margin_v":48},
         "9x16":{"w":720,"h":1280,"view":(350,0,900,1600),"font":40,"margin_v":230}}
PRESETS={
"day":{"sky":("#6ec6ff","#e3f7ff"),"ground":("#7bc96f","#4f9d45"),"hill":("#92d67d","#72c065"),"leaf":("#2f9e44","#37b24d","#2b8a3e"),"sun":(1000,470,"#ffd54a"),"window":"#8fd3ff"},
"sunset":{"sky":("#ff7e5f","#ffdca3"),"ground":("#6aa84f","#4a7f3a"),"hill":("#7fae60","#648f4b"),"leaf":("#4f8a34","#5e9a3f","#437a2d"),"sun":(950,800,"#ff5f3d"),"window":"#ffd27a"},
"night":{"sky":("#080c2b","#2b2f73"),"ground":("#2e5a3c","#224631"),"hill":("#2f5f45","#244d39"),"leaf":("#1f5f33","#246b3a","#1b5230"),"sun":(1020,520,"#f4f1d0"),"window":"#ffe08a"}}
_rng=random.Random(7)
STARS=[(_rng.uniform(0,WORLD),_rng.uniform(0,880),_rng.uniform(0,6.28),_rng.uniform(1.6,3.6)) for _ in range(80)]
def lerp(a,b,p): return a+(b-a)*p
def clamp(v,lo=0.,hi=1.): return max(lo,min(hi,v))
def ease(p):
    p=clamp(p); return p*p*(3-2*p)

def sky_svg(pre):
    a,b=pre["sky"]
    return ('<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">'
    f'<stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'
    f'<linearGradient id="grd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{pre["ground"][0]}"/>'
    f'<stop offset="1" stop-color="{pre["ground"][1]}"/></linearGradient></defs><rect width="{WORLD}" height="{GROUND_Y+20}" fill="url(#sky)"/>')
def land_svg(pre):
    a,b=pre["hill"]
    return f'<ellipse cx="320" cy="935" rx="720" ry="175" fill="{a}"/><ellipse cx="1260" cy="945" rx="660" ry="135" fill="{b}"/><rect y="{GROUND_Y}" width="{WORLD}" height="{WORLD-GROUND_Y}" fill="url(#grd)"/>'
def sun_svg(t,pre):
    x,y,c=pre["sun"]
    rays="".join(f'<line x1="{x+98*math.cos(i*math.pi/6+t*.3):.1f}" y1="{y+98*math.sin(i*math.pi/6+t*.3):.1f}" x2="{x+132*math.cos(i*math.pi/6+t*.3):.1f}" y2="{y+132*math.sin(i*math.pi/6+t*.3):.1f}" stroke="{c}" stroke-width="8" stroke-linecap="round" opacity=".7"/>' for i in range(12))
    return rays+f'<circle cx="{x}" cy="{y}" r="{105+6*math.sin(t*2):.1f}" fill="{c}" opacity=".25"/><circle cx="{x}" cy="{y}" r="72" fill="{c}"/>'
def moon_svg(t,pre):
    x,y,c=pre["sun"]
    return f'<circle cx="{x}" cy="{y}" r="{100+5*math.sin(t*1.5):.1f}" fill="{c}" opacity=".18"/><circle cx="{x}" cy="{y}" r="62" fill="{c}"/>'
def stars_svg(t):
    return "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r*(.65+.35*math.sin(t*2.2+ph)):.2f}" fill="#fff" opacity=".8"/>' for x,y,ph,r in STARS)
def clouds_svg(t):
    out=""
    for y,s,v,x0 in ((450,1,18,200),(545,1.4,11,900),(625,.8,25,1400)):
        x=(x0+v*t)%2000-200
        out+=f'<g transform="translate({x:.1f},{y}) scale({s})" fill="#fff"><ellipse rx="90" ry="34"/><circle cx="-40" cy="-22" r="38"/><circle cx="15" cy="-34" r="46"/><circle cx="62" cy="-10" r="30"/></g>'
    return out
def trees_svg(t,pre):
    c1,c2,c3=pre["leaf"]; out=""
    for i,(x,s) in enumerate(((260,1),(430,.8),(1180,.9),(1360,1.1))):
        sw=2.5*math.sin(t*1.6+i*1.3)
        out+=f'<g transform="translate({x},960) scale({s})"><rect x="-16" y="-170" width="32" height="170" rx="8" fill="#7a4a2b"/><g transform="rotate({sw:.2f},0,-170)"><circle cy="-230" r="85" fill="{c1}"/><circle cx="-60" cy="-190" r="60" fill="{c2}"/><circle cx="60" cy="-195" r="62" fill="{c3}"/></g></g>'
    return out
def house_svg(t,pre,x=1100):
    return f'<g transform="translate({x},960)"><rect x="40" y="-235" width="28" height="70" fill="#8d6e63"/><rect x="-110" y="-150" width="220" height="150" fill="#f4d9a8"/><polygon points="-135,-150 0,-250 135,-150" fill="#c0392b"/><rect x="-25" y="-95" width="50" height="95" fill="#6d4c41"/><rect x="-88" y="-120" width="40" height="40" fill="{pre["window"]}"/><rect x="48" y="-120" width="40" height="40" fill="{pre["window"]}"/></g>'
def birds_svg(t):
    out=""
    for i in range(3):
        x=(100+i*260+60*t)%1900-150; y=520+i*60+20*math.sin(t*2+i); f=math.sin(t*10+i)
        out+=f'<path d="M-18,0 Q-9,{-14*f:.1f} 0,0 Q9,{-14*f:.1f} 18,0" transform="translate({x:.1f},{y:.1f})" stroke="#2b2b3a" stroke-width="4" fill="none"/>'
    return out
def fireflies_svg(t):
    out=""
    for i in range(14):
        ph=i*1.7; x=450+(i*83)%800+25*math.sin(t*.9+ph); y=760+(i*47)%260+20*math.cos(t*1.1+ph); a=.35+.65*abs(math.sin(t*2.2+ph))
        out+=f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="#ffeb7a" opacity="{a*.4:.2f}"/>'
    return out

def prop_state(scene,p,name,default):
    spec=scene.get("props",{}).get(name)
    if not isinstance(spec,dict): return default
    q=ease((p-spec.get("start",0))/max(.001,spec.get("end",1)-spec.get("start",0)))
    return lerp(spec.get("from",default),spec.get("to",default),q)
def balloon_svg(t,x=1010,y=565):
    b=8*math.sin(t*2.3)
    return f'<path d="M{x},{y+35+b:.1f} Q{x-18},{y+90+b:.1f} {x-8},930" stroke="#555" stroke-width="3" fill="none"/><ellipse cx="{x}" cy="{y+b:.1f}" rx="43" ry="55" fill="#ed3038"/><ellipse cx="{x-13}" cy="{y-19+b:.1f}" rx="10" ry="17" fill="#ff9b9b"/>'
def stool_svg(t,x=680,y=1010,tilt=0):
    return f'<g transform="translate({x:.1f},{y:.1f}) rotate({tilt:.1f})"><rect x="-65" y="-95" width="130" height="18" rx="5" fill="#b87538"/><path d="M-52,-77 L-42,0 M52,-77 L42,0" stroke="#8b552b" stroke-width="13"/></g>'
def carried_stool_svg(t,x,y,scale=0.62,tilt=12):
    """Small stool held beside the character; follows the character position."""
    sway=2.5*math.sin(t*5)
    return (f'<g transform="translate({x:.1f},{y:.1f}) rotate({tilt+sway:.1f}) scale({scale})">'
            '<rect x="-65" y="-95" width="130" height="18" rx="5" fill="#b87538"/>'
            '<path d="M-52,-77 L-42,0 M52,-77 L42,0" stroke="#8b552b" stroke-width="13"/>'
            '</g>')

def helper_bird_svg(t,x=900,y=565):
    flap=24*math.sin(t*12)
    return f'<g transform="translate({x:.1f},{y:.1f})"><ellipse rx="30" ry="22" fill="#ffd34e"/><path d="M-5,0 Q-35,{-25-flap:.1f} -42,-5 Q-25,18 -5,8Z" fill="#f3ad32"/><circle cx="12" cy="-8" r="4" fill="#222"/><path d="M28,-2 L45,4 L28,9Z" fill="#f28c28"/><path d="M-12,18 L-15,29 M5,18 L8,29" stroke="#a66b25" stroke-width="3"/></g>'

def pose_for(action,q,t):
    p={"bob":2*math.sin(t*2),"tilt":0,"head":0,"ll":0,"rl":0,"la":0,"ra":0,"lift":0,"crouch":0}
    w=math.sin(t*8)
    if action in ("walk","carry"):
        z=math.sin(q*math.pi*8); p.update(bob=-7*abs(z),ll=27*z,rl=-27*z,la=-22*z,ra=22*z,tilt=3*z)
    elif action=="run":
        z=math.sin(q*math.pi*12); p.update(bob=-13*abs(z),ll=42*z,rl=-42*z,la=-48*z,ra=48*z,tilt=9)
    elif action in ("bend","pick_up","place"):
        z=math.sin(math.pi*q); p.update(crouch=32*z,tilt=10*z,la=-65*z,ra=-65*z)
    elif action=="lift": p.update(lift=22*math.sin(math.pi*q),la=-105,ra=-105,tilt=-7)
    elif action=="climb":
        z=math.sin(q*math.pi*6); p.update(bob=-18*abs(z),ll=38*z,rl=-38*z,la=-55+25*z,ra=-55-25*z,lift=28*ease(q))
    elif action in ("reach","grab"): p.update(la=-105+8*w,ra=-115+8*math.sin(t*8),head=-10)
    elif action=="wave": p.update(ra=-145+20*w,head=4*math.sin(t*2))
    elif action=="celebrate": p.update(la=-145+15*w,ra=-145-15*w,bob=-10*abs(math.sin(t*6)))
    elif action=="look": p.update(head=12*math.sin(t*1.5))
    return p

def character_svg(c,t,x,action,mood,speaking,face,phase,q=0):
    s=c.get("scale",1); skin,hair,shirt,pants=c["skin"],c["hair"],c["shirt"],c["pants"]; tt=t+phase
    po=pose_for(action,q,tt); blink=.1 if tt%3.4<.12 else 1
    legs=""
    for px,a in ((-21,po["ll"]),(21,po["rl"])):
        legs+=f'<g transform="rotate({a:.1f},{px},-150)"><rect x="{px-11}" y="-150" width="22" height="146" rx="10" fill="{pants}"/><ellipse cx="{px+3}" cy="-4" rx="20" ry="9" fill="#3b2f2f"/></g>'
    arms=""
    for px,a in ((-51,po["la"]),(51,po["ra"])):
        arms+=f'<g transform="rotate({a:.1f},{px},-268)"><rect x="{px-11}" y="-275" width="22" height="122" rx="11" fill="{shirt}"/><circle cx="{px}" cy="-152" r="13" fill="{skin}"/></g>'
    crouch=po["crouch"]
    body=f'<rect x="-48" y="{-300+crouch:.1f}" width="96" height="165" rx="40" fill="{shirt}"/>'
    mouth=(f'<ellipse cx="0" cy="-334" rx="11" ry="{4+9*abs(math.sin(tt*11)):.1f}" fill="#7b2d26"/>' if speaking else
           ('<path d="M-14,-330 Q0,-342 14,-330" stroke="#7b2d26" stroke-width="4" fill="none"/>' if mood=="sad" else
            '<path d="M-17,-340 Q0,-322 17,-340" stroke="#7b2d26" stroke-width="4" fill="none"/>'))
    head=f'<g transform="translate(0,{-crouch*.35:.1f}) rotate({po["head"]:.1f},0,-318)"><rect x="-12" y="-322" width="24" height="26" fill="{skin}"/><circle cy="-362" r="58" fill="{skin}"/><ellipse cx="-21" cy="-360" rx="6.5" ry="{8*blink:.1f}" fill="#222"/><ellipse cx="21" cy="-360" rx="6.5" ry="{8*blink:.1f}" fill="#222"/>{mouth}<path d="M-62,-360 A62,62 0 0 1 62,-360 Q0,-388 -62,-360Z" fill="{hair}"/></g>'
    flip=-1 if face<0 else 1
    return f'<g transform="translate({x:.1f},{FEET_Y-po["lift"]:.1f}) scale({s*flip:.3f},{s:.3f})"><ellipse rx="72" ry="13" cy="3" fill="#000" opacity=".18"/><g transform="rotate({po["tilt"]:.1f},0,-180) translate(0,{po["bob"]:.1f})">{legs}{body}{arms}{head}</g></g>'

_SPRITE_CACHE = {}

def sprite_character_svg(c, t, x, action, mood, speaking, face, phase, q=0,
                        previous_action=None, blend=1.0):
    """Render the matching transparent pose; briefly crossfade between timeline poses."""
    folder = c.get("sprite_dir")
    if not folder:
        return character_svg(c,t,x,action,mood,speaking,face,phase,q)

    pose_files = {
        "idle": "idle.png", "walk": "walk.png", "run": "run.png",
        "talk": "talk.png", "wave": "talk.png",
        "look": "look_up.png", "look_up": "look_up.png",
        "bend": "bend_pick.png", "pick_up": "bend_pick.png",
        "lift": "lift.png", "carry": "carry.png", "place": "place.png",
        "climb": "climb_on_stool.png", "climb_on_stool": "climb_on_stool.png",
        "stand_on_stool": "stand_on_stool.png", "reach": "reach.png",
        "grab": "get_balloon.png", "get_balloon": "get_balloon.png",
        "celebrate": "celebrate.png", "with_bird": "with_bird.png",
    }

    def image_for(which):
        name = pose_files.get(which, "idle.png")
        path = (ROOT / folder / name).resolve()
        try:
            path.relative_to(ROOT.resolve())
        except ValueError:
            return None
        if not path.is_file():
            path = (ROOT / folder / "idle.png").resolve()
            if not path.is_file():
                return None
        key = str(path)
        if key not in _SPRITE_CACHE:
            _SPRITE_CACHE[key] = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        scale = float(c.get("scale", 1.5))
        w = float(c.get("sprite_width", 400)) * scale
        h = float(c.get("sprite_height", 600)) * scale
        float_y = -2.5 * math.sin((t + phase) * 5.0)
        left = x - w / 2
        top = FEET_Y - h + float_y
        flip = -1 if face < 0 else 1
        transform = f"translate({2*x:.1f},0) scale(-1,1)" if flip < 0 else ""
        return (f'<g transform="{transform}"><image href="{_SPRITE_CACHE[key]}" '
                f'x="{left:.1f}" y="{top:.1f}" width="{w:.1f}" height="{h:.1f}" '
                'preserveAspectRatio="xMidYMax meet"/></g>')

    current = image_for(action)
    if current is None:
        return character_svg(c,t,x,action,mood,speaking,face,phase,q)
    if previous_action and previous_action != action and blend < 1.0:
        previous = image_for(previous_action)
        if previous:
            b = clamp(blend)
            return (f'<g opacity="{1-b:.3f}">{previous}</g>'
                    f'<g opacity="{b:.3f}">{current}</g>')
    return current

def viewbox(fmt,scene,p):
    bx,by,bw,bh=FORMATS[fmt]["view"]; cam=scene.get("camera",{}); z=lerp(*cam.get("zoom",[1,1]),ease(p)); w,h=bw/z,bh/z
    x=bx+(bw-w)/2+cam.get("pan",0)*(p-.5); y=by+(bh-h)/2
    return max(0,min(x,WORLD-w)),max(0,min(y,WORLD-h)),w,h

def frame_svg(story,scene,fmt,t,dur):
    p=clamp(t/max(.001,dur)); pre=PRESETS.get(scene.get("background","day"),PRESETS["day"]); els=set(scene.get("elements",[])); parts=[sky_svg(pre)]
    if "sun" in els: parts.append(sun_svg(t,pre))
    if "moon" in els: parts.append(moon_svg(t,pre))
    if "stars" in els: parts.append(stars_svg(t))
    if "clouds" in els: parts.append(clouds_svg(t))
    parts.append(land_svg(pre))
    if "trees" in els: parts.append(trees_svg(t,pre))
    if "house" in els: parts.append(house_svg(t,pre))
    if "balloon" in els: parts.append(balloon_svg(t,prop_state(scene,p,"balloon_x",1010),prop_state(scene,p,"balloon_y",565)))
    if "balloon_held" in els: parts.append(balloon_svg(t,prop_state(scene,p,"held_balloon_x",760),prop_state(scene,p,"held_balloon_y",650)))
    # Before pickup, keep the stool on the ground. After the configured
    # normalized scene time, attach it to Chintu while the carry action runs.
    stool_attach_start = clamp(scene.get("stool_attach_start", 0.0))
    stool_is_carried = "stool_carried" in els and p >= stool_attach_start
    if "stool" in els and not stool_is_carried:
        parts.append(stool_svg(t,prop_state(scene,p,"stool_x",680),prop_state(scene,p,"stool_y",1010),prop_state(scene,p,"stool_tilt",0)))
    if "helper_bird" in els: parts.append(helper_bird_svg(t,prop_state(scene,p,"bird_x",900),prop_state(scene,p,"bird_y",565)))
    for i,m in enumerate(scene.get("cast",[])):
        c=story["characters"][m["id"]]; x=lerp(m.get("x",650),m.get("x_to",m.get("x",650)),ease(p))
        action=m.get("action","idle"); q=p; previous_action=None; blend=1.0
        timeline=m.get("timeline",[])
        for j,item in enumerate(timeline):
            if p>=item.get("start",0):
                previous_action = (timeline[j-1].get("action",m.get("action","idle")) if j>0 else m.get("action","idle"))
                action=item.get("action",action)
                q=clamp((p-item.get("start",0))/max(.001,item.get("end",1)-item.get("start",0)))
                # 0.18 of each new action is a short visual crossfade from the previous pose.
                blend=ease(q/0.18) if j>0 else 1.0
        parts.append(sprite_character_svg(c,t,x,action,m.get("mood","happy"),m.get("speaking",False),m.get("face",1),i*.7,q,previous_action,blend))
        if stool_is_carried and m.get("id") == scene.get("stool_carried_by", "chintu") and not c.get("sprite_dir"):
            # Vector fallback needs a separate carried stool; the carry PNG already includes it.
            attach_x = x + (58 if m.get("face",1) >= 0 else -58)
            attach_y = FEET_Y - 185
            parts.append(carried_stool_svg(t, attach_x, attach_y))
    if "birds" in els: parts.append(birds_svg(t))
    if "fireflies" in els: parts.append(fireflies_svg(t))
    fade=max(0,1-t/FADE,(t-(dur-FADE))/FADE)
    if fade>0: parts.append(f'<rect width="{WORLD}" height="{WORLD}" fill="#000" opacity="{min(1,fade):.3f}"/>')
    spec=FORMATS[fmt]; vx,vy,vw,vh=viewbox(fmt,scene,p)
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{spec["w"]}" height="{spec["h"]}" viewBox="{vx:.1f} {vy:.1f} {vw:.1f} {vh:.1f}">{"".join(parts)}</svg>'

def rasterize(svg,png):
    if cairosvg: cairosvg.svg2png(bytestring=svg.encode(),write_to=str(png))
    else:
        temp=png.with_suffix(".svg"); temp.write_text(svg,encoding="utf-8"); subprocess.run(["convert",str(temp),str(png)],check=True); temp.unlink()
def audio_seconds(path):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(path)],text=True).strip())
def scene_durations(scenes,audio):
    if audio:
        total=audio_seconds(audio); weights=[max(1,len(s.get("text",""))) for s in scenes]
        return [total*w/sum(weights) for w in weights]
    return [float(s.get("duration",5)) for s in scenes]
def font_for(lang):
    q={"hi":":lang=hi","or":":lang=or"}.get(lang,":lang=en")
    try: return subprocess.check_output(["fc-match","-f","%{family}",q],text=True).split(",")[0].strip() or "DejaVu Sans"
    except Exception: return "DejaVu Sans"
def ass_time(sec):
    cs=int(round(sec*100)); return f"{cs//360000}:{cs//6000%60:02d}:{cs//100%60:02d}.{cs%100:02d}"
def write_ass(path,fmt,scenes,starts,durs):
    spec=FORMATS[fmt]; langs=sorted({s.get("lang","hi") for s in scenes})
    lines=["[Script Info]","ScriptType: v4.00+",f"PlayResX: {spec['w']}",f"PlayResY: {spec['h']}","WrapStyle: 0","ScaledBorderAndShadow: yes","","[V4+ Styles]","Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"]
    for lang in langs:
        font=font_for(lang)
        if lang=="hi": lines.append(f"Style: {lang},{font},{spec['font']},&H00FFFFFF,&H0000D7FF,&H00101010,&H99000000,-1,0,0,0,100,100,0,0,1,3,1,2,50,50,{spec['margin_v']},1")
        else: lines.append(f"Style: {lang},{font},{spec['font']},&H0000D7FF,&H0000D7FF,&H00FFFFFF,&H99000000,1,0,0,0,100,100,0,0,3,2,2,2,50,50,{spec['margin_v']},1")
    lines+=["","[Events]","Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for s,st,d in zip(scenes,starts,durs):
        txt=s.get("text","").replace("\\",r"\\").replace("{",r"\{").replace("}",r"\}")
        lines.append(f"Dialogue: 0,{ass_time(st)},{ass_time(st+d)},{s.get('lang','hi')},,0,0,0,,{txt}")
    path.write_text("\n".join(lines),encoding="utf-8")
def render_format(story,fmt,scenes,durs,audio):
    fps=int(story.get("fps",24)); folder=OUT/fmt
    if folder.exists(): shutil.rmtree(folder)
    folder.mkdir(parents=True); starts=[]; elapsed=0
    for d in durs: starts.append(elapsed); elapsed+=d
    total=int(math.ceil(sum(durs)*fps)); idx=0; start=0
    for f in range(total):
        now=f/fps
        while idx<len(durs)-1 and now>=start+durs[idx]: start+=durs[idx]; idx+=1
        rasterize(frame_svg(story,scenes[idx],fmt,now-start,durs[idx]),folder/f"frame_{f:06d}.png")
    ass=OUT/f"subtitles_{fmt}.ass"; write_ass(ass,fmt,scenes,starts,durs); output=OUT/f"story_{fmt}.mp4"
    cmd=["ffmpeg","-y","-framerate",str(fps),"-i",str(folder/"frame_%06d.png")]
    if audio and audio.exists(): cmd+=["-i",str(audio),"-shortest"]
    else: cmd+=["-f","lavfi","-i","anullsrc=channel_layout=stereo:sample_rate=44100","-t",f"{sum(durs):.3f}"]
    cmd+=["-vf",f"subtitles={ass.as_posix()}","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(output)]
    subprocess.run(cmd,check=True); print(f"Created: {output}")
def main():
    if not STORY.exists(): raise SystemExit("Missing scenes.json")
    story=json.loads(STORY.read_text(encoding="utf-8")); scenes=story.get("scenes",[])
    if not scenes: raise SystemExit("scenes.json has no scenes")
    audio=AUDIO if AUDIO.exists() else None
    print(f"Using audio: {audio}" if audio else "No input/voiceover.mp3 found; rendering silent audio.")
    for cid, cfg in story.get("characters", {}).items():
        folder = ROOT / cfg.get("sprite_dir", "")
        print(f"Sprite inventory for {cid} ({folder}):")
        for filename in ("idle.png", "walk.png", "run.png", "talk.png", "look_up.png", "bend_pick.png", "lift.png", "carry.png", "place.png", "climb_on_stool.png", "stand_on_stool.png", "reach.png", "get_balloon.png", "celebrate.png", "with_bird.png"):
            print(f"  {filename}: {'FOUND' if (folder / filename).is_file() else 'MISSING'}")
    durs=scene_durations(scenes,audio); OUT.mkdir(exist_ok=True)
    for fmt in ("16x9","9x16"): print(f"Rendering {fmt}..."); render_format(story,fmt,scenes,durs,audio)
if __name__=="__main__": main()
