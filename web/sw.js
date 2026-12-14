// 极简 Service Worker：只为让浏览器把它识别为「可安装应用」
// 不做离线缓存，所有请求都走网络
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  e.respondWith(fetch(e.request).catch(() => new Response("离线", { status: 503 })));
});
