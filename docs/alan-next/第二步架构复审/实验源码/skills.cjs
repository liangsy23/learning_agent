/* 仅构建这份试验页。技能说明当数据读取，不加载包中的任何可执行文件。 */
'use strict';
const fs=require('node:fs'), path=require('node:path');
const index=require('../学习技能目录.json');
const {createRouter}=require('./router.js');
const root=path.join(__dirname,'skills');
function parseSkill(text,dir){
  const data=text.replace(/\r\n/g,'\n').match(/^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\nmetadata: ([^\n]+)\n---\n/);
  if(!data||data[1]!==dir)throw Error('技能头或目录不匹配 '+dir);
  const meta=JSON.parse(data[3]);
  if(!meta||Object.keys(meta).sort().join()!=='id,need,slot,utterance,version'||'alan-'+meta.id.replace('.','-')!==dir)throw Error('无效登记 '+dir);
  const row=index.skills.find(s=>s.id===meta.id&&s.version===meta.version&&s.status==='样机');
  if(!row || !meta.utterance || typeof meta.utterance!=='string' || meta.utterance.length>40)throw Error('未登记在本版候选目录 '+dir);
  for(const name of ['什么时候用','怎样完成','停止和恢复','如何复验']){
    if(!text.includes('## '+name))throw Error(dir+' 缺少 '+name);
  }
  // 编译后的目录不包括原始答案、整段技能正文或内置评测。
  return Object.freeze({...meta,seq:row.seq,name:data[1],title:row.title,description:data[2],
    permission:row.permission,result:row.result});
}
function discover(){
  const data=fs.readdirSync(root,{withFileTypes:true}).filter(d=>d.isDirectory()).map(d=>
    parseSkill(fs.readFileSync(path.join(root,d.name,'SKILL.md'),'utf8'),d.name)).sort((a,b)=>a.seq-b.seq);
  createRouter(data);
  if(!index.skills.filter(s=>s.status==='样机').every(s=>data.some(d=>d.id===s.id)))throw Error('样机登记缺项');
  return Object.freeze(data);
}
if(require.main===module)for(const s of discover())console.log(s.id,s.slot,s.need,s.permission);
module.exports={parseSkill,discover};