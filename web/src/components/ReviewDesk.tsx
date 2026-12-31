"use client";

import { useEffect, useState } from "react";
import { getToken } from "@/lib/api";
import Icon from "./Icon";
import css from "./ReviewDesk.module.css";

type Catalog={bank:{rows:number;balanced:number;opening_unknown:number;date_reversals:number;
  ambiguous_rows:number;ambiguous_groups:number;credits:number;debits:number};
  scenes:{name:string;ids:string[]}[]};
type Step={seq:number;answer:string|null;review:string;action:string;reason:string;withdraw:boolean;
  triad:Record<string,string|null>;origin:string|null;availability:Record<string,string>;cut_us:number;
  received_us:Record<string,number|null>};
const reasons:Record<string,string>={
  verified:"三方证据和独立取得的原始凭据一致。",
  contradiction:"三方与原始凭据相反。即使三方一致，也必须暂停判断。",
  binding:"交易标识或原始授权不匹配，不能仅凭金额关联。",
  dependent:"原始凭据复用了其他来源的机构、通道或订单映射。",
  late:"截止时证据尚未送达，不能使用之后收到的记录。",
  missing:"本轮缺少独立凭据。不能沿用先前的判断。",
  clock:"时钟校准失效或时间范围过宽，本轮证据不可用。",
  proposed:"已收到第一位复核人的提议，等待另一位授权人核对。",
  reviewed:"另一位授权人已核对同一份证据，模拟争议已关闭。",
  invalid_review:"人员、轮次或证据版本不符，拒绝关闭争议。",
  pending_review:"证据恢复一致，先前争议仍需独立复核。",
  revoked:"已撤销上轮批准，重新打开争议。",
  triad_conflict:"交易证据存在冲突，需人工核查。",changed:"证据发生变化，需要重新核实。"
};
const state:Record<string,string>={open:"争议待核",pending:"待第二人批准",closed:"复核已关闭",
  none:"无待办",committed:"完成",aborted:"中止",late:"迟到",missing:"缺失",clock:"时钟异常",stale:"已过期"};
const labels:Record<string,string>={merchant:"商户",processor:"处理方",issuer:"第三方",archive:"独立原始凭据"};
const verdict=(r:Step)=>r.answer?"确认"+state[r.answer]:"暂不判断";
const fmt=(n:number)=>n.toLocaleString("en-US");
async function read<T>(path:string,signal:AbortSignal):Promise<T>{
  const r=await fetch("/demo/v16/"+path,{signal,cache:"no-store",headers:{Authorization:"Bearer "+getToken()}});
  if(!r.ok)throw new Error("本机归档或身份校验失败，已暂停展示。");
  return r.json();
}

