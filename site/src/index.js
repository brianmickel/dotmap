// Serves the published build from R2 at the paths the viewer already uses (data/build/<state>/...).
// Every other path is the viewer's static assets, which Cloudflare serves before this code runs.
// Byte ranges are passed to R2, because PMTiles reads its tiles by range.

const PREFIX = "data/build/";
const SERVED = /\.(json|pmtiles)$/;  // manifests, the layer index and tile archives; nothing else
const MAX_AGE = { json: 300, pmtiles: 3600 };

export default {
  async fetch(request, env) {
    const key = new URL(request.url).pathname.slice(1);
    if (!key.startsWith(PREFIX)) return env.ASSETS.fetch(request);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    }
    if (!SERVED.test(key) || key.split("/").some(s => s === "" || s.startsWith("."))) return notFound();
    return serve(env.BUILD, key, request);
  },
};

async function serve(bucket, key, request) {
  let object;
  try {
    object = await bucket.get(key, { range: request.headers, onlyIf: request.headers });
  } catch (err) {
    // R2 refuses a range that starts past the end of the object.
    if (/range/i.test(err.message)) return new Response("Range not satisfiable", { status: 416 });
    throw err;
  }
  if (object === null) return notFound();
  const headers = new Headers();
  object.writeHttpMetadata(headers);
  headers.set("etag", object.httpEtag);
  headers.set("accept-ranges", "bytes");
  headers.set("cache-control", `public, max-age=${MAX_AGE[key.split(".").pop()]}`);
  if (!("body" in object)) {  // a precondition (If-None-Match, If-Match, ...) did not hold
    const failed = request.headers.has("if-match") || request.headers.has("if-unmodified-since");
    return new Response(null, { status: failed ? 412 : 304, headers });
  }
  const body = request.method === "HEAD" ? null : object.body;
  if (!request.headers.has("range") || !object.range) {
    headers.set("content-length", String(object.size));
    return new Response(body, { status: 200, headers });
  }
  const { offset, length, suffix } = object.range;
  const start = suffix !== undefined ? Math.max(0, object.size - suffix) : offset ?? 0;
  const end = suffix !== undefined ? object.size - 1 : Math.min(object.size, start + (length ?? object.size - start)) - 1;
  headers.set("content-range", `bytes ${start}-${end}/${object.size}`);
  headers.set("content-length", String(end - start + 1));
  return new Response(body, { status: 206, headers });
}

function notFound() {
  return new Response("Not found", { status: 404 });
}
