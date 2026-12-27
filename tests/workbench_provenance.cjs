'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
function element(){return {children:[],textContent:'',value:'',append(e){this.children.push(e)},replaceChildren(){this.children=[]}};}
const elements=Object.fromEntries(['history','form','mode','inputs','files','question','budget','submit','status','result'].map(k=>[k,element()]));
const id='a'.repeat(20);
const record={name:'fixture',id:'A',source:'fixture',license:'test',sha256:'a'.repeat(64),catalog_sha256s:['b'.repeat(64),'c'.repeat(64)]};
const report={id,answer:'# fixture',result:{scope:'synthetic',records:[record]}};
let failList=false;
const sandbox={document:{getElementById:k=>elements[k],createElement:element},fetch:async path=>({ok:!(path==='/history'&&failList),json:async()=>path==='/history'?(failList?{error:'fixture failure'}:[id]):report})};
vm.runInNewContext(fs.readFileSync('orchestrator/workbench.js','utf8'),sandbox);
const flatten=e=>[e.textContent,...e.children.flatMap(flatten)];
(async()=>{
  await new Promise(setImmediate);
  elements.history.value=id;
  await elements.history.onchange({target:elements.history});
  assert.equal(flatten(elements.result).filter(t=>t==='fixture · A · 参考信息').length,1);
  assert.ok(flatten(elements.result).includes('同一条参考谱，收录于 2 个谱库快照'));
  failList=true;
  elements.mode.value='demo';
  await elements.form.onsubmit({preventDefault(){}});
  assert.ok(flatten(elements.result).includes('同一条参考谱，收录于 2 个谱库快照'));
  assert.match(elements.status.textContent,/分析已完成，但历史列表更新失败/);
  assert.equal(elements.history.disabled,false);
  console.log('cross-snapshot provenance survives history retrieval and list-refresh failure: passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
