// For the GitHub Pages version. Anything under live/ is answered by the app running in the main tab (index.html).
const root = new URL("./", self.location);
const live = root.pathname + "live/";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.origin === root.origin && url.pathname.startsWith(live)) event.respondWith(answer(event.request, url));
});

async function answer(request, url) {
  // Refuse changes sent from any other website, as the app itself does.
  if (request.method !== "GET" && !request.referrer.startsWith(root.origin + "/")) return new Response("", { status: 403 });
  const tabs = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const main = tabs.find((tab) => [root.pathname, root.pathname + "index.html"].includes(new URL(tab.url).pathname));
  if (!main) return request.mode === "navigate" ? Response.redirect(root.href) : new Response("", { status: 503 });

  const body = request.method === "GET" ? null : await request.arrayBuffer();
  const reply = await new Promise((resolve) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = (event) => resolve(event.data);
    main.postMessage({ method: request.method, path: "/" + url.pathname.slice(live.length), query: url.search.slice(1),
                       type: request.headers.get("Content-Type"), body }, [port2]);
  });
  const headers = new Headers(reply.headers);
  if (headers.has("Location")) return Response.redirect(new URL(headers.get("Location"), url), 303);
  return new Response(reply.body, { status: reply.status, headers });
}
