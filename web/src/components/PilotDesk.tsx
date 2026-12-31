"use client";

import { useEffect, useRef, useState } from "react";
import { getToken } from "@/lib/api";
import Icon, { type IconName } from "./Icon";
import s from "./PilotDesk.module.css";

type Row = [string, number, string, string, boolean];
type Group = {title:string; before:string; after:string; why:string; todo:string};
type Timing = {title:string; operation_us:number; transit_us:number; rejected:number; visible:number; naive_early:number; naive_missed:number};
type Desk = {
  rows:Row[]; groups:Record<string,Group>; focus:Record<string,string>;
  members:Record<string,string[]>; parties:Record<string,string>; limit:string; digest:string;
  samples:number; excluded:number; timings:Timing[];
  review:{closed:number; reopened:number; blocked:number; kinds:number; live:number; common:number};
};
type Filter = {year:string; focus:string; party:string; q:string};
const initial:Filter={year:"all",focus:"all",party:"all",q:""};
const nav:[IconName,string][]=[["grid","诊断工作台"],["clock","时钟验证"],["review","复核演练"],["shield","现场验收"]];
const cards:[string, IconName][]=[["all","layers"],["priority","activity"],["gap","search"],["same","check"]];
const tour:[number,string,string,string][]=[
  [0,"new_gap","定位新增差额","核对这 4 个项目从相符变成有差额的过程。调整方是核对起点，不能据此归责。"],
  [0,"incomplete","留下未知项","2 个项目缺少末次记录。核对建议会保留未知，空白不能视为零。"],
  [1,"all","找出延迟环节","看第 3 条回放。生成只花了 90 ms，传递又花了 11 ms，超过 100 ms 截止时间。"],
  [2,"all","检查人工复核边界","比较模拟闭环和重开数量，再看所有来源同时出错会怎样。"],
  [0,"priority","带走核查清单","点击生成报告，导出这 6 个优先项目。结束后将恢复你演示前的筛选和选中项。"],
];
const pageSize=7;
const headers=()=>({Authorization:"Bearer "+getToken()});
const id=(r:Row)=>"GY-"+r[0];
const api="/demo/v18/";
const number=(n:number)=>n.toLocaleString("en-US");
function tone(key:string){
  return key==="new_gap"||key==="incomplete"?s.red:key==="residual"||key==="missing_gap"?s.orange:s.green;
}
function match(d:Desk,f:Filter){
  const q=f.q.trim().toLowerCase();
  return d.rows.filter(r=>(f.year==="all"||String(r[1])===f.year)&&d.members[f.focus].includes(r[2])&&
    (f.party==="all"||f.party===r[3])&&q!=="gy-"&&r[0].startsWith(q.replace(/^gy-/,"")));
}
function useCopy(){
  const [label,set]=useState("");
  async function copy(value:string){
    try{await navigator.clipboard.writeText(value);set("已复制")}catch{set("请手动复制")}
  }
  useEffect(()=>{if(label){const t=setTimeout(()=>set(""),1900);return ()=>clearTimeout(t)}},[label]);
  return {copy,label};
}

