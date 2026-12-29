// Run with node scripts/test-study-ui.mjs from apps/web.
import assert from 'node:assert/strict'
import {buildSync} from 'esbuild'

const {outputFiles}=buildSync({entryPoints:['src/studyUI.ts'],bundle:true,format:'esm',platform:'node',write:false})
const {cover,lessonState,suggestion,ui}=await import('data:text/javascript;base64,'+Buffer.from(outputFiles[0].contents).toString('base64'))
const cases={
 '电磁场与微波':'wave','通信网理论基础 B':'network','信息论与编码基础 B':'orbit','数字信号处理':'sample','通信系统建模与仿真':'model',
 '通信电子电路':'circuit','移动通信':'radio','信号与系统':'signal','篮球':'ball',
 '08012_中国古代文学（上）':'pages','中国近现代史纲要':'history','民法学 A':'law','西方哲学史':'mind',
 '大学英语ＩＩ':'language','电子商务':'finance','艺术设计':'art','天文学':'science','有机化学':'bio',
 '数据结构与算法':'code','English Literature':'pages','HISTORY 203':'history','Computer Networks':'network','CS101 Machine Learning':'code'
}
for(const [name,art] of Object.entries(cases)){
 const got=cover(name)
 assert.equal(got.art,art,name)
 assert(got.path&&got.colors.length===2)
}
for(const name of ['城市观察工作坊','Partnership','문화탐방']){
 const result=cover(name)
 assert(ui.fallback.includes(result.art))
 assert.deepEqual(cover(' '+name+' '),result)
}
assert.deepEqual(cover('ＡＢＣ１'),cover('abc1'))
for(const action of ui.actions){
 assert.equal(suggestion(action.words[0])?.label,action.label)
 for(const skill of action.after)assert.equal(suggestion('概念',skill)?.label,action.label)
}
assert.equal(suggestion('请重试，无法生成公式'),undefined)
assert.equal(suggestion('好的'),undefined)
assert.equal(suggestion('这个概念','quiz'),undefined)
const day=t=>String(Math.floor(t/86400))
const rows=[{starts:300,ends:500,cancelled:false},{starts:700,ends:900,cancelled:false},{starts:100,ends:950,cancelled:true}]
for(const [now,scene] of [[200,'alarm'],[300,'openBook'],[500,'cup'],[900,'night'],[86400,'clear']]){
 assert.equal(lessonState(rows,now,day).scene,scene)
}
assert.equal(lessonState([],0,day).label,'还没有课表')
console.log('Passed',Object.keys(cases).length,'course names, fallback covers, next actions and lesson states')

assert.equal(lessonState(rows,320,day).next,rows[1])
assert.equal(lessonState(rows,320,day).lesson,rows[0])
assert.equal(lessonState([...rows.slice(1)],320,day).lesson,rows[1])
assert.equal(cover("大学英语","history").art,"history")
assert.equal(cover("大学英语","bad").art,"language")
