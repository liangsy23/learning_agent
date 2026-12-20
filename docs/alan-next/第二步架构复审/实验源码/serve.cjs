/* 可选的同机评分演示。回环地址、随机端口、内存会话。没有应用账号或数据库。 */
const http=require('node:http');
const {randomBytes}=require('node:crypto');
const {html,book,bank}=require('./build.cjs');
const {makeVault}=require('./grade.js');
function preview(){
  const page=html(false);
  const vault=makeVault(bank,book);
  const sessions=new Set();
  let origin;
  const server=http.createServer(async(req,res)=>{
    const send=(status,body,headers={})=>{
      res.writeHead(status,{'Cache-Control':'no-store','Content-Type':'application/json;charset=utf-8',
      'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer',...headers});
      res.end(typeof body==='string'?body:JSON.stringify(body));};
    try{
      if('http://'+req.headers.host!==origin)return send(400,{error:'host'});
      let id=req.headers.cookie?.match(/(?:^|; *)alanreview=(s[a-f0-9]{40})(?:;|$)/)?.[1];
      if(req.method==='GET' && req.url==='/'){
        if(!sessions.has(id)){
          if(sessions.size>=128)return send(429,{error:'limit'});
          id='s'+randomBytes(20).toString('hex');sessions.add(id);
        }
        return send(200,page,{'Content-Type':'text/html;charset=utf-8','Set-Cookie':'alanreview='+id+'; SameSite=Strict; HttpOnly; Path=/'});
      }
      if(req.method!=='POST'||req.url!=='/api')return send(404,{error:'route'});
      if(!sessions.has(id)||req.headers.origin!==origin||req.headers['content-type']!=='application/json')return send(403,{error:'access'});
      let text='';
      req.setEncoding('utf8');
      for await(const chunk of req){text+=chunk;if(text.length>5000)return send(413,{error:'size'});}
      const request=JSON.parse(text);
      if(request.kind==='reset'){sessions.delete(id);return send(200,{reset:true});}
      const result=vault.handle(id,request);
      send(200,result);
    } catch(e){
      const error=['bad_run','conflict','action','cancelled','identity','scope','input','missing','closed','quota'].includes(e.message)?e.message:'invalid';
      send(error==='conflict'?409:400,{error});
    }
  });
  return new Promise((ok,err)=>server.once('error',err).listen(0,'127.0.0.1',()=>{
    origin='http://127.0.0.1:'+server.address().port;
    ok({server,origin,vault});}));
}
if(require.main===module) preview().then(({origin})=>console.log('在浏览器打开 '+origin+'/ ，按 Ctrl+C 结束。'));
module.exports={preview};