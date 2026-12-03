export const runtime = "nodejs";
export const dynamic = "force-dynamic";

function notImplemented(_request?: Request): Response {
  return Response.json({ error: { code: "NOT_IMPLEMENTED", message: "Stub" } }, { status: 501 });
}

export async function POST(_request: Request): Promise<Response> {
  return notImplemented();
}

export const GET = notImplemented;
export const PUT = notImplemented;
export const PATCH = notImplemented;
export const DELETE = notImplemented;
export const OPTIONS = notImplemented;
export const HEAD = notImplemented;
