// Two independent app databases, with the same two synthetic account names on each.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)(process.env.PARITY_PLAYWRIGHT||'playwright-core');
const [runFile,noteReceipt,ownerFile,recipientsFile,out]=process.argv.slice(2);
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const owner=read(ownerFile), reader=read(recipientsFile)[0], report=read(runFile).alan;
if(owner.origin!=='http://127.0.0.1:18012'||![owner.account,reader].every(u=>u.name.startsWith('journey-')))
 throw Error('Requires synthetic project QA accounts');
const hosts=['http://127.0.0.1:18083','http://localhost:18082'];
const route='/api/agent/conversations/'+report.conversation+'/messages/'+report.result.id+'/report';
const privateFile='/api/files/'+report.card.data.files[0].id;
const headers={'X-Learning-Client':'1'}, result={checks:[]};
fs.mkdirSync(out,{recursive:true});
const save=()=>fs.writeFileSync(path.join(out,'deployments.json'),JSON.stringify(result,null,2));
function check(name,passed){result.checks.push({name,passed:!!passed});save();if(!passed)throw Error(name)}
const browser=await chromium.launch({headless:true,executablePath:process.env.PARITY_BROWSER||undefined});
let grant,issuer;
try{
 const teacher=await browser.newContext(),student=await browser.newContext({viewport:{width:1260,height:800}});
 const ids={};
 for(const host of hosts){
  ids[host]=[];
  for(const [context,account] of [[teacher,owner.account],[student,reader]]){
   const login=await context.request.post(host+'/api/login',{data:account,headers});
   if(!login.ok())throw Error('QA login '+login.status());
   const me=await (await context.request.get(host+'/api/me')).json();
   if(me.name!==account.name)throw Error('Identity mismatch');
   ids[host].push(me.id);
  }
 }
 const [home,other]=hosts;
 check('same_names_have_distinct_account_ids_on_independent_deployments',ids[home].every((id,i)=>id!==ids[other][i]));
 for(const [label,suffix] of [['report',route],['file',privateFile],['note','/api/workspace/notes/'+read(noteReceipt).id]]){
  check('owner_private_link_available_on_original_'+label,(await teacher.request.get(home+suffix)).ok());
  check('same_owner_name_private_link_absent_on_other_'+label,(await teacher.request.get(other+suffix)).status()===404);
  check('reader_cannot_use_owner_private_link_'+label,(await student.request.get(home+suffix)).status()===404);
 }
 issuer=teacher.request;
 const list=await (await issuer.get(home+route+'/shares')).json();
 if(list.some(g=>g.name===reader.name))throw Error('Use a disposable recipient without a prior grant');
 const response=await issuer.post(home+route+'/shares',{data:{name:reader.name},headers});
 if(!response.ok())throw Error('Grant '+response.status());
 grant=(await response.json()).id;
 const page=await student.newPage(),suffix='/?sharedReport='+grant,api='/api/agent/shared-reports/'+grant;
 await page.goto(home+suffix);
 const frame=page.frameLocator('iframe[title="研究报告"]');
 await frame.getByText(/B22/).first().waitFor();
 check('authorized_link_renders_report_on_original',(await student.request.get(home+api)).ok());
 await page.screenshot({path:path.join(out,'original-deployment.png')});
 await page.goto(other+suffix);
 await page.getByText(/尚未分享给当前账号|分享已撤回/).waitFor();
 check('identical_grant_path_on_second_deployment_rejected',(await student.request.get(other+api)).status()===404&&await page.locator('iframe').count()===0);
 await page.screenshot({path:path.join(out,'second-deployment.png')});
 check('original_grant_still_valid_after_visiting_other',(await student.request.get(home+api)).ok());
 const revoked=await issuer.delete(home+route+'/shares/'+grant,{headers});
 check('owner_revokes_original_grant',revoked.ok());
 check('revoked_old_link_rejected_on_both_deployments',(await Promise.all(hosts.map(async h=>(await student.request.get(h+api)).status()))).every(s=>s===404));
 grant=null;
 result.status='passed';
}catch(e){result.status='failed';result.error=String(e);process.exitCode=1}
finally{if(grant&&issuer)await issuer.delete(hosts[0]+route+'/shares/'+grant,{headers});save();console.log(JSON.stringify(result));await browser.close()}
