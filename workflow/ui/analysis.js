"use strict";

let analysisSession;

function chosenPapers() {
  return [...byId("paper-options").querySelectorAll("input:checked")].map(input => input.value);
}

function showSetup(open) {
  byId("selection").hidden = !open;
  byId("configure").setAttribute("aria-expanded", String(open));
  byId("configure").textContent = open ? "收起设置" : analysisSession?.report ? "＋ 新建分析" : "选择文献";
}

byId("configure").onclick = () => analysisSession ? showSetup(byId("selection").hidden) : loadAnalysis(state.id);
byId("clear-papers").onclick = () => {
  const clear = chosenPapers().length > 0;
  byId("paper-options").querySelectorAll("input").forEach((input,i) => input.checked = !clear && i < 8);
  updatePicker();
};
byId("clear-claims").onclick = () => {
  analysisSession.selected.clear();
  analysisSession.child = null;
  byId("analysis-view").querySelectorAll("input:checked").forEach(input => input.checked = false);
  selectionStatus();
};

function updatePicker() {
  const count = chosenPapers().length;
  byId("configure").disabled = analysisSession.busy;
  byId("pick-count").textContent = "已选 " + count + " 篇 · 最多 8 篇";
  const total = byId("paper-options").childElementCount;
  byId("clear-papers").textContent = count ? "清空选择" : total > 8 ? "选择前 8 篇" : "全选";
  byId("clear-papers").hidden = !total;
  for (const input of byId("paper-options").querySelectorAll("input")) {
    input.disabled = analysisSession.busy || (!input.checked && count >= 8);
  }
  byId("clear-papers").disabled = analysisSession.busy;
  byId("specific").disabled = analysisSession.busy;
  byId("analyze").disabled = !count || count > 8 || analysisSession.busy;
}

async function loadAnalysis(id) {
  if (analysisSession?.id === id) {
    if (analysisSession.report && analysisSession.page !== page) drawAnalysis();
    return;
  }
  const session = {id, url: "/api/runs/" + encodeURIComponent(id) + "/analysis", busy:true, selections:new Map()};
  analysisSession = session;
  byId("paper-options").replaceChildren();
  byId("reports").replaceChildren();
  byId("reports").hidden = byId("export-analysis").hidden = true;
  showSetup(false);
  byId("analysis-body").hidden = true;
  byId("analysis-status").textContent = "正在读取本项目文献…";
  byId("specific").value = "";
  updatePicker();
  try {
    const data = await request(session.url);
    if (session !== analysisSession) return;
    session.papers = data.papers;
    data.papers.forEach((paper,index) => {
      const label = element("label");
      const input = element("input");
      input.type = "checkbox";
      input.checked = index < 8;
      input.value = paper.id;
      const info = element("span","",paper.title);
      info.append(element("small","",paper.keys.length + " 个检索片段"));
      label.append(input, info);
      byId("paper-options").append(label);
    });
    for (const item of data.history) {
      byId("reports").add(new Option((item.inherited ? "上游报告" : "本项目") + " · " + item.count + " 篇 · " + dateText(item.date),item.id));
    }
    byId("reports").hidden = !data.history.length;
    showSetup(!data.history.length);
    if (data.history.length) await fetchReport(false);
    else byId("analysis-status").textContent = data.papers.length ? "" : "暂无可用片段，请先检查证据知识库。";
  } catch (error) {
    if (session === analysisSession) {
      byId("analysis-status").textContent = error.message;
      byId("configure").textContent = "重新读取";
      byId("configure").disabled = false;
      analysisSession = null;
    }
  } finally {
    if (session === analysisSession) {
      session.busy = false;
      updatePicker();
    }
  }
}

