"use strict";

let recentRuns = [];
let libraryFiles = [];
let page = "home";
let requestedCitation = null;
const pages = {
  home: ["工作台", "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z"],
  runs: ["我的项目", "M3 6a2 2 0 0 1 2-2h5l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6z M3 10h18"],
  prepare: ["研究准备", "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z"],
  search: ["文献检索", "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6"],
  library: ["资料库", "M4 4v16 M8 4v16 M12 4v16 M16 4l5 16"],
  evidence: ["证据知识库", "M3 5a9 3 0 1 0 18 0 9 3 0 1 0-18 0v14a9 3 0 0 0 18 0V5 M3 12a9 3 0 0 0 18 0"],
  qa: ["资料问答", "M5 3h14q2 0 2 2v11q0 2-2 2H9l-6 4V5q0-2 2-2 M8 9h8 M8 13h5"],
  graph: ["知识图谱", "M10 5a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M2 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M16 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M7 14l4-6m3 0 4 7M8 17l8 1"],
  compare: ["智能文献对比", "M3 4h18v16H3z M3 9h18 M3 14h18 M9 4v16 M15 4v16"],
  proposal: ["研究方案", "M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h4"],
  experiment: ["实验中心", "M9 3h6 M10 3v7L4 20q0 1 2 1h12q2 0 2-1l-6-10V3 M8 14h8"],
  basis: ["写作依据库","M5 3h14v18l-7-5-7 5z"],
  paper: ["论文写作", "M20 13v6q0 2-2 2H5q-2 0-2-2V6q0-2 2-2h6 M9 15l1-4 9-9 3 3-9 9z"],
  chapters: ["分章节扩写","M4 4h16M4 10h10M4 16h6M13 17l6-6 3 3-6 6-4 1z"],
  versions: ["论文版本","M6 4h14v14H6z M3 7v14h14 M10 9h6 M10 13h4"],
  review: ["论文审稿","M4 3h16v18H4z M8 8h8 M8 14l3 3 5-6"],
  citations: ["引用核查", "M12 2l8 3v7q0 6-8 10-8-4-8-10V5z M8 12l3 3 5-6"],
  progress: ["运行进度", "M3 11a9 9 0 1 1 3 8 M3 5v6h6 M12 7v5l3 2"],
  settings: ["系统配置", "M3 7h4m4 0h10 M3 17h10m4 0h4 M7 5h4v4H7z M13 15h4v4h-4z"],
  import: ["采集资料"], check: ["筛选与运行"], cpu:["Docker CPU 实验"], tree:["实验树与消融"]
};

function icon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(svg.namespaceURI, "path");
  line.setAttribute("d", pages[path]?.[1] || path);
  svg.append(line);
  return svg;
}

function route(key, text, style = "") {
  const link = element("a", style, text || pages[key][0]);
  link.href = "#" + key;
  return link;
}

function openRun(id) {
  choose(id);
  location.hash = "progress";
  window.scrollTo(0, 0);
}

