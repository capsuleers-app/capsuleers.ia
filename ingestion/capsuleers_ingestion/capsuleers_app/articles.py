"""Community articles of capsuleers.app (news, event coverage, battle reports,
guides), via the site's public API v1 (/api/v1/articles).

Level L3 (structured community), DATED like CCP news: an article describes the
game as of its publication date. Every article exists in English and, once the
site's translation job has run, in Italian; both are indexed, each cited with its
own localised URL, so an Italian question can land on the Italian text. bge-m3
puts the two translations close together, and the app's near-duplicate cap keeps
them from both taking a context slot.

The listing carries `updated_at` and no bodies, so checking for changes is one
request per 50 articles; the bodies come from the detail route, one request per
language and only for the articles that changed. Each answer is in ONE language.
Drafts never reach it: the API serves published articles only.

It is a Provider like the CCP ones and sits in the same registry (ccp/__init__.py),
so ccp_update.py and run.py --ccp — and therefore the rag-publish workflow, full and
incremental — pick it up with no extra wiring.
"""

from __future__ import annotations

import re
import time
import urllib.parse

from ..ccp.common import Item, Provider, html_blocks, http_json, sectioned_documents
from ..config import CONFIG
from ..models import Document

LICENSE = "© capsuleers.app — articoli della community (Capsuleers)"
PAGE = 50            # the API's maximum
INTERVAL = 0.3       # seconds between requests: the API allows 240 reads/min per IP


class ArticlesProvider(Provider):
    name = "articles"
    description = "capsuleers.app (articoli della community)"

    def __init__(self, site: str = CONFIG.capsuleers_site) -> None:
        self.site = site.rstrip("/")
        self._last = 0.0

    def _get(self, path: str, **query) -> dict:
        wait = self._last + INTERVAL - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        return http_json(f"{self.site}/api/v1/articles{path}?{urllib.parse.urlencode(query)}")

    def same(self, old: str | None, new: str) -> bool:
        # State and dumps written before API v1 carry milliseconds
        # ("…20.775Z"), v1 stops at the second: that alone is not an edit.
        return old is not None and re.sub(r"\.\d+(?=Z$|\+00:00$)", "", old) == new

    def list(self) -> list[Item]:
        out: dict[str, Item] = {}   # by id: a publication mid-crawl shifts the pages
        page, pages = 1, 1
        while page <= pages:
            data = self._get("", lang="en", per_page=PAGE, page=page)
            pages = data["total_pages"]
            for a in data["data"]:
                if not a.get("slug"):
                    continue
                key = str(a["id"])
                out[key] = Item(key=key, stamp=a.get("updated_at") or a.get("published_at") or "",
                                label=a.get("title") or a["slug"], data=a)
            page += 1
        if not out:
            # An empty answer would delete every article from the index.
            raise RuntimeError("capsuleers.app: elenco articoli vuoto")
        return list(out.values())

    def documents(self, item: Item) -> list[Document]:
        a = item.data
        date = (a.get("published_at") or "")[:10]
        meta = {"license": LICENSE, "category": "capsuleers.app", "published": date,
                "tags": a.get("tags") or [], "author": (a.get("author") or {}).get("name") or ""}
        docs: list[Document] = []
        # (language, URL prefix): EN is the site's default locale. Without an Italian
        # translation `translations.it` is null: the English one still counts.
        for lang, prefix in (("en", "/articles/"), ("it", "/it/articles/")):
            slug = ((a.get("translations") or {}).get(lang) or {}).get("slug")
            if not slug:
                continue
            d = self._get("/" + urllib.parse.quote(slug, safe=""), lang=lang)
            title, body = d.get("title"), d.get("content_html")
            # An Italian request can fall back to English: never index that as Italian.
            if d.get("lang") != lang or not (title and body):
                continue
            head = f"{title.strip()} ({date})" if date else title.strip()
            docs += sectioned_documents(
                f"capsuleers:article:{item.key}:{lang}", head, html_blocks(body),
                dtype="article", source="capsuleers_articles",
                url=f"{self.site}{prefix}{slug}", metadata={**meta, "lang": lang})
        return docs
