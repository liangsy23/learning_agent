import assert from 'node:assert/strict'
import {buildSync} from 'esbuild'
const bundle = buildSync({entryPoints:['src/experiments.ts'],bundle:true,format:'esm',platform:'node',write:false})
const {requestFor, pickTime, chartPoint, display, signed, pickPulse} = await import(
  'data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'))
const command = {revision:2,kind:'predict',values:{match:false,direction:'negative'},assistance:'none'}
const receipt = requestFor(command)
assert.ok(receipt.request_id)
assert.deepEqual(requestFor({...command},receipt),receipt)
for(const other of [{revision:3},{kind:'grade'},{values:{match:true,direction:'negative'}},{assistance:'hint'}]){
  assert.notEqual(requestFor({...command,...other},receipt).request_id,receipt.request_id)
}
assert.equal(display(null),'∞')
assert.equal(display(5/3),'1.667')
assert.equal(signed(30,-40),'30 − j40')
assert.equal(signed(0,0),'0 + j0')
assert.deepEqual(chartPoint({real:0,imag:.5}),[100,60])
assert.deepEqual(chartPoint({real:0,imag:-.5}),[100,140])
const pulse={min_us:-.2,max_us:3}
assert.equal(pickTime(.0625,pulse),0)
assert.equal(pickTime(.3125,pulse),.8)
assert.equal(pickTime(-.5,pulse),-.2)
let pair = pickPulse([],0)
assert.deepEqual(pickPulse(pair,.8),[0,.8])
assert.deepEqual(pickPulse([0,.8],.15),[.15])
assert.deepEqual(pickPulse([.8],0),[0])
console.log('Passed experiment retries, reflection sign, pulse markers and units')
