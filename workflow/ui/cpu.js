"use strict";
let cpuTimer, cpuSeq=0, cpuEngine;
const cpuModes={baseline:"离线基线 · 字段规则",detect:"AI 编程 · 职责偏移分类",custom:"AI 编程 · 自定义数值实验"};

async function openCPU(id,selected="",command=null,poll=false) {
  clearTimeout(cpuTimer);
  const seq=++cpuSeq;
  const area=byId("cpu");
  const group=page;
  const current=()=>seq===cpuSeq && state?.id===id && page===group;
  const endpoint="/api/runs/"+encodeURIComponent(id)+"/cpu";
  if(area.dataset.project!==id || (!poll && !selected && !command)) {
    area.dataset.project=id;
    area.textContent="正在检查 Docker 引擎与本地 CPU 镜像…";
  }
  area.inert=!!command;
  try {
    const [data,engine]=await Promise.all([
      request(endpoint+"?group="+group+(selected?"&selected="+selected:""),command?{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(command)}:undefined),
      (poll || command || selected) && cpuEngine ? cpuEngine : request("/api/cpu/status")
    ]);
    if(!current()) return;
    cpuEngine=engine;
    paintCPU(area,id,data,engine);
    if(data.busy) cpuTimer=setTimeout(()=>openCPU(id,data.job?.id||"",null,true),2200);
  } catch(error) {
    if(!current()) return;
    area.querySelector(".cpu-error")?.remove();
    const note=element("p","cpu-error message",error.message+" ");
    note.append(actionButton("重新检查",()=>openCPU(id)));
    area.prepend(note);
  } finally {
    if(seq===cpuSeq) area.inert=false;
  }
}

