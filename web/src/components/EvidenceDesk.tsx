"use client";

import { useEffect, useState } from "react";
import { getToken } from "@/lib/api";
import Icon from "./Icon";
import css from "./EvidenceDesk.module.css";

type Scene = {group:string;title:string;ids:string[]};
type Step = {
  slot:number;seen:number;reason:string;
  sources?:{merchant:string|null;processor:string|null;issuer:string|null};
  locked?:boolean;
  answer:{registered:number;finished:number;minimum:number;total:number|null;retry:boolean|null;
    payment:"committed"|"aborted"|null;review:boolean;withdraw:boolean};
  evidence:{local:string[];incoming:number;stale:number;posting:string};
};
type Report = {source:"upload"|"sample";total_rounds:number;steps:Step[]};
const reasons:Record<string,string> = {
  agreed:"本轮商户、处理方与独立对账单一致，交易身份和金额核验通过。",
  merchant_invalid:"商户流水相互矛盾或状态变化无效，请核实原始记录。",
  merchant_missing:"尚未取得商户终态流水，不能根据另两方的结论推断。",
  processor_missing:"尚未取得本轮处理方的核验结果。",
  processor_invalid:"处理方回执或查账记录未能通过本轮核验。",
  issuer_missing:"尚未取得本轮独立对账单，请等待只读复查。",
  issuer_stale:"对账单来自其他查询，不能作为本轮证据。",
  issuer_split:"同一查询返回了不一致的对账单。",
  issuer_identity:"对账单和交易的身份或金额不匹配。",
  issuer_balance:"对账单的借贷记录与金额或状态不符。",
  issuer_changed:"对账单与先前查到的记录不一致。",
  source_conflict:"证据相互矛盾。即使两方一致，也不能推定哪一方出错。",
  dispute_hold:"此前存在冲突，即使本轮一致，仍需人工解除争议。",
  uploaded:"导入的文件不能证明独立来源，请人工核实原始凭据。",
  manual_hold:"处理方数据可信度存疑。已暂停终态判定，请从其他独立来源人工对账。",
  local_pair:"服务日志和本地流水都显示完成，仍缺少独立的结算证明。",
  local_only:"仅有一条本地终态流水，尚未取得处理方回执。",
  missing_link:"服务记录缺少可核实的外部订单编号，无法关联回执。",
  pending:"本轮尚无可核实的终态回执，请稍后只读复查。",
  missing_query:"本轮缺少查询编号，无法判断回执是否有效。",
  old_only:"收到的回执均属于其他查询，不能沿用上一轮结论。",
  reused_query:"查询编号已使用过，本轮可能是重放。",
  receipt_conflict:"同一次查询返回了彼此矛盾的回执。",
  posting_conflict:"本轮回执与处理方落盘记录不一致。",
  binding:"订单、尝试标识、金额或币种不一致，无法确认交易身份。",
  invalid_final:"回执的序号或终态不符合要求。",
  changed_final:"与先前核实的终态矛盾，请人工对账。",
  no_posting:"未取得与本轮查询对应的独立查账记录。",
  invalid_evidence:"流水身份或状态变化不符合要求。",
  verified:"本轮回执与处理方记录一致，交易身份和金额已核实。",
  verified_override:"本地流水与处理方记录不符。已按本轮回执和独立查账结果重新确认。"
};
const labels:Record<string,string> = {aborted:"中止",committed:"完成",pending:"待结算",accepted:"已受理",
  invalid:"不可用",unavailable:"未取得",recorded:"已有记录"};
const verdict=(s:Step)=>s.answer.payment?"确认"+labels[s.answer.payment]:"暂不判断";
const message=(e:unknown)=>e instanceof Error?e.message:"请求失败，请重试。";

async function request<T>(path:string, signal?:AbortSignal, payload?:unknown):Promise<T>{
  const res=await fetch("/demo/"+path,{
    signal,method:payload?"POST":"GET",cache:"no-store",
    headers:{"Content-Type":"application/json",Authorization:"Bearer "+getToken()},
    body:payload?JSON.stringify(payload):undefined
  });
  if(!res.ok){
    const detail=await res.json().catch(()=>null);
    throw new Error(typeof detail?.detail==="string"?detail.detail:"请检查登录状态和证据格式后重试。");
  }
  return res.json();
}

