'use strict';
const get = id => document.getElementById(id);
const add = (parent,tag,txt='',cls='') => {
  const el=document.createElement(tag);
  el.textContent=txt; el.className=cls; parent.append(el); return el;
};
const states={expand_catalog:'扩库重检',gc_ion_apices:'GC 离子峰复查',stop_unknown:'保留未知并停止'};
const stops={budget_exhausted:'达到调用上限',no_permitted_followup:'无可继续执行的分析',
  policy_stop:'策略选择停止',invalid_or_disallowed_choice:'拦截无效操作'};
function chart(box,run){
  const canvas=add(box,'canvas','','chart');
  const draw=()=>{
    const w=canvas.clientWidth, h=150, ratio=window.devicePixelRatio||1;
    canvas.width=w*ratio;canvas.height=h*ratio;
    const ctx=canvas.getContext('2d');ctx.scale(ratio,ratio);
    const t=run.positions,y=run.trace,max=y.reduce((a,b)=>Math.max(a,b),0)||1;
    const x=i=>18+(w-36)*(t[i]-t[0])/(t.at(-1)-t[0]),v=i=>119-100*y[i]/max;
    ctx.strokeStyle='#dbe5e6';
    for (const level of [19,69,119]){ctx.beginPath();ctx.moveTo(18,level);ctx.lineTo(w-18,level);ctx.stroke()}
    ctx.strokeStyle='#08766c';ctx.lineWidth=2;ctx.beginPath();
    y.forEach((_,i)=>ctx.lineTo(x(i),v(i)));ctx.stroke();
    for(const e of run.events){
      ctx.fillStyle=e.status==='candidate'?'#075e55':'#c86827';
      ctx.beginPath();ctx.arc(x(e.scan),v(e.scan),4,0,Math.PI*2);ctx.fill();
    }
    ctx.fillStyle='#46636b';ctx.font='12px sans-serif';ctx.textAlign='center';
    for(let k=0;k<=4;k++){let i=Math.round(k*(t.length-1)/4);ctx.fillText(Number(t[i].toPrecision(4)),x(i),140)}
  };
  draw();
}
function draw({id,answer,result:r}){
  const out=get('result');out.replaceChildren();
  const main=add(out,'article'),bar=add(main,'div','','row spread');
  add(bar,'h2',r.scope==='synthetic'?'模拟数据':'授权公开数据');
  const a=add(bar,'a','下载报告包');a.href='/task/'+id+'.zip';a.download='PPCA-'+id+'.zip';
  add(main,'p',answer.replace(/^# /,''));
  if(r.records){
    for(const rec of r.records){
      const item=add(main,'details');add(item,'summary',rec.name+' · '+rec.id+' · 参考信息');
      if(rec.catalog_sha256s?.length>1)add(item,'p','同一条参考谱，收录于 '+rec.catalog_sha256s.length+' 个谱库快照');
      add(item,'p',[rec.source,rec.license,...(rec.authors||[]),rec.sha256].join('\n'));
    }
    return;
  }
  const steps=r.trace.rounds||[r.trace];
  add(main,'small','补充分析 · '+steps.map(s=>states[s.action]).join(' → ')+' · '+stops[r.trace.stop_reason]);
  for(const [rid,run] of Object.entries(r.final.runs)){
    const box=add(out,'article'),head=add(box,'div','','row spread'),gc=run.axis==='rt_min';
    add(head,'h2',run.method+' · '+rid);
    add(head,'small',(gc?'总离子流 / 保留时间 (min)':'信号范数 / 温度 (℃)')+'　橙点为未归属信号');
    chart(box,run);
    const table=add(add(box,'div','','scroll'),'table'),row=add(table,'tr');
    for(const col of [gc?'保留时间 (min)':'温度 (℃)','强信号 ('+run.channel_unit+')','候选组分','参考记录','相对残差'])add(row,'th',col);
    for(const e of run.events){
      const line=add(table,'tr'), ok=e.status==='candidate';
      add(line,'td',Number(e.position.toPrecision(5))); add(line,'td',e.observed.slice(0,6).join(', ')||'—');
      add(line,'td',ok?e.candidates.map(c=>c.name).join('、'):'未归属',ok?'':'unknown');
      add(line,'td',ok?e.candidates.map(c=>r.final.evidence[rid][c.id].reference.record_id||c.id).join(', '):'—');
      add(line,'td',e.relative_residual==null?'—':e.relative_residual.toPrecision(3));
    }
  }
}
let historyRevision=0;
async function readJSON(response, fallback){
  let data;
  try{data=await response.json()}catch{throw Error(fallback)}
  if(!response.ok)throw Error(typeof data?.error==='string'?data.error:fallback);
  return data;
}
async function refresh(){
  const ids=await readJSON(await fetch('/history'),'无法读取历史任务列表');
  if(!Array.isArray(ids)||ids.some(id=>typeof id!=='string'||!/^[0-9a-f]{20}$/.test(id)))throw Error('历史任务列表格式不受支持');
  const list=get('history');
  list.replaceChildren();add(list,'option','最近任务').value='';
  ids.forEach(id=>add(list,'option',id.slice(0,10)).value=id);
}
get('mode').onchange=()=>get('inputs').hidden=get('mode').value==='demo';
get('history').onchange=async e=>{
  const revision=++historyRevision,id=e.target.value;
  get('result').replaceChildren();get('status').textContent='';
  if(!id)return;
  get('status').textContent='读取历史任务…';
  try{
    const entry=await readJSON(await fetch('/task/'+id),'无法读取历史任务');
    if(revision!==historyRevision)return;
    if(entry?.id!==id||typeof entry.answer!=='string'||!entry.result)throw Error('历史任务格式不受支持');
    draw(entry);get('status').textContent='';
  }catch(err){
    if(revision!==historyRevision)return;
    get('result').replaceChildren();get('status').textContent='读取历史任务失败：'+err.message;
  }
};
get('form').onsubmit=async e=>{
  e.preventDefault();++historyRevision;get('history').value='';get('history').disabled=true;get('submit').disabled=true;get('status').textContent='分析中…';get('result').replaceChildren();
  try{
    const demo=get('mode').value==='demo',files=[];
    if(!demo){
      const selected=[...get('files').files];
      if(selected.reduce((n,f)=>n+f.size,0)>17*1024*1024)throw Error('文件超过 17 MiB，请使用命令行');
      for(const f of selected){
        const data=new Uint8Array(await f.arrayBuffer());let bin='';
        for(let i=0;i<data.length;i+=8192)bin+=String.fromCharCode(...data.subarray(i,i+8192));
        files.push({name:f.name,content:btoa(bin)});
      }
    }
    const response=await fetch('/run',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({demo,files,question:get('question').value,budget:Number(get('budget').value)})});
    const result=await readJSON(response,'分析请求失败');
    draw(result);get('status').textContent='';
    try{await refresh()}catch(err){get('status').textContent='分析已完成，但历史列表更新失败：'+err.message}
  }catch(err){get('status').textContent=err.message}finally{get('submit').disabled=false;get('history').disabled=false}
};
refresh().catch(err=>{get('status').textContent='历史列表读取失败：'+err.message});
