// Motore del gioco nel browser: Pyodide esegue gli stessi moduli Python del progetto (cartella py).
// Messaggi dalla pagina: {id, cmd, args}. Risposte: {id, ok, dati | errore}; durante le partite {tipo: "avanzamento"}.
// I comandi che cambiano la partita la salvano in IndexedDB (una carriera, chiave "carriera").
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const MODULI = ["avvio.py", "conoscenza.py", "direttore.py", "mercato.py", "motore_partita.py", "simula_draft.py", "gioco.py"];
let pyodide = null;
let gioco = null;

const post = (m) => self.postMessage(m);

// ------------------------------------------------------------ IndexedDB
function db() {
  return new Promise((ok, ko) => {
    const r = indexedDB.open("all-time-league", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("salvataggi");
    r.onsuccess = () => ok(r.result);
    r.onerror = () => ko(r.error);
  });
}
async function leggi(chiave) {
  const d = await db();
  return new Promise((ok, ko) => {
    const r = d.transaction("salvataggi").objectStore("salvataggi").get(chiave);
    r.onsuccess = () => ok(r.result || null);
    r.onerror = () => ko(r.error);
  });
}
async function scrivi(chiave, valore) {
  const d = await db();
  return new Promise((ok, ko) => {
    const t = d.transaction("salvataggi", "readwrite");
    if (valore === null) t.objectStore("salvataggi").delete(chiave);
    else t.objectStore("salvataggi").put(valore, chiave);
    t.oncomplete = () => ok();
    t.onerror = () => ko(t.error);
  });
}

// ------------------------------------------------------------ avvio
async function avvia() {
  post({ tipo: "avvio", testo: "Carico Python (la prima volta può volerci un minuto)…" });
  pyodide = await loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/" });
  post({ tipo: "avvio", testo: "Carico calciatori e tecnici…" });
  pyodide.FS.mkdirTree("/gioco");
  const testi = await Promise.all(MODULI.map((f) => fetch("py/" + f).then((r) => {
    if (!r.ok) throw new Error("Manca py/" + f);
    return r.text();
  })));
  MODULI.forEach((f, i) => pyodide.FS.writeFile("/gioco/" + f, testi[i]));
  const pacchetto = new Uint8Array(await (await fetch("dati/pacchetto.bin")).arrayBuffer());
  pyodide.FS.writeFile("/gioco/pacchetto.bin", pacchetto);
  pyodide.runPython(`
import sys
sys.path.insert(0, "/gioco")
import avvio
avvio.prepara()
import gzip, pickle, gioco
_dati = open("/gioco/pacchetto.bin", "rb").read()
if _dati[:2] == b"\\x1f\\x8b":
    _dati = gzip.decompress(_dati)
gioco.carica_dati_gioco(pickle.loads(_dati))
del _dati
`);
  pyodide.FS.unlink("/gioco/pacchetto.bin");
  gioco = pyodide.pyimport("gioco");
  const salvataggio = await leggi("carriera");
  post({ tipo: "pronto", salvataggio: salvataggio ? salvataggio.info : null });
}

async function salva(stato) {
  pyodide.runPython(`open("/salvataggio.bin", "wb").write(gioco.salva())`);
  const dati = pyodide.FS.readFile("/salvataggio.bin");
  await scrivi("carriera", {
    dati, quando: Date.now(),
    info: { club: stato.club.nome, colori: stato.club.colori, stagione: stato.stagione, fase: stato.fase, quando: Date.now() },
  });
}

function ripristina(dati) {
  pyodide.FS.writeFile("/salvataggio.bin", dati);
  pyodide.runPython(`gioco.ripristina(open("/salvataggio.bin", "rb").read())`);
  return JSON.parse(gioco.api("stato"));
}

// ------------------------------------------------------------ comandi
async function esegui(id, cmd, args) {
  if (cmd === "carica") {
    const s = await leggi("carriera");
    if (!s) throw new Error("Nessun salvataggio");
    return ripristina(s.dati);
  }
  if (cmd === "info") {
    const s = await leggi("carriera");
    return s ? s.info : null;
  }
  if (cmd === "cancella") {
    await scrivi("carriera", null);
    return true;
  }
  if (cmd === "esporta") {
    const s = await leggi("carriera");
    if (!s) throw new Error("Nessun salvataggio");
    return s.dati;
  }
  if (cmd === "importa") {
    const r = ripristina(new Uint8Array(args.dati));
    if (!r.ok) throw new Error(r.errore);
    await salva(r.dati);
    return r;
  }
  const avanzamento = (n, tot) => post({ tipo: "avanzamento", id, n, tot });
  const risposta = JSON.parse(gioco.api(cmd, JSON.stringify(args || {}), avanzamento));
  if (risposta.ok && risposta.salva) await salva(risposta.dati);
  return risposta;
}

const pronto = avvia().catch((e) => post({ tipo: "errore_avvio", errore: String(e && e.message || e) }));

self.onmessage = async (ev) => {
  const { id, cmd, args } = ev.data;
  await pronto;
  try {
    const r = await esegui(id, cmd, args);
    if (r && typeof r === "object" && "ok" in r && !(r instanceof Uint8Array)) post({ id, ...r });
    else post({ id, ok: true, dati: r });
  } catch (e) {
    post({ id, ok: false, errore: String(e && e.message || e) });
  }
};
