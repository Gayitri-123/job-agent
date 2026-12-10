import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "proxy-authenticate",
  "proxy-authorization",
  "te",
  "trailer",
  "transfer-encoding",
  "upgrade",
  "host",
  "content-length",
]);

async function proxy(req: NextRequest, { params }: { params: { path: string[] } }) {
  const base = (process.env.API_URL || "http://127.0.0.1:8010").replace(/\/$/, "");
  const target = `${base}/api/${params.path.join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  req.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) {
      headers.set(key, value);
    }
  });
  if (!headers.has("x-forwarded-for") && req.ip) {
    headers.set("x-forwarded-for", req.ip);
  }

  let body: BodyInit | undefined;
  if (req.method !== "GET" && req.method !== "HEAD") {
    const buf = await req.arrayBuffer();
    if (buf.byteLength > 0) body = buf;
  }

  const upstream = await fetch(target, {
    method: req.method,
    headers,
    body,
    cache: "no-store",
    redirect: "manual",
  });

  const resHeaders = new Headers();
  const hasGetSetCookie = typeof (upstream.headers as any).getSetCookie === "function";
  upstream.headers.forEach((value, key) => {
    const k = key.toLowerCase();
    if (hasGetSetCookie && k === "set-cookie") return;
    if (!HOP_BY_HOP.has(k) && k !== "content-encoding") {
      resHeaders.append(key, value);
    }
  });
  if (hasGetSetCookie) {
    for (const c of (upstream.headers as any).getSetCookie() as string[]) {
      resHeaders.append("set-cookie", c);
    }
  }

  return new Response(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: resHeaders,
  });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE, proxy as OPTIONS };
