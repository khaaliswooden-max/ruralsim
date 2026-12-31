// RuralSim homepage reel: renders one frame at a time from the published county data. Paper sky, land in natural colours (D-230).
import * as THREE from './three.module.js';
THREE.ColorManagement.enabled=false;
const Q=new URLSearchParams(location.search),W=+Q.get('w')||3840,H=+Q.get('h')||2160,PX=+Q.get('px')||(H>W?W/830:H/2160);
export const FPS=30,DUR=24,X=.7;                       // seconds; X = cross-dissolve
const R=new THREE.WebGLRenderer({antialias:false,preserveDrawingBuffer:true});R.setPixelRatio(1);R.setSize(W,H);R.outputColorSpace=THREE.LinearSRGBColorSpace;R.autoClear=true;document.body.append(R.domElement);
const get=async f=>new Float32Array(await(await fetch(f)).arrayBuffer()),js=async f=>(await fetch(f)).json();
const cl=(x,a=0,b=1)=>Math.max(a,Math.min(b,x)),sm=(a,b,x)=>{x=cl((x-a)/(b-a));return x*x*(3-2*x)},mix=(a,b,t)=>a+(b-a)*t;
const COM=`precision highp float;precision highp int;
const vec3 SHEET=vec3(.0784,.2392,.5608),PAPER=vec3(.957,.945,.910),YEL=vec3(.949,.761,.188),WATER=vec3(.64,.80,1.),DEEP=vec3(.030,.105,.300);
uniform vec3 cam;uniform vec2 fog;uniform float px;
vec3 haze(vec3 c,vec3 p){float d=distance(p,cam);return mix(c,PAPER,(1.-exp(-pow(max(0.,d-fog.x)/fog.y,1.35)))*.93);}
`;
const mat=(vs,fs,u={},o={})=>new THREE.RawShaderMaterial({glslVersion:THREE.GLSL3,vertexShader:`precision highp float;precision highp int;uniform mat4 modelViewMatrix,projectionMatrix,viewMatrix;uniform vec3 cameraPosition;`+vs,fragmentShader:COM+`out vec4 o;`+fs,uniforms:{cam:{value:new THREE.Vector3},fog:{value:new THREE.Vector2(1,1)},px:{value:PX},...u},...o});

