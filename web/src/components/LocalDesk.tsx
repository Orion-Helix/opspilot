"use client";

import { useEffect, useRef, useState } from "react";
import {
  clearToken, deleteSession, forgetMemory, getToken, listSessions, login,
  myMemories, rememberForMe, sessionHistory, setToken, submitFeedback, submitImplicitFeedback,
  type ChatResult, type SessionSummary, type User, type UserMemoryItem,
} from "@/lib/api";
import AdminDashboard from "./AdminDashboard";
import EvidenceDesk from "./EvidenceDesk";
import ReviewDesk from "./ReviewDesk";
import AuditDesk from "./AuditDesk";
import PilotDesk from "./PilotDesk";
import Icon, { type IconName } from "./Icon";
import s from "./LocalDesk.module.css";

type Info = { model:string|null; mode?:string; available:boolean; domains:number; documents:number; cpu:boolean; full?:boolean; services?:{mongo:boolean; redis:boolean;pi:boolean;gpu:boolean;models:{name:string;size_vram:number}[];pi_calls?:Record<string,number>} };
type Book = { title:string; domain:string; version:string; text:string };
type Trace = ChatResult & {
  trace_id:string; timings:Record<string, number>; generation:string; fallback_reason:string;
  domains:string[]; skills:string[]; hooks:string[]; queries:string[]; candidates:number;
  runtime?:Record<string,{engine:string;candidates?:{doc_title:string;bm25_rank:number;vector_rank:number;rrf_rank:number;final_rank:number}[]}>;
  requires_review?:boolean; memory?:Record<string,number|boolean>; historical_warning?:string; evidence_gap?:string;
};
type Msg = { role:"user"|"assistant"; content:string; meta?:Trace; query?:string; rated?:"up"|"down" };
type Example = { query:string; answer:string; generation:string; seconds:number; documents:string[]; citations_valid:boolean };
type Panel = "library"|"memory"|"roles"|"samples"|"book"|"delete"|"services"|null;
const names:Record<string,string> = {
  service_k8s:"Kubernetes",service_db:"数据库",service_network:"网络与网关",service_release:"发布变更",
  service_app:"应用服务",service_storage:"存储",service_security:"安全与权限",
};
const intents:Record<string,string>={incident_triage:"故障分诊",change_window_query:"变更窗口",runbook_lookup:"手册查询",postmortem_lookup:"复盘检索"};
const cards:[IconName,string,string,string][]=[
  ["layers","容器内存溢出","Kubernetes","Pod 被 OOMKilled 后首先应该核对哪些证据？"],
  ["activity","网关返回 502","Network","HTTP 502 如何区分网关层和 upstream 应用层问题？"],
  ["database","数据库连接耗尽","MySQL","MySQL Too many connections 时要同时对比哪些连接指标？"],
  ["clock","生产变更审批","Release","普通生产变更默认在哪个时间窗口执行？"],
];
const roles = [
  ["engineer","engineer123","值班工程师","故障分诊、证据与会话记录"],
  ["k8s_owner","admin123","Kubernetes 负责人","查看本服务域的知识资产和审核任务"],
  ["admin","admin123","全局管理员","查看全部服务域、策略与反馈"],
];
const steps = [["route","服务路由"],["intent","意图识别"],["rewrite","查询改写"],["retrieve","混合检索"],["answer","生成回答"],["verify","引用校验"]];
const duration = (ms:number) => ms >= 1000 ? (ms/1000).toFixed(1)+" s" : ms < 1 ? "<1 ms" : Math.round(ms)+" ms";
const err = (e:unknown) => e instanceof Error ? e.message : String(e);

function excerpt(snippet:string){
  const sections=snippet.split("\n").map(line=>line.trim()).filter(Boolean);
  const start=sections.findIndex(line=>/^(diagnosis|checks|procedure|steps|investigation)$/i.test(line));
  const lines=start>=0?sections.slice(start+1):sections.slice(1).filter(line=>!line.startsWith("**"));
  const text=lines.slice(0,2).join("\n").replace(/\*\*|\x60/g,"");
  return text.length>520?text.slice(0,520)+"…":text;
}

