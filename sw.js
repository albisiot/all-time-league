// Service worker: tutto in cache per giocare offline. VERSIONE la aggiorna strumenti/crea_pwa.py.
const VERSIONE = "99f3b3f10f73";
const CACHE = "atl-" + VERSIONE;
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const CACHE_PYODIDE = "atl-pyodide-v314.0.8";  // separata: non si riscarica a ogni versione del gioco
const CACHE_FONT = "atl-font-manrope-1";        // il font Manrope da Google Fonts, salvato al primo uso
const FONT = ["fonts.googleapis.com", "fonts.gstatic.com"];
const LOCALI = [
  "./", "index.html", "style.css", "app.js", "worker.js", "manifest.webmanifest",
  "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable.png", "icons/apple-touch-icon.png",
  "dati/pacchetto.bin",
  "py/avvio.py", "py/conoscenza.py", "py/direttore.py", "py/mercato.py", "py/motore_partita.py",
  "py/simula_draft.py", "py/intesa.py", "py/scambi.py", "py/staff.py", "py/allenamento.py", "py/cassa.py", "py/tattica.py", "py/nomi.py", "py/inventati.py",
  "py/spogliatoio.py", "py/presidente.py", "py/rivali.py", "py/calendario.py", "py/maglie.py", "py/albo.py", "py/consigli.py", "py/graduatorie.py", "py/gioco.py",
];
const REMOTI = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
  .map((f) => PYODIDE + f);

self.addEventListener("install", (ev) => {
  ev.waitUntil((async () => {
    const c = await caches.open(CACHE);
    await c.addAll(LOCALI.map((u) => new Request(u, { cache: "reload" })));
    const p = await caches.open(CACHE_PYODIDE);
    await Promise.all(REMOTI.map(async (u) => {
      if (!(await p.match(u))) await p.add(new Request(u, { mode: "cors" }));
    }));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil((async () => {
    for (const nome of await caches.keys()) {
      if (nome.startsWith("atl-") && ![CACHE, CACHE_PYODIDE, CACHE_FONT].includes(nome)) await caches.delete(nome);
    }
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (ev) => {
  const req = ev.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  const remoto = req.url.startsWith(PYODIDE);
  const font = FONT.includes(url.hostname);
  if (!remoto && !font && url.origin !== self.location.origin) return;
  ev.respondWith((async () => {
    const trovata = await caches.match(req, { ignoreSearch: !remoto && !font });
    if (trovata) return trovata;
    try {
      const risposta = await fetch(req);
      if (risposta.ok) {
        const c = await caches.open(remoto ? CACHE_PYODIDE : font ? CACHE_FONT : CACHE);
        c.put(req, risposta.clone());
      }
      return risposta;
    } catch (e) {
      if (req.mode === "navigate") return (await caches.match("index.html")) || Response.error();
      throw e;
    }
  })());
});
