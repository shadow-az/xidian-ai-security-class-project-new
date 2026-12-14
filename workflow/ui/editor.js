"use strict";

let workspaceBook;
let editorRequest = 0;
let chapterKey = "";
let jumpParagraph = 0;
const editorUrl = id => "/api/runs/" + encodeURIComponent(id) + "/editor";
const hanCount = text => (text.match(/\p{Script=Han}/gu) || []).length;
const wordCount = text => (text.replace(/\[\d+\]/g,"").match(/[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*/g)||[]).length;
const lengthLabel = text => hanCount(text) ? hanCount(text)+" 汉字" : wordCount(text)+" words";
const citeNumbers = text => [...new Set([...text.matchAll(/\[(\d+)\]/g)].map(m=>Number(m[1])))];

function manuscript(book,version) {
  const title=version.title ?? book.initial_title ?? book.title;
  const en=version.language==="en" || !hanCount(title);
  const lines = ["# " + title,en?"## Abstract":"## 摘要",version.abstract ?? book.initial_abstract ?? book.abstract,
    (en?"**Keywords** ":"**关键词** ") + (version.keywords ?? book.initial_keywords ?? book.keywords).join(en?", ":"、")];
  Object.entries(version.section_titles || book.sections).forEach(([key,title],i)=>{
    lines.push("## " + (i+1) + " " + title,version.chapters[key]);
    const results = version.results ?? book.initial_results ?? book.results;
    if (key==="evaluation" && results) lines.push(en?"## Results":"### 实验结果",results,version.supplement?.text||"");
  });
  const extra = version.enhancement || {};
  if (extra.analysis) lines.push("## Supplementary Analysis",extra.analysis);
  for (const chart of extra.charts || []) {
    lines.push("### "+chart.title,chart.caption,
      ["| Condition | "+Object.keys(chart.series).join(" | ")+" |",
       "| --- |"+Object.keys(chart.series).map(()=>" --- |").join(""),
       ...chart.labels.map((name,i)=>"| "+name+" | "+Object.values(chart.series).map(v=>v[i].toFixed(3)).join(" | ")+" |")].join("\n"));
  }
  if (extra.appendix) {
    if (extra.appendix.startsWith("Appendix A.")) lines.push(extra.appendix.replace(/^Appendix [A-Z]\. /gm,"## $&"));
    else lines.push("## Appendix A. Supporting Details",extra.appendix);
  }
  const used = citeNumbers(lines.join("\n")).filter(n=>book.sources[n]).sort((a,b)=>a-b);
  lines.push(en?"## References":"## 参考文献");
  for (const n of used) {
    const ref = book.sources[n];
    const line="["+n+"] "+[ref.title,ref.local_source,ref.locator,ref.url].filter(Boolean).join(" · ");
    lines.push(en?line.replace(" 等."," et al.").replace(/第\s*(\d+)\s*页/,"p. $1"):line);
  }
  return lines.join("\n\n")+"\n";
}

function downloadVersion(book,index) {
  downloadText("论文-V"+(index+1)+".md",manuscript(book,book.versions[index]),"text/markdown");
}

function actionButton(label,handler,primary=false) {
  const button = element("button","button "+(primary?"primary":"secondary"),label);
  button.type = "button";
  button.onclick = handler;
  return button;
}

function selectOptions(options,value,label) {
  const select = element("select");
  select.setAttribute("aria-label",label);
  for (const [key,name] of Object.entries(options)) select.add(new Option(name,key));
  select.value = value;
  return select;
}

function checkedLabel(name,checked,value) {
  const label = element("label","check-field");
  const input = element("input");
  input.type = "checkbox";
  input.value = value;
  input.checked = checked;
  label.append(input,element("span","",name));
  return label;
}

function excerptList(book,ids) {
  const box = element("div","excerpt-list");
  for (const id of ids) {
    const item = book.sources[id];
    if (!item) continue;
    const details = element("details");
    details.append(element("summary","", "["+id+"] "+(item.local_source || item.title)+" "+(item.locator || "")));
    addPDF(details,item);
    if (/^https?:\/\//i.test(item.url)) {
      const a = element("a","","查看来源 ↗");
      a.href = item.url;
      a.target = "_blank";
      details.append(a);
    }
    details.append(element("p","",item.excerpt));
    box.append(details);
  }
  return box;
}

async function openEditor(id) {
  const requestId = ++editorRequest;
  const box = byId("editor");
  box.textContent = "正在读取项目…";
  try {
    const data = await request(editorUrl(id));
    if (requestId !== editorRequest || state?.id !== id || box.hidden) return;
    if (workspaceBook?.id !== id) chapterKey = Object.keys(data.suggestions)[0] || "";
    workspaceBook = {id,data};
    paintEditor();
  } catch (error) {
    if (requestId===editorRequest) box.textContent = error.message;
  }
}

async function updateEditor(payload) {
  const current = workspaceBook;
  if (current.busy) return;
  const area = byId("editor");
  current.busy = true;
  area.inert = true;
  const msg = byId("editor-status");
  msg.textContent = ["review","expand"].includes(payload.action) ? "百炼正在处理，完成后将保存到本项目…" : "正在保存…";
  try {
    const data = await postJson(editorUrl(current.id),{...payload,revision:current.data.revision});
    if (workspaceBook !== current || state?.id !== current.id || area.hidden) return;
    current.data = data;
    paintEditor();
    byId("editor-status").textContent = "已保存";
  } catch(error) {
    msg.textContent = error.message;
  } finally {
    current.busy = false;
    area.inert = false;
  }
}

function paintEditor() {
  const book = workspaceBook.data;
  const run = recentRuns.find(r=>r.id===workspaceBook.id);
  const latest = book.versions.at(-1);
  if (run && latest) {
    run.manuscript = {number:book.versions.length,title:book.title,date:latest.date,label:latest.label,
      typeset:book.typeset?.[book.versions.length]?.includes("pdf")};
    byId("subtitle").textContent = projectCaption(run);
  }
  const area = byId("editor");
  const status = element("span","","");
  status.id = "editor-status";
  status.setAttribute("role","status");
  const header = element("div","tool-row editor-tabs");
  for (const key of ["basis","chapters","versions","review"]) header.append(route(key,null,key===page?"current":""));
  header.append(status);
  area.replaceChildren(header);
  if (page==="basis") return basisPage(area,book);
  if (!book.versions.length) {
    area.append(route("progress","先生成论文 →","button primary"));
    return;
  }
  if (!book.sections[chapterKey]) chapterKey = Object.keys(book.sections)[0];
  if (page==="chapters") chapterPage(area,book);
  if (page==="versions") versionPage(area,book);
  if (page==="review") reviewPage(area,book);
}

function basisPage(area,book) {
  const bar = element("div","tool-row");
  const filter = element("input");
  filter.type = "search";
  filter.placeholder = "搜索判断、文件名或来源";
  const select = selectOptions({"":"全部章节",...book.sections,none:"未分配",hidden:"已移除"},"","章节筛选");
  const list = element("div","note-list");
  bar.append(filter,select,actionButton("添加依据",()=>editNote(book),true));
  area.append(bar,list);
  function render() {
    list.replaceChildren();
    for (const [key,note] of Object.entries(book.items)) {
      if (Boolean(note.hidden)!==(select.value==="hidden")) continue;
      if (select.value==="none" && note.sections.length) continue;
      if (book.sections[select.value] && !note.sections.includes(select.value)) continue;
      const search = [note.text,note.origin,...note.refs.map(n=>book.sources[n]?.local_source || book.sources[n]?.title)].join(" ");
      if (!search.toLowerCase().includes(filter.value.toLowerCase().trim())) continue;
      const item = element("section","panel");
      const top = element("div","tool-row");
      top.append(element("span","tag",note.origin),element("small","",note.sections.map(s=>book.sections[s]).join("、") || "未分配"));
      const used = Object.entries(book.versions.at(-1)?.chapters || {}).filter(([,body])=>note.refs.every(n=>citeNumbers(body).includes(n)));
      top.append(element("small","",used.length ? "同源引用 · "+used.map(([s])=>book.sections[s]).join("、") : "尚无同源引用"));
      item.append(top,element("p","",note.text),excerptList(book,note.refs));
      const actions = element("div","tool-row");
      if (!note.hidden) actions.append(actionButton("编辑与分配",()=>editNote(book,key)));
      actions.append(actionButton(note.hidden?"恢复":"移除",()=>updateEditor({action:"note",key,note:{...note,hidden:!note.hidden}})));
      item.append(actions);
      list.append(item);
    }
    if (!list.children.length) list.append(element("p","panel","没有匹配的依据。可手动关联检索证据，或先进行资料问答和文献分析。"));
  }
  filter.oninput = select.onchange = render;
  render();
}

function editNote(book,key) {
  const note = book.items[key] || {refs:[],sections:[],text:""};
  const dialog = byId("preview");
  byId("preview-title").textContent = "写作依据与章节分配";
  const body = byId("preview-body");
  const field = element("textarea","note-text");
  field.value = note.text;
  field.placeholder = "填写有文献支持的判断";
  field.maxLength = 1200;
  const targets = element("div","tool-row");
  for (const [s,title] of Object.entries(book.sections)) targets.append(checkedLabel(title,note.sections.includes(s),s));
  const docs = element("div","note-refs");
  for (const [n,ref] of Object.entries(book.sources)) {
    const label = checkedLabel("["+n+"] "+(ref.local_source||ref.title)+" "+(ref.locator||""),note.refs.includes(Number(n)),n);
    label.querySelector("input").disabled = Boolean(key && note.origin!=="手动添加");
    docs.append(label);
  }
  const selected = box => [...box.querySelectorAll("input:checked")].map(i=>i.value);
  const feedback = element("p","message","请填写判断并至少选择一条证据。");
  feedback.hidden = true;
  const save = actionButton("保存依据",()=>{
    if (!field.value.trim() || !selected(docs).length) { feedback.hidden=false; return; }
    dialog.close();
    updateEditor({action:"note",key,note:{text:field.value,refs:selected(docs).map(Number),sections:selected(targets)}});
  },true);
  body.replaceChildren(field,element("h3","","用于以下章节的 AI 扩写"),targets,element("h3","","关联原文"),docs,feedback,save);
  if (note.original) body.prepend(element("small","","原判断 · "+note.original));
  dialog.showModal();
}

function enhancementPanel(book, section, dirty) {
  const panel = element("details","panel research-enhance");
  const summary = element("summary","","研究内容增强");
  summary.append(element("small","","知识库证据 · 实验分析 · 科研图表 · 附录"));
  const content = element("div");
  panel.append(summary,content);
  panel.ontoggle = async () => {
    if (!panel.open || content.childNodes.length) return;
    content.textContent = "正在核对知识库与实验明细…";
    try {
      const url = editorUrl(workspaceBook.id)+"/enhance?revision="+book.revision+"&section="+encodeURIComponent(section);
      const data = await request(url);
      const cards = element("div","enhance-grid");
      const status = element("small","","证据分配到当前章节，其他内容存为新版本。确认后可用下方英文扩写，无需重复生成。");
      const selected = () => [...cards.querySelectorAll("input:checked")].map(el=>el.value);
      const save = actionButton("应用所选增强",()=>{
        if (dirty()) {
          status.textContent = "正文仍有未保存的修改，请先保存为新版本。";
          return;
        }
        updateEditor({action:"enhance",section,selected:selected(),digest:data.digest});
      },true);
      function card(key,title,hint,preview) {
        const box = element("section");
        const label = checkedLabel(title,Boolean(preview),key);
        label.querySelector("input").disabled = !preview;
        box.append(label,element("small","",hint));
        if (preview) {
          const more = element("details");
          more.append(element("summary","","预览内容"),preview);
          box.append(more);
        }
        cards.append(box);
      }
      const count = data.evidence.length;
      card("evidence","自动补充知识库证据",count?book.sections[section]+" · "+count+" 条相关原文":"暂无新的匹配片段",
        count?excerptList(book,data.evidence):null);
      const empty = "暂无可核验的实验，请先完成交叉实验或回填结果。";
      card("analysis","实验数据深度分析",data.analysis?"比较指标差异，说明适用范围":empty,
        data.analysis?element("p","",data.analysis):null);
      const gallery = element("div");
      for (const chart of data.charts) {
        gallery.append(element("strong","",chart.title));
        for (const [name,values] of Object.entries(chart.series)) {
          gallery.append(element("p","",name));
          values.forEach((v,i)=>{
            const row = element("div","enhance-bar");
            const bar = element("progress");
            bar.value = v;
            row.append(element("span","",chart.labels[i]),bar,element("span","",v.toFixed(3)));
            gallery.append(row);
          });
        }
        gallery.append(element("small","",chart.caption));
      }
      card("charts","科研图表自动生成",data.charts.length?data.charts.length+" 张图 · 随正式论文导出":empty,
        data.charts.length?gallery:null);
      card("appendix","附录自动扩充",data.appendix?(data.analysis?"分组结果与计算口径":"各章节引用索引"):"暂无实验或正文引用",
        data.appendix?element("p","",data.appendix):null);
      const footer = element("div","tool-row");
      cards.onchange = ()=>{save.disabled = !selected().length;};
      cards.onchange();
      footer.append(save,status);
      content.replaceChildren(cards,footer);
      if (data.warning) content.prepend(element("p","message",data.warning));
    } catch(error) {content.textContent = error.message;}
  };
  return panel;
}

function chapterPage(area,book) {
  const latest = book.versions.at(-1);
  const original = latest.chapters[chapterKey];
  const proposal = book.suggestions[chapterKey];
  let preview = Boolean(proposal && !jumpParagraph);
  const layout = element("div","chapter-layout");
  const doc = element("section","panel");
  const side = element("aside","panel");
  const bar = element("div","tool-row");
  const select = selectOptions(book.sections,chapterKey,"章节");
  const count = element("small");
  const field = element("textarea","chapter-text");
  field.setAttribute("aria-label","章节正文");
  field.value = preview ? proposal.text : original;
  const warning = element("p","message");
  const info = element("p","pending-copy");
  const swap = actionButton("",()=>{
    drafts[Number(preview)] = field.value;
    preview = !preview;
    field.value = drafts[Number(preview)];
    recount();
  });
  const drafts = [original,proposal?.text];
  const save = actionButton("保存为新版本",()=>updateEditor({action:"edit",section:chapterKey,text:field.value}),true);
  function recount() {
    const cited = new Set(citeNumbers(field.value));
    const missing = citeNumbers(original).filter(n=>!cited.has(n));
    warning.hidden = !missing.length;
    warning.textContent = missing.length ? "当前编辑稿缺少原文引用 "+missing.map(n=>"["+n+"]").join("、")+"，请核对相应论述。" : "";
    swap.textContent = preview ? "使用原文编辑" : "切回候选稿";
    info.textContent = preview ? "AI 候选稿 · 目标 "+proposal.target+" 英文词，请核对引用及待验证实验的表述。" : "正在编辑当前版本，AI 候选稿仍可查看。";
    count.textContent = lengthLabel(field.value)+" · 原文 "+lengthLabel(original);
    save.disabled = field.value.trim()===original || !field.value.trim();
  }
  field.oninput = recount;
  recount();
  select.onchange = () => { chapterKey=select.value; paintEditor(); };
  bar.append(select,element("span","tag","V"+book.versions.length),count);
  doc.append(bar);
  if (proposal) {
    bar.append(swap);
    doc.append(info);
  }
  doc.append(warning);
  const baseline = element("details","before-copy");
  baseline.append(element("summary","","对照当前版本"),element("p","",original));
  doc.append(field,baseline,save,route("paper","查看全文 →"));
  const target = element("input");
  target.type = "number";
  target.required = true;
  target.min = 100;
  target.max = 4500;
  target.value = proposal?.target || Math.min(4500,Math.max(400,wordCount(original)+200));
  const prompt = element("textarea");
  prompt.placeholder = "例如：增加反例，保留对照条件";
  prompt.maxLength = 600;
  prompt.value = proposal?.prompt || "";
  const label = element("label","","目标英文词数");
  label.append(target);
  const generate = actionButton("英文扩写当前章节",()=>{
    if (target.reportValidity()) updateEditor({action:"expand",section:chapterKey,target:Number(target.value),prompt:prompt.value});
  },true);
  side.append(element("h2","","章节设置"),label,prompt,generate,
    element("small","","基于已保存版本调用百炼，重新生成会替换候选稿。"),route("basis","分配写作依据 →"));
  const notes = Object.values(book.items).filter(n=>!n.hidden && n.sections.includes(chapterKey));
  for (const note of notes) side.append(element("p","",note.text));
  const ids = [...new Set([...notes.flatMap(n=>n.refs),...citeNumbers(original)])];
  side.append(element("h3","","参考证据"),excerptList(book,ids.length?ids:Object.keys(book.sources).slice(0,8)));
  layout.append(doc,side);
  area.append(enhancementPanel(book,chapterKey,()=>field.value!==(preview?proposal.text:original) ||
    drafts[0]!==original || drafts[1]!==proposal?.text),layout);
  if (jumpParagraph) {
    field.value = original;
    recount();
    const parts = original.split("\n\n");
    const start = parts.slice(0,jumpParagraph-1).reduce((n,p)=>n+p.length+2,0);
    field.focus();
    field.setSelectionRange(start,start+(parts[jumpParagraph-1]?.length||0));
    jumpParagraph=0;
  }
}

function versionPage(area,book) {
  const versions = book.versions;
  const labels = Object.fromEntries(versions.map((v,i)=>[i,"V"+(i+1)+" · "+v.label]));
  const bar = element("div","tool-row");
  const left = selectOptions(labels,Math.max(0,versions.length-2),"对照版本");
  const right = selectOptions(labels,versions.length-1,"目标版本");
  const compare = element("div","versions-grid");
  const restore = actionButton("将右侧版本恢复为新版",()=>updateEditor({action:"restore",index:Number(right.value)}));
  bar.append(left,element("span","","对比"),right,restore);
  area.append(bar,compare);
  function paint() {
    compare.replaceChildren();
    restore.disabled = right.value===String(versions.length-1);
    for (const select of [left,right]) {
      const version = versions[select.value];
      const panel = element("section","panel");
      panel.append(element("h2","",labels[select.value]),element("p","",dateText(version.date)+" · "+lengthLabel(Object.values(version.chapters).join(""))),
        actionButton("下载 Markdown",()=>downloadVersion(book,Number(select.value))));
      const number = Number(select.value)+1;
      for (const fmt of book.typeset?.[number] || []) {
        const link = element("a","button secondary",fmt==="pdf"?"下载定稿 PDF":"下载 LaTeX");
        link.href = "/api/runs/"+encodeURIComponent(workspaceBook.id)+"/versions/"+number+"/typeset/"+fmt;
        panel.append(link);
      }
      const abstract = element("details","before-copy");
      abstract.open = versions[left.value].abstract !== versions[right.value].abstract;
      abstract.append(element("summary","",abstract.open?"摘要 · 已变更":"摘要"),element("p","",version.abstract ?? book.initial_abstract ?? book.abstract));
      panel.append(abstract);
      for (const [key,title] of Object.entries(book.sections)) {
        const part = element("details","before-copy");
        const diff = versions[left.value].chapters[key]!==versions[right.value].chapters[key];
        part.open = diff;
        part.append(element("summary","",(version.section_titles?.[key] || title)+(diff?" · 已变更":"")),element("p","",version.chapters[key]));
        panel.append(part);
      }
      const result = element("details","before-copy");
      const results=v=>[v.results ?? book.initial_results,v.supplement?.text,v.enhancement?.analysis,
        ...((v.enhancement?.charts||[]).map(c=>c.title+" · "+c.caption)),v.enhancement?.appendix].filter(Boolean).join("\n\n");
      result.open = results(versions[left.value]) !== results(versions[right.value]);
      result.append(element("summary","","实验结果"+(result.open?" · 已变更":"")),element("p","",results(version)));
      panel.append(result);
      compare.append(panel);
    }
  }
  left.onchange = right.onchange = paint;
  paint();
}

function reviewPage(area,book) {
  const version = book.versions.length;
  const id = workspaceBook.id;
  const url = "/api/runs/"+encodeURIComponent(id)+"/review";
  const panel = element("section","panel review-panel");
  const top = element("div","tool-row");
  const button=actionButton("用百炼审阅全文",()=>watch(true),true);
  const status=element("span");
  status.setAttribute("role","status");
  top.append(element("h2","","V"+version+" · 全文审稿"),button,status);
  panel.append(top,element("p","", "保存后自动检查正文引用与待验证表述。AI 会审阅已保存的全文、方案和引用片段，建议需人工复核。"));
  area.append(panel);
  const live=()=>panel.isConnected && page==="review" && state?.id===id;
  async function watch(start=false,waiting=false) {
    if (!live()) return;
    button.disabled=true;
    if (start) status.textContent="正在提交审稿…";
    try {
      const task=await (start?postJson(url,{version}):request(url));
      if (!live()) return;
      if (task.status==="running") {
        status.textContent="V"+task.version+" 后台审稿中，可切换页面，结果自动保存。";
        if (task.version===version) panel.querySelector(".review-empty")?.remove();
        setTimeout(()=>watch(false,true),2000);
        return;
      }
      if (task.status==="done" && (waiting || book.reviews[task.version]?.date!==task.date)) {
        const fresh=await request(editorUrl(id));
        if (!live()) return;
        if (!fresh.reviews[task.version]) throw new Error("结果尚未读到，请刷新审稿页。");
        workspaceBook.data=fresh;
        paintEditor();
        return;
      }
      if (task.status==="failed") status.textContent="V"+task.version+" · "+task.message;
      if (waiting && task.status==="idle") status.textContent="后台任务已中断，请重新审稿。";
      button.disabled=false;
    } catch(error) {
      status.textContent=error.message;
      button.disabled=false;
    }
  }
  watch();
  const reviews=Object.keys(book.reviews).map(Number).filter(n=>n!==version && book.versions[n-1]).sort((a,b)=>b-a);
  for (const n of [0,version,...reviews]) {
    const result=book.reviews[n];
    const items=n?result?.issues:book.checks;
    const label=n?"AI 审稿 · V"+n:"规则检查";
    if (!items) { panel.append(element("p","review-empty","当前版本尚无已保存的 AI 审稿意见。")); continue; }
    panel.append(element("h3","",label+" · "+items.length+" 条提示"+(n?" · "+dateText(result.date):"")));
    if (n && !items.length) panel.append(element("p","","审稿已完成，模型未提出具体修改意见。"));
    for (const item of items) {
      const box = element("section","review-item");
      const original = book.versions[(n||version)-1].chapters[item.section]?.split("\n\n")[item.paragraph-1];
      const go = route("chapters","定位并修改 →");
      go.onclick = () => {chapterKey=item.section; jumpParagraph=item.paragraph;};
      box.append(element("strong","",(book.sections[item.section]||item.section)+" · 第 "+item.paragraph+" 段 · "+item.kind),
        element("blockquote","",original||"原段落无法定位"),element("p","",item.suggestion));
      if (original && (!n || n===version)) box.append(go);
      panel.append(box);
    }
  }
}
