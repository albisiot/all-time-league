// Motore del gioco nel browser: Pyodide esegue gli stessi moduli Python del progetto (cartella py).
// Messaggi dalla pagina: {id, cmd, args}, eseguiti uno alla volta. Risposte: {id, ok, dati | errore, nonSalvata};
// durante le partite {tipo: "avanzamento"}.
// I comandi che cambiano la partita la salvano in IndexedDB: fino a SLOT carriere, chiavi "carriera" (la prima,
// come quando la carriera era una sola), "carriera-2", "carriera-3". Se il salvataggio non riesce la partita va avanti in
// memoria: nonSalvata dice perché (null = salvata) e la pagina lo mostra finché un salvataggio riesce.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MODULI = ["avvio.py", "conoscenza.py", "direttore.py", "mercato.py", "motore_partita.py", "simula_draft.py", "intesa.py", "scambi.py", "staff.py", "allenamento.py", "cassa.py", "tattica.py", "nomi.py", "inventati.py", "spogliatoio.py", "presidente.py", "rivali.py", "calendario.py", "maglie.py", "albo.py", "consigli.py", "graduatorie.py", "gioco.py"];
let pyodide = null;
let gioco = null;

const post = (m) => self.postMessage(m);
const SLOT = 3;
let slot = null;        // la carriera aperta: dove si salva (null = nessuna)
let infoAperta = null;  // com'era all'ultimo salvataggio, riuscito o no
let nonSalvata = null;  // perché le ultime scelte stanno solo in memoria; null se sono salvate
const chiave = (n) => (n === 1 ? "carriera" : `carriera-${n}`);
const numeroSlot = (n) => {
  n = Number(n);
  if (!Number.isInteger(n) || n < 1 || n > SLOT) throw new Error("Carriera inesistente");
  return n;
};
async function elencoCarriere() {
  const lista = [];
  for (let n = 1; n <= SLOT; n++) {
    if (n === slot && nonSalvata) {   // sul dispositivo c'è una versione più vecchia, o niente
      lista.push({ slot: n, info: { ...infoAperta, nonSalvata: true } });
      continue;
    }
    const s = await leggi(chiave(n));
    lista.push({ slot: n, info: s ? s.info : null });
  }
  return lista;
}

