// HTTP entry point: create short links and redirect visitors.
import { createServer, IncomingMessage, ServerResponse } from "node:http";
import { LinkStore } from "./store";

const port = Number(process.env.PORT ?? 8080);
const ttlDays = Number(process.env.LINK_TTL_DAYS ?? 30);
const store = new LinkStore(ttlDays);

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve) => {
    let data = "";
    req.on("data", (chunk) => (data += chunk));
    req.on("end", () => resolve(data));
  });
}

export async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
  if (req.method === "POST" && req.url === "/links") {
    const { url } = JSON.parse(await readBody(req));
    const code = store.create(url);
    res.writeHead(201, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ code }));
    return;
  }
  const target = store.resolve((req.url ?? "/").slice(1));
  if (target) {
    res.writeHead(302, { Location: target });
  } else {
    res.writeHead(404);
  }
  res.end();
}

setInterval(() => store.purgeExpired(), 60 * 60 * 1000);
createServer(handle).listen(port);
