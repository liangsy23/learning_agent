'use strict';
// Each side is a signed sum of integer constants and integer multiples of x.
// An unsupported expression must never be graded as a wrong answer.
window.checkSteps=raw=>{
 const clean=raw.replace(/[０-９]/g,s=>String.fromCharCode(s.charCodeAt(0)-65248)).replace(/[－−–]/g,'-').replace(/＋/g,'+').replace(/＝/g,'=').replace(/[XＸｘ]/g,'x');
 const rows=clean.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
 if(rows.length<2||rows.length>20)throw Error('请写 2 至 20 行完整等式，第一行是原题。');
 function side(s){
  if(!s||s.length>60||!/^[-+]?(?:\d{1,5}x?|x)(?:[+-](?:\d{1,5}x?|x))*$/.test(s))throw Error('只支持 x、整数、加减号和等号，例如 2x+3=11。');
  let a=0,b=0;
  for(const t of s.match(/[+-]?(?:\d+x?|x)/g)){
   if(t.endsWith('x'))a+=t==='x'||t==='+x'?1:t==='-x'?-1:+t.slice(0,-1);else b+=+t
  }
  return [a,b]
 }
 const eq=rows.map((s,i)=>{
  if(/\d\s+\d/.test(s))throw Error('请核对第 '+(i+1)+' 行的数字。');
  const halves=s.replace(/\s+/g,'').replace(/(\d)[*×]x/g,'$1x').split('=');
  if(halves.length!==2)throw Error('第 '+(i+1)+' 行缺少完整等式。');
  const [a,b]=side(halves[0]),[c,d]=side(halves[1]);
  if(a===c)throw Error('第 '+(i+1)+' 行没有唯一解，请先核对这行。');
  return {a,b,c,d,m:a-c,k:d-b}
 });
 const first=eq[0],{a,b,c,d,m,k}=first;
 const bad=eq.findIndex(v=>v.k*m!==k*v.m);
 function gcd(x,y){return y?gcd(y,x%y):x}
 const g=gcd(Math.abs(k),Math.abs(m)),n=k/g*Math.sign(m),den=Math.abs(m/g);
 const result=den===1?String(n):(n<0?'-':'')+'\\frac{'+Math.abs(n)+'}{'+den+'}';
 const term=t=>t===1?'x':t===-1?'-x':t+'x';
 const steps=[];
 if(b&&c===0)steps.push(term(a)+'='+d+(b>0?'-':'+')+Math.abs(b));
 if(m!==1||c||!steps.length)steps.push(term(m)+'='+k);
 if(steps[steps.length-1]!=='x='+result)steps.push('x='+result);
 const flip=bad>0&&eq[bad-1].b!==0&&eq[bad].b===0&&eq[bad].m===eq[bad-1].m&&eq[bad].k===eq[bad-1].d+eq[bad-1].b;
 function typeset(s){
  try{if(window.katex?.renderToString)return window.katex.renderToString(s,{displayMode:true,throwOnError:false})}catch(_){}
  return '<p>'+escapeHTML(s.replace(/\\frac\{(\d+)\}\{(\d+)\}/g,'$1/$2'))+'</p>'
 }
 const html='<div class="'+(bad<0?'key':'step')+'">'+(bad<0?'各行方程的解一致':'第 '+(bad+1)+' 行 · '+(flip?'移项时符号没有改变':'与原方程的解不同'))+'</div>'+
  (bad<0?'':'<p>'+escapeHTML(rows[bad])+'</p>')+
  '<h3>从原题推导</h3>'+steps.map((s,i)=>'<div class="'+(i===steps.length-1?'key':'')+'">'+typeset(s)+'</div>').join('')+
  '<p>将结果代回原方程，左右两边相等。此检查只核对每行的解，不判断过程是否完整。</p>';
 return {html,bad,result,steps,flip,summary:(bad<0?'各行方程的解一致':'第 '+(bad+1)+' 行：'+(flip?'移项时符号没有改变':'与原方程的解不同'))+'\n'+steps.map(s=>'$$'+s+'$$').join('\n')}
};
