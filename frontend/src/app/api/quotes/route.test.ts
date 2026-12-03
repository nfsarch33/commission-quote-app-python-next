import { afterEach, describe, expect, it, vi } from "vitest";
import { DELETE, GET, PATCH, POST, PUT } from "./route";

const REQUEST_BODY = JSON.stringify({
  loanAmount: 2500.5,
  loanTermInMonths: 60,
  riskBand: "HIGH",
});

function postRequest(headers: Record<string, string> = {}): Request {
  return new Request("http://localhost:3000/api/quotes", {
    method: "POST",
    headers,
    body: REQUEST_BODY,
  });
}

function jsonResponse(body: unknown, status: number, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  delete process.env.BACKEND_BASE_URL;
});

describe("POST /api/quotes proxy", () => {
  it("forwards the request to the configured backend base URL", async () => {
    process.env.BACKEND_BASE_URL = "http://backend.internal:9000";
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }, 200));
    vi.stubGlobal("fetch", fetchMock);

    const response = await POST(postRequest({ "content-type": "application/json" }));

    expect(response.status).toBe(200);
    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://backend.internal:9000/api/quotes");
    expect(init.method).toBe("POST");
    expect(init.redirect).toBe("error");
    expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(init.body).toBe(REQUEST_BODY);
  });

  it("falls back to the local backend base URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }, 200));
    vi.stubGlobal("fetch", fetchMock);

    await POST(postRequest());

    const [url] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8000/api/quotes");
  });

  it("forwards content-type, x-request-id and traceparent", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }, 200));
    vi.stubGlobal("fetch", fetchMock);

    await POST(
      postRequest({
        "content-type": "application/json",
        "x-request-id": "req-abc",
        traceparent: "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
      }),
    );

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const forwarded = new Headers(init.headers);
    expect(forwarded.get("content-type")).toBe("application/json");
    expect(forwarded.get("x-request-id")).toBe("req-abc");
    expect(forwarded.get("traceparent")).toBe("00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01");
  });

  it("echoes backend correlation headers with no-store", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { quoteId: "q-1" },
          200,
          {
            "x-request-id": "req-xyz",
            traceparent: "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01",
          },
        ),
      ),
    );

    const response = await POST(postRequest({ "content-type": "application/json" }));

    expect(response.status).toBe(200);
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(response.headers.get("x-request-id")).toBe("req-xyz");
    expect(response.headers.get("traceparent")).toBe("00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01");
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(await response.json()).toEqual({ quoteId: "q-1" });
  });

  it("passes through backend errors including retry-after", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { error: { code: "UPSTREAM_CIRCUIT_OPEN", message: "Busy.", requestId: "req-7" } },
          503,
          { "retry-after": "7" },
        ),
      ),
    );

    const response = await POST(postRequest({ "content-type": "application/json" }));

    expect(response.status).toBe(503);
    expect(response.headers.get("retry-after")).toBe("7");
    expect(response.headers.get("cache-control")).toBe("no-store");
    expect(await response.json()).toEqual({
      error: { code: "UPSTREAM_CIRCUIT_OPEN", message: "Busy.", requestId: "req-7" },
    });
  });

  it("returns 503 in the contract error shape when the backend is unreachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const response = await POST(postRequest({ "content-type": "application/json" }));

    expect(response.status).toBe(503);
    expect(response.headers.get("cache-control")).toBe("no-store");
    const body = (await response.json()) as {
      error: { code: string; message: string; requestId: string };
    };
    expect(body.error.code).toBe("UPSTREAM_UNAVAILABLE");
    expect(body.error.requestId).toMatch(/^[\w-]{1,64}$/);
    expect(body.error.message).toBe(
      "The quote service is temporarily unavailable. Please try again.",
    );
    expect(response.headers.get("x-request-id")).toBe(body.error.requestId);
    expect(body.error.message).not.toContain("backend");
  });

  it("returns 504 in the contract error shape when the backend call times out", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new DOMException("The operation timed out.", "TimeoutError")),
    );

    const response = await POST(postRequest({ "content-type": "application/json" }));

    expect(response.status).toBe(504);
    const body = (await response.json()) as {
      error: { code: string; message: string; requestId: string };
    };
    expect(body.error.code).toBe("UPSTREAM_TIMEOUT");
    expect(body.error.requestId).toMatch(/^[\w-]{1,64}$/);
  });

  it("keeps a valid incoming x-request-id on proxy-generated errors", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const response = await POST(
      postRequest({ "content-type": "application/json", "x-request-id": "req-abc_1" }),
    );

    const body = (await response.json()) as { error: { requestId: string } };
    expect(body.error.requestId).toBe("req-abc_1");
  });

  it("replaces an invalid incoming x-request-id", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fetch failed")));

    const response = await POST(
      postRequest({ "content-type": "application/json", "x-request-id": "bad id!!" }),
    );

    const body = (await response.json()) as { error: { requestId: string } };
    expect(body.error.requestId).not.toBe("bad id!!");
    expect(body.error.requestId).toMatch(/^[\w-]{1,64}$/);
  });
});

describe("method not allowed", () => {
  it.each([["GET", GET], ["PUT", PUT], ["DELETE", DELETE], ["PATCH", PATCH]])(
    "returns 405 with Allow: POST for %s",
    async (_method, handler) => {
      const request = new Request("http://localhost:3000/api/quotes", { method: _method });
      const response = await handler(request);

      expect(response.status).toBe(405);
      expect(response.headers.get("allow")).toBe("POST");
      expect(response.headers.get("cache-control")).toBe("no-store");
      const body = (await response.json()) as {
        error: { code: string; message: string; requestId: string };
      };
      expect(body.error.code).toBe("METHOD_NOT_ALLOWED");
      expect(body.error.requestId).toMatch(/^[\w-]{1,64}$/);
    },
  );
});
