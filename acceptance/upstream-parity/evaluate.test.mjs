import test from 'node:test';
import assert from 'node:assert/strict';
import {checkReply,nativeToolNames,deepTutorAnswer} from './evaluate.mjs';

test('equivalent decimal notation is accepted without matching another number',()=>{
 assert.equal(checkReply({requiredNumbers:[3]},'结果是 3.0 V。')[0].found,true);
 for(const text of ['13.0 V','3.8 V','-3.0 V'])assert.equal(checkReply({requiredNumbers:[3]},text)[0].found,false);
});
test('the exact synthetic identifier is required',()=>{
 assert.equal(checkReply({requiredStrings:['R-17']},'地点是实验台 R-17。')[0].found,true);
 assert.equal(checkReply({requiredStrings:['R-17']},'地点是 R-170。')[0].found,false);
});
test('native plugin tool events count as execution evidence',()=>{
 assert.deepEqual(nativeToolNames([{type:'data',data:{name:'read_file'}},{type:'data',data:{name:'read_file'}}]),['read_file']);
 assert.deepEqual(nativeToolNames([{type:'text',text:'我已经调用 read_file'}]),[]);
 assert.deepEqual(nativeToolNames([{type:'tool_call',content:'solve_plan'},
   {type:'tool_result',metadata:{tool:'solve_plan'}}]),['solve_plan']);
});
test('DeepTutor final metadata supplies its authoritative answer',()=>{
 const event={type:'result',content:'',metadata:{response:'实际输出是 2.25 V'}};
 assert.equal(deepTutorAnswer('正在计算',event),'实际输出是 2.25 V');
});
test('an empty result cannot erase streamed content',()=>{
 assert.equal(deepTutorAnswer('实际输出是 2.25 V',{type:'result',content:'',metadata:{}}),'实际输出是 2.25 V');
});
