// Motore del gioco nel browser: Pyodide esegue gli stessi moduli Python del progetto (cartella py).
// Messaggi dalla pagina: {id, cmd, args}, eseguiti uno alla volta. Risposte: {id, ok, dati | errore, nonSalvata};
// durante le partite {tipo: "avanzamento"}.
// I comandi che cambiano la partita la salvano in IndexedDB: fino a SLOT carriere, chiavi "carriera" (la prima,
// come quando la carriera era una sola), "carriera-2", "carriera-3". Se il salvataggio non riesce la partita va avanti in
// memoria: nonSalvata dice perché (null = salvata) e la pagina lo mostra finché un salvataggio riesce.
// Se intanto la carriera è andata avanti in un'altra scheda non si scrive niente: si riapre com'è adesso e la risposta ha
// superata e lo stato nuovo (LEG166).
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MODULI = ["avvio.py", "conoscenza.py", "direttore.py", "mercato.py", "motore_partita.py", "simula_draft.py", "intesa.py", "scambi.py", "staff.py", "allenamento.py", "cassa.py", "tattica.py", "nomi.py", "inventati.py", "spogliatoio.py", "presidente.py", "rivali.py", "calendario.py", "maglie.py", "albo.py", "consigli.py", "graduatorie.py", "gioco.py"];
let pyodide = null;
let gioco = null;

const post = (m) => self.postMessage(m);
const SLOT = 3;
let slot = null;        // la carriera aperta: dove si salva (null = nessuna)
let infoAperta = null;  // com'era all'ultimo salvataggio, riuscito o no
let nonSalvata = null;  // perché le ultime scelte stanno solo in memoria; null se sono salvate
let ultimo = null;      // «quando» del salvataggio da cui viene la carriera aperta: se sul dispositivo è cambiato, l'ha scritto un'altra scheda
class Superata extends Error {}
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
// lavoro riceve l'archivio, una funzione che annulla tutto con un errore e il numero della prova.
async function transazione(modo, lavoro) {
  for (let prova = 0; ; prova++) {
    try {
      const d = await apriDatabase();
      return await new Promise((ok, ko) => {
        const t = d.transaction("salvataggi", modo);
        let motivo = null;
        const r = lavoro(t.objectStore("salvataggi"), (e) => { motivo = e; t.abort(); }, prova);
        t.oncomplete = () => ok(r.result);
        t.onabort = () => ko(motivo || t.error || new Error("Scrittura interrotta"));
      });
    } catch (e) {
      if (prova || e instanceof Superata || (e && e.name === "QuotaExceededError")) throw e;
      chiudiDatabase();
    }
  }
}
const leggi = async (chiave) => (await transazione("readonly", (s) => s.get(chiave))) || null;
const scrivi = (chiave, valore) => transazione("readwrite", (s) => (valore === null ? s.delete(chiave) : s.put(valore, chiave)));
const quandoDi = (s) => (s && s.quando) || null;
// Scrive solo se sul dispositivo c'è ancora il salvataggio di «sopra» (o niente), tutto nella stessa transazione. Alla
// seconda prova può esserci già questo: la prima era arrivata in fondo.
const scriviSopra = (chiave, valore, sopra) => transazione("readwrite", (s, ferma, prova) => {
  const r = s.get(chiave);
  r.onsuccess = () => {
    const c = r.result;
    if (c && quandoDi(c) !== sopra && !(prova && quandoDi(c) === valore.quando)) return ferma(new Superata("Superata"));
    s.put(valore, chiave);
  };
  return r;
});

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

