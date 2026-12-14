from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

import httpx
from playwright.async_api import BrowserContext, BrowserType, Playwright

import config
from base.base_crawler import AbstractCrawler
from tools.async_file_writer import AsyncFileWriter
from tools import utils
from var import crawler_type_var, source_keyword_var
from .arxiv import collect_arxiv


# Public research platforms are predominantly English.  The UI can remain
# Chinese-first while these adapters issue the corresponding research queries.
RESEARCH_KEYWORD_EXPANSIONS = {
    "人工智能安全": ["AI safety", "AI security", "trustworthy AI"],
    "可信人工智能": ["trustworthy AI", "responsible AI"],
    "大模型安全": ["LLM security", "large language model safety"],
    "AI 对齐": ["AI alignment", "alignment research"],
    "价值学习": ["value learning", "preference learning"],
    "模型鲁棒性": ["model robustness", "adversarial robustness"],
    "可解释性": ["AI interpretability", "explainable AI"],
    "对抗样本": ["adversarial examples", "adversarial attack"],
    "机器学习安全": ["machine learning security", "ML security"],
    "提示注入": ["prompt injection", "indirect prompt injection"],
    "越狱攻击": ["LLM jailbreak", "jailbreak attack"],
    "红队测试": ["AI red teaming", "LLM red teaming"],
    "隐私保护": ["privacy preserving machine learning", "AI privacy"],
    "联邦学习安全": ["federated learning security"],
    "数据投毒": ["data poisoning", "training data poisoning"],
    "数据治理": ["AI data governance", "data governance"],
    "机器遗忘": ["machine unlearning"],
    "生成式 AI 安全": ["generative AI safety", "generative AI security"],
    "LLM 安全": ["LLM security", "large language model security"],
    "RAG 安全": ["RAG security", "retrieval augmented generation security"],
    "AI Agent 安全": ["AI agent security", "agent security"],
    "多模态安全": ["multimodal AI safety", "multimodal security"],
    "AI 风险评估": ["AI risk assessment", "AI risk management"],
    "模型评测": ["AI safety evaluation", "LLM benchmark"],
    "AI 治理": ["AI governance"],
    "算法审计": ["algorithmic audit", "AI audit"],
    "AI 伦理": ["AI ethics"],
}


def expanded_research_queries(keywords: list[str]) -> list[tuple[str, str]]:
    """Return (original keyword, actual query), preserving user English terms."""
    queries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for keyword in keywords:
        for query in [keyword, *RESEARCH_KEYWORD_EXPANSIONS.get(keyword, [])]:
            normalized = query.casefold().strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                queries.append((keyword, query))
    return queries


class _ResearchCrawler(AbstractCrawler):
    platform = "research"

    async def launch_browser(self, chromium: BrowserType, playwright_proxy: Optional[Dict], user_agent: Optional[str], headless: bool = True) -> BrowserContext:
        raise NotImplementedError("This public API crawler does not use a browser")

    async def launch_browser_with_cdp(self, playwright: Playwright, playwright_proxy: Optional[Dict], user_agent: Optional[str], headless: bool = True) -> BrowserContext:
        raise NotImplementedError("This public API crawler does not use a browser")

    async def _write(self, item: dict[str, Any], item_type: str = "contents") -> None:
        writer = AsyncFileWriter(platform=self.platform, crawler_type=crawler_type_var.get() or "search")
        await writer.write_to_jsonl(item, item_type)


class GithubCrawler(_ResearchCrawler):
    platform = "github"

    async def start(self) -> None:
        if config.CRAWLER_TYPE != "search":
            utils.logger.warning("GitHub adapter currently supports keyword search only")
            return
        await self.search()

    async def search(self) -> None:
        keywords = [item.strip() for item in config.KEYWORDS.split(",") if item.strip()]
        limit = max(1, min(config.CRAWLER_MAX_NOTES_COUNT, 100))
        token = getattr(config, "GITHUB_TOKEN", "") or ""
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "MediaCrawler"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        async with httpx.AsyncClient(timeout=30, headers=headers) as client:
            seen_repositories: set[str] = set()
            for original_keyword, query in expanded_research_queries(keywords):
                source_keyword_var.set(query)
                response = await client.get("https://api.github.com/search/repositories", params={"q": query, "sort": "stars", "order": "desc", "per_page": min(limit, 100)})
                response.raise_for_status()
                for repo in response.json().get("items", [])[:limit]:
                    repo_id = str(repo.get("id") or repo.get("full_name") or "")
                    if not repo_id or repo_id in seen_repositories:
                        continue
                    seen_repositories.add(repo_id)
                    await self._write({
                        "platform": "github", "title": repo.get("full_name", ""),
                        "content": repo.get("description") or "", "description": repo.get("description") or "",
                        "author": (repo.get("owner") or {}).get("login", ""), "url": repo.get("html_url", ""),
                        "stars": repo.get("stargazers_count", 0), "forks": repo.get("forks_count", 0),
                        "language": repo.get("language") or "", "topics": repo.get("topics") or [],
                        "published_at": repo.get("created_at") or "", "updated_at": repo.get("updated_at") or "",
                        "original_keyword": original_keyword, "actual_query": query,
                    })
                await asyncio.sleep(config.CRAWLER_MAX_SLEEP_SEC)


class ArxivCrawler(_ResearchCrawler):
    platform = "arxiv"

    async def start(self) -> None:
        if config.CRAWLER_TYPE != "search":
            utils.logger.warning("arXiv adapter currently supports keyword search only")
            return
        await self.search()

    async def search(self) -> None:
        keywords = [item.strip() for item in config.KEYWORDS.split(",") if item.strip()]
        limit = max(1, min(config.CRAWLER_MAX_NOTES_COUNT, 100))
        seen_papers: set[str] = set()
        for original_keyword, query in expanded_research_queries(keywords):
            source_keyword_var.set(query)
            for item in await collect_arxiv(f"all:{query}", limit):
                if item["arxiv_id"] in seen_papers:
                    continue
                seen_papers.add(item["arxiv_id"])
                await self._write({**item, "original_keyword": original_keyword, "actual_query": query})
            await asyncio.sleep(config.CRAWLER_MAX_SLEEP_SEC)
