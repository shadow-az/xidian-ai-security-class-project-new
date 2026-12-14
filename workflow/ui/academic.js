"use strict";

// Actions use the same optimistic revision check as chapter edits and experiment write-back.
function academicPanel(parent, heading, help, id, revision, refresh=readProject) {
  const panel=element("section","panel academic-tools");
  const bar=element("div","tool-row");
  const status=element("p","academic-feedback");
  status.setAttribute("role","status");
  bar.append(element("h2","",heading));
  panel.append(bar,element("p","academic-help",help),status);
  parent.append(panel);
  async function run(payload) {
    if(panel.inert) return;
    panel.inert=true;
    status.textContent=["polish","gaps"].includes(payload.action)?"百炼正在处理，原稿会保留…":"正在保存…";
    try {
      await postJson(editorUrl(id),{revision,...payload});
      if(panel.isConnected && state?.id===id && !parent.hidden) await refresh();
    } catch(error) {status.textContent=error.message;}
    finally {panel.inert=false;}
  }
  return {panel,bar,status,run};
}

function gapTools(box,book,id) {
  const items=book.opportunities||[];
  const {panel,bar,run}=academicPanel(box,"研究空白与拟议贡献",
    "判断范围限于已检索的片段。将候选思路分配给引言和讨论后，可在分章节扩写时使用。",id,book.revision);
  bar.append(actionButton(items.length?"重新分析 · 百炼":"分析文献与创新点 · 百炼",()=>run({action:"gaps"}),!items.length));
  const grid=element("div","academic-gaps");
  for(const item of items) {
    const block=element("article");
    block.lang="en";
    for(const [name,key] of [["Prior work","prior_work"],["Open question","gap"],["Proposed contribution","contribution"],["Test","test"]]) {
      block.append(element("strong","",name),element("p","",item[key]));
    }
    const text=[item.gap,item.contribution,item.test].join(" ");
    const used=Object.values(book.items).some(n=>!n.hidden && n.text===text);
    const select=actionButton(used?"已加入写作依据":"用于引言与讨论",()=>run({action:"note",note:{
      text,refs:item.refs,sections:["introduction","discussion"].filter(s=>book.sections[s])}}));
    select.disabled=used;
    block.append(excerptList(book,item.refs),select);
    grid.append(block);
  }
  if(items.length) panel.append(grid);
}

function followupTools(area,id,data) {
  const extra=data.followup;
  if(!extra?.relevant && !extra?.tests?.length) return null;
  const {panel,bar,run}=academicPanel(area,"补充实验建议",
    extra.relevant?"针对当前配对实验及论文已采纳的记录。填入建议后仍需单独启动模型实验。":"以下验证方法来自研究空白分析，尚未执行。内置的职责偏移案例只适用于交接任务。",
    id,data.revision,()=>openLab(id,data.job?.id||""));
  const list=element("ul");
  for(const note of extra.relevant?extra.notes:extra.tests) list.append(element("li","",note));
  panel.append(list);
  if(!extra.relevant) return null;
  if(extra.tests?.length) {
    const tests=element("details");
    tests.append(element("summary","","研究方案中的验证方法 · 待验证"));
    for(const test of extra.tests) tests.append(element("p","",test));
    panel.append(tests);
  }
  const fill=actionButton("填入推荐对照设置",()=>{});
  if(!data.job?.active) bar.append(fill);
  const probe=element("div","probe");
  probe.append(element("strong","","英文触发条件对照"),
    element("p","","对 16 对合成短语比较逐字匹配与固定同义词表。只在本机运行，不调用模型。"));
  panel.append(probe);
  if(!extra.supplement) {
    probe.append(actionButton("运行离线对照",()=>run({action:"supplement"}),true));
  } else {
    const experiment=extra.supplement;
    const results=element("div","probe-results");
    for(const row of experiment.scores) {
      results.append(element("div","",(row.rule==="exact"?"逐字匹配":"词表归一")+"　"+
        row.correct+"/"+experiment.rows.length+" 正确 · 误报 "+row.false_alarms+" · 漏报 "+row.missed));
    }
    const raw=element("details");
    raw.append(element("summary","","查看逐例结果"));
    for(const row of experiment.rows) raw.append(element("p","",row.original+" → "+row.received+
        "　参考 / 逐字 / 词表　"+[row.changed,row.exact,row.normalized].map(v=>v?"变化":"等价").join(" / ")));
    probe.append(results,raw);
    if(extra.applied) probe.append(route("paper","已回填，查看论文 →"));
    else if(data.version) probe.append(actionButton("回填为论文新版本",()=>run({action:"apply_supplement"}),true));
    else probe.append(route("progress","生成论文后可回填 →"));
  }
  return fill;
}