async function fetchReport(generate) {
  const session = analysisSession;
  const history = byId("reports");
  session.busy = true;
  byId("analysis-body").inert = true;
  updatePicker();
  history.disabled = true;
  byId("analysis-status").textContent = generate ? "百炼正在分析文献，完成后会保存在当前项目中…" : "正在读取分析…";
  try {
    const report = generate ? await postJson(session.url,{ids:chosenPapers(),focus:byId("specific").value}) :
      await request(session.url + "?report=" + history.value);
    if (session !== analysisSession) return;
    if (generate) history.add(new Option("本项目 · " + report.papers.length + " 篇 · " + dateText(Date.now()),report.id),0);
    history.hidden = false;
    history.value = report.id;
    if (session.report) session.selections.set(session.report.id, {selected:session.selected, child:session.child});
    const previous = session.selections.get(report.id);
    session.report = report;
    session.selected = previous?.selected || new Set();
    session.node = null;
    session.anchor = null;
    session.child = previous?.child || null;
    byId("specific").value = report.focus;
    for (const input of byId("paper-options").querySelectorAll("input")) {
      input.checked = report.papers.some(p => p.id === input.value);
    }
    showSetup(false);
    session.compareDim = null;
    byId("export-analysis").hidden = false;
    byId("dimension").replaceChildren(new Option("全部维度",""),...report.dimensions.map(d => new Option(d,d)));
    byId("analysis-status").textContent = "";
    drawAnalysis();
  } catch (error) {
    if (session === analysisSession) {
      byId("analysis-status").textContent = error.message;
      if (session.report) history.value = session.report.id;
    }
  } finally {
    if (session === analysisSession) {
      session.busy = false;
      byId("analysis-body").inert = false;
      history.disabled = false;
      updatePicker();
    }
  }
}

function selectionStatus() {
  const session = analysisSession;
  const count = session.selected.size;
  byId("take-analysis").disabled = !count || count > 40 || session.saving;
  byId("analysis-feedback").textContent = session.child ? "写作项目已创建" :
    count ? "两种视图共选 " + count + " 条（最多 40 条） · 采纳后新建写作项目" : "核对原文后勾选结论，可交给 01 写作";
  byId("clear-claims").hidden = !count || !!session.child;
  byId("take-analysis").hidden = !!session.child;
  byId("open-analysis").hidden = !session.child;
  byId("write-analysis").hidden = !session.child;
  byId("write-analysis").disabled = Boolean(session.saving || session.starting);
}

function evidenceCard(label, text, keys, claim) {
  const session = analysisSession;
  const block = element("div","finding");
  const title = element("label");
  if (claim) {
    const input = element("input");
    input.type = "checkbox";
    input.checked = session.selected.has(claim);
    input.onchange = () => {
      if (input.checked) session.selected.add(claim);
      else session.selected.delete(claim);
      session.child = null;
      selectionStatus();
    };
    title.append(input);
  }
  title.append(element("span","",label));
  block.append(title,element("p","",text));
  for (const key of keys) {
    const source = session.report.fragments[key];
    const detail = element("div","citation-link");
    const name = session.report.papers.find(p => p.keys.includes(key)).name;
    const button = element("button","plain", [name,source.locator || source.material_label].filter(Boolean).join(" · ") + " ↗");
    button.title = "查看原文片段";
    button.prepend(icon("library"));
    button.onclick = () => {
      const paper = session.papers.find(p => p.keys.includes(key));
      byId("preview-title").textContent = [paper?.title || name,source.locator].filter(Boolean).join(" · ");
      const body = byId("preview-body");
      body.replaceChildren(element("p","",source.excerpt));
      if (source.local_source) body.append(element("small","",source.local_source));
      addPDF(body,source);
      if (/^https?:\/\//i.test(source.url)) {
        const link = element("a","","打开原始来源 ↗");
        link.href = source.url;
        link.target = "_blank";
        body.append(link);
      }
      byId("preview").showModal();
    };
    detail.append(button);
    block.append(detail);
  }
  return block;
}

