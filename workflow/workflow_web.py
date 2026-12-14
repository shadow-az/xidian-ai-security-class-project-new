"""Local browser entry point for the 04 → 03 → 01 research workflow."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree.ElementTree import ParseError

import httpx
from starlette.concurrency import run_in_threadpool
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from research_workflow import GATHERING, ROOT, TUTOR, RESEARCHER, project_python, read_json
from workflow_intake import FORMATS, MAX_FILE_SIZE, materials
from workflow_analysis import catalog
import workflow_editor as editor
import workflow_enhance as enhance
import workflow_academic as academic
import workflow_publication as publication
import workflow_lab as lab
import workflow_cross as cross
from threading import Event, Thread
import workflow_cpu as cpu

# The workbench runs in project 04's Python environment.
sys.path.append(str(GATHERING))
sys.path.append(str(RESEARCHER))
from research_agent import workflow_draft as writer
from media_platform.research.arxiv import IDENTIFIER, collect_arxiv
from media_platform.research.core import RESEARCH_KEYWORD_EXPANSIONS


RUNS = ROOT / "output/research-workflow"
JOBS = RUNS / ".jobs"
EXAMPLE = RUNS / "semantic-duty-course-20261211/input.jsonl"
APP = Path(__file__).resolve().parent
ASSETS = APP / "ui"
LIBRARY = ROOT / "资料"
STEPS = {"prepare": "资料整理", "tutor": "证据检索", "draft": "研究方案", "paper": "论文生成"}
STEP_OUTPUTS = {
    "prepare": ("evidence.json",),
    "tutor": ("retrieval.json",),
    "draft": ("proposal.json", "paper_draft.md"),
    "paper": ("paper.md", "paper.json"),
}
ARTIFACTS = {
    "evidence": ("evidence.json", "证据清单", "JSON"),
    "retrieval": ("retrieval.json", "检索证据", "JSON"),
    "proposal": ("proposal.json", "研究方案", "JSON"),
    "draft": ("paper_draft.md", "方案草稿", "Markdown"),
    "paper": ("paper.md", "论文正文", "Markdown"),
    "article": ("paper.json", "论文与引用数据", "JSON"),
    "audit": ("引用与页码核对.md", "引用与页码核对", "Markdown"),
    "word": ("语义职责偏移_课程论文.docx", "课程论文", "Word"),
    "pilot": ("语义职责偏移_课程论文_小规模实测版.docx", "论文实测版", "Word"),
    "notes": ("工作流与证据记录.txt", "运行记录", "文本"),
    "experiment": ("experiment/小规模对照实验记录.txt", "对照实验记录", "文本"),
}
LOCK = Lock()
ACTIVE: set[str] = set()
EXECUTOR = ThreadPoolExecutor(max_workers=1)
MAX_INPUT = 5 * 1024 * 1024
ARXIV_TERMS = {**RESEARCH_KEYWORD_EXPANSIONS,
    "语义职责偏移": ["constraint drift", "constraint weakening", "agent handoff", "multi-agent misalignment"],
    "语义职责漂移": ["constraint drift", "constraint weakening", "agent handoff"],
    "职责偏移": ["constraint drift", "agent handoff"],
    "职责漂移": ["constraint drift", "agent handoff"],
    "多智能体": ["multi-agent systems"], "交接": ["agent handoff"],
    "约束弱化": ["constraint weakening"], "约束漂移": ["constraint drift"],
    "观察契约": ["observation contracts"], "动作边界": ["action boundary blindness"],
}

app = FastAPI(title="论文工作流", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])


@app.middleware("http")
async def local_mutations(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail": "请从本机工作流页面提交请求。"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def job_file(run_id: str) -> Path:
    return JOBS / run_id / "job.json"


def save_job(run_id: str, state: dict) -> None:
    path = job_file(run_id)
    staged = path.with_suffix(".tmp")
    staged.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    staged.replace(path)


def safe_run(run_id: str) -> Path:
    if re.fullmatch(r"[\w-]{1,96}", run_id, re.ASCII) is None:
        raise HTTPException(404, "运行不存在。")
    path = RUNS / run_id
    if path.resolve().parent != RUNS.resolve() or path.is_symlink():
        raise HTTPException(404, "运行不存在。")
    return path


def artifact_path(run_dir: Path, filename: str) -> Path | None:
    path = run_dir / filename
    if path.is_file() and path.resolve().is_relative_to(run_dir.resolve()):
        return path
    return None


def completed_step(run_dir: Path, step: str) -> bool:
    return all(artifact_path(run_dir, name) for name in STEP_OUTPUTS[step])


def read_state(run_id: str) -> dict:
    run_dir = safe_run(run_id)
    path = job_file(run_id)
    evidence = artifact_path(run_dir, "evidence.json")
    if not path.is_file() and not evidence:
        raise HTTPException(404, "运行不存在。")
    if path.is_file():
        state = read_json(path)
    else:
        assert evidence is not None
        state = {"topic": read_json(evidence)["topic"], "focus": "", "imported": True,
                 "updated_at": datetime.fromtimestamp(run_dir.stat().st_mtime, timezone.utc).isoformat()}

    with LOCK:
        active = run_id in ACTIVE
    phases = []
    for name, title in STEPS.items():
        if state.get("current") == name and active:
            status = "running"
        elif completed_step(run_dir, name):
            status = "done"
        elif state.get("failed") == name:
            status = "failed"
        elif state.get("current") == name:
            status = "interrupted"
        else:
            status = "pending"
        phases.append({"key": name, "title": title, "status": status})

    artifacts = []
    for name, (filename, title, kind) in ARTIFACTS.items():
        path = artifact_path(run_dir, filename)
        if path:
            artifacts.append({"key": name, "title": title, "filename": path.name, "kind": kind,
                              "bytes": path.stat().st_size})
    retrieval = artifact_path(run_dir, "retrieval.json")
    retrieval_data = read_json(retrieval) if retrieval else {}
    counts = {"evidence": len(read_json(evidence).get("sources", [])) if evidence else 0,
              "retrieved": len(retrieval_data.get("sources", []))}
    adopted = [{"text": item["text"], "sources": [f"{c.get('local_source') or c['title']} {c.get('locator') or ''}".strip()
                for c in item["citations"]]} for item in retrieval_data.get("adopted_basis", [])]
    return {"id": run_id, **state, "active": active, "steps": phases, "artifacts": artifacts, "counts": counts,
                 "adopted": adopted, "has_lab": any((run_dir/"lab").glob("*.json")) or (run_dir/"cross/pilot/results.json").is_file()}


def configured_environment() -> tuple[str, str]:
    config = dotenv_values(ROOT / ".env.bailian", encoding="utf-8-sig", interpolate=False)
    return tuple((os.environ.get(key) or config.get(key) or "").strip()
                 for key in ("DASHSCOPE_API_KEY", "DASHSCOPE_BASE_URL"))


def run_command(run_id: str, step: str, state: dict) -> None:
    run_dir = safe_run(run_id)
    python = project_python(ROOT)
    if step in {"draft", "paper"} and not python.is_file():
        raise ValueError("请在仓库根目录的 .venv 安装论文工作流依赖。")
    focus = state["focus"]
    if state.get("study_plan"):
        focus = "\n".join(filter(None, (focus, f"拟议实验与待验证事项\n{state['study_plan']}")))
    args = {
        "prepare": ["prepare", f"--topic={state['topic']}", "--source", str(job_file(run_id).parent / "input.jsonl"),
                    "--run-dir", str(run_dir)],
        "tutor": ["tutor", "--run-dir", str(run_dir)],
        "draft": ["draft", "--run-dir", str(run_dir), "--bailian", f"--focus={focus}"],
        "paper": ["paper", "--run-dir", str(run_dir), f"--focus={focus}", "--course"],
    }[step]
    if step == "tutor":
        queries = state.get("queries") or [state["topic"], state["focus"]]
        for query in dict.fromkeys(filter(None, queries)):
            args.append(f"--query={query}")
    result = subprocess.run([str(python) if python.is_file() else sys.executable, "-X", "utf8",
                             str(APP / "research_workflow.py"), *args], cwd=ROOT, capture_output=True,
                            env={**os.environ,"WORKFLOW_RUN_WRITER":state["writing_model"]} if step in ("draft","paper") else None,
                            encoding="utf-8", errors="replace")
    key, _ = configured_environment()
    log = result.stdout + "\n" + result.stderr
    if key:
        log = log.replace(key, "<已隐藏>")
    (job_file(run_id).parent / f"{step}.log").write_text(log, encoding="utf-8")
    if result.returncode or not completed_step(run_dir, step):
        details = [line.strip() for line in (result.stderr or result.stdout).splitlines()
                   if line.strip() and "returned non-zero exit status" not in line]
        message = details[-1] if details else f"{STEPS[step]}未生成预期文件。"
        if key:
            message = message.replace(key, "<已隐藏>")
        raise ValueError(message[-650:])


def process_run(run_id: str, target: str, state: dict) -> None:
    phase = target
    try:
        for phase in list(STEPS)[:list(STEPS).index(target) + 1]:
            if completed_step(safe_run(run_id), phase):
                continue
            state.update(current=phase, failed=None, error=None, updated_at=now())
            save_job(run_id, state)
            run_command(run_id, phase, state)
        state.update(current=None, updated_at=now())
    except (OSError, ValueError) as exc:
        state.update(current=None, failed=phase, error=str(exc), updated_at=now())
    finally:
        try:
            save_job(run_id, state)
        finally:
            with LOCK:
                ACTIVE.discard(run_id)


@app.get("/")
def index():
    return FileResponse(ASSETS / "index.html")


@app.get("/assets/{name}")
def asset(name: str):
    if name not in {"app.css", "app.js", "preparation.js", "studio.js", "studio.css", "analysis.js", "analysis.css", "editor.js", "editor.css","lab.js","lab.css","cpu.js","academic.js","academic.css"}:
        raise HTTPException(404)
    return FileResponse(ASSETS / name)


@app.get("/api/settings")
def settings():
    return {"example": EXAMPLE.is_file(), "bailian": all(configured_environment()),
            "writing_model": writer.writing_model(), "writing_models": writer.WRITING_MODELS,
            "tutor": project_python(TUTOR).is_file(), "writer": project_python(ROOT).is_file()}


@app.post("/api/settings/writing-model")
def select_writing_model(payload: dict):
    model = payload.get("model")
    if not isinstance(model, str) or model not in writer.WRITING_MODELS:
        raise HTTPException(422, "请选择列表中的写作模型。")
    with LOCK:
        path = writer.MODEL_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix("."+uuid4().hex+".tmp")
        try:
            temp.write_text(model+"\n",encoding="utf8")
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
    return {"writing_model":model}


@app.get("/api/preparation/materials")
def local_materials():
    return [{"name": path.name, "kind": FORMATS[path.suffix.lower()], "bytes": path.stat().st_size}
            for path in materials(LIBRARY)]


@app.get("/api/library/{filename}")
def library_pdf(filename: str):
    for path in materials(LIBRARY):
        if path.name == filename and path.suffix.lower() == ".pdf" and path.resolve().parent == LIBRARY.resolve():
            return FileResponse(path, media_type="application/pdf")
    raise HTTPException(404, "资料库中没有这份 PDF。")


def input_rows(payload: dict) -> tuple[list[dict], str]:
    if payload.get("use_example") is True and EXAMPLE.is_file():
        content = EXAMPLE.read_text(encoding="utf-8-sig")
        label = "语义职责偏移示例资料"
    else:
        content, filename = payload.get("content"), payload.get("filename")
        if not isinstance(content, str) or not isinstance(filename, str) or Path(filename).suffix.lower() != ".jsonl":
            raise HTTPException(422, "请上传 JSONL 资料或使用示例资料。")
        label = re.split(r"[/\\]", filename)[-1][:255]
    try:
        size = len(content.encode("utf-8"))
    except UnicodeError:
        raise HTTPException(422, "请提交 UTF-8 编码的 JSONL。") from None
    if not 0 < size <= MAX_INPUT:
        raise HTTPException(422, "JSONL 资料须非空且不超过 5 MB。")
    rows = []
    for number, line in enumerate(content.lstrip("\ufeff").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError
            json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (UnicodeError, ValueError, RecursionError):
            raise HTTPException(422, f"JSONL 第 {number} 行须是有效的 JSON 对象。") from None
        rows.append(row)
        if len(rows) > 500:
            raise HTTPException(422, "每次最多整理 500 条记录。")
    if not rows:
        raise HTTPException(422, "JSONL 没有资料记录。")
    return rows, label


def run_inspection(command: list[str], directory: Path, input_data: str | None = None) -> dict:
    try:
        result = subprocess.run(command, cwd=directory, input=input_data, capture_output=True,
                                encoding="utf-8", timeout=45, check=True)
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise HTTPException(422, "资料预检超时，请缩小页码范围或分批预检。") from None
    except (OSError, subprocess.CalledProcessError, ValueError):
        raise HTTPException(422, "资料预检失败，请检查文件或本地解析环境。") from None


@app.post("/api/preparation/inspect")
def inspect_input(payload: dict):
    warnings = []
    if "local_files" in payload:
        available = {path.name: path for path in materials(LIBRARY)}
        names = payload["local_files"]
        first, last = payload.get("first"), payload.get("last")
        if (not isinstance(names, list) or not 1 <= len(names) <= 12
                or any(not isinstance(name, str) or name not in available for name in names)):
            raise HTTPException(422, "请从资料文件夹选择 1–12 个文件。")
        if type(first) is not int or type(last) is not int or not 1 <= first <= last <= 2000 or last - first >= 12:
            raise HTTPException(422, "页码范围须介于 1–2000，每次每份材料最多读取 12 个单位。")
        output = extract_materials([available[name] for name in dict.fromkeys(names)], first, last)
        rows, warnings = output["rows"], output["warnings"]
    else:
        rows, _ = input_rows(payload)
    return inspect_rows(rows, warnings)


def extract_materials(paths: list[Path], first: int, last: int) -> dict:
    python = project_python(TUTOR)
    if not python.is_file():
        raise HTTPException(422, "请先安装项目 03 的文档解析环境。")
    return run_inspection([str(python), "-X", "utf8", str(APP / "workflow_intake.py"),
                           str(first), str(last), *(str(path) for path in paths)], ROOT)


def inspect_rows(rows: list[dict], warnings: list[str]) -> dict:
    review = run_inspection([sys.executable, "-X", "utf8", "-m", "tools.workflow_evidence", "--inspect"],
                            GATHERING, json.dumps(rows, ensure_ascii=False))
    return {**review, "total": len(rows), "warnings": warnings}


@app.post("/api/preparation/arxiv/search")
async def search_arxiv(payload: dict):
    description, terms = payload.get("description", ""), payload.get("terms", "")
    if not isinstance(description, str) or not isinstance(terms, str) or not 1 <= len(description.strip()) <= 300 or len(terms) > 300:
        raise HTTPException(422, "请填写 1–300 字的研究描述，英文检索词最多 300 字。")
    if terms.strip():
        queries = re.split(r"[,，;；\n]+", terms.strip())
    else:
        queries = [term for keyword, values in ARXIV_TERMS.items() if keyword in description for term in values]
        english = " ".join(re.findall(r"[A-Za-z0-9][A-Za-z0-9.+-]*", description))
        if english and not queries:
            queries.append(english)
        if not queries:
            queries.append(description.strip())
    queries = list(dict.fromkeys(clean for query in queries if (clean := re.sub(r'[^\w .+\-]+', ' ', query).strip())))[:8]
    if not queries:
        raise HTTPException(422, "请输入可检索的主题或英文关键词。")
    try:
        rows = await collect_arxiv(" OR ".join(f'all:"{query}"' for query in queries), 18)
    except (httpx.HTTPError, ParseError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        raise HTTPException(502, f"arXiv 检索暂不可用{f'（HTTP {status}）' if status else ''}，请稍后重试。") from None
    return {"queries": queries, "papers": rows}


def inspect_arxiv_pdf(identifier: str, title: str, first: int, last: int) -> dict:
    filename = identifier.replace("/", "-") + ".pdf"
    url = f"https://arxiv.org/pdf/{identifier}"
    with TemporaryDirectory(dir=RUNS) as directory:
        pdf = Path(directory) / filename
        try:
            with httpx.stream("GET", url, timeout=30) as response:
                response.raise_for_status()
                size = 0
                with pdf.open("wb") as handle:
                    for chunk in response.iter_bytes(65536):
                        size += len(chunk)
                        if size > MAX_FILE_SIZE:
                            raise HTTPException(422, "arXiv PDF 超过 25 MB，请用本地资料导入。")
                        handle.write(chunk)
        except httpx.HTTPError:
            raise HTTPException(502, "无法读取 arXiv PDF。可保留摘要或选用已有的本地 PDF。") from None
        with pdf.open("rb") as handle:
            if not handle.read(5).startswith(b"%PDF-"):
                raise HTTPException(502, "arXiv 返回的内容无法识别为 PDF。")
        extracted = extract_materials([pdf], first, last)
    for row in extracted["rows"]:
        page = re.fullmatch(r"第 (\d+) 页", row["locator"])[1]
        row.update(title=title, url=f"{url}#page={page}", arxiv_id=identifier)
    return inspect_rows(extracted["rows"], extracted["warnings"])


@app.post("/api/preparation/arxiv/pages")
async def arxiv_pages(payload: dict):
    identifier, title = payload.get("id"), payload.get("title", "")
    first, last = payload.get("first"), payload.get("last")
    if (not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier)
            or not re.search(r"v[1-9][0-9]*$", identifier) or not isinstance(title, str) or not 0 < len(title) <= 500):
        raise HTTPException(422, "请选择有版本编号的 arXiv 论文，以便准确定位 PDF 页码。")
    if type(first) is not int or type(last) is not int or not 1 <= first <= last <= 2000 or last - first >= 12:
        raise HTTPException(422, "请选择连续的 1–12 个 PDF 页。")
    RUNS.mkdir(parents=True, exist_ok=True)
    return await run_in_threadpool(partial(inspect_arxiv_pdf, identifier, title, first, last))


def manuscript_summary(directory):
    paper = artifact_path(directory,"paper.json")
    if not paper:
        return None
    article = read_json(paper)
    record = artifact_path(directory,"editor.json")
    versions = read_json(record).get("versions",[]) if record else []
    latest = versions[-1] if versions else {}
    return dict(title=latest.get("title") or article.get("title",""),
                number=len(versions) or 1, label=latest.get("label","初始稿"),
                date=latest.get("date") or datetime.fromtimestamp(paper.stat().st_mtime,timezone.utc).isoformat(),
                typeset=bool(latest and typeset_file(directory,latest,"pdf")))


@app.get("/api/runs")
def list_runs():
    existing = {path.parent.name for path in RUNS.glob("*/evidence.json")}
    jobs = {p.parent.name for p in JOBS.glob("*/job.json")}
    history = []
    for run_id in existing | jobs:
        try:
            state = read_state(run_id)
        except (HTTPException, OSError, ValueError, KeyError):
            continue
        summary = {key: state[key] for key in ("id", "topic", "updated_at", "active", "steps")}
        summary["from_qa"] = bool(state.get("parent_run"))
        summary["source"] = state.get("source", "历史导入")
        try:
            summary["manuscript"] = manuscript_summary(safe_run(run_id))
        except (ValueError, OSError, AttributeError, TypeError):
            summary["manuscript"] = None
        summary["writing_model"] = writer.WRITING_MODELS.get(state.get("writing_model"),"")
        summary["counts"] = state["counts"]
        summary["qa_count"] = sum(1 for f in (safe_run(run_id)/"qa").glob("*.json")
                                  if re.fullmatch("[a-f0-9]{32}",f.stem))
        summary["has_experiment"] = state["has_lab"] or any(item["key"] == "experiment" for item in state["artifacts"])
        history.append(summary)
    return sorted(history, key=lambda item: (item.get("manuscript") or {}).get("date",item["updated_at"]), reverse=True)


@app.post("/api/runs", status_code=201)
def create_run(payload: dict):
    topic, focus = payload.get("topic", ""), payload.get("focus", "")
    if not isinstance(topic, str) or not isinstance(focus, str):
        raise HTTPException(422, "研究主题和研究重点应为文本。")
    topic, focus = topic.strip(), focus.strip()
    if not 1 <= len(topic) <= 160 or len(focus) > 800:
        raise HTTPException(422, "研究主题须为 1–160 个字符，研究重点最多 800 个字符。")
    study_plan = payload.get("study_plan", "")
    if not isinstance(study_plan, str) or len(study_plan.strip()) > 600:
        raise HTTPException(422, "实验准备最多 600 个字符。")
    queries = payload.get("queries", [])
    if (not isinstance(queries, list) or len(queries) > 4
            or any(not isinstance(query, str) or len(query.strip()) > 800 for query in queries)):
        raise HTTPException(422, "检索问题最多 4 条，每条不超过 800 个字符。")
    queries = list(dict.fromkeys(query.strip() for query in queries if query.strip()))
    rows, label = input_rows(payload)
    run_id = f"web-{uuid4().hex[:12]}"
    path = job_file(run_id)
    path.parent.mkdir(parents=True)
    (path.parent / "input.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                                           encoding="utf-8")
    save_job(run_id, {"topic": topic, "focus": focus, "study_plan": study_plan.strip(),
                      "queries": queries, "source": label, "updated_at": now()})
    return read_state(run_id)


@app.get("/api/runs/{run_id}")
def detail(run_id: str):
    return read_state(run_id)


def reference_titles(directory):
    path = artifact_path(directory, "paper.json")
    refs = read_json(path).get("references", []) if path else []
    return {ref["id"]: ref["bibliographic_title"] for ref in refs
            if ref.get("id") and ref.get("bibliographic_title")}


@app.get("/api/runs/{run_id}/insights")
def insights(run_id: str, offset: int = Query(0, ge=0), limit: int = Query(6, ge=1, le=20),
             query: str = "", missing: bool = False):
    state = read_state(run_id)
    run_dir = safe_run(run_id)
    evidence_path = artifact_path(run_dir, "evidence.json")
    retrieval_path = artifact_path(run_dir, "retrieval.json")
    evidence = read_json(evidence_path).get("sources", []) if evidence_path else []
    retrieval = read_json(retrieval_path) if retrieval_path else {}
    retrieved = retrieval.get("sources", [])
    questions = {q: 0 for q in retrieval.get("queries", [])}
    fragments = {}
    for record in retrieved:
        matches = record.get("matches", [])
        for q in {q for match in matches for q in match.get("queries", [])}:
            if q in questions:
                questions[q] += 1
        fragments[record["id"]] = [match["text"] for match in matches if not query or query in match.get("queries", [])]
    hits = {record["id"]: record for record in retrieved}
    ranked = sorted(evidence, key=lambda item: item["id"] not in hits)
    if missing:
        ranked = [item for item in ranked if retrieval_path and item["id"] not in hits]
    elif query:
        ranked = [item for item in ranked if fragments.get(item["id"])]
    sources = []
    titles = reference_titles(run_dir)
    for source in ranked[offset:offset + limit]:
        hit = hits.get(source["id"])
        sources.append({
            "id": source["id"], "title": source["title"], "url": source["url"],
            "display_title": titles.get(source["id"], source["title"]),
            "local_source": source.get("local_source"), "locator": source.get("locator"),
            "label": source["material_label"], "matched": hit is not None,
            "excerpt": hit["matches"][0]["text"] if hit and hit.get("matches") else source["excerpt"],
            "fragments": fragments.get(source["id"], []),
        })

    experiment_path = artifact_path(run_dir, "experiment/experiment_results.json")
    experiment = None
    if experiment_path:
        trials = read_json(experiment_path).get("trials", [])
        if trials:
            arms = []
            for label in ("原始交接", "仅修复交接", "仅重做上游", "仅重做下游"):
                results = [trial for trial in trials if trial.get("arm") == label]
                if results:
                    arms.append({"label": label, "completed": sum(trial.get("completed") is True for trial in results),
                                 "total": len(results)})
            experiment = {"arms": arms, "cases": len({trial["case"] for trial in trials}), "trials": len(trials)}
    return {"sources": sources, "total": len(ranked), "retrieved": len(hits), "questions": questions,
            "retrieval_complete": state["steps"][1]["status"] == "done", "experiment": experiment}


def qa_directory(run_id: str) -> Path:
    directory = safe_run(run_id)
    if not artifact_path(directory, "retrieval.json"):
        raise HTTPException(409, "请先完成 03 证据检索。")
    return directory


def analysis_directories(directory):
    """Writing runs can consult upstream reports only for identical verified sources."""
    yield directory
    seen = {directory.name}
    current = directory
    while current.is_dir():
        parent_id = read_state(current.name).get("parent_run")
        if not parent_id or parent_id in seen:
            break
        seen.add(parent_id)
        parent = safe_run(parent_id)
        if not artifact_path(parent, "retrieval.json") or not artifact_path(parent, "evidence.json"):
            break
        if catalog(current)[1] != catalog(parent)[1]:
            break
        yield parent
        current = parent


def analysis_report(directory, identifier):
    if not re.fullmatch(r"[a-f0-9]{32}", identifier):
        raise HTTPException(404, "分析记录不存在。")
    for origin in analysis_directories(directory):
        path = artifact_path(origin, f"analysis/{identifier}.json")
        if path:
            return read_json(path)
    raise HTTPException(404, "分析记录不存在。")


@app.get("/api/runs/{run_id}/analysis")
def analysis_list(run_id: str, report: str = ""):
    directory = qa_directory(run_id)
    if report:
        return analysis_report(directory, report)
    papers, fragments = catalog(directory)
    titles = reference_titles(directory)
    for paper in papers.values():
        paper["title"] = titles.get(fragments[paper["keys"][0]]["id"], paper["title"])
    history = {}
    for origin in analysis_directories(directory):
        records = []
        for p in (origin / "analysis").glob("*.json"):
            if not re.fullmatch(r"[a-f0-9]{32}", p.stem) or not artifact_path(origin, f"analysis/{p.name}"):
                continue
            data = read_json(p)
            records.append({"id": p.stem, "date": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat(),
                            "count": len(data["papers"]), "inherited": origin != directory})
        for item in sorted(records, key=lambda r: (r["count"] if r["inherited"] else 0, r["date"]), reverse=True):
            history.setdefault(item["id"], item)
    return {"papers": list(papers.values()), "history": list(history.values())}


@app.post("/api/runs/{run_id}/analysis")
def build_analysis(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    ids, focus = payload.get("ids"), payload.get("focus", "")
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 8 or
            any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids)
            or not set(ids) <= catalog(directory)[0].keys()
            or not isinstance(focus, str) or len(focus) > 300):
        raise HTTPException(422, "请选择 1–8 份本项目文献，问题最多 300 字。")
    try:
        result = subprocess.run([str(project_python(ROOT)), "-X", "utf8", str(APP / "workflow_analysis.py"),
                                 str(directory)], input=json.dumps({"ids": ids, "focus": focus.strip()}),
                                capture_output=True, encoding="utf-8", timeout=360)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "分析超时，请减少文献数量后重试。") from None
    except OSError:
        raise HTTPException(503, "写作环境不可用。") from None
    if result.returncode:
        raise HTTPException(502, "分析未完成，请检查百炼连接和检索片段后重试。")
    return analysis_report(directory, result.stdout.strip())


def typeset_file(directory, version, fmt):
    if fmt not in ("pdf","zip"):
        return None
    return artifact_path(directory, f"typeset/{editor.archive_key(version)}/paper.{fmt}")


@app.get("/api/runs/{run_id}/versions/{number}/typeset/{fmt}")
def typeset_download(run_id: str, number: int, fmt: str):
    directory = qa_directory(run_id)
    versions = editor.load(directory)["versions"]
    path = typeset_file(directory,versions[number-1],fmt) if 1 <= number <= len(versions) else None
    if not path:
        raise HTTPException(404,"此版本没有对应的排版存档。")
    return FileResponse(path,filename=f"paper-V{number}.{fmt}")


def editor_data(directory):
    data = editor.load(directory)
    data["typeset"] = {str(i):[fmt for fmt in ("pdf","zip") if typeset_file(directory,v,fmt)]
                       for i,v in enumerate(data["versions"],1)}
    data["checks"] = editor.checks(data) if data["versions"] else []
    plan = artifact_path(directory,"proposal.json")
    if plan and "opportunities" not in data:
        data["opportunities"] = academic.opportunities(read_json(plan),data["sources"])
    if data["versions"]:
        version = data["versions"][-1]
        data["english"] = academic.is_english(academic.article_fields(data,version))
        try:
            jobs = publication.linked_jobs(directory,version)
            data["figures"] = publication.charts(data,version,jobs)
            data["statistics"] = publication.classification_table(data["figures"])
        except (KeyError, TypeError, ValueError, OSError):
            data["publication_error"] = "无法核实此版本的实验记录，请检查后再导出。"
    return data


@app.get("/api/runs/{run_id}/publication/{fmt}")
@app.post("/api/runs/{run_id}/publication/{fmt}")
def export_publication(run_id: str, fmt: str, revision: int, figure: int = -1, candidate: bool = False,
                       details: dict[str,str] | None = None):
    directory = qa_directory(run_id)
    book = editor.load(directory)
    if revision != book["revision"] or not book["versions"]:
        raise HTTPException(409, "请刷新稿件后重试。")
    if candidate:
        try:
            academic.accept(book,now())
        except ValueError as error:
            raise HTTPException(409,str(error)) from None
    version = book["versions"][-1]
    if not candidate and not any((details or {}).values()):
        archived = typeset_file(directory,version,fmt)
        if archived:
            return FileResponse(archived,filename=f"paper-V{len(book['versions'])}.{fmt}")
    try:
        figures = publication.charts(book,version,publication.linked_jobs(directory,version))
        if fmt=="png" and 0 <= figure < len(figures):
            return Response(publication.draw(figures[figure]),media_type="image/png")
        types = {"pdf":"application/pdf","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "zip":"application/zip"}
        if fmt not in types:
            raise HTTPException(404,"此导出格式或图片不存在。")
        details=details or {}
        blocks = publication.blocks(book,version,figures,details.get("author","").strip(),
                                    details.get("affiliation","").strip())
        images = [publication.draw(chart) for chart in figures]
        if fmt=="zip":
            content = publication.render_tex(blocks,figures,images,version)
        else:
            content = (publication.render_word if fmt=="docx" else publication.render_pdf)(blocks,figures,images)
    except ImportError:
        raise HTTPException(503,"请在 04 环境安装 matplotlib、python-docx 和 reportlab。") from None
    except (KeyError,ValueError,TypeError,OSError) as exc:
        raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else "请检查文稿和实验记录。") from None
    name = "candidate" if candidate else "V"+str(len(book["versions"]))
    return Response(content,media_type=types[fmt],headers={"Content-Disposition":f'attachment; filename="paper-{name}.{fmt}"'})


@app.get("/api/runs/{run_id}/editor")
def editor_state(run_id: str):
    return editor_data(qa_directory(run_id))


@app.get("/api/runs/{run_id}/editor/enhance")
def enhancement_preview(run_id: str, section: str, revision: int):
    directory = qa_directory(run_id)
    book = editor.load(directory)
    if revision != book["revision"]:
        raise HTTPException(409,"论文已更新，请刷新后重试。")
    try:
        return enhance.preview(directory, book, section)
    except (KeyError, ValueError, TypeError, OSError):
        raise HTTPException(422,"无法核实章节或实验记录，请检查当前版本。") from None


REVIEW_TASKS = {}


def review_worker(directory, snapshot, version):
    task = dict(version=version, status="failed")
    try:
        worker = subprocess.run(
            [str(project_python(ROOT)), "-X", "utf8", str(APP/"workflow_editor.py"),
             str(directory), "--review-snapshot"],
            input=json.dumps(dict(action="review", snapshot=snapshot)),
            capture_output=True, encoding="utf8", timeout=360)
        if worker.returncode:
            detail = worker.stderr.strip()
            if detail.startswith(("上下文过长", "审稿意见缺少", "百炼", "请在 .env.bailian")) and "\n" not in detail:
                task["message"] = detail[:180]
            else:
                task["message"] = "未收到有效审稿结果，请检查百炼配置后重试。"
            return
        issues = json.loads(worker.stdout)
        if not isinstance(issues,list):
            raise ValueError()
        with LOCK:
            data = editor.load(directory)
            if data["versions"][version-1] != snapshot["versions"][0]:
                task["message"] = "原稿已变化，请重新审稿。"
                return
            date = now()
            data["reviews"][str(version)] = dict(issues=issues,date=date)
            # Review annotations must not invalidate a chapter being edited.
            editor.save(directory,data,review_only=True)
            task.update(status="done",date=date)
    except subprocess.TimeoutExpired:
        task["message"] = "审稿超过 6 分钟，已停止。可重试，原有意见已保留。"
    except Exception:
        task["message"] = "审稿处理或保存失败，请刷新后重试。"
    finally:
        with LOCK:
            REVIEW_TASKS[directory] = task


@app.get("/api/runs/{run_id}/review")
def review_status(run_id: str):
    directory = qa_directory(run_id)
    with LOCK:
        return REVIEW_TASKS.get(directory, {"status":"idle"})


@app.post("/api/runs/{run_id}/review",status_code=202)
def start_review(run_id: str,payload: dict):
    directory = qa_directory(run_id)
    with LOCK:
        active = REVIEW_TASKS.get(directory)
        if active and active["status"]=="running":
            return active
        book = editor.load(directory)
        version = len(book["versions"])
        if not version or payload.get("version") != version:
            raise HTTPException(409,"论文版本已变化，请重新打开审稿页。")
        snapshot = {k:book[k] for k in ("title","abstract","results","sources")}
        snapshot["versions"] = [book["versions"][-1]]
        task = dict(version=version,status="running",started=now())
        REVIEW_TASKS[directory] = task
        Thread(target=review_worker,args=(directory,snapshot,version),daemon=True).start()
        return task


@app.post("/api/runs/{run_id}/editor")
def editor_update(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    action = payload.get("action")
    def current():
        data = editor.load(directory)
        if payload.get("revision") != data["revision"]:
            raise HTTPException(409, "项目已更新，请刷新后重试。")
        return data

    result = None
    if action in ("expand", "review","gaps","polish"):
        if action=="gaps" and not artifact_path(directory,"proposal.json"):
            raise HTTPException(409, "请先完成研究方案。")
        if not current()["versions"] and action!="gaps":
            raise HTTPException(409, "请先生成论文。")
        try:
            worker = subprocess.run([str(project_python(ROOT)), "-X", "utf8", str(APP / "workflow_editor.py"),
                                     str(directory)], input=json.dumps(payload), capture_output=True,
                                    encoding="utf8", timeout=360)
        except (OSError, subprocess.TimeoutExpired):
            raise HTTPException(503, "写作服务不可用或超时。") from None
        if worker.returncode:
            raise HTTPException(502, "模型未返回有效结果，请核对章节要求、引用与百炼连接。")
        result = json.loads(worker.stdout)
    with LOCK:
        data = current()
        try:
            if action=="gaps":
                data["opportunities"] = result
            elif action=="polish":
                data["english_candidate"] = dict(base=len(data["versions"]),fields=result,date=now())
            elif action=="enhance":
                enhance.apply(directory,data,payload,now())
            elif action=="supplement":
                data["supplement"] = academic.followup()
            elif action == "expand":
                data["suggestions"][payload["section"]] = result
            elif action == "review":
                data["reviews"][str(len(data["versions"]))] = {"issues":result,"date":now()}
            else:
                editor.revise(data,payload)
            editor.save(directory,data)
        except (ValueError, TypeError, AttributeError, KeyError) as error:
            raise HTTPException(422, str(error)) from None
    return editor_data(directory)


def qa_files(directory):
    files = {}
    for source in analysis_directories(directory):
        for path in (source/"qa").glob("*.json"):
            if re.fullmatch("[a-f0-9]{32}",path.stem) and artifact_path(source,"qa/"+path.name):
                files.setdefault(path.stem,path)
    return files


@app.get("/api/runs/{run_id}/qa")
def qa_history(run_id: str):
    directory = qa_directory(run_id)
    answers = []
    for path in sorted(qa_files(directory).values(),key=lambda p:p.stat().st_mtime):
        item = read_json(path)
        answers.append(dict(item,id=path.stem,inherited=path.parent.parent!=directory))
    return answers


@app.post("/api/runs/{run_id}/qa")
def ask_question(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    question = payload.get("question")
    if not isinstance(question, str) or not 1 <= len(question.strip()) <= 800:
        raise HTTPException(422, "请填写 1–800 字的问题。")
    try:
        result = subprocess.run([str(project_python(ROOT)), "-X", "utf8", str(APP / "workflow_qa.py"), str(directory)],
                                input=question.strip(), capture_output=True, encoding="utf-8", timeout=240)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "问答超时，请缩小问题范围再试。") from None
    except OSError:
        raise HTTPException(503, "请先安装工作流写作环境。") from None
    if result.returncode:
        raise HTTPException(502, "问答失败，请检查百炼配置、检索证据和网络。")
    answer = json.loads(result.stdout)
    answer["id"] = uuid4().hex
    folder = directory / "qa"
    folder.mkdir(exist_ok=True)
    staged = folder / (answer["id"] + ".tmp")
    staged.write_text(json.dumps(answer, ensure_ascii=False, indent=2), encoding="utf-8")
    staged.replace(staged.with_suffix(".json"))
    return answer


@app.post("/api/runs/{run_id}/qa/adopt")
def adopt_answers(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    parent = read_state(run_id)
    selected = payload.get("claims")
    if (not isinstance(selected, list) or not 1 <= len(selected) <= 40 or
            any(not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}/[0-5]", key) for key in selected)):
        raise HTTPException(422, "请勾选 1–40 条回答。")
    retrieval = read_json(directory / "retrieval.json")
    basis = {item["key"]: item for item in retrieval.get("adopted_basis", [])}
    available = qa_files(directory)
    for key in sorted(set(selected)):
        identifier, index = key.split("/")
        path = available.get(identifier)
        if not path:
            raise HTTPException(422, "回答不属于本次运行。")
        answer = read_json(path)
        if int(index) >= len(answer["claims"]):
            raise HTTPException(422, "所选判断不存在。")
        basis[key] = {"key": key, "question": answer["question"], **answer["claims"][int(index)]}
    return writing_run(run_id, directory, parent, retrieval, basis, "问答采纳")


@app.post("/api/runs/{run_id}/analysis/adopt")
def adopt_analysis(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    report = analysis_report(directory, str(payload.get("report")))
    retrieval = read_json(directory / "retrieval.json")
    basis = {item["key"]: item for item in retrieval.get("adopted_basis", [])}
    choices = {}
    for paper in report["papers"]:
        for dim, cell in paper["cells"].items():
            choices[paper["id"] + "/" + dim] = (paper["name"] + " · " + dim, cell["text"], [cell["key"]])
    for name, item in report["summaries"].items():
        if name != "待验证问题":
            choices[name] = (name, item["text"], item["keys"])
    selected = payload.get("claims")
    if (not isinstance(selected, list) or not 1 <= len(selected) <= 40 or
            any(not isinstance(key, str) or key not in choices for key in selected)):
        raise HTTPException(422, "请选择 1–40 条有效判断。")
    for key in selected:
        question, text, keys = choices[key]
        identifier = report["id"] + "/" + key
        basis[identifier] = {"key": identifier, "question": question, "text": text,
                             "citations": [report["fragments"][k] for k in keys]}
    return writing_run(run_id, directory, read_state(run_id), retrieval, basis, "文献分析采纳")


def writing_run(run_id, directory, parent, retrieval, basis, source):
    retrieval["adopted_basis"] = list(basis.values())
    signature = json.dumps([run_id, sorted(basis)], ensure_ascii=False)
    child = "web-" + sha256(signature.encode()).hexdigest()[:16]
    target = safe_run(child)
    with LOCK:
        if not target.exists():
            with TemporaryDirectory(dir=JOBS if JOBS.exists() else RUNS) as temp:
                staged = Path(temp) / "writing"
                staged.mkdir()
                (staged / "evidence.json").write_bytes((directory / "evidence.json").read_bytes())
                (staged / "retrieval.json").write_text(json.dumps(retrieval, ensure_ascii=False, indent=2), encoding="utf-8")
                job_file(child).parent.mkdir(parents=True, exist_ok=True)
                save_job(child, {"topic": parent["topic"], "focus": parent.get("focus", ""),
                                 "study_plan": parent.get("study_plan", ""), "parent_run": run_id,
                                 "queries": parent.get("queries", []), "source": source, "updated_at": now()})
                staged.rename(target)
    return {"run_id": child, "count": len(basis)}


@app.post("/api/runs/{run_id}/start", status_code=202)
def start(run_id: str, payload: dict):
    state = read_state(run_id)
    target = payload.get("target")
    if not isinstance(target, str) or target not in STEPS:
        raise HTTPException(422, "工作阶段无效。")
    if state.get("imported"):
        raise HTTPException(409, "导入的历史运行可查看和下载，请新建运行以执行阶段。")
    if completed_step(safe_run(run_id), target):
        return state
    if target != "prepare" and not all(configured_environment()):
        raise HTTPException(422, "请先在 .env.bailian 配置百炼。")
    if target != "prepare" and not completed_step(safe_run(run_id), "tutor") and not project_python(TUTOR).is_file():
        raise HTTPException(422, "请先安装项目 03 的 DeepTutor 环境。")
    if target in {"draft", "paper"} and not project_python(ROOT).is_file():
        raise HTTPException(422, "请先在仓库根目录的 .venv 安装论文工作流依赖。")
    with LOCK:
        if ACTIVE:
            raise HTTPException(409, "另一项运行正在处理，请稍后再试。")
        state = read_json(job_file(run_id))
        state.update(current=None, failed=None, error=None, updated_at=now(), writing_model=writer.writing_model())
        save_job(run_id, state)
        ACTIVE.add(run_id)
        EXECUTOR.submit(process_run, run_id, target, state)
    return read_state(run_id)


@app.get("/api/runs/{run_id}/artifact/{artifact}")
def download(run_id: str, artifact: str):
    state = read_state(run_id)
    if artifact not in {item["key"] for item in state["artifacts"]}:
        raise HTTPException(404, "文件不存在。")
    path = artifact_path(safe_run(run_id), ARTIFACTS[artifact][0])
    if path is None:
        raise HTTPException(404, "文件不存在。")
    return FileResponse(path, filename=path.name)


def lab_folder(directory, kind="lab"):
    folder = directory / kind
    if folder.resolve().parent != directory.resolve() or folder.is_symlink():
        raise HTTPException(400, "实验路径无效")
    return folder


def lab_path(folder, identifier):
    if not isinstance(identifier, str) or not re.fullmatch("[0-9a-f]{32}", identifier):
        raise HTTPException(404, "实验不存在")
    path = folder / (identifier+".json")
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "实验不存在")
    return path


CROSS_ACTIVE = {}


def cross_folder(run_id):
    folder = lab_folder(lab_folder(qa_directory(run_id), "cross"), "pilot")
    lab_folder(folder, "requests")
    return folder


@app.get("/api/runs/{run_id}/cross")
def cross_view(run_id: str):
    folder = cross_folder(run_id)
    with lab.GUARD:
        result = folder/"results.json"
        status = folder/"status.json"
        return dict(total=cross.TOTAL, completed=len(list((folder/"requests").glob("*.json"))),
                    active=folder in CROSS_ACTIVE, result=read_json(result) if result.is_file() else None,
                    message=read_json(status)["message"] if status.is_file() else "")


@app.post("/api/runs/{run_id}/cross")
def cross_control(run_id: str, payload: dict):
    folder = cross_folder(run_id)
    with lab.GUARD:
        if payload.get("action")=="stop" and folder in CROSS_ACTIVE:
            CROSS_ACTIVE[folder].set()
        elif payload.get("action")=="start" and payload.get("calls")==cross.TOTAL:
            credentials=configured_environment()
            if not all(credentials):
                raise HTTPException(409,"请配置百炼凭据。")
            if folder in CROSS_ACTIVE or (folder/"results.json").exists():
                raise HTTPException(409,"每个研究运行保留一轮交叉实验，已有记录请刷新查看。")
            folder.mkdir(parents=True,exist_ok=True)
            event=Event()
            def worker():
                message=""
                try:
                    cross.run(folder,credentials,event)
                except InterruptedError:
                    message="已暂停。继续时复用成功记录。"
                except Exception as exc:
                    message="实验中断，已保存进度。请检查配置并继续。"+type(exc).__name__
                finally:
                    with lab.GUARD:
                        CROSS_ACTIVE.pop(folder,None)
                        lab.save(folder/"status.json",dict(message=message))
            lab.save(folder/"status.json",dict(message=""))
            CROSS_ACTIVE[folder]=event
            Thread(target=worker,daemon=True).start()
        else:
            raise HTTPException(409,"状态已变化，请刷新重试。")
    return cross_view(run_id)


@app.get("/api/runs/{run_id}/cross/decisions")
def cross_csv(run_id: str):
    folder = cross_folder(run_id)
    if not (folder/"results.json").is_file():
        raise HTTPException(409,"实验尚未完成")
    return FileResponse(folder/"decisions.csv",filename="cross-decisions.csv")


@app.get("/api/runs/{run_id}/lab")
def lab_view(run_id: str, selected: str = ""):
    directory = qa_directory(run_id)
    folder = lab_folder(directory)
    with lab.GUARD:
        history = []
        for f in folder.glob("*.json"):
            item = lab.read(lab_path(folder, f.stem))
            history.append({k:item[k] for k in ("id","date","status")})
        history.sort(key=lambda h:h["date"], reverse=True)
        job = None
        if history:
            path = lab_path(folder, selected or history[0]["id"])
            job = lab.read(path)
            job.update(stats=lab.summarize(job), active=path in lab.ACTIVE,
                       report=lab.report(job) if job["status"]=="done" else "")
    book = editor.load(directory)
    version = book["versions"][-1] if book["versions"] else {}
    proposal = artifact_path(directory,"proposal.json")
    plan = read_json(proposal) if proposal else {}
    try:
        jobs = publication.linked_jobs(directory,version)
    except (KeyError,ValueError,TypeError,OSError):
        jobs = {}
    followup = academic.recommendations(book,job,lab.cases(),read_state(run_id)["topic"],
                    [j["result"] for j in jobs.values() if "result" in j])
    followup["tests"]=[item["test"] for item in book.get("opportunities",plan.get("opportunities",[]))
                       if item.get("test")]
    return dict(history=history, job=job, cases=lab.cases(), revision=book["revision"],followup=followup,
                version=len(book["versions"]), applied=version.get("lab_id"),
                plan={k:plan[k] for k in ("research_question","hypothesis","baseline","metrics","method") if k in plan})


@app.post("/api/runs/{run_id}/lab")
def lab_control(run_id: str, payload: dict):
    directory = qa_directory(run_id)
    folder = lab_folder(directory)
    action = payload.get("action")
    try:
        with lab.GUARD:
            if action=="start":
                folder.mkdir(exist_ok=True)
                job = lab.design(payload)
                path = folder/(job["id"]+".json")
            else:
                path = lab_path(folder,payload.get("id"))
                job = lab.read(path)
            if action in ("start","resume"):
                if any(p.parent==folder for p in lab.ACTIVE):
                    raise ValueError("当前项目还有实验正在执行，请稍后再试。")
                if action=="resume":
                    if job["status"]!="paused":
                        raise ValueError("只能继续已暂停的实验。")
                    limit, minutes = payload.get("limit"), payload.get("minutes")
                    if type(limit)!=int or not len(job["attempts"]) < limit <= 600 or type(minutes)!=int or not job["elapsed"]/60 < minutes <= 180:
                        raise ValueError("总预算需大于已使用量，最多 600 次、180 分钟。")
                    job.update(limit=limit, seconds=minutes*60)
                lab.launch(path,job,configured_environment())
            elif action in ("pause","stop"):
                if job["status"] not in ("running","paused"):
                    raise ValueError("实验已结束。")
                job.update(status="paused" if action=="pause" else "stopped",message="已保留原始记录")
                lab.save(path,job)
            elif action=="apply":
                apply_experiment(directory,payload,job,lab.report(job),"lab")
            else:
                raise ValueError("操作无效")
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    return lab_view(run_id,job["id"])



def apply_experiment(directory,payload,job,report,kind):
    with LOCK:
        book = editor.load(directory)
        if book["revision"]!=payload.get("revision"):
            raise HTTPException(409,"论文已更新，请刷新后重试。")
        if not book["versions"] or "evaluation" not in book["sections"]:
            raise ValueError("请先生成含实验设计章节的论文。")
        previous = book["versions"][-1].copy()
        previous.pop("enhancement",None)
        if kind=="cpu" and job["mode"]=="baseline":
            kind="baseline"
        # Migrate older single-classifier versions before appending a second run.
        if previous.get("cpu_id"):
            record=read_json(lab_path(lab_folder(directory,"cpu"),previous["cpu_id"]))
            if record["mode"]=="baseline":
                previous["baseline_id"]=previous.pop("cpu_id")
                if previous.get("reports",{}).get("cpu"):
                    previous["reports"]=previous["reports"].copy()
                    previous["reports"]["baseline"]=previous["reports"].pop("cpu")
        if previous.get(kind+"_id")==job["id"]:
            raise ValueError("当前版本已采纳此实验。")
        reports = previous.get("reports",{}).copy()
        if not reports and previous.get("lab_id"):
            reports["lab"]=previous["results"]
        if academic.is_english(academic.article_fields(book,previous)):
            reports = {}
            for old in publication.linked_jobs(directory,previous):
                if old==kind:
                    continue
                original = read_json(lab_path(lab_folder(directory,"lab" if old=="lab" else "cpu"),previous[old+"_id"]))
                reports[old]=publication.report_en(original,old)
            report=publication.report_en(job,kind)
        reports[kind]=report
        label={"cpu":"CPU 分类","baseline":"字段基线","tree":"实验树消融","lab":"合成预实验"}[kind]
        book["versions"].append({**previous,"date":now(),"label":label+" · "+job["id"][:8],
            "reports":reports,"results":"\n\n".join(reports.values()),kind+"_id":job["id"]})
        editor.save(directory,book)


@app.get("/api/cpu/status")
def cpu_status():
    return cpu.probe()


@app.get("/api/runs/{run_id}/cpu")
def cpu_view(run_id: str, selected: str="", group: str=""):
    directory=qa_directory(run_id)
    folder=lab_folder(directory,"cpu")
    history=[]
    with cpu.LOCK:
        for path in folder.glob("*.json"):
            item=read_json(lab_path(folder,path.stem))
            if group and (group=="tree") != (item["mode"]=="tree"):
                continue
            if path not in cpu.RUNNING and item["status"] not in ("完成","失败","已停止"):
                item["status"]="中断"
            history.append({k:item[k] for k in ("id","date","mode","status")})
        history.sort(key=lambda item:item["date"],reverse=True)
        job=None
        if selected and not any(item["id"]==selected for item in history):
            raise HTTPException(404,"此实验不在当前分组中。")
        if history:
            path=lab_path(folder,selected or history[0]["id"])
            job=read_json(path)
            job["active"]=path in cpu.RUNNING
            if not job["active"]:
                job["status"]=next(h["status"] for h in history if h["id"]==job["id"])
            if job["status"]=="完成" and job["mode"]!="custom":
                job["report"]=cpu.report(job)
        busy=bool(cpu.RUNNING)
    book=editor.load(directory)
    latest=book["versions"][-1] if book["versions"] else {}
    applied=latest.get("tree_id" if job and job["mode"]=="tree" else "cpu_id")
    if job and job["mode"]=="baseline":
        applied=latest.get("baseline_id",applied)
    return dict(job=job,history=history,busy=busy,version=len(book["versions"]),
                applied=applied,revision=book["revision"],
                hasPlan=bool(artifact_path(directory,"proposal.json")))


@app.post("/api/runs/{run_id}/cpu")
def cpu_control(run_id: str,payload: dict):
    directory=qa_directory(run_id)
    folder=lab_folder(directory,"cpu")
    action=payload.get("action")
    try:
        if action=="start":
            plan_path=artifact_path(directory,"proposal.json")
            plan=read_json(plan_path) if plan_path else {}
            job=cpu.create(payload,{k:str(plan[k])[:1500] for k in ("research_question","hypothesis","method","metrics","baseline") if k in plan})
            folder.mkdir(exist_ok=True)
            path=folder/(job["id"]+".json")
            cpu.launch(path,job,configured_environment())
        else:
            path=lab_path(folder,payload.get("id"))
            with cpu.LOCK:
                job=read_json(path)
                if action=="stop" and path in cpu.RUNNING:
                    cpu.RUNNING[path].set()
                elif action=="apply":
                    apply_experiment(directory,payload,job,cpu.report(job),"tree" if job["mode"]=="tree" else "cpu")
                else:
                    raise ValueError("操作无效或实验已结束。")
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    return cpu_view(run_id,job["id"],"tree" if job["mode"]=="tree" else "cpu")

