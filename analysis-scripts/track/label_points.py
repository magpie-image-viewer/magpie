# SPDX-License-Identifier: GPL-3.0-or-later
"""Point labeling tool (research, throwaway; not imported by the runtime): click arbitrary target points (an eye, a
head, a wing tip, any feature) frame by frame through a burst. The clicks are human ground truth for a point-tracker
spike (motion vectors carrying a manually placed point), because the AF point is an unreliable seed.

usage: python label_points.py BURSTS_DIR OUT_CSV [--host 127.0.0.1] [--port 8108] [--cache DIR]

BURSTS_DIR holds one sub-folder per burst; each holds the burst's CR3 files (symbolic links are fine). Frames are
ordered by file name. The tool only reads the CR3 files (the embedded full-size JPEG, decoded at 1/2 scale into a
cache folder). OUT_CSV is rewritten after every click (temp file + rename) with the columns
burst,file,frame_idx,target,x,y,state,ts. x and y are in full-resolution pixels of the CR3 image as stored (the
embedded JPEG is the full sensor size; no rotation by the Orientation tag is applied), as floats with one decimal,
clamped to [0, W-1] x [0, H-1]; pixel i spans [i, i+1), so its centre is i + 0.5. state is vis, or occl (target
occluded or out of frame on that frame; x and y are empty). ts is the UTC time of the click. Reload restores all
labels. The page is one inline HTML string; the keys are listed in its help line.
"""

import argparse
import csv
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))

from PIL import Image

from field import cr3, tjdec

COLUMNS = ('burst', 'file', 'frame_idx', 'target', 'x', 'y', 'state', 'ts')
MAX_TARGETS = 3  # targets per burst (keys 1, 2, 3)
PREVIEW_SCALE = 2  # the preview is the full-size JPEG decoded at 1/2 scale (4096 x 2732 for the 8192 x 5464 sensor)
PREVIEW_QUALITY = 88  # JPEG quality of the cached preview


