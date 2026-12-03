"""Tests for the mock third-party vendor FastAPI application."""

from __future__ import annotations

import asyncio

import httpx

from app.vendor import create_vendor_app, is_valid_api_key

API_KEY = "vendor-test-key-1234"
VALID_BODY = {"loanAmount": 100_000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}


async def _no_sleep(_seconds: float) -> None:
    return None


class TestVendorAuthAndParseOrder:
    def test_constant_time_api_key_helper(self) -> None:
        assert is_valid_api_key(API_KEY, API_KEY) is True
        assert is_valid_api_key("wrong-key", API_KEY) is False
        assert is_valid_api_key(None, API_KEY) is False
        assert is_valid_api_key("", API_KEY) is False

    async def test_auth_runs_before_body_parsing_and_protects_healthz(self) -> None:
        app = create_vendor_app(api_key=API_KEY, failure_rate=0.0, slow_rate=0.0, sleep=_no_sleep)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            # Oversized + malformed body with wrong key must still return 401 before body read.
            r_unauth = await client.post(
                "/v1/commission-quotes",
                content=b"{" * 20_000,
                headers={"api-key": "wrong", "content-type": "application/json"},
            )
            r_health_no_key = await client.get("/healthz")
            r_health_ok = await client.get("/healthz", headers={"api-key": API_KEY})

        assert r_unauth.status_code == 401
        assert r_unauth.headers["www-authenticate"] == "ApiKey"
        assert r_unauth.json() == {
            "error": {"code": "UNAUTHORIZED", "message": "Missing or invalid api-key"}
        }
        assert "requestId" not in r_unauth.json()["error"]

        assert r_health_no_key.status_code == 401
        assert r_health_no_key.headers["www-authenticate"] == "ApiKey"

        assert r_health_ok.status_code == 200
        assert r_health_ok.json() == {"status": "ok"}

    async def test_parse_and_route_errors_match_contract(self) -> None:
        app = create_vendor_app(api_key=API_KEY, failure_rate=0.0, slow_rate=0.0, sleep=_no_sleep)
        auth = {"api-key": API_KEY}
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            r_bad_json = await client.post(
                "/v1/commission-quotes",
                content=b"{not-json",
                headers={**auth, "content-type": "application/json"},
            )
            r_too_large = await client.post(
                "/v1/commission-quotes",
                content=b"{" + b" " * 11_000 + b"}",
                headers={**auth, "content-type": "application/json"},
            )
            r_bad_charset = await client.post(
                "/v1/commission-quotes",
                content=b"{}",
                headers={**auth, "content-type": "application/json; charset=latin-1"},
            )
            r_bad_media = await client.post(
                "/v1/commission-quotes",
                content=b"{}",
                headers={**auth, "content-type": "text/plain"},
            )
            r_404 = await client.get("/v1/unknown", headers=auth)
            r_405 = await client.get("/v1/commission-quotes", headers=auth)

        assert r_bad_json.status_code == 400
        assert r_bad_json.json()["error"]["code"] == "MALFORMED_JSON"

        assert r_too_large.status_code == 413
        assert r_too_large.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        assert r_bad_charset.status_code == 415
        assert r_bad_charset.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

        assert r_bad_media.status_code == 415
        assert r_bad_media.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"

        assert r_404.status_code == 404
        assert r_404.json()["error"]["code"] == "NOT_FOUND"

        assert r_405.status_code == 405
        assert r_405.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
        assert "POST" in r_405.headers["allow"]

    async def test_validation_returns_400_invalid_request_with_issues(self) -> None:
        app = create_vendor_app(api_key=API_KEY, failure_rate=0.0, slow_rate=0.0, sleep=_no_sleep)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            res = await client.post(
                "/v1/commission-quotes",
                json={"loanAmount": 100, "loanTermInMonths": 0, "riskBand": "BAD"},
                headers={"api-key": API_KEY},
            )
        assert res.status_code == 400
        err = res.json()["error"]
        assert err["code"] == "INVALID_REQUEST"
        assert len(err["issues"]) >= 1
        assert "requestId" not in err


