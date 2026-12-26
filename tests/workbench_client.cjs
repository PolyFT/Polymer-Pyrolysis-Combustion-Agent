'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
function element(){
  return {children:[], textContent:'', value:'', append(e){this.children.push(e)}, replaceChildren(){this.children=[]}};
}
const elements = Object.fromEntries(['history','form','mode','inputs','files','question','budget','submit','status','result'].map(k=>[k,element()]));
const a='a'.repeat(20), b='b'.repeat(20);
let rejectList=false;
function response(body,ok=true){return {ok,json:async()=>body};}
const report = id=>({id,answer:'# valid synthetic report',result:{scope:'synthetic',records:[]}});
let release;
const sandbox={document:{getElementById:id=>elements[id],createElement:element},fetch:async path=>{
  if(path==='/history')return rejectList?response({},false):response([a,b]);
  if(path==='/task/'+b)return response({error:'历史任务损坏或格式不受支持'},false);
  if(path==='/task/'+a)return response(report(a));
  throw Error('unexpected route '+path);
}};
vm.runInNewContext(fs.readFileSync('orchestrator/workbench.js','utf8'), sandbox);
const select = value=>{elements.history.value=value;return elements.history.onchange({target:elements.history});};
(async()=>{
  await new Promise(setImmediate);
  assert.equal(elements.history.children.length,3);
  await select(a);
  assert.equal(elements.result.children.length,1);
  await select(b);
  assert.match(elements.status.textContent,/历史任务损坏/);
  assert.equal(elements.result.children.length,0);
  await select(a);
  assert.equal(elements.result.children.length,1);
  assert.equal(elements.status.textContent,'');
  sandbox.fetch=async path=>path.endsWith(a)?new Promise(resolve=>{release=resolve}):response({error:'历史任务损坏'},false);
  const pending=select(a);
  await select(b);
  release(response(report(a)));
  await pending;
  assert.equal(elements.result.children.length,0);
  assert.match(elements.status.textContent,/历史任务损坏/);
  console.log('history failure, recovery, and stale response: passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
