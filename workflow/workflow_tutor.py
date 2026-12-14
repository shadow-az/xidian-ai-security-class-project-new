"""Run DeepTutor retrieval in its own environment for one workflow run."""

import argparse
import asyncio
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
from shutil import copytree
from tempfile import TemporaryDirectory

from dotenv import dotenv_values

from research_workflow import ROOT, read_json, retrieve


def prepare_nltk_cache(home: Path) -> None:
    """Use private copies when the packaged NLTK data was installed as hardlinks."""
    if "NLTK_DATA" in os.environ:
        return
    spec = find_spec("llama_index.core")
    if spec is None or spec.origin is None:
        return
    packaged = Path(spec.origin).parent / "_static/nltk_cache"
    datasets = (Path("corpora/stopwords"), Path("tokenizers/punkt_tab"))
    if not all((packaged / dataset).is_dir() for dataset in datasets):
        return
    if not any(file.is_file() and not file.is_symlink() and file.stat().st_nlink > 1
               for dataset in datasets for file in (packaged / dataset).rglob("*")):
        return
    private_cache = home / "nltk_data"
    for dataset in datasets:
        copytree(packaged / dataset, private_cache / dataset, symlinks=True)
    os.environ["NLTK_DATA"] = str(private_cache)


def expand_excerpts(result: dict, evidence: dict) -> list[dict]:
    """Use full LlamaIndex chunks when each chunk still matches its source."""
    records = {record["file"]: record for record in evidence["sources"]}
    hits = result.get("sources") or []
    chunks = (result.get("content") or "").split("\n\n")
    if len(chunks) != len(hits):
        return hits

    expanded = []
    for hit, chunk in zip(hits, chunks):
        name = re.split(r"[/\\]", str(hit.get("source") or hit.get("title") or ""))[-1]
        original = records.get(name)
        snippet = " ".join(str(hit.get("content") or "").split())
        full = " ".join(chunk.split())
        if original and snippet and full.startswith(snippet) and full in original["excerpt"]:
            expanded.append({**hit, "content": full})
        else:
            expanded.append(hit)
    return expanded


async def search(run_dir: Path, queries: list[str], api_key: str, base_url: str) -> None:
    from deeptutor.knowledge.initializer import initialize_knowledge_base
    from deeptutor.services.config.model_catalog import ModelCatalogService
    from deeptutor.tools.rag_tool import rag_search

    home = Path(os.environ["DEEPTUTOR_HOME"])
    catalog_service = ModelCatalogService.get_instance()
    catalog_service.path.resolve().relative_to(home.resolve())
    catalog = catalog_service.load()
    catalog["services"]["embedding"] = {
        "active_profile_id": "bailian",
        "active_model_id": "text-embedding-v4",
        "profiles": [{
            "id": "bailian", "name": "Bailian", "binding": "custom_openai_sdk",
            "base_url": base_url, "api_key": api_key, "batch_size": 5,
            "models": [{"id": "text-embedding-v4", "model": "text-embedding-v4",
                        "dimension": 1024, "send_dimensions": False}],
        }],
    }
    catalog_service.save(catalog)

    evidence = read_json(run_dir / "evidence.json")
    docs = [str(run_dir / "kb-docs" / record["file"]) for record in evidence["sources"]]
    kb_base = home / "data" / "knowledge_bases"
    await initialize_knowledge_base(kb_name="research-workflow", source_files=docs, base_dir=str(kb_base))
    unique = {}
    for query in queries:
        result = await rag_search(query=query, kb_name="research-workflow", mode="hybrid", kb_base_dir=str(kb_base))
        for hit in expand_excerpts(result, evidence):
            key = (hit.get("source") or hit.get("title"), hit.get("content"), hit.get("chunk_id"))
            saved = unique.setdefault(key, {**hit, "queries": []})
            if query not in saved["queries"]:
                saved["queries"].append(query)

    path = run_dir / "tutor-search.json"
    payload = {"query": "\n".join(queries), "queries": list(dict.fromkeys(queries)), "sources": list(unique.values())}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    retrieve(argparse.Namespace(run_dir=run_dir, search_json=path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--query", action="append", required=True)
    args = parser.parse_args()
    config = dotenv_values(ROOT / ".env.bailian", encoding="utf-8-sig", interpolate=False)
    api_key = os.environ.get("DASHSCOPE_API_KEY") or config.get("DASHSCOPE_API_KEY")
    base_url = os.environ.get("DASHSCOPE_BASE_URL") or config.get("DASHSCOPE_BASE_URL")
    if not api_key or not base_url:
        parser.exit(1, "请在 .env.bailian 配置百炼地址和 API Key。\n")
    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)
    try:
        with TemporaryDirectory(prefix="tutor-", dir=tmp) as home:
            os.environ["DEEPTUTOR_HOME"] = home
            prepare_nltk_cache(Path(home))
            asyncio.run(search(args.run_dir.resolve(), args.query, api_key, base_url))
    except Exception as exc:
        message = str(exc).replace(api_key, "<已隐藏>")
        parser.exit(1, f"03 检索失败：{message}\n")


if __name__ == "__main__":
    main()