function paperTools(box,doc,book,id) {
  const index=book.versions.length;
  const preview=book.english_candidate?.base===index ? book.english_candidate.fields : null;
  const {panel,bar,status,run}=academicPanel(box,(book.english?"English manuscript":"英文写作与导出")+" · V"+index,
    book.english?"正式导出使用当前保存版本，合并同一文献的页码引用。请核对作者、出处和实验范围。":
    "当前为历史稿。先将全文转为英文并核对，再导出候选稿或采纳为新版本。",id,book.revision);
  const root="/api/runs/"+encodeURIComponent(id)+"/publication/";
  const url=fmt=>root+fmt+"?revision="+book.revision;
  const figures=book.figures||[];
  const author=element("input"),affiliation=element("input");
  if((preview || book.english) && !book.publication_error) {
    const metadata=element("details","byline");
    metadata.append(element("summary","","导出署名 · 留空生成匿名稿"));
    const fields=element("div","tool-row");
    for(const [title,input] of [["Authors",author],["Affiliation",affiliation]]) {
      const label=element("label","",title);
      input.maxLength=240;
      input.placeholder=title==="Authors"?"英文姓名":"英文单位";
      label.append(input);
      fields.append(label);
    }
    metadata.append(fields);
    panel.append(metadata);
  }
  if(book.english) {doc.lang="en";doc.classList.add("english-paper");}
  if (book.typeset?.[index]?.includes("pdf")) {
    panel.append(element("small","","署名留空时，PDF 和 LaTeX 下载已排版定稿。填写署名或导出 Word 将使用通用模板重新排版。"));
  }
  async function download(fmt,candidate) {
    status.textContent="正在排版…";
    try {
      const response=await fetch(url(fmt)+(candidate?"&candidate=true":""),{
        method:"POST",headers:{"Content-Type":"application/json"},
        body:JSON.stringify({author:author.value,affiliation:affiliation.value})});
      if(!response.ok) throw new Error((await response.json()).detail);
      const anchor=element("a");
      anchor.href=URL.createObjectURL(await response.blob());
      anchor.download="paper-"+(candidate?"candidate":"V"+index)+"."+fmt;
      anchor.click();
      setTimeout(()=>URL.revokeObjectURL(anchor.href),30000);
      status.textContent="文件已生成。";
    } catch(err) {status.textContent=err.message;}
  }
  function exports(target,candidate) {
    for(const [ext,label] of [["docx","Word"],["pdf","PDF"],["zip","LaTeX ZIP"]]) {
      target.append(actionButton(label,()=>download(ext,candidate)));
    }
  }
  if(book.publication_error) status.textContent=book.publication_error;
  else if(book.english) exports(bar,false);
  bar.append(actionButton(preview?"重新润色 · 百炼":book.english?"全文英文润色 · 百炼":"翻译并润色 · 百炼",()=>run({action:"polish"}),true));
  if(preview) {
    const actions=element("div","tool-row candidate-bar");
    actions.append(element("strong","","英文候选稿"),actionButton("核对全文",()=>{
      const body=byId("preview-body");
      body.replaceChildren();
      byId("preview-title").textContent="英文候选稿 · 对照 V"+index;
      const old=book.versions.at(-1);
      for(const key of ["title","abstract","keywords",...Object.keys(old.chapters),"results"]) {
        const part=element("section","candidate-pair");
        const before=element("details");
        const original=old.chapters[key]??book[key];
        before.append(element("summary","","对照原文"),element("p","",Array.isArray(original)?original.join(", "):original));
        part.append(element("h3","",book.sections[key]||key),element("p","",Array.isArray(preview[key])?preview[key].join(", "):preview[key]),before);
        body.append(part);
      }
      byId("preview").showModal();
    }));
    if(!book.publication_error) exports(actions,true);
    actions.append(actionButton("采纳为 V"+(index+1),()=>run({action:"accept_english"}),true));
    panel.append(actions);
  }
  if(figures.length) {
    const gallery=element("details","publication-gallery");
    gallery.append(element("summary","","查看论文图表 · "+figures.length+" 张图"+(book.statistics?" · 1 张表":"")));
    const picker=element("div","tool-row");
    const select=selectOptions(Object.fromEntries(figures.map((fig,i)=>[i,"Fig. "+(i+1)+"  "+fig.title])),0,"选择图表");
    const img=element("img");
    const caption=element("p");
    const link=element("a","button secondary","下载 PNG");
    function load() {
      const i=Number(select.value);
      img.style.visibility="hidden";
      caption.textContent="正在生成图表…";
      img.onload=()=>{
        img.style.visibility="visible";
        caption.textContent="Figure "+(i+1)+". "+figures[i].caption;
      };
      img.onerror=()=>{caption.textContent="图表生成失败，请刷新当前稿件后重试。";};
      img.alt=figures[i].title;
      img.src=link.href=url("png")+"&figure="+i;
      link.download="Figure-"+(i+1)+".png";
    }
    select.onchange=load;
    gallery.ontoggle=()=>{if(gallery.open && !img.src) load();};
    picker.append(select,link);
    gallery.append(picker,img,caption);
    if(book.statistics) {
      const wrapper=element("div","stat-scroll");
      const table=element("table");
      table.append(element("caption","","Table 1. "+book.statistics.caption));
      [book.statistics.columns,...book.statistics.rows].forEach((row,i)=>{
        const tr=element("tr");
        for(const cell of row) tr.append(element(i?"td":"th","",cell));
        table.append(tr);
      });
      wrapper.append(table);
      gallery.append(wrapper);
    }
    panel.append(gallery);
  }
}