function ExportPanel({d,filter,rows,active,close}:{d:Desk;filter:Filter;rows:Row[];active:Row;close:()=>void}){
  const ref=useRef<HTMLDialogElement>(null);
  const [single,choose]=useState(false),[busy,wait]=useState(false),[message,tell]=useState("");
  const scope=single?{...initial,q:id(active)}:{...filter,q:filter.q.trim()};
  const list=single?[active]:rows;
  useEffect(()=>{const dialog=ref.current!;dialog.showModal();return ()=>dialog.close()},[]);
  async function download(fmt:string){
    wait(true);tell("");
    try{
      const res=await fetch(api+"report?"+new URLSearchParams({...scope,fmt}),{headers:headers(),cache:"no-store"});
      if(!res.ok||Number(res.headers.get("X-Report-Rows"))!==list.length)throw Error();
      const url=URL.createObjectURL(await res.blob());
      const a=document.createElement("a");
      a.href=url;a.download="OpsPilot-V18-"+(single?id(active):scope.focus+"-"+list.length)+"."+fmt;
      document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
      tell("已生成 "+list.length+" 项的 "+fmt.toUpperCase()+" 报告，请查看浏览器下载。");
    }catch{tell("未能导出。请检查登录状态与归档完整性，刷新后重试。")}finally{wait(false)}
  }
  return <dialog aria-label="生成报告" ref={ref} className={s.modal} onCancel={close}>
    <div className={s.line}><h2>生成核查报告</h2><button onClick={close} aria-label="关闭报告">×</button></div>
    <p>包含判断依据、核对建议、脱敏明细和归档摘要。</p>
    <div className={s.choices}>{[false,true].map((v,i)=><button key={i} disabled={busy} aria-pressed={single===v}
      onClick={()=>{choose(v);tell("")}}>{v?"当前项目 · 1":"全部筛选结果 · "+rows.length}</button>)}</div>
    <section className={s.preview}>
      <b>{single?id(active):[filter.year==="all"?"全部年度":filter.year,d.focus[filter.focus],d.parties[filter.party]||"全部调整方",scope.q].filter(Boolean).join(" / ")}</b>
      {Object.keys(d.groups).map(k=>{const n=list.filter(r=>r[2]===k).length;return n?<div className={s.line} key={k}><span>{d.groups[k].title}</span><b>{n}</b></div>:null})}
    </section>
    <div className={s.downloads}>{[["html","HTML","离线浏览、打印或另存为 PDF"],["csv","CSV","表格明细 · UTF-8"],["md","Markdown","复盘文档"]].map(([k,label,hint])=>
      <button disabled={busy} onClick={()=>download(k)} key={k}><Icon name="file"/><b>{label}</b><small>{hint}</small><Icon name="arrow"/></button>)}</div>
    <p role="status">{message||"仅保存至本机，不上传或写回业务系统。"}</p>
  </dialog>
}

function Investigation({d,row}:{d:Desk;row:Row}){
  const {copy,label}=useCopy();
  const [,year,k,party,note]=row,g=d.groups[k];
  return <article className={s.detail} data-testid="detail">
    <div className={s.line}><span className={s.eyebrow}>证据路径　/　{year}</span><span className={tone(k)}>{g.title}</span></div>
    <button className={s.id} onClick={()=>copy(id(row))} title="复制完整代号">{id(row)} <Icon name="copy" size={16}/><small>{label}</small></button>
    <div className={s.track}>{[["原报",g.before],["调整",d.parties[party]],["末次",g.after]].map(([a,b],i)=>
      <div key={a}><small>{a}</small><strong>{b}</strong>{i<2&&<Icon name="arrow" size={16}/>}</div>)}</div>
    <h3>判断依据</h3><p>{g.why}</p>
    <section className={s.advice}><h3><Icon name="search" size={17}/>下一步核对</h3><p>{g.todo}</p></section>
    <div className={s.stamp}><Icon name="database" size={15}/>年度汇总　·　{note?"有注记或分类":"未见注记或分类"}　·　仅供核查</div>
  </article>
}

