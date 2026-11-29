#!/usr/bin/env python3
"""Render a 60-second concept animation. This is NOT an LLM simulation.

Requires Pillow, NumPy, ffmpeg/ffprobe. Optional narration uses macOS `say`.
  python render_demo.py --preview
  python render_demo.py --voices
  python render_demo.py --render
All generated media are written under the ignored artifacts/demo directory.
"""
from __future__ import annotations
import argparse
import json
import math
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'artifacts' / 'demo'
QA = OUT / 'qa'
STORY = json.loads((Path(__file__).with_name('storyboard.json')).read_text())
W, H, S, FPS = 1920, 1080, 1.5, 30
FONT = '/System/Library/Fonts/AppleSDGothicNeo.ttc'
LATIN = '/System/Library/Fonts/Avenir Next.ttc'
INK = (233, 241, 250)
MUTED = (137, 156, 180)
BLUE = (98, 159, 255)
TEAL = (79, 220, 190)
GOLD = (255, 201, 106)
VIOLET = (167, 149, 255)
EDGE = (45, 67, 91)
WARNINGS = set()

def clamp(v, a=0., b=1.): return max(a, min(b, v))
def ease(v):
    v = clamp(v)
    return v*v*(3-2*v)
def point(p): return tuple(round(v*S) for v in p)
def rgba(c, a=255): return tuple(c[:3]) + (round(clamp(a,0,255)),)

@lru_cache(None)
def font(size, bold=False, latin=False):
    return ImageFont.truetype(LATIN if latin else FONT, round(size*S), index=0 if latin else (6 if bold else 0))

def background():
    yy, xx = np.mgrid[0:H,0:W]
    glow = np.exp(-((xx-W*.75)**2/(W*.53)**2+(yy-H*.42)**2/(H*.65)**2))
    a = np.zeros((H,W,3),dtype=np.uint8)
    for k,(base,amp) in enumerate([(7,5),(13,12),(24,16)]): a[:,:,k]=base+amp*glow
    im=Image.fromarray(a)
    d=ImageDraw.Draw(im,'RGBA')
    for x in range(24,1280,32):
        for y in range(80,680,32): d.ellipse((*point((x,y)),*point((x+.8,y+.8))),fill=(82,112,140,32))
    return im
BG=background()

def canvas():
    im=BG.copy()
    return im,ImageDraw.Draw(im,'RGBA')

def text(d, xy, value, size=22, color=INK, bold=False, anchor='la', width=None, alpha=255, latin=False):
    size0=size
    while width and d.textlength(value,font=font(size,bold,latin))>width*S and size>12: size-=1
    if width and d.textlength(value,font=font(size,bold,latin))>width*S: WARNINGS.add((value,size0,width))
    d.text(point(xy),value,font=font(size,bold,latin),fill=rgba(color,alpha),anchor=anchor,stroke_width=0)

def rr(d, box, fill=(14,26,43), outline=None, radius=18, alpha=255, lw=1):
    d.rounded_rectangle(tuple(v*S for v in box),radius=radius*S,fill=rgba(fill,alpha),outline=rgba(outline,alpha) if outline else None,width=max(1,round(lw*S)))

def line(d,p,q,color=EDGE,width=1,alpha=255):
    d.line([point(p),point(q)],fill=rgba(color,alpha),width=max(1,round(width*S)))

def circle(d,x,y,r,color,alpha=255,outline=None,lw=1):
    d.ellipse(((x-r)*S,(y-r)*S,(x+r)*S,(y+r)*S),fill=rgba(color,alpha),outline=rgba(outline,alpha) if outline else None,width=max(1,round(lw*S)))

def glow(d,x,y,r,color,intensity=1.):
    for mult,a in [(3.8,5),(2.8,8),(1.9,15)]: circle(d,x,y,r*mult,color,a*intensity)

def pill(d,xy,label,color=TEAL,size=15,pad=12):
    wid=d.textlength(label,font=font(size,True))/S+pad*2
    rr(d,(xy[0],xy[1],xy[0]+wid,xy[1]+30),color,color,15,alpha=24)
    text(d,(xy[0]+pad,xy[1]+5),label,size,color,True)
    return wid