class Store:
    """The bursts folder, the label table and the preview cache. All label changes go through set_label, which
    rewrites OUT_CSV atomically (temp file in the same folder + os.replace) while holding one lock."""

    def __init__(self, root, out_csv, cache):
        self.root, self.out, self.cache = root, out_csv, cache
        os.makedirs(cache, exist_ok=True)
        self.lock = threading.Lock()
        self.bursts = {}
        for name in sorted(os.listdir(root)):
            d = os.path.join(root, name)
            if os.path.isdir(d):
                files = sorted(f for f in os.listdir(d) if f.lower().endswith('.cr3'))
                if files:
                    self.bursts[name] = files
        self.labels = {}  # (burst, file, target) -> row dict
        self.sizes = {}  # (burst, file) -> (W, H) of the CR3 image, known once the preview was made
        self.keylocks = {}
        if os.path.exists(out_csv):
            with open(out_csv, newline='') as f:
                for r in csv.DictReader(f):
                    self.labels[(r['burst'], r['file'], int(r['target']))] = r

    def path(self, burst, i):
        return os.path.join(self.root, burst, self.bursts[burst][i])

    def _key(self, p):
        st = os.stat(p)
        h = hashlib.sha1(f'{os.path.realpath(p)}|{st.st_size}|{int(st.st_mtime)}|{PREVIEW_SCALE}'.encode())
        return h.hexdigest()[:20]

    def preview(self, burst, i):
        """(path of the cached preview JPEG, (W, H) of the CR3 image); builds the cache file when missing. The
        sidecar .sz file holds the full size so a restarted tool needs no CR3 read to know it."""
        p = self.path(burst, i)
        key = self._key(p)
        jp, sz = os.path.join(self.cache, key + '.jpg'), os.path.join(self.cache, key + '.sz')
        if not (os.path.exists(jp) and os.path.exists(sz)):
            with self.lock:
                kl = self.keylocks.setdefault(key, threading.Lock())
            with kl:
                if not (os.path.exists(jp) and os.path.exists(sz)):
                    _, jpg = cr3.read_cr3(p)
                    W, H, _ = tjdec.header(jpg)
                    rgb = tjdec.decode(jpg, None, scale=PREVIEW_SCALE, gray=False)
                    tmp = jp + f'.{threading.get_ident()}.tmp'
                    Image.fromarray(rgb).save(tmp, format='JPEG', quality=PREVIEW_QUALITY)
                    with open(sz, 'w') as f:
                        f.write(f'{W} {H}')
                    os.replace(tmp, jp)
        with open(sz) as f:
            W, H = map(int, f.read().split())
        self.sizes[(burst, self.bursts[burst][i])] = (W, H)
        return jp, (W, H)

    def counts(self, burst):
        """frames of the burst that carry at least one label row (vis or occl)"""
        return len({k[1] for k in self.labels if k[0] == burst})

    def rows(self, burst):
        """the label rows of the burst for the page: frame_idx and target as ints, x and y as floats (None when empty)"""
        out = []
        for k, r in self.labels.items():
            if k[0] == burst:
                out.append(
                    dict(
                        r,
                        frame_idx=int(r['frame_idx']),
                        target=int(r['target']),
                        x=float(r['x']) if r['x'] != '' else None,
                        y=float(r['y']) if r['y'] != '' else None,
                    )
                )
        return out

    def set_label(self, burst, i, target, state, x=None, y=None):
        f = self.bursts[burst][i]
        key = (burst, f, target)
        with self.lock:
            if state == 'clear':
                self.labels.pop(key, None)
            else:
                row = dict(burst=burst, file=f, frame_idx=i, target=target, x='', y='', state=state)
                if state == 'vis':
                    W, H = self.sizes.get((burst, f), (None, None))
                    x, y = float(x), float(y)
                    if W:
                        x, y = min(max(x, 0.0), W - 1.0), min(max(y, 0.0), H - 1.0)
                    row['x'], row['y'] = f'{x:.1f}', f'{y:.1f}'
                row['ts'] = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                self.labels[key] = row
            self._write()

    def _write(self):
        rows = sorted(self.labels.values(), key=lambda r: (r['burst'], int(r['frame_idx']), int(r['target'])))
        tmp = self.out + '.tmp'
        with open(tmp, 'w', newline='') as f:
            w = csv.DictWriter(f, COLUMNS)
            w.writeheader()
            w.writerows(rows)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.out)


class Warmer:
    """One background thread that builds the previews of the burst last opened, in frame order, so a frame
    switch finds its preview in the cache"""

    def __init__(self, store):
        self.store, self.todo, self.cv = store, [], threading.Condition()
        threading.Thread(target=self.run, daemon=True).start()

    def add(self, burst, start):
        n = len(self.store.bursts[burst])
        with self.cv:
            self.todo = [(burst, i) for i in list(range(start, n)) + list(range(start))]
            self.cv.notify()

    def run(self):
        while True:
            with self.cv:
                while not self.todo:
                    self.cv.wait()
                burst, i = self.todo.pop(0)
            try:
                self.store.preview(burst, i)
            except Exception as e:
                print(f'warm {burst}/{i}: {e}', file=sys.stderr)


