"use strict";

const projectCapabilities = [
  {
    number: "04", name: "Intelligence Gathering", role: "收集和管理研究资料",
    capabilities: [
      ["多源采集", "通过关键词搜索 GitHub 仓库和 arXiv 论文，独立项目还支持已适配的社交平台采集。"],
      ["清洗与归档", "统一字段、清除重复内容、提取关键词与类别，把来源和内容一起保留。"],
      ["主题分析", "配置模型后可提炼摘要、整理不同材料间的线索和研究想法。"],
      ["知识库同步", "将成果归档到项目数据目录，或导出为 Obsidian 可打开的 Markdown。"],
      ["接入外部实验", "独立项目可配置兼容的 AI Scientist 框架和独立实验环境。"],
    ],
    integration: "直接检索 arXiv，预览并筛选摘要或指定 PDF 页；可与课程范例、现有资料和 JSONL 混选。04 编号、去重并输出证据清单和 DeepTutor 导入文件。",
  },
  {
    number: "03", name: "DeepTutor", role: "知识库、检索与基于资料的问答",
    capabilities: [
      ["知识库管理", "导入文档、拆分文本、构建索引并管理不同知识库。"],
      ["资料检索", "根据问题召回相关片段，返回文件名等来源信息，可用命令行输出 JSON。"],
      ["带引用的知识问答", "围绕导入资料提问并生成带出处的解释，适合核对结论与对应原文。"],
      ["学习辅助", "独立界面还有对话讲解、题目生成和解题等学习模式。"],
    ],
    integration: "运行检索后建立本次专用知识库，按准备阶段的检索问题召回证据，并核对片段和 04 记录是否一致。独立对话与题目生成功能可在 DeepTutor 使用。",
  },
  {
    number: "01", name: "AI-Researcher", role: "研究方案与论文写作",
    capabilities: [
      ["研究构思", "以用户提供的详细想法或参考论文为起点，梳理研究问题、假设和方法。"],
      ["实验设计", "组织数据、基线、对照条件和评价指标，形成可核查的验证计划。"],
      ["原生实验代理", "独立项目配置容器和任务后，可管理实验工作区，并结合阶段日志开展迭代。"],
      ["论文写作", "独立项目有论文写作与 LaTeX 路径，可结合研究材料和已有实验记录组织初稿。"],
    ],
    integration: "先分析研究空白、拟议贡献和验证方法，再根据检索证据撰写英文学术论文。引用可追溯到原始链接或本地页码，未实测结果标为 pending validation。",
  },
  {
    number: "02", name: "AI-Scientist-v2", role: "提出候选想法并探索实验方案",
    capabilities: [
      ["候选想法", "读取研究题目与约束，生成标题、摘要、假设、相关工作、实验设想和局限。"],
      ["反思与筛选", "可配置生成数量与反思轮次，有文献接口时可辅助核对相关工作。"],
      ["实验探索", "独立框架支持在配置好的环境中开展分支式实验搜索并收集运行产物。"],
      ["结果写作", "原生流程可根据实验产物生成论文和评审反馈，运行取决于模型、依赖和算力。"],
      ["课程验证范围", "本机课程记录已生成一条结构化想法。实验阶段和文献核验尚未验证。"],
    ],
    integration: "可导出当前研究准备单，作为独立构思的输入。主工作流使用 04 → 03 → 01。",
  },
];

const candidates = new Map();
const candidatePageSize = 8;
let candidatePage = 0;
let preparationConfig = {};
let submitting = false;

