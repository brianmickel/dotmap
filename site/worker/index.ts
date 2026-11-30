// The site's Worker. Static assets (the built viewer) are served by Cloudflare before this runs;
// this handles the two kinds of data the viewer reads from the private R2 bucket:
//
//   /data/build/<area>/index.json and /data/build/<area>/<layer>/manifest.json
//       small JSON, cached briefly, because a republish replaces them in place;
//   /tiles/<area>/<layer>/<archive>/<z>/<x>/<y>.mvt
//       one vector tile, read from the named PMTiles archive. Archives are named by their content,
//       so a tile's address never changes what it holds: the edge keeps tiles for a year, keyed by
//       this Worker's deployed version too, so a new deploy never serves an older Worker's
//       responses. Browsers keep them for a day, which bounds how long a bad response can stick.

import { PMTiles, type RangeResponse, type Source } from "pmtiles";

interface Env {
  ASSETS: Fetcher;
  BUILD: R2Bucket;
  VERSION: WorkerVersionMetadata;
}

const AREA = "([0-9]{2}|us)";
const LAYER = "([a-z][a-z0-9_]*)";
const JSON_PATH = new RegExp(`^/data/build/${AREA}/(index\\.json|${LAYER}/manifest\\.json)$`);
const TILE_PATH = new RegExp(`^/tiles/${AREA}/${LAYER}/(dots-[0-9a-f]{12}\\.pmtiles)/(\\d{1,2})/(\\d{1,7})/(\\d{1,7})\\.mvt$`);
const JSON_MAX_AGE = 60;
const TILE_BROWSER_MAX_AGE = 24 * 3600;
const TILE_EDGE_MAX_AGE = 365 * 24 * 3600;

export default {
  async fetch(request, env, ctx): Promise<Response> {
    const url = new URL(request.url);
    const json = JSON_PATH.test(url.pathname);
    const tile = parseTile(url.pathname);
    if (!json && !tile) return env.ASSETS.fetch(request);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Method not allowed", { status: 405, headers: { allow: "GET, HEAD" } });
    }
    return tile ? serveTile(env, tile, request, ctx) : serveJson(env.BUILD, url.pathname.slice(1), request);
  },
} satisfies ExportedHandler<Env>;

interface TileAddress {
  key: string;  // the archive's key in the bucket
  z: number;
  x: number;
  y: number;
}

function parseTile(path: string): TileAddress | null {
  const [, area, layer, archive, z, x, y] = TILE_PATH.exec(path) ?? [];
  if (!area || !layer || !archive || !z || !x || !y) return null;
  const [zn, xn, yn] = [Number(z), Number(x), Number(y)];
  if (zn > 24 || xn >= 2 ** zn || yn >= 2 ** zn) return null;
  return { key: `data/build/${area}/${layer}/${archive}`, z: zn, x: xn, y: yn };
}

async function serveJson(bucket: R2Bucket, key: string, request: Request): Promise<Response> {
  const object = await bucket.get(key, { onlyIf: request.headers });
  if (object === null) return new Response("Not found", { status: 404 });
  const headers = new Headers({ "content-type": "application/json", "cache-control": `public, max-age=${JSON_MAX_AGE}` });
  headers.set("etag", object.httpEtag);
  if (!("body" in object)) return new Response(null, { status: 304, headers });
  return new Response(request.method === "HEAD" ? null : object.body, { headers });
}

async function serveTile(env: Env, { key, z, x, y }: TileAddress, request: Request,
                         ctx: ExecutionContext): Promise<Response> {
  const cache = caches.default;
  const keyUrl = new URL(request.url);
  keyUrl.search = `worker=${env.VERSION.id}`;
  const cacheKey = new Request(keyUrl.toString(), { method: "GET" });

  // The edge cache holds the plain tile (or an empty 204), never a gzipped body: every response
  // to the browser is built below from those bytes, so a hit and a miss cannot differ.
  let bytes: ArrayBuffer | null;
  const hit = await cache.match(cacheKey);
  if (hit) {
    bytes = hit.status === 204 ? null : await hit.arrayBuffer();
  } else {
    let archive = archives.get(key);
    if (!archive) {
      archive = new PMTiles(new R2Source(env.BUILD, key));
      archives.set(key, archive);
    }
    try {
      bytes = (await archive.getZxy(z, x, y))?.data ?? null;  // the reader returns the tile unzipped
    } catch (err) {
      if (err instanceof ArchiveMissing) return new Response("Not found", { status: 404 });
      throw err;
    }
    const stored = new Response(bytes, { status: bytes ? 200 : 204, headers: { "cache-control": `s-maxage=${TILE_EDGE_MAX_AGE}` } });
    ctx.waitUntil(cache.put(cacheKey, stored));
  }
  return tileResponse(bytes, request.method === "HEAD");
}

function tileResponse(bytes: ArrayBuffer | null, head: boolean): Response {
  const headers = new Headers({ "cache-control": `public, max-age=${TILE_BROWSER_MAX_AGE}` });
  if (!bytes) return new Response(null, { status: 204, headers });  // no dots here: MapLibre draws nothing
  headers.set("content-type", "application/vnd.mapbox-vector-tile");
  headers.set("content-encoding", "gzip");  // the runtime gzips the body once on the way out
  return new Response(head ? null : bytes, { headers });
}

// One reader per archive for the life of this isolate, so its header and directories are read
// from R2 once rather than for every tile.
const archives = new Map<string, PMTiles>();

class ArchiveMissing extends Error {}

class R2Source implements Source {
  readonly bucket: R2Bucket;
  readonly key: string;

  constructor(bucket: R2Bucket, key: string) {
    this.bucket = bucket;
    this.key = key;
  }

  getKey(): string {
    return this.key;
  }

  async getBytes(offset: number, length: number): Promise<RangeResponse> {
    const object = await this.bucket.get(this.key, { range: { offset, length } });
    if (object === null) {
      archives.delete(this.key);
      throw new ArchiveMissing(this.key);
    }
    return { data: await object.arrayBuffer(), etag: object.etag };
  }
}
