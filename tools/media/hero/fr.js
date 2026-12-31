// node fr.js w h outprefix t1,t2,...  : single frames of the loop, for looking at
const {chromium}=require('playwright'),fs=require('fs'),{spawnSync}=require('child_process');
(async()=>{const [,,w,h,o,ts]=process.argv,port=9000+process.pid%900;let n;const srv=await require('./srv.js')(port,async(u,b)=>{const f=o+n+'.png';fs.writeFileSync(f+'.raw',b);spawnSync('ffmpeg',['-v','error','-y','-f','rawvideo','-pix_fmt','rgba','-s',w+'x'+h,'-i',f+'.raw','-vf','vflip','-pix_fmt','rgb24','-frames:v','1','-update','1',f]);fs.unlinkSync(f+'.raw')});
const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']}),p=await b.newPage();p.on('pageerror',e=>console.log('ERR',e.message));p.on('console',m=>/rror/.test(m.text())&&console.log(m.text().slice(0,600)));
await p.goto(`http://127.0.0.1:${port}/reel.html?w=${w}&h=${h}`);await p.waitForFunction(()=>window.READY,{timeout:100000});
for(n of ts.split(',')){const t=Date.now();await p.evaluate(async t=>{frame(t);await grab('/raw/f')},+n);console.log(n,Date.now()-t)}await b.close();srv.close()})()
