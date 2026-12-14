"""arXiv Atom collection shared by project 04 and the research workbench."""

import asyncio
import re
from time import monotonic
from xml.etree import ElementTree

import httpx


ATOM = "{http://www.w3.org/2005/Atom}"
IDENTIFIER = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z][a-z0-9.-]*/\d{7})(?:v[1-9][0-9]*)?", re.I)
_request_lock = asyncio.Lock()
_last_request = float("-inf")


async def collect_arxiv(expression: str, limit: int) -> list[dict]:
    global _last_request
    async with _request_lock:
        await asyncio.sleep(max(0, 3 - (monotonic() - _last_request)))
        _last_request = monotonic()
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "ResearchWorkbench/1.0 (arXiv metadata search)"}) as client:
            response = await client.get("https://export.arxiv.org/api/query", params={
                "search_query": expression, "start": 0, "max_results": limit,
                "sortBy": "relevance", "sortOrder": "descending",
            })
            response.raise_for_status()
    results = []
    seen = set()
    for entry in ElementTree.fromstring(response.content).findall(f"{ATOM}entry"):
        def field(name: str) -> str:
            return " ".join(entry.findtext(f"{ATOM}{name}", "").split())

        identifier = field("id").partition("/abs/")[2]
        if not IDENTIFIER.fullmatch(identifier) or identifier in seen:
            continue
        seen.add(identifier)
        abstract = field("summary")
        results.append({
            "platform": "arxiv", "arxiv_id": identifier, "title": field("title"),
            "abstract": abstract, "content": abstract, "material_type": "paper_abstract",
            "author": ", ".join(name.text.strip() for name in entry.findall(f"{ATOM}author/{ATOM}name") if name.text),
            "url": f"https://arxiv.org/abs/{identifier}", "pdf_url": f"https://arxiv.org/pdf/{identifier}",
            "categories": [node.attrib["term"] for node in entry.findall(f"{ATOM}category") if "term" in node.attrib],
            "published_at": field("published"), "updated_at": field("updated"),
        })
    return results