function paintCPU(area,id,data,engine) {
  const job=data.job;
  const tree=page==="tree";
  const send=(action,values={})=>openCPU(id,"",{id:job?.id,action,...values});
  const header=element("div","tool-row");
  header.append(element("h2","",tree?"项目 02 · 职责偏移规则搜索":"项目 01 · 本机容器"),element("span","tag",engine.message),
                actionButton("重新检测",()=>openCPU(id)));
  const panel=element("section","panel");
  panel.append(header,element("p","","每次运行使用独立容器，限 2 核、1 GiB 内存，禁用网络、GPU 和宿主目录挂载。执行完成自动清理。"));
  area.replaceChildren(panel);
  if(!data.busy && Object.keys(engine.images).length) {
    const form=element("form");
    const config=element("div","cpu-fields");
    function field(name,input) {
      const wrap=element("label","",name);
      wrap.append(input);config.append(wrap);
      return input;
    }
    const mode=field("实验方式",selectOptions(tree?{tree:"最佳优先搜索 · 宏平均 F1"}:cpuModes,tree?"tree":"baseline","实验方式"));
    const image=field("本机镜像",selectOptions(engine.images,Object.keys(engine.images)[0],"镜像"));
    const seconds=field("容器时限（秒）",element("input"));
    Object.assign(seconds,{type:"number",min:10,max:120,value:40,required:true});
    const repairs=field("最多自动修复",selectOptions({0:"不修复",1:"1 次",2:"2 次"},1,"自动修复次数"));
    const budget=field("搜索节点上限",element("input"));
    const seed=field("样本顺序种子",element("input"));
    Object.assign(budget,{type:"number",min:6,max:32,value:16,required:true});
    Object.assign(seed,{type:"number",min:0,max:999999,value:42,required:true});
    budget.parentElement.hidden=seed.parentElement.hidden=!tree;
    repairs.parentElement.hidden=tree;
    const prompt=element("textarea");
    prompt.maxLength=1200;
    prompt.setAttribute("aria-label","自定义实验要求");
    prompt.placeholder="例如，固定随机种子生成 1000 次模拟交接，对比两种约束缺失概率下的任务完成率。";
    const consent=checkedLabel("一并发送当前方案的研究问题、假设、方法、指标和对照信息",false,"plan");
    const info=element("p");
    const submit=element("button","button primary");
    function update() {
      const offline=mode.value==="baseline", custom=mode.value==="custom";
      prompt.hidden=!custom;
      prompt.required=custom;
      consent.hidden=!custom||!data.hasPlan;
      repairs.disabled=offline;
      info.textContent=(custom?"模型生成合成数据和程序。数值须人工核对，不自动回填。":
        "使用 10 个内置合成样本，工作台核对逐例标签，计算正确率及宏平均 F1。")+
        (offline?" 离线执行，不调用模型。":" 百炼生成代码，运行或格式错误时发送代码和错误摘要修复。最多 "+(1+Number(repairs.value))+" 次百炼请求。")+
        (image.value==="research"?" 项目原镜像支持 NumPy。":" 精简镜像仅用标准库。");
      submit.textContent=offline?"运行离线基线":"生成并运行 · 调用百炼";
      if(tree){
        info.textContent="用 40 条合成记录选择规则组合，再用另外 60 条记录比较基础规则、入选方案和逐项消融。最多额外运行 7 次容器。样本顺序种子只改变排列，不增加独立样本。";
        submit.textContent="开始搜索与消融 · 离线";
      }
    }
    mode.onchange=image.onchange=repairs.onchange=update;
    update();
    form.onsubmit=e=>{
      e.preventDefault();
      send("start",{mode:mode.value,image:image.value,timeout:+seconds.value,repairs:+repairs.value,
        budget:+budget.value,seed:+seed.value,
        task:prompt.hidden?"":prompt.value,with_plan:!consent.hidden&&consent.querySelector("input").checked});
    };
    form.append(config,prompt,consent,info,submit);panel.append(form);
  } else if(data.busy) panel.append(element("p","","本机同时运行一项 CPU 实验。停止后已发送的模型请求仍可能计费。"));
  if(!job) return;
  const section=element("section","panel");
  const bar=element("div","tool-row");
  const history=selectOptions(Object.fromEntries(data.history.map(h=>[h.id,dateText(h.date)+" · "+(tree?"规则搜索":cpuModes[h.mode])+" · "+h.status+" · "+h.id.slice(0,6)])),job.id,"历史 CPU 实验");
  history.onchange=()=>openCPU(id,history.value);
  bar.append(element("h2","","实验记录"),history);
  if(job.active) bar.append(actionButton("停止实验",()=>send("stop")));
  section.append(bar);
  const meta=element("div","lab-metrics");
  const tokens=job.attempts.reduce((n,a)=>n+(a.usage?.total_tokens||0),0);
  const elapsed=job.attempts.reduce((n,a)=>n+(a.seconds||0),0);
  for(const [name,value] of [["当前状态",job.status],["镜像",job.image==="slim"?"Python 3.11":"01 原镜像"],["程序尝试",job.attempts.length],["已记录 Token",tokens],["容器耗时",elapsed.toFixed(2)+" s"]]) {
    const item=element("div");item.append(element("small","",name),element("strong","",String(value)));meta.append(item);
  }
  section.append(meta);
  if(job.error) section.append(element("p","message",job.error));
  if(job.task) section.append(element("p","",job.task));
  const result=job.result;
  if(job.tree) paintSearch(section,job);
  if(result?.scores) {
    section.append(element("h3","",(tree?"留出测试集 · ":"")+"正确 "+result.correct+"/"+result.rows.length+" · 宏平均 F1 "+result.macro.toFixed(3)));
    for(const s of result.scores) {
      const row=element("div","cpu-score");
      const meter=element("progress");
      meter.max=1;meter.value=s.f1;meter.setAttribute("aria-label",s.label+" F1");
      row.append(element("span","",s.label),meter,element("span","",s.correct+"/"+s.total+" · F1 "+s.f1.toFixed(2)));
      section.append(row);
    }
    const samples=element("details");
    samples.append(element("summary","","逐例核对 · 参考登记与交接单"));
    for(const r of result.rows) {
      const sample=job.samples.find(x=>x.key===r.key);
      const detail=element("details");
      detail.append(element("summary","",r.key+" · "+sample.task+" · 预设 "+r.expected+" / 预测 "+r.predicted),
                    element("pre","",JSON.stringify(sample,null,2)));
      samples.append(detail);
    }
    section.append(samples);
  }
  if(result?.metrics) {
    section.append(element("h3","","自定义指标 · 待复核"),element("pre","",JSON.stringify(result.metrics,null,2)));
  }
  const logs=element("details");
  logs.append(element("summary","","容器运行日志与代码 · "+job.attempts.length+" 次"));
  if(tree) section.append(logs);
  job.attempts.forEach((attempt,i)=>{
    const details=element("details");
    details.append(element("summary","","第 "+(i+1)+" 次 · Python 源码与执行日志"+(attempt.error?" · 失败":"")),
      element("pre","",[attempt.code,attempt.stdout,attempt.stderr,attempt.error].filter(Boolean).join("\n\n")||"等待模型返回"));
    if(tree) details.querySelector("summary").textContent=attempt.stage+" · "+(attempt.seconds??"…")+" 秒";
    (tree?logs:section).append(details);
  });
  if(job.report) {
    const preview=element("details");
    preview.append(element("summary","","回填论文 · 预览"),element("p","",job.report),
      element("p","","仅更新本类实验结果，保留其他实验和历史版本。摘要、结论需另行核对。"));
    if(data.applied===job.id) preview.append(route("paper","已采纳 · 查看论文 →"));
    else if(data.version) preview.append(actionButton("采纳为论文 V"+(data.version+1),()=>send("apply",{revision:data.revision}),true));
    else preview.append(route("paper","先生成论文 →"));
    section.append(preview);
  }
  if(!job.active) section.append(actionButton("下载实验记录与代码",()=>downloadText("CPU-"+job.id+".json",JSON.stringify(job,null,2),"application/json")));
  area.append(section);
}

