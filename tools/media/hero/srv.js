// static files plus POST /raw/<n>, which writes the frame to that worker's ffmpeg or file
const http=require('http'),fs=require('fs'),path=require('path');
module.exports=(port,onraw)=>new Promise(r=>{const s=http.createServer((q,a)=>{const u=decodeURIComponent(q.url.split('?')[0]);if(q.method=='POST'){const b=[];q.on('data',c=>b.push(c));q.on('end',async()=>{await onraw(u,Buffer.concat(b));a.end('ok')});return}
const f=path.join(__dirname,path.normalize(u));if(!fs.existsSync(f)){a.writeHead(404);return a.end()}a.writeHead(200,{'content-type':f.endsWith('.js')?'text/javascript':f.endsWith('.html')?'text/html':'application/octet-stream'});fs.createReadStream(f).pipe(a)});s.listen(port,'127.0.0.1',()=>r(s))});
