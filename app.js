// Interfaccia della PWA. Tutta la logica è in Python (worker.js -> py/gioco.py): qui solo viste e comandi.
const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (x, d = 2) => (x == null ? "–" : Number(x).toFixed(d).replace(".", ","));

// ------------------------------------------------------------ iPhone: niente zoom
// Safari ignora user-scalable=no: si bloccano a mano il pizzico (gesture*) e i movimenti a due dita.
for (const tipo of ["gesturestart", "gesturechange", "gestureend"]) {
  document.addEventListener(tipo, (ev) => ev.preventDefault(), { passive: false });
}
document.addEventListener("touchmove", (ev) => { if (ev.touches.length > 1) ev.preventDefault(); }, { passive: false });

// ------------------------------------------------------------ comunicazione con il worker
const worker = new Worker("worker.js", { type: "module" });
const attese = new Map();
let prossimoId = 1;
let avvioPronto;
const pronto = new Promise((ok) => (avvioPronto = ok));

worker.onmessage = (ev) => {
  const m = ev.data;
  if (m.tipo === "avvio") return;   // all'avvio c'è il logo al posto delle scritte di caricamento
  if (m.tipo === "errore_avvio") return notaAvvio("Errore all'avvio: " + m.errore + ". Serve la connessione la prima volta.", true);
  if (m.tipo === "pronto") return avvioPronto(m.salvataggi);
  if (m.tipo === "avanzamento") return barra(m.n / m.tot, m.testo || `Giornata ${m.n} di ${m.tot}`);
  const p = attese.get(m.id);
  if (!p) return;
  attese.delete(m.id);
  if (m.ok) p.ok(m.dati);
  else p.ko(new Error(m.errore));
};

function chiama(cmd, args = {}, messaggio = null) {
  if (messaggio) attesa(messaggio);
  return new Promise((ok, ko) => {
    const id = prossimoId++;
    attese.set(id, { ok, ko });
    worker.postMessage({ id, cmd, args });
  }).finally(() => messaggio && fineAttesa());
}

// Comando che cambia la partita: aggiorna lo stato e ridisegna
async function azione(cmd, args = {}, messaggio = "Un momento…") {
  try {
    const prima = stato && stato.fase;
    const s = await chiama(cmd, args, messaggio);
    if (s && s.fase) { stato = s; chiediConservazione(); }
    chiudiFoglio();
    disegna();
    if (stato && stato.fase !== prima) window.scrollTo(0, 0);
    return s;
  } catch (e) {
    avviso(e.message);
    return null;
  }
}

// ------------------------------------------------------------ attesa, avvisi
// Schermata d'avvio: il logo e una barra che scorre; una nota solo se tarda (la prima volta scarica Python) o se c'è un errore
function notaAvvio(testo, errore = false) {
  const nota = $("#avvio-nota");
  if (!nota) return attesa(testo);
  nota.textContent = testo;
  nota.classList.toggle("errore", errore);
  nota.hidden = false;
  if (errore) $("#avvio").classList.add("fermo");
}
function chiudiAvvio() {
  const el = $("#avvio");
  if (!el) return;
  el.classList.add("via");
  setTimeout(() => el.remove(), 400);
}

function attesa(testo) {
  $("#attesa").hidden = false;
  $("#attesa-testo").textContent = testo;
}
function barra(quota, testo) {
  attesa(testo);
  $("#attesa-barra").hidden = false;
  $("#attesa-barra div").style.width = Math.round(quota * 100) + "%";
}
function fineAttesa() {
  $("#attesa").hidden = true;
  $("#attesa-barra").hidden = true;
  $("#attesa-barra div").style.width = "0";
}
let timerAvviso;
function avviso(testo, ok = false) {
  const el = $("#avviso");
  el.textContent = testo;
  el.className = "avviso" + (ok ? " ok" : "");
  el.hidden = false;
  clearTimeout(timerAvviso);
  timerAvviso = setTimeout(() => (el.hidden = true), 3500);
}

// ------------------------------------------------------------ stato dell'interfaccia
let stato = null;           // stato della partita (da gioco.stato())
let scheda = "ufficio";     // scheda attiva
let filtro = { pos: "", testo: "", ordine: "stima" };
let rosaClub = null;        // club mostrato nella scheda Rosa (null = il mio)

const NOMI_FASI = {
  tecnico_iniziale: "Scelta del tecnico", staff_iniziale: "Scelta dello staff", draft_iniziale: "Draft iniziale", pre_stagione: "Inizio stagione",
  stagione: "Campionato", meta_stagione: "Metà stagione", playoff: "Playoff", fine_stagione: "Fine stagione", tecnico: "Estate: tecnico",
  rinnovi: "Estate: contratti", draft: "Draft annuale", scambi: "Estate: scambi", svincolati: "Mercato svincolati", completamento: "Completamento rosa",
  esonerato: "Esonerato", fine_carriera: "Fine della carriera",
};
const POSIZIONI = ["POR", "DC", "TER", "MED", "CC", "TRQ", "ALA", "ATT"];
const RUOLO_POS = { POR: "Portiere", DC: "Difensore", TER: "Difensore", MED: "Centrocampista", CC: "Centrocampista", TRQ: "Centrocampista", ALA: "Attaccante", ATT: "Attaccante" };
// Tetto ingaggi a scelta (LEG67): margine sul monte ingaggi medio della lega
const TETTI = [["Stretto", "Stretto: pari al monte medio"], ["Normale", "Normale: monte medio + 3%"],
  ["Largo", "Largo: monte medio + 15%"], ["Nessuno", "Nessun tetto"], ["Personalizzato", "Scelgo io la cifra"]];
const tettoT = (x) => (x == null ? "nessuno" : num(x));
const RUOLI_BREVI = { Portiere: "POR", Difensore: "DIF", Centrocampista: "CEN", Attaccante: "ATT" };

function stemma(colori, nome = "") {
  const [a, b] = colori || ["#334155", "#fff"];
  const sigla = nome.split(" ").pop().slice(0, 3).toUpperCase();
  return `<div class="stemma" style="background:linear-gradient(135deg, ${a} 0 58%, ${b} 58%);color:${b}">${esc(sigla)}</div>`;
}
const pallino = (colori) => `<span class="pallino" style="background:${(colori || ["#555"])[0]}"></span>`;
const fasciaB = (f) => `<span class="fascia ${f}">${f}</span>`;
const posB = (p) => `<span class="pos ${p}">${p}</span>`;

function testata() {
  const h = $("#testata");
  if (!stato) { h.hidden = true; $("#schede").hidden = true; return; }
  h.hidden = false;
  $("#schede").hidden = false;
  const s = $("#stemma");
  s.outerHTML = stemma(stato.club.colori, stato.club.nome).replace('class="stemma"', 'class="stemma" id="stemma"');
  $("#nome-club").textContent = stato.club.nome;
  let sotto = `Stagione ${stato.stagione} · ${NOMI_FASI[stato.fase] || stato.fase}`;
  if (stato.giornata && ["stagione", "meta_stagione"].includes(stato.fase)) sotto += ` · G${stato.giornata}/${stato.giornate}`;
  // l'obiettivo va sotto la stagione: così il nome del club ha tutta la riga (prima stava accanto alla fiducia)
  const ob = stato.obiettivo && stato.obiettivo[1] <= stato.squadre ? `Obiettivo ${stato.obiettivo[0]}°–${stato.obiettivo[1]}°` : "";
  $("#sottotitolo").innerHTML = esc(sotto) + (ob ? `<span class="obiettivo-testata">${ob}</span>` : "");
  $("#fiducia").innerHTML = `<div class="anello" style="--f:${Number(stato.fiducia) || 0}"><b>${stato.fiducia}</b></div><span>fiducia</span>`;
  document.querySelectorAll("#schede button").forEach((b) => b.classList.toggle("attiva", b.dataset.tab === scheda));
}

function disegna() {
  testata();
  const v = $("#vista");
  if (!stato) return;
  ({ ufficio: vistaUfficio, rosa: vistaRosa, mercato: vistaMercato, lega: vistaLega, notizie: vistaNotizie }[scheda])(v);
}

document.querySelectorAll("#schede button").forEach((b) => b.addEventListener("click", () => {
  scheda = b.dataset.tab;
  if (scheda === "rosa") rosaClub = null;
  window.scrollTo(0, 0);
  disegna();
}));

// ------------------------------------------------------------ foglio (schede di giocatori e tecnici)
function apriFoglio(html) {
  $("#foglio-contenuto").innerHTML = html;
  $("#foglio").hidden = false;
  document.body.classList.add("foglio-aperto");
  $(".foglio-corpo").scrollTop = 0;
}
function chiudiFoglio() { $("#foglio").hidden = true; document.body.classList.remove("foglio-aperto"); }
$("#foglio").addEventListener("click", (ev) => { if (ev.target.closest("[data-chiudi]")) chiudiFoglio(); });

// Click delegati: data-giocatore, data-tecnico, data-club, data-azione, data-partita
document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-giocatore],[data-tecnico],[data-club],[data-azione],[data-partita]");
  if (!el || el.disabled) return;
  if (el.dataset.azione) return eseguiAzione(el.dataset.azione, el);
  if (el.dataset.partita) return mostraPartita(el.dataset.partita);
  if (el.dataset.giocatore) return mostraGiocatore(el.dataset.giocatore);
  if (el.dataset.tecnico) return mostraTecnico(el.dataset.tecnico);
  if (el.dataset.club) { rosaClub = Number(el.dataset.club); scheda = "rosa"; chiudiFoglio(); window.scrollTo(0, 0); disegna(); }
});

// ------------------------------------------------------------ schermata iniziale
// ------------------------------------------------------------ carriere salvate (fino a 3) e salvataggio al sicuro
let salvataggi = [];      // [{slot, info | null}]: le carriere del menu iniziale
let slotAttivo = 1;       // la carriera aperta, dove si salva
let conservazioneChiesta = false;

// Chiede al browser di non cancellare i dati della carriera quando manca spazio (una volta per avvio)
async function chiediConservazione() {
  if (conservazioneChiesta) return;
  conservazioneChiesta = true;
  try {
    if (navigator.storage && navigator.storage.persist && !(await navigator.storage.persisted())) await navigator.storage.persist();
  } catch (e) { /* non supportato: resta il salvataggio normale */ }
}

// iPhone o iPad con l'app aperta da Safari invece che dall'icona sulla schermata Home
function iosDaSafari() {
  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  return ios && !navigator.standalone && !matchMedia("(display-mode: standalone)").matches;
}

const infoSlot = (slot) => (salvataggi.find((x) => x.slot === slot) || {}).info || null;

// Data dell'ultima copia esportata di ogni carriera (la prima versione la teneva in una sola chiave, per la carriera 1)
function leggiCopia(slot) {
  try {
    return JSON.parse(localStorage.getItem(`atl-ultima-copia-${slot}`) || (slot === 1 ? localStorage.getItem("atl-ultima-copia") : null));
  } catch (e) { return null; }
}
function dimenticaCopia(slot) {
  try {
    localStorage.removeItem(`atl-ultima-copia-${slot}`);
    if (slot === 1) localStorage.removeItem("atl-ultima-copia");
  } catch (e) { /* niente localStorage */ }
}
function testoCopia(slot = slotAttivo) {
  const c = leggiCopia(slot);
  return c ? `Ultima copia esportata il ${new Date(c.quando).toLocaleDateString("it-IT")} (${esc(c.club)}, stagione ${c.stagione}).` : "Non hai ancora esportato nessuna copia.";
}

function cartaCopia() {
  return `<div class="carta"><h3 style="margin-top:0">Copia di sicurezza</h3>
    <p class="tenue piccolo">La carriera si salva da sola sul dispositivo. Una copia esportata la protegge se i dati del telefono si cancellano o se cambi telefono: con «Importa qui» su una carriera libera riparti da lì. <span class="ultima-copia" data-slot="${slotAttivo}">${testoCopia(slotAttivo)}</span></p>
    <div class="bottoni"><button class="bottone secondario" data-azione="esporta" data-slot="${slotAttivo}">Esporta una copia</button></div></div>`;
}

const AVVISO_IOS = `<div class="carta" style="border-color:#b45309"><h3 style="margin-top:0">Aggiungi l'app alla schermata Home</h3>
  <p class="piccolo">Stai usando l'app da Safari: se non la apri per 7 giorni, l'iPhone può cancellare le carriere salvate.
  Tocca <b>Condividi</b> e poi <b>Aggiungi alla schermata Home</b>, e da lì in poi aprila dall'icona: i dati restano.
  Le carriere salvate in Safari non passano da sole all'icona: esportale qui e importale nell'app aperta dall'icona.</p></div>`;