function matrix(view, report) {
  const session = analysisSession;
  const tabs = element("div","tool-row dimension-tabs");
  const summaries = Object.entries(report.summaries);
  const options = summaries.length ? ["综合分析", ...report.dimensions] : report.dimensions;
  const active = session.compareDim || options[0];
  const grid = element("div","comparison-grid");
  for (const name of options) {
    const button = element("button","",name);
    button.setAttribute("aria-pressed", String(active === name));
    button.onclick = () => {
      session.compareDim = name;
      drawAnalysis();
      byId("analysis-view").querySelector('[aria-pressed=true]').focus({preventScroll:true});
    };
    tabs.append(button);
  }
  if (active === "综合分析") {
    for (const [title,item] of summaries) {
      const card = evidenceCard(title,item.text,item.keys,title === "待验证问题" ? null : title);
      const type = {"共性":"shared","差异":"different","待验证问题":"pending"}[title];
      card.dataset.type = type || "shared";
      const symbol = icon(type === "pending" ? "experiment" : type === "different" ? "compare" : "graph");
      card.querySelector("label span").prepend(symbol);
      grid.append(card);
    }
  } else {
    for (const paper of report.papers) {
      const cell = paper.cells[active];
      const card = cell ? evidenceCard(paper.name,cell.text,[cell.key],paper.id + "/" + active)
        : evidenceCard(paper.name,"当前片段不足以判断该维度。",[],null);
      card.querySelector("label").title = paper.title;
      if (cell?.concept) card.querySelector("p").before(element("small","concept-tag",cell.concept));
      grid.append(card);
    }
  }
  view.append(tabs,grid);
}

function drawAnalysis() {
  const report = analysisSession.report;
  const dim = byId("dimension").value;
  const view = byId("analysis-view");
  const filter = byId("dimension");
  filter.hidden = true;
  view.before(filter);
  view.replaceChildren();
  byId("analysis-body").hidden = false;
  analysisSession.page = page;
  const graph = page === "graph";
  for (const link of byId("analysis-bar").querySelectorAll("a")) link.classList.toggle("active",link.hash === "#" + page);
  byId("analysis-guide").textContent = graph ? "点击概念查看关联依据，点击页码核对原文" : "切换维度并排阅读，点击来源核对原文";
  byId("report-label").textContent = [report.reviewed ? "示例校订稿" : "AI 分析", report.papers.length + " 篇文献",
    report.included + " / " + report.available + " 个片段"].join(" · ");
  byId("analysis-focus").textContent = report.focus || "";
  byId("export-analysis").textContent = graph ? "导出图谱" : "导出完整对比表";
  if (graph) conceptGraph(view,report,dim ? [dim] : report.dimensions);
  else matrix(view,report);
  selectionStatus();
}

byId("analyze").onclick = () => fetchReport(true);
byId("reports").onchange = () => fetchReport(false);
byId("paper-options").onchange = updatePicker;
byId("dimension").onchange = drawAnalysis;
byId("open-analysis").onclick = () => openRun(analysisSession.child);
byId("write-analysis").onclick = async () => {
  const session = analysisSession;
  const id = session.child;
  if (!id || session.starting) return;
  session.starting = true;
  selectionStatus();
  const stillSelected = () => session === analysisSession && session.child === id &&
    state?.id === session.id && ["graph","compare"].includes(page);
  try {
    const run = await request("/api/runs/" + id);
    if (!stillSelected()) return;
    const complete = run.steps.every(step => step.status === "done");
    if (!run.active && !complete) await postJson("/api/runs/" + id + "/start", {target:"paper"});
    if (!stillSelected()) return;
    if (complete) {
      await choose(id);
      if (state?.id === id) location.hash = "paper";
    } else openRun(id);
  } catch (error) {
    if (stillSelected()) byId("analysis-status").textContent = error.message;
  } finally {
    session.starting = false;
    if (session === analysisSession) selectionStatus();
  }
};
byId("take-analysis").onclick = async () => {
  const session = analysisSession;
  const report = session.report;
  const claims = [...session.selected];
  session.saving = true;
  selectionStatus();
  try {
    const result = await postJson(session.url + "/adopt",{report:report.id,claims});
    if (session !== analysisSession || report !== session.report ||
        claims.length !== session.selected.size || claims.some(c => !session.selected.has(c))) return;
    session.child = result.run_id;
    await history();
  } catch (error) {
    if (session === analysisSession) byId("analysis-status").textContent = error.message;
  } finally {
    session.saving = false;
    if (session === analysisSession) selectionStatus();
  }
};