def arrow(d,p,q,color=TEAL,progress=1.,alpha=210,width=2):
    progress=ease(progress)
    end=(p[0]+(q[0]-p[0])*progress,p[1]+(q[1]-p[1])*progress)
    line(d,p,end,color,width,alpha)
    if progress>.98:
        ang=math.atan2(q[1]-p[1],q[0]-p[0])
        a=(q[0]-9*math.cos(ang-.5),q[1]-9*math.sin(ang-.5))
        b=(q[0]-9*math.cos(ang+.5),q[1]-9*math.sin(ang+.5))
        line(d,a,q,color,width,alpha); line(d,b,q,color,width,alpha)

def artifact(d,x,y,color=TEAL,size=13,alpha=255):
    rr(d,(x-size,y-size,x+size,y+size),color,color,4,alpha=45)
    for j in range(3): line(d,(x-size*.48,y-size*.42+j*size*.42),(x+size*.48,y-size*.42+j*size*.42),color,1,alpha)

def agent(d,x,y,color=MUTED,r=7,champ=False,t=0,alpha=255):
    if champ:
        glow(d,x,y,r+4,GOLD,alpha/255)
        rad=r+5+2*math.sin(t*2.4)
        pts=[point((x+rad*math.cos(k*math.pi/3),y+rad*math.sin(k*math.pi/3))) for k in range(6)]
        d.polygon(pts,outline=rgba(GOLD,alpha),width=round(1.5*S))
    circle(d,x,y,r,color,alpha)
    circle(d,x-r*.22,y-r*.25,r*.2,INK,alpha*.7)

def chrome(d,t):
    text(d,(42,25),'AI-CHAMP-MAS',18,INK,True,latin=True)
    text(d,(222,29),'AGENT SOCIETY / RESEARCH DEMO',11,MUTED,latin=True)
    text(d,(1238,27),'가상 데모 · 실제 결과 아님',17,GOLD,True,anchor='ra')
    line(d,(42,64),(1238,64),EDGE,1,140)
    text(d,(42,686),'연출된 가상 시나리오  ·  실제 실험 결과 아님',15,MUTED)
    text(d,(1238,686),f'{min(60,int(t)):02d} / 60',13,MUTED,anchor='ra',latin=True)
    line(d,(42,675),(1238,675),EDGE,2,100)
    line(d,(42,675),(42+1196*clamp(t/60),675),TEAL,2,220)

def caption(d,txt):
    text(d,(640,632),txt,23,INK,anchor='ma',width=1120)

def title(d,kicker,main,sub=None):
    text(d,(48,91),kicker,13,TEAL,True,latin=True)
    text(d,(48,121),main,35,INK,True,width=1180)
    if sub: text(d,(48,174),sub,19,MUTED,width=1180)

