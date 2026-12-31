"use client";

import {useEffect,useState} from "react";
import {request, type Dashboard} from "@/lib/api";
import s from "./ReleasePanel.module.css";

type Experiment={
  state:string;stats:{treatment:number;control:number;treatment_success:number;control_success:number};
  skill:{_id:string;name:string;service_domain_id:string;source_trace:string;gray_percent:number;rubric_rules:string[];
    replay:{passed:boolean;sample_count:number;baseline_score:number;candidate_score:number;
      details:{query:string;baseline_answer:string;candidate_answer:string}[]}}
};
type Overview={experiments:Experiment[];reviews:{_id:string;query:string;answer:string}[];minimum:number};
const stages:Record<string,string>={pending_review:"等待审核",replay_failed:"回放未通过",running:"灰度中",published:"已发布",rolled_back:"已回滚",rejected:"已驳回"};
const pct=(n:number)=>Math.round(n*100)+"%";
export default function ReleasePanel({refresh,data}:{refresh:()=>Promise<void>;data:Dashboard}){
  const [report,set]=useState<Overview>(),[error,warn]=useState(""),[busy,lock]=useState(false);
  const load=()=>request<Overview>("/api/v1/admin/releases").then(set).catch(e=>warn(e.message));
  useEffect(()=>{load();const timer=setInterval(load,6000);return ()=>clearInterval(timer)},[data]);
  async function decide(path:string){
    lock(true);warn("");
    try{await request("/api/v1/admin/"+path,{method:"POST"});await load();await refresh()}
    catch(e){warn(e instanceof Error?e.message:"请刷新后重试")}
    finally{lock(false)}
  }
  if(!report)return <p>{error||"正在读取审核记录…"}</p>;
  return <div className={s.wrap}>
    {error&&<p role="alert">{error}</p>}
    <section><h2>策略发布 <small>{report.experiments.length}</small></h2>
      <p>回放通过后可批准灰度。两组需各完成 {report.minimum} 次请求，灰度组通过率达到基线后才可发布。</p>
      {!report.experiments.length&&<aside>在分诊回答下选择「需改进」。系统会异步分析反馈，并将有原文依据的单域问题送入回放。</aside>}
      {report.experiments.map(({skill:a,state,stats:b})=>{
        const root="skills/"+a._id+"/";
        const ready=b.treatment>=report.minimum&&b.control>=report.minimum&&b.treatment_success>0&&b.treatment_success>=b.control_success;
        return <article key={a._id}><span>{stages[state]||state}</span><h3>{a.name}</h3>
          <p>{a.service_domain_id} · {a.source_trace?.slice(0,18)} · 分配 {pct(a.gray_percent)}</p>
          <p>{a.rubric_rules?.join(" / ")}</p>
          <details><summary>回放 {a.replay.sample_count} 条 · 基线 {pct(a.replay.baseline_score)} → 候选 {pct(a.replay.candidate_score)}</summary>
            {a.replay.details.map((d,i)=><div key={i}><b>{d.query}</b><p>基线回答</p><pre>{d.baseline_answer}</pre><p>候选回答</p><pre>{d.candidate_answer}</pre></div>)}</details>
          <p>对照组 {b.control} 次 {b.control?pct(b.control_success):"—"}　灰度组 {b.treatment} 次 {b.treatment?pct(b.treatment_success):"—"}</p>
          {state==="pending_review"&&<button disabled={busy||!a.replay.passed} onClick={()=>decide(root+"approve")}>批准灰度</button>}
          {["pending_review","replay_failed"].includes(state)&&<button disabled={busy} onClick={()=>decide(root+"reject")}>驳回</button>}
          {state==="running"&&<button disabled={busy||!ready} onClick={()=>decide(root+"promote")}>全量发布</button>}
          {["running","published"].includes(state)&&<button disabled={busy} onClick={()=>decide(root+"rollback")}>回滚至基线</button>}
        </article>
      })}
    </section>
    <section><h2>操作复核 <small>{report.reviews.length}</small></h2>
      <p>只记录人工判断。即使确认，系统也不会执行任何命令。</p>
      {!report.reviews.length&&<aside>暂无待复核的建议。</aside>}
      {report.reviews.map(x=><article key={x._id}><h3>{x.query}</h3><pre>{x.answer}</pre>
        <button disabled={busy} onClick={()=>decide("actions/"+x._id+"/confirm")}>确认已复核</button>
        <button disabled={busy} onClick={()=>decide("actions/"+x._id+"/reject")}>驳回建议</button>
      </article>)}
    </section>
  </div>
}
