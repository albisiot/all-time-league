// Motore del gioco nel browser: Pyodide esegue gli stessi moduli Python del progetto (cartella py).
// Messaggi dalla pagina: {id, cmd, args}. Risposte: {id, ok, dati | errore}; durante le partite {tipo: "avanzamento"}.
// I comandi che cambiano la partita la salvano in IndexedDB: fino a SLOT carriere, chiavi "carriera" (la prima,
// come quando la carriera era una sola), "carriera-2", "carriera-3".
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const MODULI = ["avvio.py", "conoscenza.py", "direttore.py", "mercato.py", "motore_partita.py", "simula_draft.py", "intesa.py", "scambi.py", "staff.py", "allenamento.py", "cassa.py", "tattica.py", "nomi.py", "inventati.py", "gioco.py"];
let pyodide = null;
let gioco = null;

const post = (m) => self.postMessage(m);
const SLOT = 3;
let slot = 1;   // la carriera aperta: dove si salva
const chiave = (n) => (n === 1 ? "carriera" : `carriera-${n}`);
const numeroSlot = (n) => {
  n = Number(n);
  if (!Number.isInteger(n) || n < 1 || n > SLOT) throw new Error("Carriera inesistente");
  return n;
};
async function elencoCarriere() {
  const lista = [];
  for (let n = 1; n <= SLOT; n++) {
    const s = await leggi(chiave(n));
    lista.push({ slot: n, info: s ? s.info : null });
  }
  return lista;
}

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
  post({ tipo: "pronto", salvataggi: await elencoCarriere() });
}

async function salva(stato) {
  pyodide.runPython(`open("/salvataggio.bin", "wb").write(gioco.salva())`);
  const dati = pyodide.FS.readFile("/salvataggio.bin");
  await scrivi(chiave(slot), {
    dati, quando: Date.now(),
    info: { club: stato.club.nome, colori: stato.club.colori, stagione: stato.stagione, fase: stato.fase, quando: Date.now(),
      origine: stato.origine },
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
    const n = numeroSlot(args.slot || 1);
    const s = await leggi(chiave(n));
    if (!s) throw new Error("Nessun salvataggio");
    const r = ripristina(s.dati);
    if (r.ok) slot = n;
    return r;
  }
  if (cmd === "info") return elencoCarriere();
  if (cmd === "cancella") {
    await scrivi(chiave(numeroSlot(args.slot)), null);
    return elencoCarriere();
  }
  if (cmd === "esporta") {
    const s = await leggi(chiave(numeroSlot(args.slot || slot)));
    if (!s) throw new Error("Nessun salvataggio");
    return s.dati;
  }
  if (cmd === "importa") {
    const n = numeroSlot(args.slot || 1);
    const r = ripristina(new Uint8Array(args.dati));
    if (!r.ok) throw new Error(r.errore);
    slot = n;
    await salva(r.dati);
    return r;
  }
  if (cmd === "nuova") slot = numeroSlot(args.slot || 1);   // la nuova carriera va nello slot scelto
  const avanzamento = (n, tot, testo) => post({ tipo: "avanzamento", id, n, tot, testo });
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
