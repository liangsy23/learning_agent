// S13: sign out through the desktop UI, sign in as another student in the same tab.
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)(process.env.PARITY_PLAYWRIGHT||'playwright-core');
const [caseFile,accountFile,otherFile,out]=process.argv.slice(2);
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const [primary,secondary]=[accountFile,otherFile].map(read);
const [student,other]=[primary,secondary].map(c=>c.accounts.at(-1));
if(primary.origin!=='http://127.0.0.1:18010'||secondary.origin!==primary.origin||student.name===other.name||
   [student,other].some(a=>a.name==='peter'))throw Error('Requires two disposable local QA students');
const origin='http://127.0.0.1:18082',conv=read(caseFile).steps[0],headers={'X-Learning-Client':'1'};
const checks=[],report={checks};
const browser=await chromium.launch({headless:true,executablePath:process.env.PARITY_BROWSER||undefined});
async function check(label,ok){checks.push({label,ok:!!ok});if(!ok)throw Error(label)}
try {
 const page=await browser.newPage({viewport:{width:1400,height:880}});
 const http=page.context().request;await page.goto(origin);
 async function login(user){
  await page.getByPlaceholder('输入你的学习账号').fill(user.name);
  await page.getByPlaceholder('输入登录密码').fill(user.password);
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await page.getByRole('button',{name:'账号设置'}).waitFor();
 }
 await login(student);
 await check('owner_can_select_private_dialog',(await http.post(origin+'/api/agent/current',{headers,data:{id:conv.conversation}})).ok());
 await page.reload();
 await page.getByText(conv.question,{exact:true}).first().waitFor();
 const draft='留在学生本人输入框的草稿 '+conv.id;
 await page.getByRole('textbox',{name:'向阿蓝提问'}).fill(draft);
 await page.getByRole('button',{name:'账号设置'}).click();
 await page.getByRole('button',{name:'退出登录'}).click();
 await page.getByRole('heading',{name:'登录阿蓝'}).waitFor();
 const url=origin+'/api/agent/conversations/'+conv.conversation;
 await check('same_browser_anonymous_after_logout',(await http.get(url)).status()===401);
 await login(other);
 await page.getByRole('textbox',{name:'向阿蓝提问'}).waitFor();
 await check('other_student_cannot_read_private_dialog',(await http.get(url)).status()===404);
 await check('old_dialog_cannot_be_selected',(await http.post(origin+'/api/agent/current',{headers,data:{id:conv.conversation}})).status()===404);
 const listed=await (await http.get(origin+'/api/agent/conversations')).json();
 await check('old_dialog_missing_from_history',!listed.some(c=>c.id===conv.conversation));
 await check('unsent_draft_cleared',await page.getByRole('textbox',{name:'向阿蓝提问'}).inputValue()==='');
 await check('student_A_words_absent_from_page',!(await page.locator('body').innerText()).includes(conv.question));
 await page.reload();
 await page.getByRole('button',{name:'账号设置'}).waitFor();
 await check('refresh_still_belongs_to_second_student',await page.locator('.desktop-user strong').innerText()===other.name);
 await page.screenshot({path:path.join(out,'shared-device-after-login.png')});
 report.status='passed';
}catch(e){report.status='failed';report.error=String(e);process.exitCode=1}
finally{fs.writeFileSync(path.join(out,'shared-device.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));await browser.close()}
