// node render.js w h part of fps out [scenes...]: renders frames part, part+of, ... as contiguous chunks into one ffmpeg
const {chromium}=require('playwright'),{spawn}=require('child_process');
(async()=>{const [,,w,h,a,z,fps,out]=process.argv,port=9000+process.pid%900;
const ff=spawn('ffmpeg',['-v','error','-y','-f','rawvideo','-pix_fmt','rgba','-s',w+'x'+h,'-r',fps,'-i','-','-vf','vflip,scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int','-c:v','libx264','-preset','ultrafast','-crf','6','-pix_fmt','yuv444p10le','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',out],{stdio:['pipe','inherit','inherit']});
const K=[['54047',0,6],['16081',6,11.8],['01131',11.8,17.8],['us',17.8,24]],t1=(+z-1)/fps,need=K.filter((k,i)=>(a/fps<k[2]&&t1>=k[1])||(t1>=(k[1]||24)-.7&&a/fps<(k[1]||24))).map(k=>k[0]).join(',');
const srv=await require('./srv.js')(port,(u,b)=>new Promise(r=>ff.stdin.write(b)?r():ff.stdin.once('drain',r)));
const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});const p=await b.newPage({viewport:{width:400,height:300}});p.on('pageerror',e=>{console.log('ERR',e.message);ff.kill();process.exit(1)});
await p.goto(`http://127.0.0.1:${port}/reel.html?w=${w}&h=${h}&only=${need}`);await p.waitForFunction(()=>window.READY,{timeout:300000});const t0=Date.now();
for(let i=+a;i<+z;i++){await p.evaluate(async t=>{frame(t);await grab('/raw/f')},i/fps);if((i-a)%10==9)console.log(i,((Date.now()-t0)/(i-a+1)|0)+'ms')}
ff.stdin.end();await new Promise(r=>ff.on('close',r));await b.close();srv.close();console.log('done',a,z)})();
