import asyncio

import httpx
import pytest

from storeshelf.changes import MemoryEtagStore, catalogue_unchanged
from storeshelf.shopify import catalogue

from test_shopify import no_sleep, router, run  # noqa: F401

D = "example-store.com"


def routes_for(answers):
    """answers: {page: status or "products"}. 304 checks If-None-Match matches W/"p<page>"."""
    def handler(request):
        n = int(request.url.params["page"])
        a = answers.get(n, 404)
        if a == 304:
            assert request.headers.get("If-None-Match") == f'W/"p{n}"'
            return httpx.Response(304)
        if a == "products":
            return httpx.Response(200, json={"products": [{"id": 1}]})
        if a == "empty":
            return httpx.Response(200, json={"products": []})
        return httpx.Response(a)
    return {"/products.json": handler}


def check(answers, stored):
    store = MemoryEtagStore()

    async def go():
        await store.save(D, stored)
        async with router(routes_for(answers)) as c:
            return await catalogue_unchanged(D, c, store)

    return run(go())


def test_unchanged_when_all_304_and_next_page_404():
    assert check({1: 304, 2: 304, 3: 404}, {1: 'W/"p1"', 2: 'W/"p2"'}) is True


def test_unchanged_when_next_page_empty():
    assert check({1: 304, 2: "empty"}, {1: 'W/"p1"'}) is True


def test_changed_when_a_page_changed():
    assert check({1: 304, 2: "products"}, {1: 'W/"p1"', 2: 'W/"p2"'}) is False


def test_changed_when_a_new_page_appears():
    assert check({1: 304, 2: "products"}, {1: 'W/"p1"'}) is False


def test_nothing_stored_is_not_unchanged():
    assert check({1: 304}, {}) is False


def test_memory_store_replaces():
    store = MemoryEtagStore()

    async def go():
        await store.save(D, {1: "a", 2: "b"})
        await store.save(D, {1: "c"})
        return await store.load(D)

    assert run(go()) == {1: "c"}


@pytest.mark.parametrize("stored", [{1: 'W/"p1"', 3: 'W/"p3"'}, {2: 'W/"p2"', 3: 'W/"p3"'}])
def test_a_page_without_an_etag_is_not_unchanged(stored):
    """A page that came without an ETag cannot be asked about, so nobody knows if it changed."""
    assert check({1: 304, 2: 304, 3: 304, 4: 404}, stored) is False


def test_a_read_with_an_unlabelled_page_is_not_unchanged():
    """From the full read to the check: page 2 of 3 has no ETag, then changes."""
    def handler(request):
        n = int(request.url.params["page"])
        if n > 3:
            return httpx.Response(404)
        if n != 2 and request.headers.get("If-None-Match") == f'W/"p{n}"':
            return httpx.Response(304)
        count = 250 if n < 3 else 1
        headers = {} if n == 2 else {"ETag": f'W/"p{n}"'}
        items = [{"id": n * 1000 + i, "title": "T", "handle": f"h{n}-{i}", "variants": []} for i in range(count)]
        return httpx.Response(200, json={"products": items}, headers=headers)

    async def go():
        store, etags = MemoryEtagStore(), {}
        async with router({"/products.json": handler}) as c:
            assert len(await catalogue(D, c, etag_sink=etags)) == 501
            await store.save(D, etags)
            return await catalogue_unchanged(D, c, store)

    assert run(go()) is False


def waits(monkeypatch, answers, stored, **kwargs):
    """What the check did, in order: page numbers asked for and seconds waited."""
    done = []

    async def sleep(seconds):
        done.append(f"wait {seconds}")

    monkeypatch.setattr(asyncio, "sleep", sleep)
    answer = routes_for(answers)["/products.json"]

    def handler(request):
        done.append(f"page {request.url.params['page']}")
        return answer(request)

    async def go():
        store = MemoryEtagStore()
        await store.save(D, stored)
        async with router({"/products.json": handler}) as c:
            await catalogue_unchanged(D, c, store, **kwargs)

    run(go())
    return done


def test_waits_between_requests(monkeypatch):
    stored = {1: 'W/"p1"', 2: 'W/"p2"'}
    assert waits(monkeypatch, {1: 304, 2: 304, 3: 404}, stored) == [
        "page 1", "wait 0.5", "page 2", "wait 0.5", "page 3"]


def test_the_wait_can_be_set(monkeypatch):
    assert waits(monkeypatch, {1: 304, 2: 404}, {1: 'W/"p1"'}, delay=2) == ["page 1", "wait 2", "page 2"]


def test_no_wait_after_a_changed_page(monkeypatch):
    assert waits(monkeypatch, {1: "products"}, {1: 'W/"p1"'}) == ["page 1"]
