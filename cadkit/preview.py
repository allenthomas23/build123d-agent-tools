"""Self-contained, offline turntable. No web server or remote assets."""

import base64
import json

import numpy as np

from .render import PALETTE


def write(result, items, assembled, assembled_names=()):
    def encode(items):
        meshes = []
        for i, item in enumerate(items):
            m = item.mesh
            triangles = np.asarray(m.verts[m.tris], dtype="<f4")
            meshes.append([base64.b64encode(triangles).decode(), PALETTE[i % len(PALETTE)]])
        return meshes

    def faces(group):
        return [base64.b64encode(np.asarray(i.mesh.face_ids, dtype="<i4")).decode() for i in group]

    data = dict(
        names=list(result.parts),
        assembly_names=list(assembled_names),
        features=[i.mesh.features for i in items],
        assembly_features=[i.mesh.features for i in assembled],
        faces=faces(items),
        assembly_faces=faces(assembled),
        image=base64.b64encode((result.out_dir / "views.png").read_bytes()).decode(),
        layout=encode(items),
        assembled=encode(assembled),
        sizes=[
            f"{name.replace('_', ' ').capitalize()}   " + " × ".join(f"{n:.1f}" for n in p.size) + " mm"
            for name, p in result.parts.items()
        ],
    )
    path = result.out_dir / "preview.html"
    temp = path.with_suffix(".tmp")
    temp.write_text(HTML.replace("DATA_HERE", json.dumps(data).replace("<", "\\u003c")), encoding="utf8")
    temp.replace(path)


