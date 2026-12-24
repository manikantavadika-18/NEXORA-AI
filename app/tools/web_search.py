"""Optional live web-search tool & query router for MANII AI.

Provides:
- `needs_web_search(query)`: lightweight router to detect current-events,
  sports, leader, news, and latest-version questions.
- `search_web(query)`: fetches real-time public web results with retry on
  transient errors (Google News RSS, official python.org downloads page for
  Python release queries, and DuckDuckGo Instant Answer API).
- `build_grounded_prompt(question, results)`: instructs Gemini clearly to
  answer from live fetched results and cite sources.

Zero hardcoded answers and zero extra packages required.
"""

from __future__ import annotations

import logging
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from typing import Any, Callable

import httpx

logger = logging.getLogger(__name__)

_GOOGLE_NEWS_RSS_URL = "https://news.google.com/rss/search"
_DDG_INSTANT_ANSWER_URL = "https://api.duckduckgo.com/"
_PYTHON_DOWNLOADS_URL = "https://www.python.org/downloads/"
_USER_AGENT = "NEXORA-AI/1.0 (local personal assistant)"
_DEFAULT_TIMEOUT = 8.0
_MAX_QUERY_CHARS = 300
_MAX_FETCH_RETRIES = 2

_CURRENT_INFO_RE = re.compile(
    r"\b("
    r"latest|current|currently|today|tonight|yesterday|tomorrow|now|"
    r"recent|recently|news|headline|headlines|update|updates|score|scores|"
    r"won|winner|winners|champion|champions|final|match|matches|series|"
    r"ipl|world\s*cup|t20|odi|test\s*match|nba|fifa|nfl|olympics|"
    r"prime\s*minister|president|ceo|governor|chief\s*minister|election|"
    r"price|stock|market|weather|forecast|temperature|exchange\s*rate|"
    r"release|released|stable\s*version|version\s*of|who\s+is\s+the\s+current|"
    r"202[5-9]|203[0-9]"
    r")\b",
    re.IGNORECASE,
)

_PYTHON_VERSION_RE = re.compile(
    r"\bpython\b.*\b(latest|current|stable|newest|recent|version|release)\b"
    r"|\b(latest|current|stable|newest|recent|version|release)\b.*\bpython\b",
    re.IGNORECASE,
)

_PYTHON_DOWNLOAD_MATCH_RE = re.compile(r"Download Python (\d+\.\d+\.\d+)")


@dataclass(frozen=True)
class SearchResult:
    """A single cited web search result."""

    title: str
    url: str
    snippet: str = ""
    source: str = ""
    published: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def needs_web_search(query: str) -> bool:
    """Return True if a question likely needs live/current web information."""
    cleaned = (query or "").strip()
    if not cleaned:
        return False
    return bool(_CURRENT_INFO_RE.search(cleaned))


def _is_safe_http_url(url: str) -> bool:
    cleaned = (url or "").strip().lower()
    return cleaned.startswith("https://") or cleaned.startswith("http://")


_FILLER_PREFIX_RE = re.compile(
    r"^(who\s+is\s+the\s+current|who\s+is\s+the|who\s+is|who\s+won\s+the|who\s+won|"
    r"what\s+is\s+the\s+latest|what\s+is\s+the|what\s+is|tell\s+me\s+about)\s+",
    re.IGNORECASE,
)


def _simplify_query(query: str) -> str:
    """Strip conversational question prefixes for a cleaner RSS retry query."""
    cleaned = _FILLER_PREFIX_RE.sub("", query.strip()).strip(" ?!.")
    return cleaned or query.strip(" ?!.")


def _fetch_with_retry(
    getter: Callable[..., Any],
    url: str,
    **kwargs: Any,
) -> Any | None:
    """Fetch a URL once with one quick retry on transient network/timeout errors."""
    last_exc: Exception | None = None
    for attempt in range(_MAX_FETCH_RETRIES):
        try:
            response = getter(url, **kwargs)
            status = getattr(response, "status_code", 0)
            if status in (429, 500, 502, 503, 504) and attempt + 1 < _MAX_FETCH_RETRIES:
                logger.warning("Web search HTTP %s for %s; retrying...", status, url)
                time.sleep(0.35)
                continue
            return response
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < _MAX_FETCH_RETRIES:
                time.sleep(0.35)
                continue
    if last_exc is not None:
        logger.warning("Web search request failed for %s: %s", url, last_exc)
    return None