function Mark(){
  return <svg width="34" height="34" viewBox="0 0 40 40" fill="none" aria-hidden="true">
    <path d="M3 19 19.5 4 36 19l-6 5.5-10.5-9.6L9 24.5Z" fill="#60e7bf"/>
    <path d="M3 27.8 19.5 13l6 5.4L9 33.4Z" fill="#bdfceb"/>
    <path d="M14 28.4 30.6 13.5 36.5 19 20 34Z" fill="#16c59b"/>
  </svg>
}
function Signal(){
  return <svg className={s.signal} viewBox="0 0 340 100" fill="none" aria-hidden="true">
    <defs><pattern id="dots" height="12" width="12" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1" fill="#b7d3ce"/></pattern>
      <linearGradient id="green"><stop stopColor="#0dae8d" stopOpacity="0"/><stop offset=".5" stopColor="#0baf89"/><stop offset="1" stopColor="#0baf89" stopOpacity=".3"/></linearGradient></defs>
    <rect x="0" width="340" height="98" fill="url(#dots)" opacity=".6"/>
    {Array.from({length:12},(_,i)=><path key={i} d={'M0 '+(65+i*1.7)+' Q45 '+(62-i)+' 77 '+(53+2*i)+' T145 '+(42+i*3)+' C181 '+(4+i*4)+' 190 '+(100-i*2)+' 224 '+(44+i*2)+' S265 '+(-22+8*i)+' 299 '+(45+i*2)+' Q320 '+(80-3*i)+' 340 '+(46+i*2)} stroke="url(#green)" strokeWidth={i===0?2:1} opacity={1-i*.06}/>)}
    <circle cx="224" cy="44" r="9" fill="#11b58a" opacity=".14"/><circle cx="224" cy="44" r="4" fill="#009874" stroke="white" strokeWidth="1.6"/>
  </svg>
}

async function local<T,>(url:string):Promise<T>{
  const r=await fetch("/demo/"+url,{cache:"no-store",headers:{Authorization:"Bearer "+getToken()}});
  if(!r.ok) throw Error("未能读取本地数据，请确认后端已启动");
  return r.json();
}

function Timeline({trace,busy}:{trace?:Trace;busy:boolean}){
  if(!trace?.timings)return null;
  const t=trace.timings;
  const details:Record<string,string> = {
    route:trace.route?.matched_by==="context"?"沿用会话上下文":trace.route?.reasons?.join(" · ")||"未匹配服务域",
    intent:intents[trace.intent_type]||trace.intent_type,
    rewrite:trace.queries.slice(1).join("  /  ")||"沿用原始问题",
    retrieve:trace.evidence_gap&&trace.runtime?.retrieve?.engine==="skipped"?"需要实时数据，已跳过手册检索":trace.candidates+" 个候选片段 → "+trace.retrieved_count+" 份手册",
    answer:busy?"正在核对依据":trace.generation==="extract"?"展示原文":trace.generation==="abstain"?"证据不足":trace.generation,
    verify:busy?"等待回答":trace.verification.passed?"编号、版本和生效状态通过":trace.verification.issues.join("；"),
  };
  return <section className={s.trace}>
    <h3><Icon name="activity"/>执行轨迹 <small>{busy?"进行中":duration(Object.values(t).reduce((a,b)=>a+b,0))}</small></h3>
    {steps.map(([key,label])=><div className={s.stage} key={key}>
      <i className={t[key]===undefined?s.wait:key==="verify"&&!trace.verification?.passed?s.warn:""} />
      <div><b>{label}</b><span>{t[key]===undefined?"—":duration(t[key])}</span></div>
      {key==="rewrite"&&trace.queries.length>1?<details><summary>{trace.queries.length} 条查询 · 展开</summary><p>{trace.queries.join(" / ")}</p></details>:<p>{details[key]}</p>}
    </div>)}
    {trace.runtime?.retrieve&&<details className={s.ranks}><summary>检索排名 · {({pi:"pi 重排",single:"单一候选",skipped:"未检索"} as Record<string,string>)[trace.runtime.retrieve.engine]||"RRF"}</summary>
      <small>BM25 / 向量 → 融合 → 最终排名</small>
      {trace.runtime.retrieve.candidates?.map((x,i)=><p key={i}>{x.doc_title}<br/>{x.bm25_rank??"–"} / {x.vector_rank??"–"} → {x.rrf_rank} → {x.final_rank}</p>)}</details>}
    {trace.memory&&<details className={s.ranks}><summary>记忆与原文回查</summary><p>上文 {trace.memory.working} 条 · 摘要{trace.memory.episodic?"已读":"暂无"}<br/>偏好 {trace.memory.user} · 组织 {trace.memory.organization} · 程序 {trace.memory.procedural}<br/>回查原文 {trace.memory.source_chunks} 个片段</p></details>}
    {trace.runtime?.verify?.engine==="pi"&&!trace.historical_warning&&<p className={s.ranks}>pi-agent 已复核回答与原文的冲突</p>}
    {[...trace.skills,...trace.hooks].map(x=><code key={x}>{x}</code>)}
    {trace.trace_id&&<footer title={trace.trace_id}>Trace · {trace.trace_id.slice(6,18)}</footer>}
  </section>
}