function postJson(url, payload) {
  return request(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
}

function sourceKind() {
  return form.querySelector('input[name="input-kind"]:checked').value;
}

function updateSource() {
  byId("source").hidden = sourceKind() !== "upload";
  byId("upload-controls").hidden = byId("source").hidden;
  byId("library-controls").hidden = sourceKind() !== "library";
  byId("arxiv-controls").hidden = sourceKind() !== "arxiv";
  byId("inspect-actions").hidden = sourceKind() === "arxiv";
  byId("arxiv-description").placeholder = byId("topic").value.trim()
    ? "留空将检索当前主题「" + byId("topic").value.trim() + "」"
    : "输入研究方向或描述，例如，多智能体交接中的语义职责偏移";
}

function effectiveQueries() {
  const custom = byId("queries").value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const defaults = [byId("topic").value.trim(), byId("focus").value.trim()].filter(Boolean);
  return [...new Set(custom.length ? custom : defaults)];
}

function queriesValid(queries) {
  return queries.length <= 4 && queries.every((query) => query.length <= 800);
}

function selectedCandidates() {
  return [...candidates.values()].filter((entry) => entry.included);
}

function preparationChecks() {
  const records = selectedCandidates();
  const queries = effectiveQueries();
  return [
    ["研究主题", byId("topic").value.trim() ? "已填写" : "待填写", Boolean(byId("topic").value.trim())],
    ["材料筛选", records.length ? `已选 ${records.length} 条` : "待预检并勾选", Boolean(records.length)],
    ["检索问题", queriesValid(queries) && queries.length ? `${queries.length} 条` : "待核对", queriesValid(queries) && Boolean(queries.length)],
    ["检索与写作环境", preparationConfig.bailian && preparationConfig.tutor && preparationConfig.writer ? "本地配置已检测" : "检查百炼与依赖", Boolean(preparationConfig.bailian && preparationConfig.tutor && preparationConfig.writer)],
  ];
}

function renderReadiness() {
  const checks = preparationChecks();
  const custom = byId("queries").value.trim();
  byId("query-hint").textContent = custom ? "已填写 " + effectiveQueries().length + " 个问题" : "默认使用主题和研究重点";
  byId("study-hint").textContent = byId("study-plan").value.trim() ? "已填写实验计划" : "可补充对照条件和评价指标";
  const count = selectedCandidates().length;
  byId("selection-count").textContent = count ? `已选 ${count} 条候选证据` : "尚未选择候选证据";
  byId("next").classList.toggle("secondary",page !== "prepare" && !count);
  byId("next").classList.toggle("primary",page === "prepare" || !!count);
  byId("ready-count").textContent = `${checks.filter((item) => item[2]).length} / ${checks.length} 项就绪`;
  const list = byId("ready-list");
  list.replaceChildren();
  for (const [name, detail, ready] of checks) {
    const item = element("li", "ready-item");
    const mark = element("span", "check-mark", ready ? "✓" : "·");
    mark.setAttribute("aria-hidden", "true");
    item.dataset.ready = ready;
    item.append(mark, element("strong", "", name), element("small", "", detail));
    list.append(item);
  }
  const queries = effectiveQueries();
  byId("query-summary").textContent = !queriesValid(queries) ? "检索问题最多 4 条，每条不超过 800 个字符。"
    : queries.length ? `检索问题 · ${queries.join("  /  ")}` : "填写主题后将显示检索问题。";
}

function visibleCandidates() {
  const filter = byId("evidence-filter").value;
  return [...candidates.values()].filter((entry) => !filter || entry.material_type === filter);
}

function renderSelected() {
  const records = selectedCandidates();
  const documents = new Set(records.map((item) => item.local_source || item.url));
  byId("candidate-summary").textContent = candidates.size
    ? `已选 ${records.length} / ${candidates.size} 条，涉及 ${documents.size} 份来源。`
    : "预检后可以逐条核对内容、出处和是否纳入。";
  byId("download-evidence").disabled = !records.length;
  renderReadiness();
}

function renderCandidates() {
  const list = byId("candidate-list");
  const filtered = visibleCandidates();
  const start = candidatePage * candidatePageSize;
  const page = filtered.slice(start, start + candidatePageSize);
  list.replaceChildren();
  byId("candidate-controls").hidden = !candidates.size;
  byId("candidate-pages").hidden = filtered.length <= candidatePageSize;
  byId("candidate-prev").disabled = candidatePage === 0;
  byId("candidate-next").disabled = start + candidatePageSize >= filtered.length;
  byId("candidate-range").textContent = `${start + 1}–${start + page.length} / ${filtered.length}`;
  for (const entry of page) {
    const row = element("div", "candidate-row");
    const check = element("input");
    check.type = "checkbox";
    check.checked = entry.included;
    const provenance = entry.local_source ? `${entry.local_source} · ${entry.locator}` : entry.url;
    check.setAttribute("aria-label", `纳入 ${entry.title} ${entry.locator || ""}`.trim());
    check.addEventListener("change", () => {
      entry.included = check.checked;
      renderSelected();
    });
    const detail = element("details", "candidate-detail");
    const summary = element("summary");
    const title = element("span", "candidate-title");
    title.append(element("strong", "", entry.title), element("small", "", provenance));
    summary.append(title, element("span", "badge", entry.material_label));
    const excerpt = element("div", "source-body");
    excerpt.append(element("p", "", entry.excerpt));
    if (entry.truncated) excerpt.append(element("p", "form-note", "该条记录只收录前 4000 个字符。"));
    if (entry.url) {
      const link = element("a", "record-link", "打开原始链接 ↗");
      link.href = entry.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      excerpt.append(link);
    }
    detail.append(summary, excerpt);
    row.append(check, detail);
    list.append(row);
  }
  renderSelected();
}

function renderInspection(result) {
  const report = byId("inspection-report");
  const notes = [...result.warnings];
  let added = 0;
  let repeated = result.issues.filter((issue) => issue.kind === "duplicate").length;
  let overflow = 0;
  const select = byId("evidence-filter");
  for (const entry of result.entries) {
    if (candidates.has(entry.id)) {
      repeated += 1;
    } else if (candidates.size >= 500) {
      overflow += 1;
    } else {
      candidates.set(entry.id, { ...entry, included: true });
      if (![...select.options].some((option) => option.value === entry.material_type)) {
        const option = element("option", "", entry.material_label);
        option.value = entry.material_type;
        select.append(option);
      }
      added += 1;
    }
  }
  notes.push(...result.issues.filter((item) => item.kind !== "duplicate")
    .map((item) => `第 ${item.row} 条记录 · ${item.message}`));
  if (overflow) notes.push(`候选上限为 500 条，本批还有 ${overflow} 条未载入。`);
  report.replaceChildren(element("p", "inspection-summary", `本批读取 ${result.total} 条，加入 ${added} 条，跳过重复 ${repeated} 条。`));
  if (notes.length) {
    const detail = element("details", "inspection-notes");
    const list = element("ul");
    detail.append(element("summary", "", `查看 ${notes.length} 条预检提示`));
    for (const note of notes) list.append(element("li", "", note));
    detail.append(list);
    report.append(detail);
  }
  report.hidden = false;
  byId("import-status").textContent = report.querySelector(".inspection-summary").textContent;
  candidatePage = 0;
  select.value = "";
  renderCandidates();
}

async function inspectionPayload() {
  if (sourceKind() === "example") return { use_example: true };
  if (sourceKind() === "library") {
    const files = [...byId("material-list").querySelectorAll("input:checked")].map((input) => input.value);
    if (!files.length) throw new Error("请先勾选资料文件夹中的文件。");
    return { local_files: files, first: Number(byId("range-first").value), last: Number(byId("range-last").value) };
  }
  const file = byId("source").files[0];
  if (!file || !file.name.toLowerCase().endsWith(".jsonl")) throw new Error("请先选择一个 JSONL 文件。");
  if (!file.size || file.size > 5 * 1024 * 1024) throw new Error("JSONL 资料须非空且不超过 5 MB。");
  try {
    return { filename: file.name, content: new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer()) };
  } catch {
    throw new Error("文件无法读取，请确认它使用 UTF-8 编码。");
  }
}