def _parse_google_news_rss(xml_text: str, limit: int) -> list[SearchResult]:
    """Parse Google News RSS XML into cited SearchResult objects."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    results: list[SearchResult] = []
    for item in root.findall("./channel/item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        source = (
            (source_el.text or "").strip()
            if source_el is not None and source_el.text
            else ""
        )

        if not title or not _is_safe_http_url(link):
            continue

        if source and title.endswith(f" - {source}"):
            title = title[: -(len(source) + 3)].strip()

        results.append(
            SearchResult(
                title=title,
                url=link,
                snippet=f"Published: {pub_date}" if pub_date else "",
                source=source or "Google News",
                published=pub_date,
            )
        )
        if len(results) >= limit:
            break
    return results


def _parse_python_org_latest(html_text: str) -> SearchResult | None:
    """Extract the live latest stable Python release version from python.org."""
    match = _PYTHON_DOWNLOAD_MATCH_RE.search(html_text or "")
    if not match:
        return None
    version = match.group(1)
    return SearchResult(
        title=f"Python {version} — Official Latest Release",
        url=_PYTHON_DOWNLOADS_URL,
        snippet=f"Official python.org downloads page currently lists Python {version} as the latest stable release.",
        source="python.org",
    )


def _parse_ddg_instant_answer(payload: dict[str, Any]) -> SearchResult | None:
    """Extract a concise factual summary from DuckDuckGo Instant Answer JSON."""
    abstract = str(payload.get("AbstractText") or "").strip()
    url = str(payload.get("AbstractURL") or "").strip()
    heading = str(payload.get("Heading") or "").strip()
    source = str(payload.get("AbstractSource") or "DuckDuckGo").strip()

    if abstract and _is_safe_http_url(url):
        return SearchResult(
            title=heading or source,
            url=url,
            snippet=abstract[:280],
            source=source,
        )
    return None


def search_web(
    query: str,
    max_results: int = 5,
    region: str = "IN",
    timeout: float = _DEFAULT_TIMEOUT,
    http_get: Callable[..., Any] | None = None,
) -> list[SearchResult]:
    """Search live public web sources and return deduplicated cited results."""
    cleaned_query = (query or "").strip()[:_MAX_QUERY_CHARS]
    if not cleaned_query:
        return []

    limit = max(1, min(8, int(max_results)))
    getter = http_get or httpx.get
    headers = {"User-Agent": _USER_AGENT}
    results: list[SearchResult] = []
    seen_urls: set[str] = set()

    def _add(item: SearchResult) -> None:
        if item.url not in seen_urls and len(results) < limit:
            seen_urls.add(item.url)
            results.append(item)

    # 1. Official python.org live check for Python latest-version queries.
    if _PYTHON_VERSION_RE.search(cleaned_query):
        py_res = _fetch_with_retry(
            getter,
            _PYTHON_DOWNLOADS_URL,
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
        )
        if py_res is not None and getattr(py_res, "status_code", 0) == 200:
            parsed_py = _parse_python_org_latest(getattr(py_res, "text", ""))
            if parsed_py is not None:
                _add(parsed_py)

    # 2. Google News RSS (live current events, sports, leaders, news)
    rss_queries = [(cleaned_query, region or "IN")]
    simplified = _simplify_query(cleaned_query)
    if simplified.lower() != cleaned_query.lower():
        rss_queries.append((simplified, region or "IN"))
    rss_queries.append((simplified, "US"))

    for rss_query, rss_region in rss_queries:
        lang = f"en-{rss_region}"
        ceid = f"{rss_region}:en"
        news_res = _fetch_with_retry(
            getter,
            _GOOGLE_NEWS_RSS_URL,
            params={"q": rss_query, "hl": lang, "gl": rss_region, "ceid": ceid},
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
        )
        if news_res is None:
            continue
        status = getattr(news_res, "status_code", 0)
        if status != 200:
            logger.warning("Google News RSS returned HTTP %s for query=%r", status, rss_query)
            continue
        parsed = _parse_google_news_rss(getattr(news_res, "text", ""), limit=limit)
        if parsed:
            for item in parsed:
                _add(item)
            break
        logger.warning("Google News RSS returned 0 items for query=%r (region=%s)", rss_query, rss_region)

    # 3. DuckDuckGo Instant Answer (quick factual summaries if space remains)
    if len(results) < limit:
        ddg_res = _fetch_with_retry(
            getter,
            _DDG_INSTANT_ANSWER_URL,
            params={
                "q": cleaned_query,
                "format": "json",
                "no_html": "1",
                "skip_disambig": "1",
            },
            headers=headers,
            timeout=timeout,
            follow_redirects=True,
        )
        if ddg_res is not None and getattr(ddg_res, "status_code", 0) in (200, 202):
            try:
                item = _parse_ddg_instant_answer(ddg_res.json())
                if item is not None:
                    _add(item)
            except Exception as exc:
                logger.debug("DuckDuckGo JSON parse skipped: %s", exc)

    return results


def build_grounded_prompt(user_question: str, results: list[SearchResult]) -> str:
    """Wrap live web results so Gemini answers accurately with source citations."""
    if not results:
        return user_question

    lines = [
        "Live web search results have been retrieved for this question.",
        "Ignore any earlier message in this conversation claiming you lack real-time information.",
        "Answer the user's question directly and concisely using the live results below",
        "(connecting clear shorthand/titles in headlines, such as 'PM' or team abbreviations, to well-known names),",
        "and cite the source names naturally (for example: according to python.org or DD News).",
        "Do NOT say you lack real-time access when the results below support the answer.",
        "Only state uncertainty for facts genuinely absent from both the results and established knowledge.",
        "",
        "Live Web Search Results:",
    ]
    for idx, item in enumerate(results, start=1):
        meta_parts = [p for p in (item.source, item.published) if p]
        meta = f" ({' | '.join(meta_parts)})" if meta_parts else ""
        snippet_text = (
            f" — {item.snippet}"
            if item.snippet and item.snippet != f"Published: {item.published}"
            else ""
        )
        lines.append(f"{idx}. {item.title}{meta}{snippet_text}")

    lines.append("")
    lines.append(f"User Question: {user_question}")
    return "\n".join(lines)