// ---- drafting sheet under each model
const sheet=(y,step,size)=>{const m=new THREE.Mesh(new THREE.PlaneGeometry(size,size).rotateX(-Math.PI/2).translate(0,y,0),mat(`in vec3 position;out vec3 P;void main(){P=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
`in vec3 P;uniform float st;float g(vec2 q,float w){vec2 f=fwidth(q),d=abs(fract(q-.5)-.5)/f;vec2 a=clamp(w-d+.5,0.,1.)*smoothstep(vec2(.34),vec2(.08),f);return max(a.x,a.y);}
void main(){vec3 c=PAPER;c=mix(c,vec3(.42,.56,.84),max(.46*g(P.xz/st,.8*px),.95*g(P.xz/(st*5.),1.15*px)));o=vec4(haze(c,P),1.);}`,{st:{value:step}}));return m};

// ---- lines drawn in screen space from world-space widths
const LVS=`in vec2 position;in vec4 a;in vec4 b;in float w;uniform vec2 res;uniform float minpx,scale,bias;uniform vec3 cameraPos;out vec3 P;out float L;out vec2 e;out float A;flat out float hw;
void main(){vec4 A0=viewMatrix*vec4(a.xyz,1.),B0=viewMatrix*vec4(b.xyz,1.);float n=-20.;
 if(A0.z>n&&B0.z>n){gl_Position=vec4(2.,2.,2.,1.);return;}
 float ta=0.,tb=1.;if(A0.z>n)ta=(n-A0.z)/(B0.z-A0.z);if(B0.z>n)tb=(n-A0.z)/(B0.z-A0.z);vec4 a1=mix(A0,B0,ta),b1=mix(A0,B0,tb);
 vec4 ca=projectionMatrix*a1,cb=projectionMatrix*b1;vec2 sa=ca.xy/ca.w*res*.5,sb=cb.xy/cb.w*res*.5;vec2 d=sb-sa;float l=max(length(d),1e-4);d/=l;if(l<1e-3)d=vec2(1.,0.);vec2 nn=vec2(-d.y,d.x);
 float t=position.x;vec4 c=t<.5?ca:cb;float wpx=w*scale*projectionMatrix[1][1]*res.y*.5/c.w;float W=max(wpx,minpx);A=clamp(wpx/minpx,.0,1.);hw=W*.5;float ext=W*.5+1.,ex=wpx>minpx+1.?W*.42:0.;
 vec2 s=(t<.5?sa-d*ex:sb+d*ex)+nn*position.y*ext;e=vec2(t<.5?-ex:l+ex,position.y*ext);L=mix(a.w,b.w,mix(ta,tb,t));
 P=mix(a.xyz,b.xyz,mix(ta,tb,t));gl_Position=vec4(s/(res*.5)*c.w,c.z-bias*c.w,c.w);}`;
const lines=(d,col,o)=>{const g=new THREE.InstancedBufferGeometry;g.setAttribute('position',new THREE.BufferAttribute(new Float32Array([0,-1,1,-1,1,1,0,1]),2));g.setIndex([0,1,2,0,2,3]);
 const ib=new THREE.InstancedInterleavedBuffer(d,9);g.setAttribute('a',new THREE.InterleavedBufferAttribute(ib,4,0));g.setAttribute('b',new THREE.InterleavedBufferAttribute(ib,4,4));g.setAttribute('w',new THREE.InterleavedBufferAttribute(ib,1,8));g.instanceCount=d.length/9;
 const m=new THREE.Mesh(g,mat(LVS,`in vec3 P;in float L;in vec2 e;in float A;flat in float hw;uniform vec3 col,focus;uniform float op,wave,pulse,time,glow;
 void main(){float r=distance(P.xz,focus.xz);float on=1.-smoothstep(wave-1200.,wave,r);float front=on*smoothstep(wave-9500.,wave-1200.,r);
 float al=clamp(hw-abs(e.y)+.5,0.,1.)*on*op*mix(.35,1.,A);vec3 c=mix(col,vec3(1.),front*.6);
 if(pulse>0.){float q=fract(L/5200.-time*.42);float p=exp(-pow((q-.5)*9.,2.));c=mix(c*.80,vec3(1.,.95,.72),p);}
 if(al<.004)discard;c=haze(c*(1.+glow),P);float d=distance(P,cam);al*=mix(1.,.55,smoothstep(fog.x,fog.x+fog.y*1.5,d));o=vec4(c,al);}`,
 {col:{value:new THREE.Vector3(...col)},res:{value:new THREE.Vector2(W,H)},minpx:{value:(o.min||2)*PX},scale:{value:o.scale||1},bias:{value:o.bias??.00004},op:{value:o.op||1},wave:{value:1e9},focus:{value:new THREE.Vector3},pulse:{value:o.pulse||0},time:{value:0},glow:{value:o.glow||0}},
 {transparent:true,depthWrite:false,side:THREE.DoubleSide}));m.frustumCulled=false;m.renderOrder=o.ord||3;return m};

// ---- one county
async function county(f){
 const M=await js(f+'.json'),{w,h,x0,y1,res,ex}=M;
 const tex=async n=>{const t=new THREE.DataTexture(await get(f+n),w,h,THREE.RGBAFormat,THREE.FloatType);t.minFilter=t.magFilter=THREE.LinearFilter;t.needsUpdate=true;return t};
 const ta=await tex('.a.f32'),tb=await tex('.b.f32'),tc=await tex('.c.f32'),S=new THREE.Scene,z0=-y1,wx=w*res,wz=h*res,base=-1500;
 const U={gain:{value:{'54047':1.06,'16081':1.12,'01131':1.24}[f]},ta:{value:ta},tb:{value:tb},tc:{value:tc},org:{value:new THREE.Vector2(x0,z0)},ext:{value:new THREE.Vector2(wx,wz)},top:{value:M.top},ex:{value:ex},ci:{value:M.ci||20},sun:{value:new THREE.Vector3(...M.sun)}};
 const C=96,st=f=='16081'?24:30,nx=Math.ceil(wx/st/C),nz=Math.ceil(wz/st/C),ix=[],pv=[];
 for(let j=0;j<=C;j++)for(let i=0;i<=C;i++)pv.push(i*st,0,j*st);for(let j=0;j<C;j++)for(let i=0;i<C;i++){const a=j*(C+1)+i;ix.push(a,a+C+1,a+1,a+1,a+C+1,a+C+2)}
 const cs=ta.image.data,tm=mat(`in vec3 position;uniform mat4 modelMatrix;uniform sampler2D ta;uniform vec2 org,ext;out vec3 P;void main(){vec2 p=(modelMatrix*vec4(position,1.)).xz;vec2 u=(p-org)/ext;float y=textureLod(ta,u,0.).x;P=vec3(p.x,y,p.y);gl_Position=projectionMatrix*viewMatrix*vec4(P,1.);}`,
 `in vec3 P;uniform sampler2D ta,tb,tc;uniform vec2 org,ext;uniform float top,ex,ci,time,gain;uniform vec3 sun;
 vec4 cub(sampler2D s,vec2 u){vec2 z=vec2(textureSize(s,0)),p=u*z-.5,f=fract(p);p=floor(p);vec2 w0=(1.-f)*(1.-f)*(1.-f)/6.,w1=(4.-6.*f*f+3.*f*f*f)/6.,w3=f*f*f/6.,w2=1.-w0-w1-w3;vec2 g0=w0+w1,g1=w2+w3,a=(p-.5+w1/g0+.0)/z,b=(p+1.5+w3/g1)/z;
  return g0.y*(g0.x*texture(s,vec2(a.x,a.y))+g1.x*texture(s,vec2(b.x,a.y)))+g1.y*(g0.x*texture(s,vec2(a.x,b.y))+g1.x*texture(s,vec2(b.x,b.y)));}
 float h2(vec2 p){uvec2 q=uvec2(ivec2(p)+200000);uint n=q.x*1597334677u^q.y*3812015801u;n=(n^(n>>15))*2654435769u;return float(n>>8)/16777216.;}
 float vn(vec2 p){float w=max(fwidth(p.x),fwidth(p.y));vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y),.5,smoothstep(.35,.9,w));}
 float ln(float f,float w){float g=fwidth(f);return clamp(w-abs(fract(f-.5)-.5)/g+.5,0.,1.)*smoothstep(.20,.07,g);}
 void main(){vec2 u=(P.xz-org)/ext;vec4 A=cub(ta,u),B=cub(tb,u);if(A.z<0.)discard;vec3 n=normalize(vec3(B.x,sqrt(max(.05,1.-B.x*B.x-B.y*B.y)),B.y)),v=normalize(cam-P);
  vec4 K=texture(tc,u);vec3 c=K.rgb;c*=1.+K.a*(.30*(vn(P.xz/26.)-.5)+.34*(vn(P.xz/11.+9.)-.5));   // tree crowns: texture only
  float s=max(dot(n,sun),0.)*B.z,k=clamp(A.w,0.,1.);
  vec3 l=vec3(.46,.57,.74)*(.30+.62*k*k)+vec3(1.42,1.26,.98)*s*1.08;   // blue sky light, warm sun
  vec3 q=c*l*gain;q=mix(vec3(dot(q,vec3(.3,.55,.15))),q,.80);{float m=max(q.r,max(q.g,q.b));q=q/(1.+max(0.,m-.72)*.55);}
  float hh=A.x/ex+3.7;float a=max(.16*ln(hh/ci,.7*px),.34*ln(hh/(ci*5.),1.*px));q=mix(q,vec3(.10,.17,.12),a*smoothstep(.004,.016,length(B.xy)));
  float wa=smoothstep(-6.,6.,A.y);if(wa>0.){vec3 hv=normalize(v+sun);float fr=pow(1.-max(v.y,0.),4.);vec3 wc=mix(vec3(.20,.42,.56),vec3(.62,.76,.84),clamp(fr+.18,0.,1.))*(.72+.28*B.z)+vec3(1.,.95,.8)*pow(max(hv.y,0.),420.)*.30;q=mix(q,wc,wa);float sh=clamp(1.3*px-abs(A.y)/fwidth(A.y)+.5,0.,1.);q=mix(q,vec3(.16,.30,.36),sh*.4);}
  o=vec4(haze(q,P),1.);}`,U);
 for(let j=0;j<nz;j++)for(let i=0;i<nx;i++){let lo=1e9,hi=-1e9,any=0;const s=C*st/res;for(let y=Math.floor(j*s);y<Math.min(h,(j+1)*s+2);y+=2)for(let x=Math.floor(i*s);x<Math.min(w,(i+1)*s+2);x+=2){const k=(y*w+x)*4,q=cs[k];lo=Math.min(lo,q);hi=Math.max(hi,q);if(cs[k+2]>-60)any=1}
  if(!any)continue;const g=new THREE.BufferGeometry;g.setAttribute('position',new THREE.BufferAttribute(new Float32Array(pv),3));g.setIndex(ix);g.boundingSphere=new THREE.Sphere(new THREE.Vector3(C*st/2,(lo+hi)/2,C*st/2),Math.hypot(C*st*.71,(hi-lo)/2)+50);const m=new THREE.Mesh(g,tm);m.position.set(x0+i*C*st,0,z0+j*C*st);S.add(m)}
 // cut sides, like a relief model
 const r=await get(f+'.rim.f32'),N=r.length/3,sp=[],si=[];for(let i=0;i<N;i++)sp.push(r[i*3],r[i*3+1],r[i*3+2],r[i*3],base,r[i*3+2]);for(let i=0;i<N-1;i++)si.push(i*2,i*2+1,i*2+2,i*2+2,i*2+1,i*2+3);
 const sg=new THREE.BufferGeometry;sg.setAttribute('position',new THREE.BufferAttribute(new Float32Array(sp),3));sg.setIndex(si);const sk=new THREE.Mesh(sg,mat(`in vec3 position;out vec3 P;void main(){P=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,`in vec3 P;void main(){vec3 n=normalize(cross(dFdx(P),dFdy(P)));float k=.62+.38*abs(n.x);vec3 c=mix(vec3(.30,.23,.17),vec3(.55,.45,.34),smoothstep(-1500.,400.,P.y))*k;o=vec4(haze(c,P),1.);}`,{},{side:THREE.DoubleSide}));sk.frustumCulled=false;S.add(sk);
 S.add(sheet(base,2000,900000));
 const Lr=await get(f+'.roads.f32'),Lp=await get(f+'.power.f32'),Lh=await get(f+'.hydro.f32'),L0=await get(f+'.rim0.f32');
 const hyd=lines(Lh,[.33,.60,.78],{min:1.5,scale:1.2,op:1,ord:2}),road=lines(Lr,[.86,.84,.79],{min:1.7,scale:.95,op:1,ord:3}),pow=lines(Lp,[.20,.23,.26],{min:1.6,scale:.6,op:.8,pulse:0,glow:0,ord:5,bias:.00002}),rim=lines(L0,[.957,.945,.910],{min:2.4,scale:14,op:1,ord:4,bias:.00022});S.add(hyd,road,pow);
 const bd=await get(f+'.bld.f32'),bg=new THREE.InstancedBufferGeometry().copy(new THREE.BoxGeometry(1,1,1).translate(0,.5,0));bg.instanceCount=bd.length/6;const ib=new THREE.InstancedInterleavedBuffer(bd,6);bg.setAttribute('c',new THREE.InterleavedBufferAttribute(ib,3,0));bg.setAttribute('s',new THREE.InterleavedBufferAttribute(ib,3,3));
 const bl=new THREE.Mesh(bg,mat(`in vec3 position,normal,c,s;uniform vec3 focus;uniform float wave,bs;out vec3 P,N;out float on;void main(){float r=distance(c.xz,focus.xz);on=1.-smoothstep(wave-2200.,wave,r);float g=on*(1.+.35*sin(on*3.1416));P=c+vec3(position.x*s.x*bs,(position.y*s.z*2.6*g-4.)*bs,position.z*s.y*bs);N=normal;gl_Position=on<=0.?vec4(2.,2.,2.,1.):projectionMatrix*viewMatrix*vec4(P,1.);}`,
 `in vec3 P,N;in float on;uniform vec3 sun;void main(){float d=max(dot(N,sun),0.);vec3 c=mix(vec3(.45,.42,.42),vec3(.97,.94,.88),.2+.8*d);c=mix(vec3(1.),c,smoothstep(.55,1.,on));o=vec4(haze(c,P),1.);}`,{sun:U.sun,focus:{value:new THREE.Vector3},wave:{value:1e9},bs:{value:1.35}}));bl.frustumCulled=false;S.add(bl);
 const hy=(x,z)=>{const i=cl(Math.round((x-x0)/res),0,w-1),j=cl(Math.round((z-z0)/res),0,h-1);return cs[(j*w+i)*4]};
 return {S,M,hy,road,pow,hyd,bl,rim}}

