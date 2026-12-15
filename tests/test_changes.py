import httpx

from storeshelf.changes import MemoryEtagStore, catalogue_unchanged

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
