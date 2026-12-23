import assert from 'node:assert/strict'
import {buildSync} from 'esbuild'
const bundle = buildSync({entryPoints:['src/evidence.ts'], bundle:true, platform:'node', format:'esm', write:false})
const {answerReceipt, statusLabel, canReopen, correction} = await import(
  'data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].contents).toString('base64'))
const attempt={revision:0,choice:0,reason:'依据刻度',assistance:'unknown'}
const once=answerReceipt(attempt)
assert.ok(once.request_id)
assert.deepEqual(answerReceipt({...attempt},once),once)
for(const field of [{revision:1},{choice:2},{reason:'依据交点'},{assistance:'none'}])
  assert.notEqual(answerReceipt({...attempt,...field},once).request_id,once.request_id)
assert.equal(statusLabel('unknown'),'帮助未标明')
assert.equal(canReopen({state:'withdrawn',source:{asset_id:'a'}}),false)
assert.equal(canReopen({state:'independent',source:{asset_id:'a',changed:true}}),false)
assert.equal(canReopen({state:'assisted',source:{asset_id:'a'}}),true)
assert.deepEqual(correction('hint:after',2),{kind:'hint',timing:'after',revision:2})
console.log('Passed web assistance, correction timing, revocation and probe retry')