function Clocks({d}:{d:Desk}){
  const [index,set]=useState(2),a=d.timings[index];
  const ms=(t:Timing)=>(t.operation_us+t.transit_us)/1000;
  return <article className={s.extra}>
    <h2>证据到达时间 <span className={s.orange}>模拟回放</span></h2>
    <p>真实设备的 {number(d.samples)} 条有效偏差测量，另排除 {d.excluded} 条。以下生成和传递时长是设定值，生产交易轨迹为 0。</p>
    <div className={s.legend}><b>生成</b><b>传递</b><span>虚线为 100 ms 截止点</span></div>
    {d.timings.map((t,i)=><button key={t.title} className={s.timing} onClick={()=>set(i)} aria-pressed={index===i}>
      <b>{t.title}</b>
      <div><i style={{width:t.operation_us/1100+"%"}}/><i style={{width:t.transit_us/1100+"%"}}/></div>
      <small>{ms(t)} ms</small><span className={t.rejected?s.red:s.green}>{t.rejected?"拒收":"可见"}</span>
    </button>)}
    <section className={s.advice}><h3>{a.title}　·　{a.operation_us/1000} + {a.transit_us/1000} = {ms(a)} ms</h3>
      <p>{["生成和传递均在截止前完成。","恰好在截止点收到，按含等号的规则采信。","生成时仍在期限内，传递使证据迟到。","生成本身已经超时，无法靠缩短传递挽回。"][index]}</p>
      <p>按接收时点回放，可见 {number(a.visible)} 次，拒收 {number(a.rejected)} 次。直接比较异机时间戳，会提前采信 {number(a.naive_early)} 次、漏看 {number(a.naive_missed)} 次。</p>
    </section></article>
}
function Reviews({d}:{d:Desk}){
  const a=d.review;
  return <article className={s.extra}><h2>凭据与交接 <span className={s.orange}>模拟签核</span></h2>
    <p>重开案例包含在模拟闭环中，两个数字不能相加。真实人工复核 {a.live} 次，不能据此估计人员完成率。</p>
    <div className={s.blocks}>{[["模拟闭环",a.closed,"合法签核链满足模拟条件。"],["撤销后重开",a.reopened,"有效票数不足，重新等待核定。"],
      ["异常被拦截",a.blocked,a.kinds+" 类异常，包括越权、过期和交接缺失。"]].map(([k,v,h])=>
        <section key={k}><b>{k}</b><strong>{v}</strong><p>{h}</p></section>)}</div>
    <section className={s.warning}><h3>已知盲点　·　多方同时沿用错误映射</h3>
      <p>模拟中四路证据同时一致地出错，{a.common} 例错误均未被识别。签名有效无法证明内容真实。应回查独立原件，不能自动放行或重试。</p>
    </section></article>
}
function Field(){
  const {copy,label}=useCopy();
  const cmd='..\\.venv\\Scripts\\python.exe -B -m v17.field "policy.json" "bundle.json" --pin "独立取得的清单SHA256"';
  return <article className={s.extra}><h2>现场验收入口 <span className={s.orange}>尚未验收</span></h2>
    <p>仅在获授权的本机离线核验。工作台不收集材料，不签发通过结论。</p>
    <div className={s.blocks}>{[["多方原件","同批脱敏记录、独立授权引用和来源映射，先核实原件的独立性。"],
      ["跨主机时序","来自不同物理主机的采集、启动、校准、请求和接收时点。"],
      ["真人复核","独立核实签核权限、交接与撤销记录、最新版本和授权期限。"]].map(([k,h],i)=>
      <section key={k}><b>0{i+1}　{k}</b><p>{h}</p></section>)}</div>
    <section className={s.advice}><h3>本机只读校验　·　沿用 V17 协议</h3>
      <p>在 backend 目录运行。替换两个文件路径和从可信渠道独立取得的摘要，字段说明见 backend/v17/README.md。</p>
      <code>{cmd}</code><button onClick={()=>copy(cmd)}><Icon name="copy" size={16}/>{label||"复制命令模板"}</button>
      <p>材料缺失或校验失败时停止判断，交由独立人员复核。不要上传原始客户信息、密钥或口令。</p></section>
  </article>
}
export default function PilotDesk(){
  const [data,set]=useState<Desk>(),[error,fail]=useState(false),[retry,reload]=useState(0);
  useEffect(()=>{
    const ac=new AbortController();
    fetch(api+"workspace",{headers:headers(),signal:ac.signal,cache:"no-store"})
      .then(r=>{if(!r.ok)throw Error();return r.json()}).then(v=>{if(!ac.signal.aborted)set(v)})
      .catch(()=>{if(!ac.signal.aborted)fail(true)});
    return ()=>ac.abort();
  },[retry]);
  if(!data)return <div className={s.loading} role="status">{error?<>无法读取核验归档，已暂停展示。<button onClick={()=>{fail(false);reload(retry+1)}}>重新连接</button></>:"正在核验本地归档…"}</div>;
  return <Workspace d={data}/>;
}