// ---- the country: every county a slab
async function country(){
 const d=await js('us.json'),S=new THREE.Scene,p=[],n=[],c=[],id=[],lp=[],tn=[];let k=0;
 const hl={'54047':1,'16081':2,'01131':3};
 for(const [g,q,tone] of d){const pts=[];for(let i=0;i<q.length;i+=2)pts.push(new THREE.Vector2(q[i],q[i+1]));if(THREE.ShapeUtils.area(pts)<0)pts.reverse();let cx=0,cy=0;for(const v of pts){cx+=v.x/pts.length;cy+=v.y/pts.length}
  const r=(Math.sin((+g)*12.9898)*43758.5453)%1,rnd=Math.abs(r),h=hl[g]||0,put=(x,y,z,nx,ny,nz)=>{p.push(x,y,-z);n.push(nx,ny,-nz);c.push(cx,-cy);id.push(rnd,h);tn.push(...tone)};
  for(const t of THREE.ShapeUtils.triangulateShape(pts,[]))for(const i of t)put(pts[i].x,1,pts[i].y,0,1,0);
  for(let i=0;i<pts.length;i++){const a=pts[i],b=pts[(i+1)%pts.length],l=Math.hypot(b.x-a.x,b.y-a.y)||1,nx=(b.y-a.y)/l,nz=-(b.x-a.x)/l;for(const [v,y] of [[a,0],[b,0],[b,1],[a,0],[b,1],[a,1]])put(v.x,y,v.y,nx,0,nz)
   lp.push(a.x,1,-a.y,0,b.x,1,-b.y,l,1,cx,-cy,rnd,h)}}
 const HT=`uniform float time;float wv(vec2 c){float d=c.x*.86+c.y*.35;float f=mod(time*760.+900.,99999.)-2600.;float q=(d-f)/300.;return exp(-q*q);}
 float ht(vec2 c,vec2 i){return 8.+8.*i.x+26.*wv(c)*(.55+.9*i.x)+(i.y>.5?10.:0.);}`;
 const g=new THREE.BufferGeometry;for(const [a,v,s] of [['position',p,3],['normal',n,3],['c',c,2],['id',id,2],['tn',tn,3]])g.setAttribute(a,new THREE.BufferAttribute(new Float32Array(v),s));
 const m=new THREE.Mesh(g,mat(`in vec3 position,normal,tn;in vec2 c,id;out vec3 P,N;out float w,y;flat out vec2 I;flat out vec3 K;${HT}void main(){w=wv(c);P=vec3(position.x,position.y*ht(c,id),position.z);y=position.y;N=normal;I=id;K=tn;gl_Position=projectionMatrix*viewMatrix*vec4(P,1.);}`,
 `in vec3 P,N;in float w,y;flat in vec2 I;flat in vec3 K;uniform float pick;void main(){vec3 s=normalize(vec3(-.55,.62,-.45));float d=max(dot(N,s),0.);vec3 b=K*(.93+.14*I.x);vec3 c=b*(vec3(.42,.47,.56)+vec3(1.02,.96,.84)*d);if(N.y<.5)c=mix(vec3(.36,.28,.20),vec3(.56,.46,.35),y)*(.45+.75*d);
 if(I.y>.5&&I.y<1.5)c=mix(c,vec3(.18,.42,1.)*(.5+.6*d),pick);o=vec4(haze(c,P),1.);}`,{time:{value:0},pick:{value:0}},{side:THREE.DoubleSide}));m.frustumCulled=false;S.add(m,sheet(0,100,60000));
 const nseg=lp.length/13,ld=new Float32Array(lp),lg=new THREE.InstancedBufferGeometry;lg.setAttribute('position',new THREE.BufferAttribute(new Float32Array([0,-1,1,-1,1,1,0,1]),2));lg.setIndex([0,1,2,0,2,3]);const ib=new THREE.InstancedInterleavedBuffer(ld,13);[['a0',4,0],['b0',4,4],['w0',1,8],['c',2,9],['id',2,11]].forEach(([k,s,o])=>lg.setAttribute(k,new THREE.InterleavedBufferAttribute(ib,s,o)));lg.instanceCount=nseg;
 const vs=LVS.replace('in vec4 a;in vec4 b;in float w;','in vec4 a0,b0;in float w0;in vec2 c,id;'+HT).replace('void main(){','void main(){float hh=ht(c,id);vec4 a=vec4(a0.x,hh,a0.zw),b=vec4(b0.x,hh,b0.zw);float w=w0;').replace('float n=-20.','float n=-2.');
 const ln=new THREE.Mesh(lg,mat(vs,`in vec3 P;in vec2 e;in float A;flat in float hw;in float L;void main(){float a=clamp(hw-abs(e.y)+.5,0.,1.)*mix(.3,1.,A);float d=distance(P,cam);a*=exp(-pow(max(0.,d-fog.x)/fog.y,1.35));if(a<.004)discard;o=vec4(.96,.95,.90,a*.55);}`,{time:m.material.uniforms.time,res:{value:new THREE.Vector2(W,H)},minpx:{value:1.8*PX},scale:{value:.65},bias:{value:.00003}},{transparent:true,depthWrite:false,side:THREE.DoubleSide}));ln.frustumCulled=false;ln.renderOrder=3;S.add(ln);
 return {S,m}}

