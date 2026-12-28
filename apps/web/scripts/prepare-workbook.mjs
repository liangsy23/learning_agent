import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const assets=process.env.ALAN_WORKBOOK_ROOT||path.resolve(root,'../tablet/src/main/assets');
const out=path.join(root,'public/report/workbook');
await fs.mkdir(out,{recursive:true});
await fs.cp(assets,out,{recursive:true});
const template=await fs.readFile(path.join(assets,'index.html'),'utf8');
if(!template.includes('src="desk.js"'))throw Error('作业本缺少书写入口');
await fs.writeFile(path.join(out,'index.html'),template
  .replace('<script defer src="desk.js">','<script defer src="browser.js"></script>\n<script defer src="desk.js">')
  .replace('请更新 Android 系统 WebView 或 Chrome，重新打开应用。','请重新打开页面，检查浏览器存储权限。'));
await fs.copyFile(path.join(root,'scripts/workbook-browser.js'),path.join(out,'browser.js'));