const projectCode = id => id.startsWith("web-") ? id.slice(4,12) : id;
const versionRun = () => location.hash.match(/^#versions\/([a-zA-Z0-9_-]+)$/)?.[1];
function projectCaption(run) {
  const m = run.manuscript;
  return [projectCode(run.id),m?.title || run.topic,m && "V"+m.number,m?.typeset && "PDF 定稿",
    dateText(m?.date || run.updated_at)].filter(Boolean).join(" · ");
}

function renderHistory() {
  const box = byId("history");
  box.replaceChildren();
  const term = byId("filter-runs").value.trim().toLowerCase();
  const items = page === "home" ? recentRuns.slice(0, 4) : recentRuns.filter(run =>
    [run.topic,run.id,projectCaption(run),run.manuscript?.label,run.source,run.writing_model]
      .join(" ").toLowerCase().includes(term));
  for (const run of items) {
    const m = run.manuscript;
    const entry = element("div","project-entry");
    const row = element("button", "project-row");
    row.dataset.run = run.id;
    row.title = [run.topic,run.id,m?.title,m?.label].filter(Boolean).join("\n");
    const label = element("span", "row-title");
    const type = run.has_experiment ? "含对照实验" : run.source;
    label.append(element("strong", "", m?.title || run.topic),
      element("small","",[projectCode(run.id),dateText(m?.date || run.updated_at),
        m?.label,run.writing_model && "生成模型 "+run.writing_model,type,run.counts.evidence+" 条资料",
        run.qa_count && run.qa_count+" 条问答"].filter(Boolean).join(" · ")));
    const done = run.steps.filter(step => step.status === "done").length;
    const status = run.steps.find(s => ["failed","interrupted"].includes(s.status));
    const tag = element("span", "tag", run.active ? "运行中" : status ? statusLabel[status.status] :
      ["待整理","资料已整理","已检索","已有方案","已有论文"][done]);
    tag.dataset.done = done === 4;
    row.append(icon("runs"),label);
    if (!m || run.active || status) row.append(tag);
    if (m?.typeset) row.append(element("span","tag typeset-tag","PDF 定稿"));
    row.onclick = () => openRun(run.id);
    entry.append(row);
    if (m) {
      const link=element("a","version-link","V"+m.number+" · 查看版本 →");
      link.href="#versions/"+run.id;
      link.setAttribute("aria-label",projectCode(run.id)+" 查看论文版本 V"+m.number);
      entry.append(link);
    }
    box.append(entry);
  }
  if (!items.length) box.append(element("p","empty", recentRuns.length ? "没有匹配的项目" : "新建研究后，项目会出现在这里。"));
  updateHistorySelection();
}

function addPDF(target, source) {
  if (!/\.pdf$/i.test(source.local_source)) return;
  const number = source.locator?.match(/\d+/)?.[0] || 1;
  const link = element("a", "pdf-link", "打开 PDF 第 " + number + " 页 ↗");
  link.href = "/api/library/" + encodeURIComponent(source.local_source) + "#page=" + number;
  link.target = "_blank";
  link.rel = "noopener";
  target.append(link);
  return link;
}

function renderLibrary() {
  const files = byId("files");
  files.replaceChildren();
  for (const file of libraryFiles) {
    if (!file.name.toLowerCase().includes(byId("filter-files").value.trim().toLowerCase())) continue;
    const item = element("div", "file-row");
    item.append(icon("proposal"), element("strong","",file.name), element("small","",file.kind + " · " + Math.ceil(file.bytes/1024) + " KB"));
    addPDF(item, {local_source:file.name});
    files.append(item);
  }
  if (!files.children.length) files.append(element("p","empty","没有匹配的资料"));
}

function renderDashboard() {
  const current = byId("current");
  const track = byId("track");
  current.replaceChildren();
  track.replaceChildren();
  const done = state?.steps.filter(step => step.status === "done").length || 0;
  const m = recentRuns.find(r=>r.id===state?.id)?.manuscript;
  const caption = element("div","caption",state ? "当前研究 · "+projectCode(state.id)+(m?" · V"+m.number:"") : "开始研究");
  caption.prepend(icon("runs"));
  const info = state ? [dateText(m?.date || state.updated_at) + " 更新", state.counts.evidence + " 条资料",
    state.counts.retrieved + " 条命中", state.adopted.length + " 条采纳"].join("     ·     ") : "输入研究主题，选择本地资料或检索 arXiv。";
  current.append(caption, element("h2","",m?.title || state?.topic || "创建第一个研究项目"),element("p","",info),
    route(state ? "progress" : "prepare",state ? "继续研究  →" : "新建研究  →","button primary"));
  for (const [index, [key,,title]] of stepInfo.entries()) {
    const step = state?.steps[index];
    const part = element("button","milestone",title);
    part.disabled = !state;
    part.dataset.status = step?.status || "pending";
    part.prepend(element("span","",step?.status === "done" ? "✓" : String(index+1)));
    part.append(element("small","",statusLabel[part.dataset.status]));
    part.onclick = () => {
      activeStep = key;
      renderSteps(state);
      location.hash = "progress";
    };
    track.append(part);
  }
  const tasks = byId("tasks");
  tasks.replaceChildren();
  function task(target, title, hint) {
    const action = route(target, title, "todo-link");
    action.append(element("small","",hint));
    tasks.append(action);
  }
  if (!state) task("prepare","确定研究问题","填写主题与研究重点");
  else if (done < 4) task("progress", state.active ? "查看运行进度" : "继续工作流", byId("stage-count").textContent);
  if (done >= 2) task("qa", "核对写作依据", "查看检索片段与采纳记录");
  if (done >= 3 && !state.artifacts.some(file => file.key === "experiment")) task("experiment","验证实验设计","查看配对结果或新建对照实验");
  if (done === 4) task("citations","核查正文引用","对照原文片段与页码");
  if (done < 2) task("library","浏览本地资料","查阅 PDF 与文件清单");
}

function showPage() {
  const target = versionRun();
  const key = target ? "versions" : location.hash.slice(1);
  page = Object.hasOwn(pages,key) ? key : "home";
  document.body.classList.remove("mobile-open");
  for (const link of document.querySelectorAll("#navigation a, #wizard a")) {
    const wizard = link.closest("#wizard");
    const active = link.hash === "#" + page || (["cpu","tree"].includes(page) && link.hash==="#experiment") ||
      (page === "search" && link.hash === "#import") || (!wizard && ["import","check"].includes(page) && link.hash === "#prepare");
    link.classList.toggle("selected", active);
    if (active) link.setAttribute("aria-current",wizard ? "step" : "page");
    else link.removeAttribute("aria-current");
  }
  if (target && recentRuns.length && selected!==target) {
    if (!recentRuns.some(run=>run.id===target)) {location.hash="runs";return;}
    choose(target);
    return;
  }
  if (["runs","home"].includes(page) && state) history().then(()=>{
    if (page==="home") renderDashboard();
  }).catch(error=>alertAt("run-message",error.message));
  if (["search","import"].includes(page)) {
    const kind = page === "search" ? "arxiv" : libraryFiles.length ? "library" : sourceKind();
    form.querySelector('input[value="' + kind + '"]').checked = true;
    updateSource();
  }
  if (page === "check" && !byId("topic").value.trim()) {
    byId("topic").value = byId("arxiv-description").value.trim().slice(0,160);
  }
  if (["prepare","search","import","check"].includes(page)) renderReadiness();
  if (page === "evidence") currentTab = "sources";
  if (page === "progress") currentTab = "artifacts";
  if (page === "qa" && qaSession?.id) {
    qaSession.tab = "answers";
    refreshQA(qaSession);
  }
  updateTabs();
  renderHistory();
  paintStudio();
}

function paintStudio() {
  const prep = ["prepare","import","search","check"].includes(page);
  const analysisPage = ["graph","compare"].includes(page);
  const editing = ["basis","chapters","versions","review"].includes(page);
  const cpuPage=["cpu","tree"].includes(page);
  const project = editing || analysisPage || cpuPage || ["qa","proposal","paper","citations","experiment","progress","evidence"].includes(page);
  const showOnly = (id, visible) => { byId(id).hidden = !visible; };
  document.querySelector(".workspace-body").classList.toggle("guided-page",prep || page === "qa");
  byId("heading").textContent = pages[page][0];
  byId("crumb").textContent = page === "home" ? "研究空间" : "研究空间  /  " + pages[page][0];
  const hints = {
    home: "从文献检索到论文写作，继续你的研究。",
    prepare: "先确定研究范围，再选择要分析的资料。",
    search: "搜索论文，可与资料文件夹中的文献一起使用。",
    import: "可以切换来源，分批添加资料。",
    check: "核对候选证据和检索问题，再选择运行到哪一步。",
  };
  byId("subtitle").textContent = project && state ? projectCaption(recentRuns.find(r=>r.id===state.id) || state) : hints[page] || "";
  showOnly("dashboard",page === "home");
  showOnly("overview",["home","runs"].includes(page));
  showOnly("todo",page === "home");
  showOnly("all-runs",page === "home");
  showOnly("filter-runs",page === "runs");
  byId("list-title").textContent = page === "home" ? "最近项目" : "项目与运行记录";
  showOnly("library",page === "library");
  showOnly("preferences",page === "settings");
  showOnly("preparation",prep);
  showOnly("wizard",prep);
  showOnly("research-fields",page === "prepare");
  showOnly("collection-fields",["search","import"].includes(page));
  showOnly("collection-status",["search","import"].includes(page));
  showOnly("candidate-panel",page === "check");
  document.querySelector(".launch-section").hidden = page !== "check";
  showOnly("next-actions",page !== "check");
  byId("next").href = page === "prepare" ? "#import" : "#check";
  byId("next").textContent = page === "prepare" ? "下一步，选择资料 →" : "下一步，筛选证据 →";
  showOnly("run-panel",page === "progress");
  const grid = document.querySelector(".grid");
  const qaReady = page === "qa" && state?.steps[1].status === "done";
  grid.hidden = !qaReady && !["progress","experiment","evidence"].includes(page);
  grid.classList.add("single");
  grid.classList.toggle("qa-workspace",qaReady);
  grid.querySelector(".workflow-column").hidden = !qaReady;
  grid.querySelector(".artifacts-column").hidden = page === "experiment";
  showOnly("qa-panel",qaReady);
  byId("notice").hidden = true;
  byId("reader").hidden = true;
  showOnly("analysis",analysisPage && state?.steps[1].status === "done");
  const analysisVisible = !byId("analysis").hidden;
  showOnly("new-run",!analysisVisible && !prep);
  if (analysisVisible) document.querySelector(".page-title").append(byId("analysis-bar"));
  else byId("analysis").prepend(byId("analysis-bar"));
  showOnly("editor",editing && state?.steps[1].status === "done");
  showOnly("lab",page==="experiment" && state?.steps[1].status==="done");
  showOnly("lab-tabs",page==="experiment" || cpuPage);
  for(const tab of byId("lab-tabs").children) tab.classList.toggle("current",tab.hash==="#"+page);
  showOnly("cpu",cpuPage && state?.steps[1].status==="done");
  if (!cpuPage) clearTimeout(cpuTimer);
  if (page!=="experiment") clearTimeout(labTimer);
  if (page === "home") renderDashboard();
  if (project && !state) notice("选择一个项目或创建新研究。","runs");
  else if (editing && byId("editor").hidden) notice("请先完成证据检索。","progress");
  else if (editing) openEditor(state.id);
  else if (analysisPage && byId("analysis").hidden) notice("请先完成 03 证据检索。","progress");
  else if (analysisPage) loadAnalysis(state.id);
  else if (page === "qa" && byId("qa-panel").hidden) notice("完成证据检索后即可提问。","progress");
  else if (cpuPage) {
    if (byId("cpu").hidden) notice("请先完成证据检索。","progress");
    else openCPU(state.id);
  }
  else if (page==="experiment") {
    if (byId("lab").hidden) notice("请先完成证据检索。","progress");
    else openLab(state.id);
  }
  else if (["proposal","paper","citations"].includes(page)) readProject();
}

function notice(message, target) {
  const box = byId("notice");
  box.hidden = false;
  box.replaceChildren(element("p","",message),route(target,null,"button secondary"));
}

async function readProject() {
  const box = byId("reader");
  const run = state;
  const view = page;
  const key = {paper:"paper", proposal:"draft", citations:"article"}[page];
  const file = run.artifacts.find(item => item.key === key);
  if (!file) {
    notice("当前项目还没有相应产物，可在运行进度中选择阶段。","progress");
    return;
  }
  box.hidden = false;
  box.textContent = "加载中…";
  const url = artifactUrl(run.id,key);
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error("无法打开文件");
    let text = await response.text();
    const book = view==="proposal" || run.artifacts.some(f => f.key === "article")
      ? await request(editorUrl(run.id)) : null;
    const revised = book?.versions.length > 1;
    if (book?.versions.length && view === "paper") text = manuscript(book,book.versions.at(-1));
    if (view !== page || run !== state) return;
    box.replaceChildren();
    const doc = element("article","panel manuscript");
    const side = element("aside","panel outline");
    const download = element("a","button secondary","下载" + file.title);
    download.href = url;
    if (revised && view === "paper") {
      download.textContent = "下载当前版本";
      download.onclick = event => { event.preventDefault(); downloadVersion(book,book.versions.length-1); };
    }
    side.append(download);
    if (run.adopted?.length && ["proposal","paper","citations"].includes(view)) {
      const basis = element("details","writing-basis");
      basis.append(element("summary","", "已采纳依据（" + run.adopted.length + "）"));
      for (const item of run.adopted) {
        basis.append(element("p","",item.text),element("small","",item.sources.join("、")));
      }
      side.append(basis);
    }
    if (page === "citations") {
      const article = JSON.parse(text);
      if (!article.section_titles && book) article.section_titles = book.sections;
      if (revised) {
        download.textContent = "下载初始引用数据";
        const chapters = book.versions.at(-1).chapters;
        const used = citeNumbers(Object.values(chapters).join("\n"));
        article.references = used.map(n => ({...book.sources[n],id:n,matches:[{text:book.sources[n].excerpt}]}));
        for (const [key,body] of Object.entries(chapters)) {
          article[key] = body.split(/\n\n/).map(p => ({source_ids:citeNumbers(p)}));
        }
      }
      const references = article.references || [];
      for (const ref of references) {
        const locations = [];
        for (const [section,title] of Object.entries(article.section_titles || {})) {
          article[section]?.forEach((par,index) => {
            if (par.source_ids?.includes(ref.id)) locations.push(title + "第 " + (index+1) + " 段");
          });
        }
        const entry = element("details","citation");
        entry.id = "citation-" + ref.number;
        entry.append(element("summary","", "[" + ref.number + "] " + (ref.bibliographic_title || ref.title) + " · " + (ref.locator || ref.material_label)),
          element("p","",locations.join("、")));
        addPDF(entry,ref);
        if (/^https?:\/\//i.test(ref.url)) {
          const link = element("a","","原始来源 ↗");
          link.href = ref.url;
          link.target = "_blank";
          entry.append(link);
        }
        for (const match of ref.matches || []) entry.append(element("p","",match.text));
        doc.append(entry);
      }
      doc.prepend(element("h2","",references.length + " 条引用来源"));
      if (!revised && run.artifacts.some(f => f.key === "audit")) {
        const audit = element("a","button secondary","下载页码核对表");
        audit.href = artifactUrl(run.id,"audit");
        side.append(audit);
      }
    } else {
      for (const line of text.split(/\r?\n/)) {
        if (!line.trim()) continue;
        if (/^#+ /.test(line)) {
          const heading = element("h2","",line.replace(/^#+ /,""));
          const jump = element("button","plain",heading.textContent);
          jump.onclick = () => heading.scrollIntoView({block:"start"});
          if (line.startsWith("##")) side.append(jump);
          doc.append(heading);
        } else {
          const para = element("p");
          const clean = line.replace(/\*\*/g,"").replace(/\[PDF 第 (\d+) 页\]\([^)]+\)/g,"PDF 第 $1 页");
          for (const token of clean.split(/(\[\d+\])/)) {
            if (view === "paper" && /^\[\d+\]$/.test(token)) {
              const link = route("citations",token);
              link.onclick = () => { requestedCitation = token.slice(1,-1); };
              para.append(link);
            } else para.append(token);
          }
          doc.append(para);
        }
      }
      if (page === "paper") {
        side.prepend(route("chapters","分章节扩写","button primary"));
        side.append(route("citations"),route("versions"),route("review"));
        if (book?.versions.length && typeof paperTools==="function" && "english" in book) paperTools(box,doc,book,run.id);
        attachEditor(side,doc,text,run.id);
      } else {
        side.append(route("paper"));
        if (book && typeof gapTools==="function" && "opportunities" in book) gapTools(box,book,run.id);
      }
    }
    box.append(side,doc);
    if (view === "citations" && requestedCitation) {
      const entry = byId("citation-" + requestedCitation);
      requestedCitation = null;
      if (entry) {
        entry.open = true;
        entry.scrollIntoView({block:"center"});
      }
    }
  } catch (error) {
    if (run === state && view === page) box.textContent = error.message;
  }
}

function attachEditor(side,doc,text,id) {
  const edit = element("button","button secondary","编辑本地副本");
  side.append(edit);
  edit.onclick = () => {
    const key = "draft-" + id;
    doc.parentElement.querySelector(".academic-tools")?.remove();
    const area = element("textarea");
    area.value = localStorage.getItem(key) ?? text;
    const status = element("p","", "副本保存在当前浏览器，引用核查对应生成稿。");
    area.oninput = () => {
      try {
        localStorage.setItem(key,area.value);
        status.textContent = "本地副本已保存 · " + area.value.length + " 字符";
      } catch { status.textContent = "本地存储已满，请下载副本。"; }
    };
    const save = element("button","button primary","下载副本");
    save.onclick = () => downloadText("论文副本.md",area.value,"text/markdown");
    const back = element("button","button secondary","返回生成稿");
    back.onclick = readProject;
    side.replaceChildren(save,back,status);
    doc.replaceChildren(area);
    area.focus();
  };
}


function drawWave() {
  const canvas = byId("waves");
  const ctx = canvas.getContext("2d");
  canvas.width = 1560;
  canvas.height = 410;
  ctx.scale(2,2);
  for (let i=0; i<72; i++) {
    ctx.beginPath();
    const offset = i/71;
    for (let x=0; x<=780; x+=3) {
      const y = 109 + 75*offset + Math.sin(x/91 + offset*2.7)*39
        + Math.cos(x/50 + offset*.9)*18 - x*.047;
      ctx.lineTo(x,y);
    }
    ctx.lineWidth = .85;
    ctx.strokeStyle = "rgba(69,118,255," + (.22 + .36*offset) + ")";
    ctx.stroke();
  }
}

function findItems() {
  const term = byId("search").value.toLowerCase().trim();
  const results = byId("results");
  results.replaceChildren();
  function add(label, action) {
    if (!label.toLowerCase().includes(term)) return;
    const item = element("button","plain",label);
    item.onclick = () => { byId("finder").close(); action(); };
    results.append(item);
  }
  for (const [key,[title]] of Object.entries(pages)) add("功能 · " + title, () => location.hash = key);
  for (const run of recentRuns) add("项目 · " + projectCaption(run)+" · "+run.topic, () => openRun(run.id));
  for (const file of libraryFiles) add("资料 · " + file.name, () => {
    byId("filter-files").value = file.name;
    renderLibrary();
    location.hash = "library";
  });
  if (!results.children.length) results.textContent = "没有匹配结果";
}

function setupStudio() {
  const nav = byId("navigation");
  const groups = {prepare:"选题与资料",evidence:"阅读与分析",proposal:"研究设计",basis:"写作与审阅",progress:"管理"};
  for (const [key,[title,path]] of Object.entries(pages)) {
    if (!path) continue;
    if (groups[key]) nav.append(element("small","group-label",groups[key]));
    const link = route(key);
    link.title = title;
    link.prepend(icon(key));
    nav.append(link);
  }
  for (const [key,description] of [["search","检索 arXiv 论文"],["library","浏览与导入文件"],["qa","基于原文提问"],["paper","阅读与编辑草稿"]]) {
    const link = route(key," ","shortcut");
    const label = element("div");
    label.append(element("strong","",pages[key][0]),element("small","",description));
    link.append(icon(key),label,icon("M7 17L17 7 M7 7h10v10"));
    byId("shortcuts").append(link);
  }
  byId("model").onclick = () => location.hash = "settings";
  byId("model").prepend(icon("M12 2l9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10"));
  byId("menu").append(icon("M3 4h18v16H3z M9 4v16"));
  byId("menu").onclick = () => document.body.classList.toggle(innerWidth <= 760 ? "mobile-open" : "compact");
  byId("find").prepend(icon("search"));
  byId("search-arxiv").prepend(icon("search"));
  byId("qa-ask").append(icon("M3 4l18 8-18 8 3-8z M6 12h15"));
  byId("fill-example").prepend(icon("prepare"));
  byId("qa-panel").querySelector("label").prepend(icon("qa"));
  for (const [id,key] of [["query-settings","search"],["study-settings","experiment"]]) {
    byId(id).querySelector("summary").prepend(icon(key));
  }
  byId("new-run").prepend(icon("M12 4v16 M4 12h16"));
  byId("open-projects").prepend(icon("M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M9 9a3 3 0 1 1 4 3l-1 2 M12 17h.1"));
  byId("filter-runs").oninput = renderHistory;
  byId("filter-files").oninput = renderLibrary;
  byId("find").onclick = () => {
    byId("search").value = "";
    findItems();
    byId("finder").showModal();
  };
  byId("dismiss").onclick = () => byId("finder").close();
  byId("search").oninput = findItems;
  document.addEventListener("keydown",event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      byId("find").click();
    }
    if (event.key === "Escape") document.body.classList.remove("mobile-open");
  });
  window.addEventListener("hashchange",() => { showPage(); window.scrollTo(0,0); });
  nav.onclick = () => document.body.classList.remove("mobile-open");
  drawWave();
  showPage();
}
