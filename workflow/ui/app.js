"use strict";

const byId = (id) => document.getElementById(id);
const form = byId("run-form");
const stepInfo = [
  ["prepare", "04", "资料整理", "Intelligence Gathering", "清洗、去重并建立证据编号", "evidence"],
  ["tutor", "03", "证据检索", "DeepTutor", "建库、检索并核对命中片段", "retrieval"],
  ["draft", "01", "研究方案", "AI-Researcher", "生成研究问题、方法和实验设计", "proposal"],
  ["paper", "01", "论文生成", "AI-Researcher", "生成英文论文并核对引用", "paper"],
];
const statusLabel = { pending: "待运行", running: "运行中", done: "已完成", failed: "失败", interrupted: "已中断" };
let selected = null;
let state = null;
let pollTimer = null;
let activeStep = null;
let currentTab = "artifacts";
let sourceOffset = 0;
let queryFilter = "";
let insightKey = "";
const sourceLimit = 6;

function element(tag, className = "", value = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = value;
  return node;
}

async function request(url, options) {
  const response = await fetch(url, options);
  if (response.ok) return response.json();
  const failure = await response.json().catch(() => ({}));
  throw new Error(typeof failure.detail === "string" ? failure.detail : `请求失败（${response.status}）`);
}

function alertAt(id, message) {
  const box = byId(id);
  box.textContent = message || "";
  box.hidden = !message;
}

function dateText(value) {
  return new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" })
    .format(new Date(value));
}

async function history() {
  const runs = await request("/api/runs");
  recentRuns = runs;
  renderHistory();
  return runs;
}

function updateHistorySelection() {
  for (const button of byId("history").querySelectorAll("button")) {
    button.setAttribute("aria-current", String(button.dataset.run === selected));
  }
}

function renderSteps(run) {
  const list = byId("steps");
  const chosen = activeStep || run?.steps.find((step) => step.status === "running")?.key
    || run?.steps.find((step) => step.status === "failed" || step.status === "interrupted")?.key
    || run?.steps.find((step) => step.status !== "done")?.key || (run ? "paper" : "prepare");
  const activeStatus = run?.steps.find((phase) => phase.key === chosen)?.status || "pending";
  const focusedStep = list.contains(document.activeElement) ? document.activeElement.dataset.step : null;
  list.replaceChildren();
  for (const [key, number, name, project] of stepInfo) {
    const step = run?.steps.find((phase) => phase.key === key);
    const status = step?.status || "pending";
    const node = element("li", "step");
    const button = element("button", "stage-tile");
    button.type = "button";
    button.dataset.step = key;
    button.dataset.status = status;
    button.setAttribute("aria-controls", "step-detail");
    button.setAttribute("aria-pressed", String(chosen === key));
    button.addEventListener("click", () => {
      activeStep = key;
      renderSteps(state);
    });
    const badge = element("span", "badge", statusLabel[status]);
    badge.dataset.status = status;
    const top = element("div", "stage-top");
    top.append(element("span", "step-no", number), badge);
    button.append(top, element("strong", "", name), element("small", "", project));
    node.append(button);
    list.append(node);
  }
  if (focusedStep) list.querySelector(`[data-step="${focusedStep}"]`)?.focus();

  const [, , name, , description, artifactKey] = stepInfo.find(([key]) => key === chosen);
  const detail = byId("step-detail");
  const focusInDetail = detail.contains(document.activeElement);
  const paragraph = element("p");
  paragraph.append(element("strong", "", name), document.createTextNode(` · ${description}`));
  if (chosen === "tutor" && run?.queries?.length) {
    paragraph.append(element("span", "run-queries", run.queries.join("  /  ")));
  }
  detail.replaceChildren(paragraph);
  const artifact = run?.artifacts.find((item) => item.key === artifactKey);
  if (artifact && activeStatus === "done") {
    const button = element("button", "button secondary step-button", `预览${artifact.title}`);
    button.type = "button";
    button.addEventListener("click", () => preview(artifact.title, artifactUrl(run.id, artifact.key), artifact.kind));
    detail.append(button);
  } else if (run && !run.imported && !run.active && activeStatus !== "done") {
    const label = activeStatus === "failed" || activeStatus === "interrupted" ? "重试" : "运行至此";
    const button = element("button", "button secondary step-button", label);
    button.type = "button";
    button.setAttribute("aria-label", `${label}：${name}`);
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await start(run.id, chosen);
      } catch (error) {
        alertAt("run-message", error.message);
      } finally {
        button.disabled = false;
      }
    });
    detail.append(button);
  }
  if (focusInDetail) detail.querySelector("button")?.focus();
}

