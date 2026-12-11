"""Help and content tools: FAQ (rules, cancellation, payment) and the travel-guide blog."""

from __future__ import annotations

import asyncio
import html
import re
from typing import Annotated, Any

from pydantic import Field

from .http import WWW, ApiError, fetch
from .registry import tool
from .stay import FullText, clip

_FAQ_CARD = re.compile(
    r'<li class="ws-faq-item">.*?<h3>(.*?)</h3>.*?<div class="ws-faq-item-body-content">(.*?)</div>\s*</div>\s*</li>',
    re.S,
)
_FAQ_LINK = re.compile(r'<a href="(/help/faq/[^"?#]+/)">[^<]*</a>\s*$')
_FAQ_ARTICLE = re.compile(r"<article\b[^>]*>(.*?)</article>", re.S)


@tool("Help and rules")
async def jb_help(
    query: Annotated[
        str,
        Field(
            min_length=2,
            max_length=100,
            description="Persian topic, e.g. 'کنسلی' (cancellation), 'استرداد' (refund), 'مالیات' (tax).",
        ),
    ],
    limit: Annotated[int, Field(ge=1, le=10, description="Max answers from each source.")] = 5,
    full_text: FullText = False,
) -> dict[str, Any]:
    """Answer questions about Jabama's rules: cancellation and refunds, payment, tax, check-in, host and guest duties.

    For one listing's own cancellation windows use jb_stay or jb_price_quote.
    """
    q = query.strip().replace("ي", "ی").replace("ك", "ک")
    words = [w for w in q.split() if len(w) > 1]
    search, support = await asyncio.gather(
        _faq_search(words, limit, full_text), fetch(f"{WWW}/support/api/v1/chat/faqs/public")
    )
    scored = []
    for f in (support or {}).get("faqs") or []:
        hay = " ".join([f.get("question") or "", f.get("answer") or "", *(f.get("tags") or [])])
        score = sum(w in hay for w in words)
        if score:
            scored.append((score, f))
    scored.sort(key=lambda x: -x[0])
    return {
        "help_center": search,
        "quick_answers": [
            {
                "question": f.get("question"),
                "answer": clip(f.get("answer"), 800, full_text),
                "category": f.get("category"),
            }
            for _, f in scored[:limit]
        ],
    }


@tool("Travel guide")
async def jb_travel_guide(
    query: Annotated[
        str,
        Field(
            min_length=2,
            max_length=100,
            description="Persian destination or topic, e.g. 'رامسر'.",
        ),
    ],
    limit: Annotated[int, Field(ge=1, le=10, description="Max articles.")] = 5,
    text_chars: Annotated[
        int, Field(ge=0, le=8000, description="Article text characters per article; 0 = summary only.")
    ] = 0,
) -> dict[str, Any]:
    """Search Jabama's travel magazine (/mag): guides on attractions, best time to visit, how to get there, food.

    Returns summaries and links; set text_chars to read the articles themselves.
    """
    data = await fetch(f"{WWW}/mag/api/site-search", {"q": query.strip(), "type": "post"})
    res = (data or {}).get("results")
    if not isinstance(res, dict):  # a too-short query answers {"results": []}
        res = {}
    out = []
    for a in (res.get("results") or [])[:limit]:
        article = {
            "title": a.get("title"),
            "url": f"{WWW}/mag/{a.get('slug')}/",
            "summary": a.get("excerpt"),
            "published": (a.get("publishedAt") or "")[:10] or None,
            "topics": [(c.get("category") or {}).get("fa") for c in a.get("categories") or []],
        }
        if text_chars:
            article["text"] = clip(html_text(a.get("content")), text_chars)
        out.append(article)
    return {"total": res.get("totalCount", 0), "articles": out}


async def _faq_search(words: list[str], limit: int, full_text: bool) -> list[dict[str, Any]]:
    pages = await asyncio.gather(
        *(fetch(f"{WWW}/help/faq/category/{category}/", text=True) for category in ("guest", "host", "jabama"))
    )
    cards = [card for page in pages for card in _FAQ_CARD.findall(page)]
    if not cards:
        raise ApiError("Jabama's help pages returned no FAQ cards.")
    matches: dict[str, tuple[int, str, str, str | None]] = {}
    for title, body in cards:
        question = html_text(title)
        link = _FAQ_LINK.search(body)
        path = html.unescape(link[1]) if link else None
        summary = html_text(body[: link.start()] if link else body)
        score = sum(2 * (w in question) + (w in summary) for w in words)
        if score:
            matches.setdefault(path or question, (score, question, summary, path))
    ranked = sorted(matches.values(), key=lambda m: -m[0])[:limit]
    return await asyncio.gather(
        *(_faq_answer(question, summary, path, full_text) for _, question, summary, path in ranked)
    )


async def _faq_answer(question: str, summary: str, path: str | None, full_text: bool) -> dict[str, Any]:
    if path:
        page = await fetch(f"{WWW}{path}", text=True)
        if article := _FAQ_ARTICLE.search(page):
            summary = html_text(article[1]) or summary
    return {"question": question, "answer": clip(summary, 1200, full_text)}


def html_text(s: Any) -> str:
    """Plain text from WordPress / Lexical HTML: tags dropped, entities decoded, blank lines collapsed."""
    text = re.sub(r"<(br|/p|/div|/li|/h\d)\s*/?>", "\n", s or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r]+", " ", text)).strip()