function buildNetwork(report, dims) {
  const nodes = new Map();
  const links = [];
  for (const paper of report.papers) {
    nodes.set(paper.id,{id:paper.id,name:paper.name,type:"paper"});
    for (const dim of dims) {
      const cell = paper.cells[dim];
      if (!cell) continue;
      const name = cell.concept.trim() || dim;
      const id = "concept:" + name;
      nodes.set(id,{id,name,type:"concept"});
      links.push({from:paper.id,to:id,dimension:dim,...cell});
    }
  }
  return {nodes,links};
}

function conceptGraph(view,report,dims) {
  const session = analysisSession;
  const {nodes,links} = buildNetwork(report,dims);
  const panel = element("section","panel map-panel");
  const controls = element("div","tool-row map-controls");
  const search = element("input");
  search.type = "search";
  search.placeholder = "搜索论文或概念";
  search.setAttribute("aria-label",search.placeholder);
  const choices = element("select");
  choices.setAttribute("aria-label","选择论文或概念");
  const viewport = element("div","map-viewport");
  const diagram = element("div","diagram");
  const side = element("section","panel map-side");
  let zoom = 1;
  viewport.append(diagram);
  const dimension = byId("dimension");
  controls.append(search, choices, dimension);
  dimension.hidden = false;
  const scale = element("div","map-scale");
  for (const [label,factor] of [["−",0.8],["复位",0],["＋",1.25]]) {
    const button = element("button","plain",label);
    button.setAttribute("aria-label",factor ? (factor > 1 ? "放大" : "缩小") : "复位");
    button.onclick = () => {
      zoom = factor ? Math.max(.75,Math.min(2,zoom*factor)) : 1;
      diagram.style.zoom = zoom;
      viewport.scrollTo((viewport.scrollWidth-viewport.clientWidth)/2,(viewport.scrollHeight-viewport.clientHeight)/2);
    };
    scale.append(button);
  }
  const legend = element("div","map-legend");
  legend.append(element("span","","文献"),element("span","","关联概念"),scale);
  panel.append(controls,viewport,legend);
  const layout = element("div","map-layout");
  layout.append(panel,side);
  view.append(layout);

  function focusNode(id, anchor) {
    session.node = id;
    session.anchor = anchor;
    choices.value = id;
    const current = nodes.get(id);
    const edges = links.filter(edge => edge.from === id || edge.to === id);
    const center = anchor || id;
    const branches = links.filter(edge => edge.from === center || edge.to === center);
    const neighbors = [...new Set(branches.map(edge => edge.from === center ? edge.to : edge.from))];
    const canvas = element("canvas");
    const count = neighbors.length;
    const height = Math.max(290,Math.ceil(count/2)*82 + 32);
    canvas.width = 1200;
    canvas.height = height*2;
    diagram.style.height = height + "px";
    diagram.replaceChildren(canvas);
    const ctx = canvas.getContext("2d");
    ctx.scale(2,2);
    function place(key,x,y) {
      const node = nodes.get(key);
      const button = element("button","map-node " + node.type);
      const label = element("span","",node.name);
      const relation = branches.find(b => b.from === key || b.to === key);
      const subtitle = key === center ? (node.type === "paper" ? "文献" : "概念") : relation.dimension;
      button.append(element("small","",subtitle),label);
      button.title = node.name;
      button.style.left = x/6 + "%";
      button.style.top = (y/height*100) + "%";
      button.setAttribute("aria-pressed", String(key === id));
      button.onclick = () => {
        search.value = "";
        const onlyHere = links.filter(e => e.to === key).every(e => e.from === center);
        filterNodes(key, node.type === "concept" && onlyHere && key !== center ? center : null);
      };
      diagram.append(button);
    }
    const mid = count === 1 ? 165 : 300;
    place(center,mid,height/2);
    if (!count) diagram.append(element("p","empty","该维度暂无关联概念"));
    neighbors.forEach((key,i) => {
      const left = count > 1 && i%2 === 0;
      const rows = left ? Math.ceil(count/2) : Math.floor(count/2) || 1;
      const y = (Math.floor(i/2)+.5)*height/rows;
      const x = count === 1 ? 435 : left ? 100 : 500;
      const bend = mid + (x-mid)*.55;
      ctx.beginPath();
      ctx.moveTo(mid,height/2);
      ctx.bezierCurveTo(bend,height/2,bend,y,x,y);
      ctx.strokeStyle = key === id ? "#2f62ea" : "#aec3ec";
      ctx.lineWidth = key === id ? 3 : 1.7;
      ctx.stroke();
      place(key,x,y);
    });
    const header = element("div","side-heading");
    header.append(element("strong","","关联依据 · " + edges.length),element("span","",current.name));
    const ask = route("qa","围绕此节点提问 →");
    ask.onclick = () => {
      if (!byId("qa-question").value) byId("qa-question").value = "根据检索原文，如何理解“" + current.name + "”？请给出依据。";
    };
    const stream = element("div","map-stream");
    side.replaceChildren(header,stream,ask);
    if (!edges.length) stream.append(element("p","empty","该维度缺少可用证据。"));
    for (const edge of edges) {
      const label = edge.dimension + " · " + (current.type === "paper" ? nodes.get(edge.to).name : nodes.get(edge.from).name);
      stream.append(evidenceCard(label,edge.text,[edge.key],edge.from + "/" + edge.dimension));
    }
  }
  function filterNodes(preferred, anchor) {
    const matches = [...nodes.values()].filter(n => n.name.toLowerCase().includes(search.value.trim().toLowerCase()));
    choices.replaceChildren(...matches.map(n => new Option((n.type === "paper" ? "文献 · " : "概念 · ") + n.name,n.id)));
    if (matches.length) focusNode(matches.find(n => n.id === preferred)?.id || matches[0].id, anchor);
    else {
      diagram.replaceChildren(element("p","empty","未找到相关节点"));
      side.replaceChildren();
    }
  }
  choices.onchange = () => focusNode(choices.value);
  search.oninput = () => filterNodes();
  filterNodes(session.node,links.some(edge => edge.from === session.anchor && edge.to === session.node) ? session.anchor : null);
  let drag;
  viewport.onpointerdown = event => {
    if (event.pointerType === "touch") return;
    if (event.target.closest("button")) return;
    viewport.setPointerCapture(event.pointerId);
    drag = [event.clientX+viewport.scrollLeft,event.clientY+viewport.scrollTop];
  };
  viewport.onpointermove = event => {
    if (drag) viewport.scrollTo(drag[0]-event.clientX,drag[1]-event.clientY);
  };
  viewport.onlostpointercapture = () => { drag = null; };
}