async function preview(title, url, kind) {
  const dialog = byId("preview");
  const body = byId("preview-body");
  byId("preview-title").textContent = title;
  body.textContent = "正在加载…";
  dialog.showModal();
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error("无法读取文件。");
    const text = await response.text();
    body.replaceChildren();
    if (kind === "Markdown") {
      for (const line of text.split(/\r?\n/)) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        if (/^#{1,6} /.test(trimmed)) {
          body.append(element("h3", "", trimmed.replace(/^#{1,6} /, "")));
        } else {
          body.append(element("p", "", trimmed.replace(/\*\*([^*]+)\*\*/g, "$1")));
        }
      }
    } else {
      body.append(element("pre", "", text));
    }
  } catch (error) {
    body.textContent = error.message;
  }
}

function artifactUrl(runId, key) {
  return `/api/runs/${encodeURIComponent(runId)}/artifact/${key}`;
}

function renderArtifacts(run) {
  const list = byId("artifacts");
  const artifacts = run?.artifacts || [];
  list.replaceChildren();
  if (!artifacts.length) list.append(element("p", "empty", "阶段完成后，产物会出现在这里。"));
  for (const file of artifacts) {
    const url = artifactUrl(run.id, file.key);
    const node = element("div", "artifact");
    const label = element("div", "file-label");
    label.append(element("strong", "", file.title), element("small", "", file.filename));
    const actions = element("div", "file-actions");
    if (file.kind !== "Word") {
      const button = element("button", "preview-button", "预览");
      button.type = "button";
      button.setAttribute("aria-label", `预览${file.title}`);
      button.addEventListener("click", () => preview(file.title, url, file.kind));
      actions.append(button);
    }
    const anchor = element("a", "", "下载");
    anchor.href = url;
    anchor.download = file.filename;
    anchor.setAttribute("aria-label", `下载${file.title}`);
    actions.append(anchor);
    const icon = element("span", "file-icon", { JSON: "{}", Markdown: "MD", Word: "W", 文本: "TXT" }[file.kind]);
    icon.setAttribute("aria-hidden", "true");
    node.dataset.kind = file.kind;
    node.append(icon, label, actions);
    list.append(node);
  }
}

function renderCoverage(run) {
  const evidence = run?.counts.evidence || 0;
  const matches = run?.counts.retrieved || 0;
  const complete = run?.steps.some((step) => step.key === "tutor" && step.status === "done");
  byId("evidence-count").textContent = run ? evidence : "—";
  byId("retrieval-count").textContent = complete ? matches : "—";
  byId("coverage").max = evidence || 1;
  byId("coverage").value = complete ? matches : 0;
  const label = byId("coverage-rate");
  label.textContent = complete && evidence ? `${Math.round(matches / evidence * 100)}% 命中` : "待检索";
  label.dataset.status = complete ? "done" : "pending";
  byId("coverage-note").textContent = complete ? `${matches} / ${evidence} 条资料被本次检索命中。` : "完成检索后显示命中范围。";
}

function updateTabs() {
  const qa = page === "qa";
  const counts = {
    answers: byId("qa-history").childElementCount,
    basis: state?.adopted?.length || 0,
    sources: state?.counts.evidence || 0,
    artifacts: state?.artifacts.length || 0,
  };
  if (qa) currentTab = qaSession?.tab || (counts.answers || !counts.basis ? "answers" : "basis");
  for (const [key, count] of Object.entries(counts)) {
    const tab = byId("tab-" + key);
    tab.hidden = !qa && (key === "answers" || key === "basis");
    tab.querySelector("span").textContent = qa ? count : "";
    tab.setAttribute("aria-pressed", String(currentTab === key));
    byId(tab.getAttribute("aria-controls")).hidden = currentTab !== key;
  }
  byId("qa-empty").hidden = counts.answers > 0;
  byId("qa-scope").textContent = "百炼问答 · " + (state?.counts.retrieved || 0) + " 条检索证据";
  document.querySelector(".artifacts-panel").setAttribute("aria-label",qa ? "问答与研究资料" : "证据与产物");
  byId("query-filter-label").hidden = currentTab !== "sources" || state?.steps[1]?.status !== "done";
  byId("artifact-count").textContent = currentTab === "artifacts"
    ? `${state?.artifacts.length || 0} 项` : `${state?.counts.evidence || 0} 条`;
}

function renderSources(data) {
  const filter = byId("query-filter");
  filter.replaceChildren(new Option("全部证据", ""), new Option("未命中的证据", "missing"));
  for (const [query, count] of Object.entries(data.questions || {})) {
    filter.add(new Option(`${query}（${count} 条证据）`, "q:" + query));
  }
  filter.value = queryFilter;
  byId("query-filter-label").hidden = currentTab !== "sources" || !data.retrieval_complete;
  byId("query-filter-note").textContent = data.retrieval_complete && !Object.keys(data.questions || {}).length
    ? "此运行保存了汇总片段，未记录每个问题的命中关系。" : "";
  const list = byId("sources");
  list.replaceChildren();
  if (!data.sources.length) list.append(element("p", "empty", queryFilter === "missing" ? "已整理的证据均有命中。" :
    queryFilter ? "这个问题没有命中片段。" : "完成资料整理后显示证据来源。"));
  for (const source of data.sources) {
    const item = element("article", "source-item");
    const meta = element("div", "source-meta");
    const title = source.display_title || source.title;
    const badge = element("span", "badge", source.matched ? "已命中" : data.retrieval_complete ? "未命中" : "待检索");
    badge.dataset.status = source.matched ? "done" : "pending";
    meta.append(element("span", "location", source.locator || source.label), badge);
    const heading = element("h3", "source-title", title);
    heading.title = title;
    const sample = element("p", "sample", source.fragments?.[0] || source.excerpt);
    const footer = element("div", "source-meta");
    const open = element("button", "plain", "查看原文片段 ↗");
    open.setAttribute("aria-label", [open.textContent, title, source.locator].filter(Boolean).join(" · "));
    footer.append(element("small", "", source.fragments?.length ? source.fragments.length + " 个片段" : source.label), open);
    const excerpt = element("div", "source-detail");
    if (source.fragments?.length) {
      for (const [index, fragment] of source.fragments.entries()) {
        excerpt.append(element("strong", "", `命中片段 ${index + 1}`), element("p", "", fragment));
      }
    } else excerpt.append(element("p", "", source.excerpt));
    if (source.local_source) {
      excerpt.append(element("p", "", `${source.local_source} · ${source.locator}`));
    }
    if (/^https?:\/\//i.test(source.url)) {
      const link = element("a", "", "打开原始来源 ↗");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      excerpt.append(link);
    }
    addPDF(excerpt, source);
    open.onclick = () => {
      byId("preview-title").textContent = [title, source.locator].filter(Boolean).join(" · ");
      byId("preview-body").replaceChildren(excerpt);
      byId("preview").showModal();
    };
    item.append(meta, heading, sample, footer);
    list.append(item);
  }
  byId("source-pagination").hidden = data.total <= sourceLimit;
  byId("sources-prev").disabled = sourceOffset === 0;
  byId("sources-next").disabled = sourceOffset + sourceLimit >= data.total;
  byId("source-range").textContent = `${sourceOffset + 1}–${sourceOffset + data.sources.length} / ${data.total}`;
}

function renderExperiment(run, experiment) {
  const panel = byId("experiment-panel");
  panel.hidden = !experiment?.arms.length;
  if (panel.hidden) return;
  byId("experiment-count").textContent = `${experiment.cases} 案例 · ${experiment.trials} 次执行`;
  const chart = byId("experiment-bars");
  chart.replaceChildren();
  for (const arm of experiment.arms) {
    const row = element("div", "experiment-bar");
    const label = element("div", "experiment-value");
    label.append(element("span", "", arm.label), element("strong", "", `${arm.completed} / ${arm.total}`));
    const measure = element("progress");
    measure.max = arm.total;
    measure.value = arm.completed;
    measure.setAttribute("aria-label", `${arm.label}合规完成数`);
    row.append(label, measure);
    chart.append(row);
  }
  const link = byId("experiment-link");
  link.hidden = !run.artifacts.some((item) => item.key === "experiment");
  if (!link.hidden) link.href = artifactUrl(run.id, "experiment");
}

async function loadInsights(run) {
  if (!run) return;
  const key = [run.id, run.counts.evidence, run.counts.retrieved, sourceOffset, run.steps[1].status, queryFilter].join(":");
  if (key === insightKey) return;
  insightKey = key;
  try {
    const params = new URLSearchParams({ offset: sourceOffset, limit: sourceLimit });
    if (queryFilter === "missing") params.set("missing", "true");
    if (queryFilter.startsWith("q:")) params.set("query", queryFilter.slice(2));
    const data = await request(`/api/runs/${encodeURIComponent(run.id)}/insights?${params}`);
    if (insightKey !== key) return;
    renderSources(data);
    renderExperiment(run, data.experiment);
  } catch (error) {
    if (insightKey === key) byId("sources").replaceChildren(element("p", "empty", error.message));
  }
}

let qaSession = null;

function updateQASelection() {
  const history = byId("qa-history");
  const count = history.querySelectorAll("input:checked").length;
  byId("qa-selection").hidden = !history.querySelector("input");
  byId("qa-selection-count").textContent = count > 40 ? "一次最多采纳 40 条，请减少勾选。" :
    count ? `已选 ${count} 条，采纳后将新建写作项目。` : "展开引用核对原文，勾选要用于写作的结论。";
  byId("qa-adopt").disabled = !count || count > 40 || !!qaSession?.saving;
}

for (const button of byId("qa-prompts").querySelectorAll("button")) {
  button.onclick = () => {
    const input = byId("qa-question");
    input.value = button.dataset.prompt.replace("{topic}", () => state.topic);
    input.focus();
  };
}

function appendAnswer(answer) {
  if (qaSession.answers.has(answer.id)) return;
  const box = element("section", "qa-answer");
  if (answer.inherited) box.dataset.inherited = "true";
  box.append(element("h3", "", answer.question));
  box.append(element("small", "", (answer.inherited?"来自上游项目 · ":"")+`回答使用了 ${answer.available} 个检索片段中的 ${answer.used} 个`));
  if (!answer.claims.length) box.append(element("p", "empty", "已检索材料不足以回答这个问题。"));
  for (const [index, claim] of answer.claims.entries()) {
    const label = element("label", "qa-claim");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.value = answer.id + "/" + index;
    label.append(checkbox, element("span", "", claim.text));
    const item = element("div", "qa-finding");
    item.append(label);
    for (const citation of claim.citations) {
      const detail = element("details", "source-body");
      detail.append(element("summary", "", [citation.local_source || citation.title, citation.locator || citation.material_label].join(" · ")));
      if (/^https?:\/\//i.test(citation.url)) {
        const link = element("a", "", "打开原始来源 ↗");
        link.href = citation.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        detail.append(link);
      }
      addPDF(detail, citation);
      const excerpt = element("p", "", citation.excerpt);
      excerpt.tabIndex = 0;
      detail.append(excerpt);
      item.append(detail);
    }
    box.append(item);
  }
  byId("qa-history").prepend(box);
  qaSession.answers.add(answer.id);
}

async function refreshQA(session) {
  if (!session?.id || session.loading) return;
  session.loading = true;
  try {
    const answers = await request(`/api/runs/${session.id}/qa`);
    if (qaSession !== session) return;
    answers.forEach(appendAnswer);
    updateQASelection();
    updateTabs();
  } catch (error) {
    if (qaSession === session) byId("qa-feedback").textContent = "问答记录加载失败，切回本页可重试。"+error.message;
  } finally {
    session.loading = false;
  }
}

async function syncQA(run) {
  const ready = run?.steps.find(s => s.key === "tutor")?.status === "done";
  const id = ready ? run.id : null;
  if (qaSession?.id === id) return;
  const session = {id,answers:new Set(),tab:"answers"};
  qaSession = session;
  const basis = byId("qa-basis").querySelector("ol");
  basis.replaceChildren();
  for (const item of run?.adopted || []) {
    const row = element("li");
    row.append(element("p", "", item.text));
    for (const source of item.sources) {
      const pdf = source.match(/^(.+\.pdf)\s+(第\s*\d+\s*页)$/i);
      if (pdf) {
        const link = addPDF(row, {local_source:pdf[1], locator:pdf[2]});
        link.title = source;
        link.replaceChildren(element("span", "", pdf[1]), pdf[2] + " ↗");
      } else row.append(element("small", "", source));
    }
    basis.append(row);
  }
  if (!basis.children.length) basis.append(element("li", "empty", "本项目尚未采纳写作依据。可在问答记录中勾选结论。"));
  byId("qa-question").value = "";
  byId("qa-history").replaceChildren();
  byId("qa-history").inert = false;
  updateQASelection();
  byId("qa-open").hidden = true;
  byId("qa-feedback").textContent = "";
  byId("qa-ask").disabled = true;
  if (!id) return;
  await refreshQA(session);
  if (qaSession === session) byId("qa-ask").disabled = false;
}

byId("qa-history").addEventListener("change", () => {
  updateQASelection();
  byId("qa-open").hidden = true;
});
byId("qa-ask").addEventListener("click", async () => {
  const session = qaSession;
  const question = byId("qa-question").value.trim();
  if (!question) {
    byId("qa-feedback").textContent = "请输入问题，或选择一个示例。";
    byId("qa-question").focus();
    return;
  }
  byId("qa-ask").disabled = true;
  byId("qa-feedback").textContent = "正在核对检索片段并生成回答…";
  try {
    const answer = await postJson(`/api/runs/${session.id}/qa`, { question });
    if (session.id !== qaSession?.id) return;
    appendAnswer(answer);
    qaSession.tab = "answers";
    const project = recentRuns.find(run=>run.id===session.id);
    if (project) project.qa_count = byId("qa-history").querySelectorAll(".qa-answer:not([data-inherited])").length;
    updateQASelection();
    updateTabs();
    byId("qa-feedback").textContent = "回答已保存。";
  } catch (error) {
    if (session === qaSession) byId("qa-feedback").textContent = error.message;
  } finally {
    if (session === qaSession) byId("qa-ask").disabled = false;
  }
});
byId("qa-adopt").addEventListener("click", async () => {
  const session = qaSession;
  const claims = [...byId("qa-history").querySelectorAll("input:checked")].map(input => input.value);
  session.saving = true;
  updateQASelection();
  byId("qa-history").inert = true;
  try {
    const result = await postJson(`/api/runs/${session.id}/qa/adopt`, { claims });
    if (session !== qaSession) return;
    byId("qa-feedback").textContent = `已采纳 ${result.count} 条依据。打开写作运行后可运行 01 生成方案或论文。`;
    byId("qa-open").hidden = false;
    byId("qa-open").onclick = () => openRun(result.run_id);
    await history();
  } catch (error) {
    if (session === qaSession) byId("qa-feedback").textContent = error.message;
  } finally {
    if (session === qaSession) {
      session.saving = false;
      byId("qa-history").inert = false;
      updateQASelection();
    }
  }
});

function show(run) {
  if (state?.id !== run?.id) {
    activeStep = null;
    sourceOffset = 0;
    queryFilter = "";
    insightKey = "";
    renderSources({ sources: [], total: 0 });
    renderExperiment(run, null);
  }
  state = run;
  if (run) localStorage.setItem("current-run",run.id);
  syncQA(run);
  byId("run-title").textContent = run ? run.topic : "选择一项运行查看进度";
  byId("stage-count").textContent = `${run?.steps.filter((step) => step.status === "done").length || 0} / ${stepInfo.length} 已完成`;
  const overall = run?.active ? "running"
    : run?.steps.some((step) => step.status === "failed") ? "failed"
    : run?.steps.some((step) => step.status === "interrupted") ? "interrupted"
    : run?.steps.every((step) => step.status === "done") ? "done" : "pending";
  byId("run-status").dataset.status = overall;
  byId("run-status").textContent = run?.imported ? "历史运行" : statusLabel[overall];
  renderSteps(run);
  renderCoverage(run);
  renderArtifacts(run);
  updateTabs();
  loadInsights(run);
  alertAt("run-message", run?.error);
  paintStudio();
}

async function choose(runId) {
  selected = runId;
  clearTimeout(pollTimer);
  updateHistorySelection();
  try {
    const run = await request(`/api/runs/${encodeURIComponent(runId)}`);
    if (runId !== selected) return;
    const wasActive = state?.id === runId && state.active;
    show(run);
    if (run.active) pollTimer = setTimeout(() => choose(runId), 1600);
    if (wasActive && !run.active) await history();
  } catch (error) {
    if (runId === selected) alertAt("run-message", error.message);
  }
}

async function start(runId, target) {
  await request(`/api/runs/${encodeURIComponent(runId)}/start`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ target }),
  });
  await choose(runId);
}

