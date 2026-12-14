"""Run the research workflow across Intelligence Gathering, DeepTutor and AI-Researcher."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


APP = Path(__file__).resolve().parent
ROOT = APP.parent
GATHERING = ROOT / "projects/project-04-Intelligence Gathering"
TUTOR = ROOT / "projects/project-03-deeptutor"
RESEARCHER = ROOT / "projects/project-01-ai-researcher"


def project_python(project: Path) -> Path:
    return project / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} 应包含一个 JSON 对象。")
    return value


def prepare(args: argparse.Namespace) -> None:
    source = args.source.resolve(strict=True)
    run_dir = (args.run_dir or ROOT / "output/research-workflow" / uuid4().hex).resolve()
    topic = args.topic.strip()
    if not topic or not 1 <= args.limit <= 5000:
        raise ValueError("请填写研究主题，--limit 范围为 1 到 5000。")
    if source.suffix.lower() != ".jsonl" or not source.is_file():
        raise ValueError("--source 需要一个本地 JSONL 文件。")
    if run_dir.exists():
        raise FileExistsError(f"运行目录已存在，请选择新目录：{run_dir}")
    local_python = project_python(GATHERING)
    python = args.python_04 or (str(local_python) if local_python.is_file() else sys.executable)
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=run_dir.parent) as workspace:
        staged = Path(workspace) / "evidence"
        subprocess.run(
            [python, "-X", "utf8", "-m", "tools.workflow_evidence", str(source), str(staged), topic, str(args.limit)],
            check=True,
            cwd=GATHERING,
        )
        staged.rename(run_dir)
    print(f"04 已完成，03 待导入和检索：{run_dir}")


def match_sources(bundle: dict, search: dict) -> list[dict]:
    """Resolve each DeepTutor citation to its original 04 record and check the text."""
    by_file = {record["file"]: record for record in bundle["sources"]}
    matches = {}
    hits = search.get("sources")
    if not isinstance(hits, list) or not hits:
        raise ValueError("03 没有返回带来源的检索结果。")
    for hit in hits:
        if not isinstance(hit, dict):
            raise ValueError("03 的 sources 应包含引用对象。")
        source = hit.get("source") or hit.get("title")
        name = re.split(r"[/\\]", source)[-1] if isinstance(source, str) else ""
        if name not in by_file:
            raise ValueError(f"03 的引用不属于本次证据包：{name or '缺少文件名'}")

        record = by_file[name]
        excerpt = hit.get("content")
        excerpt = " ".join(excerpt.split()) if isinstance(excerpt, str) else ""
        if not excerpt or excerpt not in record["excerpt"]:
            raise ValueError(f"03 的检索片段与 04 的原始记录不匹配：{record['id']}")
        citation = matches.setdefault(record["id"], {
            "id": record["id"],
            "file": name,
            "title": record["title"],
            "url": record["url"],
            "material_type": record["material_type"],
            "material_label": record["material_label"],
            "matches": [],
        })
        if record.get("local_source"):
            citation.update(local_source=record["local_source"], locator=record["locator"])
        fragment = {"text": excerpt, "chunk_id": hit.get("chunk_id")}
        if "queries" in search:
            labels = hit.get("queries")
            if not isinstance(labels, list) or not labels or any(q not in search["queries"] for q in labels):
                raise ValueError("检索片段缺少有效的查询来源。")
            fragment["queries"] = list(dict.fromkeys(labels))
        if fragment not in citation["matches"]:
            citation["matches"].append(fragment)
    return list(matches.values())


def retrieve(args: argparse.Namespace) -> None:
    run_dir = args.run_dir.resolve()
    bundle = read_json(run_dir / "evidence.json")
    search = read_json(args.search_json)
    if "queries" in search and (not isinstance(search["queries"], list)
                                or any(not isinstance(q, str) or not q.strip() for q in search["queries"])):
        raise ValueError("检索问题列表无效。")
    citations = match_sources(bundle, search)
    request = {
        "topic": bundle["topic"],
        "query": search.get("query") or bundle["topic"],
        "sources": citations,
    }
    path = run_dir / "retrieval.json"
    if "queries" in search:
        request["queries"] = search["queries"]
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(request, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    except FileExistsError:
        if read_json(path) != request:
            raise ValueError("本次运行已有不同的检索证据。请为新的检索结果创建独立运行目录。") from None
    print(f"03 的引用已核验，01 可读取：{path}")


def draft(args: argparse.Namespace) -> None:
    run_dir = args.run_dir.resolve()
    proposal_input = ["--bailian"] if args.bailian else [str(args.proposal_json.resolve())]
    subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "research_agent.workflow_draft", str(run_dir), *proposal_input,
         f"--focus={args.focus}"],
        check=True,
        cwd=RESEARCHER,
    )


def tutor(args: argparse.Namespace) -> None:
    run_dir = args.run_dir.resolve()
    if (run_dir / "retrieval.json").is_file():
        raise ValueError("本次运行已有检索证据。请另建运行以更换检索问题。")
    python = project_python(TUTOR)
    if not python.is_file():
        raise FileNotFoundError("请先安装项目 03 的 DeepTutor 独立环境。")
    topic = read_json(run_dir / "evidence.json")["topic"]
    queries = args.query or [topic]
    query_args = [f"--query={query}" for query in queries]
    subprocess.run([str(python), "-X", "utf8", str(APP / "workflow_tutor.py"), str(run_dir), *query_args],
                   check=True, cwd=ROOT)


def serve(args: argparse.Namespace) -> None:
    python = project_python(GATHERING)
    if not python.is_file():
        raise FileNotFoundError("请先安装项目 04 的 Python 环境。")
    subprocess.run([str(python), "-X", "utf8", "-m", "uvicorn", "workflow_web:app",
                    "--host", "127.0.0.1", "--port", str(args.port), "--no-access-log"], cwd=APP, check=True)


def paper(args: argparse.Namespace) -> None:
    format_args = ["--course"] if args.course else []
    subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "paper_agent.writing", "--workflow-dir", str(args.run_dir.resolve()),
         f"--focus={args.focus}", *format_args],
        check=True,
        cwd=RESEARCHER,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    first = commands.add_parser("prepare", help="04 清洗本地资料并生成 DeepTutor 导入目录")
    first.add_argument("--topic", required=True)
    first.add_argument("--source", type=Path, required=True)
    first.add_argument("--run-dir", type=Path)
    first.add_argument("--python-04", help="项目 04 的 Python 可执行文件")
    first.add_argument("--limit", type=int, default=500)
    first.set_defaults(run=prepare)
    second = commands.add_parser("retrieve", help="核验 DeepTutor 导出的 JSON 并生成检索证据包")
    second.add_argument("--run-dir", type=Path, required=True)
    second.add_argument("--search-json", type=Path, required=True)
    second.set_defaults(run=retrieve)
    search = commands.add_parser("tutor", help="自动用 DeepTutor 建库并检索核验")
    search.add_argument("--run-dir", type=Path, required=True)
    search.add_argument("--query", action="append", help="可重复指定，默认使用研究主题")
    search.set_defaults(run=tutor)
    last = commands.add_parser("draft", help="用本地方案或百炼生成的方案编排论文草稿")
    last.add_argument("--run-dir", type=Path, required=True)
    last.add_argument("--focus", default="", help="研究边界和拟议实验")
    inputs = last.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--proposal-json", type=Path, help="读取已有的研究方案 JSON")
    inputs.add_argument("--bailian", action="store_true", help="用百炼 qwen3.7-flash 生成研究方案")
    last.set_defaults(run=draft)
    manuscript = commands.add_parser("paper", help="用项目 01 的写作入口把已完成的方案扩写成论文")
    manuscript.add_argument("--run-dir", type=Path, required=True)
    manuscript.add_argument("--focus", default="", help="论文希望明确的研究边界")
    manuscript.add_argument("--course", action="store_true", help="使用扩展的课程论文结构")
    manuscript.set_defaults(run=paper)
    frontend = commands.add_parser("serve", help="启动本地论文工作流界面")
    frontend.add_argument("--port", type=int, default=8790)
    frontend.set_defaults(run=serve)
    args = parser.parse_args()
    try:
        args.run(args)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{args.stage} 失败：{exc}\n")


if __name__ == "__main__":
    main()