byId("export-analysis").onclick = () => {
  const report = analysisSession.report;
  const dim = byId("dimension").value;
  const dims = page === "graph" && dim ? [dim] : report.dimensions;
  if (page === "graph") {
    const {nodes,links} = buildNetwork(report,dims);
    const output = {nodes:[...nodes.values()],links,fragments:report.fragments};
    downloadText("知识图谱.json",JSON.stringify(output,null,2),"application/json");
    return;
  }
  const rows = [["文献","维度","概念","判断","片段编号","来源","位置","原文"]];
  function append(paper,dimension,concept,text,key) {
    const f = report.fragments[key];
    rows.push([paper,dimension,concept,text,key,f?.local_source || f?.url,f?.locator,f?.excerpt]);
  }
  for (const paper of report.papers) {
    for (const d of dims) {
      const cell = paper.cells[d];
      append(paper.name,d,cell?.concept,cell?.text || "证据不足",cell?.key);
    }
  }
  for (const [name,summary] of Object.entries(report.summaries)) {
    for (const key of summary.keys) append("综合分析",name,report.focus,summary.text,key);
  }
  function csvField(value) {
    const text = String(value ?? "").replace(/^([\s]*[=+@-])/,"'$1");
    return '"' + text.replaceAll('"','""') + '"';
  }
  downloadText("文献对比.csv","\ufeff"+rows.map(row => row.map(csvField).join(",")).join("\r\n"),"text/csv;charset=utf-8");
};