// daCapo: una carriera nuova o importata prende il posto di quella che c'era
async function salva(stato, daCapo = false) {
  if (slot === null) throw new Error("Nessuna carriera aperta");
  const quando = Math.max(Date.now(), (ultimo || 0) + 1);
  infoAperta = { club: stato.club.nome, colori: stato.club.colori, stagione: stato.stagione, fase: stato.fase, quando, origine: stato.origine };
  try {
    const valore = { dati: inMemoria(), quando, info: infoAperta };
    if (daCapo) await scrivi(chiave(slot), valore);
    else await scriviSopra(chiave(slot), valore, ultimo);
    ultimo = quando;
    nonSalvata = null;
  } catch (e) {
    if (e instanceof Superata) throw e;
    nonSalvata = e && e.name === "QuotaExceededError" ? "sul dispositivo non c'è più spazio" : "il browser non riesce a scrivere i dati";
  }
}

// Se il file non va bene resta aperta la carriera di prima (gioco.apri)
function apri(dati, n, quando = null) {
  pyodide.FS.writeFile("/salvataggio.bin", dati);
  const r = JSON.parse(pyodide.runPython(`gioco.apri(open("/salvataggio.bin", "rb").read())`));
  if (r.ok) aperta(n, quando);
  return r;
}
function aperta(n, quando = null) {
  slot = n;
  ultimo = quando;
  nonSalvata = null;
}
async function carica(n) {
  const s = await leggi(chiave(n));
  if (!s) throw new Error("Nessun salvataggio");
  return apri(s.dati, n, quandoDi(s));
}

// ------------------------------------------------------------ comandi
async function esegui(id, cmd, args) {
  if (cmd === "carica") {
    const n = numeroSlot(args.slot || 1);
    if (n === slot && nonSalvata) return { ok: true, dati: statoAperta() };   // quella che conta sta in memoria
    return carica(n);
  }
  if (cmd === "allinea") {   // la pagina torna in vista: la carriera è ancora quella salvata?
    if (slot !== null && !nonSalvata) {
      const s = await leggi(chiave(slot));
      if (s && quandoDi(s) !== ultimo) throw new Superata("Superata");
    }
    return null;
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
    if (r.ok) await salva(r.dati, true);
    return r;
  }
  const nuova = cmd === "nuova" ? numeroSlot(args.slot || 1) : null;   // la nuova carriera va nello slot scelto
  const avanzamento = (n, tot, testo) => post({ tipo: "avanzamento", id, n, tot, testo });
  const risposta = JSON.parse(gioco.api(cmd, JSON.stringify(args || {}), avanzamento));
  if (risposta.ok && nuova) aperta(nuova);
  if (risposta.ok && risposta.salva) await salva(risposta.dati, Boolean(nuova));
  return risposta;
}

const pronto = avvia().catch((e) => post({ tipo: "errore_avvio", errore: String(e && e.message || e) }));

const SUPERATA = "Carriera andata avanti in un'altra scheda: ora la vedi aggiornata.";
let ricevuto = 0, daScartare = 0;   // LEG166: i comandi partiti prima di vedere la carriera aggiornata non valgono più

async function rispondi({ id, cmd, args }) {
  if (id <= daScartare) return post({ id, ok: false, errore: SUPERATA + " Rifai l'ultima scelta.", nonSalvata });
  try {
    const r = await esegui(id, cmd, args);
    if (r && typeof r === "object" && "ok" in r && !(r instanceof Uint8Array)) post({ id, ...r, nonSalvata });
    else post({ id, ok: true, dati: r, nonSalvata });
  } catch (e) {
    let errore = String(e && e.message || e), dati = null;
    if (e instanceof Superata) {   // si riparte da dov'è arrivata nell'altra scheda
      try {
        const r = await carica(slot);
        if (!r.ok) throw new Error(r.errore);
        dati = r.dati;
        daScartare = ricevuto;
        errore = SUPERATA + (cmd === "allinea" ? "" : " Rifai l'ultima scelta.");
      } catch (x) { errore = String(x && x.message || x); }
    }
    post({ id, ok: false, errore, superata: dati, nonSalvata });
  }
}

// Un comando alla volta: chi arriva mentre si salva aspetta la fine
let coda = pronto;
self.onmessage = (ev) => { ricevuto = ev.data.id; coda = coda.then(() => rispondi(ev.data)); };