byId("new-run").addEventListener("click", () => {
  location.hash = "prepare";
  showPage();
  byId("topic").focus();
});
byId("close-preview").addEventListener("click", () => byId("preview").close());
for (const key of ["answers", "basis", "artifacts", "sources"]) {
  byId(`tab-${key}`).addEventListener("click", () => {
    currentTab = key;
    if (page === "qa" && qaSession) qaSession.tab = key;
    updateTabs();
  });
}
byId("query-filter").addEventListener("change", (event) => {
  queryFilter = event.target.value;
  sourceOffset = 0;
  loadInsights(state);
});
byId("sources-prev").addEventListener("click", () => {
  sourceOffset = Math.max(0, sourceOffset - sourceLimit);
  loadInsights(state);
});
byId("sources-next").addEventListener("click", () => {
  sourceOffset += sourceLimit;
  loadInsights(state);
});

function writingPreferences(settings,config) {
  if (!config.writing_models) return;
  const names=config.writing_models;
  const section=element("section","writer-pref");
  const select=selectOptions(names,config.writing_model,"选择论文写作模型");
  const status=element("p","form-note");
  status.setAttribute("role","status");
  const apply=actionButton("应用写作模型",async()=>{
    apply.disabled=select.disabled=true;
    try {
      const result=await postJson("/api/settings/writing-model",{model:select.value});
      showWriter(result.writing_model);
      status.textContent="已保存。下一次写作使用 "+names[result.writing_model]+"。";
    } catch(error) {status.textContent=error.message;}
    finally {select.disabled=false;apply.disabled=select.value===config.writing_model;}
  },true);
  function showWriter(model) {
    config.writing_model=model;
    byId("writer-name").textContent=names[model];
    byId("writer-id").textContent=model;
    select.value=model;
    apply.disabled=true;
  }
  select.onchange=()=>{apply.disabled=select.value===config.writing_model;status.textContent="";};
  const row=element("div","tool-row");
  row.append(select,apply);
  section.append(element("h2","","论文写作模型"),row,
    element("p","form-note","适用于新发起的研究方案、论文生成、扩写、润色和审稿。资料问答、文献对比与实验沿用 Qwen3.7 Flash，检索使用 text-embedding-v4。"),
    status);
  settings.append(section);
  showWriter(config.writing_model);
}

async function initialize() {
  show(null);
  try {
    const config = await request("/api/settings");
    initializePreparation(config);
    const settings = byId("preferences");
    writingPreferences(settings,config);
    for (const [key,title] of [["bailian","阿里百炼"],["tutor","DeepTutor 检索环境"],["writer","AI-Researcher 写作环境"]]) {
      settings.append(element("p","",title + (config[key] ? "　已配置" : "　待配置")));
    }
    settings.append(element("small","","模型密钥在项目根目录 .env.bailian 中管理。这里显示本机配置状态。"));
    byId("service-status").textContent = config.bailian && config.tutor ? "百炼与 DeepTutor 已配置"
      : !config.bailian ? "百炼待配置" : "DeepTutor 待安装";
    byId("service-dot").classList.toggle("ready", config.bailian && config.tutor);
    const runs = await history();
    const target = versionRun();
    const saved = runs.find(run => run.id === (target || localStorage.getItem("current-run")));
    if (target && !saved) location.hash="runs";
    if (runs.length) await choose(saved?.id || runs[0].id);
  } catch (error) {
    alertAt("run-message", error.message);
  }
}
