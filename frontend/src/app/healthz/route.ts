export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// Liveness only: never probes the backend, so an outage cannot cascade.
export function GET(): Response {
  return Response.json({ status: "ok" }, { headers: { "cache-control": "no-store" } });
}
