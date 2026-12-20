// Run from the active repository root. Evaluates the existing web suggestion function only.
const ts=require(process.cwd()+'/apps/web/node_modules/typescript'),fs=require('node:fs'),vm=require("node:vm");
const target='apps/web/src/studyUI.ts'
const c=ts.transpileModule(fs.readFileSync(target,'utf-8'),{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,esModuleInterop:true,resolveJsonModule:true}})
let sandbox={exports:{},require:s=>require(process.cwd()+'/shared/study-ui.json')}
vm.runInNewContext(c.outputText,sandbox)
let result={cases:[],actions:sandbox.exports.ui.actions.map(a=>a.label)}
for (const [text,skill] of [["二十世纪的实验验证了这个公式。现在请代入数字计算。"],["本段不涉及公式，也不用做题。"],["这是抽象概念，咱们来做个小练习。"],["公式有很多，先从这个定理开始。"],["公式有很多，先从这个定理开始。","layers"],["错误处理举例：请求失败后该怎么计算重试次数？"]]){let v=sandbox.exports.suggestion(text,skill);result.cases.push([text,skill||"",v?.label||null])}
console.log(JSON.stringify(result))