// ---- post: cross-dissolve, bloom, grade, sub-visible dither against banding
const rt=(w,h,s)=>new THREE.WebGLRenderTarget(w,h,{type:THREE.HalfFloatType,samples:s,depthBuffer:s>0,minFilter:THREE.LinearFilter,magFilter:THREE.LinearFilter});
const RA=rt(W,H,4),RB=rt(W,H,4),b1=rt(W/4,H/4,0),b2=rt(W/4,H/4,0),b3=rt(W/16,H/16,0),b4=rt(W/16,H/16,0),qs=new THREE.Scene,qc=new THREE.OrthographicCamera(-1,1,1,-1,0,1),qm=new THREE.Mesh(new THREE.PlaneGeometry(2,2));qs.add(qm);qm.frustumCulled=false;
const PV=`in vec3 position;out vec2 u;void main(){u=position.xy*.5+.5;gl_Position=vec4(position.xy,0.,1.);}`,tx=()=>({value:null});
const br=mat(PV,`in vec2 u;uniform sampler2D A,B;uniform float k;uniform vec2 t;void main(){vec3 c=vec3(0.);for(int i=-1;i<=2;i++)for(int j=-1;j<=2;j++){vec2 q=u+(vec2(i,j)-.5)*t;c+=min(mix(texture(A,q).rgb,texture(B,q).rgb,k),1.4);}c/=16.;float l=min(c.r,c.g)*1.0;o=vec4(c*smoothstep(.70,1.05,l),1.);}`,{A:tx(),B:tx(),k:{value:0},t:{value:new THREE.Vector2(1/W,1/H)}});
const bl=mat(PV,`in vec2 u;uniform sampler2D A;uniform vec2 d;void main(){vec3 c=vec3(0.);float s=0.;for(int i=-9;i<=9;i++){float w=exp(-float(i*i)/32.);c+=w*texture(A,u+float(i)*d).rgb;s+=w;}o=vec4(c/s,1.);}`,{A:tx(),d:{value:new THREE.Vector2}});
const fin=mat(PV,`in vec2 u;uniform sampler2D A,B,C,D;uniform float k,seed;uvec2 h(uvec2 v){v=v*1664525u+1013904223u;v.x+=v.y*1664525u;v.y+=v.x*1664525u;v^=v>>16u;v.x+=v.y*1664525u;v.y+=v.x*1664525u;v^=v>>16u;return v;}
void main(){vec3 c=mix(texture(A,u).rgb,texture(B,u).rgb,k)+texture(C,u).rgb*0.+texture(D,u).rgb*0.;vec2 q=u-.5;c*=1.-.06*dot(q,q);c=min(c,vec3(1.));c=mix(c,c*c*(3.-2.*c),.18);vec2 r=vec2(h(uvec2(gl_FragCoord.xy)))/4294967295.;o=vec4(c+(r.x+r.y-1.)/255.,1.);}`,{A:tx(),B:tx(),C:tx(),D:tx(),k:{value:0},seed:{value:0}});
const pass=(m,t)=>{qm.material=m;R.setRenderTarget(t);R.render(qs,qc)};