function Workspace({d}:{d:Desk}){
  const [tab,go]=useState(0),[form,update]=useState(initial),[cursor,move]=useState(0);
  const [step,play]=useState(-1),[tourCursor,jump]=useState(0),[report,show]=useState(false);
  const search=useRef<HTMLInputElement>(null),detail=useRef<HTMLDivElement>(null);
  const demo=step>=0,scene=tour[step],view=demo?scene[0]:tab;
  const filter=demo?{...initial,focus:scene[1]}:form;
  const rows=match(d,filter),pos=demo?tourCursor:cursor,active=rows[pos],page=Math.floor(pos/pageSize);
  function change(p:Partial<Filter>){update({...form,...p});move(0)}
  function navigate(n:number){if(n>=0&&n<rows.length)(demo?jump:move)(n)}
  function tourStep(n:number){jump(0);play(n);window.scrollTo(0,0)}
  useEffect(()=>{
    function key(e:KeyboardEvent){
      if(report||e.ctrlKey||e.altKey||e.metaKey||e.isComposing)return;
      if(e.key==="Escape"&&demo){play(-1);return}
      if(view!==0||/INPUT|TEXTAREA|SELECT/.test((e.target as HTMLElement)?.tagName))return;
      if(e.key==="/"&&!demo){e.preventDefault();search.current?.focus()}
      if(e.key==="j"||e.key==="k"){
        e.preventDefault();
        const n=pos+(e.key==="j"?1:-1);
        if(n>=0&&n<rows.length)(demo?jump:move)(n);
      }
    }
    window.addEventListener("keydown",key);
    return ()=>window.removeEventListener("keydown",key);
  },[report,view,pos,rows.length,demo]);
  const yearRows=d.rows.filter(r=>filter.year==="all"||String(r[1])===filter.year);
  const counts=(key:string)=>yearRows.filter(r=>d.members[key].includes(r[2])).length;
  return <div className={s.app}>
    <header className={s.header}><div>
      <div className={s.brand}><Icon name="activity" size={23}/>OpsPilot <small>V18</small></div>
      <nav>{nav.map(([icon,label],i)=><button key={i} disabled={demo} aria-current={view===i?"page":undefined}
        onClick={()=>go(i)}><Icon name={icon} size={17}/>{label}</button>)}</nav>
      <div className={s.safe}><Icon name="shield" size={16}/>本机只读 <i/> CPU</div>
    </div></header>
    <main>
      <div className={s.heading}><div><h1>{["年度对账", "跨主机时钟验证","人工复核演练","现场验收"][view]}</h1>
        <p>{["圭亚那 EITI　/　2020 – 2021　/　公开脱敏汇总","设备测量与异步回放","模拟签名与风险边界","离线材料检查"][view]}</p></div>
        <div className={s.actions}>
          <button onClick={()=>tourStep(demo?-1:0)}><Icon name={demo?"logout":"activity"} size={17}/>{demo?"退出演示":"引导演示"}</button>
          {view===0&&<button className={s.primary} disabled={!active} onClick={()=>show(true)}><Icon name="file" size={17}/>生成报告</button>}
        </div>
      </div>
      {demo&&<section className={s.tour} aria-live="polite"><div><b>演示 {step+1} / {tour.length}　{scene[2]}</b><p>{scene[3]}</p></div>
        <div className={s.actions}><button disabled={!step} onClick={()=>tourStep(step-1)}>上一步</button>
          <button className={s.primary} onClick={()=>tourStep(step===tour.length-1?-1:step+1)}>{step===tour.length-1?"结束演示":"下一步"}</button></div></section>}

      {view===0?<>
        <div className={s.metrics}>{cards.map(([key,icon],i)=><button key={key} aria-pressed={filter.focus===key} disabled={demo}
          onClick={()=>change({focus:key,party:"all",q:""})}>
          <span><Icon name={icon} size={18}/>{d.focus[key]}</span><strong>{counts(key)}</strong>
          <small>{[filter.year==="all"?"两个年度":filter.year+" 年",counts("new_gap")+" 新增 · "+counts("incomplete")+" 缺证","含新增差额",counts("resolved")+" 项差额消失"][i]}</small>
        </button>)}</div>
        <div className={s.tools}>
          <label><Icon name="search" size={17}/><input ref={search} type="search" disabled={demo} maxLength={24} placeholder="查找代号或前缀" aria-label="查找代号" value={filter.q} onChange={e=>change({q:e.target.value})}/><kbd>/</kbd></label>
          <select aria-label="年度" value={filter.year} disabled={demo} onChange={e=>change({year:e.target.value})}>
            <option value="all">全部年度</option><option>2021</option><option>2020</option></select>
          <select aria-label="结果" value={filter.focus} disabled={demo} onChange={e=>change({focus:e.target.value})}>
            {Object.entries(d.focus).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
          <select aria-label="调整方" value={filter.party} disabled={demo} onChange={e=>change({party:e.target.value})}>
            <option value="all">全部调整方</option>{Object.entries(d.parties).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select>
          <button onClick={()=>change(initial)} disabled={demo}><Icon name="refresh" size={15}/>重置</button>
        </div>
        {active?<div className={s.panes}>
          <article className={s.queue}>
            <div className={s.line}><h2>项目清单 <small data-testid="count">{rows.length} 项</small></h2><small>优先核查在前</small></div>
            <div className={s.columns}><span>代号 / 年度</span><span>调整方</span><span>核对结果</span></div>
            {rows.slice(page*pageSize,(page+1)*pageSize).map((r,i)=>
              <button className={s.row} key={r[0]} data-testid="row" aria-pressed={r===active} title={id(r)}
                onClick={()=>{navigate(page*pageSize+i);if(window.innerWidth<=920)detail.current?.scrollIntoView({block:"start"})}}>
                <span><code>{id(r).slice(0,11)}</code><small>{r[1]}</small></span>
                <span>{d.parties[r[3]]}</span>
                <span><b className={tone(r[2])}>{d.groups[r[2]].title}</b></span>
              </button>)}
            <div className={s.pager}>
              <small>{page*pageSize+1} – {Math.min(rows.length,(page+1)*pageSize)} / {rows.length}</small>
              <button disabled={page===0} onClick={()=>navigate((page-1)*pageSize)}>上一页</button>
              <button disabled={(page+1)*pageSize>=rows.length} onClick={()=>navigate((page+1)*pageSize)}>下一页</button>
            </div>
          </article>
          <div className={s.right} ref={detail}>
            <Investigation key={active[0]} d={d} row={active}/>
            <div className={s.pager}><small aria-live="polite">第 {pos+1} / {rows.length} 项</small>
              <button disabled={!pos} onClick={()=>navigate(pos-1)}>上一项 <kbd>K</kbd></button>
              <button disabled={pos+1>=rows.length} onClick={()=>navigate(pos+1)}>下一项 <kbd>J</kbd></button></div>
          </div>
        </div>:<article className={s.empty}><Icon name="search" size={32}/><h2>没有匹配项目</h2><p>检查年度、核对结果与调整方，或输入 GY- 开头的代号。</p>
          <button onClick={()=>change(initial)}>清除全部条件</button></article>}
        <footer><Icon name="shield" size={15}/>{d.limit}</footer>
        {report&&active&&<ExportPanel d={d} filter={filter} rows={rows} active={active} close={()=>show(false)}/>}
      </>:view===1?<Clocks d={d}/>:view===2?<Reviews d={d}/>:<Field/>}
    </main>
  </div>
}