function downloadText(filename, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = element("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function selectedJsonl() {
  return selectedCandidates().map((entry) => JSON.stringify(entry.input) + "\n").join("");
}

function exportBrief() {
  const topic = byId("topic").value.trim() || "待填写";
  const focus = byId("focus").value.trim() || "待填写";
  const lines = ["# 研究准备单", "", `## 研究主题\n\n${topic}`, "", `## 研究重点\n\n${focus}`, "", "## 检索问题", ""];
  lines.push(...effectiveQueries().map((query) => `- ${query}`), "", "## 已选资料", "");
  for (const entry of selectedCandidates()) {
    const origin = entry.local_source ? `${entry.local_source}，${entry.locator}` : entry.url;
    lines.push(`- ${entry.title}（${entry.material_label}） · ${origin}`);
  }
  lines.push("", "## 实验准备", "", byId("study-plan").value.trim() || "待填写：样本范围、基线、对照条件、评价指标和待验证问题。", "");
  downloadText("研究准备单.md", lines.join("\n"), "text/markdown;charset=utf-8");
}

async function loadMaterialList() {
  try {
    const files = await request("/api/preparation/materials");
    libraryFiles = files;
    renderLibrary();
    const list = byId("material-list");
    if (!files.length) return;
    byId("library-option").hidden = false;
    for (const file of files) {
      const label = element("label", "material-option");
      const check = element("input");
      check.type = "checkbox";
      check.value = file.name;
      label.append(check, element("span", "", file.name), element("small", "", `${file.kind} · ${Math.ceil(file.bytes / 1024).toLocaleString()} KB`));
      list.append(label);
    }
  } catch (error) {
    alertAt("inspection-message", error.message);
  }
}

function initializePreparation(config) {
  preparationConfig = config;
  if (config.example) {
    byId("example-option").hidden = false;
    byId("example-option").querySelector("input").checked = true;
  }
  updateSource();
  renderReadiness();
  loadMaterialList().then(showPage);
}

function showProject(project) {
  const body = byId("project-body");
  body.replaceChildren(element("h3", "", `${project.number} · ${project.name}`), element("p", "panel-subtitle", project.role));
  const list = element("dl", "capability-list");
  for (const [title, text] of project.capabilities) list.append(element("dt", "", title), element("dd", "", text));
  const integration = element("div", "project-integration");
  integration.append(element("strong", "", "工作台中的用法"), element("p", "", project.integration));
  if (project.number === "02") {
    const button = element("button", "button secondary", "导出研究准备单");
    button.type = "button";
    button.addEventListener("click", exportBrief);
    integration.append(button);
  }
  body.append(list, integration);
  for (const button of byId("project-tabs").children) button.setAttribute("aria-pressed", String(button.dataset.project === project.number));
}

for (const project of projectCapabilities) {
  const button = element("button", "", `${project.number} ${project.name}`);
  button.type = "button";
  button.dataset.project = project.number;
  button.addEventListener("click", () => showProject(project));
  byId("project-tabs").append(button);
}
byId("open-projects").addEventListener("click", () => {
  showProject(projectCapabilities[0]);
  byId("projects").showModal();
});
byId("close-projects").addEventListener("click", () => byId("projects").close());
byId("fill-example").addEventListener("click", () => {
  byId("topic").value = "语义职责偏移";
  byId("focus").value = "研究资料核对与文稿合并任务中，义务在交接后是否出现遗漏、重复、变义或归属错误。比较修复交接条件与重做单个环节的效果。";
  byId("queries").value = "多智能体交接中的任务义务保持与失败分类\n如何跟踪资料核对和文稿合并的责任归属、完成凭据与交接边界\nMulti-agent task handoff responsibility drift observation contracts";
  byId("study-plan").value = "按同一任务配对比较原始交接、修复交接、重做上游和重做下游。记录合规完成数、偏移类型和判断凭据。先从资料核对与文稿合并各选一组案例，新增案例和实测结果待验证。";
  byId("query-settings").open = true;
  renderReadiness();
});
for (const key of ["topic", "focus", "queries", "study-plan"]) byId(key).addEventListener("input", renderReadiness);
form.addEventListener("change", updateSource);
byId("evidence-filter").addEventListener("change", () => { candidatePage = 0; renderCandidates(); });
byId("candidate-prev").addEventListener("click", () => { candidatePage -= 1; renderCandidates(); });
byId("candidate-next").addEventListener("click", () => { candidatePage += 1; renderCandidates(); });
for (const [id, included] of [["select-visible", true], ["deselect-visible", false]]) {
  byId(id).addEventListener("click", () => {
    const start = candidatePage * candidatePageSize;
    for (const entry of visibleCandidates().slice(start, start + candidatePageSize)) entry.included = included;
    renderCandidates();
  });
}
byId("download-evidence").addEventListener("click", () => downloadText("已选证据.jsonl", selectedJsonl(), "application/x-ndjson;charset=utf-8"));
byId("remove-unselected").addEventListener("click", () => {
  for (const [id, entry] of candidates) {
    if (!entry.included) candidates.delete(id);
  }
  const filter = byId("evidence-filter");
  const types = new Set([...candidates.values()].map((entry) => entry.material_type));
  for (const option of [...filter.options]) {
    if (option.value && !types.has(option.value)) option.remove();
  }
  candidatePage = 0;
  renderCandidates();
});
byId("export-brief").addEventListener("click", exportBrief);

let arxivPapers = [];

async function addArxivPages(paper, button) {
  button.disabled = true;
  alertAt("arxiv-message", "");
  try {
    renderInspection(await postJson("/api/preparation/arxiv/pages", {
      id: paper.arxiv_id, title: paper.title.slice(0, 500),
      first: Number(byId("arxiv-first").value), last: Number(byId("arxiv-last").value),
    }));
    if (["search","import"].includes(page)) byId("collection-status").scrollIntoView({ block: "nearest" });
  } catch (error) {
    alertAt("arxiv-message", error.message);
  } finally {
    button.disabled = false;
  }
}

function renderArxivResults(result) {
  arxivPapers = result.papers;
  const list = byId("arxiv-results");
  list.replaceChildren();
  byId("add-arxiv").disabled = true;
  byId("arxiv-results-panel").hidden = !arxivPapers.length;
  byId("arxiv-search-summary").textContent = `找到 ${arxivPapers.length} 篇 · ${result.queries.join(" / ")}`;
  for (const [index, paper] of arxivPapers.entries()) {
    const row = element("div", "candidate-row");
    const check = element("input");
    check.type = "checkbox";
    check.value = index;
    check.setAttribute("aria-label", `选择 ${paper.title}`);
    check.addEventListener("change", () => { byId("add-arxiv").disabled = !list.querySelector("input:checked"); });
    const detail = element("details", "candidate-detail");
    const summary = element("summary");
    const title = element("span", "candidate-title");
    title.append(element("strong", "", paper.title), element("small", "", `${paper.author} · ${paper.published_at.slice(0, 10)}`));
    summary.append(title, element("span", "badge", "arXiv"));
    const body = element("div", "source-body");
    body.append(element("p", "", paper.abstract || "暂无摘要。"));
    const link = element("a", "record-link", "arXiv 原文 ↗");
    link.href = paper.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const pages = element("button", "button secondary", "提取指定 PDF 页");
    pages.type = "button";
    pages.disabled = !/v\d+$/.test(paper.arxiv_id);
    pages.addEventListener("click", () => addArxivPages(paper, pages));
    const actions = element("div", "prep-actions");
    actions.append(link, pages);
    body.append(actions);
    detail.append(summary, body);
    row.append(check, detail);
    list.append(row);
  }
}

byId("search-arxiv").addEventListener("click", async (event) => {
  event.currentTarget.disabled = true;
  byId("arxiv-search-summary").textContent = "正在检索 arXiv 论文…";
  byId("arxiv-results-panel").hidden = true;
  alertAt("arxiv-message", "");
  try {
    const description = byId("arxiv-description").value.trim() || byId("topic").value.trim();
    const terms = byId("arxiv-terms").value;
    renderArxivResults(await postJson("/api/preparation/arxiv/search", { description, terms }));
  } catch (error) {
    byId("arxiv-search-summary").textContent = "";
    byId("arxiv-results-panel").hidden = !arxivPapers.length;
    alertAt("arxiv-message", error.message);
  } finally {
    byId("search-arxiv").disabled = false;
  }
});

byId("add-arxiv").addEventListener("click", async () => {
  const button = byId("add-arxiv");
  const checked = [...byId("arxiv-results").querySelectorAll("input:checked")];
  button.disabled = true;
  alertAt("arxiv-message", "");
  try {
    const content = checked.map((input) => JSON.stringify(arxivPapers[Number(input.value)])).join("\n");
    renderInspection(await postJson("/api/preparation/inspect", { content, filename: "arXiv.jsonl" }));
    if (["search","import"].includes(page)) byId("collection-status").scrollIntoView({ block: "nearest" });
  } catch (error) {
    alertAt("arxiv-message", error.message);
  } finally {
    button.disabled = !byId("arxiv-results").querySelector("input:checked");
  }
});

byId("inspect-input").addEventListener("click", async () => {
  const button = byId("inspect-input");
  button.disabled = true;
  button.textContent = "正在本机预检…";
  alertAt("inspection-message", "");
  try {
    renderInspection(await postJson("/api/preparation/inspect", await inspectionPayload()));
  } catch (error) {
    alertAt("inspection-message", error.message);
  } finally {
    button.disabled = false;
    button.textContent = "预检并加入候选";
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (page !== "check") {
    if (sourceKind() === "arxiv" && page !== "prepare") byId("search-arxiv").click();
    else byId("next").click();
    return;
  }
  if (submitting) return;
  alertAt("form-message", "");
  const buttons = [...form.querySelectorAll('button[type="submit"]')];
  const target = event.submitter?.value || "prepare";
  submitting = true;
  for (const button of buttons) button.disabled = true;
  try {
    const topic = byId("topic").value.trim();
    if (!topic) throw new Error("请填写研究主题。");
    const queries = effectiveQueries();
    if (!queriesValid(queries)) throw new Error("检索问题最多 4 条，每条不超过 800 个字符。");
    const content = selectedJsonl();
    if (!content) throw new Error("请先预检资料，并至少勾选一条候选证据。");
    if (new Blob([content]).size > 5 * 1024 * 1024) throw new Error("已选证据超过 5 MB，请缩小选择范围。");
    if (target !== "prepare" && (!preparationConfig.bailian || !preparationConfig.tutor)) {
      throw new Error("请先配置百炼并安装 DeepTutor 环境，也可以先仅整理资料。");
    }
    if (["draft", "paper"].includes(target) && !preparationConfig.writer) throw new Error("请先安装项目 01 写作环境。");
    const run = await postJson("/api/runs", {
      topic, focus: byId("focus").value, study_plan: byId("study-plan").value, queries, filename: "已选证据.jsonl", content,
    });
    selected = run.id;
    show(run);
    form.reset();
    candidates.clear();
    candidatePage = 0;
    byId("evidence-filter").replaceChildren(new Option("全部",""));
    byId("inspection-report").hidden = true;
    byId("import-status").textContent = "";
    byId("arxiv-results-panel").hidden = true;
    arxivPapers = [];
    byId("arxiv-search-summary").textContent = "";
    renderCandidates();
    location.hash = "progress";
    await history();
    await start(run.id, target);
  } catch (error) {
    alertAt(page === "progress" ? "run-message" : "form-message", error.message);
  } finally {
    submitting = false;
    for (const button of buttons) button.disabled = false;
  }
});

renderReadiness();
setupStudio();
initialize();