class TestVendorIdempotencyAndSimulation:
    async def test_idempotency_replay_reuse_422_and_bounded_eviction(self) -> None:
        ids = iter(["q-1", "q-2", "q-3", "q-4"])
        app = create_vendor_app(
            api_key=API_KEY,
            failure_rate=0.0,
            slow_rate=0.0,
            idempotency_max_entries=2,
            sleep=_no_sleep,
            uuid_gen=lambda: next(ids),
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            r1 = await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "k1"},
            )
            # Exact replay returns same quoteId.
            r1_replay = await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "k1"},
            )
            # Same key with different payload returns 422.
            r1_diff = await client.post(
                "/v1/commission-quotes",
                json={**VALID_BODY, "loanAmount": 200_000},
                headers={"api-key": API_KEY, "idempotency-key": "k1"},
            )
            # Fill store (k1, k2) then evict k1 by inserting k3.
            await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "k2"},
            )
            await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "k3"},
            )
            # k1 was evicted -> fresh quoteId generated.
            r1_after_evict = await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "k1"},
            )

        assert r1.status_code == 200
        assert r1.json()["quoteId"] == "q-1"
        assert r1_replay.status_code == 200
        assert r1_replay.json() == r1.json()
        assert r1_diff.status_code == 422
        assert r1_diff.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
        assert r1_after_evict.status_code == 200
        assert r1_after_evict.json()["quoteId"] == "q-4"

    async def test_concurrent_same_idempotency_key_returns_409_in_progress(self) -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        async def blocking_sleep(_seconds: float) -> None:
            started.set()
            await release.wait()

        app = create_vendor_app(
            api_key=API_KEY,
            failure_rate=0.0,
            slow_rate=0.0,
            sleep=blocking_sleep,
            uuid_gen=lambda: "q-concurrent",
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            first_task = asyncio.create_task(
                client.post(
                    "/v1/commission-quotes",
                    json=VALID_BODY,
                    headers={"api-key": API_KEY, "idempotency-key": "inflight-key"},
                )
            )
            await started.wait()

            second = await client.post(
                "/v1/commission-quotes",
                json=VALID_BODY,
                headers={"api-key": API_KEY, "idempotency-key": "inflight-key"},
            )
            release.set()
            first = await first_task

        assert second.status_code == 409
        assert second.json()["error"]["code"] == "IDEMPOTENCY_KEY_IN_PROGRESS"
        assert first.status_code == 200
        assert first.json()["quoteId"] == "q-concurrent"

    async def test_concurrent_same_key_different_payload_returns_422_and_missing_key_succeeds(
        self,
    ) -> None:
        started = asyncio.Event()
        release = asyncio.Event()

        async def blocking_sleep(_seconds: float) -> None:
            started.set()
            await release.wait()

        app = create_vendor_app(
            api_key=API_KEY,
            failure_rate=0.0,
            slow_rate=0.0,
            sleep=blocking_sleep,
            uuid_gen=lambda: "q-x",
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            first_task = asyncio.create_task(
                client.post(
                    "/v1/commission-quotes",
                    json=VALID_BODY,
                    headers={
                        "api-key": API_KEY,
                        "idempotency-key": "inflight-diff",
                        "content-type": "application/json; charset=utf-8",
                    },
                )
            )
            await started.wait()
            diff_res = await client.post(
                "/v1/commission-quotes",
                json={**VALID_BODY, "loanAmount": 200_000},
                headers={"api-key": API_KEY, "idempotency-key": "inflight-diff"},
            )
            release.set()
            await first_task

            # No idempotency key and no explicit content-type still works.
            no_idem = await client.post(
                "/v1/commission-quotes",
                content=b'{"loanAmount":1000,"loanTermInMonths":12,"riskBand":"LOW"}',
                headers={"api-key": API_KEY},
            )
            # NaN in JSON rejected as MALFORMED_JSON.
            nan_res = await client.post(
                "/v1/commission-quotes",
                content=b'{"loanAmount":NaN,"loanTermInMonths":12,"riskBand":"LOW"}',
                headers={"api-key": API_KEY, "content-type": "application/json"},
            )

            async def huge_stream():  # type: ignore[no-untyped-def]
                yield b'{"loanAmount":'
                yield b"1" * 11_000
                yield b"}"

            chunked_big = await client.post(
                "/v1/commission-quotes",
                content=huge_stream(),
                headers={"api-key": API_KEY, "content-type": "application/json"},
            )

        assert diff_res.status_code == 422
        assert diff_res.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
        assert no_idem.status_code == 200
        assert nan_res.status_code == 400
        assert nan_res.json()["error"]["code"] == "MALFORMED_JSON"
        assert chunked_big.status_code == 413

    async def test_failures_are_not_stored_and_503_carries_retry_after(self) -> None:
        # Call 1: slow=False (0.9), latency (0.5), fail=True (0.1), status=503 (0.8)
        # Call 2: slow=True (0.01), fail=True (0.1), status=500 (0.1)
        # Call 3: slow=False (0.9), latency (0.0), fail=False (0.9) -> succeeds
        rng_values = iter([0.9, 0.5, 0.1, 0.8, 0.01, 0.1, 0.1, 0.9, 0.0, 0.9])
        sleeps: list[float] = []

        async def record_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        app = create_vendor_app(
            api_key=API_KEY,
            failure_rate=0.2,
            slow_rate=0.05,
            slow_ms=3000,
            latency_ms=(100, 600),
            rng=lambda: next(rng_values),
            sleep=record_sleep,
            uuid_gen=lambda: "q-ok",
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://vendor") as client:
            headers = {"api-key": API_KEY, "idempotency-key": "retry-me"}
            r503 = await client.post("/v1/commission-quotes", json=VALID_BODY, headers=headers)
            r500 = await client.post("/v1/commission-quotes", json=VALID_BODY, headers=headers)
            r200 = await client.post("/v1/commission-quotes", json=VALID_BODY, headers=headers)

        assert r503.status_code == 503
        assert r503.headers["retry-after"] == "1"
        assert r500.status_code == 500
        assert r200.status_code == 200
        assert r200.json() == {
            "quoteId": "q-ok",
            "commissionRate": 0.0065,
            "totalCommission": 650.0,
        }
        assert sleeps[0] == 0.35
        assert sleeps[1] == 3.0
        assert sleeps[2] == 0.1
        assert r200.headers["cache-control"] == "no-store"
        assert r200.headers["x-content-type-options"] == "nosniff"
