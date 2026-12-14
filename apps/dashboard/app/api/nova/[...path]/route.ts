import type { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const API_URL = (process.env.NOVA_API_URL ?? "http://127.0.0.1:8765").replace(/\/$/, "");
const API_TOKEN = process.env.NOVA_API_TOKEN ?? "";

async function proxy(request: NextRequest, { params }: { params: { path: string[] } }) {
  const target = `${API_URL}/api/${params.path.join("/")}${request.nextUrl.search}`;
  const headers = new Headers();
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (API_TOKEN) headers.set("authorization", `Bearer ${API_TOKEN}`);

  const hasBody = !["GET", "HEAD"].includes(request.method);
  try {
    const upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.text() : undefined,
      cache: "no-store",
    });
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "content-type": upstream.headers.get("content-type") ?? "application/json",
        "cache-control": "no-store",
      },
    });
  } catch (error) {
    return Response.json(
      {
        error: {
          code: "relay_unreachable",
          message: `The dashboard could not reach NOVA at ${API_URL}. Is it running and reachable? (${String(error)})`,
        },
      },
      { status: 502 },
    );
  }
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