HTML = """<!DOCTYPE html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
<title>Part preview</title><style>
body{margin:0;background:#f2f5f8;color:#14253b;font:16px system-ui}
header,footer{position:absolute;left:5%;right:5%;display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{top:5%}footer{bottom:5%;color:#456}canvas{display:block;width:100vw;height:100dvh;touch-action:none;cursor:grab}
button{background:white;padding:10px 16px;border:1px solid #ced7de;border-radius:20px;font:inherit}
#sizes{white-space:pre-line;margin-right:auto;font-weight:600}[hidden]{display:none!important}
#still{width:100vw;height:72dvh;margin-top:14dvh;object-fit:contain}
#progress{display:inline-flex;align-items:center;gap:9px;background:white;padding:9px 15px;border-radius:24px;box-shadow:0 2px 9px #14253b12}
#progress.busy{position:fixed;left:50%;top:12px;transform:translateX(-50%);color:#c90915;font-size:20px;z-index:1;white-space:nowrap}
body:has(#progress.busy) header{top:76px}
#progress.busy:before{content:"";width:16px;height:16px;border:3px solid #ffd6d9;border-top-color:#c90915;border-radius:50%;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
#progress:empty{display:none}
body.loading header,body.loading #hint{visibility:hidden}
</style>
<body class="loading"><canvas id=c hidden></canvas><img id=still hidden alt="Rendered views of the part"><header><div id=sizes></div><button id=toggle></button><button id=pan>Pan</button><button id=reset>Reset View</button></header>
<footer><strong id="progress" role="status" class="busy">Loading preview…</strong><span id=hint>Drag to rotate · Shift-drag to pan · Scroll to zoom · Dimensions in print orientation</span></footer>
<script>
const c=document.getElementById('c'),progress=document.getElementById('progress');
const data=DATA_HERE, gl=c.getContext('webgl');
let program, usable=false, latest;
function message(text){
progress.textContent=text;
progress.classList.toggle('busy',text.endsWith('…'))}
function fallback(){
usable=false;c.hidden=true;pan.hidden=reset.hidden=toggle.hidden=true;
hint.textContent='3D unavailable in this browser · Showing the rendered views';
if(latest?.image){still.src='data:image/png;base64,'+latest.image;still.hidden=false}
else hint.textContent='3D unavailable · Open views.png in the design folder'}
c.addEventListener('webglcontextlost',fallback);

let buffers=[];
function shader(type,src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);
if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s)); gl.attachShader(program,s)}
function initialize(){program=gl.createProgram();
shader(gl.VERTEX_SHADER,`attribute vec3 pos,n;uniform vec3 center,scale;uniform vec2 shift;uniform mat3 rotation;
varying float v;void main(){vec3 p=rotation*(pos-center);gl_Position=vec4(p*scale,1.);gl_Position.xy+=shift;
v=.52+.48*dot(rotation*n,normalize(vec3(-.4,.6,.8)));}`);
shader(gl.FRAGMENT_SHADER,`precision mediump float;uniform vec3 color;varying float v;
void main(){gl_FragColor=vec4(color*v+vec3(.08),1.);}`);
gl.linkProgram(program);if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error('Shader link');
gl.useProgram(program);gl.enable(gl.DEPTH_TEST);gl.clearColor(.949,.961,.973,1);usable=true}
if(gl)try{initialize()}catch(e){console.warn(e)}
const loc=k=>gl.getUniformLocation(program,k);
function buffer(name,a){const id=gl.getAttribLocation(program,name),b=gl.createBuffer();
buffers.push(b);gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,a,gl.STATIC_DRAW);
return ()=>{gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.enableVertexAttribArray(id);gl.vertexAttribPointer(id,3,gl.FLOAT,false,0,0)}}
function scene(list){
let lo=[Infinity,Infinity,Infinity],hi=lo.map(x=>-x);
const parts=list.map(([encoded,col])=>{
const p=new Float32Array(Uint8Array.from(atob(encoded),x=>x.charCodeAt(0)).buffer),n=new Float32Array(p.length);
for(let i=0;i<p.length;i++){let k=i%3;lo[k]=Math.min(lo[k],p[i]);hi[k]=Math.max(hi[k],p[i])}
for(let i=0;i<p.length;i+=9){
let a=[0,1,2].map(j=>p[i+j+3]-p[i+j]),b=[0,1,2].map(j=>p[i+j+6]-p[i+j]);
let d=a.map((_,j)=>a[(j+1)%3]*b[(j+2)%3]-a[(j+2)%3]*b[(j+1)%3]),l=Math.hypot(...d)||1;
for(let j=0;j<9;j++)n[i+j]=d[j%3]/l}
const xyz=buffer('pos',p),norm=buffer('n',n);
return ()=>{xyz();norm();gl.uniform3fv(loc('color'),col);gl.drawArrays(gl.TRIANGLES,0,p.length/3)}});
return {parts,center:lo.map((x,i)=>(x+hi[i])/2),diag:Math.hypot(...lo.map((x,i)=>hi[i]-x))}}
let scenes=[], stamp='';
function loadModel(d){
latest=d;document.body.classList.remove('loading');
sizes.textContent=d.sizes.join('\\n');
if(!usable){fallback();return}
c.hidden=false;
try{
buffers.forEach(b=>gl.deleteBuffer(b)); buffers=[];
scenes=[scene(d.layout)];if(d.assembled.length)scenes.push(scene(d.assembled));
mode=mode===undefined?scenes.length-1:Math.min(mode,scenes.length-1);draw()}catch(e){console.warn(e);fallback()}}
async function poll(){
try{const r=await fetch('state',{headers:{'X-Model':stamp}});if(!r.ok)throw Error();
const msg=await r.json();message(msg.status);
if(msg.model){loadModel(msg.model);stamp=msg.stamp}}
catch{message(latest?'Disconnected · Showing last preview':'Preview offline · Restart live view')}
setTimeout(poll,500)}
let mode,yaw,pitch,zoom,dx,dy,panning=false;
pan.onclick=()=>{panning=!panning;pan.textContent=panning?"Rotate":"Pan"};
function draw(){if(!usable||!scenes.length){toggle.hidden=true;return}
const {parts,center,diag}=scenes[mode],w=c.width,h=c.height,r=1.55*zoom*Math.min(w,h)/diag;
toggle.hidden=scenes.length<2;toggle.textContent=mode?'Show pieces':'Assemble';
gl.uniform2f(loc("shift"),dx,dy);gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
let a=Math.cos(yaw),b=Math.sin(yaw),u=Math.cos(pitch),v=Math.sin(pitch);
gl.uniformMatrix3fv(loc('rotation'),false,[a,-b*v,b*u,-b,-a*v,a*u,0,u,v]);
gl.uniform3fv(loc('center'),center);gl.uniform3f(loc('scale'),r/w,r/h,-1/diag);
parts.forEach(f=>f())}
toggle.onclick=()=>{mode=1-mode;draw()};reset.onclick=()=>{yaw=-.6;pitch=.52;zoom=1;dx=dy=0;draw()};
c.onpointerdown=e=>c.setPointerCapture(e.pointerId);
c.onpointermove=e=>{if(c.hasPointerCapture(e.pointerId)){if(panning||e.shiftKey){dx+=2*e.movementX/innerWidth;dy-=2*e.movementY/innerHeight}else{yaw+=e.movementX*.01;pitch+=e.movementY*.01}draw()}};
c.onwheel=e=>{e.preventDefault();zoom=Math.max(.3,Math.min(6,zoom*Math.exp(-e.deltaY*.001)));draw()};
onresize=()=>{c.width=innerWidth*devicePixelRatio;c.height=innerHeight*devicePixelRatio;draw()};
addEventListener("keydown",e=>{if(e.key==="0")reset.onclick()});
reset.onclick();onresize();if(data){loadModel(data);message('')}else poll();
</script>"""
