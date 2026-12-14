"use strict";
let labTimer, labSequence = 0;
const labNames = {running:"运行中",paused:"暂停",done:"完成",stopped:"已停止"};

async function openLab(id, selected="", command=null) {
  clearTimeout(labTimer);
  const seq = ++labSequence;
  const area = byId("lab");
  const current = () => seq===labSequence && page==="experiment" && state?.id===id;
  if (area.dataset.run!==id) {
    area.dataset.run=id;
    area.textContent="读取实验记录…";
  }
  if(command) area.inert=true;
  try {
    const data = await request("/api/runs/"+encodeURIComponent(id)+"/lab"+(selected?"?selected="+selected:""),
      command?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(command)}:undefined);
    if(!current()) return;
    paintLab(area,id,data);
    if(data.job?.active) labTimer=setTimeout(()=>openLab(id,data.job.id),2200);
  } catch(err) {
    if(!current()) return;
    area.querySelector(".lab-error")?.remove();
    const notice=element("div","lab-error message",err.message+" ");
    notice.append(actionButton("刷新记录",()=>openLab(id,selected)));
    area.prepend(notice);
  } finally {
    if(seq===labSequence) area.inert=false;
  }
}

function paintLab(area,id,data) {
  const job=data.job;
  const send=(action,options={})=>openLab(id,"",{action,id:job?.id,...options});
  const revealed=new Set([...area.querySelectorAll("details[open]")].map(d=>d.dataset.title));
  function fold(title) {
    const node=element("details","panel");
    node.dataset.title=title;
    node.open=revealed.has(title);
    node.append(element("summary","",title));
    return node;
  }
  const top=element("section","panel");
  const head=element("div","tool-row");
  head.append(element("h2","","语义职责偏移 · 四条件配对"),element("span","tag","Qwen3.7 Flash"));
  if(job) {
    const history=selectOptions(Object.fromEntries(data.history.map(h=>[h.id,dateText(h.date)+" · "+labNames[h.status]+" · "+h.id.slice(0,6)])),job.id,"历史实验");
    history.onchange=()=>openLab(id,history.value);
    head.append(history);
  }
  top.append(head,element("p","","固定合成案例 · 仅发送任务规则和模拟登记，不上传项目文献。每组执行 4 次下游模拟和 1 次上游重做。"));
  const plan=fold("研究方案与实验范围");
  const names={research_question:"研究问题",baseline:"对照",hypothesis:"假设",metrics:"指标",method:"方法"};
  for(const [k,v] of Object.entries(data.plan)) plan.append(element("h3","",names[k]),element("p","",Array.isArray(v)?v.join(" · "):String(v)));
  plan.append(element("p","",state.study_plan||"请核对当前研究与内置案例是否相符。"),route("proposal","查看方案 →"));
  const crossPanel=element("section","panel");
  area.replaceChildren(crossPanel,top,plan);
  showCrossPilot(crossPanel,id);
  const recommendation=data.followup && typeof followupTools==="function" && followupTools(area,id,data);
  function numeric(box,label,min,max,initial) {
    const wrap=element("label","",label);
    const input=element("input");
    Object.assign(input,{type:"number",min,max,value:initial,required:true});
    wrap.append(input);box.append(wrap);
    return input;
  }
  if(!job?.active) {
    const setup=fold("新建对照实验");
    if(!job) setup.open=true;
    const form=element("form");
    const choices=element("div","lab-choices");
    const selected=box=>Array.from(box.querySelectorAll("input:checked"),input=>input.value);
    for(const c of data.cases) choices.append(checkedLabel(c.id+" · "+c.task+" / "+c.label+" · "+c.subject,["C11","C23"].includes(c.id),c.id));
    const settings=element("div","lab-settings");
    const repeat=numeric(settings,"每例重复",1,10,1);
    const retry=numeric(settings,"每步自动重试",0,2,1);
    const limit=numeric(settings,"调用总上限",1,600,12);
    const minutes=numeric(settings,"请求时间预算（分钟）",1,180,5);
    const estimate=element("p");
    const start=element("button","button primary","开始实验 · 调用百炼");
    function estimateCost() {
      const count=selected(choices).length*repeat.valueAsNumber*5;
      estimate.textContent="预计 "+(count||0)+" 次请求，失败与重试也占额度。按百炼实际用量计费，时间预算按累计请求耗时计算。";
      start.disabled=!count || count>limit.valueAsNumber;
      if(count>limit.valueAsNumber) estimate.textContent+=" 请提高调用上限或减少案例。";
    }
    form.oninput=estimateCost;
    if(recommendation) recommendation.onclick=()=>{
      for(const cb of choices.querySelectorAll("input")) cb.checked=data.followup.cases.includes(cb.value);
      repeat.value=data.followup.repeat;
      limit.value=selected(choices).length*repeat.valueAsNumber*5;
      minutes.value=30;
      estimateCost();
      setup.open=true;
      setup.scrollIntoView({block:"nearest"});
    };
    estimateCost();
    form.onsubmit=e=>{
      e.preventDefault();
      send("start",{cases:selected(choices),repeat:+repeat.value,retry:+retry.value,limit:+limit.value,minutes:+minutes.value});
    };
    form.append(choices,settings,estimate,start);setup.append(form);
    area.append(setup);
  }
  if(!job) return;
  const {stats,attempts,responses}=job;
  const progress=element("progress");
  progress.max=job.total;
  progress.value=responses.length;
  const status=element("div","tool-row");
  status.append(element("h2","",labNames[job.status]+" · "+responses.length+"/"+job.total+" 步"),element("span","",job.message));
  if(job.status==="running") status.append(actionButton("暂停",()=>send("pause")));
  if(["paused","running"].includes(job.status)) status.append(actionButton("停止",()=>{
    if(confirm("停止后仅保留记录，无法继续。需要续跑请使用暂停。")) send("stop");
  }));
  if(job.active && job.status!=="running") status.append(element("span","","等待在途请求结束…"));
  if(job.status==="paused"&&!job.active) {
    const form=element("form","lab-settings");
    const cap=numeric(form,"总调用上限",attempts.length+1,600,job.limit);
    const time=numeric(form,"总时间预算（分钟）",Math.floor(job.elapsed/60)+1,180,job.seconds/60);
    form.append(element("button","button primary","继续运行"));
    form.onsubmit=e=>{e.preventDefault();send("resume",{limit:+cap.value,minutes:+time.value});};
    status.append(form);
  }
  const metrics=element("div","lab-metrics");
  for(const [name,value] of [["完整配对",stats.n+" / "+job.total/5],["已请求",attempts.length+" / "+job.limit],["失败或未确认",attempts.filter(a=>a.outcome!=="成功").length],["成功响应 Token",stats.tokens],["累计请求秒数",Math.round(job.elapsed)+" / "+job.seconds]]) {
    const item=element("div");item.append(element("small","",name),element("strong","",String(value)));metrics.append(item);
  }
  top.append(status,progress,metrics);
  const chart=element("section","panel");
  chart.append(element("h2","","配对结果"),element("p","","蓝色表示最终动作完全匹配，绿色表示交接字段完全匹配。仅统计四组均成功返回的案例。"));
  for(const arm of stats.arms) {
    const row=element("div","lab-arm");
    row.append(element("strong","",arm.name));
    for(const k of ["passed","retained"]) {
      const rate=stats.n?Math.round(100*arm[k]/stats.n):0;
      const track=element("div","lab-track "+k);
      const bar=element("i");bar.style.width=rate+"%";
      track.append(bar,element("span","",stats.n?arm[k]+"/"+stats.n+" · "+rate+"%":"待验证"));
      row.append(track);
    }
    row.append(element("small","",arm===stats.arms[0]?"配对基准":"改善 "+arm.improved+" · 退步 "+arm.worse));
    chart.append(row);
  }
  chart.append(element("p","","预设类型（含重复） · "+(Object.entries(stats.shifts).map(([k,n])=>k+" "+n).join("　")||"暂无完整配对")));
  area.append(chart);
  if(job.report) {
    const report=fold("回填实验结果 · 预览");
    report.append(element("p","lab-copy",job.report),element("p","","仅替换新版的实验结果，保留历史版本。摘要、结论和其他章节需复核。"));
    if(data.applied===job.id) report.append(element("strong","","已回填 V"+data.version+" "),route("paper","查看论文 →"));
    else if(data.version) report.append(actionButton("采纳为论文 V"+(data.version+1),()=>send("apply",{revision:data.revision}),true));
    else report.append(route("paper","先生成论文 →"));
    area.append(report);
  }
  const log=fold("调用日志与逐例核对 · "+job.id.slice(0,8));
  const records=element("div","lab-log");
  for(const a of [...attempts].reverse()) {
    const row=element("details");
    const response=a.outcome==="成功"?responses[a.position]:null;
    row.append(element("summary","",a.case+" / 第 "+a.repeat+" 轮 · "+a.stage+" · "+a.outcome+
      (response?.arm?" · 交接"+response.shift+" / 动作"+(response.completed?"匹配":"不匹配"):"")+" · "+(a.seconds??"…")+" 秒"));
    row.append(element("pre","",JSON.stringify({时间:a.date,案例:job.cases.find(c=>c.id===a.case),响应:response},null,2)));
    records.append(row);
  }
  log.append(records);
  area.append(log,actionButton("下载完整实验记录 JSON",()=>downloadText("实验-"+job.id+".json",JSON.stringify(job,null,2),"application/json")));
}

