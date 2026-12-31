"use client";
import { useEffect, useState } from "react";
import { getToken } from "@/lib/api";
import Icon from "./Icon";
import s from "./AuditDesk.module.css";

type Row={ref:string;year:number;initial:string;final:string;result:string;
  company_adjusted:boolean;agency_adjusted:boolean;annotated:boolean};
type Timing={n:number;visible:number;rejected:number;naive_early:number;naive_missed:number;
  operation_us:number;transit_us:number;wait_us:number};
type Archive={reconciliation:{items:Row[];years:Record<string,Record<string,number>>};
  clock:{ptpd:number;excluded:number;pps:number;pps_missing:number;synthetic:Record<string,Timing>};
  reviews:{closed:number;reopened:number;blocked:Record<string,number>}};
const category:Record<string,string>={new_gap:"调整后新增差额",resolved:"原差额已消失",residual:"末次仍有差额",
  incomplete:"末次记录不全",unilateral:"原报不全，末次相符",matched:"两次均相符",arithmetic:"算术异常",adjusted:"调整后仍相符"};
const states:Record<string,string>={unknown:"缺记录",match:"相符",different:"有差额"};
const scenarios:Record<string,string>={early:"提前到达",edge:"恰好截止",wire:"传递迟到",settlement:"结算迟到"};
const fmt=(x:number)=>x.toLocaleString("en-US");
function Stats({rows}:{rows:[string,number][]}){
  return <div className={s.stats}>{rows.map(([k,v])=><div key={k}><span>{k}</span><strong>{fmt(v)}</strong></div>)}</div>
}

export default function AuditDesk(){
  const [data,setData]=useState<Archive>(),[error,setError]=useState(false);
  const [tab,setTab]=useState(0),[year,setYear]=useState("all"),[filter,setFilter]=useState("all"),[page,setPage]=useState(0);
  useEffect(()=>{
    const ac=new AbortController();
    fetch("/demo/v17/evidence",{headers:{Authorization:"Bearer "+getToken()},signal:ac.signal,cache:"no-store"})
      .then(r=>{if(!r.ok)throw Error();return r.json()}).then(x=>{if(!ac.signal.aborted)setData(x)})
      .catch(()=>{if(!ac.signal.aborted)setError(true)});
    return ()=>ac.abort();
  },[]);
  if(error)return <div role="alert" className={s.page}>归档或身份校验失败，已停止展示。<button onClick={()=>location.reload()}>重新连接</button></div>;
  if(!data)return <p role="status">正在核验本机归档…</p>;
  const {reconciliation:r,clock:c,reviews:v}=data;
  const all=r.items.filter(x=>year==="all"||String(x.year)===year);
  const rows=all.filter(x=>filter==="all"||filter===x.result);
  const pages=Math.max(1,Math.ceil(rows.length/7));
  const invalid=Object.values(v.blocked).reduce((a,b)=>a+b,0);
  return <div className={s.scroll}><div className={s.page}>
    <div className={s.head}><h1>多方对账核验</h1><span><Icon name="shield" size={16}/> 只读 · 无交易写入</span></div>
    <div className={s.tabs}>{["年度对账","跨设备时钟","人工复核"].map((name,i)=>
      <button key={name} aria-pressed={tab===i} onClick={()=>setTab(i)}>{name}</button>)}</div>
    {tab===0?<section>
      <div className={s.caption}><div><h2>企业申报与政府收款</h2>
        <p>圭亚那 EITI 公开数据 · 仅展示脱敏后的年度项目差额，不能据此确认单笔支付。</p></div>
        <select aria-label="年度" value={year} onChange={e=>{setYear(e.target.value);setFilter("all");setPage(0)}}>
          <option value="all">全部年度</option><option value="2020">2020 年</option><option value="2021">2021 年</option>
        </select></div>
      <Stats rows={[["有效项目",all.length],["有调账记录",all.filter(x=>x.company_adjusted||x.agency_adjusted).length],
        ["原差额已消失",all.filter(x=>x.result==="resolved").length],["末次仍有差额",all.filter(x=>x.final==="different").length]]}/>
      <div className={s.panel}>
        <div className={s.caption}><h3>项目明细 <small>共 {rows.length} 项</small></h3>
          <select aria-label="核对结果" value={filter} onChange={e=>{setFilter(e.target.value);setPage(0)}}>
            <option value="all">全部结果</option>{Object.entries(category).map(([code,text])=>
              all.some(x=>x.result===code)&&<option key={code} value={code}>{text}</option>)}
          </select></div>
        <div className={s.keys}><span>年度 · 匿名编号</span><span>原报</span><span>调账方</span><span>末次</span><span>核对结果</span></div>
        {rows.slice(page*7,page*7+7).map(x=><div className={s.entry} key={x.ref} data-testid="ledger-row">
          <b>{x.year} · {x.ref.slice(0,8)}</b><span>{states[x.initial]}</span>
          <span>{x.company_adjusted?x.agency_adjusted?"双方":"企业":x.agency_adjusted?"政府":"无调整"}</span>
          <span>{states[x.final]}</span><div><em className={x.final==="match"?s.ok:s.hold}>{category[x.result]}</em></div>
        </div>)}
        <div className={s.nav}><button disabled={page===0} onClick={()=>setPage(page-1)}>上一页</button>
          <span>{page+1} / {pages}</span><button disabled={page+1===pages} onClick={()=>setPage(page+1)}>下一页</button></div>
      </div>
      <p>原报缺项不按零申报处理。末次相符只说明两列金额一致，无法证明已完成审批。</p>
    </section>:tab===1?<section>
      <h2>双设备时钟记录</h2><p>Zenodo · 10.5281/zenodo.14230741。示波器脉冲观测和软件校正值分别统计。</p>
      <Stats rows={[["有效脉冲观测",c.pps],["缺失脉冲观测",c.pps_missing],["软件校正记录",c.ptpd],["排除的日志行",c.excluded]]}/>
      <div className={s.panel}><h3>异步到达回放 · 模拟</h3>
        <p>对 {fmt(c.ptpd)} 个软件校正值逐一设定结算和传递时长。截止时间固定为 100 毫秒。没有使用真实支付链路日志。</p>
        {Object.entries(c.synthetic).map(([id,x])=><div className={s.test} key={id}>
          <div><b>{scenarios[id]}</b><p>处理 {x.operation_us/1000} ms · 传递 {x.transit_us/1000} ms · 等待 {x.wait_us/1000} ms</p></div>
          <span>可用 {fmt(x.visible)} · 拒用 {fmt(x.rejected)}</span></div>)}
      </div>
    </section>:<section>
      <h2>跨班复核 · 签名演练</h2><p>当前没有获授权的真实签核记录。以下结果来自本机临时密钥和模拟人员。</p>
      <Stats rows={[["真实签核",0],["模拟关闭",v.closed],["撤销或重开",v.reopened],["异常拦截",invalid]]}/>
      <div className={s.panel}><h3>复核流程</h3>
        {[["打开争议","发现冲突后暂停判断，记录争议编号和证据版本。"],
          ["交接与签核","核对签名、人员身份和交接记录，同一个人的其他账号不能批准。"],
          ["关闭后复查","新冲突或撤销会撤回前判。此页面没有批准和执行交易的入口。"]].map(([k,t],i)=>
            <div className={s.test} key={k}><div><b>0{i+1} · {k}</b><p>{t}</p></div></div>)}
      </div>
    </section>}
  </div></div>
}