def make_handler(store, warmer):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype, extra=()):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store' if ctype != 'image/jpeg' else 'max-age=3600')
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), 'application/json')

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == '/':
                    self._send(200, PAGE.encode(), 'text/html; charset=utf-8')
                elif u.path == '/api/bursts':
                    self._json([dict(name=b, n=len(f), labelled=store.counts(b)) for b, f in store.bursts.items()])
                elif u.path == '/api/burst':
                    b = q['name']
                    rows = store.rows(b)
                    seen = {r['frame_idx'] for r in rows if r['target'] == 1}
                    first = next((i for i in range(len(store.bursts[b])) if i not in seen), 0)
                    warmer.add(b, first)
                    self._json(dict(name=b, files=store.bursts[b], labels=rows, first=first))
                elif u.path == '/img':
                    t0 = time.perf_counter()
                    jp, (W, H) = store.preview(q['b'], int(q['i']))
                    with open(jp, 'rb') as f:
                        body = f.read()
                    ms = f'{1000 * (time.perf_counter() - t0):.0f}'
                    self._send(200, body, 'image/jpeg', [('X-Full-Size', f'{W}x{H}'), ('X-Server-Ms', ms)])
                else:
                    self._send(404, b'not found', 'text/plain')
            except (KeyError, ValueError, IndexError) as e:
                self._json(dict(error=f'{type(e).__name__}: {e}'), 400)
            except Exception as e:
                print(f'GET {self.path}: {type(e).__name__}: {e}', file=sys.stderr)
                self._json(dict(error=f'{type(e).__name__}: {e}'), 500)

        def do_POST(self):
            if self.path != '/api/label':
                return self._send(404, b'not found', 'text/plain')
            try:
                d = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                b, i, t, s = d['burst'], int(d['i']), int(d['target']), d['state']
                if b not in store.bursts or not 0 <= i < len(store.bursts[b]):
                    raise ValueError('unknown burst or frame')
                if not 1 <= t <= MAX_TARGETS or s not in ('vis', 'occl', 'clear'):
                    raise ValueError('bad target or state')
                store.set_label(b, i, t, s, d.get('x'), d.get('y'))
                self._json(dict(ok=True, labelled=store.counts(b), rows=store.rows(b)))
            except (KeyError, ValueError, TypeError) as e:
                self._json(dict(error=f'{type(e).__name__}: {e}'), 400)

    return H


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Point labeling</title>
<style>
html,body{margin:0;height:100%;overflow:hidden;background:#111;color:#ddd;font:13px/1.3 system-ui,sans-serif}
#bar{height:33px;display:flex;align-items:center;gap:6px;padding:0 8px;background:#222;border-bottom:1px solid #000;white-space:nowrap;overflow:hidden}
#help{height:22px;line-height:22px;padding:0 8px;background:#1a1a1a;color:#aaa;white-space:nowrap;overflow:hidden;font-size:12px}
#stage{position:absolute;left:0;right:0;top:56px;bottom:0}
canvas{position:absolute;left:0;top:0}
button{background:#333;color:#ddd;border:1px solid #555;border-radius:3px;padding:3px 8px;cursor:pointer;font:inherit}
button:hover{background:#444}
button.on{outline:2px solid #fff}
#status{margin-left:auto;color:#ccc}
#list{padding:16px;max-width:760px}
#list .b{display:flex;gap:12px;align-items:center;padding:6px 10px;margin:4px 0;background:#222;border-radius:4px;cursor:pointer}
#list .b:hover{background:#2c2c2c}
#list .bar{flex:0 0 160px;height:8px;background:#444;border-radius:4px;overflow:hidden}
#list .bar i{display:block;height:100%;background:#4a4}
#loupe{position:absolute;width:200px;height:200px;border:2px solid #fff;pointer-events:none;display:none;background:#000}
#ref{position:absolute;left:8px;top:auto;bottom:8px;width:160px;height:160px;border:2px solid #888;background:#000;display:none}
#refl{position:absolute;left:8px;bottom:172px;font-size:11px;color:#ccc;display:none}
</style></head><body>
<div id="bar"></div><div id="help"></div><div id="stage"></div>
<script>
const COL=['#ff4a4a','#33d6ff','#ffd21f'];
const $=s=>document.querySelector(s);
const bar=$('#bar'),help=$('#help'),stage=$('#stage');
let B=null,files=[],labels={},cur=0,target=1,stride=1,fitMode=true,view={ox:0,oy:0,s:1},mouse=null,zoomL=3,cache=new Map(),pending=new Map(),drag=null,statusMsg='';
const HELP='Right/Space next | Left prev | click set point | O occluded | Backspace clear | 1/2/3 target | Home/End first/last | Z fit/1:1 | S stride | L loupe zoom | Esc burst list | drag pans';
function el(tag,props,kids){const e=document.createElement(tag);Object.assign(e,props||{});(kids||[]).forEach(k=>e.append(k));return e}
async function showList(){
  B=null;stage.innerHTML='';bar.innerHTML='';help.textContent='Pick a burst to label.';
  const bs=await (await fetch('/api/bursts')).json();
  const list=el('div',{id:'list'});
  bs.forEach(b=>{const row=el('div',{className:'b',title:'Open burst '+b.name},[el('b',{textContent:b.name,style:'flex:1'}),el('span',{textContent:b.labelled+' / '+b.n+' frames labelled'}),el('div',{className:'bar'},[el('i',{style:'width:'+(100*b.labelled/b.n)+'%'})])]);row.onclick=()=>openBurst(b.name);list.append(row)});
  stage.append(list);
}
async function openBurst(name){
  const d=await (await fetch('/api/burst?name='+encodeURIComponent(name))).json();
  B=name;files=d.files;labels={};d.labels.forEach(r=>labels[r.frame_idx+'|'+r.target]=r);
  cache.forEach(v=>v.bmp&&v.bmp.close());cache.clear();pending.clear();
  cur=d.first;target=1;fitMode=true;mouse=null;
  stage.innerHTML='';
  cv=el('canvas');stage.append(cv);ctx=cv.getContext('2d');
  loupe=el('canvas',{id:'loupe',width:200,height:200});stage.append(loupe);lctx=loupe.getContext('2d');
  refc=el('canvas',{id:'ref',width:160,height:160});refl=el('div',{id:'refl'});stage.append(refc,refl);rctx=refc.getContext('2d');
  help.textContent=HELP;buildBar();attach();resize();go(cur);
}
let cv,ctx,loupe,lctx,refc,rctx,refl;
function btn(txt,tip,fn,id){const b=el('button',{textContent:txt,title:tip,id:id||''});b.onclick=e=>{e.target.blur();fn()};return b}
let sEl;
function buildBar(){
  bar.innerHTML='';
  bar.append(btn('Bursts','Back to the burst list (Esc)',showList));
  bar.append(btn('Prev','Previous frame (Left)',()=>go(cur-stride)),btn('Next','Next frame (Right, Space)',()=>go(cur+stride)),btn('First','First frame (Home)',()=>go(0)),btn('Last','Last frame (End)',()=>go(files.length-1)));
  for(let t=1;t<=3;t++){const b=btn('Target '+t,'Select target '+t+' ('+t+')',()=>{target=t;go(cur,true)},'t'+t);b.style.borderColor=COL[t-1];bar.append(b)}
  bar.append(btn('Occluded','Mark target occluded or out of frame on this frame (O)',occl),btn('Clear','Clear the point of this target on this frame (Backspace)',clearPt));
  bar.append(btn('Fit / 1:1','Toggle fit and 1:1 sensor pixels around the last point (Z)',()=>{fitMode=!fitMode;layout();draw()}),btn('Stride 1','Next/Prev step: 1, 2, 3 frames (S)',cycleStride,'sbtn'),btn('Loupe 3x','Loupe zoom 2x, 3x, 4x (L)',()=>{zoomL=zoomL%3+2;draw()},'lbtn'));
  sEl=el('span',{id:'status'});bar.append(sEl);
}
function cycleStride(){stride=stride%3+1;draw()}
function lab(f,t){return labels[f+'|'+t]}
function nlabelled(){const s=new Set();Object.values(labels).forEach(r=>s.add(r.frame_idx));return s.size}
function load(i){
  if(i<0||i>=files.length)return Promise.resolve(null);
  if(cache.has(i))return Promise.resolve(cache.get(i));
  if(pending.has(i))return pending.get(i);
  const p=fetch('/img?b='+encodeURIComponent(B)+'&i='+i).then(async r=>{
    const [fw,fh]=r.headers.get('X-Full-Size').split('x').map(Number);
    const bmp=await createImageBitmap(await r.blob());
    const e={bmp,fw,fh,pw:bmp.width,ph:bmp.height,fit:null};await makeFit(e);cache.set(i,e);pending.delete(i);
    while(cache.size>12){const k=cache.keys().next().value;if(Math.abs(k-cur)<4)break;const o=cache.get(k);o.bmp.close();if(o.fit)o.fit.bmp.close();cache.delete(k)}
    return e}).catch(e=>{pending.delete(i);return null});
  pending.set(i,p);return p;
}
function fitScale(e){return 0.98*Math.min(stage.clientWidth/e.pw,stage.clientHeight/e.ph)}
async function makeFit(e){ // a bitmap pre-scaled to the fit size, so a frame switch draws without resampling 11 Mpx
  const w=Math.round(e.pw*fitScale(e)),h=Math.round(e.ph*fitScale(e));
  if(e.fit&&e.fit.w===w)return;if(e.fit)e.fit.bmp.close();
  e.fit={w,h,bmp:await createImageBitmap(e.bmp,{resizeWidth:w,resizeHeight:h,resizeQuality:'high'})};
}
function prefetch(from){const dir=from>=cur?1:-1;for(let k=1;k<=3;k++)load(from+dir*k*stride)}
async function go(i,keep){
  i=Math.max(0,Math.min(files.length-1,i));const t0=performance.now();
  const wasCached=cache.has(i);cur=i;
  const e=await load(i);if(e)await makeFit(e);if(cur!==i)return;
  layout();draw();
  requestAnimationFrame(()=>{window.__lastSwitchMs=performance.now()-t0;window.__lastWarm=wasCached;window.__switches=(window.__switches||[]).concat([[Math.round(performance.now()-t0),wasCached]])});
  prefetch(i);
}
function lastPoint(){ // newest vis point of the target at or before cur, else the nearest after
  for(let f=cur;f>=0;f--){const r=lab(f,target);if(r&&r.state==='vis')return r}
  for(let f=cur+1;f<files.length;f++){const r=lab(f,target);if(r&&r.state==='vis')return r}return null}
function resize(){
  const w=stage.clientWidth,h=stage.clientHeight,d=window.devicePixelRatio||1;
  cv.width=w*d;cv.height=h*d;cv.style.width=w+'px';cv.style.height=h+'px';layout();draw();
  const e=cache.get(cur);cache.forEach(x=>{if(x!==e)x.fit=null});if(e)makeFit(e).then(draw);
}
function layout(){
  const e=cache.get(cur);if(!e)return;const w=stage.clientWidth,h=stage.clientHeight;
  if(fitMode){const s=fitScale(e);view={s,ox:(w-e.pw*s)/2,oy:(h-e.ph*s)/2};return}
  const s=e.fw/e.pw; // preview px -> css px so one css px = one sensor pixel
  const lp=lastPoint();const cx=lp?lp.x/e.fw*e.pw:e.pw/2,cy=lp?lp.y/e.fh*e.ph:e.ph/2;
  view={s,ox:w/2-cx*s,oy:h/2-cy*s};
}
function toImg(mx,my){return [(mx-view.ox)/view.s,(my-view.oy)/view.s]}
function marker(c,x,y,col,alpha,solid,label){
  c.save();c.globalAlpha=alpha;c.strokeStyle=col;c.lineWidth=2;c.beginPath();c.arc(x,y,9,0,7);c.stroke();
  c.beginPath();c.moveTo(x-15,y);c.lineTo(x-4,y);c.moveTo(x+4,y);c.lineTo(x+15,y);c.moveTo(x,y-15);c.lineTo(x,y-4);c.moveTo(x,y+4);c.lineTo(x,y+15);c.stroke();
  if(solid){c.fillStyle=col;c.beginPath();c.arc(x,y,2.5,0,7);c.fill()}
  if(label){c.fillStyle=col;c.font='bold 13px sans-serif';c.fillText(label,x+12,y-10)}
  c.restore();
}
function draw(){
  if(!B||!ctx)return;const e=cache.get(cur),d=window.devicePixelRatio||1,w=stage.clientWidth,h=stage.clientHeight;
  ctx.setTransform(d,0,0,d,0,0);ctx.clearRect(0,0,w,h);
  if(e){
    if(fitMode&&e.fit&&e.fit.w===Math.round(e.pw*view.s))ctx.drawImage(e.fit.bmp,view.ox,view.oy);
    else{ctx.imageSmoothingQuality='high';ctx.drawImage(e.bmp,view.ox,view.oy,e.pw*view.s,e.ph*view.s)}
  }
  const sh=e?e.pw/e.fw*view.s:1;
  let occ=[];
  for(let t=1;t<=3;t++){
    const r=lab(cur,t);
    if(t===target){ // faint marker: the previous labelled point of this target
      for(let f=cur-1;f>=0;f--){const p=lab(f,t);if(p&&p.state==='vis'){if(!r||r.state!=='vis'||f!==cur)marker(ctx,view.ox+p.x*sh,view.oy+p.y*sh,COL[t-1],0.4,false,'prev '+(cur-f===1?'':'-'+(cur-f)));break}}
    }
    if(r&&r.state==='vis')marker(ctx,view.ox+r.x*sh,view.oy+r.y*sh,COL[t-1],t===target?1:0.75,true,String(t));
    else if(r&&r.state==='occl')occ.push(t);
  }
  ctx.font='bold 15px sans-serif';let y=22;
  occ.forEach(t=>{ctx.fillStyle=COL[t-1];ctx.fillText('target '+t+': occluded / out of frame',12,y);y+=20});
  // status
  const r=lab(cur,target);
  sEl.textContent=B+'  frame '+(cur+1)+'/'+files.length+'  '+files[cur].replace(/^\d+_/,'')+'  | labelled '+nlabelled()+'/'+files.length+'  | target '+target+': '+(r?(r.state==='vis'?'set':'occluded'):'not set')+'  '+statusMsg;
  $('#sbtn').textContent='Stride '+stride;$('#lbtn').textContent='Loupe '+zoomL+'x';
  for(let t=1;t<=3;t++)$('#t'+t).className=t===target?'on':'';
  $('#t'+target).style.background=COL[target-1]+'55';[1,2,3].filter(t=>t!==target).forEach(t=>$('#t'+t).style.background='');
  drawLoupe();drawRef();
}
function drawLoupe(){
  const e=cache.get(cur);
  if(!mouse||!e||drag){loupe.style.display='none';return}
  const [ix,iy]=toImg(mouse.x,mouse.y);if(ix<0||iy<0||ix>=e.pw||iy>=e.ph){loupe.style.display='none';return}
  loupe.style.display='block';
  const srcHalf=100/zoomL; // preview px shown each side: the loupe is 200 css px at zoomL css px per preview px
  lctx.imageSmoothingEnabled=true;lctx.clearRect(0,0,200,200);
  lctx.drawImage(e.bmp,ix-srcHalf,iy-srcHalf,2*srcHalf,2*srcHalf,0,0,200,200);
  lctx.strokeStyle=COL[target-1];lctx.lineWidth=1;lctx.beginPath();lctx.moveTo(100,0);lctx.lineTo(100,92);lctx.moveTo(100,108);lctx.lineTo(100,200);lctx.moveTo(0,100);lctx.lineTo(92,100);lctx.moveTo(108,100);lctx.lineTo(200,100);lctx.stroke();
  const w=stage.clientWidth,h=stage.clientHeight;
  let lx=mouse.x+30,ly=mouse.y+30;if(lx+204>w)lx=mouse.x-234;if(ly+204>h)ly=mouse.y-234;
  loupe.style.left=Math.max(0,lx)+'px';loupe.style.top=Math.max(0,ly)+'px';
}
async function drawRef(){
  let first=null;for(let f=0;f<files.length;f++){const r=lab(f,target);if(r&&r.state==='vis'){first=r;break}}
  if(!first){refc.style.display='none';refl.style.display='none';return}
  const e=await load(first.frame_idx);if(!e)return;
  refc.style.display='block';refl.style.display='block';refl.textContent='target '+target+' first click, frame '+(first.frame_idx+1);
  const sp=e.pw/e.fw,h=80;rctx.clearRect(0,0,160,160);
  rctx.drawImage(e.bmp,first.x*sp-h*sp,first.y*sp-h*sp,2*h*sp,2*h*sp,0,0,160,160);
  rctx.strokeStyle=COL[target-1];rctx.beginPath();rctx.arc(80,80,6,0,7);rctx.stroke();
}
async function post(i,t,state,x,y){
  const r=await fetch('/api/label',{method:'POST',body:JSON.stringify({burst:B,i,target:t,state,x,y})});
  const d=await r.json();
  if(!r.ok){statusMsg='SAVE FAILED: '+d.error;draw();return false}
  statusMsg='saved';labels={};d.rows.forEach(r=>labels[r.frame_idx+'|'+r.target]=r);return true;
}
async function place(mx,my){
  const e=cache.get(cur);if(!e)return;const [ix,iy]=toImg(mx,my);
  const m=8/view.s; // a click up to 8 css px outside the image still counts and clamps to the edge pixel
  if(ix<-m||iy<-m||ix>e.pw+m||iy>e.ph+m)return;
  const x=Math.min(Math.max(ix/e.pw*e.fw,0),e.fw-1),y=Math.min(Math.max(iy/e.ph*e.fh,0),e.fh-1);
  if(await post(cur,target,'vis',Math.round(x*10)/10,Math.round(y*10)/10)){layout();draw()}
}
async function occl(){if(await post(cur,target,'occl')){draw()}}
async function clearPt(){if(await post(cur,target,'clear')){draw()}}
function attach(){
  const pos=ev=>{const r=stage.getBoundingClientRect();return {x:ev.clientX-r.left,y:ev.clientY-r.top}};
  stage.onmousemove=ev=>{mouse=pos(ev);if(drag){view.ox+=ev.movementX;view.oy+=ev.movementY;drag.moved=drag.moved||Math.hypot(mouse.x-drag.x0,mouse.y-drag.y0)>4}draw()};
  stage.onmouseleave=()=>{mouse=null;draw()};
  stage.onmousedown=ev=>{if(ev.button===0){const p=pos(ev);mouse=p;drag={x0:p.x,y0:p.y,moved:false};ev.preventDefault()}};
  window.onmouseup=ev=>{if(!drag)return;const d=drag;drag=null;if(!d.moved&&ev.target===cv){mouse=pos(ev);place(mouse.x,mouse.y)}draw()};
  window.onresize=()=>{if(B)resize()};
}
window.addEventListener('keydown',ev=>{
  if(!B||ev.ctrlKey||ev.metaKey||ev.altKey)return;const k=ev.key;
  if(k==='ArrowRight'||k===' '){go(cur+stride)}
  else if(k==='ArrowLeft'){go(cur-stride)}
  else if(k==='Home'){go(0)}else if(k==='End'){go(files.length-1)}
  else if(k==='1'||k==='2'||k==='3'){target=+k;layout();draw()}
  else if(k==='o'||k==='O'){occl()}
  else if(k==='Backspace'){clearPt()}
  else if(k==='z'||k==='Z'){fitMode=!fitMode;layout();draw()}
  else if(k==='s'||k==='S'){cycleStride()}
  else if(k==='l'||k==='L'){zoomL=zoomL%3+2;draw()}
  else if(k==='Escape'){showList()}
  else return;
  ev.preventDefault();
});
showList();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('bursts_dir')
    ap.add_argument('out_csv')
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8108)
    ap.add_argument('--cache', default=os.path.join(tempfile.gettempdir(), 'label_points_cache'))
    a = ap.parse_args()
    store = Store(a.bursts_dir, a.out_csv, a.cache)
    if not store.bursts:
        sys.exit(f'no bursts (sub-folders with CR3 files) in {a.bursts_dir}')
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(store, Warmer(store)))
    print(f'label_points: http://{a.host}:{a.port}/  {len(store.bursts)} bursts, csv {a.out_csv}', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
