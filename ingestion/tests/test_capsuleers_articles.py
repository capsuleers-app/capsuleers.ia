"""capsuleers.app articles (L3): listing, both languages, localised URLs.

Offline: the site's /api/v1/articles responses are faked.
    ingestion/.venv/bin/python -m pytest ingestion/tests/test_capsuleers_articles.py
"""

from __future__ import annotations

import pytest

from capsuleers_ingestion import ccp_update
from capsuleers_ingestion.capsuleers_app import articles as A


def _page(data, tot=1):
    return {"data": data, "total_pages": tot, "total": len(data)}


ART = {
    "id": 7, "published_at": "2026-10-02T10:00:00Z", "updated_at": "2026-10-02T20:43:11Z",
    "author": {"name": "TremalJack"}, "tags": ["Pochven"],
    "title": "Crimson Harvest 2026", "slug": "crimson-harvest-2026",
    "translations": {"en": {"slug": "crimson-harvest-2026"}, "it": {"slug": "raccolto-cremisi-à"}},
}
DETAIL = {
    "en": {"lang": "en", "title": "Crimson Harvest 2026",
           "content_html": "<p>Intro.</p><h3>PvP changes</h3><p>90% loot drop outside highsec.</p>"},
    "it": {"lang": "it", "title": "Crimson Harvest 2026 (IT)",
           "content_html": "<p>Introduzione.</p><h3>PvP</h3><p>Drop al 90% fuori dall'highsec.</p>"},
}


@pytest.fixture
def api(monkeypatch):
    seen: list[str] = []

    def fake(url):
        seen.append(url)
        return DETAIL[url.rsplit("lang=", 1)[1]]
    monkeypatch.setattr(A, "http_json", fake)
    monkeypatch.setattr(A, "INTERVAL", 0)
    return seen


def test_list_pages_without_fetching_bodies(monkeypatch):
    pages = {1: _page([ART, {**ART, "id": 8, "slug": ""}], tot=2),
             2: _page([ART, {**ART, "id": 9, "updated_at": None}], tot=2)}
    seen = []

    def fake(url):
        seen.append(url)
        return pages[int(url.split("&page=")[1])]
    monkeypatch.setattr(A, "http_json", fake)
    monkeypatch.setattr(A, "INTERVAL", 0)
    items = A.ArticlesProvider("https://example.test/").list()
    assert [i.key for i in items] == ["7", "9"]                 # slug-less dropped, repeat kept once
    assert items[0].stamp == "2026-10-02T20:43:11Z"             # updated_at is the change signal
    assert items[1].stamp == "2026-10-02T10:00:00Z"
    assert len(seen) == 2
    assert seen[0] == "https://example.test/api/v1/articles?lang=en&per_page=50&page=1"


def test_empty_listing_is_an_error_not_a_deletion(monkeypatch):
    monkeypatch.setattr(A, "http_json", lambda url: _page([], tot=0))
    with pytest.raises(RuntimeError):
        A.ArticlesProvider("https://example.test").list()


def test_millisecond_stamps_of_the_old_endpoint_are_unchanged(monkeypatch):
    prov = A.ArticlesProvider("https://example.test")
    monkeypatch.setattr(prov, "list", lambda: [A.Item("7", "2026-10-02T20:43:11Z", "x", ART)])
    for stamp in ("2026-10-02T20:43:11.775Z", "2026-10-02T20:43:11Z"):
        assert ccp_update._plan(prov, {"7": {"stamp": stamp}}, False)[1] == []
    assert ccp_update._plan(prov, {"7": {"stamp": "2026-10-02T20:43:10.775Z"}}, False)[1]
    assert ccp_update._plan(prov, {}, False)[1]


def test_documents_both_languages_with_localised_urls(api):
    prov = A.ArticlesProvider("https://example.test")
    docs = prov.documents(A.Item("7", "s", "x", ART))
    en = [d for d in docs if d.metadata["lang"] == "en"]
    it = [d for d in docs if d.metadata["lang"] == "it"]
    assert en and it
    assert api[1] == "https://example.test/api/v1/articles/raccolto-cremisi-%C3%A0?lang=it"
    assert all(d.url == "https://example.test/articles/crimson-harvest-2026" for d in en)
    assert all(d.url == "https://example.test/it/articles/raccolto-cremisi-à" for d in it)
    assert all(d.source == "capsuleers_articles" and d.type == "article" for d in docs)
    assert all(d.metadata["author"] == "TremalJack" for d in docs)
    assert en[0].title.startswith("Crimson Harvest 2026 (2026-10-02)")   # dated like CCP news
    assert any("90% loot drop" in d.text for d in en)
    assert len({d.id for d in docs}) == len(docs)                         # EN/IT ids never collide


def test_untranslated_article_keeps_english(api, monkeypatch):
    prov = A.ArticlesProvider("https://example.test")
    no_it = {**ART, "translations": {**ART["translations"], "it": None}}
    docs = prov.documents(A.Item("7", "s", "x", no_it))
    assert docs and {d.metadata["lang"] for d in docs} == {"en"} and len(api) == 1
    # an Italian request answered in English is not indexed as Italian
    monkeypatch.setattr(A, "http_json", lambda url: DETAIL["en"])
    docs = prov.documents(A.Item("7", "s", "x", ART))
    assert {d.metadata["lang"] for d in docs} == {"en"}