def world(d,box,t,mode=0,strength=0.,labels=True):
    """Scripted diagram of three organizations; NOT simulated outcomes."""
    x,y,w,h=box
    centers=[(x+w*.24,y+h*.31),(x+w*.75,y+h*.32),(x+w*.5,y+h*.76)]
    radius=min(w*.19,h*.24)
    pts=[]
    for j,(cx,cy) in enumerate(centers):
        rr(d,(cx-radius-17,cy-radius-17,cx+radius+17,cy+radius+17),(16,31,48),EDGE,20,alpha=115)
        if labels:text(d,(cx,cy-radius-42),['기관 A','기관 B','기관 C'][j],15,MUTED,anchor='ma')
        for k in range(8):
            ang=k*math.tau/8+j*.34
            r=radius*(.63 if k%3==0 else .92)
            px=cx+r*math.cos(ang)+math.sin(t*.5+k)*1.8
            py=cy+r*math.sin(ang)+math.cos(t*.45+k)*1.8
            pts.append((px,py))
    edges=[]
    for j in range(3):
        for k in range(8): edges.append((j*8+k,j*8+(k+1)%8,0))
        edges.extend([(j*8,j*8+3,0),(j*8+2,j*8+6,0)])
    bridges=[(0,8),(3,16),(12,20),(5,9),(10,17),(7,22)]
    if mode==0:
        for e in bridges[:(1 if strength>.55 else 0)]:edges.append((*e,1))
    else:
        for e in bridges[:int(strength*6+.01)]: edges.append((*e,1))
        for k in [2,3,4,5,6]:
            if strength>k*.12:edges.append((0,k,1))
    for a,b,kind in edges:
        col=TEAL if kind else EDGE
        line(d,pts[a],pts[b],col,1.1 if kind else .8,145 if kind else 170)
    for k,(a,b,kind) in enumerate(edges):
        if k%5:continue
        f=(t*.21+k*.17)%1
        p,q=pts[a],pts[b]
        circle(d,p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f,2.5,TEAL if kind else BLUE,190)
    for i,(px,py) in enumerate(pts):
        active=(i%9==4 and strength>.2) if mode==0 else (i in [1,2,3,5,8,10,12,16,18,20,22] and strength>((i*7)%11)/13)
        champ=(mode==1 and i==0)
        col=GOLD if champ else (TEAL if active else (BLUE if i%4==0 else MUTED))
        agent(d,px,py,col,5.7 if w<800 else 7,champ,t)
    for j,(cx,cy) in enumerate(centers):
        artifact(d,cx,cy,TEAL if (mode and strength>j*.2) else BLUE,10 if w<800 else 14)
    return pts

def scene0(t):
    im,d=canvas()
    pill(d,(58,139),'A SOCIETY OF AI AGENTS',TEAL,15)
    shift=(1-ease(t/.9))*20
    text(d,(56,222+shift),'한 사람의 AI 활용,',48,INK,True,width=780)
    text(d,(56,292+shift),'조직의 변화가 될까?',48,TEAL,True,width=780)
    text(d,(60,390),'행안부 프로그램을 본뜬 제도적 개입',24,MUTED,width=710)
    text(d,(60,430),'그 이후, 에이전트 사회에서 나타나는 변화',21,MUTED,width=720)
    world(d,(830,180,360,345),t,1,ease(t/6),False)
    text(d,(60,566),'CONCEPT FILM  /  60 SECONDS',13,MUTED,latin=True)
    chrome(d,t)
    return im

def scene1(t):
    u=t-6; im,d=canvas()
    title(d,'01 / THE SOCIETY','스스로 일하고, 배우고, 연결되는 에이전트들','기관별 업무와 관계 속에서 활용 방식이 달라집니다.')
    pts=world(d,(90,278,810,275),t,0,clamp(u/8))
    rr(d,(960,256,1216,555),(14,27,43),EDGE)
    text(d,(987,281),'사회 안에서 일어나는 일',19,INK,True,width=204)
    for k,(label,col) in enumerate([('업무 처리',BLUE),('도움 요청',GOLD),('도구 제작',TEAL),('경험 공유',VIOLET)]):
        agent(d,994,339+k*52,col,5,t=t)
        text(d,(1013,323+k*52),label,21,col)
    caption(d,'정책이 없어도 자생적인 시도와 공유는 가능합니다.')
    chrome(d,t);return im

def icon(d,cx,cy,kind,col,t):
    if kind==0:
        agent(d,cx,cy,col,13,True,t)
    elif kind==1:
        for x in [-21,21]:
            rr(d,(cx+x-20,cy-22,cx+x+17,cy+25),(15,29,47),col,5,lw=2)
            for j in range(3):line(d,(cx+x-13,cy-11+j*11),(cx+x+9,cy-11+j*11),col,2)
    elif kind==2:
        for k in range(3):agent(d,cx+(k-1)*40,cy+(12 if k==1 else -12),col,9,t=t)
        arrow(d,(cx-27,cy-8),(cx-7,cy+8),col)
        arrow(d,(cx+7,cy+8),(cx+27,cy-8),col)
    else:
        for k in range(3):
            rr(d,(cx-44,cy-31+k*25,cx+44,cy-10+k*25),(15,29,47),col,4,lw=1.5)
            circle(d,cx-32,cy-21+k*25,2,col)
            line(d,(cx-20,cy-21+k*25),(cx+28,cy-21+k*25),col,1)

