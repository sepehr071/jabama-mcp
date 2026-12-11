import pytest
from conftest import fixture

from jabama_mcp.info import html_text

pytestmark = pytest.mark.anyio

FAQ_PAGES = [f"/help/faq/category/{category}/" for category in ("guest", "host", "jabama")]
SUPPORT = "/support/api/v1/chat/faqs/public"
BLOG = "/mag/api/site-search"


def help_card(title, summary, path):
    return (
        '<li class="ws-faq-item">'
        f'<div class="ws-faq-item-title"><h3>{title}</h3></div>'
        '<div class="ws-faq-item-body"><div class="ws-faq-item-body-content">'
        f'<p>{summary}</p><a href="{path}">مشاهده توضیحات تکمیلی</a></div></div></li>'
    )


async def test_jb_help(client, api):
    articles = fixture("faq_search.json")[:2]
    paths = ["/help/faq/tax/", "/help/faq/cancellation/"]
    cards = [help_card(a["post_title"], "کنسلی", p) for a, p in zip(articles, paths, strict=True)]
    api[FAQ_PAGES[0]] = "".join(cards)
    api[FAQ_PAGES[1]] = help_card("میزبانی", "ثبت نام", "/help/faq/host-register/")
    api[FAQ_PAGES[2]] = cards[0]
    for path, article in zip(paths, articles, strict=True):
        api[path] = f"<article>{article['post_content']}</article>"
    api[SUPPORT] = fixture("support_faq.json")
    data = (await client.call_tool("jb_help", {"query": "كنسلي", "limit": 2})).structured_content
    assert [h["question"] for h in data["help_center"]] == [
        "آیا برای پرداخت و کنسلی رزرو باید مالیات پرداخت کنم ؟",
        "در صورت لغو رزرو از جانب میزبان کنسلی رزرو به چه صورت خواهد شد؟",
    ]
    assert data["help_center"][0]["answer"].startswith("زمان ثبت رزرو مساوی با 1.5 درصد")
    quick = data["quick_answers"]  # 3 of the 5 support answers mention it; limit keeps 2, in score order
    assert len(quick) == 2 and quick[0]["question"].startswith("مالیات مربوط به رزرو و کنسلی")
    assert [q["category"] for q in quick] == ["پرداخت", "رزرو"]
    assert sorted(r.url.path for r in api.calls) == sorted([*FAQ_PAGES, *paths, SUPPORT])
    assert {r.method for r in api.calls} == {"GET"}


async def test_jb_help_no_help_center_match(client, api):
    for path in FAQ_PAGES:
        api[path] = help_card("لغو رزرو", "کنسلی", "/help/faq/cancellation/")
    api[SUPPORT] = fixture("support_faq.json")
    data = (await client.call_tool("jb_help", {"query": "zzqxw"})).structured_content
    assert data == {"help_center": [], "quick_answers": []}
    assert sorted(r.url.path for r in api.calls) == sorted([*FAQ_PAGES, SUPPORT])


async def test_jb_travel_guide(client, api):
    api[BLOG] = fixture("blog.json")
    data = (
        await client.call_tool("jb_travel_guide", {"query": "رامسر", "limit": 2, "text_chars": 120})
    ).structured_content
    assert data["total"] == 115 and len(data["articles"]) == 2
    a = data["articles"][0]
    assert a["url"] == "https://www.jabama.com/mag/travel-to-ramsar-by-plane/"
    assert a["published"] == "2026-10-03"
    assert a["topics"] == ["استان مازندران", "ایرانگردی با ما", "رامسر", "شمال"]
    assert a["text"].startswith("سفر به رامسر با هواپیما") and len(a["text"]) <= 120 and "<" not in a["text"]
    assert dict(api.calls[0].url.params) == {"q": "رامسر", "type": "post"}


async def test_jb_travel_guide_summary_only(client, api):
    api[BLOG] = {"results": []}  # the shape for a too-short query
    data = (await client.call_tool("jb_travel_guide", {"query": "zz"})).structured_content
    assert data == {"total": 0, "articles": []}


def test_html_text():
    assert html_text("<p>a&amp;b</p><p>c<br/>d</p>") == "a&b\nc\nd"