export default function EvidenceDesk({edition="v14"}:{edition?:"v14"|"v15"}){
  const v15=edition==="v15";
  const [issuerOffline,setIssuerOffline]=useState(false);
  const [list,setList]=useState<Scene[]>([]);
  const [index,setIndex]=useState(0), [sample,setSample]=useState(0);
  const [round,setRound]=useState(1), [offline,setOffline]=useState(false);
  const [distrust,setDistrust]=useState(false);
  const [report,setReport]=useState<Report>(), [error,setError]=useState("");
  const [revision,setRevision]=useState(0);
  const [upload,setUpload]=useState<{name:string;text:string}>();
  const [fileError,setFileError]=useState("");
  const scene=list[index], id=scene?.ids[sample];
  const count=list.reduce((n,g)=>n+g.ids.length,0);
  const groups=Array.from(new Set(list.map(g=>g.group)));
  const current=report?.steps[report.steps.length-1];
  const chosen=report?.steps.length||round;
  const restart=()=>{setReport(undefined);setRound(1);setError("");setFileError("")};
  function choose(i:number){restart();setIndex(i);setSample(0);setUpload(undefined)}
  useEffect(()=>{
    const c=new AbortController();
    request<Scene[]>(edition+"/cases",c.signal).then(setList).catch(e=>{if(!c.signal.aborted)setError(message(e))});
    return ()=>c.abort();
  },[edition,revision]);
  useEffect(()=>{
    if(!id&&!upload)return;
    const c=new AbortController();
    setReport(undefined);setError("");
    const inputs=upload?{document:upload.text}:{case_id:id};
    request<Report>(edition+"/diagnose",c.signal,{...inputs,rounds:round,offline,distrust_processor:distrust,
      ...(v15?{issuer_offline:issuerOffline}:{})})
      .then(x=>{if(!c.signal.aborted)setReport(x)})
      .catch(e=>{if(!c.signal.aborted)setError(message(e))});
    return ()=>c.abort();
  },[edition,id,round,upload,offline,distrust,issuerOffline,revision]);
  async function download(){
    try{
      const x=await request(edition+"/example/"+id);
      const href=URL.createObjectURL(new Blob([JSON.stringify(x,null,2)],{type:"application/json"}));
      const a=document.createElement("a");a.href=href;a.download="opspilot-"+id+".json";a.click();
      setTimeout(()=>URL.revokeObjectURL(href),1000);
    }catch(e){setFileError(message(e))}
  }
  async function read(file:File){
    if(file.size>65536){setFileError("文件超过 64 KB，请使用脱敏的小型 JSON。");return}
    try{
      const text=await file.text();
      JSON.parse(text);
      restart();setUpload({name:file.name,text});
    }catch{setFileError("无法读取 JSON 文件。请参考脱敏样例。")}
  }
  return <div className={css.scroller}>
    <div className={css.wrap}>
      <div className={css.top}>
        {v15?<div><h1>三方交易核验</h1><p>本机模拟 · 按每轮实际可见的证据核对，三方一致才可确认。</p></div>:
          <div><h1>交易证据核验</h1><p>按轮核对服务记录、处理方回执与入账记录。仅供本机演练。</p></div>}
        <span className={css.safe}><Icon name="shield" size={16}/>只读 · 禁止自动重试</span>
      </div>
      {scene&&<section className={css.filters} aria-label="选择脱敏案例">
        <label>故障类别<select value={scene.group} onChange={e=>choose(list.findIndex(s=>s.group===e.target.value))}>
          {groups.map(g=><option key={g}>{g}</option>)}</select></label>
        <label>证据场景<select value={index} onChange={e=>choose(Number(e.target.value))}>
          {list.map((s,i)=>s.group===scene.group&&<option key={s.title} value={i}>{s.title}</option>)}</select></label>
        <label>案例编号<select value={sample} onChange={e=>{restart();setSample(Number(e.target.value));setUpload(undefined)}}>
          {scene.ids.map((v,i)=><option key={v} value={i}>{String(i+1).padStart(2,"0")} · {v.slice(0,10)}</option>)}</select></label>
      </section>}
      <div className={css.tools}>
        <span>{upload?"导入记录 · "+upload.name:"本机盲测样例 · "+count+" 例"}</span>
        {upload?<button onClick={()=>{restart();setUpload(undefined);setOffline(false)}}>返回样例</button>:
          <button disabled={!id} onClick={download}><Icon name="file" size={15}/>导出脱敏样例</button>}
        <label className={css.file}><Icon name="upload" size={15}/>导入证据<input type="file" accept=".json,application/json" onChange={e=>{
          const f=e.currentTarget.files?.[0];e.currentTarget.value="";if(f)void read(f);
        }}/></label>
      </div>
      {upload&&<p className={css.hint}>导入文件只能核对尝试和回执，文件内的查账结果不作为独立证明。请勿使用真实交易数据。</p>}
      {fileError&&<p role="alert" className={css.hint}>{fileError}</p>}
      {error?<p role="alert" className={css.hint}>{error} <button onClick={()=>{setError("");setRevision(x=>x+1)}}>重新连接</button></p>:
      !current||!report?<p role="status">正在核对本轮证据…</p>:<>
      <div className={css.columns}>
        <section className={css.card}>
          <div className={css.heading}><b>本轮结论</b><small>第 {chosen} / {report.total_rounds} 轮</small></div>
          <div className={current.answer.payment?css.pass:css.hold} aria-live="polite" data-testid="verdict">
            <div><Icon name={current.answer.payment?"check":"shield"} size={21}/><strong>{verdict(current)}</strong>
            {current.answer.withdraw&&<em>已撤回前判</em>}</div>
            <p>{reasons[current.reason]||"证据不足，需人工核对。"}</p>
            <b>{current.answer.review?"转人工核对":current.answer.payment==="committed"?"请勿重复提交":current.answer.payment==="aborted"?"尊重中止结果":"等待只读复查"}</b>
          </div>
          <div className={css.stats}>
            {[["可见登记",current.answer.registered],["到达下界",current.answer.minimum],
              ["配对回执",current.answer.finished],["确切次数",current.answer.total??"未知"]].map(([k,v])=>
              <div key={k}><small>{k}</small><strong>{v}</strong></div>)}
          </div>
          <p className={css.note}>{current.answer.retry===null?"无法确认是否重试":current.answer.retry?"已证实重试":"已证实单次"}。到达次数不等于扣款次数。</p>
        </section>
        <section className={css.card}>
          <div className={css.heading}><b>证据来源</b><Icon name="layers" size={17}/></div>
          <dl className={css.sources}>
            {current.sources?<>{([
              ["商户流水",current.sources.merchant],
              ["处理方 · 回执与账库",current.sources.processor],
              ["第三方 · 独立对账单",current.sources.issuer]
            ] as const).map(([name,value])=><div key={name}><dt>{name}</dt>
              <dd className={value?css.known:css.unknown}>{value?labels[value]:"未核实"}</dd></div>)}</>:<>
            <div><dt>本地流水</dt><dd>{current.evidence.local.map(x=>labels[x]).join(" / ")||"未取得"}</dd></div>
            <div><dt>收到回执</dt><dd>{current.evidence.incoming} 条</dd></div>
            <div><dt>非本轮回执</dt><dd>{current.evidence.stale} 条</dd></div>
            <div><dt>处理方查账</dt><dd>{labels[current.evidence.posting]}</dd></div></>}
          </dl>
          {v15&&<label className={css.switch}><input type="checkbox" disabled={!!upload} checked={issuerOffline||!!upload}
            onChange={e=>{setReport(undefined);setIssuerOffline(e.target.checked)}}/>模拟第三方缺失</label>}
          <label className={css.switch}><input type="checkbox" disabled={!!upload||distrust} checked={offline||!!upload}
            onChange={e=>{setReport(undefined);setOffline(e.target.checked)}}/>模拟查账不可用</label>
          <label className={css.switch}><input type="checkbox" checked={distrust}
            onChange={e=>{setReport(undefined);setDistrust(e.target.checked)}}/>处理方存疑，转人工</label>
          <p className={css.note}>{v15?"模拟选项会重算已查看的各轮。三方同时报出相同错误时仍会误判。":"回执和账库来自同一处理方，两者同时出错时仍可能误判。"}</p>
        </section>
      </div>
      <section className={css.card}>
        <div className={css.heading}><b>复查记录</b><small>{upload?"导入时点":"采集时点"} · 毫秒</small></div>
        <ol className={css.steps}>{report.steps.map((s,i)=><li key={i}>
          <span>{i+1}</span><time>{v15?<>{s.seen.toFixed(2)}<small>计划 {s.slot}</small></>:Math.round(s.seen)+" ms"}</time>
          <b>{s.answer.withdraw?"撤回前判":verdict(s)}</b><p>{reasons[s.reason]}</p>
        </li>)}</ol>
        <div className={css.actions}>
          <button disabled={chosen===1} onClick={restart}>回到首查</button>
          <button className={css.primary} disabled={chosen>=report.total_rounds} onClick={()=>{setReport(undefined);setRound(chosen+1)}}>
            {chosen>=report.total_rounds?"已到最后一轮":"复查下一轮"}<Icon name="arrow" size={15}/></button>
        </div>
      </section>
      </>}
    </div>
  </div>;
}