// ------------------------------------------------------------ IndexedDB
let database = null;
function apriDatabase() {
  if (database) return Promise.resolve(database);
  return new Promise((ok, ko) => {
    const r = indexedDB.open("all-time-league", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("salvataggi");
    r.onsuccess = () => {
      database = r.result;
      database.onversionchange = chiudiDatabase;
      database.onclose = () => { database = null; };
      ok(database);
    };
    r.onerror = () => ko(r.error);
  });
}
function chiudiDatabase() {
  if (database) database.close();
  database = null;
}
// Una transazione, conclusa quando i dati sono davvero scritti. Lo spazio finito arriva solo con onabort: senza, l'app
// aspetterebbe per sempre. Se la connessione si è persa (su iPhone capita dopo una pausa) si riapre e si riprova una volta.
async function transazione(modo, lavoro) {
  for (let prova = 0; ; prova++) {
    try {
      const d = await apriDatabase();
      return await new Promise((ok, ko) => {
        const t = d.transaction("salvataggi", modo);
        const r = lavoro(t.objectStore("salvataggi"));
        t.oncomplete = () => ok(r.result);
        t.onabort = () => ko(t.error || new Error("Scrittura interrotta"));
      });
    } catch (e) {
      if (prova || (e && e.name === "QuotaExceededError")) throw e;
      chiudiDatabase();
    }
  }
}
const leggi = async (chiave) => (await transazione("readonly", (s) => s.get(chiave))) || null;
const scrivi = (chiave, valore) => transazione("readwrite", (s) => (valore === null ? s.delete(chiave) : s.put(valore, chiave)));

// ------------------------------------------------------------ avvio
async function avvia() {
  post({ tipo: "avvio", testo: "Carico Python (la prima volta può volerci un minuto)…" });
  const { loadPyodide } = await import(PYODIDE + "pyodide.mjs");   // non in testa: la CSP della pagina lo rifiuterebbe
  pyodide = await loadPyodide({ indexURL: PYODIDE });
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

function inMemoria() {   // la carriera aperta, com'è adesso
  pyodide.runPython(`open("/salvataggio.bin", "wb").write(gioco.salva())`);
  return pyodide.FS.readFile("/salvataggio.bin");
}
const statoAperta = () => JSON.parse(gioco.api("stato")).dati;

async function salva(stato) {
  if (slot === null) throw new Error("Nessuna carriera aperta");
  const quando = Date.now();
  infoAperta = { club: stato.club.nome, colori: stato.club.colori, stagione: stato.stagione, fase: stato.fase, quando, origine: stato.origine };
  try {
    await scrivi(chiave(slot), { dati: inMemoria(), quando, info: infoAperta });
    nonSalvata = null;
  } catch (e) {
    nonSalvata = e && e.name === "QuotaExceededError" ? "sul dispositivo non c'è più spazio" : "il browser non riesce a scrivere i dati";
  }
}

// Se il file non va bene resta aperta la carriera di prima (gioco.apri)
function apri(dati, n) {
  pyodide.FS.writeFile("/salvataggio.bin", dati);
  const r = JSON.parse(pyodide.runPython(`gioco.apri(open("/salvataggio.bin", "rb").read())`));
  if (r.ok) aperta(n);
  return r;
}
function aperta(n) {
  slot = n;
  nonSalvata = null;
}

// ------------------------------------------------------------ comandi
async function esegui(id, cmd, args) {
  if (cmd === "carica") {
    const n = numeroSlot(args.slot || 1);
    if (n === slot && nonSalvata) return { ok: true, dati: statoAperta() };   // quella che conta sta in memoria
    const s = await leggi(chiave(n));
    if (!s) throw new Error("Nessun salvataggio");
    return apri(s.dati, n);
  }
  if (cmd === "info") return elencoCarriere();
  if (cmd === "cancella") {
    const n = numeroSlot(args.slot);
    await scrivi(chiave(n), null);
    if (n === slot) aperta(null);
    else if (nonSalvata) await salva(statoAperta());   // forse adesso c'è spazio
    return elencoCarriere();
  }
  if (cmd === "salva") {   // «Riprova» dopo un salvataggio non riuscito
    if (nonSalvata) await salva(statoAperta());
    return elencoCarriere();
  }
  if (cmd === "esporta") {
    const n = numeroSlot(args.slot || slot);
    if (n === slot && nonSalvata) return inMemoria();
    const s = await leggi(chiave(n));
    if (!s) throw new Error("Nessun salvataggio");
    return s.dati;
  }
  if (cmd === "importa") {
    const n = numeroSlot(args.slot || 1);
    const r = apri(new Uint8Array(args.dati), n);
    if (r.ok) await salva(r.dati);
    return r;
  }
  const nuova = cmd === "nuova" ? numeroSlot(args.slot || 1) : null;   // la nuova carriera va nello slot scelto
  const avanzamento = (n, tot, testo) => post({ tipo: "avanzamento", id, n, tot, testo });
  const risposta = JSON.parse(gioco.api(cmd, JSON.stringify(args || {}), avanzamento));
  if (risposta.ok && nuova) aperta(nuova);
  if (risposta.ok && risposta.salva) await salva(risposta.dati);
  return risposta;
}

const pronto = avvia().catch((e) => post({ tipo: "errore_avvio", errore: String(e && e.message || e) }));

async function rispondi({ id, cmd, args }) {
  try {
    const r = await esegui(id, cmd, args);
    if (r && typeof r === "object" && "ok" in r && !(r instanceof Uint8Array)) post({ id, ...r, nonSalvata });
    else post({ id, ok: true, dati: r, nonSalvata });
  } catch (e) {
    post({ id, ok: false, errore: String(e && e.message || e), nonSalvata });
  }
}

// Un comando alla volta: chi arriva mentre si salva aspetta la fine
let coda = pronto;
self.onmessage = (ev) => { coda = coda.then(() => rispondi(ev.data)); };