const cam=new THREE.PerspectiveCamera(32,W/H,40,400000);
const only=Q.get('only'),T={us:!only||only.split(',').includes('us')?await country():null};for(const f of ['54047','16081','01131'])T[f]=!only||only.split(',').includes(f)?await county(f):null;
const V=(x,y,z)=>new THREE.Vector3(x,y,z),path=(P,t)=>new THREE.CatmullRomCurve3(P,false,'centripetal').getPoint(cl(t));
const TALL=H>W,FOV=TALL?55:36,HZ=+Q.get('hz')||.36,PITCH=Math.atan((.5-HZ)*2*Math.tan(FOV*Math.PI/360));   // HZ: horizon, as a share of the height from the top
const look=(p,q,fov,n,f,fx,fy)=>{cam.position.copy(p);cam.up.set(0,1,0);const d=Math.hypot(q.x-p.x,q.z-p.z);cam.lookAt(q.x,p.y-d*Math.tan(PITCH),q.z);cam.fov=FOV;cam.near=n;cam.far=f;cam.updateProjectionMatrix();cam.updateMatrixWorld();cam._f=[fx,fy]};
// shots: [start, end] in seconds of the loop, each running X past its end so the dissolve never freezes
export const SH=[{k:'54047',a:0,b:6},{k:'16081',a:6,b:11.8},{k:'01131',a:11.8,b:17.8},{k:'us',a:17.8,b:24}];
const DRAW={
 us(s){const {m}=T.us,u=(s+X)/(6.2+X);m.material.uniforms.time.value=s+X;m.material.uniforms.pick.value=sm(3.2,4.4,s);
  const e=u*u*u*(u*(u*6-15)+10),wv=[1250,0,-85];const p=path(TALL?[V(-700,900,1500),V(0,700,1250),V(650,430,800),V(1080,150,260)]:[V(-500,520,1250),V(50,430,1050),V(640,290,680),V(1090,105,230)],mix(u,e,.75)),q=path([V(-120,0,120),V(150,0,60),V(760,0,-20),V(...wv)],mix(u,e,.75));look(p,q,0,20,30000,1700,2600)},
 c(f,s,D,P,LK,fo,fy){const u=(s+X)/(D+X);look(path(P,u),path(LK,u),0,120,400000,fo,fy);T[f].pow.material.uniforms.time.value=s+X},
 '54047'(s){DRAW.c('54047',s,6,TALL?[V(-3600,6000,11000),V(-2200,5400,9000),V(-800,4700,6900)]:[V(-3000,3900,8600),V(-1600,3500,6800),V(0,3000,4700)],[V(3000,0,-3200),V(4000,0,-5000),V(5400,0,-6800)],9000,30000)},
 '16081'(s){DRAW.c('16081',s,5.8,TALL?[V(13200,7600,-10500),V(11600,6000,-5400),V(10200,4300,-1100)]:[V(13200,5200,-10500),V(11600,4200,-5900),V(10300,3100,-2100)],[V(3500,0,2500),V(3300,0,5600),V(3000,0,8200)],9000,34000)},
 '01131'(s){DRAW.c('01131',s,6,TALL?[V(13500,7000,9500),V(11500,6400,7200),V(9300,5700,4900)]:[V(13500,5000,8500),V(11200,4500,6200),V(8600,3900,3600)],[V(1000,0,-9000),V(-200,0,-9200),V(-1600,0,-9200)],12000,42000)}};