export default function LocalDesk(){
  type Status=Info & {version?:string;trial_readonly?:boolean};
  const [user,setUser]=useState<User>(),[info,setInfo]=useState<Status>();
  const [evidenceOpen,setEvidenceOpen]=useState(false);
  const v14=info?.version==="14.0",v15=info?.version==="15.0";
  const [messages,setMessages]=useState<Msg[]>([]),[sessions,setSessions]=useState<SessionSummary[]>([]);
  const [text,setText]=useState(""),[sid,setSid]=useState(""),[busy,setBusy]=useState(false);
  const [preview,setPreview]=useState<Trace>(),[current,setCurrent]=useState<Trace>();
  const [panel,setPanel]=useState<Panel>(null),[mobile,setMobile]=useState(false),[error,setError]=useState("");
  const [books,setBooks]=useState<Book[]>([]),[book,setBook]=useState<Book>(),[search,setSearch]=useState("");
  const [samples,setSamples]=useState<Example[]>([]),[memory,setMemory]=useState<UserMemoryItem[]>([]);
  const [pref,setPref]=useState("简洁、分点回答"),[target,setTarget]=useState(""),[notice,setNotice]=useState("");
  const [elapsed,setElapsed]=useState(0);
  const scroll=useRef<HTMLDivElement>(null),input=useRef<HTMLTextAreaElement>(null);
  const trace=busy?preview:current;
  const empty=!messages.length;
  const refresh=()=>listSessions().then(setSessions).catch(e=>setError(err(e)));
  const ping=()=>local<Status>("status").then(setInfo).catch(()=>setInfo(v=>v?.trial_readonly?v:undefined));
  const notify=(x:string)=>{setNotice(x);setTimeout(()=>setNotice(""),2400)};
  function reset(){
    setEvidenceOpen(false);
    setMessages([]);setSid("");setCurrent(undefined);setPreview(undefined);setText("");setMobile(false);setError("");
    requestAnimationFrame(()=>input.current?.focus());
  }
  async function enter(i:number){
    try{
      clearToken();
      const r=await login(roles[i][0],roles[i][1]);setToken(r.token);
      const status=await local<Status>("status");
      setInfo(status);setUser(r.user);
      setPanel(null);reset();if(i===0&&!status.trial_readonly)refresh();
    }catch(e){setError(err(e))}
  }
  useEffect(()=>{void enter(0);const id=setInterval(ping,25000);return ()=>clearInterval(id)},[]);
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{if(e.key==="Escape"){setPanel(null);setMobile(false)}};
    window.addEventListener("keydown",key);return ()=>window.removeEventListener("keydown",key)
  },[]);
  useEffect(()=>{if(!busy)return;const t=Date.now();const id=setInterval(()=>setElapsed(Math.floor((Date.now()-t)/1000)),500);return ()=>clearInterval(id)},[busy]);
  useEffect(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight},[messages.length,preview]);
  async function openPanel(p:Panel){
    setPanel(p);setMobile(false);setSearch("");
    try{
      if(p==="library")setBooks(await local<Book[]>("library"));
      if(p==="memory")setMemory(await myMemories());
      if(p==="samples")setSamples((await local<{samples:Example[]}>("samples")).samples);
    }catch(e){notify(err(e))}
  }
  async function load(id:string){
    setEvidenceOpen(false);
    try{
      const h:Msg[]=(await sessionHistory(id)).map(row=>{
        const meta=(row as Msg).meta;
        if(!meta?.timings)return row;
        const vote=sessionStorage.getItem("vote."+meta.trace_id);
        return {...row,meta:{...meta,citations:row.citations??[],answer:row.content},rated:vote==="up"||vote==="down"?vote:undefined};
      });
      setMessages(h);setCurrent([...h].reverse().find(m=>m.meta)?.meta);setSid(id);setText("");setMobile(false);setError("");
      requestAnimationFrame(()=>{if(scroll.current)scroll.current.scrollTop=scroll.current.scrollHeight});
    }catch(e){setError(err(e))}
  }
  async function send(q:string){
    const query=q.trim();if(busy||!query)return;
    setBusy(true);setElapsed(0);setPreview(undefined);setCurrent(undefined);setError("");setText("");
    setMessages(m=>[...m,{role:"user",content:query}]);
    try{
      const res=await fetch("/demo/diagnose",{method:"POST",headers:{"Content-Type":"application/json",Authorization:"Bearer "+getToken()},
        body:JSON.stringify({query,session_id:sid||null})});
      if(!res.ok||!res.body)throw Error(res.status===401?"登录已过期，请刷新页面。":"请求失败，请检查服务后重试。");
      const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf="",done=false;
      while(!done){
        const part=await reader.read();if(part.done)break;
        buf+=part.value;const lines=buf.split("\n");buf=lines.pop()||"";
        for(const line of lines){
          if(!line.trim())continue;
          const event=JSON.parse(line);
          if(event.error)throw Error(event.error);
          if(event.retrieval)setPreview(event.retrieval);
          if(event.result){
            const r:Trace=event.result;setSid(r.session_id);setCurrent(r);
            setMessages(m=>[...m,{role:"assistant",content:r.answer,query,meta:r}]);done=true;refresh();
          }
        }
      }
      if(!done)throw Error("连接中断，请重新提交。");
    }catch(e){setError(err(e));setText(query);setMessages(m=>m.slice(0,-1))}
    finally{setBusy(false);setPreview(undefined);ping()}
  }
  async function rate(m:Msg,i:number,signal:"up"|"down"){
    try{
      await submitFeedback({session_id:sid,query:m.query!,answer:m.content,signal});
      if(m.meta)sessionStorage.setItem("vote."+m.meta.trace_id, signal);
      setMessages(ms=>ms.map((x,j)=>j===i?{...x,rated:signal}:x));notify("反馈已记录");
    }catch(e){notify(err(e))}
  }
  function source(t:Trace,num:number){
    const c=t.citations[num-1];if(!c)return;
    setBook({title:c.doc_title,domain:c.service_domain_id,version:c.section_path[0],text:c.snippet});setPanel("book");
  }
  function evidence(t:Trace){
    return <div className={s.refs}>{t.citations.map((c,i)=><button key={i} onClick={()=>source(t,i+1)}>
      <Icon name="file" size={15}/><span>{i+1}. {c.doc_title}</span><small>v{c.section_path[0]}</small><Icon name="arrow" size={13}/>
    </button>)}</div>
  }
  if(!user)return <div className={s.loading}>{error||"正在连接 OpsPilot…"}{error&&<button onClick={()=>enter(0)}>重新连接</button>}</div>;
  if(info?.version==="18.0" && info.trial_readonly)return <PilotDesk/>;
  if(info?.trial_readonly)return <div className={s.app}><main className={s.main}>
    <header className={s.header}><b>OpsPilot · 只读试运行</b><span className={s.local}>V{info.version?.split(".")[0]} · CPU</span></header>
    {info.version==="17.0"?<AuditDesk/>:info.version==="16.0"?<ReviewDesk/>:<EvidenceDesk edition="v15"/>}
  </main></div>;
  if(user.role==="admin")return <AdminDashboard user={user} full={info?.full} onLogout={()=>enter(0)}/>;
  const composer=<div className={s.composer}>
    <textarea ref={input} value={text} onChange={e=>setText(e.target.value)} rows={empty?3:2} maxLength={1600}
      placeholder={empty?"描述故障现象，或粘贴已脱敏的告警信息…":"继续追问，或补充新的排查线索…"}
      onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send(text)}}}/>
    <div><span><Icon name="layers" size={16}/>自动路由</span><small>Shift + Enter 换行</small>
      <button className={s.submit} onClick={()=>send(text)} disabled={busy||!text.trim()}>{busy?"诊断中":empty?"开始分诊":"发送"}<Icon name="send" size={16}/></button>
    </div>
  </div>;
  return <div className={s.app}>
    {mobile&&<button className={s.scrim} aria-label="收起菜单" onClick={()=>setMobile(false)}/>}
    <aside className={s.sidebar+" "+(mobile?s.mobile:"")}>
      <div className={s.brand}><Mark/>OpsPilot</div>
      <button className={s.new} onClick={reset} disabled={busy}><Icon name="plus" size={18}/>新建分诊</button>
      <nav>
        {(v14||v15)&&<button disabled={busy} aria-pressed={evidenceOpen} className={evidenceOpen?s.selectedEvidence:""} onClick={()=>{setMobile(false);setPanel(null);setEvidenceOpen(true)}}><Icon name="shield"/>交易核验<small>{v15?"V15":"V14"}</small></button>}
        <button onClick={()=>openPanel("library")}><Icon name="file"/>运维手册<small>{info?.documents}</small></button>
        <button onClick={()=>openPanel("samples")}><Icon name="activity"/>实测记录</button>
        {info?.full&&<button onClick={()=>{ping();openPanel("services")}}><Icon name="database"/>运行状态</button>}
        {info?.full&&<button disabled={busy} onClick={()=>{window.location.href="/v4.html"}}><Icon name="activity"/>V4 根因与盲评</button>}
      </nav>
      <div className={s.label}>最近会话</div>
      <div className={s.recent}>
        {!sessions.length&&<p>暂无分诊会话</p>}
        {sessions.map(x=><div key={x.session_id} className={sid===x.session_id?s.active:""}>
          <button onClick={()=>load(x.session_id)} disabled={busy} title={x.title}><Icon name="chat" size={15}/><span>{x.title}</span></button>
          <button aria-label="删除会话" disabled={busy} onClick={()=>{setTarget(x.session_id);setPanel("delete")}}><Icon name="trash" size={14}/></button>
        </div>)}
      </div>
      <nav><button onClick={()=>openPanel("memory")}><Icon name="memory"/>回答偏好</button></nav>
      <button className={s.user} onClick={()=>openPanel("roles")} disabled={busy}><i>值</i><span>值班工程师<small>切换演示身份</small></span><Icon name="arrow" size={16}/></button>
    </aside>
    <main className={s.main}>
      <header className={s.header}>
        <button className={s.menu} onClick={()=>setMobile(true)} aria-label="展开菜单"><Icon name="menu"/></button>
        <b>{evidenceOpen?"交易核验":"故障分诊"}</b>{info?.full?<a className={s.local} href="/v3.html">V3 联合诊断 ↗</a>:<span className={s.local}>{v15?"V15 · CPU":v14?"V14 · CPU":info?.mode==="cpu-extract"?"V12 · CPU":"本地演示"}</span>}
        {evidenceOpen?<button className={s.state} onClick={()=>setEvidenceOpen(false)}>返回分诊 <Icon name="arrow" size={14}/></button>:
        <button onClick={()=>{ping();if(info?.full)openPanel("services")}} title="检查本地服务" className={s.state}><i className={info?.available?s.green:""}/>{!info?"检查连接":info.available?info.model+" · "+(info.cpu?"CPU":info.full?"GPU":"自动"):info.full?(info.services?.pi&&info.services?.mongo&&info.services?.redis?"GPU 待唤醒":"检查服务"):"手册模式"} <Icon name="refresh" size={13}/></button>
        }
      </header>
      {error&&<div className={s.error} role="alert">{error}</div>}
      {evidenceOpen?<EvidenceDesk edition={v15?"v15":"v14"}/>:empty?<div className={s.landing}>
        <section className={s.home}>
          <div className={s.intro}><div><h1>从哪里开始排查？</h1><p>从 {info?.domains??"—"} 个服务域的 {info?.documents??"—"} 份生效手册中查找依据。</p></div><Signal/></div>
          {composer}
          <div className={s.examples}><h2>常见故障与变更</h2><span>点击案例直接提问</span></div>
          <div className={s.cards}>{cards.map(([icon,title,tag,q])=><button key={title} onClick={()=>send(q)}>
            <div><i><Icon name={icon} size={19}/></i><b>{title}</b><span>{tag}</span></div>
            <p>{q}</p><Icon name="arrow" size={16}/>
          </button>)}</div>
          <div className={s.note}><Icon name="shield" size={15}/>{info?.full?"本机保留会话和引用记录。高风险操作需人工复核，系统不执行生产命令。":"只提供排查建议，不连接生产系统。会话在服务重启后清空。"}</div>
        </section>
      </div>:<div className={s.columns}>
        <div className={s.left}>
          <div className={s.scroll} ref={scroll}>
            {messages.map((m,i)=>m.role==="user"?<div key={i} className={s.question}>{m.content}</div>:<article className={s.answer} key={i}>
              <div className={s.title}><Mark/><b>OpsPilot</b>
                <small>{m.meta?.generation==="abstain"?"暂不判断":m.meta?.generation==="extract"?"手册原文":m.meta?.generation}</small>
                {m.meta?.verification?.passed&&!m.meta.historical_warning&&<span><Icon name="shield" size={14}/>引用有效</span>}
              </div>
              {m.meta?.historical_warning&&<div className={s.reason} role="alert">历史误答 · {m.meta.historical_warning}。下方原始回答仅供复盘，数字不可采信。</div>}
              {m.meta?.fallback_reason&&<div className={s.reason}>{m.meta.fallback_reason}，已切换到原文。</div>}
              {info?.mode==="cpu-extract"&&m.meta?.generation==="extract"&&m.meta.verification?.passed&&m.meta.citations[0]&&
                <div className={s.body}>{excerpt(m.meta.citations[0].snippet)}</div>}
              {m.meta?.generation!=="extract"&&<div className={s.body}>{m.content.split(/(\[来源\d+\])/g).map((part,k)=>{
                const n=part.match(/^\[来源(\d+)\]$/);
                return n&&m.meta?<button key={k} onClick={()=>source(m.meta!,Number(n[1]))}>{n[1]}</button>:part.replace(/\x60/g,"");
              })}</div>}
              {m.meta&&evidence(m.meta)}
              {m.meta?.requires_review&&<div className={s.reason}>涉及高风险操作，已提交管理员复核。系统未执行任何变更。</div>}
              <div className={s.actions}>
                <button onClick={()=>{setCurrent(m.meta);if(window.innerWidth<=740)requestAnimationFrame(()=>document.getElementById("current-trace")?.scrollIntoView({behavior:"smooth"}))}} disabled={busy||!m.meta}><Icon name="activity" size={14}/>{m.meta===current?"当前轨迹":"查看轨迹"}</button>
                <button onClick={async()=>{try{await navigator.clipboard.writeText(m.content);notify("已复制");await submitImplicitFeedback({session_id:sid,signal:"copy",query:m.query!,answer:m.content})}catch(e){notify(err(e))}}}><Icon name="copy" size={14}/>复制</button>
                {m.rated?<span>已反馈 · {m.rated==="up"?"有帮助":"需改进"}</span>:<>
                  <button onClick={()=>rate(m,i,"up")}>有帮助</button><button onClick={()=>rate(m,i,"down")}>需改进</button></>}
              </div>
            </article>)}
            {busy&&<article className={s.answer} aria-live="polite">
              <div className={s.title}><Mark/><b>{preview?"已检索手册，正在核对引用":"正在检索生效手册"}</b><small>{elapsed} s</small></div>
              <div className={s.progress}/>{preview&&evidence(preview)}
            </article>}
          </div>
          <div className={s.bottom}>{composer}<div className={s.note}>请结合引用原文判断建议是否适用。关键操作需人工复核。</div></div>
        </div>
        <div className={s.right} id="current-trace"><Timeline trace={trace} busy={busy}/></div>
      </div>}
    </main>
    {panel&&<div className={s.backdrop} onClick={()=>setPanel(null)}>
      <section role="dialog" aria-modal="true" className={s.drawer} onClick={e=>e.stopPropagation()}>
        <header><h2>{{library:"运维手册",memory:"回答偏好",roles:"切换演示身份",book:"来源原文",samples:"本机实测记录",delete:"删除会话",services:"本机运行状态"}[panel]}</h2><button onClick={()=>setPanel(null)} aria-label="关闭">×</button></header>
        {panel==="services"&&info?.services&&<>
          {([["MongoDB","mongo","文档、向量与历史轨迹"],["Redis","redis","工作记忆与异步任务队列"],["pi-agent","pi","意图、改写、重排、生成、复核和反思"],["Ollama · GPU","gpu","空闲后模型可自动卸载，下次提问时重新加载"]] as const).map(([label,k,d])=><div key={k} className={s.item}><b>{label} · {info.services?.[k]?"在线":k==="gpu"?"未驻留":"未连接"}</b><p>{d}</p></div>)}
          {info.services.models.map(x=><p key={x.name}>{x.name} · 显存 {(x.size_vram/1024**3).toFixed(2)} GiB</p>)}
          <h3>本次启动的 pi 调用次数</h3><p>{Object.entries(info.services.pi_calls||{}).map(([k,n])=>k+" "+n).join(" · ")||"暂无调用"}</p>
          <button onClick={ping} className={s.link}>刷新状态</button>
        </>}
        {panel==="library"&&<>
          <input type="search" value={search} placeholder="按手册名称或服务域筛选" onChange={e=>setSearch(e.target.value)}/>
          {books.filter(b=>(b.title+names[b.domain]+b.text).toLowerCase().includes(search.toLowerCase())).map(b=>
            <button className={s.item} key={b.title} onClick={()=>{setBook(b);setPanel("book")}}><span>{names[b.domain]} · v{b.version}</span><b>{b.title}</b></button>)}
          {search&&!books.some(b=>(b.title+names[b.domain]+b.text).toLowerCase().includes(search.toLowerCase()))&&<p>没有找到匹配的手册。</p>}
        </>}
        {panel==="book"&&book&&<><small>{names[book.domain]} · v{book.version}</small><h3>{book.title}</h3><pre>{book.text.replace(/\*\*|\x60/g,"")}</pre><button className={s.link} onClick={()=>openPanel("library")}>查看全部手册</button></>}
        {panel==="roles"&&roles.map(([id,,label,desc],i)=><button className={s.item} key={id} onClick={()=>enter(i)}><span>{id}</span><b>{label}</b><p>{desc}</p></button>)}
        {panel==="memory"&&<>
          <p>{info?.full?"保存后，格式偏好将保留在本机，可随时移除。":"只保留本次服务运行期间的格式偏好。"}请勿填写密钥或个人信息。</p>
          <input value={pref} aria-label="回答风格" onChange={e=>setPref(e.target.value)}/>
          <button className={s.submit} disabled={!pref.trim()} onClick={async()=>{try{await rememberForMe({key:"answer_style",value:pref.trim(),category:"preference",consent:true});openPanel("memory");notify("偏好已保存")}catch(e){notify(err(e))}}}>保存回答风格</button>
          {memory.map(x=><div key={x._id} className={s.item}><b>{String(x.value)}</b><button className={s.link} onClick={async()=>{try{await forgetMemory(x._id);openPanel("memory")}catch(e){notify(err(e))}}}>移除</button></div>)}
        </>}
        {panel==="samples"&&<>
          <p>以下是随项目保存的本机运行结果。引用有效仅表示编号和手册版本通过校验，不代表回答准确率。</p>
          {samples.map(x=><details className={s.item} key={x.query}><summary>{x.query}<span>{x.generation==="extract"?"手册原文":x.generation} · {x.seconds} s</span></summary>
            <pre>{x.answer}</pre><small>{x.documents.join(" · ")}</small><br/>
            <button className={s.link} disabled={busy} onClick={()=>{setPanel(null);setText(x.query);input.current?.focus()}}>填入提问框</button></details>)}
        </>}
        {panel==="delete"&&<><p>删除后无法恢复这段对话。</p><button className={s.submit} onClick={async()=>{try{await deleteSession(target);if(target===sid)reset();refresh();setPanel(null)}catch(e){notify(err(e))}}}>确认删除</button></>}
      </section>
    </div>}
    {notice&&<div className={s.toast} role="status">{notice}</div>}
  </div>
}