def scene2(t):
    u=t-14; im,d=canvas()
    title(d,'02 / THE INTERVENTION','사회에 제도적 기회를 더합니다','행안부 프로그램의 구성요소를 가상 환경에 구현합니다.')
    cards=[('챔피언 육성','공식 지위와 역할',GOLD),('교육·실습','배우고 시도할 기회',BLUE),('해커톤·네트워크','함께 만들고 연결',VIOLET),('실험실·공공 GitLab','산출물을 남기고 공유',TEAL)]
    for i,(a,b,col) in enumerate(cards):
        enter=ease((u-i*.5)/.8);x=49+i*303;dy=20*(1-enter)
        rr(d,(x,260+dy,x+277,521+dy),(14,29,47),col,20,alpha=230*enter)
        icon(d,x+138,327+dy,i,col,t)
        text(d,(x+138,393+dy),a,24,col,True,'ma',width=254,alpha=255*enter)
        text(d,(x+138,447+dy),b,18,MUTED,False,'ma',width=246,alpha=255*enter)
    caption(d,'기회와 자원은 주어져도, 행동의 선택은 에이전트에게 남깁니다.')
    chrome(d,t);return im

def compare_panel(d,box,label,sub,col,mode,u,t):
    x,y,w,h=box
    rr(d,(x,y,x+w,y+h),(12,24,40),col,22,alpha=235)
    pill(d,(x+24,y+19),label,col,18)
    text(d,(x+26,y+68),sub,17,MUTED,width=w-50)
    pts=world(d,(x+28,y+135,w-56,h-224),t,mode,ease(u/12))
    if mode==0:
        note='개별 시도와 자생적 협업'
    elif u<7:
        note='챔피언을 매개로 연결되는 동료들'
    else:
        note='확산과 함께, 도움 요청의 집중도 관찰'
        a=pts[0]
        for k in range(4):
            f=(t*.6+k*.23)%1
            circle(d,a[0]+20+f*40,a[1]-23-k*7,2.4,GOLD,180*(1-f))
    text(d,(x+w/2,y+h-47),note,19,col,anchor='ma',width=w-40)

def scene3(t):
    u=t-24;im,d=canvas()
    title(d,'03 / TWO MATCHED WORLDS','같은 출발점, 다른 제도','아래 움직임은 가능한 전개를 연출한 예시입니다.')
    compare_panel(d,(48,226,576,365),'N  무개입','일반적 AI 접근 · 자생 학습 · 일상 업무',MUTED,0,u,t)
    compare_panel(d,(656,226,576,365),'I  개입','교육·인증 · 경연·연결 · 공유환경',TEAL,1,u,t)
    caption(d,'활용이 퍼질 수도, 소수에게 의존이 쌓일 수도 있습니다.')
    chrome(d,t);return im

