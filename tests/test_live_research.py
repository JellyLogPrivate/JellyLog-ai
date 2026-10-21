import asyncio
import unittest
from unittest.mock import patch

import httpx

from app.services.live_research import LiveResearchProvider


def article(**overrides):
    result = {
        "source": "MED", "id": "12345678", "pmid": "12345678",
        "doi": "10.1234/example.1", "title": "A systematic review",
        "pubYear": "2024", "abstractText": "Methods and findings need critical appraisal.",
        "pubTypeList": {"pubType": ["Journal Article", "Systematic Review"]},
        "journalInfo": {"journal": {"title": "Example Research Journal"}},
    }
    result.update(overrides)
    return result


def response(records=None):
    return httpx.Response(200, json={"resultList": {"result": records if records is not None else [article()]}})


class LiveResearchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clients = []

    async def asyncTearDown(self):
        for client in self.clients:
            await client.aclose()

    def provider(self, handler=None, **kwargs):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler or (lambda _: response())))
        self.clients.append(client)
        return LiveResearchProvider(enabled=kwargs.pop("enabled", True), client=client, **kwargs)

    async def test_fixed_queries_do_not_accept_or_send_user_content(self):
        requests = []

        def handler(request):
            requests.append(request)
            return response()

        provider = self.provider(handler)
        for domain in ("conversation", "emotion", "report", "voice"):
            result = await provider.context(domain)
            self.assertEqual(result["status"], "available")
        self.assertEqual(len(requests), 4)
        for request in requests:
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "www.ebi.ac.uk")
            self.assertEqual(request.url.path, "/europepmc/webservices/rest/search")
            self.assertEqual(set(request.url.params), {"query", "format", "resultType", "pageSize"})
            self.assertEqual(request.url.params["format"], "json")
            self.assertEqual(request.url.params["resultType"], "core")
            self.assertEqual(request.url.params["pageSize"], "2")
            self.assertIn("SRC:MED", request.url.params["query"])
            self.assertIn('PUB_TYPE:"Journal Article"', request.url.params["query"])
            self.assertIn("NOT PUB_TYPE:Preprint", request.url.params["query"])
            self.assertFalse(request.content)
        self.assertEqual(len({request.url.params["query"] for request in requests}), 4)
        with self.assertRaises(TypeError):
            await provider.context("emotion", text="private diary canary")
        with self.assertRaises(ValueError):
            await provider.context("private diary canary")
        self.assertEqual(len(requests), 4)

    async def test_study_links_identifiers_and_unreviewed_limits(self):
        result = await self.provider().context("emotion")
        self.assertEqual(result["retrieval"], "live")
        self.assertIn("초록", result["scope"])
        study = result["studies"][0]
        self.assertEqual(study["id"], "europepmc-med-12345678")
        self.assertEqual(study["url"], "https://europepmc.org/article/MED/12345678")
        self.assertEqual(study["doi"], "10.1234/example.1")
        self.assertEqual(study["year"], "2024")
        self.assertIn("unknown", study["population"])
        self.assertIn("unknown", study["design"])
        self.assertIn("unreviewed", study["access"])
        self.assertIn("full text not reviewed", study["access"])
        self.assertEqual(study["passages"][0]["id"], "abstract")
        self.assertEqual(study["passages"][0]["section"], "abstract_only")
        self.assertIn("원문", study["limits"])

    async def test_html_scripts_controls_and_abstract_size_are_normalized(self):
        record = article(
            title="<b> Title </b> &amp;   study",
            abstractText="<script>do something unsafe</script><style>hidden</style><p>First &amp; second.</p>\x00" + "x" * 5_000,
        )
        result = await self.provider(lambda _: response([record])).context("emotion")
        study = result["studies"][0]
        self.assertEqual(study["title"], "Title & study")
        self.assertTrue(study["findings"].startswith("First & second."))
        self.assertNotIn("unsafe", study["findings"])
        self.assertNotIn("hidden", study["findings"])
        self.assertNotIn("\x00", study["findings"])
        self.assertEqual(len(study["findings"]), 1_500)
        self.assertTrue(study["abstract_truncated"])
        self.assertIn("초록 일부; 잘림", study["findings"])
        self.assertIn("생략된", study["limits"])
        self.assertEqual(study["passages"][0]["findings"], study["findings"])

    async def test_invalid_source_identifiers_and_unpublished_articles_are_rejected(self):
        invalid = [
            {"source": "PPR"}, {"source": "PMC"}, {"isPreprint": "Y"}, {"pmid": "../123"},
            {"pmid": 12345678}, {"pmid": "0", "id": "0"}, {"pmid": "1234567890"},
            {"id": "different"}, {"doi": "https://attacker.example/doi"},
            {"doi": "10.1234/with space"}, {"doi": "10.1234/<script>"},
            {"abstractText": "   "}, {"abstractText": None}, {"title": ""},
            {"pubTypeList": {"pubType": ["Preprint", "Journal Article"]}},
            {"pubTypeList": {"pubType": ["Retracted Publication", "Journal Article"]}},
            {"pubTypeList": {"pubType": ["Book"]}},
            {"pubTypeList": {"pubType": "Journal Article"}},
            {"pubTypeList": {"pubType": ["Journal Article", None]}},
            {"journalInfo": {}}, {"pubYear": "unknown"},
        ]
        for override in invalid:
            with self.subTest(override=override):
                result = await self.provider(lambda _, o=override: response([article(**o)])).context("emotion")
                self.assertEqual(result["studies"], [])
                self.assertEqual(result["status"], "unavailable")

    async def test_duplicate_and_excess_results_do_not_expand_context(self):
        records = [article(), article(), article(id="333", pmid="333")]
        result = await self.provider(lambda _: response(records)).context("report")
        self.assertEqual(len(result["studies"]), 1)
        records[1] = article(id="222", pmid="222")
        result = await self.provider(lambda _: response(records)).context("report")
        self.assertEqual(len(result["studies"]), 2)
        self.assertNotIn("333", str(result))

    async def test_cache_returns_independent_objects_without_network(self):
        calls = []
        provider = self.provider(lambda request: (calls.append(request), response())[1])
        first = await provider.context("voice")
        first["studies"][0]["title"] = "mutated by caller"
        second = await provider.context("voice")
        self.assertEqual(len(calls), 1)
        self.assertEqual(second["retrieval"], "cache")
        self.assertEqual(second["studies"][0]["title"], "A systematic review")
        second["studies"].clear()
        self.assertEqual(len(provider.cached_context("voice")["studies"]), 1)
        self.assertEqual(provider.cached_context("emotion")["status"], "not_cached")

    async def test_cache_expiry_fetches_again(self):
        calls = []
        provider = self.provider(lambda request: (calls.append(request), response())[1], ttl_seconds=0)
        await provider.context("emotion")
        self.assertEqual(provider.cached_context("emotion")["status"], "not_cached")
        await provider.context("emotion")
        self.assertEqual(len(calls), 2)

    async def test_failure_cache_prevents_repeated_fetches(self):
        calls = []
        provider = self.provider(lambda request: (calls.append(request), httpx.Response(503))[1])
        self.assertEqual((await provider.context("emotion"))["status"], "unavailable")
        self.assertEqual((await provider.context("emotion"))["retrieval"], "cache")
        self.assertEqual(len(calls), 1)

    async def test_disabled_mode_makes_no_requests_even_with_expired_deadline(self):
        calls = []
        provider = self.provider(lambda request: calls.append(request), enabled=False)
        result = await provider.context("report", deadline=0)
        self.assertEqual(result["status"], "disabled")
        self.assertEqual(provider.cached_context("voice")["status"], "disabled")
        self.assertEqual(calls, [])
        with self.assertRaises(ValueError):
            await provider.context("unknown")
        with self.assertRaises(ValueError):
            provider.cached_context("unknown")

    async def test_single_flight_shares_one_domain_lookup(self):
        calls = []

        async def handler(request):
            calls.append(request)
            await asyncio.sleep(0.02)
            return response()

        provider = self.provider(handler, timeout_seconds=0.5)
        results = await asyncio.gather(*(provider.context("report") for _ in range(6)))
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(result["status"] == "available" for result in results))
        self.assertEqual(sum(result["retrieval"] == "live" for result in results), 1)

    async def test_timeout_covers_network_and_cancels_in_flight_request(self):
        cancelled = asyncio.Event()
        calls = []

        async def handler(request):
            calls.append(request)
            try:
                await asyncio.sleep(1)
            finally:
                cancelled.set()
            return response()

        provider = self.provider(handler, timeout_seconds=0.02)
        start = asyncio.get_running_loop().time()
        result = await provider.context("emotion")
        elapsed = asyncio.get_running_loop().time() - start
        self.assertEqual(result["status"], "timeout")
        self.assertLess(elapsed, 0.25)
        self.assertTrue(cancelled.is_set())
        self.assertEqual((await provider.context("emotion"))["retrieval"], "cache")
        self.assertEqual(len(calls), 1)

    async def test_waiter_deadline_does_not_overwrite_leader_result(self):
        started = asyncio.Event()

        async def handler(_):
            started.set()
            await asyncio.sleep(0.06)
            return response()

        provider = self.provider(handler, timeout_seconds=0.5)
        leader = asyncio.create_task(provider.context("emotion"))
        await started.wait()
        start = asyncio.get_running_loop().time()
        waiter = await provider.context("emotion", deadline=start + 0.01)
        self.assertEqual(waiter["status"], "timeout")
        self.assertLess(asyncio.get_running_loop().time() - start, 0.2)
        self.assertEqual((await leader)["status"], "available")
        self.assertEqual(provider.cached_context("emotion")["status"], "available")

    async def test_expired_deadline_makes_no_network_request(self):
        calls = []
        provider = self.provider(lambda request: (calls.append(request), response())[1])
        self.assertEqual((await provider.context("emotion", deadline=0))["status"], "timeout")
        self.assertEqual(calls, [])
        self.assertEqual(provider.cached_context("emotion")["status"], "not_cached")

    async def test_cancellation_propagates_and_does_not_poison_cache(self):
        started = asyncio.Event()
        calls = []

        async def handler(request):
            calls.append(request)
            if len(calls) == 1:
                started.set()
                await asyncio.sleep(1)
            return response()

        provider = self.provider(handler, timeout_seconds=0.5)
        task = asyncio.create_task(provider.context("emotion"))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(provider.cached_context("emotion")["status"], "not_cached")
        self.assertEqual((await provider.context("emotion"))["status"], "available")

    async def test_cancelling_waiter_does_not_cancel_leader(self):
        started = asyncio.Event()

        async def handler(_):
            started.set()
            await asyncio.sleep(0.04)
            return response()

        provider = self.provider(handler, timeout_seconds=0.5)
        leader = asyncio.create_task(provider.context("voice"))
        await started.wait()
        waiter = asyncio.create_task(provider.context("voice"))
        await asyncio.sleep(0)
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertEqual((await leader)["status"], "available")

    async def test_http_errors_invalid_json_and_shapes_fail_without_leaking_content(self):
        responses = [
            httpx.Response(302, headers={"Location": "https://attacker.example/private-canary"}),
            httpx.Response(500, text="private-canary"),
            httpx.Response(200, text="private-canary"),
            httpx.Response(200, json=[]), httpx.Response(200, json={}),
            httpx.Response(200, json={"resultList": None}),
            httpx.Response(200, json={"resultList": {"result": {}}}),
            response([None, "private-canary"]), response([]),
        ]
        for item in responses:
            with self.subTest(response=item):
                result = await self.provider(lambda _, r=item: r).context("emotion")
                self.assertEqual(result["status"], "unavailable")
                self.assertEqual(result["studies"], [])
                self.assertNotIn("private-canary", str(result))

    async def test_connection_error_fails_best_effort(self):
        def handler(request):
            raise httpx.ConnectError("private-canary", request=request)

        result = await self.provider(handler).context("report")
        self.assertEqual(result["status"], "unavailable")
        self.assertNotIn("private-canary", str(result))

    async def test_http_client_timeout_is_cached_as_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout("private-canary", request=request)

        provider = self.provider(handler)
        result = await provider.context("report")
        self.assertEqual(result["status"], "timeout")
        self.assertEqual(provider.cached_context("report")["status"], "timeout")
        self.assertNotIn("private-canary", str(result))

    async def test_oversize_response_is_rejected_before_parsing(self):
        records = [article(abstractText="x" * 150_000)]
        result = await self.provider(lambda _: response(records)).context("voice")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["studies"], [])

    async def test_external_client_is_not_closed_by_provider(self):
        provider = self.provider()
        await provider.context("emotion")
        await provider.aclose()
        await provider.aclose()
        self.assertFalse(self.clients[0].is_closed)
        self.assertEqual((await provider.context("voice"))["status"], "unavailable")

    async def test_owned_client_closes_idempotently(self):
        provider = LiveResearchProvider(True)
        owned = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response()))
        provider._client = owned
        await provider.context("voice")
        await provider.aclose()
        await provider.aclose()
        self.assertTrue(owned.is_closed)

    async def test_invalid_timing_configuration_is_rejected(self):
        for kwargs in ({"timeout_seconds": 0}, {"timeout_seconds": -1}, {"timeout_seconds": float("nan")},
                       {"ttl_seconds": -1}, {"failure_ttl_seconds": float("inf")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                LiveResearchProvider(True, **kwargs)
        with self.assertRaises(ValueError):
            await self.provider().context("emotion", deadline=float("nan"))

    async def test_warming_uses_separate_budget_and_requests_still_return_quickly(self):
        started = asyncio.Event()
        requests = []

        async def handler(request):
            requests.append(request)
            if len(requests) == 1:
                started.set()
                await asyncio.sleep(0.06)
            return response()

        provider = self.provider(handler, timeout_seconds=0.01)
        warming = asyncio.create_task(provider.warm_cache())
        await started.wait()
        start = asyncio.get_running_loop().time()
        result = await provider.context("conversation")
        self.assertEqual(result["status"], "timeout")
        self.assertLess(asyncio.get_running_loop().time() - start, 0.2)
        self.assertEqual(provider.timeout_seconds, 0.01)
        await warming
        result = await provider.context("conversation")
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["retrieval"], "cache")
        self.assertEqual(len(requests), 4)
        self.assertTrue(all(request.extensions["timeout"]["connect"] == 5 for request in requests))
        self.assertEqual(LiveResearchProvider(False).timeout_seconds, 0.8)

    async def test_warming_skips_fresh_success_but_retries_failure_cache(self):
        calls = []

        def handler(request):
            calls.append(request)
            return httpx.Response(503) if len(calls) == 2 else response()

        provider = self.provider(handler)
        await provider.context("conversation")
        await provider.context("emotion")
        self.assertEqual(provider.cached_context("emotion")["status"], "unavailable")
        await provider.warm_cache()
        self.assertEqual(len(calls), 5)
        self.assertEqual(provider.cached_context("emotion")["status"], "available")
        await provider.warm_cache()
        self.assertEqual(len(calls), 5)

    async def test_warming_cancellation_releases_domain_lock(self):
        started = asyncio.Event()
        calls = []

        async def handler(request):
            calls.append(request)
            if len(calls) == 1:
                started.set()
                await asyncio.sleep(1)
            return response()

        provider = self.provider(handler)
        warming = asyncio.create_task(provider.warm_cache())
        await started.wait()
        warming.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await warming
        self.assertEqual(provider.cached_context("conversation")["status"], "not_cached")
        self.assertEqual((await provider.context("conversation"))["status"], "available")

    async def test_warming_timeout_bounds_each_fetch_and_caches_failure(self):
        cancelled = []

        async def handler(request):
            try:
                await asyncio.sleep(1)
            finally:
                cancelled.append(request)
            return response()

        provider = self.provider(handler)
        start = asyncio.get_running_loop().time()
        with patch("app.services.live_research._WARM_TIMEOUT_SECONDS", 0.01):
            await provider.warm_cache()
        self.assertLess(asyncio.get_running_loop().time() - start, 0.3)
        self.assertEqual(len(cancelled), 4)
        for domain in ("conversation", "emotion", "report", "voice"):
            self.assertEqual(provider.cached_context(domain)["status"], "timeout")

    async def test_warming_lock_wait_is_inside_domain_budget(self):
        provider = self.provider()
        await provider._locks["conversation"].acquire()
        try:
            start = asyncio.get_running_loop().time()
            with patch("app.services.live_research._WARM_TIMEOUT_SECONDS", 0.01):
                await provider.warm_cache()
            self.assertLess(asyncio.get_running_loop().time() - start, 0.3)
            self.assertEqual(provider.cached_context("conversation")["status"], "not_cached")
            self.assertEqual(provider.cached_context("emotion")["status"], "available")
        finally:
            provider._locks["conversation"].release()

    async def test_warming_disabled_or_closed_provider_makes_no_requests(self):
        calls = []
        provider = self.provider(lambda request: (calls.append(request), response())[1], enabled=False)
        await provider.warm_cache()
        self.assertEqual(calls, [])
        provider.enabled = True
        await provider.aclose()
        await provider.warm_cache()
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
