"""Package locally collected materials for the research workflow."""

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from pipeline.analysis_service import _first, _normalize, _read_rows
from pipeline.content_identity import content_fingerprint


MATERIAL_TYPES = {
    "paper_abstract": "论文摘要",
    "repository_description": "仓库简介",
    "fulltext_excerpt": "正文摘录",
    "source_excerpt": "来源摘录",
    "presentation_excerpt": "汇报摘录",
    "note_excerpt": "笔记摘录",
}


def material_type(row: dict, host: str) -> str:
    declared = row.get("material_type")
    if isinstance(declared, str) and declared in MATERIAL_TYPES:
        return declared
    if _first(row, "fulltext_excerpt"):
        return "fulltext_excerpt"
    if _first(row, "abstract") or host in {"arxiv.org", "www.arxiv.org"}:
        return "paper_abstract"
    if host in {"github.com", "www.github.com"}:
        return "repository_description"
    return "source_excerpt"


def analyze(rows: list[dict]) -> dict:
    records = {}
    accepted = []
    issues = []
    for index, row in enumerate(rows, start=1):
        content = _first(row, "fulltext_excerpt", "abstract", "desc", "content", "text", "description")
        if not content:
            issues.append({"row": index, "kind": "unusable", "message": "缺少可用正文、摘要或简介"})
            continue
        item = _normalize({**row, "desc": content})
        url = _first(row, "url", "aweme_url", "note_url", "video_url", "source_url")
        local_source = row.get("local_source", "")
        locator = row.get("locator", "")
        has_local = (isinstance(local_source, str) and 0 < len(local_source) <= 255
                     and not any(char in local_source for char in "/\\:\r\n")
                     and Path(local_source).suffix.lower() in {".pdf", ".pptx", ".md"}
                     and isinstance(locator, str) and 0 < len(locator.strip()) <= 80
                     and "\n" not in locator and "\r" not in locator)
        try:
            parsed = urlsplit(url)
            host = parsed.hostname or ""
        except ValueError:
            host = ""
        if url and (not host or parsed.scheme not in {"http", "https"}
                    or any(char.isspace() or char in "<>\\" for char in url)):
            issues.append({"row": index, "kind": "unusable", "message": "原始链接须为有效的 HTTP(S) 地址"})
            continue
        if not url and not has_local:
            issues.append({"row": index, "kind": "unusable", "message": "缺少原始链接或本地文件名与页码"})
            continue

        fingerprint = item["content_fingerprint"]
        if has_local:
            fingerprint = content_fingerprint(_first(row, "title", "note_title"), content,
                                              json.dumps([url, local_source, locator], ensure_ascii=False))
        evidence_id = "ev-" + fingerprint.rsplit(":", 1)[-1][:20]
        if evidence_id in records:
            issues.append({"row": index, "kind": "duplicate", "message": "与已收录记录重复"})
            continue
        kind = material_type(row, host)
        records[evidence_id] = {
            "id": evidence_id,
            "file": f"{evidence_id}.txt",
            "title": " ".join(item["title"].split()),
            "url": url,
            "material_type": kind,
            "material_label": MATERIAL_TYPES[kind],
            "excerpt": " ".join(item["text"].split()),
        }
        if has_local:
            records[evidence_id].update(local_source=local_source, locator=locator.strip())
        accepted.append({"row": index, **records[evidence_id], "input": row, "truncated": len(content) > 4000})
    return {"entries": accepted, "issues": issues}


def prepare(source: Path, destination: Path, topic: str, limit: int) -> None:
    review = analyze(_read_rows(source, limit))
    records = [{key: value for key, value in entry.items() if key not in {"row", "input", "truncated"}}
               for entry in review["entries"]]

    if not records:
        raise ValueError("没有可用证据。每条记录需要正文、摘要或简介，并提供原始链接或本地出处。")

    docs = destination / "kb-docs"
    docs.mkdir(parents=True)
    for record in records:
        (docs / record["file"]).write_text(record["excerpt"] + "\n", encoding="utf-8")
    duplicates = sum(issue["kind"] == "duplicate" for issue in review["issues"])
    bundle = {"topic": topic, "duplicates": duplicates, "unusable": len(review["issues"]) - duplicates,
              "sources": records}
    (destination / "evidence.json").write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    if sys.argv[1:] == ["--inspect"]:
        print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("topic")
    parser.add_argument("limit", type=int)
    args = parser.parse_args()
    try:
        prepare(args.source, args.destination, args.topic, args.limit)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