def scene4(t):
    u=t-40;im,d=canvas()
    title(d,'04 / WITHIN-ORGANIZATION DIFFUSION','챔피언에서 동료로, 다시 다른 동료로','같은 기관 안에서 확산되는 경로를 따라갑니다.')
    rr(d,(65,240,1215,579),(13,27,43),EDGE,28)
    pill(d,(85,256),'기관 A',BLUE,15)
    steps=[(198,'챔피언',GOLD),(483,'함께 시도한 동료',BLUE),(776,'독립적으로 활용',TEAL),(1067,'다른 동료에게 전파',VIOLET)]
    active=[1,ease((u-.8)/1.8),ease((u-3.6)/1.8),ease((u-6.4)/1.8)]
    for i,(x,l,col) in enumerate(steps):
        if i:arrow(d,(steps[i-1][0]+35,359),(x-35,359),col,active[i],180)
        glow(d,x,359,22,col,active[i]*.75)
        agent(d,x,359,col,18,i==0,t,80+175*active[i])
        text(d,(x,404),l,20,col,True,'ma',width=250,alpha=80+175*active[i])
        artifact(d,x,473,col,14,80+175*active[i])
    for i,label in enumerate(['도움·코칭','독립 시도','지식·도구 재사용']):
        text(d,((steps[i][0]+steps[i+1][0])/2,315),label,16,MUTED,anchor='ma',width=250)
    if u>5:
        text(d,(641,541),'다른 경로도 관찰: 반복 의존 · 시도 중단 · 챔피언의 업무 부담',17,GOLD,anchor='ma',width=1070)
    caption(d,'접촉 횟수와 독립 활용, 후속 전파를 구분해 기록합니다.')
    chrome(d,t);return im

def scene5(t):
    u=t-52;im,d=canvas()
    text(d,(640,121),'WHAT CHANGES IN THE SOCIETY?',14,TEAL,anchor='ma',latin=True)
    text(d,(640,182),'무엇이 확산을 만들고,',43,INK,True,'ma',width=1100)
    text(d,(640,245),'무엇이 의존을 만들까?',43,TEAL,True,'ma',width=1100)
    for i,(top,bottom,col) in enumerate([('활용 양상','시도 · 지속 · 중단',BLUE),('동료 확산','도움 · 독립 · 후속 전파',GOLD),('집단적 변화','협업망 · 지식의 축적',VIOLET)]):
        x=146+i*342
        rr(d,(x,361,x+304,488),(14,28,46),EDGE,18)
        text(d,(x+152,385),top,25,col,True,'ma',width=270)
        text(d,(x+152,439),bottom,17,MUTED,anchor='ma',width=276)
    text(d,(640,544),'무개입 × 개입  |  LLM 에이전트 사회 비교실험',23,INK,anchor='ma',width=1120)
    text(d,(640,600),'실제 결과가 아닌 연구 구상 시각화입니다.',18,GOLD,anchor='ma')
    chrome(d,t);return im

SCENES=[(0,6,scene0),(6,14,scene1),(14,24,scene2),(24,40,scene3),(40,52,scene4),(52,60,scene5)]

def frame(t):
    for i,(start,end,fun) in enumerate(SCENES):
        if t<end or i==len(SCENES)-1:
            a=fun(t)
            if i and t<start+.42:
                prev=SCENES[i-1][2](start-.01)
                a=Image.blend(prev,a,ease((t-start)/.42))
            return a