const dataOra = (t) => new Date(t).toLocaleString("it-IT", { day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit" });

// Le tre carriere: quelle salvate con Continua, Esporta ed Elimina; quelle libere con Importa qui
function cartaCarriere() {
  const recente = Math.max(0, ...salvataggi.filter((s) => s.info).map((s) => s.info.quando || 0));
  const voci = salvataggi.map(({ slot, info }) => (info
    ? `<div class="voce carriera-salvata ${info.quando === recente ? "mia" : ""}">${stemma(info.colori || ["#1d4ed8", "#f8fafc"], info.club)}
      <div class="corpo"><div class="nome">${esc(info.club)}</div>
        <div class="dett">Carriera ${slot} · stagione ${info.stagione} · ${esc(NOMI_FASI[info.fase] || info.fase)}${info.origine === "inventati" ? " · giocatori inventati" : ""}</div>
        <div class="dett">Salvata il ${dataOra(info.quando)}${info.quando === recente ? " · l'ultima giocata" : ""}</div>
        <div class="dett ultima-copia" data-slot="${slot}">${testoCopia(slot)}</div>
        <div class="bottoni"><button class="bottone piccolo" data-azione="carica" data-slot="${slot}">Continua</button>
          <button class="bottone secondario piccolo" data-azione="esporta" data-slot="${slot}">Esporta</button>
          <button class="bottone secondario piccolo" data-azione="elimina-carriera" data-slot="${slot}">Elimina</button></div></div></div>`
    : `<div class="voce carriera-salvata"><div class="corpo"><div class="nome tenue">Carriera ${slot} · libera</div>
        <div class="bottoni"><button class="bottone secondario piccolo" data-azione="importa" data-slot="${slot}">Importa qui</button></div></div></div>`)).join("");
  return `<div class="carta"><h2>Le tue carriere</h2>
    <p class="tenue piccolo">Puoi tenere fino a ${salvataggi.length || 3} carriere, ognuna salvata da sola sul dispositivo.
      Con «Esporta» ne fai una copia in un file, che puoi importare in una carriera libera, anche su un altro dispositivo.</p>
    <div class="lista">${voci}</div><input type="file" id="file-importa" accept=".atl,application/octet-stream" hidden></div>`;
}

// Dove va la nuova carriera: la prima libera, altrimenti quella giocata meno di recente
function slotPredefinito() {
  const libero = salvataggi.find((s) => !s.info);
  if (libero) return libero.slot;
  return salvataggi.length ? salvataggi.slice().sort((a, b) => (a.info.quando || 0) - (b.info.quando || 0))[0].slot : 1;
}

function vistaIniziale(lista) {
  stato = null;
  salvataggi = Array.isArray(lista) ? lista : [];
  testata();
  const ciSono = salvataggi.some((s) => s.info);
  const predefinito = slotPredefinito();
  $("#vista").innerHTML = `
    <div class="copertina"><img src="icons/icon-192.png" alt=""><h1>All-Time League</h1>
      <p class="tenue">I calciatori di tutte le epoche in una sola lega. Tu sei il direttore sportivo.</p></div>
    ${iosDaSafari() ? AVVISO_IOS : ""}
    ${ciSono ? cartaCarriere() : ""}
    <div class="carta"><h2>Nuova carriera</h2>
      <div class="riga-form"><label>Nome del tuo club</label><input id="n-nome" maxlength="40" placeholder="Lascia vuoto per un nome a caso"></div>
      <div class="due">
        <div class="riga-form"><label>Colore principale</label><input id="n-c1" type="color" value="#1d4ed8"></div>
        <div class="riga-form"><label>Secondo colore</label><input id="n-c2" type="color" value="#f8fafc"></div>
      </div>
      <div class="riga-form"><label>Calciatori e tecnici</label><select id="n-giocatori">
          <option value="storici" selected>Storici: i calciatori veri</option>
          <option value="inventati">Inventati: tutti nuovi</option></select>
        <div class="tenue piccolo" style="margin-top:4px">Con gli inventati calciatori e tecnici hanno nomi, nazionalità e caratteristiche create dal gioco, diverse in ogni carriera;
          fasce, ruoli e livelli sono distribuiti come tra i calciatori veri.</div></div>
      <div class="due">
        <div class="riga-form"><label>Squadre</label><select id="n-squadre">${[20, 22, 24, 26, 28, 30].map((n) => `<option ${n === 24 ? "selected" : ""}>${n}</option>`).join("")}</select></div>
        <div class="riga-form"><label>Difficoltà</label><select id="n-livello">${["Facile", "Normale", "Difficile", "Esperto"].map((l) => `<option ${l === "Normale" ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      </div>
      <div class="riga-form"><label>Posizione nel draft iniziale</label><select id="n-posizione"><option value="">Sorteggio</option>${Array.from({ length: 30 }, (_, i) => `<option value="${i + 1}">${i + 1}ª scelta</option>`).join("")}</select></div>
      <div class="riga-form"><label>Tetto ingaggi</label><select id="n-tetto">${TETTI.map(([k, t]) => `<option value="${k}" ${k === "Normale" ? "selected" : ""}>${t}</option>`).join("")}</select>
        <div id="n-tetto-libero" class="tetto-libero" hidden><label for="n-tetto-valore">Cifra del tetto, in crediti (da 15 a 60)</label>
          <input id="n-tetto-valore" type="number" inputmode="decimal" min="15" max="60" step="0.5" value="25">
          <div class="tenue piccolo">Resta la stessa per tutta la carriera. Come riferimento, a inizio lega il monte ingaggi medio è circa 20,5:
            stretto ≈ 20,5, normale ≈ 21, largo ≈ 23,5. La cassa del club cresce con la cifra, senza salti: normale fino a 21, 3 volte più grande a 23,5 (come con il tetto largo), 4 volte da 31 in su.</div></div>
        <div class="tenue piccolo" style="margin-top:4px">Uguale per tutti i club, ricalcolato ogni estate sul monte ingaggi medio della lega. Senza tetto conta di più il ruolo promesso e la forza della squadra.
          Con il tetto normale circa 4 club su 10 non hanno spazio per rinnovare tutti i giocatori in scadenza dopo la prima stagione; con il largo quasi tutti.
          Con il tetto largo la cassa del club è 3 volte più grande (senza tetto 4 volte): basta per qualunque tecnico e il miglior staff.</div></div>
      <div class="riga-form"><label>Playoff a fine stagione</label><select id="n-playoff">
          <option value="0" selected>Nessuno</option><option value="4">Tra le prime 4</option><option value="8">Tra le prime 8</option></select>
        <div class="tenue piccolo" style="margin-top:4px">Dopo l'ultima giornata. Quarti e semifinali con andata e ritorno (il ritorno in casa della meglio piazzata, conta il totale dei gol), finale secca in campo neutro; in parità supplementari e rigori.
          Chi vince i playoff è il campione. La proprietà giudica sempre la posizione in campionato; vincere o arrivare in finale dà un po' di fiducia in più.</div></div>
      <div class="riga-form"><label>Ordine del draft annuale</label><select id="n-ordine">
          <option value="inverso" selected>Inverso alla classifica</option><option value="lotteria">Lotteria tra le ultime</option></select>
        <div class="tenue piccolo" style="margin-top:4px">Con l'ordine inverso la peggiore sceglie per prima. Con la lotteria le ultime si sorteggiano le prime scelte, con le probabilità che decidi tu.</div>
        <div id="n-lotteria" class="tetto-libero" hidden></div></div>
      <label class="riga-form"><input type="checkbox" id="n-esonero" checked> La proprietà può esonerarti</label>
      ${salvataggi.length ? `<div class="riga-form"><label>Dove salvarla</label><select id="n-slot">${salvataggi.map(({ slot, info }) => `<option value="${slot}" ${slot === predefinito ? "selected" : ""}>Carriera ${slot} · ${info ? `${esc(info.club)}, stagione ${info.stagione} (la sostituisce)` : "libera"}</option>`).join("")}</select></div>` : ""}
      <div class="bottoni"><button class="bottone" data-azione="nuova">Crea la lega</button></div>
    </div>
    ${ciSono ? "" : cartaCarriere()}`;
}

async function nuovaCarriera() {
  if (stato === null && $("#n-nome") === null) return;
  const slot = $("#n-slot") ? Number($("#n-slot").value) : 1;
  const args = {
    nome: $("#n-nome").value, colori: [$("#n-c1").value, $("#n-c2").value], squadre: Number($("#n-squadre").value),
    livello: $("#n-livello").value, posizione: $("#n-posizione").value ? Number($("#n-posizione").value) : null,
    esonero: $("#n-esonero").checked, tetto: $("#n-tetto").value, giocatori: $("#n-giocatori").value, slot,
    playoff: Number($("#n-playoff").value),
  };
  if ($("#n-ordine").value === "lotteria") {   // LEG130
    const pesi = pesiScritti(), scelte = Number($("#n-lot-k").value), max = massimoLotteria();
    if (pesi.length < 2 || pesi.length > max) return avviso(`Alla lotteria partecipano da 2 a ${max} squadre`);
    if (pesi.some((x) => !Number.isFinite(x) || x <= 0 || x > 100)) return avviso("Ogni probabilità della lotteria va da più di 0 a 100");
    if (!Number.isInteger(scelte) || scelte < 1 || scelte > pesi.length) return avviso(`Le scelte sorteggiate vanno da 1 a ${pesi.length}`);
    args.lotteria = { pesi, scelte };
  }
  if (args.tetto === "Personalizzato") {
    const valore = Number(String($("#n-tetto-valore").value).replace(",", "."));
    if (!$("#n-tetto-valore").value || !Number.isFinite(valore) || valore < 15 || valore > 60) return avviso("Il tetto ingaggi va da 15 a 60 crediti");
    args.tetto_valore = valore;
  }
  if (args.posizione && args.posizione > args.squadre) return avviso(`Con ${args.squadre} squadre la posizione va da 1 a ${args.squadre}`);
  if (!confermaSostituzione("Creare una nuova carriera?", slot)) return;
  scheda = "ufficio";
  const prima = slotAttivo;
  slotAttivo = slot;
  const messaggio = args.giocatori === "inventati" ? "Creo calciatori e tecnici inventati, poi la lega…"
    : "Creo la lega: estraggo calciatori, tecnici e direttori…";
  if (await azione("nuova", args, messaggio)) dimenticaCopia(slot);
  else slotAttivo = prima;
}

// Una carriera nuova o importata prende il posto di quella salvata in quello slot: si chiede prima
function confermaSostituzione(domanda, slot) {
  const s = infoSlot(slot);
  if (!s) return true;
  return confirm(`${domanda}\n\nLa carriera ${slot} (${s.club}, stagione ${s.stagione}) verrà sostituita e non si potrà più recuperare. `
    + "Se vuoi tenerla, annulla e tocca prima «Esporta», oppure scegli una carriera libera.");
}

async function caricaCarriera(slot) {
  scheda = "ufficio";
  const prima = slotAttivo;
  slotAttivo = slot;
  if (!(await azione("carica", { slot }, "Carico la carriera…"))) slotAttivo = prima;
}

async function eliminaCarriera(slot) {
  const s = infoSlot(slot);
  if (!s || !confirm(`Eliminare la carriera ${slot} (${s.club}, stagione ${s.stagione})?\n\nNon si potrà più recuperare. Se vuoi tenerla, annulla e tocca prima «Esporta».`)) return;
  try {
    const lista = await chiama("cancella", { slot }, "Elimino la carriera…");
    dimenticaCopia(slot);
    vistaIniziale(lista);
  } catch (e) { avviso(e.message); }
}

const perNomeFile = (t) => String(t || "carriera").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").toLowerCase();

async function esporta(slot = slotAttivo) {
  try {
    const dati = await chiama("esporta", { slot });
    const chi = stato && slot === slotAttivo ? { club: stato.club.nome, stagione: stato.stagione } : infoSlot(slot);
    const url = URL.createObjectURL(new Blob([dati], { type: "application/octet-stream" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `all-time-league-${perNomeFile(chi && chi.club)}-${new Date().toISOString().slice(0, 10)}.atl` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    try {
      localStorage.setItem(`atl-ultima-copia-${slot}`, JSON.stringify({ quando: Date.now(), club: chi ? chi.club : "", stagione: chi ? chi.stagione : "" }));
      if (slot === 1) localStorage.removeItem("atl-ultima-copia");
      document.querySelectorAll(`.ultima-copia[data-slot="${slot}"]`).forEach((el) => (el.innerHTML = testoCopia(slot)));
    } catch (e) { /* senza localStorage non si ricorda la data */ }
  } catch (e) { avviso(e.message); }
}

function importa(slot) {
  const input = $("#file-importa");
  input.onchange = async () => {
    const file = input.files[0];
    input.value = "";
    if (!file || !confermaSostituzione(`Importare la carriera dal file «${file.name}»?`, slot)) return;
    const dati = new Uint8Array(await file.arrayBuffer());
    scheda = "ufficio";
    const prima = slotAttivo;
    slotAttivo = slot;
    if (await azione("importa", { dati, slot }, "Importo la carriera…")) dimenticaCopia(slot);
    else slotAttivo = prima;
  };
  input.click();
}

// ------------------------------------------------------------ ufficio: una vista per fase
function vistaUfficio(v) {
  const f = stato.fase;
  const viste = {
    tecnico_iniziale: ufficioTecnicoIniziale, staff_iniziale: ufficioStaffIniziale, draft_iniziale: ufficioDraft, draft: ufficioDraft,
    pre_stagione: ufficioPreStagione, stagione: ufficioStagione, meta_stagione: ufficioMeta,
    playoff: ufficioPlayoff, fine_stagione: ufficioFineStagione, esonerato: ufficioEsonerato, fine_carriera: ufficioFineCarriera,
    tecnico: ufficioTecnico, rinnovi: ufficioRinnovi, scambi: ufficioScambi, svincolati: ufficioSvincolati,
    completamento: ufficioCompletamento,
  };
  v.innerHTML = (viste[f] || (() => `<p>Fase ${esc(f)}</p>`))();
  if (["draft_iniziale", "draft", "svincolati", "completamento"].includes(f)) caricaElenco();
  if (["draft_iniziale", "draft"].includes(f) && !stato.draft.avviato) caricaTabellone().catch((e) => avviso(e.message));
  if (f === "stagione") ultimaGiornata().catch((e) => avviso(e.message));
  if (f === "scambi" || (f === "meta_stagione" && stato.scambi)) caricaScambio().catch((e) => avviso(e.message));
}

// ------------------------------------------------------------ cassa e contratti (LEG110-LEG115)
let durata = 2;   // stagioni dei contratti di tecnici e staff scelte dall'utente
const stagioni = (n) => `${n} stagion${n === 1 ? "e" : "i"}`;
const stipendioDi = (x) => (x.contratto ? `${num(x.contratto[0])} cr × ${x.contratto[1]}` : `${num(x.prezzo)} cr a stagione`);

function sceltaDurata() {
  return `<div class="riga-form"><label>Durata dei contratti che firmi (lo stipendio si paga a ogni inizio stagione)</label>
    <div class="bottoni">${[1, 2, 3].map((n) => `<button class="bottone piccolo ${durata === n ? "" : "secondario"}" data-azione="durata" data-anni="${n}">${stagioni(n)}</button>`).join("")}</div></div>`;
}

function cartaCassa() {
  const c = stato.cassa;
  if (!c) return "";
  const rinnovo = stato.fase === "tecnico";
  return `<div class="carta"><h3 style="margin-top:0">Cassa del club</h3>
    <div class="cifre"><div class="cifra"><b>${num(c.cassa, 1)}</b><span>in cassa</span></div>
      <div class="cifra"><b>${num(c.disponibile, 1)}</b><span>da spendere</span></div>
      ${c.impegni ? `<div class="cifra"><b>${num(c.impegni, 1)}</b><span>stipendi da pagare</span></div>` : ""}</div>
    <p class="tenue piccolo">Ogni estate entrano ${num(c.entrata, 1)} crediti, uguali per tutti i club; la cassa arriva al massimo a ${num(c.massimo, 0)} e il resto si perde.
      ${c.volte > 1 ? `Con ${stato.tipo_tetto === "Nessuno" ? "nessun tetto ingaggi" : stato.tipo_tetto === "Personalizzato" ? `il tetto ingaggi a ${String(stato.tetto_fisso).replace(".", ",")}` : "il tetto ingaggi largo"} la cassa è ${String(Math.round(c.volte * 10) / 10).replace(".", ",")} volte più grande${c.volte >= 3 ? ": basta per qualunque tecnico e il miglior staff, e" : ";"} i prezzi dei giocatori in crediti crescono allo stesso modo.` : ""}
      Paga gli stipendi di tecnico e staff, a inizio stagione, e i cartellini negli scambi. Non paga i giocatori, che restano nel tetto ingaggi.
      Chi esce prima della scadenza costa metà degli stipendi che restano.</p>
    ${c.contratti.length ? `<div class="lista">${c.contratti.map(([ruolo, nome, st, anni, chi, oggi]) => `<div class="voce"><div class="corpo"><div class="nome">${esc(nome)}</div>
      <div class="dett">${esc(ruolo)} · ${anni > 0 ? `${num(st)} crediti a stagione · ${stagioni(anni)}` : `<span class="t-rossa">contratto scaduto</span> · rinnovo a ${num(oggi)} crediti a stagione`}</div>
      ${rinnovo && anni <= 0 ? `<div class="bottoni">${[1, 2, 3].map((n) => `<button class="bottone piccolo secondario" data-azione="rinnova-contratto" data-chi="${chi}" data-anni="${n}">Rinnova per ${stagioni(n)}</button>`).join("")}</div>` : ""}</div></div>`).join("")}</div>` : ""}
    ${c.movimenti.length ? `<div class="piccolo" style="margin-top:8px"><div class="tenue">Movimenti da inizio estate</div>${c.movimenti.map(([v, i]) => `<div>${esc(v)}: <b class="${i < 0 ? "t-rossa" : "t-verde"}">${i > 0 ? "+" : ""}${num(i)}</b></div>`).join("")}</div>` : ""}
  </div>`;
}

function voceTecnico(t, extra = "") {
  return `<button class="voce" data-tecnico="${esc(t.id)}">
    <div class="corpo"><div class="nome">${esc(t.nome)} ${fasciaB(t.fascia)}${t.ex ? '<span class="etichetta">ex calciatore</span>' : ""}</div>
      <div class="dett">${t.eta} anni · ${esc(t.naz || "—")} · ${esc(t.modulo)} · flessibilità ${t.competenze.find((c) => c[0].startsWith("Flessibilità"))[1]} · giovani ${t.giovani} · ${stipendioDi(t)}${extra}</div></div>
    <div class="valore">${num(t.indice, 1)}<small>indice</small></div></button>`;
}

function elencoTecnici(tecnici) {
  window._tecnici = Object.fromEntries(tecnici.map((t) => [t.id, t]));
  return `<div class="lista">${tecnici.map((t) => voceTecnico(t)).join("")}</div>`;
}

function ufficioTecnicoIniziale() {
  const n = stato.squadre;
  return `<div class="carta evidenza"><h2>Il sorteggio</h2>
      <p>Sceglierai per <b>${stato.posizione_draft}°</b> nel primo giro del draft iniziale (25 giri a serpentina).</p>
      <p class="tenue piccolo">I tecnici si scelgono prima, in ordine inverso: tu scegli per ${n - stato.posizione_draft + 1}°.
      Il tecnico decide formazione, modulo, compiti e cambi: è la tua scelta tecnica più importante.
      Lo paghi dalla cassa del club, come lo staff che sceglierai dopo: un tecnico caro lascia meno per lo staff e per gli acquisti.</p></div>
    ${cartaCassa()}${sceltaDurata()}
    <h3>Tecnici liberi (${stato.tecnici.length})</h3>${elencoTecnici(stato.tecnici)}`;
}

// ------------------------------------------------------------ staff (LEG84-LEG86, LEG96-LEG99)
const RUOLI_STAFF = [["medico", "Medici liberi", "il medico", "Nessun medico"],
  ["preparatore", "Preparatori atletici liberi", "il preparatore", "Nessun preparatore atletico"],
  ["osservatore", "Capi osservatori liberi", "il capo osservatore", "Nessun capo osservatore"],
  ["analista", "Analisti liberi", "l'analista", "Nessun analista"]];
const staffMancante = (st) => RUOLI_STAFF.find(([r]) => r in st && !st[r]);

function voceStaff(p, scegli) {
  const valori = p.valori.map(([n, v]) => `${esc(n.toLowerCase())} ${v}`).join(" · ")
    + (p.specialita ? ` · specialità ${esc(p.specialita)}` : "");
  const dentro = `<div class="corpo"><div class="nome">${esc(p.nome)}</div>
      <div class="dett">${esc(p.ruolo_nome)} · ${p.eta} anni · ${valori} · ${stipendioDi(p)}</div></div>
    <div class="valore">${p.indice}<small>indice</small></div>`;
  return scegli ? `<button class="voce" data-azione="scegli-staff" data-id="${esc(p.id)}">${dentro}</button>`
    : `<div class="voce">${dentro}</div>`;
}

function cartaStaff(st, titolo = "Staff") {
  if (!st) return "";
  const manca = (testo) => `<div class="voce"><div class="corpo"><div class="nome">${testo}</div>
      <div class="dett">Scegline uno tra i liberi</div></div></div>`;
  return `<h3>${titolo}</h3><div class="lista">${RUOLI_STAFF.filter(([r]) => r in st).map(([r, , , nessuno]) => (st[r] ? voceStaff(st[r]) : manca(nessuno))).join("")}</div>
    ${st.preparazione != null ? `<p class="tenue piccolo">Preparazione fisica della squadra <b>${st.preparazione}</b>: tecnico ${st.prep_tecnico}${st.preparatore ? `, preparatore ${st.preparatore.valori[0][1]}` : ""}; il migliore dei due conta per il 70%.</p>` : ""}`;
}

function elenchiStaff(liberi) {
  return RUOLI_STAFF.filter(([r]) => liberi[r]).map(([r, titolo]) => `<h3>${titolo} (${liberi[r].length})</h3>
    <div class="lista">${liberi[r].map((p) => voceStaff(p, true)).join("")}</div>`).join("");
}

// Rapporto dell'analista (LEG99): giocatori degli altri club che rendono più di quanto li stimi
function cartaRapporto() {
  const r = stato.rapporto;
  if (!r || !r.giocatori.length) return "";
  return `<h3>Rapporto dell'analista · ${esc(r.quando)}, stagione ${r.stagione}</h3>
    <p class="tenue piccolo">${esc(r.analista)} segnala chi ha un voto medio più alto di quanto ti aspetti dalla tua stima. Può essere un giocatore che sottovaluti
      o solo una buona stagione: per saperlo, mandagli un osservatore.</p>
    <div class="lista">${r.giocatori.map((g) => voceGiocatore(g, `${g.min}–${g.max}<small>voto ${num(g.voto)}<br>${esc(g.club_nome)}</small>`)).join("")}</div>`;
}

function ufficioStaffIniziale() {
  const st = stato.staff;
  return `<div class="carta evidenza"><h2>Lo staff</h2>
      <p>Scegli medico, preparatore atletico, capo osservatore e analista, nello stesso ordine dei tecnici.</p>
      <p class="tenue piccolo">Il medico accorcia gli infortuni (riabilitazione), ne prevede meglio la durata e riduce le ricadute (diagnosi).
      Il preparatore, insieme al tecnico, fa recuperare la condizione e previene gli infortuni senza contatto.
      Il capo osservatore decide quanto rende ogni incarico (valutazione attuale), quanto conosci il futuro dei giovani (valutazione dello sviluppo)
      e rende di più nel reparto di specialità. L'analista fa conoscere meglio chi gioca nella lega e segnala chi rende più di quanto lo stimi.
      Ognuno ha uno stipendio pagato dalla cassa: scegli la durata del contratto. In estate puoi cambiarli.</p>
      <div class="bottoni"><button class="bottone" data-azione="conferma-staff" ${staffMancante(st) ? "disabled" : ""}>Conferma lo staff</button>
        <button class="bottone secondario" data-azione="staff-migliori">Scegli i migliori</button></div></div>
    ${cartaStaff(st, "La tua scelta")}${cartaCassa()}${sceltaDurata()}${elenchiStaff(stato.staff_liberi)}`;
}

// ------------------------------------------------------------ allenamento (LEG87-LEG90)
const DESCRIZIONE_PIANI = {
  crescita: "più crescita per chi non ha ancora raggiunto il picco",
  mantenimento: "meno declino dai 30 anni",
  posizione: "in una stagione la posizione diventa secondaria",
};
function vocePiano(p) {
  const dett = p.tipo === "posizione" ? `${esc(p.tipo_nome)}: ${esc(p.verso)} · imparata al ${p.fatto}%` : esc(p.tipo_nome);
  return `<div class="voce">${posB(p.pos)}<div class="corpo"><div class="nome">${esc(p.nome)}</div>
      <div class="dett">${p.eta} anni · ${dett}</div></div>
    <button class="bottone secondario piccolo" data-azione="togli-piano" data-id="${esc(p.id)}">Togli</button></div>`;
}

// Intensità degli allenamenti (LEG107): stessi valori di motore_partita.INTENSITA
const INTENSITA = [
  ["leggera", "Leggera", "Si impara meno insieme e dai piani (−10%), più recupero (condizione circa 2 punti più alta prima delle partite), infortuni in allenamento 0,85 volte"],
  ["normale", "Normale", "L'equilibrio di partenza"],
  ["intensa", "Intensa", "Intesa, familiarità e adattamento crescono più in fretta, piani +10%, meno recupero (condizione circa 2 punti più bassa), infortuni in allenamento 1,2 volte"]];

function sceltaIntensita(a) {
  const ora = a.intensita || "normale";
  const desc = INTENSITA.find(([k]) => k === ora);
  return `<h3>Intensità</h3>
    <div class="filtri">${INTENSITA.map(([k, n]) => `<button class="chip ${k === ora ? "attiva" : ""}" data-azione="intensita"
      data-intensita="${k}" ${a.intensita_si_cambia ? "" : "disabled"}>${n}</button>`).join("")}</div>
    <p class="tenue piccolo">${esc(desc ? desc[2] : "")}. ${a.intensita_si_cambia ? "Si sceglie ora, in pre-stagione e a metà stagione."
      : "Si cambia in pre-stagione e a metà stagione."} Nelle settimane con la coppa lo staff alleggerisce da solo.</p>`;
}

function cartaAllenamento() {
  const a = stato.allenamento;
  if (!a) return "";
  const t = a.tecnico;
  const pieno = a.piani.length >= a.posti;
  return `<div class="carta"><h2>Allenamento</h2>${sceltaIntensita(a)}<h3>Piani individuali</h3>
      <p class="tenue piccolo">Fino a ${a.posti} giocatori con un piano individuale: crescita (${DESCRIZIONE_PIANI.crescita}),
      mantenimento (${DESCRIZIONE_PIANI.mantenimento}) o nuova posizione (${DESCRIZIONE_PIANI.posizione}).
      Contano le settimane nel club senza infortuni.</p>
      ${t ? `<p class="tenue piccolo">Il tuo tecnico: insegnamento tecnico <b>${t.ins_tecnico}</b> (effetto dei piani ×${num(t.fattore)}),
        sviluppo dei giovani <b>${t.sviluppo}</b> (crescita di tutti i giovani), preparazione con il preparatore <b>${t.preparazione}</b> (declino).</p>` : ""}
      <div class="lista">${a.piani.length ? a.piani.map(vocePiano).join("") : '<p class="tenue piccolo">Nessun piano.</p>'}</div>
      <div class="bottoni"><button class="bottone" data-azione="nuovo-piano" ${pieno ? "disabled" : ""}>${pieno ? "Posti pieni" : "Aggiungi un piano"}</button>
        <button class="bottone secondario" data-azione="piani-automatici">Scegli per me</button></div></div>`;
}

function bottoniPiano(c) {
  const b = (tipo, testo, pos = "") => `<button class="bottone secondario piccolo" data-azione="assegna-piano" data-id="${esc(c.id)}"
      data-tipo="${tipo}" data-pos="${pos}">${testo}</button>`;
  return [c.tipi.includes("crescita") ? b("crescita", "Crescita") : "",
    c.tipi.includes("mantenimento") ? b("mantenimento", "Mantenimento") : "",
    ...(c.tipi.includes("posizione") ? c.posizioni.map(([p, ora, dopo]) => b("posizione", `${p} ${ora} → ${dopo}`, p)) : [])].join("");
}

function sceltaPiano(solo = null) {
  const a = stato.allenamento;
  const lista = a.candidati.filter((c) => !solo || c.id === solo);
  apriFoglio(`<h2>Piano di allenamento</h2>
    <p class="tenue piccolo">Crescita: ${DESCRIZIONE_PIANI.crescita}. Mantenimento: ${DESCRIZIONE_PIANI.mantenimento}.
    Nuova posizione: ${DESCRIZIONE_PIANI.posizione}; i numeri sono il valore in quella posizione rispetto alla sua, ora e dopo.</p>
    ${lista.map((c) => `<div class="carta"><div class="nome">${posB(c.pos)} <b>${esc(c.nome)}</b> · ${c.eta} anni</div>
      <div class="bottoni">${bottoniPiano(c)}</div></div>`).join("") || '<p class="tenue">Nessun giocatore può ricevere un piano.</p>'}`);
}

function contaRuoli(ruoli, minimi, obiettivo) {
  return `<div class="cifre">${Object.entries(ruoli).map(([r, c]) => `<div class="cifra"><b>${c}</b>
    <span>${RUOLI_BREVI[r]} · min ${minimi[r]}${obiettivo ? ` · ideale ${obiettivo[r]}` : ""}</span></div>`).join("")}</div>`;
}

function filtriElenco(ammessi = null) {
  return `<div class="filtri">${["", ...POSIZIONI].map((p) => `<button class="chip ${filtro.pos === p ? "attiva" : ""}"
      data-azione="filtro-pos" data-pos="${p}" ${ammessi && p && !ammessi.includes(RUOLO_POS[p]) ? "disabled" : ""}>${p || "Tutti"}</button>`).join("")}</div>
    <div class="cerca"><input id="cerca" placeholder="Cerca per nome" value="${esc(filtro.testo)}">
      <select id="ordine"><option value="stima" ${filtro.ordine === "stima" ? "selected" : ""}>Stima</option>
      <option value="pubblico" ${filtro.ordine === "pubblico" ? "selected" : ""}>Notorietà</option>
      <option value="eta" ${filtro.ordine === "eta" ? "selected" : ""}>Età</option></select></div>
    <div id="elenco" class="lista"><div class="vuoto">Carico…</div></div>`;
}

// Intesa con il tecnico (MOT023): punti di valore in ogni partita, da -4 a +0,5; stessi gradini di gioco.py
const giudizioIntesa = (x) => (x >= 0.25 ? "ottima" : x >= -0.5 ? "buona" : x >= -1.5 ? "discreta" : "scarsa");
const segno = (x, d = 1) => (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), d);
const intesaB = (x) => `<span class="intesa ${giudizioIntesa(x)}" title="intesa ${giudizioIntesa(x)}"></span>`;
// Intesa tra compagni (LEG68-LEG70): da 0 a 100, neutra a 50
const giudizioCompagni = (x) => (x >= 70 ? "affiatati" : x >= 50 ? "buona" : x >= 35 ? "in crescita" : "appena formati");

function voceGiocatore(g, destra = null) {
  const inf = (g.inf ? `<span class="etichetta rossa">${esc(g.inf[0])}</span>` : "")
    + (g.squal ? `<span class="etichetta rossa">squalificato</span>` : g.diff ? `<span class="etichetta gialla">diffidato</span>` : "");
  const extra = [g.titolare ? '<span class="etichetta verde">titolare</span>' : "", g.ex ? '<span class="etichetta gialla">tuo ex</span>' : "",
    g.offerta ? `<span class="etichetta verde">offerta ${num(g.offerta)}</span>` : "",
    g.piano ? `<span class="etichetta">${esc(g.piano)}</span>` : ""].join("");
  return `<button class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
    <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}</div>
      <div class="dett">${g.intesa != null ? `${intesaB(g.intesa)} ` : ""}${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${esc(g.naz || "—")} · conoscenza ${g.con}</div>
      ${inf || extra ? `<div class="etichette-voce">${inf}${extra}</div>` : ""}</div>
    <div class="valore">${destra ?? `${g.min}–${g.max}<small>stima</small>`}</div></button>`;
}

let richiestaElenco = 0;
async function caricaElenco() {
  const el = $("#elenco");
  if (!el) return;
  const mia = ++richiestaElenco;
  const args = { pos: filtro.pos || null, testo: filtro.testo, ordine: filtro.ordine };
  try {
    const r = await chiama("elenco", args);
    if (mia !== richiestaElenco || !$("#elenco")) return;
    const f = stato.fase;
    $("#elenco").innerHTML = r.giocatori.length ? aPezzi(r.giocatori.map((g) => voceGiocatore(g,
      f === "svincolati" ? `${g.min}–${g.max}<small>chiede ~${num(g.richiesta)}</small>` : null)))
      + (r.totale > r.giocatori.length ? `<p class="tenue piccolo centro">Primi ${r.giocatori.length} di ${r.totale}: usa i filtri.</p>` : "")
      : `<div class="vuoto">Nessun giocatore</div>`;
  } catch (e) { avviso(e.message); }
  const cerca = $("#cerca");
  if (cerca && !cerca._ok) {
    cerca._ok = true;
    let t;
    cerca.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => { filtro.testo = cerca.value; caricaElenco(); }, 250); });
    $("#ordine").addEventListener("change", (e) => { filtro.ordine = e.target.value; caricaElenco(); });
  }
}

function ufficioDraft() {
  const d = stato.draft;
  const annuale = d.tipo === "annuale";
  const titolo = annuale ? "Draft annuale" : "Draft iniziale";
  const ultime = `<h3>Ultime scelte</h3><div class="carta">${d.ultime.map(([k, club, nome, pos]) => `<div class="piccolo">${k}. ${esc(club)} — ${nome ? `${esc(nome)} <span class="tenue">${pos}</span>` : "passa"}</div>`).join("") || '<span class="tenue">Nessuna</span>'}
      <div class="bottoni"><button class="bottone secondario piccolo" data-azione="tabellone">Tabellone di tutte le scelte</button></div></div>`;
  const mie = d.mie.length ? `Le tue prossime scelte: n. ${d.mie.join(", ")}.` : "Non hai altre scelte.";
  if (!d.avviato) {
    const coperta = annuale && d.lotteria && !lotteriaVista(d.lotteria);   // LEG130: prima l'estrazione
    return `<div class="carta evidenza"><h2>${titolo}: l'ordine delle scelte</h2>
        <p>${d.totale} scelte in ${Math.ceil(d.totale / stato.club_tutti.length)} giri. ${coperta ? "L'ordine lo decide la lotteria qui sotto." : mie}</p>
        ${contaRuoli(d.ruoli, d.minimi, d.obiettivo)}
        <p class="tenue piccolo">${annuale ? "Le scelte segnate con «da» sono passate di mano con uno scambio. " : ""}Quando cominci, il draft va avanti una scelta alla volta e si ferma sempre al tuo turno.</p>
        <div class="bottoni"><button class="bottone" data-azione="avvia-draft">Inizia il draft</button>
          <button class="bottone secondario" data-azione="completa-draft">Completa il draft</button></div></div>
      ${annuale && d.lotteria ? cartaLotteria(d.lotteria, !coperta) : ""}
      ${coperta ? "" : `<div id="tabellone"><div class="vuoto">Carico l'ordine…</div></div>`}`;
  }
  if (!d.tocca) {
    return `<div class="carta evidenza"><h2>${titolo}: sceglie ${esc(d.turno_di)}</h2>
        <p>Scelta <b>${d.scelta}</b> di ${d.totale} · giro ${d.giro}. ${mie}</p>
        <div class="bottoni">${draftInCorso ? `<button class="bottone" data-azione="pausa-draft">Pausa</button>`
          : `<button class="bottone" data-azione="avanza-draft" data-modo="una">Prossima scelta</button>
          <button class="bottone secondario" data-azione="avanza-draft" data-modo="fino_a_me">${d.mie.length ? "Fino alla mia scelta" : "Fino alla fine"}</button>
          <button class="bottone secondario" data-azione="avanza-calma">Avanza tutto con calma</button>
          <button class="bottone secondario" data-azione="completa-draft">Completa il draft</button>`}</div></div>
      ${ultime}`;
  }
  return `<div class="carta evidenza"><h2>${titolo}: tocca a te</h2>
      <p>Scelta <b>${d.scelta}</b> di ${d.totale} · giro ${d.giro}${d.posti != null ? ` · ti mancano ${d.posti} giocatori` : ""}</p>
      ${contaRuoli(d.ruoli, d.minimi, d.obiettivo)}
      <p class="tenue piccolo">Ruoli che puoi scegliere ora: ${d.ammessi.map((r) => RUOLI_BREVI[r]).join(", ")}.
      Osservatori: ${stato.incarichi} incarichi (ogni incarico restringe la stima di un giocatore)${stato.staff && stato.staff.osservatore ? `; il tuo capo osservatore rende di più in ${esc(stato.staff.osservatore.specialita)}` : ""}.</p>
      <div class="bottoni"><button class="bottone secondario" data-azione="scelta-auto">Scegli per me</button>
        <button class="bottone secondario" data-azione="completa-draft">Completa il draft</button></div></div>
    ${filtriElenco(d.ammessi)}
    ${ultime}`;
}

// Tabellone del draft: ordine per giri, scelte fatte, le tue in evidenza (LEG122-LEG123)
let draftInCorso = false;   // «Avanza tutto con calma» in corso
let clubTabellone = "";
function htmlTabellone(tb, club = "") {
  const n = tb.squadre;
  const righe = tb.scelte.filter((r) => club === "" || r.club === Number(club));
  const giri = new Map();
  for (const r of righe) {
    const g = Math.floor((r.k - 1) / n) + 1;
    if (!giri.has(g)) giri.set(g, []);
    giri.get(g).push(r);
  }
  const voce = (r) => `<div class="piccolo ${r.club === tb.utente ? "t-verde" : ""} ${r.k === tb.indice + 1 && tb.avviato && !r.fatta ? "evidenza-riga" : ""}" ${r.id ? `data-giocatore="${esc(r.id)}"` : ""}>
      <b>${r.k}.</b> ${esc(tb.club[r.club])}${r.origine != null ? ` <span class="tenue">(da ${esc(tb.club[r.origine])})</span>` : ""}
      ${r.fatta ? (r.nome ? ` — ${esc(r.nome)} <span class="tenue">${r.pos} · ${r.eta} anni</span>` : " — passa") : ""}</div>`;
  return `<div class="riga-form"><label>Club</label><select id="tb-club"><option value="">Tutti i club</option>
      ${tb.club.map((nome, i) => `<option value="${i}" ${String(club) === String(i) ? "selected" : ""}>${esc(nome)}${i === tb.utente ? " (tu)" : ""}</option>`).join("")}</select></div>
    ${club !== "" ? `<div class="carta">${[...giri.entries()].map(([g, rr]) => `<div class="tenue piccolo">Giro ${g}</div>${rr.map(voce).join("")}`).join("")}</div>`
      : [...giri.entries()].map(([g, rr]) => `<h3>Giro ${g}</h3><div class="carta">${rr.map(voce).join("")}</div>`).join("") || '<div class="vuoto">Nessuna scelta</div>'}`;
}
function legaTabellone(box, tb) {
  box.innerHTML = htmlTabellone(tb, clubTabellone);
  $("#tb-club", box).addEventListener("change", (e) => { clubTabellone = e.target.value; legaTabellone(box, tb); });
}
async function caricaTabellone() {
  const box = $("#tabellone");
  if (!box) return;
  const tb = await chiama("tabellone_draft");
  if ($("#tabellone") === box && tb) legaTabellone(box, tb);
}
async function apriTabellone() {
  const tb = await chiama("tabellone_draft");
  if (!tb) return avviso("Nessun draft da mostrare");
  apriFoglio(`<h2>Tabellone del draft ${tb.tipo === "iniziale" ? "iniziale" : `della stagione ${tb.stagione}`}</h2><div id="tabellone-foglio"></div>`);
  legaTabellone($("#tabellone-foglio"), tb);
}
const pausa = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function avanzaConCalma() {
  draftInCorso = true;
  if (scheda === "ufficio") disegna();
  try {
    while (draftInCorso && stato && ["draft", "draft_iniziale"].includes(stato.fase) && !stato.draft.tocca) {
      const s = await chiama("avanza_draft", { modo: "una" });
      if (s && s.fase) stato = s;
      if (scheda === "ufficio") disegna();
      await pausa(900);
    }
  } catch (e) { avviso(e.message); }
  draftInCorso = false;
  if (scheda === "ufficio") disegna();
}

function ufficioPreStagione() {
  const t = stato.tecnico;
  const dims = stato.dimensioni;
  return `<div class="carta evidenza"><h2>Stagione ${stato.stagione}</h2>
      <p>La proprietà chiede di arrivare tra il <b>${stato.obiettivo[0]}°</b> e il <b>${stato.obiettivo[1]}°</b> posto.</p>
      <p class="tenue piccolo">Fiducia ${stato.fiducia}/100: si aggiorna a fine stagione secondo la posizione rispetto all'obiettivo. A zero sei esonerato.</p></div>
    <div class="carta"><h2>Mandato al tecnico</h2>
      ${t ? voceTecnico(t) : ""}
      <p class="tenue piccolo">Fino a tre richieste. Il tecnico le accetta secondo la sua flessibilità (tolleranza ${stato.tolleranza}):
      un tecnico identitario rifiuta, uno flessibile si adatta ma rende un po' meno lontano dalle sue idee.</p>
      <div class="riga-form"><label>Modulo</label><select id="m-modulo"><option value="">Nessuna richiesta (${esc(t ? t.modulo : "")})</option>
        ${stato.moduli.map((m) => `<option>${esc(m)}</option>`).join("")}</select></div>
      <div class="riga-form"><label>Dimensione di gioco</label><select id="m-dim"><option value="">Nessuna richiesta</option>
        ${dims.map(([k, nome]) => `<option value="${k}">${esc(nome)}</option>`).join("")}</select></div>
      <div class="riga-form" id="m-verso-box" hidden><label>Verso</label><select id="m-verso"></select></div>
      <label class="riga-form"><input type="checkbox" id="m-giovani"> Più minuti ai giovani (fino a 22 anni: ne hai ${stato.giovani_rosa})</label>
      <div class="bottoni"><button class="bottone" data-azione="mandato">Dai il mandato e inizia</button></div></div>
    ${cartaAllenamento()}
    ${cartaStaff(stato.staff)}${cartaCassa()}`;
}

function aggiornaVerso() {
  const k = $("#m-dim")?.value;
  const box = $("#m-verso-box");
  if (!box) return;
  box.hidden = !k;
  if (!k) return;
  const [, , basso, alto] = stato.dimensioni.find((d) => d[0] === k);
  $("#m-verso").innerHTML = `<option value="1">Più ${esc(alto)}</option><option value="-1">Più ${esc(basso)}</option>`;
}
document.addEventListener("change", (ev) => {
  if (ev.target.id === "m-dim") aggiornaVerso();
  if (ev.target.id === "n-tetto") $("#n-tetto-libero").hidden = ev.target.value !== "Personalizzato";   // la cifra scelta a mano
  if (["n-ordine", "n-squadre", "n-playoff"].includes(ev.target.id)) disegnaLotteria();
  if (ev.target.id === "n-lot-n") disegnaLotteria(Number(ev.target.value) || 2);
  if (ev.target.id === "n-lot-k") ev.target.value = Math.max(1, Math.min(pesiScritti().length, Math.round(Number(ev.target.value) || 1)));
});
// Nuova carriera: lotteria del draft con le probabilità scelte (LEG130)
const PESI_LOTTERIA = [25, 21, 18, 15, 12, 9];
function pesiPredefiniti(n) {
  if (n === 6) return PESI_LOTTERIA.slice();
  const tot = (n * (n + 1)) / 2;
  return Array.from({ length: n }, (_, k) => Math.max(1, Math.round((100 * (n - k)) / tot)));
}
const dalFondo = (k) => (k === 0 ? "Ultima" : k === 1 ? "Penultima" : `${k + 1}ª dal fondo`);
const massimoLotteria = () => Number($("#n-squadre").value) - Number($("#n-playoff").value);
const pesiScritti = () => [...document.querySelectorAll(".lot-peso")].map((x) => Number(String(x.value).replace(",", ".")));
function disegnaLotteria(n = null) {
  const box = $("#n-lotteria");
  if (!box) return;
  box.hidden = $("#n-ordine").value !== "lotteria";
  if (box.hidden) return;
  const max = massimoLotteria();
  const prima = [...box.querySelectorAll(".lot-peso")].map((x) => x.value);
  n = Math.max(2, Math.min(max, n ?? (prima.length || 6)));
  const pesi = prima.length === n ? prima : pesiPredefiniti(n);
  const k = Math.max(1, Math.min(n, Number(($("#n-lot-k") || {}).value) || 4));
  box.innerHTML = `<div class="due"><div><label for="n-lot-n">Squadre in lotteria</label><input id="n-lot-n" type="number" inputmode="numeric" min="2" max="${max}" value="${n}"></div>
      <div><label for="n-lot-k">Scelte sorteggiate</label><input id="n-lot-k" type="number" inputmode="numeric" min="1" max="${n}" value="${k}"></div></div>
    <label>Probabilità della prima scelta, in %</label>
    <div class="pesi-lotteria">${pesi.map((p, i) => `<div><span class="tenue piccolo">${dalFondo(i)}</span><input class="lot-peso" type="number" inputmode="decimal" min="0.1" max="100" step="0.1" value="${esc(p)}"></div>`).join("")}</div>
    <div id="n-lot-quote" class="tenue piccolo"></div>
    <div class="tenue piccolo" style="margin-top:4px">Le prime scelte si estraggono una alla volta: chi esce lascia l'urna e le altre si dividono le sue probabilità.
      Dopo le scelte sorteggiate si continua in ordine inverso alla classifica.${Number($("#n-playoff").value) ? " Con i playoff partecipano solo squadre rimaste fuori." : ""}</div>`;
  quoteLotteria();
}
function quoteLotteria() {
  const out = $("#n-lot-quote");
  if (!out) return;
  const v = pesiScritti();
  if (v.some((x) => !Number.isFinite(x) || x <= 0 || x > 100)) { out.textContent = "Ogni probabilità va da più di 0 a 100."; return; }
  const tot = v.reduce((a, b) => a + b, 0);
  out.textContent = Math.abs(tot - 100) < 0.05 ? "In tutto fa 100%." : `In tutto fa ${num(tot, 1)}%: il gioco le riporta a 100, cioè ${v.map((x) => num((100 * x) / tot, 1) + "%").join(", ")}.`;
}
document.addEventListener("input", (ev) => { if (ev.target.classList && ev.target.classList.contains("lot-peso")) quoteLotteria(); });


function partite(ultima) {
  const tua = (m) => m.casa === stato.utente || m.ospite === stato.utente;
  return ultima.slice().sort((a, b) => tua(b) - tua(a)).map((m) => {
    const mia = tua(m);
    const lista = (lato) => m.marcatori.filter((x) => x[2] === lato).map(([n, g]) => `${esc(n)}${g > 1 ? " ×" + g : ""}`).join(", ") || "—";
    const marc = m.marcatori.length ? `${esc(m.nc)}: ${lista(true)} · ${esc(m.no)}: ${lista(false)}` : "";
    return `<div class="partita ${mia ? "mia" : ""} ${m.chiave ? "toccabile" : ""}" ${m.chiave ? `data-partita="${esc(m.chiave)}"` : ""}><span class="casa">${esc(m.nc)}</span><span class="ris">${m.gol[0]}–${m.gol[1]}</span><span>${esc(m.no)}</span>
      ${mia ? `<div class="marcatori">${marc || "nessun gol"}<br>possesso ${m.possesso}% · tiri ${m.tiri[0]}–${m.tiri[1]} (in porta ${m.in_porta[0]}–${m.in_porta[1]})</div>` : ""}</div>`;
  }).join("");
}

// Dopo i 90 minuti di coppa: "d.t.s." (LEG83) e rigori
function dopo90(m) {
  const rig = m.rigori ? `${m.rigori[0]}–${m.rigori[1]} ai rigori` : "";
  return m.dts ? (rig ? `d.t.s., ${rig}` : "d.t.s.") : rig;
}

// Coppa (LEG59): partite con supplementari e rigori, chi passa in grassetto
function partiteCoppa(lista) {
  return lista.map((m) => {
    const mia = m.casa === stato.utente || m.ospite === stato.utente;
    const nome = (i, n) => (m.passa === i ? `<b>${esc(n)}</b>` : esc(n));
    const marc = m.marcatori.map(([n, g]) => `${esc(n)}${g > 1 ? " ×" + g : ""}`).join(", ");
    const sotto = [dopo90(m), mia && marc ? marc : ""].filter(Boolean).join(" · ");
    return `<div class="partita ${mia ? "mia" : ""} ${m.chiave ? "toccabile" : ""}" ${m.chiave ? `data-partita="${esc(m.chiave)}"` : ""}><span class="casa">${nome(m.casa, m.nc)}</span><span class="ris">${m.gol[0]}–${m.gol[1]}</span><span>${nome(m.ospite, m.no)}</span>
      ${sotto ? `<div class="marcatori">${sotto}</div>` : ""}</div>`;
  }).join("");
}
function statoCoppa(cp) {
  if (cp.vincitore) return cp.eliminato ? "La tua coppa è finita." : "Hai vinto la coppa: la proprietà ne terrà conto.";
  if (cp.eliminato) return `Sei fuori dalla coppa. Prossimo turno: ${cp.prossimo.nome.toLowerCase()}, dopo la giornata ${cp.prossimo.dopo}.`;
  const p = cp.prossimo;
  return p.utente ? `Coppa: giochi ${p.nome === "Finale" ? "la finale" : `il turno: ${p.nome.toLowerCase()}`} dopo la giornata ${p.dopo}.`
    : `Coppa: entri agli ottavi; prima si gioca il turno preliminare dopo la giornata ${p.dopo}.`;
}

// Tattica (LEG116-LEG120): morale, priorità della partita, discorsi alla squadra, approccio del tecnico
const PRIORITA = {
  massima: ["Massima", "Giocano i titolari anche se stanchi: riposa solo chi è sotto 80 di condizione. Oggi rendi di più, ma la condizione cala e gli infortuni salgono."],
  normale: ["Normale", "Il tecnico fa riposare chi è sotto 90 di condizione (95 in coppa)."],
  turnover: ["Turnover", "Riposa già chi è sotto 97 di condizione e i giovani giocano di più: si risparmiano energie per le partite che contano."]};
const TONI = {
  incoraggia: "Aiuta molto con il morale basso, poco negli altri casi.",
  pretendi: "Funziona con il morale medio e la squadra sotto l'obiettivo; con il morale basso o la squadra già nell'obiettivo si ritorce contro.",
  togli_pressione: "Aiuta con il morale basso o nelle ultime 8 giornate vicino al limite dell'obiettivo; negli altri casi la squadra si rilassa."};
const APPROCCI = { prudente: "prudente", equilibrato: "equilibrato", propositivo: "propositivo" };

function sceltaPriorita(ora, coppa) {
  return `<div class="filtri">${Object.entries(PRIORITA).map(([k, [n]]) => `<button class="chip ${k === ora ? "attiva" : ""}"
      data-azione="priorita" data-priorita="${k}" data-coppa="${coppa ? 1 : ""}">${n}</button>`).join("")}</div>
    <p class="tenue piccolo">${esc(PRIORITA[ora][1])}</p>`;
}

function cartaTattica() {
  const t = stato.tattica;
  if (!t) return "";
  const umore = t.morale >= 75 ? "alto" : t.morale >= 55 ? "buono" : t.morale >= 40 ? "basso" : "a terra";
  const discorso = t.girone == null ? "" : t.discorso_fatto
    ? `<p class="piccolo">In questo girone hai già parlato alla squadra${t.discorsi.length ? `: ${esc(t.discorsi[t.discorsi.length - 1].tono.toLowerCase())}, effetto sul morale ${Math.abs(t.discorsi[t.discorsi.length - 1].delta) < 0.5 ? "nullo" : segno(t.discorsi[t.discorsi.length - 1].delta, 0)}` : ""}. Il prossimo nel girone di ritorno.</p>`
    : `<div class="lista">${t.toni.map(([k, n]) => `<div class="voce"><div class="corpo"><b>${esc(n)}</b><div class="dett a-capo">${esc(TONI[k])}</div></div>
        <button class="bottone secondario piccolo" data-azione="discorso" data-tono="${k}">Parla</button></div>`).join("")}</div>
      <p class="tenue piccolo">Uno per girone. Conta come parla il tecnico: con una buona comunicazione l'effetto è più forte, in bene e in male, e c'è sempre una parte di caso.</p>`;
  return `<div class="carta"><h2>Squadra</h2>
      <div class="cifre ${t.approccio_previsto ? "squadra" : ""}"><div class="cifra"><b>${t.morale}</b><span>morale (${umore})</span></div>
        <div class="cifra"><b>${segno(t.effetto)}</b><span>punti in campo</span></div>
        ${t.approccio_previsto ? `<div class="cifra parola"><b>${APPROCCI[t.approccio_previsto]}</b><span>approccio probabile</span></div>` : ""}</div>
      ${t.motivo ? `<p class="piccolo">${esc(t.motivo)}</p>` : ""}
      <p class="tenue piccolo">Il morale va da 0 a 100: sale e scende con i risultati rispetto alle attese e torna piano verso 60. Vale da −0,4 punti (a 20) a +0,3 (a 90) per tutti i giocatori in campo.
        L'approccio di ogni partita lo sceglie il tecnico, da come vede la differenza di forza: chi analizza bene gli avversari sbaglia meno${t.ultimo_approccio ? `; nell'ultima partita è stato ${APPROCCI[t.ultimo_approccio]}` : ""}.</p>
      <h3>Priorità della prossima partita</h3>${sceltaPriorita(t.priorita, false)}
      ${stato.fase === "playoff" ? '<p class="tenue piccolo">Nei playoff si parte da massima, come fanno tutti i club; la scelta vale per una partita.</p>' : ""}
      ${stato.coppa_viva ? `<h3>Priorità in coppa</h3>${sceltaPriorita(t.priorita_coppa, true)}<p class="tenue piccolo">Vale per tutti i turni di coppa, finché non la cambi.</p>` : ""}
      ${t.girone == null ? "" : `<h3>Discorso alla squadra</h3>${discorso}`}</div>`;
}

function ufficioStagione() {
  const p = stato.prossima;
  return `<div class="carta evidenza">
      ${p ? `<h2>Giornata ${p.g}: ${p.casa ? `${esc(stato.club.nome)} – ${esc(p.avv)}` : `${esc(p.avv)} – ${esc(stato.club.nome)}`}</h2>` : "<h2>Campionato</h2>"}
      <div class="cifre"><div class="cifra"><b>${stato.posizione ?? "–"}°</b><span>posizione</span></div>
        <div class="cifra"><b>${stato.obiettivo[0]}–${stato.obiettivo[1]}</b><span>obiettivo</span></div>
        <div class="cifra"><b>${stato.giornata}/${stato.giornate}</b><span>giornate</span></div></div>
      <p class="tenue piccolo">Mandato: ${esc(stato.mandato)}</p>
      <div class="bottoni"><button class="bottone" data-azione="gioca-giornata">Gioca la giornata</button>
        <button class="bottone secondario" data-azione="gioca-tutto">${stato.giornata < stato.giornate / 2 ? "Fino a metà stagione" : "Fino alla fine"}</button></div></div>
    <div id="ultima-giornata"></div>${cartaTattica()}${cartaAllenamento()}${cartaRapporto()}`;
}

async function ultimaGiornata() {
  const box = $("#ultima-giornata");
  if (!box) return;
  const [c, cp] = await Promise.all([chiama("classifica"), chiama("coppa")]);
  if (!c.ultima.length || !$("#ultima-giornata")) return;
  const mie = c.righe.findIndex((r) => r.n === stato.utente);
  const vicini = c.righe.slice(Math.max(0, mie - 3), mie + 4);
  const turno = cp.attiva && cp.turni.length && cp.turni[cp.turni.length - 1].giornata === c.giornata ? cp.turni[cp.turni.length - 1] : null;
  const mioTurno = turno && turno.partite.filter((m) => m.casa === stato.utente || m.ospite === stato.utente);
  box.innerHTML = `<h3>Giornata ${c.giornata}</h3><div class="carta">${partite(c.ultima)}</div>
    ${mioTurno && mioTurno.length ? `<h3>Coppa · ${esc(turno.nome)}</h3><div class="carta">${partiteCoppa(mioTurno)}</div>` : ""}
    ${cp.attiva ? `<p class="tenue piccolo">${statoCoppa(cp)}</p>` : ""}
    <h3>Classifica</h3><div class="carta">${tabellaClassifica(vicini, Math.max(0, mie - 3))}
    <div class="bottoni"><button class="bottone secondario piccolo" data-azione="vai-lega">Classifica completa</button></div></div>`;
}

function ufficioMeta() {
  return `<div class="carta evidenza"><h2>Fine del girone d'andata</h2>
      <div class="cifre"><div class="cifra"><b>${stato.posizione}°</b><span>posizione</span></div>
        <div class="cifra"><b>${stato.obiettivo[0]}–${stato.obiettivo[1]}</b><span>obiettivo</span></div></div>
      <p>Puoi cambiare tecnico adesso, una sola volta in questa stagione. Il mandato resta lo stesso.
        ${stato.scambi ? "È aperta anche la finestra di scambi di metà stagione: si chiude quando riparte il campionato." : ""}</p>
      <div class="bottoni"><button class="bottone" data-azione="continua-meta">Continua con ${esc(stato.tecnico ? stato.tecnico.nome : "il traghettatore")}</button></div></div>
    ${cartaTattica()}${cartaRapporto()}${cartaAllenamento()}${cartaCassa()}
    ${stato.scambi ? `<h2>Scambi di metà stagione</h2>${bloccoScambi()}` : ""}
    <h3>Tecnici liberi</h3><p class="tenue piccolo">Chi arriva ora costa metà stipendio per questa stagione${stato.tecnico && stato.tecnico.uscita ? `; l'esonero di ${esc(stato.tecnico.nome)} costa ${num(stato.tecnico.uscita)} crediti` : ""}.</p>${sceltaDurata()}${elencoTecnici(stato.tecnici)}`;
}

// Playoff (LEG129): tabellone con andata, ritorno e finale. I risultati si leggono dalla meglio piazzata.
const FERMATO = { finale: "in finale", semifinali: "in semifinale", quarti: "ai quarti" };
function gareSfida(x, finale) {
  return x.partite.map((m, i) => {
    const dritto = m.casa === x.alta;
    const giro = (v) => (v ? (dritto ? v : [v[1], v[0]]) : null);
    const g = giro(m.gol), tot = giro(m.totale), rig = giro(m.rigori);
    const extra = [m.dts ? "d.t.s." : "", tot ? `totale ${tot[0]}–${tot[1]}` : "", rig ? `${rig[0]}–${rig[1]} ai rigori` : ""].filter(Boolean).join(", ");
    return `<span class="gara ${m.chiave ? "toccabile" : ""}" ${m.chiave ? `data-partita="${esc(m.chiave)}"` : ""}>${finale ? "Finale" : i === 0 ? "Andata" : "Ritorno"} <b>${g[0]}–${g[1]}</b>${extra ? ` <span class="tenue">(${extra})</span>` : ""}</span>`;
  }).join("");
}
function htmlSfida(x, finale) {
  const mia = x.alta === stato.utente || x.bassa === stato.utente;
  const riga = (n, nome, pos) => `<div class="sq ${x.passa === n ? "passa" : x.passa != null ? "fuori" : ""}"><span class="seme">${pos}</span>${esc(nome)}</div>`;
  return `<div class="sfida ${mia ? "mia" : ""}">${riga(x.alta, x.na, x.pa)}${riga(x.bassa, x.nb, x.pb)}
    ${x.partite.length ? `<div class="gare">${gareSfida(x, finale)}</div>` : ""}</div>`;
}
function htmlPlayoff(p) {
  const fatti = p.turni.map((t) => `<h3>Playoff · ${esc(t.nome.toLowerCase())}</h3><div class="carta">${t.sfide.map((x) => htmlSfida(x, t.nome === "Finale")).join("")}</div>`);
  const futuri = (p.nomi || []).slice(p.turni.length).map((n) => `<h3>Playoff · ${esc(n.toLowerCase())}</h3><div class="carta tenue piccolo">Da giocare.</div>`);
  return fatti.join("") + futuri.join("") + `<p class="tenue piccolo">Il numero è la posizione in campionato; i risultati si leggono dalla squadra meglio piazzata.
    L'andata si gioca in casa della peggio piazzata, il ritorno della meglio piazzata; la finale è secca, in campo neutro.</p>`;
}
function ufficioPlayoff() {
  const p = stato.playoff, x = p.prossima, club = esc(stato.club.nome);
  const vivo = p.dentro && !p.eliminato;
  let titolo = x ? `Playoff: ${esc(x.nome.toLowerCase())}` : "Playoff";
  if (x && x.avv) titolo = `${esc(x.nome)}: ${x.casa === false ? `${esc(x.avv)} – ${club}` : `${club} – ${esc(x.avv)}`}`;
  let testo;
  if (!p.dentro) testo = `Hai chiuso il campionato al ${p.posto}° posto: i playoff li giocano le prime ${p.n}. Puoi seguirli una giornata alla volta o andare subito alla fine.`;
  else if (p.eliminato) testo = "Sei fuori dai playoff: puoi seguirli fino alla finale o andare subito alla fine.";
  else if (x.finale) testo = "Finale secca in campo neutro: in parità supplementari e rigori. Chi vince è il campione.";
  else if (x.andata) testo = `All'andata: ${club} ${x.andata[0]}–${x.andata[1]} ${esc(x.avv)}. Conta il totale dei gol delle due partite; in parità supplementari e rigori.`;
  else testo = `Andata ${x.casa ? "in casa tua" : `in casa di ${esc(x.avv)}`}; il ritorno si gioca in casa della meglio piazzata e conta il totale dei gol.`;
  return `<div class="carta evidenza"><h2>${titolo}</h2>
      <div class="cifre squadra"><div class="cifra"><b>${p.posto}°</b><span>in campionato</span></div>
        <div class="cifra"><b>${p.giocate}/${p.giornate}</b><span>giornate di playoff</span></div>
        <div class="cifra parola"><b>${esc(p.primo)}</b><span>1° in campionato</span></div></div>
      <p class="piccolo">${testo}</p>
      <div class="bottoni"><button class="bottone" data-azione="gioca-giornata">${vivo ? "Gioca la partita" : "Gioca la giornata"}</button>
        <button class="bottone secondario" data-azione="gioca-tutto">Fino alla fine</button></div></div>
    ${htmlPlayoff(p)}${vivo ? cartaTattica() : ""}`;
}
function legaPlayoff(p) {
  if (!p) return `<div class="vuoto">I playoff si giocano dopo l'ultima giornata, tra le prime ${stato.regole_lega.playoff}.</div>`;
  const testa = p.archivio ? `<div class="carta"><h2>Playoff della stagione ${p.stagione}</h2><p>${esc(p.vincitore)} campione, in finale con ${esc(p.finalista)}.</p></div>`
    : `<div class="carta ${p.vincitore ? "evidenza" : ""}"><h2>${p.vincitore ? `${esc(p.vincitore)} vince i playoff` : `Playoff · ${p.giocate}/${p.giornate} giornate`}</h2>
        <p class="tenue piccolo">1° in campionato: ${esc(p.primo)}.</p></div>`;
  return testa + htmlPlayoff(p);
}

// Lotteria del draft (LEG130): le estratte si scoprono una alla volta, dall'ultima sorteggiata alla prima
// Estrazione già scoperta: si ricorda per carriera e stagione, anche chiudendo l'app
const chiaveLotteria = () => `atl-lotteria-${slotAttivo}-${stato.club.nome}`;
function lotteriaVista(lot) {
  try { return localStorage.getItem(chiaveLotteria()) === String(lot.stagione); } catch (e) { return lotteriaScoperta === lot.stagione; }
}
let lotteriaScoperta = null;   // senza localStorage
function cartaLotteria(lot, scoperta) {
  const per = new Map(lot.partecipanti.map((x) => [x.n, x]));
  const chi = (x) => `${esc(x.nome)} <span class="tenue piccolo">${x.posto}° · ${num(x.quota, 1)}%</span>`;
  const righe = lot.estratte.map((n, i) => `<div class="estratta ${scoperta && n === stato.utente ? "mia" : ""}" data-k="${i}"><b>${i + 1}ª scelta</b><span class="chi">${scoperta ? chi(per.get(n)) : "?"}</span></div>`).join("");
  const tabella = `<table><tr><th class="club">Squadra</th><th>Pos.</th><th title="Probabilità della prima scelta">1ª scelta</th><th>Sceglie</th></tr>
      ${lot.partecipanti.map((x) => `<tr class="${x.n === stato.utente ? "mia" : ""}"><td class="club">${esc(x.nome)}</td><td>${x.posto}°</td><td>${num(x.quota, 1)}%</td><td>${x.scelta}ª</td></tr>`).join("")}</table>`;
  return `<div class="carta" id="carta-lotteria"><h2>Lotteria del draft</h2>
      <p class="tenue piccolo">Le ultime ${lot.partecipanti.length} della classifica si giocano le prime ${lot.scelte} scelte; dopo, l'ordine è inverso alla classifica.</p>
      <div class="estrazione">${righe}</div>
      ${scoperta ? tabella : `<div class="bottoni"><button class="bottone" data-azione="scopri-lotteria">Scopri l'estrazione</button></div>`}</div>`;
}
async function scopriLotteria() {
  const lot = stato.draft && stato.draft.lotteria;
  if (!lot) return;
  const b = $('[data-azione="scopri-lotteria"]');
  if (b) b.disabled = true;
  const per = new Map(lot.partecipanti.map((x) => [x.n, x]));
  for (let i = lot.estratte.length - 1; i >= 0; i--) {
    await pausa(i === 0 ? 1400 : 900);
    const el = $(`.estratta[data-k="${i}"]`);
    if (!el) return;
    const x = per.get(lot.estratte[i]);
    el.querySelector(".chi").innerHTML = `${esc(x.nome)} <span class="tenue piccolo">${x.posto}° · ${num(x.quota, 1)}%</span>`;
    el.classList.add("scoperta");
    if (x.n === stato.utente) el.classList.add("mia");
  }
  await pausa(800);
  lotteriaScoperta = lot.stagione;
  try { localStorage.setItem(chiaveLotteria(), String(lot.stagione)); } catch (e) { /* resta in memoria */ }
  disegna();
}

function riepilogo(r) {
  const u = r.utente;
  const esito = u.posizione < u.obiettivo[0] ? "sopra l'obiettivo" : u.posizione > u.obiettivo[1] ? "sotto l'obiettivo" : "obiettivo centrato";
  return `<div class="carta evidenza"><h2>Stagione ${r.stagione}: ${u.posizione}° posto</h2>
      <p>${esc(u.club)} · obiettivo ${u.obiettivo[0]}°–${u.obiettivo[1]}° · <b>${esito}</b></p>
      <div class="cifre due"><div class="cifra"><b>${u.fiducia_prima} → ${u.fiducia_dopo}</b><span>fiducia</span></div>
        <div class="cifra parola"><b>${esc(r.campione)}</b><span>campione${r.playoff ? " (playoff)" : ""}</span></div>
        ${r.playoff ? `<div class="cifra parola"><b>${esc(r.primo)}</b><span>1° in campionato</span></div>` : ""}
        ${r.coppa ? `<div class="cifra parola"><b>${esc(r.coppa)}</b><span>coppa${u.coppa ? ` · tu: ${esc(u.coppa)}` : ""}</span></div>` : ""}</div>
      ${r.playoff ? `<p class="piccolo">Playoff: ${u.playoff === "campione" ? "<b>hai vinto il titolo</b>" : u.playoff ? `ti sei fermato ${FERMATO[u.playoff] || u.playoff}` : "non li hai giocati"}.</p>` : ""}
      <p class="tenue piccolo">Tecnico: ${esc(u.tecnico)} · mandato: ${esc(u.mandato)}</p></div>
    ${r.playoff ? htmlPlayoff(r.playoff) : ""}
    ${htmlPremi(r)}
    ${cartaAndamento("Andamento in campionato", u.andamento, r.classifica.length, u.obiettivo)}
    <h3>Classifica finale</h3><div class="carta">${tabellaClassifica(r.classifica, 0, u.obiettivo)}</div>
    <h3>Marcatori</h3><div class="carta">${r.marcatori.map((m, i) => `<div class="piccolo">${i + 1}. <a data-giocatore="${esc(m.id)}">${esc(m.nome)}</a> <span class="tenue">${esc(m.club)}</span> — ${m.gol} gol</div>`).join("")}</div>`;
}

// ------------------------------------------------------------ premi di fine stagione (LEG131)
function htmlPremi(r) {
  const p = r.premi;
  if (!p) return "";
  const tuo = (x) => Boolean(x && r.utente && x.club === r.utente.club);
  const riga = (titolo, x, dett, attr) => (x ? `<div class="premio ${tuo(x) ? "mio" : ""}"><small>${titolo}</small>
      <a ${attr}>${esc(x.nome)}</a> <span class="tenue">${esc(x.club)}</span>
      <div class="tenue piccolo">${dett(x)}</div></div>` : "");
  const gioc = (x) => `data-giocatore="${esc(x.id)}"`;
  const numeri = (x) => `voto medio ${num(x.voto, 2)} · ${x.pres} presenze · ${x.gol} gol · ${x.assist} assist`;
  const capo = r.marcatori && r.marcatori[0];
  const tuoi = (p.squadra || []).flat().filter(tuo).length;
  const squadra = p.squadra && p.squadra.length ? `<h3>Squadra della stagione · 4-3-3</h3><div class="carta campo">
      ${p.squadra.map((l) => `<div class="linea-campo">${l.map((x) => `<div class="maglia ${tuo(x) ? "mia" : ""}" data-giocatore="${esc(x.id)}"><b>${x.pos}</b>${esc(x.nome.split(" ").slice(-1)[0])}<small>${num(x.voto, 2)}</small></div>`).join("")}</div>`).join("")}
      <p class="tenue piccolo centro" style="margin:2px 0 0">Il voto medio più alto in ogni posizione${tuoi ? ". Con il bordo giallo i giocatori del tuo club" : ""}.</p></div>` : "";
  return `<h3>Premi della stagione</h3><div class="carta">
      ${riga("Giocatore dell'anno", p.giocatore, numeri, gioc(p.giocatore || {}))}
      ${riga("Miglior giovane", p.giovane, (x) => `${x.eta} anni · ${numeri(x)}`, gioc(p.giovane || {}))}
      ${riga("Miglior portiere", p.portiere, (x) => `voto medio ${num(x.voto, 2)} · ${x.pres} presenze`, gioc(p.portiere || {}))}
      ${riga("Capocannoniere", capo, (x) => `${x.gol} gol · ${x.ass} assist`, gioc(capo || {}))}
      ${riga("Tecnico dell'anno", p.tecnico, (x) => `previsto ${x.previsto}° a inizio stagione, ha chiuso ${x.posizione}°`, `data-tecnico="${esc((p.tecnico || {}).id || "")}"`)}
      <p class="tenue piccolo" style="margin-bottom:0">Ai giocatori va il voto medio più alto tra chi ha giocato almeno metà dei minuti di campionato (giovani: fino a 21 anni).
        Al tecnico, la scalata più grande rispetto al posto previsto per il suo club.</p></div>
    ${squadra}`;
}

// ------------------------------------------------------------ andamento in classifica (LEG132)
// La posizione dopo ogni giornata, 1° in alto; in giallo la zona dell'obiettivo. Toccando o trascinando il dito
// sul grafico si legge la giornata.
const GA = { W: 320, H: 150, L: 32, R: 30, T: 8, B: 22 };
const gaX = (g, G) => GA.L + ((g - 1) / Math.max(1, G - 1)) * (GA.W - GA.L - GA.R);
const gaY = (p, n) => GA.T + ((p - 1) / Math.max(1, n - 1)) * (GA.H - GA.T - GA.B);

function graficoAndamento(andamento, n, obiettivo) {
  const a = andamento || [];
  const noti = a.map((p, i) => [i + 1, p]).filter(([, p]) => p != null);
  if (noti.length < 2 || !n) return "";
  const G = a.length, { W, H, L, R, T, B } = GA;
  let d = "", unito = false;   // linea interrotta dove manca una giornata (salvataggi di prima)
  a.forEach((p, i) => {
    if (p == null) { unito = false; return; }
    d += `${unito ? "L" : "M"}${gaX(i + 1, G).toFixed(1)},${gaY(p, n).toFixed(1)}`;
    unito = true;
  });
  const righe = [...new Set([1, Math.round(n / 2), n])];
  const giornate = [...new Set([1, Math.round(G / 2), G])];
  let zona = "";
  if (obiettivo) {
    const y1 = Math.max(T, gaY(obiettivo[0] - 0.5, n)), y2 = Math.min(H - B, gaY(obiettivo[1] + 0.5, n));
    zona = `<rect class="zona" x="${L}" y="${y1.toFixed(1)}" width="${W - L - R}" height="${(y2 - y1).toFixed(1)}"/>`;
  }
  const [ug, up] = noti[noti.length - 1];
  const pos = noti.map(([, p]) => p);
  const migliore = Math.min(...pos), peggiore = Math.max(...pos);
  const titolo = `Andamento in classifica: ${noti[0][1]}° dopo la giornata ${noti[0][0]}, ${up}° dopo la giornata ${ug}; migliore ${migliore}°, peggiore ${peggiore}°`;
  return `<div class="andamento" data-and="${esc(JSON.stringify(a))}" data-n="${n}">
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(titolo)}"><title>${esc(titolo)}</title>
      ${zona}
      ${righe.map((p) => `<line class="griglia" x1="${L}" x2="${W - R}" y1="${gaY(p, n).toFixed(1)}" y2="${gaY(p, n).toFixed(1)}"/><text class="asse" x="${L - 6}" y="${(gaY(p, n) + 4).toFixed(1)}" text-anchor="end">${p}°</text>`).join("")}
      ${giornate.map((g) => `<text class="asse" x="${gaX(g, G).toFixed(1)}" y="${H - 6}" text-anchor="middle">${g}</text>`).join("")}
      <path class="linea" d="${d}"/>
      <circle class="punto" cx="${gaX(ug, G).toFixed(1)}" cy="${gaY(up, n).toFixed(1)}" r="4"/>
      <text class="fine" x="${(gaX(ug, G) + 8).toFixed(1)}" y="${(gaY(up, n) + 4).toFixed(1)}">${up}°</text>
      <g class="mirino" style="display:none"><line x1="0" x2="0" y1="${T}" y2="${H - B}"/><circle r="4"/></g>
      <rect class="tocco" x="0" y="0" width="${W}" height="${H}"/>
    </svg>
    <p class="lettura piccolo">Dopo la giornata ${ug}: <b>${up}°</b> · migliore ${migliore}°, peggiore ${peggiore}°</p>
    <p class="tenue piccolo" style="margin:0">Posizione dopo ogni giornata (sotto, il numero della giornata)${obiettivo ? `; in giallo l'obiettivo, ${obiettivo[0]}°–${obiettivo[1]}°` : ""}. Tocca il grafico per leggere una giornata.</p>
    <details class="numeri"><summary class="tenue piccolo">Tutte le giornate</summary><p class="piccolo">${noti.map(([g, p]) => `${g}: ${p}°`).join(" · ")}</p></details></div>`;
}

function cartaAndamento(titolo, andamento, n, obiettivo) {
  const g = graficoAndamento(andamento, n, obiettivo);
  return g ? `<h3>${titolo}</h3><div class="carta">${g}</div>` : "";
}

function leggiAndamento(ev) {
  const box = ev.target.closest && ev.target.closest(".andamento");
  if (!box) return;
  const svg = box.querySelector("svg"), r = svg.getBoundingClientRect();
  const a = JSON.parse(box.dataset.and), n = Number(box.dataset.n), G = a.length;
  const vx = ((ev.clientX - r.left) / r.width) * GA.W;
  let g = Math.round(1 + ((vx - GA.L) / (GA.W - GA.L - GA.R)) * (G - 1));
  g = Math.max(1, Math.min(G, g));
  let k = null;   // la giornata registrata più vicina
  for (let s = 0; s < G && k == null; s++) {
    if (g - s >= 1 && a[g - 1 - s] != null) k = g - s;
    else if (g + s <= G && a[g - 1 + s] != null) k = g + s;
  }
  if (k == null) return;
  const p = a[k - 1];
  const m = box.querySelector(".mirino");
  m.style.display = "";
  const x = gaX(k, G).toFixed(1), y = gaY(p, n).toFixed(1);
  const l = m.querySelector("line"), c = m.querySelector("circle");
  l.setAttribute("x1", x); l.setAttribute("x2", x); c.setAttribute("cx", x); c.setAttribute("cy", y);
  box.querySelector(".lettura").innerHTML = `Giornata ${k}: <b>${p}°</b>`;
}
document.addEventListener("pointerdown", leggiAndamento);
document.addEventListener("pointermove", (ev) => { if (ev.pointerType === "mouse" || ev.buttons) leggiAndamento(ev); });

function ufficioFineStagione() {
  return riepilogo(stato.riepilogo) + `<div class="bottoni"><button class="bottone" data-azione="continua">Avanti: l'estate</button></div>` + cartaCopia() + cartaRapporto();
}

function ufficioEsonerato() {
  const o = stato.offerte_club;
  return `<div class="carta" style="border-color:#7f1d1d"><h2>La proprietà ti ha esonerato</h2>
      <p>La fiducia è arrivata a zero.${o.length ? " Questi club hanno appena cambiato direttore e ti offrono il posto:" : " Nessun club ti offre il posto."}</p></div>
    <div class="lista">${o.map((c) => `<button class="voce" data-azione="nuovo-club" data-n="${c.n}">${stemma(c.colori, c.nome)}
      <div class="corpo"><div class="nome">${esc(c.nome)}</div><div class="dett">${c.posizione}° nell'ultima stagione · forza della rosa ${num(c.forza, 1)}</div></div></button>`).join("")}</div>
    <div class="bottoni"><button class="bottone pericolo" data-azione="fine-carriera">Chiudi la carriera</button></div>
    ${riepilogo(stato.riepilogo)}`;
}

function ufficioFineCarriera() {
  return `<div class="carta"><h2>Fine della carriera</h2><p>Hai guidato ${stato.stagione} stagioni. Le trovi nelle Notizie, alla voce Storia.</p>
    <div class="bottoni"><button class="bottone" data-azione="menu">Nuova carriera</button></div></div>`;
}

function ufficioTecnico() {
  const t = stato.tecnico, st = stato.staff;
  const manca = staffMancante(st);
  const pronto = t && !manca;
  return `<div class="carta evidenza"><h2>Il tecnico e lo staff</h2>
      ${t ? voceTecnico(t) : "<p>Non hai un tecnico: scegline uno.</p>"}
      <p class="tenue piccolo">Puoi tenere tecnico e staff o sceglierli tra i liberi. Chi ha il contratto scaduto si rinnova allo stipendio di oggi
      (se confermi senza scegliere, per una stagione); chi è ancora sotto contratto e lo sostituisci costa metà degli stipendi che restano.</p>
      <div class="bottoni"><button class="bottone" data-azione="tieni-tecnico" ${pronto ? "" : "disabled"}>${pronto ? "Conferma tecnico e staff" : "Manca " + (!t ? "il tecnico" : manca[2])}</button></div></div>
    ${cartaCassa()}${cartaStaff(st)}${cartaAllenamento()}${sceltaDurata()}
    <h3>Tecnici liberi</h3>${elencoTecnici(stato.tecnici)}${elenchiStaff(stato.staff_liberi)}`;
}

function ufficioRinnovi() {
  const sc = stato.scadenze;
  const nomi = { opzione: "Esercita l'opzione", prelazione: "Prelazione", rinnovo: "Rinnova", libera: "Lascia andare" };
  const resta = stato.tetto == null ? null : stato.tetto - stato.monte_rinnovi;
  return `<div class="carta evidenza"><h2>Contratti in scadenza</h2>
      <p>Tetto ingaggi <b>${tettoT(stato.tetto)}</b> · monte con le tue scelte <b>${num(stato.monte_rinnovi)}</b>${resta == null ? "" : ` · resta <b>${num(resta)}</b>`}</p>
      <p class="tenue piccolo">Puoi rinnovare chiunque allo stipendio di mercato, per 1–4 stagioni secondo l'età, se entra nel tetto insieme agli altri rinnovi che scegli: un bottone spento non entra.
      Gli esordienti hanno anche l'opzione del club (2 stagioni a stipendio doppio). Chi lasci andare diventa svincolato: potrai fargli un'offerta sul mercato, e preferisce un poco il club di prima.</p></div>
    ${sc.length ? sc.map((g) => `<div class="carta">${voceGiocatore(g, `${num(g.stip)}<small>stipendio</small>`)}
      <div class="bottoni">${[...g.scelte, { tipo: "libera" }].map((s) => `<button class="bottone piccolo ${g.decisione === s.tipo ? "" : "secondario"}"
        data-azione="rinnova" data-id="${esc(g.id)}" data-tipo="${s.tipo}" ${s.entra === false ? "disabled" : ""}>${nomi[s.tipo]}${s.stipendio ? ` · ${num(s.stipendio)} × ${s.anni}` : ""}</button>`).join("")}</div></div>`).join("")
    : `<div class="vuoto">Nessun contratto in scadenza</div>`}
    <div class="bottoni"><button class="bottone" data-azione="conferma-rinnovi">Conferma e vai al draft</button></div>
    <p class="tenue piccolo">Puoi anche tagliare un giocatore dalla scheda Rosa: metà dello stipendio resta nel monte per la stagione.</p>`;
}

// ------------------------------------------------------------ scambi (LEG78-LEG82, LEG91-LEG95)
let scambio = { club: null, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
let idScelte = new Set();   // id delle scelte del draft nel compositore
function ufficioScambi() {
  return `<div class="carta evidenza"><h2>Finestra degli scambi</h2>
      <p class="tenue piccolo">Non si scambia chi ha firmato quest'estate: si potrà a metà stagione.</p></div>
    ${bloccoScambi()}
    <div class="bottoni"><button class="bottone" data-azione="chiudi-scambi">Chiudi la finestra e vai agli svincolati</button></div>`;
}

function bloccoScambi() {
  const sc = stato.scambi;
  const altri = stato.club_tutti.filter((k) => k.n !== stato.utente);
  return `${sc.contro.length ? `<h3>Controproposte</h3>${sc.contro.map((p) => cartaProposta(p,
      `<button class="bottone" data-azione="accetta-contro" data-n="${p.club}">Accetta</button>
       <button class="bottone secondario" data-azione="rifiuta-contro" data-n="${p.club}">Lascia stare</button>`,
      `${esc(p.nome)} rifiuta la tua proposta ma farebbe così`)).join("")}` : ""}
    ${sc.ricevute.length ? `<h3>Proposte ricevute</h3>${sc.ricevute.map((p) => cartaProposta(p,
      `<button class="bottone" data-azione="accetta-proposta" data-indice="${p.indice}">Accetta</button>
       <button class="bottone secondario" data-azione="rifiuta-proposta" data-indice="${p.indice}">Rifiuta</button>`,
      `Proposta di ${esc(p.nome)}`)).join("")}` : ""}
    <div class="carta"><h3 style="margin-top:0">Proponi uno scambio</h3>
      <p class="tenue piccolo">Giocatori sotto contratto, da 1 a ${sc.massimo} per parte, e fino a ${sc.massimo_scelte} scelte del prossimo draft;
      ogni parte dà almeno qualcosa. Il contratto passa com'è e dopo lo scambio ogni club deve stare nel tetto ingaggi (o almeno non salire).
      Il club risponde secondo le sue stime: accetta se ci guadagna e se non rafforza te più di sé. Al massimo ${sc.proposte} proposte per club;
      dopo un rifiuto chiede di più, e se può ti fa una controproposta. Una scelta vale come il giocatore che porterà, e conta di più per chi guarda lontano.</p>
      <div class="riga-form"><label>Club</label><select id="sc-club"><option value="">Scegli un club</option>
        ${altri.map((k) => `<option value="${k.n}" ${scambio.club === k.n ? "selected" : ""} ${sc.rimaste[k.n] > 0 ? "" : "disabled"}>${esc(k.nome)} · ${sc.rimaste[k.n]} proposte</option>`).join("")}</select></div></div>
    <div id="scambio"></div>
    ${sc.esiti.length ? `<h3>Le tue proposte</h3><div class="carta">${sc.esiti.map((e) => `<div class="piccolo"><b>${esc(e.club)}</b>: ${esc(e.testo)} —
      <span class="${e.accettato ? "t-verde" : "t-rossa"}">${e.accettato ? "accettato" : "rifiutato"}</span>. <span class="tenue">${esc(e.motivo)}</span></div>`).join("")}</div>` : ""}
    ${sc.computer.length ? `<h3>Scambi tra gli altri club</h3><div class="carta">${sc.computer.map((x) => `<div class="piccolo">${esc(x)}</div>`).join("")}</div>` : ""}`;
}

function voceScelta(x, lato = null) {
  const scelto = lato && scambio[lato].includes(x.id);
  const corpo = `<span class="pos">${x.giro}°</span>
    <div class="corpo"><div class="nome">${scelto ? "✓ " : ""}Scelta del ${x.giro}° giro <span class="etichetta">draft</span></div>
      <div class="dett">di ${esc(x.di)}${x.previsto ? ` · prevista intorno alla n. ${x.previsto}` : ""}</div></div>`;
  return lato ? `<button class="voce ${scelto ? "scelta" : ""}" data-azione="scambio-tocca" data-lato="${lato}" data-id="${esc(x.id)}">${corpo}</button>`
    : `<div class="voce">${corpo}</div>`;
}

const voceCrediti = (x) => `<div class="voce"><span class="pos">cr</span><div class="corpo"><div class="nome">${esc(x.nome)}</div><div class="dett">dalla cassa del club</div></div></div>`;
// gli elementi da mandare al gioco: giocatori e scelte, più i crediti come "CR<importo>" (LEG111)
const partiScambio = () => ({ dai: [...scambio.dai, ...(scambio.crDai > 0 ? [`CR${scambio.crDai}`] : [])],
  ricevi: [...scambio.ricevi, ...(scambio.crRicevi > 0 ? [`CR${scambio.crRicevi}`] : [])] });

function cartaProposta(p, bottoni, titolo) {
  const voce = (x) => (x.crediti != null ? voceCrediti(x) : x.scelta ? voceScelta(x) : voceGiocatore(x));
  return `<div class="carta"><h3 style="margin-top:0">${titolo}</h3>
    <div class="piccolo">Il tuo undici secondo le tue stime: ${num(p.undici[0], 1)} → <b>${num(p.undici[1], 1)}</b></div>
    <div class="tenue piccolo" style="margin:8px 0 4px">Cedi</div><div class="lista">${p.dai.map(voce).join("")}</div>
    <div class="tenue piccolo" style="margin:8px 0 4px">Ricevi</div><div class="lista">${p.ricevi.map(voce).join("")}</div>
    <div class="bottoni">${bottoni}</div></div>`;
}

function voceScambio(g, lato) {
  const scelto = scambio[lato].includes(g.id);
  const estate = stato.fase === "scambi";
  return `<button class="voce ${scelto ? "scelta" : ""}" data-azione="scambio-tocca" data-lato="${lato}" data-id="${esc(g.id)}" ${g.bloc || !(g.anni > 0) ? "disabled" : ""}>${posB(g.pos)}
    <div class="corpo"><div class="nome">${scelto ? "✓ " : ""}${esc(g.nome)} ${fasciaB(g.fascia)}</div>
      <div class="dett">${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${num(g.stip)} × ${g.anni}${lato === "ricevi" && (window._prezzi || {})[g.id] != null ? ` · prezzo ~${num(window._prezzi[g.id], 1)} cr` : ""}</div>
      ${g.bloc || g.inf ? `<div class="etichette-voce">${g.bloc ? `<span class="etichetta">${estate ? "firmato quest'estate" : "appena arrivato"}</span>` : ""}${g.inf ? `<span class="etichetta rossa">infortunio: ${g.inf[1] === g.inf[2] ? g.inf[1] : g.inf[1] + "–" + g.inf[2]} giornate</span>` : ""}</div>` : ""}</div>
    <div class="valore">${g.min}–${g.max}<small>stima</small></div></button>`;
}

async function caricaScambio() {
  const box = $("#scambio");
  $("#sc-club").addEventListener("change", (e) => {
    scambio = { club: e.target.value === "" ? null : Number(e.target.value), dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
    caricaScambio().catch((err) => avviso(err.message));
  });
  if (scambio.club == null) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="vuoto">Carico le rose…</div>`;
  const [mia, loro, a] = await Promise.all([chiama("rosa"), chiama("rosa", { club: scambio.club }),
    chiama("anteprima_scambio", { club: scambio.club, ...partiScambio() })]);
  idScelte = new Set([...a.scelte_tue, ...a.scelte_loro].map((x) => x.id));
  window._prezzi = a.prezzi;
  const p = partiScambio();
  const scelti = p.dai.length + p.ricevi.length;
  const conta = (lato) => `${scambio[lato].filter((i) => !idScelte.has(i)).length}/${stato.scambi.massimo}`;
  const freccia = (x) => `${num(x[0])} → <b>${num(x[1])}</b>`;
  const fuori = (x) => a.tetto != null && x[1] > a.tetto + 1e-9 && x[1] > x[0] + 1e-9;
  box.innerHTML = `<div class="carta"><h3 style="margin-top:0">Scambio con ${esc(a.nome)}</h3>
      <div class="piccolo">Monte tuo: <span class="${fuori(a.monte_tuo) ? "t-rossa" : ""}">${freccia(a.monte_tuo)}</span>
        · loro: <span class="${fuori(a.monte_loro) ? "t-rossa" : ""}">${freccia(a.monte_loro)}</span>${a.tetto == null ? " · nessun tetto" : ` · tetto ${num(a.tetto)}`}</div>
      ${scelti ? `<div class="piccolo">Il tuo undici secondo le tue stime: ${num(a.undici[0], 1)} → <b>${num(a.undici[1], 1)}</b></div>` : ""}
      ${a.ostacoli.length ? `<p class="t-rossa piccolo">${a.ostacoli.map(esc).join("; ")}</p>` : ""}
      <div class="riga-form"><label>Crediti che dai (da spendere: ${num(a.cassa_tua, 1)})</label><input id="sc-cr-dai" type="number" min="0" step="0.5" value="${scambio.crDai || ""}" placeholder="0"></div>
      <div class="riga-form"><label>Crediti che chiedi (${esc(a.nome)} ne ha da spendere ${num(a.cassa_loro, 1)})</label><input id="sc-cr-ricevi" type="number" min="0" step="0.5" value="${scambio.crRicevi || ""}" placeholder="0"></div>
      <p class="tenue piccolo">Un acquisto è uno scambio in cui dai solo crediti. I crediti si danno da una parte sola. Il prezzo accanto ai giocatori è indicativo, secondo le tue stime.</p>
      <div class="bottoni"><button class="bottone" data-azione="proponi-scambio" ${p.dai.length && p.ricevi.length && !a.ostacoli.length && a.rimaste > 0 ? "" : "disabled"}>Proponi (${a.rimaste} rimaste)</button>
        ${scelti ? `<button class="bottone secondario" data-azione="scambio-azzera">Azzera</button>` : ""}</div></div>
    <h3>Cedi (${conta("dai")})</h3><div class="lista">${a.scelte_tue.map((x) => voceScelta(x, "dai")).join("")}${aPezzi(mia.giocatori.map((g) => voceScambio(g, "dai")), 30)}</div>
    <h3>Ricevi da ${esc(a.nome)} (${conta("ricevi")})</h3><div class="lista">${a.scelte_loro.map((x) => voceScelta(x, "ricevi")).join("")}${aPezzi(loro.giocatori.map((g) => voceScambio(g, "ricevi")), 30)}</div>`;
  for (const [sel, chiave] of [["#sc-cr-dai", "crDai"], ["#sc-cr-ricevi", "crRicevi"]]) {
    $(sel).addEventListener("change", (e) => {
      scambio[chiave] = Math.max(0, Math.round(Number(String(e.target.value).replace(",", ".")) * 2) / 2 || 0);
      const y = window.scrollY;
      caricaScambio().then(() => window.scrollTo(0, y)).catch((err) => avviso(err.message));
    });
  }
}

function ufficioSvincolati() {
  return `<div class="carta evidenza"><h2>Mercato degli svincolati</h2>
      <div class="cifre"><div class="cifra"><b>${stato.spazio == null ? "∞" : num(stato.spazio)}</b><span>${stato.spazio == null ? "nessun tetto" : "spazio nel tetto"}</span></div>
        <div class="cifra"><b>${stato.offerte.length}</b><span>offerte</span></div><div class="cifra"><b>${stato.rosa}</b><span>in rosa</span></div></div>
      <p class="tenue piccolo">Fai le tue offerte, poi chiudi la sessione: ogni svincolato sceglie tra i club che lo vogliono secondo stipendio,
      ruolo promesso (se sarebbe titolare), club di prima e forza della squadra. La richiesta è stimata dalla tua conoscenza.
      ${stato.spazio == null ? "Senza tetto ingaggi uno stipendio oltre il 30% sopra la richiesta non convince di più." : ""}</p>
      ${stato.offerte.map((o) => `<div class="piccolo">${esc(o.nome)} — ${num(o.stipendio)} <button class="bottone secondario piccolo" data-azione="ritira" data-id="${esc(o.id)}">ritira</button></div>`).join("")}
      <div class="bottoni"><button class="bottone" data-azione="chiudi-mercato">Chiudi la sessione</button></div></div>
    ${filtriElenco()}`;
}

function ufficioCompletamento() {
  const m = stato.mancanti;
  const manca = Object.values(m).some((x) => x > 0) || stato.mancanti_totale > 0;
  return `<div class="carta evidenza"><h2>Completa la rosa</h2>
      ${stato.esito_mercato.length ? `<p>Le tue offerte:</p>${stato.esito_mercato.map((e) => `<div class="piccolo">${esc(e.nome)} (${num(e.offerta)}): ${esc(e.esito)}</div>`).join("")}` : ""}
      <p>${manca ? `Mancano: ${Object.entries(m).filter(([, x]) => x).map(([r, x]) => `${x} ${RUOLI_BREVI[r]}`).join(", ")}${stato.mancanti_totale ? ` · ${stato.mancanti_totale} per arrivare a 18` : ""}.` : "La rosa rispetta i minimi."} In rosa: ${stato.rosa}.</p>
      <p class="tenue piccolo">Ora gli svincolati rimasti firmano allo stipendio minimo per una stagione${stato.tetto == null ? "" : ", anche oltre il tetto"}.</p>
      <div class="bottoni">${manca ? `<button class="bottone secondario" data-azione="completa-minimi">Completa i minimi per me</button>` : ""}
        <button class="bottone" data-azione="inizia-stagione" ${manca ? "disabled" : ""}>Inizia la stagione ${stato.stagione + 1}</button></div></div>
    ${filtriElenco()}`;
}

// ------------------------------------------------------------ liste lunghe a pezzi
// Sul telefono si mostrano le prime voci; il resto resta dietro un bottone, per non scorrere pagine intere.
function aPezzi(voci, n = 20, etichetta = "Mostra altri") {
  if (voci.length <= n) return voci.join("");
  return voci.slice(0, n).join("") + `<div class="oltre" hidden>${voci.slice(n).join("")}</div>`
    + `<button class="bottone secondario piccolo altri" data-azione="mostra-altri">${etichetta} (${voci.length - n})</button>`;
}
// Tabella con le righe da..a visibili e le altre nascoste; un bottone le mostra tutte.
function tabellaAPezzi(intestazione, righe, da, a, etichetta) {
  const nascoste = (r) => (r.length ? `<tbody class="oltre" hidden>${r.join("")}</tbody>` : "");
  const altre = righe.length - (a - da);
  return `<table>${intestazione}${nascoste(righe.slice(0, da))}<tbody>${righe.slice(da, a).join("")}</tbody>${nascoste(righe.slice(a))}</table>`
    + (altre > 0 ? `<button class="bottone secondario piccolo altri" data-azione="mostra-altri">${etichetta} (${altre})</button>` : "");
}

// ------------------------------------------------------------ rosa, lega, notizie
function tabellaClassifica(righe, primo = 0, obiettivo = null) {
  return `<table><tr><th>#</th><th class="club">Club</th><th>G</th><th>V</th><th>N</th><th>P</th><th>Gol</th><th>Pt</th></tr>
    ${righe.map((r, i) => {
      const pos = primo + i + 1;
      const ob = obiettivo && pos >= obiettivo[0] && pos <= obiettivo[1];
      return `<tr class="${r.n === stato.utente ? "mia" : ""} ${ob ? "obiettivo" : ""}" data-club="${r.n}"><td>${pos}</td>
        <td class="club">${pallino(r.colori)}${esc(r.nome)}</td><td>${r.g}</td><td>${r.v}</td><td>${r.x}</td><td>${r.p}</td>
        <td>${r.gf}–${r.gs}</td><td><b>${r.pt}</b></td></tr>`;
    }).join("")}</table>`;
}

const LATO = { sx: 0, c: 1, dx: 2 };
async function vistaRosa(v) {
  v.innerHTML = `<div class="vuoto">Carico la rosa…</div>`;
  const r = await chiama("rosa", { club: rosaClub });
  const mia = r.numero === stato.utente;
  const estate = ["rinnovi", "draft", "scambi", "svincolati", "completamento"].includes(stato.fase);
  const form = r.formazione;
  const righe = {};
  if (form) for (const t of form.titolari) (righe[t.posto] = righe[t.posto] || []).push(t);
  const linee = [["ATT", "ALA", "TRQ"], ["CC", "MED"], ["TER", "DC"], ["POR"]];
  v.innerHTML = `<div class="carta ${mia ? "evidenza" : ""}" style="display:flex;gap:12px;align-items:center">${stemma(r.colori, r.nome)}
      <div style="flex:1"><h2 style="margin:0">${esc(r.nome)}</h2><div class="tenue piccolo">${r.giocatori.length} giocatori · monte ${num(r.monte)}${r.tetto == null ? " · nessun tetto" : ` su un tetto di ${num(r.tetto)}`}</div></div>
      ${mia ? "" : `<button class="bottone secondario piccolo" data-azione="mia-rosa">La mia</button>`}</div>
    ${!mia && stato.scambi && ["scambi", "meta_stagione"].includes(stato.fase) ? `<div class="bottoni"><button class="bottone" data-azione="scambio-club" data-n="${r.numero}">Proponi uno scambio</button></div>` : ""}
    ${r.tecnico ? `<h3>Tecnico</h3>${voceTecnico(r.tecnico)}` : ""}
    ${cartaStaff(r.staff)}
    ${form ? `<h3>Formazione probabile · ${esc(form.modulo)}</h3><div class="carta campo">
      <p class="tenue piccolo centro" style="margin:0">Intesa con il tecnico: ${giudizioIntesa(form.intesa)}, ${segno(form.intesa)} a testa</p>
      ${form.compagni != null ? `<p class="tenue piccolo centro" style="margin-top:2px">Intesa tra compagni: ${form.compagni}/100, ${giudizioCompagni(form.compagni)} (${segno(form.effetto_compagni)} nel gioco di squadra)</p>` : ""}${linee.map((l) => {
      const giocatori = l.flatMap((p) => righe[p] || []).sort((a, b) => LATO[a.lato] - LATO[b.lato]);
      return giocatori.length ? `<div class="linea-campo">${giocatori.map((t) => `<div class="maglia" data-giocatore="${esc(t.id)}"><b>${t.posto}${t.lato !== "c" ? " " + t.lato : ""}</b>${t.posto !== "POR" ? intesaB(t.intesa + t.ruolo) : ""}${esc(t.nome.split(" ").slice(-1)[0])}</div>`).join("")}</div>` : "";
    }).join("")}<p class="tenue piccolo centro">Panchina: ${form.panchina.map((p) => esc(p.nome)).join(", ")}</p>
      <p class="tenue piccolo centro legenda">${["ottima", "buona", "discreta", "scarsa"].map((k) => `${intesaB({ ottima: 1, buona: 0, discreta: -1, scarsa: -3 }[k])} ${k}`).join(" · ")}</p></div>` : ""}
    <h3>Ruoli</h3>${contaRuoli(r.ruoli, r.minimi)}
    <h3>Giocatori</h3><div class="lista">${r.giocatori.map((g) => voceGiocatore(g,
      `${g.min}–${g.max}<small>${g.pres != null ? `${g.pres} pres · ${g.gol} gol${g.voto ? " · " + num(g.voto, 1) : ""}` : `${num(g.stip)} × ${g.anni}`}</small>`)).join("")}</div>
    ${mia && estate ? `<p class="tenue piccolo">In estate puoi tagliare un giocatore dalla sua scheda.</p>` : ""}`;
}

// La lega è divisa in sezioni (una alla volta) invece di una pagina lunga otto schermate.
const SEZIONI_LEGA = [["classifica", "Classifica"], ["risultati", "Risultati"], ["playoff", "Playoff"], ["coppa", "Coppa"], ["marcatori", "Marcatori"], ["sempre", "Di sempre"], ["calendario", "Calendario"], ["draft", "Draft"], ["club", "Club"]];
let sezioneLega = "classifica";
async function vistaLega(v) {
  v.innerHTML = `<div class="vuoto">Carico…</div>`;
  const [c, cal, cp] = await Promise.all([chiama("classifica"), chiama("calendario"), chiama("coppa")]);
  const ob = stato.obiettivo;
  const sezioni = {
    classifica: () => `<h3 style="margin-top:0">${c.finale ? "Classifica finale" : c.giornata ? `Giornata ${c.giornata} di ${c.giornate}` : "Classifica"}</h3>
      <div class="carta">${c.righe.length ? tabellaClassifica(c.righe, 0, ob) : '<span class="tenue">Il campionato non è ancora cominciato.</span>'}
        <p class="tenue piccolo">Tocca un club per vederne la rosa. In giallo la zona del tuo obiettivo.
          A parità di punti contano differenza reti, gol fatti, scontri diretti e infine il sorteggio.</p></div>
      ${cartaAndamento(c.giornata ? "Il tuo andamento" : "Il tuo andamento nell'ultima stagione", c.andamento, c.squadre, c.obiettivo)}`,
    coppa: () => {
      if (!cp.attiva) return `<div class="vuoto">${cp.ultima ? `L'ultima coppa l'ha vinta ${esc(cp.ultima)}.<br>` : ""}La coppa comincia con il campionato.</div>`;
      return `<div class="carta ${cp.vincitore ? "evidenza" : ""}">${cp.vincitore ? `<h2>${esc(cp.vincitore)} vince la coppa</h2>` : "<h2>Coppa della lega</h2>"}
          <p class="tenue piccolo">${statoCoppa(cp)}</p>
          <p class="tenue piccolo">Partita secca, in casa chi era più in basso nella stagione prima, finale in campo neutro;
            in parità due supplementari da 15 minuti, poi i rigori. Si gioca in settimana: ${cp.nomi.map((n, i) => `${n.toLowerCase()} dopo la giornata ${cp.giornate[i]}`).join(", ")}.</p></div>
        ${cp.turni.slice().reverse().map((t) => `<h3>${esc(t.nome)} · dopo la giornata ${t.giornata}</h3><div class="carta">${partiteCoppa(t.partite)}</div>`).join("")}`;
    },
    risultati: () => (c.ultima.length ? `<h3 style="margin-top:0">Giornata ${c.giornata}</h3><div class="carta">${partite(c.ultima)}</div>`
      : '<div class="vuoto">Nessuna giornata giocata</div>'),
    marcatori: () => (c.marcatori.length ? `<div class="carta">${tabellaAPezzi(
      `<tr><th>Giocatore</th><th class="club">Club</th><th>Gol</th><th>Ass</th></tr>`,
      c.marcatori.map((m) => `<tr data-giocatore="${esc(m.id)}"><td>${esc(m.nome)}</td><td class="club">${esc(m.club)}</td><td>${m.gol}</td><td>${m.ass}</td></tr>`),
      0, 15, "Mostra altri")}</div>` : '<div class="vuoto">Ancora nessun gol</div>'),
    calendario: () => {
      if (!cal.length) return '<div class="vuoto">Il calendario non è ancora pronto</div>';
      // Visibili le ultime 3 giocate e le prossime 10; le altre dietro il bottone
      const prossima = cal.findIndex((p) => !p.ris);
      const da = prossima < 0 ? Math.max(0, cal.length - 13) : Math.max(0, prossima - 3);
      return `<div class="carta">${tabellaAPezzi("", cal.map((p) => `<tr ${p.chiave ? `class="toccabile" data-partita="${esc(p.chiave)}"` : ""}><td>${p.g}</td><td class="club">${p.casa ? "in casa con" : "a casa di"} ${esc(p.avv)}</td><td>${p.ris || ""}</td></tr>`),
        da, da + 13, "Tutto il calendario")}</div>`;
    },
    club: () => `<div class="lista">${stato.club_tutti.map((k) => `<button class="voce ${k.n === stato.utente ? "mia" : ""}" data-club="${k.n}">${stemma(k.colori, k.nome)}<div class="corpo"><div class="nome">${esc(k.nome)}</div></div></button>`).join("")}</div>`,
  };
  const conPlayoff = Boolean((stato.regole_lega || {}).playoff);
  if (sezioneLega === "playoff" && !conPlayoff) sezioneLega = "classifica";
  const corpo = sezioneLega === "draft" ? await legaDraft() : sezioneLega === "sempre" ? legaSempre(await chiama("sempre"))
    : sezioneLega === "playoff" ? legaPlayoff(await chiama("playoff")) : sezioni[sezioneLega]();
  v.innerHTML = `<div class="filtri">${SEZIONI_LEGA.filter(([k]) => k !== "playoff" || conPlayoff).map(([k, t]) => `<button class="chip ${sezioneLega === k ? "attiva" : ""}" data-azione="sezione-lega" data-sezione="${k}">${t}</button>`).join("")}</div>
    ${corpo}`;
  if (sezioneLega === "draft") caricaTabellone().catch((e) => avviso(e.message));
}

// ------------------------------------------------------------ statistiche di sempre (Lega → Di sempre)
const SEZIONI_SEMPRE = [["albo", "Albo d'oro"], ["tabella", "Classifica"], ["giocatori", "Giocatori"], ["record", "Record"], ["tu", "La tua carriera"]];
const CATEGORIE_SEMPRE = [["gol", "Gol"], ["presenze", "Presenze"], ["assist", "Assist"], ["voto", "Voto medio"], ["coppa", "Gol in coppa"]];
let sezioneSempre = "albo";
let sempreGiocatori = { cat: "gol", chi: "tutti" };

const chipSempre = (azione, valore, testo, attiva) => `<button class="chip ${attiva ? "attiva" : ""}" data-azione="${azione}" data-valore="${valore}">${testo}</button>`;
const tuoi = (n) => n === stato.utente;

function sempreAlbo(s) {
  const titoli = s.titoli.filter((t) => t.campionati || t.coppe || t.primi || t.secondi || t.terzi);
  const po = s.con_playoff;   // LEG129: con i playoff il primo posto in campionato si conta a parte
  return `<h3 style="margin-top:0">Titoli</h3><div class="carta">
      <table><tr><th class="club">Club</th><th title="${po ? "Titoli di campione: con i playoff, chi li vince" : "Campionati vinti"}">${po ? "Titoli" : "Camp."}</th><th>Coppe</th>${po ? '<th title="Primo posto in campionato">1°</th>' : ""}<th>2°</th><th>3°</th></tr>
        ${titoli.map((t) => `<tr class="${tuoi(t.n) ? "mia" : ""}" data-club="${t.n}"><td class="club">${pallino(t.colori)}${esc(t.nome)}</td>
          <td><b>${t.campionati}</b></td><td>${t.coppe}</td>${po ? `<td>${t.primi}</td>` : ""}<td>${t.secondi}</td><td>${t.terzi}</td></tr>`).join("")}</table>
      <p class="tenue piccolo">${po ? "Titoli di campione (con i playoff li vince chi vince i playoff), coppe e piazzamenti in campionato" : "Campionati vinti, coppe e piazzamenti sul podio"} in ${s.stagioni} ${s.stagioni === 1 ? "stagione" : "stagioni"}. Tocca un club per la rosa.</p></div>
    <h3>Stagione per stagione</h3><div class="carta">${aPezzi(s.albo.map((a) => {
      const capo = a.capocannoniere;
      return `<div class="notizia"><small>S${a.stagione}</small><b class="${a.campione_n === stato.utente ? "t-verde" : ""}">${esc(a.campione)}</b> campione${a.playoff
          ? ` ai playoff${a.finalista_playoff ? `, in finale con ${esc(a.finalista_playoff)}` : ""}. In campionato 1° ${esc(a.primo)}${a.punti != null ? ` con ${a.punti} punti` : ""}`
          : `${a.punti != null ? ` con ${a.punti} punti` : ""}${a.secondo ? ` (2° ${esc(a.secondo)})` : ""}`}.
        ${a.coppa ? `Coppa a <b>${esc(a.coppa)}</b>${a.finalista ? ` in finale con ${esc(a.finalista)}` : ""}.` : ""}
        ${capo ? `Capocannoniere <a data-giocatore="${esc(capo.id)}">${esc(capo.nome)}</a> (${esc(capo.club)}), ${capo.gol} gol.` : ""}
        ${a.giocatore_anno ? `Giocatore dell'anno <a data-giocatore="${esc(a.giocatore_anno.id)}">${esc(a.giocatore_anno.nome)}</a> (${esc(a.giocatore_anno.club)}).` : ""}
        <span class="tenue piccolo">${esc(a.tu.club)}: ${a.tu.posizione}° (obiettivo ${a.tu.obiettivo[0]}°–${a.tu.obiettivo[1]}°).</span></div>`;
    }), 15, "Stagioni precedenti")}</div>`;
}

function sempreTabella(s) {
  return `<div class="carta">${tabellaClassifica(s.tabella)}
    <p class="tenue piccolo">La somma di tutte le stagioni concluse (${s.stagioni}): partite, vittorie, pareggi, sconfitte, gol e punti.
      La stagione in corso entra quando finisce. Tocca un club per la rosa.</p></div>
    <h3>Il miglior piazzamento di ogni club</h3><div class="carta">${aPezzi(s.tabella.slice().sort((a, b) => a.migliore - b.migliore || b.pt - a.pt)
      .map((t) => `<div class="notizia ${tuoi(t.n) ? "utente" : ""}"><small>${t.migliore}°</small>${esc(t.nome)} <span class="tenue piccolo">· ${t.stagioni} ${t.stagioni === 1 ? "stagione" : "stagioni"}</span></div>`), 10, "Tutti i club")}</div>`;
}

function sempreGiocatoriVista(s) {
  const { cat, chi } = sempreGiocatori;
  const lista = (s.giocatori[chi] || {})[cat] || [];
  const colonne = {
    gol: [["Gol", (g) => g.gol], ["Pres", (g) => g.pres]], presenze: [["Pres", (g) => g.pres], ["Gol", (g) => g.gol]],
    assist: [["Ass", (g) => g.ass], ["Pres", (g) => g.pres]], voto: [["Voto", (g) => num(g.voto)], ["Pres", (g) => g.pres]],
    coppa: [["Coppa", (g) => g.coppa], ["Camp", (g) => g.gol]],
  }[cat];
  const note = {
    voto: `Media dei voti partita per partita, con almeno ${s.min_presenze_voto} presenze.`,
    coppa: "Gol in coppa contati dalle stagioni giocate con questa versione dell'app; «Camp» sono i gol in campionato.",
  }[cat] || "";
  return `<div class="filtri">${CATEGORIE_SEMPRE.map(([k, t]) => chipSempre("sempre-categoria", k, t, cat === k)).join("")}</div>
    <div class="filtri">${chipSempre("sempre-chi", "tutti", "Tutta la lega", chi === "tutti")}${chipSempre("sempre-chi", "mio", "Solo con il tuo club", chi === "mio")}</div>
    <div class="carta">${lista.length ? tabellaAPezzi(
      `<tr><th>#</th><th class="club">Giocatore</th>${colonne.map(([t]) => `<th>${t}</th>`).join("")}</tr>`,
      lista.map((g, i) => `<tr data-giocatore="${esc(g.id)}"><td>${i + 1}</td><td class="club">${esc(g.nome)}${g.ritirato ? ' <span class="tenue piccolo">ritirato</span>' : ""}<br><span class="tenue piccolo">${posB(g.pos)} ${chi === "mio" ? "" : `${esc(g.club)} · `}${g.stagioni} ${g.stagioni === 1 ? "stagione" : "stagioni"}</span></td>
        <td><b>${colonne[0][1](g)}</b></td><td>${colonne[1][1](g)}</td></tr>`),
      0, 20, "Mostra altri") : '<div class="vuoto">Ancora nessuno</div>'}
      <p class="tenue piccolo">${chi === "mio" ? "Contano solo le stagioni giocate con il tuo club." : "Il club è quello in cui ha giocato di più."}
        Campionato di tutte le stagioni, comprese le partite della stagione in corso. ${note}</p></div>`;
}

function sempreRecord(s) {
  const r = s.record;
  const giocatore = (x) => `<tr data-giocatore="${esc(x.id)}"><td class="club">${esc(x.nome)}<br><span class="tenue piccolo">${esc(x.club)} · stagione ${x.stagione}</span></td><td><b>${x.v}</b></td></tr>`;
  const club = (x) => `<tr class="${tuoi(x.n) ? "mia" : ""}" data-club="${x.n}"><td class="club">${esc(x.nome)}<br><span class="tenue piccolo">stagione ${x.stagione} · ${x.posizione}° posto</span></td><td><b>${x.v}</b></td></tr>`;
  const partita = (x) => `<tr class="${tuoi(x.casa) || tuoi(x.ospite) ? "mia" : ""}"><td class="club">${esc(x.nc)} – ${esc(x.no)}<br><span class="tenue piccolo">stagione ${x.s} · ${esc(x.comp.toLowerCase())}, ${esc(x.quando)}${x.dts ? " · d.t.s." : ""}${x.rigori ? ` · ${x.rigori[0]}–${x.rigori[1]} ai rigori` : ""}</span></td><td><b>${x.gol[0]}–${x.gol[1]}</b></td></tr>`;
  const blocco = (titolo, righe, fn) => (righe.length ? `<h3>${titolo}</h3><div class="carta"><table>${righe.map(fn).join("")}</table></div>` : "");
  const tutto = blocco("Più gol in una stagione", r.gol_stagione, giocatore) + blocco("Più assist in una stagione", r.assist_stagione, giocatore)
    + blocco("Più punti in una stagione", r.punti_max, club) + blocco("Meno punti in una stagione", r.punti_min, club)
    + blocco("Più gol fatti in una stagione", r.attacco, club) + blocco("Meno gol subiti in una stagione", r.difesa, club)
    + blocco("Più vittorie in una stagione", r.vittorie, club)
    + blocco("Vittorie più larghe", r.scarto, partita) + blocco("Più gol in una partita", r.gol_partita, partita);
  return (tutto || '<div class="vuoto">I record arrivano con la prima stagione conclusa</div>')
    + `<p class="tenue piccolo">Record delle stagioni concluse, in campionato. Le partite da record (campionato e coppa) contano dalle stagioni giocate con questa versione dell'app. A parità resta chi l'ha fatto per primo.</p>`;
}

function sempreTu(s) {
  const t = s.tu;
  if (!t.stagioni) return '<div class="vuoto">La tua carriera si riempie con la prima stagione conclusa</div>';
  const migliori = (s.giocatori.mio.gol || []).slice(0, 5);
  return `<div class="carta evidenza"><h2>${t.stagioni} ${t.stagioni === 1 ? "stagione" : "stagioni"} da direttore sportivo</h2>
      <div class="cifre"><div class="cifra"><b>${t.campionati}</b><span>campionati vinti</span></div>
        <div class="cifra"><b>${t.coppe}</b><span>coppe vinte</span></div>
        <div class="cifra"><b>${t.migliore}°</b><span>miglior posto</span></div>
        <div class="cifra"><b>${num(t.media, 1)}</b><span>posto medio</span></div>
        <div class="cifra"><b>${t.obiettivi}/${t.stagioni}</b><span>obiettivi raggiunti</span></div>
        <div class="cifra"><b>${t.sopra}</b><span>sopra l'obiettivo</span></div></div>
      <p class="tenue piccolo">Peggior piazzamento ${t.peggiore}°${t.esoneri ? ` · esonerato ${t.esoneri} ${t.esoneri === 1 ? "volta" : "volte"}` : ""}.
        Club guidati: ${t.club.map((c) => `${esc(c.nome)} (${c.stagioni} ${c.stagioni === 1 ? "stagione" : "stagioni"})`).join(", ")}.</p></div>
    <h3>Le tue stagioni</h3><div class="carta">${aPezzi(s.albo.map((a) => {
      const esito = a.tu.posizione < a.tu.obiettivo[0] ? "sopra l'obiettivo" : a.tu.posizione > a.tu.obiettivo[1] ? "sotto l'obiettivo" : "obiettivo centrato";
      const trofei = [a.campione === a.tu.club ? "campione" : "", a.coppa === a.tu.club ? "coppa" : ""].filter(Boolean).join(" e ");
      return `<div class="notizia ${trofei ? "utente" : ""}"><small>S${a.stagione}</small>${esc(a.tu.club)}: <b>${a.tu.posizione}°</b> (obiettivo ${a.tu.obiettivo[0]}°–${a.tu.obiettivo[1]}°, ${esito})${trofei ? ` · ${trofei}` : ""}</div>`;
    }), 15, "Stagioni precedenti")}</div>
    ${migliori.length ? `<h3>I bomber del tuo club</h3><div class="carta"><table>${migliori.map((g) => `<tr data-giocatore="${esc(g.id)}"><td class="club">${esc(g.nome)}${g.ritirato ? ' <span class="tenue piccolo">ritirato</span>' : ""}</td><td>${g.pres} pres</td><td><b>${g.gol} gol</b></td></tr>`).join("")}</table>
      <div class="bottoni"><button class="bottone secondario piccolo" data-azione="sempre-tuoi">Tutte le classifiche del tuo club</button></div></div>` : ""}`;
}

function legaSempre(s) {
  const sotto = `<div class="filtri">${SEZIONI_SEMPRE.map(([k, t]) => chipSempre("sezione-sempre", k, t, sezioneSempre === k)).join("")}</div>`;
  if (!s.stagioni && !s.in_corso) return sotto + `<div class="vuoto">Le statistiche di sempre si riempiono giocando: albo d'oro, classifica di sempre,
    i giocatori con più gol, presenze e assist, i record e la tua carriera, stagione dopo stagione.</div>`;
  if (!s.stagioni && ["albo", "tabella", "record", "tu"].includes(sezioneSempre)) {
    return sotto + `<div class="vuoto">Questa parte si riempie quando finisce la prima stagione. Intanto in «Giocatori» trovi i numeri della stagione in corso.</div>`;
  }
  return sotto + { albo: sempreAlbo, tabella: sempreTabella, giocatori: sempreGiocatoriVista, record: sempreRecord, tu: sempreTu }[sezioneSempre](s);
}

// ------------------------------------------------------------ mercato (LEG125-LEG128)
const SEZIONI_MERCATO = [["cerca", "Cerca"], ["trattative", "Le mie trattative"], ["contratti", "Contratti"], ["movimenti", "Movimenti della lega"]];
let sezioneMercato = "cerca";
let filtroMercato = { ruolo: "", pos: "", eta_max: "", stima_min: "", club: "", prezzo_max: "", testo: "", ordine: "stima" };
let filtroMovimenti = { club: "", stagione: "", tipo: "" };
const RUOLI_TUTTI = ["Portiere", "Difensore", "Centrocampista", "Attaccante"];

function testaMercato() {
  const aperta = stato.finestra;
  return `<div class="carta ${aperta ? "evidenza" : ""}"><h2 style="margin-top:0">Mercato</h2>
      <p class="piccolo">${aperta ? `La finestra degli scambi è aperta${stato.fase === "meta_stagione" ? " (metà stagione)" : " (estate)"}: puoi trattare con gli altri club.`
        : "La finestra degli scambi è chiusa: si tratta in estate dopo il draft e a metà stagione. Ora puoi guardare e preparare."}</p></div>
    <div class="filtri">${SEZIONI_MERCATO.map(([k, n]) => `<button class="chip ${sezioneMercato === k ? "attiva" : ""}" data-azione="sezione-mercato" data-sezione="${k}">${n}</button>`).join("")}</div>`;
}

async function vistaMercato(v) {
  const sezioni = { cerca: mercatoCerca, trattative: mercatoTrattative, contratti: mercatoContratti, movimenti: mercatoMovimenti };
  v.innerHTML = testaMercato() + `<div id="mercato-corpo"><div class="vuoto">Carico…</div></div>`;
  try { await sezioni[sezioneMercato]($("#mercato-corpo")); } catch (e) { avviso(e.message); }
}

function mercatoCerca(box) {
  const f = filtroMercato;
  const opz = (valori, scelto, vuoto) => `<option value="">${vuoto}</option>` + valori.map(([v, n]) => `<option value="${v}" ${String(scelto) === String(v) ? "selected" : ""}>${esc(n)}</option>`).join("");
  box.innerHTML = `<div class="carta">
      <div class="riga-form"><label>Ruolo</label><select data-f="ruolo">${opz(RUOLI_TUTTI.map((r) => [r, r]), f.ruolo, "Tutti i ruoli")}</select></div>
      <div class="riga-form"><label>Posizione</label><select data-f="pos">${opz(POSIZIONI.map((p) => [p, p]), f.pos, "Tutte le posizioni")}</select></div>
      <div class="riga-form"><label>Club</label><select data-f="club">${opz(stato.club_tutti.filter((k) => k.n !== stato.utente).map((k) => [k.n, k.nome]), f.club, "Tutti gli altri club")}</select></div>
      <div class="riga-form"><label>Età massima</label><input data-f="eta_max" type="number" min="16" max="45" value="${esc(f.eta_max)}" placeholder="qualsiasi"></div>
      <div class="riga-form"><label>Stima minima</label><input data-f="stima_min" type="number" min="40" max="99" value="${esc(f.stima_min)}" placeholder="qualsiasi"></div>
      <div class="riga-form"><label>Prezzo massimo (crediti)</label><input data-f="prezzo_max" type="number" min="0" step="0.5" value="${esc(f.prezzo_max)}" placeholder="qualsiasi"></div>
      <div class="cerca"><input data-f="testo" placeholder="Cerca per nome" value="${esc(f.testo)}">
        <select data-f="ordine"><option value="stima" ${f.ordine === "stima" ? "selected" : ""}>Stima</option>
        <option value="prezzo" ${f.ordine === "prezzo" ? "selected" : ""}>Prezzo</option>
        <option value="eta" ${f.ordine === "eta" ? "selected" : ""}>Età</option></select></div>
      <p class="tenue piccolo">Stima secondo la tua conoscenza. Il prezzo di riferimento è indicativo: il club decide secondo le sue stime e i suoi bisogni.</p></div>
    <div id="mercato-elenco" class="lista"><div class="vuoto">Cerco…</div></div>`;
  let attesaTesto;
  box.querySelectorAll("[data-f]").forEach((el) => el.addEventListener(el.dataset.f === "testo" ? "input" : "change", () => {
    clearTimeout(attesaTesto);
    attesaTesto = setTimeout(() => { filtroMercato[el.dataset.f] = el.value; caricaMercato(); }, el.dataset.f === "testo" ? 250 : 0);
  }));
  return caricaMercato();
}

let richiestaMercato = 0;
async function caricaMercato() {
  const mia = ++richiestaMercato;
  const args = Object.fromEntries(Object.entries(filtroMercato).filter(([, x]) => x !== ""));
  const r = await chiama("mercato_cerca", args);
  const el = $("#mercato-elenco");
  if (mia !== richiestaMercato || !el) return;
  el.innerHTML = r.giocatori.length ? aPezzi(r.giocatori.map((g) => `<div class="voce toccabile" data-giocatore="${esc(g.id)}">${posB(g.pos)}
      <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}</div>
        <div class="dett">${esc(g.nome_club)} · ${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${num(g.stip)} × ${stagioni(g.anni)} · prezzo ~${num(g.prezzo, 1)} cr</div>
        ${g.bloc ? '<div class="etichette-voce"><span class="etichetta">non scambiabile ora</span></div>' : ""}</div>
      <div class="valore">${g.min}–${g.max}<small>stima</small>
        ${r.finestra && !g.bloc ? `<button class="bottone piccolo" data-azione="tratta" data-n="${g.club}" data-id="${esc(g.id)}">Tratta</button>` : ""}</div></div>`), 25)
    + (r.totale > r.giocatori.length ? `<p class="tenue piccolo centro">Primi ${r.giocatori.length} di ${r.totale}: usa i filtri.</p>` : "")
    : `<div class="vuoto">Nessun giocatore con questi filtri</div>`;
}

async function mercatoTrattative(box) {
  if (!stato.finestra || !stato.scambi) {
    box.innerHTML = `<div class="vuoto">Nessuna finestra aperta: le trattative si fanno in estate dopo il draft e a metà stagione.
      Intanto puoi cercare i giocatori e vedere i movimenti della lega.</div>`;
    return;
  }
  box.innerHTML = bloccoScambi();
  return caricaScambio();
}

async function mercatoContratti(box) {
  const c = await chiama("contratti");
  box.innerHTML = `<div class="carta"><h3 style="margin-top:0">Rinnovi anticipati</h3>
      <p class="piccolo">Monte ingaggi ${num(c.monte)}${c.tetto == null ? " · nessun tetto" : ` · tetto ${num(c.tetto)}`}</p>
      <p class="tenue piccolo">${c.aperto ? "Puoi rinnovare adesso" : "Si rinnova in anticipo in estate e a metà stagione"} chi ha firmato un contratto di almeno 2 stagioni e non è in scadenza.
      Il nuovo contratto vale da subito: stipendio di mercato (mai meno di quello attuale) e durata secondo l'età. Deve entrare nel tetto.
      Un esordiente che rinnova perde opzione e prelazione.</p></div>
    <div class="lista">${c.giocatori.map((g) => `<div class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
      <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}${g.esord ? '<span class="etichetta">esordiente</span>' : ""}</div>
        <div class="dett">${g.eta} anni · ${num(g.stip)} × ${stagioni(g.anni)}${g.durata ? ` (firmato per ${g.durata})` : ""}
          ${g.nuovo ? ` · nuovo: <b>${num(g.nuovo.stipendio)} × ${stagioni(g.nuovo.anni)}</b>${g.nuovo.entra ? "" : ' <span class="t-rossa">fuori dal tetto</span>'}` : g.motivo ? ` · <span class="tenue">${esc(g.motivo)}</span>` : ""}</div></div>
      <div class="valore">${g.min}–${g.max}<small>stima</small>
        ${c.aperto && g.nuovo && g.nuovo.entra ? `<button class="bottone piccolo" data-azione="rinnova-anticipato" data-id="${esc(g.id)}">Rinnova</button>` : ""}</div></div>`).join("")}</div>`;
}

const NOMI_MOVIMENTI = { scambio: "Scambio", acquisto: "Acquisto", firma: "Firma da svincolato", rinnovo: "Rinnovo anticipato" };
async function mercatoMovimenti(box) {
  const f = filtroMovimenti;
  const args = Object.fromEntries(Object.entries(f).filter(([, x]) => x !== ""));
  const m = await chiama("movimenti", args);
  const opz = (valori, scelto, vuoto) => `<option value="">${vuoto}</option>` + valori.map(([v, n]) => `<option value="${v}" ${String(scelto) === String(v) ? "selected" : ""}>${esc(n)}</option>`).join("");
  const riga = (x) => {
    const testa = `<span class="tenue">S${x.s} · ${x.f} ·</span> <b>${NOMI_MOVIMENTI[x.tipo]}</b>`;
    if (x.tipo === "scambio" || x.tipo === "acquisto") {
      return `<div class="piccolo movimento">${testa}<br>${esc(x.club[0])} cede ${esc(x.cede[0])}; ${esc(x.club[1])} cede ${esc(x.cede[1])}.</div>`;
    }
    return `<div class="piccolo movimento">${testa} · ${esc(x.club[0])}<br>${esc(x.testo)}${x.da ? ` <span class="tenue">(prima: ${esc(x.da)})</span>` : ""}.</div>`;
  };
  box.innerHTML = `<div class="carta">
      <div class="riga-form"><label>Club</label><select data-m="club">${opz(stato.club_tutti.map((k) => [k.n, k.nome]), f.club, "Tutti i club")}</select></div>
      <div class="riga-form"><label>Stagione</label><select data-m="stagione">${opz(m.stagioni.map((s) => [s, `Stagione ${s}`]), f.stagione, "Tutte le stagioni")}</select></div>
      <div class="riga-form"><label>Tipo</label><select data-m="tipo">${opz(Object.entries(NOMI_MOVIMENTI), f.tipo, "Tutti")}</select></div>
      <p class="tenue piccolo">Scambi e acquisti tra club, firme degli svincolati e rinnovi anticipati. La stagione è quella in cui il movimento vale: le operazioni d'estate contano per la stagione che comincia.</p></div>
    <div class="carta">${m.movimenti.length ? aPezzi(m.movimenti.map(riga), 40, "Movimenti precedenti") : '<span class="tenue">Nessun movimento</span>'}</div>`;
  box.querySelectorAll("[data-m]").forEach((el) => el.addEventListener("change", () => {
    filtroMovimenti[el.dataset.m] = el.value;
    mercatoMovimenti(box).catch((e) => avviso(e.message));
  }));
}

// La classe del prossimo draft e l'ultimo tabellone (LEG124, LEG123)
async function legaDraft() {
  const [pc, tb] = await Promise.all([chiama("prossima_classe"), chiama("tabellone_draft")]);
  return `<div class="carta"><h3 style="margin-top:0">Prossimo draft</h3>
      <p class="tenue piccolo">${pc.totale ? `${pc.totale} giocatori: la classe si forma a inizio stagione, con l'età che avranno al draft.
        Le stime sono larghe: al draft gli osservatori le restringono. Gli altri club ne sanno quanto te.` : "La classe del prossimo draft si conosce a inizio stagione."}</p></div>
    ${pc.totale ? `<div class="lista">${aPezzi(pc.giocatori.map((g) => voceGiocatore(g)), 20)}</div>` : ""}
    ${tb ? `<h3>Tabellone ${tb.tipo === "iniziale" ? "del draft iniziale" : `del draft della stagione ${tb.stagione}`}</h3><div id="tabellone"></div>` : ""}`;
}

let vistaStoria = false;
let storiaVista = [];   // le stagioni della Storia, per riaprirne il riepilogo
async function vistaNotizie(v) {
  if (vistaStoria) {
    const storia = storiaVista = await chiama("storia");
    v.innerHTML = `<div class="filtri"><button class="chip" data-azione="notizie">Notizie</button><button class="chip attiva">Storia</button></div>
      ${storia.length ? `<p class="tenue piccolo">Tocca una stagione per rivederla: premi, squadra della stagione, andamento e classifica.</p>` : ""}
      ${storia.length ? storia.map((r, i) => [r, i]).reverse().map(([r, i]) => `<div class="carta toccabile stagione-storia" data-azione="rivedi-stagione" data-i="${i}"><b>Stagione ${r.stagione}</b> · campione ${esc(r.campione)}${r.coppa ? ` · coppa ${esc(r.coppa)}` : ""}<br>
        <span class="tenue piccolo">${esc(r.utente.club)}: ${r.utente.posizione}° (obiettivo ${r.utente.obiettivo[0]}°–${r.utente.obiettivo[1]}°),
        fiducia ${r.utente.fiducia_prima} → ${r.utente.fiducia_dopo}, tecnico ${esc(r.utente.tecnico)}${r.utente.coppa ? `, coppa: ${esc(r.utente.coppa)}` : ""}.
        Capocannoniere: ${r.marcatori[0] ? `${esc(r.marcatori[0].nome)} (${r.marcatori[0].gol})` : "—"}${r.premi && r.premi.giocatore ? `. Giocatore dell'anno: ${esc(r.premi.giocatore.nome)}` : ""}</span></div>`).join("") : '<div class="vuoto">Nessuna stagione conclusa</div>'}
      <div class="bottoni"><button class="bottone secondario" data-azione="menu">Menu iniziale</button></div>`;
    return;
  }
  const notizie = await chiama("notizie");
  v.innerHTML = `<div class="filtri"><button class="chip attiva">Notizie</button><button class="chip" data-azione="storia">Storia</button></div>
    <div class="carta">${aPezzi(notizie.map((n) => `<div class="notizia ${n.k === "utente" ? "utente" : ""}"><small>S${n.s}</small>${esc(n.t)}</div>`), 25, "Notizie precedenti") || '<div class="vuoto">Nessuna notizia</div>'}</div>
    <div class="bottoni"><button class="bottone secondario" data-azione="menu">Menu iniziale</button></div>`;
}

// ------------------------------------------------------------ schede
function barre(voci, max = 100) {
  return `<div class="barre">${voci.map(([n, v]) => `<div class="barra-v"><span>${esc(n)}</span><div class="traccia"><div style="width:${Math.max(2, (v / max) * 100)}%"></div></div><b>${v}</b></div>`).join("")}</div>`;
}

// Scheda di una partita giocata: statistiche, minuti e voti di ogni giocatore, cronaca
const ICONE_EVENTO = { gol: "⚽", giallo: '<span class="cartellino"></span>', rosso: '<span class="cartellino rosso"></span>',
  infortunio: '<span class="croce">✚</span>', cambio: '<span class="cambio">⇄</span>' };
async function mostraPartita(chiave) {
  let p;
  try { p = await chiama("partita", { chiave }); } catch (e) { return avviso(e.message); }
  const [A, B] = p.squadre;
  const [sa, sb] = p.stat;
  const rigaStat = (nome, a, b, testo = (x) => x) => {
    const tot = a + b || 1;
    return `<div class="stat-riga"><b>${testo(a)}</b><span>${nome}</span><b>${testo(b)}</b>
      <div class="stat-barra"><div style="width:${(100 * a) / tot}%;background:${A.colori[0]}"></div><div style="width:${(100 * b) / tot}%;background:${B.colori[0]}"></div></div></div>`;
  };
  const voto = (v) => (v == null ? '<span class="tenue">s.v.</span>' : `<span class="voto ${v >= 7 ? "alto" : v <= 5.5 ? "basso" : ""}">${num(v, 1)}</span>`);
  const icone = (g) => [
    g.gol ? `⚽${g.gol > 1 ? "×" + g.gol : ""}` : "",
    g.ass ? `<span class="tenue">ass${g.ass > 1 ? "×" + g.ass : ""}</span>` : "",
    g.gialli && !g.rosso ? ICONE_EVENTO.giallo : "", g.gialli > 1 || g.rosso ? ICONE_EVENTO.rosso : "",
    g.inf ? ICONE_EVENTO.infortunio : "", g.titolare ? "" : `<span class="tenue">↑${g.entrato}'</span>`,
  ].filter(Boolean).join(" ");
  const voti = (s) => {
    const righe = s.giocatori.map((g) => `<tr data-giocatore="${esc(g.id)}" class="${g.titolare ? "" : "riserva"}"><td>${posB(g.posto)}</td>
      <td class="club">${esc(g.nome)}</td><td class="icone">${icone(g)}</td><td>${g.min}'</td><td>${voto(g.voto)}</td></tr>`);
    return `<h3>${stemma(s.colori, s.nome)} ${esc(s.nome)}</h3><div class="carta"><table>
      <tr><th></th><th class="club">Giocatore</th><th></th><th>Min</th><th>Voto</th></tr>${righe.join("")}</table></div>`;
  };
  const eventi = p.eventi.map((e) => `<div class="evento lato${e.lato}"><span class="minuto">${e.min}'</span>
      <span class="segno" style="background:${p.squadre[e.lato].colori[0]}"></span>${ICONE_EVENTO[e.tipo] || ""} <span>${esc(e.testo)}</span></div>`).join("");
  const utente = (s) => (s.n === p.utente ? "mia" : "");
  apriFoglio(`<p class="tenue piccolo" style="margin:0 0 6px">${esc(p.titolo)}</p>
    <div class="tabellino"><div class="${utente(A)}">${stemma(A.colori, A.nome)}<span>${esc(A.nome)}</span></div>
      <div class="punteggio">${p.gol[0]}–${p.gol[1]}</div>
      <div class="${utente(B)}">${stemma(B.colori, B.nome)}<span>${esc(B.nome)}</span></div></div>
    ${p.approcci ? `<p class="centro tenue piccolo">Approccio: ${p.approcci.map((x, k) => `${esc(p.squadre[k].nome)} ${APPROCCI[x]}${p.priorita && p.priorita[k] !== "normale" ? ` (priorità ${PRIORITA[p.priorita[k]][0].toLowerCase()})` : ""}`).join(" · ")}</p>` : ""}
    ${dopo90(p) ? `<p class="centro tenue">${p.dts ? "Dopo i tempi supplementari" + (p.rigori ? ", " : "") : ""}${p.rigori ? `${p.rigori[0]}–${p.rigori[1]} ai rigori` : ""}</p>` : ""}
    <div class="carta">${rigaStat("Possesso", sa.possesso, sb.possesso, (x) => x + "%")}${rigaStat("Tiri", sa.tiri, sb.tiri)}
      ${rigaStat("In porta", sa.in_porta, sb.in_porta)}${rigaStat("Gol attesi", sa.xg, sb.xg, (x) => num(x, 1))}
      ${rigaStat("Calci d'angolo", sa.corner, sb.corner)}${rigaStat("Falli", sa.falli, sb.falli)}
      ${rigaStat("Ammonizioni", sa.gialli, sb.gialli)}${sa.rossi + sb.rossi ? rigaStat("Espulsioni", sa.rossi, sb.rossi) : ""}</div>
    ${voti(A)}${voti(B)}
    <p class="tenue piccolo">Voto da 3 a 10, solo per chi ha giocato almeno 20 minuti (s.v. = senza voto). Tocca un giocatore per la sua scheda.</p>
    <h3>Cronaca</h3><div class="carta">${eventi || '<span class="tenue">Nessun evento</span>'}</div>`);
}

function schedaIntesa(i, adatta) {
  const chi = i.tuo ? "il tuo tecnico" : esc(i.tecnico);
  const totale = i.valore + i.ruolo;
  return `<div class="carta"><h3 style="margin-top:0">Intesa con ${chi}</h3>
    <p style="margin:0 0 6px">${intesaB(totale)} <b>${giudizioIntesa(totale)}</b>: ${segno(totale)} punti di valore in ogni partita</p>
    ${i.posto ? `<p class="piccolo" style="margin:0">Gioca ${esc(i.posto)}${i.compito ? ` come ${esc(i.compito.toLowerCase())}` : ""}${i.ruolo ? ` · fuori ruolo ${segno(i.ruolo, 0)}` : ""} · stile ${segno(i.valore)}</p>`
      : `<p class="piccolo tenue" style="margin:0">Nel suo ruolo, con lo stile ${i.tuo ? "del tuo tecnico" : "di " + esc(i.tecnico)}.</p>`}
    ${i.contrasti.length ? `<div class="piccolo" style="margin-top:6px">${i.contrasti.map(([n, vuole, lui]) => `<div>${esc(n)}: il tecnico chiede di <b>${esc(vuole)}</b>, lui tende a ${esc(lui)}</div>`).join("")}</div>` : ""}
    ${adatta && adatta.length ? `<p class="piccolo" style="margin:6px 0 0">Si sta adattando al tecnico: ${adatta.map(([n, verso, p]) => `${esc(n.toLowerCase())}, più <b>${esc(verso)}</b> (+${p})`).join("; ")}</p>` : ""}
    ${i.mandato > 0 ? `<p class="tenue piccolo" style="margin:6px 0 0">Il mandato chiede al tecnico cose lontane dalla sua filosofia: ${segno(-i.mandato, 2)} a tutti.</p>` : ""}
    <p class="tenue piccolo" style="margin:6px 0 0">Conta lo scarto tra le tendenze del giocatore e quanto chiede il tecnico; un tecnico che comunica bene ed è flessibile lo riduce, un giocatore disciplinato lo sente meno, e cala con la familiarità con il sistema${i.familiarita != null ? ` (ora ${i.familiarita}/100)` : ""}. Giocando, le tendenze si spostano piano verso le richieste del tecnico, fino a 15 punti, più in fretta nei giovani e con un tecnico che insegna bene la tattica.</p></div>`;
}

function schedaCompagni(c, mio) {
  const voce = ([id, nome, v]) => `<span class="toccabile" data-giocatore="${esc(id)}">${esc(nome)} <b>${v}</b></span>`;
  const migliori = new Set(c.migliori.map((x) => x[0]));
  const peggiori = c.peggiori.filter((x) => !migliori.has(x[0]) && x[2] < c.migliori[c.migliori.length - 1][2]);
  const ultimo = (c.peggiori.length ? c.peggiori[0] : c.migliori[c.migliori.length - 1]) || [0, "", 0];
  const uguali = !c.migliori.length || c.migliori[0][2] === ultimo[2];
  return `<div class="carta"><h3 style="margin-top:0">Intesa con i compagni</h3>
    <p style="margin:0 0 6px"><b>${c.media}/100</b> in media, ${giudizioCompagni(c.media)}</p>
    ${!uguali && c.migliori.length ? `<div class="piccolo">Si intende meglio con ${c.migliori.map(voce).join(", ")}</div>` : ""}
    ${!uguali && peggiori.length ? `<div class="piccolo">Meno con ${peggiori.map(voce).join(", ")}</div>` : ""}
    ${uguali ? `<div class="piccolo tenue">Nessun legame particolare per ora: con tutti è allo stesso punto.</div>` : ""}
    ${c.familiarita != null ? `<p class="piccolo" style="margin:6px 0 0">Familiarità con il sistema ${mio ? "del tuo tecnico" : "di " + esc(c.tecnico)}: <b>${c.familiarita}/100</b></p>` : ""}
    <p class="tenue piccolo" style="margin:6px 0 0">L'intesa cresce ogni settimana passata insieme, di più giocando vicini in campo; parte da 20 (30 tra connazionali). In partita conta quella con i compagni vicini: fino a ±1,5 punti nel gioco di squadra.</p></div>`;
}

// Posizione in campo (come nel mockup "Campo chiaro"): campo orizzontale, la squadra attacca verso destra,
// quindi la fascia sinistra sta in alto. Pallino pieno = ruolo principale, cerchio vuoto = ruoli secondari.
// Terzini e ali stanno sulla fascia del piede (sinistro in alto, destro in basso); ambidestri o piede ignoto: tutte e due.
const PUNTI_CAMPO = { POR: [10], DC: [25], TER: [29, true], MED: [41], CC: [52], TRQ: [65], ALA: [77, true], ATT: [86] };
const PIEDI = { D: "destro", S: "sinistro", A: "ambidestro" };
function campoPosizione(pos, sec, piede) {
  const punti = (p) => {
    const [x, fascia] = PUNTI_CAMPO[p] || [];
    if (x == null) return [];
    if (!fascia) return [[x, 32]];
    return piede === "S" ? [[x, 12]] : piede === "D" ? [[x, 52]] : [[x, 12], [x, 52]];
  };
  const pallini = [
    ...sec.flatMap(punti).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="4.6" fill="none" stroke="#fff" stroke-width="1.6"/>`),
    ...punti(pos).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="6" fill="#fff"/>`),
  ].join("");
  const nomi = [pos, ...sec].map((p) => (RUOLI_ESTESI[p] || p).toLowerCase());
  const titolo = `Posizione in campo: ${nomi[0]}${nomi.length > 1 ? ", anche " + nomi.slice(1).join(", ") : ""}`;
  return `<svg class="campo-mini" viewBox="0 0 100 64" role="img" aria-label="${esc(titolo)}"><title>${esc(titolo)}</title>
    <g fill="none" stroke="rgba(255,255,255,.45)" stroke-width="1.2"><rect x="3" y="3" width="94" height="58" rx="2"/>
    <path d="M50 3v58"/><circle cx="50" cy="32" r="9"/><path d="M97 18h-14v28h14M3 18h14v28H3"/></g>${pallini}</svg>`;
}
const RUOLI_ESTESI = { POR: "Portiere", DC: "Difensore centrale", TER: "Terzino", MED: "Mediano", CC: "Centrocampista",
  TRQ: "Trequartista", ALA: "Ala", ATT: "Attaccante" };

async function mostraGiocatore(id) {
  let g;
  try { g = await chiama("scheda", { id }); } catch (e) { return avviso(e.message); }
  const f = stato.fase;
  const mio = g.club === stato.utente;
  const turno = (f === "draft_iniziale" || f === "draft") && g.club == null;
  const ammesso = turno && stato.draft.ammessi.includes(g.ruolo);
  const azioni = [];
  if (turno) azioni.push(`<button class="bottone" data-azione="scegli" data-id="${esc(g.id)}" ${ammesso ? "" : "disabled"}>${ammesso ? "Sceglilo" : "Ruolo non ammesso ora"}</button>`);
  if (!mio && g.con < 100 && ["draft_iniziale", "draft", "svincolati", "completamento"].includes(f))
    azioni.push(`<button class="bottone secondario" data-azione="osserva" data-id="${esc(g.id)}" ${stato.incarichi > 0 ? "" : "disabled"}>Osserva (${stato.incarichi})</button>`);
  if (f === "completamento" && g.club == null) azioni.push(`<button class="bottone" data-azione="firma-minimo" data-id="${esc(g.id)}">Firma al minimo (1 stagione)</button>`);
  const candidato = mio && stato.allenamento ? stato.allenamento.candidati.find((c) => c.id === g.id) : null;
  if (g.piano && stato.allenamento) azioni.push(`<button class="bottone secondario" data-azione="togli-piano" data-id="${esc(g.id)}">Togli il piano</button>`);
  else if (candidato) azioni.push(`<button class="bottone secondario" data-azione="piano-giocatore" data-id="${esc(g.id)}">Piano di allenamento</button>`);
  if (mio && ["rinnovi", "draft", "svincolati", "completamento"].includes(f)) azioni.push(`<button class="bottone pericolo" data-azione="taglia" data-id="${esc(g.id)}">Taglia</button>`);
  const offerta = f === "svincolati" && g.club == null ? `<div class="carta"><h3 style="margin-top:0">Offerta</h3>
      <p class="tenue piccolo">Richiesta stimata ~${num(g.richiesta)} crediti · contratto di ${g.durata} stagion${g.durata === 1 ? "e" : "i"}${stato.spazio == null ? "" : ` · spazio ${num(stato.spazio)}`}</p>
      <div class="cerca"><input id="offerta" type="number" min="0.3" step="0.05" value="${(g.offerta || g.richiesta).toFixed(2)}">
      <button class="bottone" data-azione="offri" data-id="${esc(g.id)}">Offri</button>
      ${g.offerta ? `<button class="bottone secondario" data-azione="ritira" data-id="${esc(g.id)}">Ritira</button>` : ""}</div></div>` : "";
  const giornate = (n) => `${n} giornat${n === 1 ? "a" : "e"}`;
  const sal = (g.inf ? `<span class="etichetta rossa">infortunio ${esc(g.inf[0])}: ${g.inf[1] === g.inf[2] ? g.inf[1] : g.inf[1] + "–" + g.inf[2]} giornate</span>` : "")
    + (g.squal ? `<span class="etichetta rossa">squalificato in campionato: ${giornate(g.squal)}</span>` : "")
    + (g.squal_coppa ? `<span class="etichetta rossa">squalificato in coppa: ${giornate(g.squal_coppa)}</span>` : "")
    + (g.diff ? `<span class="etichetta gialla">diffidato: al prossimo giallo salta una giornata</span>` : "");
  const fisico = [g.piede ? "piede " + esc(PIEDI[g.piede] || g.piede) : "", g.altezza ? g.altezza + " cm" : ""].filter(Boolean).join(" · ");
  apriFoglio(`<div class="testa-giocatore">${campoPosizione(g.pos, g.sec, g.piede)}
    <h2>${esc(g.nome)} ${fasciaB(g.fascia)}</h2>
    <div class="ruoli">${posB(g.pos)} <b>${esc(g.nome_pos)}</b>${g.sec.length ? ` <span class="tenue">anche</span> ${g.sec.map(posB).join(" ")}` : ""}</div>
    <p class="tenue piccolo">${g.eta} anni · ${esc(g.naz || "—")}${g.anno ? " · nato nel " + g.anno : ""}${fisico ? "<br>" + fisico : ""}</p>
    ${sal || g.piano ? `<p class="etichette">${sal}${g.piano ? `<span class="etichetta">piano: ${esc(g.piano)}</span>` : ""}</p>` : ""}</div>
    <div class="carta"><div style="display:flex;justify-content:space-between;align-items:end"><div>
        <div class="stima-grande">${g.min}–${g.max}</div><div class="tenue piccolo">valore stimato oggi</div></div>
        <div class="destra piccolo">tra 3 stagioni<br><b>${g.futuro.prudente} · ${g.futuro.probabile} · ${g.futuro.ottimista}</b><br><span class="tenue">prudente · probabile · ottimista</span></div></div>
      <div class="conoscenza"><div style="width:${g.con}%"></div></div><div class="tenue piccolo">Conoscenza ${g.con}/100: più conosci un giocatore, più la stima è stretta.</div></div>
    ${azioni.length ? `<div class="bottoni">${azioni.join("")}</div>` : ""}${offerta}
    ${g.intesa ? schedaIntesa(g.intesa, g.adattamento) : ""}
    ${g.compagni ? schedaCompagni(g.compagni, mio) : ""}
    ${g.club != null ? `<p class="piccolo">${esc(stato.club_tutti[g.club].nome)} · contratto ${num(g.stip)} crediti per ${g.anni} stagion${g.anni === 1 ? "e" : "i"}${g.prezzo != null && !mio ? ` · prezzo di riferimento ~${num(g.prezzo, 1)} crediti di cassa` : ""}${g.esord ? " · esordiente" + (g.opz ? " con opzione" : "") : ""}${g.cond != null ? ` · condizione ${g.cond}` : ""}${g.ritmo != null ? ` · ritmo partita ${g.ritmo}` : ""}</p>` : ""}
    ${g.pres != null ? `<div class="cifre"><div class="cifra"><b>${g.pres}</b><span>presenze</span></div><div class="cifra"><b>${g.gol}</b><span>gol</span></div><div class="cifra"><b>${g.ass}</b><span>assist</span></div><div class="cifra"><b>${g.voto ? num(g.voto, 2) : "–"}</b><span>voto medio</span></div></div>` : ""}
    ${g.premi && g.premi.length ? `<h3>Premi</h3><p class="etichette">${premiRaggruppati(g.premi)}</p>` : ""}
    ${g.aree ? `<h3>Aree (stima)</h3>${barre(g.aree)}` : ""}
    ${g.capacita ? `<h3>Capacità (stima)</h3>${barre(g.capacita)}` : g.aree ? `<p class="tenue piccolo">Le singole capacità si vedono con una conoscenza di almeno 60.</p>` : ""}
    ${g.tendenze ? `<h3>Tendenze</h3>${g.tendenze.length ? g.tendenze.map(([n, t, forte]) => `<div class="piccolo">${esc(n)}: <b>${esc(t)}</b>${forte ? ' <span class="etichetta">marcata</span>' : ""}</div>`).join("") : '<span class="tenue piccolo">Nessuna tendenza marcata</span>'}` : `<p class="tenue piccolo">Le tendenze si scoprono con una conoscenza di almeno 40.</p>`}
    ${g.carriera.length ? `<h3>Carriera nella lega</h3><table><tr><th>Stag.</th><th class="club">Club</th><th>Pres</th><th>Gol</th><th>Ass</th><th>Voto</th></tr>
      ${g.carriera.map(([s, c, p, , gol, a, v]) => `<tr><td>${s}</td><td class="club">${esc(c)}</td><td>${p}</td><td>${gol}</td><td>${a}</td><td>${v ? num(v, 2) : "–"}</td></tr>`).join("")}</table>` : ""}
    ${g.storia_inf && g.storia_inf.length ? `<h3>Infortuni</h3>${g.storia_inf.slice().reverse().map(([s, d, , a, b, ric]) =>
      `<div class="piccolo">Stagione ${s}: ${esc(d)}, ${a === b ? giornate(a) : a + "–" + b + " giornate"}${ric ? ' <span class="etichetta rossa">ricaduta</span>' : ""}</div>`).join("")}` : ""}`);
}

// "Giocatore dell'anno · S1, S3": un'etichetta per premio, con le stagioni
function premiRaggruppati(premi) {
  const per = new Map();
  for (const [s, nome] of premi) per.set(nome, [...(per.get(nome) || []), s]);
  return [...per].map(([nome, ss]) => `<span class="etichetta premio">${esc(nome)} · ${ss.map((s) => "S" + s).join(", ")}</span>`).join("");
}

function mostraTecnico(id) {
  const t = (window._tecnici || {})[id] || (stato.tecnico && stato.tecnico.id === id ? stato.tecnico : null);
  if (!t) return chiama("tecnico", { id }).then((x) => { (window._tecnici = window._tecnici || {})[id] = x; mostraTecnico(id); }).catch((e) => avviso(e.message));
  const libero = t.club == null;
  const puo = libero && ["tecnico_iniziale", "tecnico", "meta_stagione"].includes(stato.fase);
  apriFoglio(`<h2>${esc(t.nome)} ${fasciaB(t.fascia)}</h2>
    <p class="tenue">${t.eta} anni · ${esc(t.naz || "—")}${t.periodo ? " · scheda: " + esc(t.periodo) : ""}${t.ex ? " · ex calciatore della lega" : ""}${t.generato ? " · tecnico nuovo" : ""}</p>
    ${t.premi && t.premi.length ? `<p class="etichette">${premiRaggruppati(t.premi.map((s) => [s, "Tecnico dell'anno"]))}</p>` : ""}
    ${t.stile ? `<p class="piccolo">${esc(t.stile)}</p>` : ""}
    <div class="cifre"><div class="cifra"><b>${num(t.indice, 1)}</b><span>indice</span></div><div class="cifra"><b>${esc(t.modulo)}</b><span>modulo</span></div>
      <div class="cifra"><b>${esc(t.marcatura || "–")}</b><span>marcatura</span></div>
      <div class="cifra"><b>${t.contratto ? num(t.contratto[0]) : num(t.prezzo)}</b><span>${t.contratto ? `crediti a stagione · ${stagioni(t.contratto[1])}` : "stipendio a stagione"}</span></div></div>
    ${t.contratto && t.uscita ? `<p class="tenue piccolo">Esonerarlo ora costa ${num(t.uscita)} crediti (metà degli stipendi che restano).</p>` : ""}
    ${puo ? `<p class="tenue piccolo">Contratto di ${stagioni(durata)}${stato.fase === "meta_stagione" ? ": per questa stagione paghi metà stipendio" : ""}. Cassa da spendere: ${num(stato.cassa.disponibile, 1)} crediti.</p>
      <div class="bottoni"><button class="bottone" data-azione="scegli-tecnico" data-id="${esc(t.id)}">${stato.fase === "meta_stagione" ? "Esonera e chiama " : "Scegli "}${esc(t.nome)}</button></div>` : ""}
    <h3>Filosofia</h3><div class="barre">${t.filosofia.map(([n, v, b, a]) => `<div class="barra-v filo"><span>${esc(n)}</span><div class="traccia"><div style="left:calc(${v}% - 2px)"></div></div><b>${v}</b></div>
      <div class="estremi"><span>${esc(b)}</span><span>${esc(a)}</span></div>`).join("")}</div>
    <h3>Competenze</h3>${barre(t.competenze)}
    <h3>Gestione</h3>${barre([["Preferenza per i giovani", t.giovani], ["Rotazione", t.rotazione]])}
    ${t.compiti.length ? `<p class="tenue piccolo">Compiti preferiti: ${t.compiti.map(esc).join(", ")}</p>` : ""}`);
}

// ------------------------------------------------------------ azioni
async function eseguiAzione(nome, el) {
  const id = el.dataset.id;
  switch (nome) {
    case "nuova": return nuovaCarriera();
    case "carica": return caricaCarriera(Number(el.dataset.slot || 1));
    case "esporta": return esporta(el.dataset.slot ? Number(el.dataset.slot) : slotAttivo);
    case "importa": return importa(Number(el.dataset.slot || 1));
    case "elimina-carriera": return eliminaCarriera(Number(el.dataset.slot));
    case "menu": chiudiFoglio(); return vistaIniziale(await chiama("info").catch(() => salvataggi));
    case "filtro-pos": filtro.pos = el.dataset.pos; document.querySelectorAll('[data-azione="filtro-pos"]').forEach((b) => b.classList.toggle("attiva", b === el)); return caricaElenco();
    case "scegli-tecnico": return azione("scegli_tecnico", { id, anni: durata }, "Il tecnico firma…");
    case "durata": { durata = Number(el.dataset.anni); const y = window.scrollY; disegna(); return window.scrollTo(0, y); }
    case "rinnova-contratto": return azione("rinnova_contratto", { chi: el.dataset.chi, anni: Number(el.dataset.anni) }, null);
    case "tieni-tecnico": return azione("tieni_tecnico");
    case "scegli-staff": return azione("scegli_staff", { id, anni: durata }, null);
    case "conferma-staff": return azione("conferma_staff", {}, "Le altre squadre scelgono lo staff…");
    case "staff-migliori": {
      // la cassa da spendere divisa in parti uguali tra i ruoli ancora vuoti; per ognuno il migliore che ci sta
      for (const [r] of RUOLI_STAFF) {
        if (!(r in stato.staff) || stato.staff[r] || !(stato.staff_liberi[r] || []).length) continue;
        const vuoti = RUOLI_STAFF.filter(([q]) => q in stato.staff && !stato.staff[q]).length;
        const liberi = stato.staff_liberi[r];
        const quota = stato.cassa.disponibile / vuoti;
        const p = liberi.find((x) => x.prezzo <= quota + 1e-9) || liberi.reduce((a, b) => (b.prezzo < a.prezzo ? b : a));
        if (!(await azione("scegli_staff", { id: p.id, anni: durata }, null))) return;
      }
      return;
    }
    case "nuovo-piano": return sceltaPiano();
    case "piano-giocatore": return sceltaPiano(id);
    case "assegna-piano": chiudiFoglio(); return azione("assegna_piano", { id, tipo: el.dataset.tipo, pos: el.dataset.pos || null }, null);
    case "togli-piano": chiudiFoglio(); return azione("togli_piano", { id }, null);
    case "piani-automatici": return azione("piani_automatici", {}, null);
    case "intensita": return azione("scegli_intensita", { intensita: el.dataset.intensita }, null);
    case "priorita": return azione("priorita", { priorita: el.dataset.priorita, coppa: !!el.dataset.coppa }, null);
    case "discorso": return azione("discorso", { tono: el.dataset.tono }, null);
    case "scegli": return azione("scegli_giocatore", { id }, "Le altre squadre scelgono…");
    case "scelta-auto": return azione("scelta_automatica", {}, "Le altre squadre scelgono…");
    case "completa-draft": draftInCorso = false; return azione("completa_draft", {}, "Completo il draft…");
    case "avvia-draft": return azione("avvia_draft", {}, null);
    case "avanza-draft": return azione("avanza_draft", { modo: el.dataset.modo }, el.dataset.modo === "una" ? null : "Le altre squadre scelgono…");
    case "avanza-calma": return avanzaConCalma();
    case "scopri-lotteria": return scopriLotteria();
    case "pausa-draft": draftInCorso = false; return disegna();
    case "tabellone": return apriTabellone().catch((e) => avviso(e.message));
    case "sezione-mercato": sezioneMercato = el.dataset.sezione; return disegna();
    case "tratta": scambio = { club: Number(el.dataset.n), dai: [], ricevi: [id], crDai: 0, crRicevi: 0 };
      sezioneMercato = "trattative"; scheda = "mercato"; window.scrollTo(0, 0); return disegna();
    case "rinnova-anticipato": {
      const s = await azione("rinnova_anticipato", { id }, null);
      if (s) avviso(s.notizie_ultima || "Rinnovo firmato", true);
      return;
    }
    case "osserva": {
      const s = await azione("osserva", { id }, "Gli osservatori lavorano…");
      if (s) mostraGiocatore(id);
      return;
    }
    case "mandato": return azione("mandato", {
      modulo: $("#m-modulo").value || null, dimensione: $("#m-dim").value || null,
      verso: Number($("#m-verso")?.value || 1), giovani: $("#m-giovani").checked,
    }, "Il tecnico valuta le richieste…");
    case "gioca-giornata": return azione("gioca", { fino: "giornata" }, "Si gioca…").then(() => window.scrollTo(0, 0));
    case "gioca-tutto": return azione("gioca", { fino: "tutto" }, "Si gioca…").then(() => window.scrollTo(0, 0));
    case "continua-meta": return azione("continua_meta");
    case "continua": return azione("continua", {}, "Comincia l'estate…");
    case "nuovo-club": return azione("nuovo_club", { club: Number(el.dataset.n) });
    case "fine-carriera": return azione("nuovo_club", { club: null });
    case "rinnova": return azione("rinnova", { id, tipo: el.dataset.tipo }, null);
    case "conferma-rinnovi": return azione("conferma_rinnovi", {}, "Il draft comincia…");
    case "taglia": if (!confirm("Tagliare il giocatore? Metà dello stipendio resta nel monte di questa stagione.")) return; return azione("taglia", { id });
    case "offri": return azione("offri", { id, stipendio: Number($("#offerta").value) }, null).then((s) => s && avviso("Offerta registrata", true));
    case "ritira": return azione("ritira_offerta", { id }, null);
    case "scambio-club": scambio = { club: Number(el.dataset.n), dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
      if (stato.fase === "scambi" || stato.fase === "meta_stagione") scheda = "ufficio"; else { scheda = "mercato"; sezioneMercato = "trattative"; }
      window.scrollTo(0, 0); return disegna();
    case "scambio-tocca": {
      const lista = scambio[el.dataset.lato];
      const i = lista.indexOf(id);
      const scelta = idScelte.has(id);
      const stessi = lista.filter((x) => idScelte.has(x) === scelta).length;
      const massimo = scelta ? stato.scambi.massimo_scelte : stato.scambi.massimo;
      if (i >= 0) lista.splice(i, 1);
      else if (stessi < massimo) lista.push(id);
      else return avviso(scelta ? `Al massimo ${massimo} scelte per parte` : `Al massimo ${massimo} giocatori per parte`);
      const y = window.scrollY;
      await caricaScambio().catch((e) => avviso(e.message));
      return window.scrollTo(0, y);
    }
    case "scambio-azzera": scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 }; return caricaScambio().catch((e) => avviso(e.message));
    case "proponi-scambio": {
      let s;
      try {
        s = await chiama("proponi_scambio", { club: scambio.club, ...partiScambio() }, "Il club valuta la proposta…");
      } catch (e) { return avviso(e.message); }
      const r = s.risposta_scambio;
      if (r.accettato) scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };   // i giocatori hanno cambiato club
      stato = s;
      disegna();
      if (r.controproposta) window.scrollTo(0, 0);
      return avviso(r.accettato ? "Scambio fatto: i giocatori sono già nelle nuove rose."
        : `Rifiutato: ${r.motivo}${r.controproposta ? " Il club ti fa una controproposta." : ""}`, r.accettato);
    }
    case "accetta-contro": scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
      return azione("accetta_controproposta", { club: Number(el.dataset.n) }, null).then((s) => s && avviso("Scambio fatto: i giocatori sono già nelle nuove rose.", true));
    case "rifiuta-contro": return azione("rifiuta_controproposta", { club: Number(el.dataset.n) }, null);
    case "accetta-proposta": scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
      return azione("accetta_proposta", { indice: Number(el.dataset.indice) }, null).then((s) => s && avviso("Scambio fatto: i giocatori sono già nelle nuove rose.", true));
    case "rifiuta-proposta": return azione("rifiuta_proposta", { indice: Number(el.dataset.indice) }, null);
    case "chiudi-scambi": return azione("chiudi_scambi", {}, "Si apre il mercato degli svincolati…");
    case "chiudi-mercato": return azione("chiudi_mercato", {}, "Gli svincolati scelgono…");
    case "firma-minimo": return azione("firma_minimo", { id }, null);
    case "completa-minimi": return azione("completa_minimi");
    case "inizia-stagione": return azione("inizia_stagione", {}, "I club completano le rose…");
    case "vai-lega": scheda = "lega"; window.scrollTo(0, 0); return disegna();
    case "mia-rosa": rosaClub = null; return disegna();
    case "mostra-altri": el.parentElement.querySelectorAll(".oltre").forEach((o) => (o.hidden = false)); return el.remove();
    case "sezione-lega": sezioneLega = el.dataset.sezione; return disegna();
    case "sezione-sempre": sezioneSempre = el.dataset.valore; return disegna();
    case "sempre-categoria": sempreGiocatori.cat = el.dataset.valore; return disegna();
    case "sempre-chi": sempreGiocatori.chi = el.dataset.valore; return disegna();
    case "sempre-tuoi": sezioneSempre = "giocatori"; sempreGiocatori = { cat: "gol", chi: "mio" }; window.scrollTo(0, 0); return disegna();
    case "storia": vistaStoria = true; return disegna();
    case "rivedi-stagione": { const r = storiaVista[Number(el.dataset.i)]; return r && apriFoglio(riepilogo(r)); }
    case "notizie": vistaStoria = false; return disegna();
  }
}

// ------------------------------------------------------------ avvio
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("sw.js").catch(() => {});
  let primo = !navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (primo) { primo = false; return; }
    $("#aggiorna").hidden = false;
  });
  $("#ricarica").addEventListener("click", () => location.reload());
}

(async () => {
  const lento = setTimeout(() => notaAvvio("La prima volta può volerci un minuto."), 10000);
  const lista = await pronto;
  clearTimeout(lento);
  fineAttesa();
  vistaIniziale(lista);
  chiudiAvvio();
})();