async function showCrossPilot(panel,id,action="") {
  const url="/api/runs/"+encodeURIComponent(id)+"/cross";
  const live=()=>panel.isConnected && page==="experiment" && state?.id===id;
  if(!live()) return;
  panel.inert=true;
  try {
    const data=await request(url,action?{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action,calls:Number(panel.dataset.calls)})}:undefined);
    if(!live()) return;
    panel.dataset.calls=data.total;
    panel.replaceChildren(element("h2","","交叉实验 · Flash × Qwen4"),
      element("p","","在同一份交接消息上比较两个接收模型。四种虚拟场景依次测试时间边界、审批与暂停、审计与替补、十轮转述和规则更新。"));
    if(!data.result) {
      const bar=element("progress");
      bar.max=data.total;bar.value=data.completed;
      panel.append(bar,element("p","",data.completed+" / "+data.total+" 次成功请求 · 按百炼用量计费，仅发送合成任务。"+data.message));
      const next=data.active?"stop":"start";
      panel.append(actionButton(data.active?"暂停实验":data.completed?"继续未完成的请求":"启动一轮交叉实验",()=>showCrossPilot(panel,id,next)));
      if(data.active) setTimeout(()=>showCrossPilot(panel,id),3500);
      return;
    }
    const stats=data.result.stats;
    panel.append(element("p","",data.completed+" 次请求 · "+data.result.decisions+" 个判断。列名按发送 → 接收排列，单元格为答对数 / 总数。"));
    const wrap=element("div");wrap.style.overflowX="auto";
    const grid=element("table");grid.style.width="100%";
    function row(cells,head=false) {
      const tr=element("tr");
      for(const v of cells) {
        const cell=element(head?"th":"td","",v);
        cell.style.cssText="text-align:left;padding:7px 10px;white-space:nowrap;border-bottom:1px solid #dde5ef";
        tr.append(cell);
      }
      grid.append(tr);
    }
    row(["任务","Flash → Flash","Flash → Q4","Q4 → Flash","Q4 → Q4"],true);
    for(const [key,label] of Object.entries({"L1-1":"时间边界","L2-1":"审批与暂停","L3-1":"多角色 · 1 轮","L4-3":"3 轮","L4-5":"5 轮","L4-10":"10 轮","L5-3":"规则更新 · 段落","L5G-3":"规则更新 · 四字段"}))
      row([label,...["FF","FQ","QF","QQ"].map(a=>stats[key][a].slice(0,2).join("/"))]);
    wrap.append(grid);
    const link=element("a","","下载逐题记录（含直接读取基线）");
    link.href=url+"/decisions";
    panel.append(wrap,element("p","","一次生成的描述性结果。长链各检查点共享消息历史，每个研究运行保留一轮。"),link);
  } catch(e) {
    panel.replaceChildren(element("p","",e.message),actionButton("刷新交叉实验",()=>showCrossPilot(panel,id)));
  } finally {panel.inert=false;}
}