function paintSearch(section,job) {
  const {nodes,best,selected,baseline,ablations}=job.tree;
  const grid=element("div","tree-grid");
  const branch=element("div","tree-panel");
  branch.append(element("h3","","验证集 · "+nodes.length+" / "+job.budget+" 个节点"),
    element("p","","分数为验证集宏平均 F1。展开节点可核对组合和相对父节点的变化。"));
  const path=new Set();
  for(let number=best;number;number=nodes[number-1].parent) path.add(number);
  function addChildren(box,parent) {
    const children=nodes.filter(n=>n.parent===parent);
    if(!children.length) return;
    const group=element("div","tree-branch");
    for(const n of children) {
      const row=element("details",path.has(n.number)?"tree-best":"");
      const head=element("summary");
      const title=(best===n.number?"入选 · ":"")+"#"+n.number+" "+(parent?"+ ":"")+n.added;
      head.append(element("span","",title),element("strong","",n.macro.toFixed(3)));
      const delta=parent?n.macro-nodes[parent-1].macro:0;
      const diff=parent?" · 相比 #"+parent+" "+(delta>=0?"+":"")+delta.toFixed(3):"";
      row.append(head,element("p","",n.correct+"/"+job.validation.length+diff+" · "+(n.enabled.join("、")||"编号缺失与操作比对")));
      group.append(row);
      addChildren(group,n.number);
    }
    box.append(group);
  }
  addChildren(branch,null);
  const side=element("div","tree-panel");
  side.append(element("h3","","留出测试 · 逐项消融"));
  if(!best) side.append(element("p","","搜索结束后锁定一个方案，再在留出集上测试。"));
  else side.append(element("p","","入选 #"+best+" · "+(selected.join("、")||"基础规则")));
  function scoreBar(title,value,diff) {
    const bar=element("div","tree-score");
    const track=element("progress");
    track.max=1;track.value=value;track.setAttribute("aria-label",title);
    bar.append(element("span","",title),element("strong","",value.toFixed(3)),track);
    if(diff!==undefined) bar.append(element("small","", "相比入选方案 "+(diff>0?"+":"")+diff.toFixed(3)));
    side.append(bar);
  }
  if(baseline) scoreBar("基础规则",baseline.macro);
  if(job.result) scoreBar("入选方案",job.result.macro);
  for(const a of ablations) scoreBar("移除"+a.removed,a.macro,-a.delta);
  side.append(element("p","","种子 "+job.seed+" · 合成记录只用于验证字段规则。真实文本上的效果待验证。"));
  grid.append(branch,side);section.append(grid);
}