export default function ReviewDesk(){
  const [catalog,setCatalog]=useState<Catalog>();
  const [scene,setScene]=useState(1),[index,setIndex]=useState(0);
  const [n,setN]=useState(1),[error,setError]=useState(false);
  const [steps,setSteps]=useState<Step[]>([]);
  const [bank,setBank]=useState(false);
  const group=catalog?.scenes[scene],key=group?.ids[index],s=steps.at(-1);
  const change=(to:number)=>{setSteps([]);setN(to)};
  useEffect(()=>{
    const token=new AbortController();
    read<Catalog>("catalog",token.signal).then(setCatalog).catch(()=>{if(!token.signal.aborted)setError(true)});
    return ()=>token.abort();
  },[]);
  useEffect(()=>{
    if(!key)return;
    const token=new AbortController();
    read<{steps:Step[]}>("view/"+key+"?rounds="+n,token.signal)
      .then(r=>{if(!token.signal.aborted)setSteps(r.steps)})
      .catch(()=>{if(!token.signal.aborted)setError(true)});
    return ()=>token.abort();
  },[key,n]);
  if(error)return <p className={css.error} role="alert">本机归档或身份校验失败，已暂停展示。
    <button onClick={()=>location.reload()}>重新连接</button></p>;
  if(!catalog||!group)return <p role="status">正在核验归档…</p>;
  const b=catalog.bank;
  return <div className={css.scroll}><div className={css.page}>
    <div className={css.head}>
      <div><h1>对账与争议复核</h1><p>查验证据的来源、送达时点与复核经过。</p></div>
      <div className={css.tabs}><button aria-pressed={!bank} onClick={()=>setBank(false)}>模拟复核</button>
        <button aria-pressed={bank} onClick={()=>setBank(true)}>真实账单核对</button></div>
    </div>
    {bank?<section className={css.card}>
      <h2>MoneyData · 公开脱敏银行流水</h2>
      <p>2015 年 7 月至 2022 年 7 月 · 单一银行数据集 · 页面仅显示汇总</p>
      <div className={css.stats}>
        {([["流水总数",b.rows],["相邻余额核对通过",b.balanced],["缺少期初余额",b.opening_unknown],
          ["日期顺序异常",b.date_reversals]] as const).map(([k,v])=><div key={k}>{k}<strong>{fmt(v)}</strong></div>)}
      </div>
      <h3>如何核对</h3><p>保留原始交易编号顺序，以前一笔余额加贷方金额、减借方金额。借方 {fmt(b.debits)} 条，贷方 {fmt(b.credits)} 条。没有按日期重新排序。</p>
      <h3>为什么不能确认单笔支付</h3><p>{b.ambiguous_groups} 组共 {b.ambiguous_rows} 条记录具有相同的原表日期与同方向金额。还缺少同批交易的商户记录、处理方记录和独立人工签核。这里不推断单笔交易终态。</p>
      <p className={css.foot}>Robert Laramee · Mendeley Data · DOI 10.17632/dnxtg6n4rv.1 · CC BY 4.0</p>
    </section>:<>
      <div className={css.selectors}>
        <label>模拟场景<select value={scene} onChange={e=>{setScene(Number(e.target.value));setIndex(0);change(1)}}>
          {catalog.scenes.map((g,i)=><option key={g.name} value={i}>{g.name}</option>)}
        </select></label>
        <label>案例编号<select value={index} onChange={e=>{setIndex(Number(e.target.value));change(1)}}>
          {group.ids.map((k,i)=><option value={i} key={k}>{String(i+1).padStart(2,"0")} · {k.slice(0,10)}</option>)}
        </select></label>
        <span><Icon name="shield" size={16}/>只读回放 · 无交易写入</span>
      </div>
      {!s?<p role="status">正在复算…</p>:<>
        <div className={css.grid}>
          <section className={css.card}>
            <div className={css.line}><h2>本轮结论</h2><span>第 {s.seq} / 4 轮</span></div>
            <div aria-live="polite" data-testid="verdict" className={s.answer?css.pass:css.hold}>
              <strong>{verdict(s)}</strong>{s.withdraw&&<em>已撤回前判</em>}
              <p>{reasons[s.reason]}</p>
              <b>{s.action==="manual"?"转人工复核":s.action==="wait"?"等待读取":"仅供观察"}</b>
            </div>
            <div className={css.line}><h3>复核进度</h3><b>{state[s.review]}</b></div>
            <p>签核由模拟记录提供。工作台不能代为批准、重试或执行支付。</p>
          </section>
          <section className={css.card}>
            <div className={css.line}><h2>本轮证据</h2><span>截止 {s.cut_us/1000} ms</span></div>
            {Object.entries(labels).map(([id,name])=>{
              const time=s.received_us[id],value=id==="archive"?s.origin:s.triad[id];
              return <div key={id} className={css.row}><span>{name}</span>
                <span>{time===null?"—":(time/1000).toFixed(1)+" ms"}</span>
                <b>{s.availability[id]!=="ok"?state[s.availability[id]]:value?state[value]:"待核"}</b></div>})}
            <p>时间从本轮请求发起算起，以采集端实际收到的时间为准。</p>
          </section>
        </div>
        <section className={css.card}><h2>复查记录</h2>
          <ol>{steps.map(r=><li key={r.seq}><span>{r.seq}</span><b>{r.withdraw?"撤回前判":verdict(r)}</b>
            <span>{state[r.review]}</span><p>{reasons[r.reason]}</p></li>)}</ol>
          <div className={css.actions}>
            <button disabled={n===1} onClick={()=>change(1)}>回到首查</button>
            <button disabled={n===4} onClick={()=>change(n+1)}>{n===4?"已到最后一轮":"复查下一轮"} <Icon name="arrow" size={15}/></button>
          </div>
        </section>
      </>}
      <p className={css.foot}>24 个场景使用 20 笔模拟交易反复对照。若原始凭据也被同一错误污染，仍可能误判。</p>
    </>}
  </div></div>;
}