def preview():
    QA.mkdir(parents=True,exist_ok=True)
    samples=[2,8,12,17,22,27,32,37,43,48,54,58]
    sheet=Image.new('RGB',(1280,4*205),(4,8,16))
    for n,t in enumerate(samples):
        im=frame(t);im.save(QA/f'frame-{t:02d}.png')
        # Uniform 16:9 panels, three columns.
        small=im.resize((420,236),Image.Resampling.LANCZOS)
        if n==0:sheet=Image.new('RGB',(1280,4*265),(4,8,16))
        x=(n%3)*430;y=(n//3)*265
        sheet.paste(small,(x,y+24))
        ImageDraw.Draw(sheet).text((x+5,y+2),f'{t:02d}s',fill=(180,200,215),font=ImageFont.truetype(FONT,17))
    sheet.save(QA/'contact-sheet.png')
    frame(28).save(OUT/'poster.png')
    print(json.dumps({'preview':str(QA/'contact-sheet.png'),'layout_warnings':list(WARNINGS)},ensure_ascii=False),flush=True)

def duration(path):
    r=subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','json',str(path)],capture_output=True,text=True,check=True)
    return float(json.loads(r.stdout)['format'].get('duration',0))

def voices():
    OUT.mkdir(parents=True,exist_ok=True)
    for i,seg in enumerate(STORY['narration']):
        path=OUT/f'voice-{i:02d}.aiff'
        subprocess.run(['say','-v','Yuna','-r','190','-o',str(path),seg['text']],check=True)
        dur=duration(path)
        if dur<.1:raise RuntimeError('Speech synthesis returned an empty file; grant local speech service access and retry.')
        print(json.dumps({'voice':i,'duration':dur,'slot':seg['end']-seg['start']},ensure_ascii=False),flush=True)

def sound():
    sr=48000;n=sr*60;tt=np.arange(n)/sr
    # Original quiet ambient texture; no sampled or licensed third-party music.
    bed=np.zeros(n,dtype=np.float64)
    for freq in [130.8128,195.9977,261.6256,329.6276]:
        bed+=.0028*np.sin(2*np.pi*freq*tt)*(.65+.35*np.sin(2*np.pi*.055*tt+freq))
    bed*=np.minimum(1,tt/2)*np.minimum(1,(60-tt)/3)
    left=bed.copy();right=bed.copy()
    for i,seg in enumerate(STORY['narration']):
        path=OUT/f'voice-{i:02d}.aiff';raw=duration(path)
        rate=max(1.,raw/(seg['end']-seg['start']-.15))
        args=['ffmpeg','-v','error','-i',str(path),'-af',f'atempo={rate:.6f}','-f','f32le','-ac','1','-ar',str(sr),'-']
        wav=np.frombuffer(subprocess.run(args,capture_output=True,check=True).stdout,dtype='<f4').astype(np.float64)
        peak=np.max(np.abs(wav))
        if peak<1e-5:raise RuntimeError('Silent narration')
        wav*=.68/peak
        st=int(seg['start']*sr);en=min(n,st+len(wav))
        left[st:en]+=wav[:en-st];right[st:en]+=wav[:en-st]
    stereo=np.stack([left,right],axis=1)
    peak=float(np.max(np.abs(stereo)))
    if peak>.95:stereo*=.95/peak
    with wave.open(str(OUT/'soundtrack.wav'),'wb') as f:
        f.setnchannels(2);f.setsampwidth(2);f.setframerate(sr)
        f.writeframes((stereo*32767).astype('<i2').tobytes())
    return {'peak':peak,'rms':float(np.sqrt(np.mean(stereo**2)))}

def render():
    OUT.mkdir(parents=True,exist_ok=True)
    audio_stats=sound()
    temp=OUT/'silent.mp4'
    command=['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-','-an','-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p',str(temp)]
    proc=subprocess.Popen(command,stdin=subprocess.PIPE)
    try:
        for i in range(60*FPS):
            proc.stdin.write(frame(i/FPS).tobytes())
            if i%(FPS*5)==0:print(f'Rendered {i//FPS}/60 seconds',flush=True)
        proc.stdin.close()
        if proc.wait()!=0:raise RuntimeError('Video encoding failed')
    except Exception:
        proc.kill();proc.wait();raise
    output=OUT/'ai-champ-mas-concept-demo-60s.mp4'
    subprocess.run(['ffmpeg','-y','-v','error','-i',str(temp),'-i',str(OUT/'soundtrack.wav'),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-b:a','160k','-t','60','-movflags','+faststart','-metadata','title='+STORY['title'],'-metadata','comment=Scripted concept demo. Not experimental results.',str(output)],check=True)
    preview()
    (OUT/'render-manifest.json').write_text(json.dumps({'output':str(output),'duration':duration(output),'resolution':[W,H],'fps':FPS,'frames':60*FPS,'synthetic_voice':'macOS Yuna','music':'original procedural ambient texture','audio':audio_stats,'layout_warnings':list(WARNINGS),'evidence_status':STORY['status']},ensure_ascii=False,indent=2))
    print(json.dumps({'output':str(output),'duration':duration(output),'layout_warnings':list(WARNINGS)},ensure_ascii=False),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--preview',action='store_true');ap.add_argument('--voices',action='store_true');ap.add_argument('--render',action='store_true');a=ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    if a.preview:preview()
    if a.voices:voices()
    if a.render:render()
