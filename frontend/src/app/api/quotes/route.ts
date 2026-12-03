export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const REQUEST_TIMEOUT_MS = 15_000;
const DEFAULT_BACKEND_BASE_URL = "http://127.0.0.1:8000";
const REQUEST_ID_PATTERN = /^[\w-]{1,64}$/;
const FORWARD_HEADERS = ["content-type", "x-request-id", "traceparent"] as const;
const ECHO_HEADERS = ["content-type", "x-request-id", "traceparent", "retry-after"] as const;

// Read at request time: the backend URL is deployment configuration,
// never baked in at build time.
function backendBaseUrl(): string {
  return process.env.BACKEND_BASE_URL || DEFAULT_BACKEND_BASE_URL;
}

function requestIdFrom(request: Request): string {
  const incoming = request.headers.get("x-request-id");
  if (incoming !== null && REQUEST_ID_PATTERN.test(incoming)) {
    return incoming;
  }
  return crypto.randomUUID();
}

function isTimeout(error: unknown): boolean {
  return (
    typeof error === "object" && error !== null && (error as { name?: unknown }).name === "TimeoutError"
  );
}

function errorResponse(
  status: number,
  code: string,
  message: string,
  requestId: string,
  extraHeaders: Record<string, string> = {},
): Response {
  return new Response(JSON.stringify({ error: { code, message, requestId } }), {
    status,
    headers: {
      "content-type": "application/json",
      "cache-control": "no-store",
      "x-request-id": requestId,
      ...extraHeaders,
    },
  });
}

export async function POST(request: Request): Promise<Response> {
  const requestId = requestIdFrom(request);

  const forwardHeaders = new Headers();
  for (const name of FORWARD_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) {
      forwardHeaders.set(name, value);
    }
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${backendBaseUrl()}/api/quotes`, {
      method: "POST",
      headers: forwardHeaders,
      body: await request.text(),
      redirect: "error",
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch (cause) {
    // Never leak stack traces or internal URLs.
    if (isTimeout(cause)) {
      return errorResponse(
        504,
        "UPSTREAM_TIMEOUT",
        "The quote service took too long to respond. Please try again.",
        requestId,
      );
    }
    return errorResponse(
      503,
      "UPSTREAM_UNAVAILABLE",
      "The quote service is temporarily unavailable. Please try again.",
      requestId,
    );
  }

  const responseHeaders = new Headers({ "cache-control": "no-store" });
  for (const name of ECHO_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) {
      responseHeaders.set(name, value);
    }
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

const methodNotAllowed = (request: Request): Response =>
  errorResponse(
    405,
    "METHOD_NOT_ALLOWED",
    "Use POST to request a quote.",
    requestIdFrom(request),
    { allow: "POST" },
  );

export const GET = methodNotAllowed;
export const PUT = methodNotAllowed;
export const PATCH = methodNotAllowed;
export const DELETE = methodNotAllowed;
export const OPTIONS = methodNotAllowed;
export const HEAD = methodNotAllowed;