const scene=(i,s,t)=>{const k=SH[i].k;DRAW[k](s);const S=T[k].S;S.traverse(m=>{const u=m.material?.uniforms;if(u?.cam){u.cam.value.copy(cam.position);u.fog.value.set(...cam._f)}});R.setClearColor(new THREE.Color(.957,.945,.910),1);R.setRenderTarget(t);R.clear();R.render(S,cam)};
window.shot=(i,s)=>{scene(i,s,RA);post(0)};
function post(k){br.uniforms.A.value=RA.texture;br.uniforms.B.value=k?RB.texture:RA.texture;br.uniforms.k.value=k;pass(br,b1);
 const g=(a,b,w,h)=>{bl.uniforms.A.value=a.texture;bl.uniforms.d.value.set(1/w,0);pass(bl,b);bl.uniforms.A.value=b.texture;bl.uniforms.d.value.set(0,1/h);pass(bl,a)};g(b1,b2,W/4,H/4);bl.uniforms.A.value=b1.texture;bl.uniforms.d.value.set(0,0);pass(bl,b3);g(b3,b4,W/16,H/16);
 Object.assign(fin.uniforms.A,{value:RA.texture});fin.uniforms.B.value=k?RB.texture:RA.texture;fin.uniforms.C.value=b1.texture;fin.uniforms.D.value=b3.texture;fin.uniforms.k.value=k;pass(fin,null)}
// frame at loop time t: dissolves sit in the X seconds before each cut, and the last one lands on frame 0
window.frame=t=>{t=(t%DUR+DUR)%DUR;let i=SH.findIndex(q=>t<q.b);const q=SH[i],n=(i+1)%4,k=sm(q.b-X,q.b,t);scene(i,t-q.a,RA);if(k>0)scene(n,t-q.b,RB);post(k)};
window.grab=async url=>{const g=R.getContext(),b=new Uint8Array(W*H*4);R.setRenderTarget(null);g.readPixels(0,0,W,H,g.RGBA,g.UNSIGNED_BYTE,b);await fetch(url,{method:'POST',body:b})};

window.READY=1;
