import assert from 'node:assert/strict'
import {buildSync} from 'esbuild'

const output = buildSync({entryPoints:['src/lessonPath.ts'],bundle:true,format:'esm',platform:'node',write:false})
const {captureTap, pageLabel, newSelection, withCapture} = await import(
  'data:text/javascript;base64,' + Buffer.from(output.outputFiles[0].contents).toString('base64'))
const first = captureTap('material', 13, 'recording', 960000)
const second = captureTap('material', 14, 'recording', 960000)
assert.equal(first.offset_ms, 60000)
assert.notEqual(first.mark_id, second.mark_id)
assert.equal(first.file_revision, first.material_id)
const row = withCapture({id:'recording'}, first)
assert.deepEqual(withCapture(row, first), row)
assert.equal(withCapture(row, second).marks.length, 2)
assert.throws(()=>withCapture({id:'closed'}, first))
assert.throws(()=>captureTap('material', 0))
assert.deepEqual(newSelection('slides','m'), {role:'slides',material_id:'m',file_revision:'m',printed_offset:null})
assert.equal(pageLabel({page:155,printed_page:143}), '印页 143 · PDF 155')
assert.equal(pageLabel({page:41}), 'PDF 41')
assert.equal(pageLabel({page:13,name:'课件.pptx'}), '幻灯片 13')
assert.equal('offset_ms' in captureTap('material',1), false)
console.log('Passed web mark identity, upload retry, timebase and explicit page labels')
