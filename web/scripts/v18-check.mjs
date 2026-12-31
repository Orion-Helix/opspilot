import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright-core";

const base=new URL(process.argv[2]),offline=new URL(process.argv[3]);
const demo=new URL("demo.html",offline);
assert.equal(base.hostname,"127.0.0.1");
assert.equal(offline.protocol,"file:");
const roots=[process.env.PROGRAMFILES,process.env["PROGRAMFILES(X86)"],process.env.LOCALAPPDATA].filter(Boolean);
const executablePath=[process.env.OPSPILOT_BROWSER,...roots.flatMap(p=>[
  join(p,"Google/Chrome/Application/chrome.exe"),join(p,"Microsoft/Edge/Application/msedge.exe")
]),"/usr/bin/chromium","/usr/bin/google-chrome"].find(p=>p && existsSync(p));
assert(executablePath,"Chrome/Edge required");
const browser=await chromium.launch({executablePath,headless:true,args:["--disable-gpu","--disable-background-networking","--disable-sync"]});
const errors=[],downloads=[];
let reads=0;
try{
  const p=await browser.newPage({viewport:{width:1440,height:960},locale:"zh-CN"});
  p.setDefaultTimeout(6000);
  p.on("pageerror",e=>errors.push(e.message));
  p.on("response",r=>{if(r.status()>=400)errors.push([new URL(r.url()).pathname,r.status()])});
  await p.route("**/*",r=>{
    const u=new URL(r.request().url());
    if(u.pathname==="/demo/v18/workspace")reads++;
    if(u.origin===base.origin||u.href===offline.href||u.href===demo.href||["data:","blob:"].includes(u.protocol))return r.continue();
    errors.push("external "+u.hostname);return r.abort();
  });
  const btn=name=>p.getByRole("button",{name,exact:true});
  const click=name=>btn(name).click();
  const visible=s=>p.getByText(s,{exact:true}).first().waitFor({state:"visible"});
  const shot=async name=>{
    if(process.env.OPSPILOT_QA_SHOTS)await p.screenshot({animations:"disabled",path:join(process.env.OPSPILOT_QA_SHOTS,name+".png")});
  };
  const fit=async()=>assert.deepEqual(await p.evaluate(()=>[document.documentElement,...document.querySelectorAll("main,article,nav,dialog[open],main > div")]
    .filter(el=>el.scrollWidth>el.clientWidth+2).map(el=>[el.tagName,el.className,el.scrollWidth,el.clientWidth])),[]);
  const rows=p.getByTestId("row"),search=p.getByLabel("查找代号"),detail=p.getByTestId("detail");
  const count=async n=>assert.equal(await p.getByTestId("count").textContent(),n+" 项");
  const picked=async key=>detail.getByText(key,{exact:false}).first().waitFor();
  async function download(name,ext,n){
    const promise=p.waitForEvent("download");
    await p.getByRole("dialog").getByRole("button",{name}).click();
    const file=await promise;
    assert(file.suggestedFilename().endsWith("."+ext));
    const doc=readFileSync(await file.path(),"utf8");
    assert(doc.includes("现场尚未验收"));
    assert.equal(new Set(doc.match(/GY-[0-9a-f]{16}/g)).size,n);
    downloads.push([ext,n]);
  }
  await p.goto(base.href);
  await visible("年度对账");await count(281);await fit();await shot("desk");
  await p.keyboard.press("j");await picked("GY-ab35b3fecdd24361");
  await p.keyboard.press("k");await picked("GY-289714ccad855414");
  await click("下一页");await picked("持续差额");
  await click("上一页");await picked("新增差额");
  await p.keyboard.press("/");assert(await search.evaluate(el=>el===document.activeElement));
  await search.fill("zzzz");await visible("没有匹配项目");assert(await btn("生成报告").isDisabled());
  await click("清除全部条件");await count(281);
  await p.getByLabel("年度",{exact:true}).selectOption("2021");await count(150);
  await p.getByLabel("调整方",{exact:true}).selectOption("company");
  await p.getByLabel("结果",{exact:true}).selectOption("new_gap");await count(2);
  await rows.last().click();const current=await rows.last().getAttribute("title");await picked(current);
  await click("引导演示");await count(4);await shot("tour");
  await click("下一步");await count(2);await picked("无法比较");
  await click("下一步");await visible("传递迟到");await fit();await shot("clock");
  await p.getByRole("button",{name:/生成迟到/}).click();await visible("生成迟到　·　101 + 1 = 102 ms");
  await click("下一步");await visible("撤销后重开");await fit();
  await click("下一步");await count(6);
  await click("生成报告");await fit();await shot("export");
  await download(/CSV/,"csv",6);
  await download(/HTML/,"html",6);
  await click("关闭报告");await click("结束演示");await count(2);await picked(current);
  await click("生成报告");await p.getByRole("button",{name:/当前项目/}).click();
  await download(/Markdown/,"md",1);await p.keyboard.press("Escape");await count(2);
  await click("重置");await p.getByRole("button",{name:/优先核查/}).click();await count(6);
  await click("重置");await search.fill("GY-62B63678");await count(1);await picked("末次缺证");
  await click("重置");await click("现场验收");await visible("尚未验收");
  assert((await p.locator("main code").innerText()).includes("v17.field"));await shot("field");
  await click("诊断工作台");
  for(const w of [1024,768,390,320]){
    await p.setViewportSize({width:w,height:844});
    for(const title of ["诊断工作台","时钟验证","复核演练","现场验收"]){
      await click(title);await fit();
      if(title==="诊断工作台"){
        if(w===390)await shot("mobile");
        await click("生成报告");await fit();await click("关闭报告");
        await click("引导演示");await fit();await click("退出演示");
      }
    }
  }
  assert.equal(reads,1);
  await p.setViewportSize({width:1280,height:920});
  await p.goto(offline.href);await visible("年度对账核查报告");await fit();
  assert.equal(await p.locator("details:visible").count(),281);
  await p.getByRole("button",{name:/新增差额/}).click();
  assert.equal(await p.locator("details:visible").count(),4);
  await p.locator("details:visible summary").first().click();
  await p.locator("details[open] div").waitFor();
  await shot("offline");
  await p.locator("input").fill("289714");assert.equal(await p.locator("details:visible").count(),1);
  await click("清除筛选");assert.equal(await p.locator("details:visible").count(),281);
  await p.setViewportSize({width:320,height:844});await fit();
  await p.goto(demo.href);await fit();await click("GY-ab35b3fe");await visible("企业调整");
  await click("下一步");await fit();await visible("末次仍缺记录，为什么不能填零？");
  await p.keyboard.press("ArrowRight");await fit();await visible("101 ms");await click("生成迟到");await visible("102 ms");
  await click("下一步");await fit();await click("下一步");await fit();
  const dl=p.waitForEvent("download");
  await p.locator("#save").click();
  const saved=readFileSync(await (await dl).path());
  assert(saved.equals(readFileSync(new URL("priority.html",offline))));
  await p.setViewportSize({width:1280,height:820});
  await click("重新演示");await fit();await shot("demo");
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({browser:browser.version(),widths:[1440,1024,768,390,320],workspace_requests:reads,
    filters:true,keyboard:true,tour_steps:5,restored:true,field:true,downloads,offline_rows:281,portable_demo:true,embedded_report_identical:true,errors:0}));
}catch(e){console.error(errors);throw e}finally{await browser.close()}
