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
  segnaSalvataggio(m.nonSalvata || null);
  attese.delete(m.id);
  if (m.superata && stato) {   // LEG166: il motore ha già riaperto la carriera com'è nell'altra scheda
    stato = m.superata;
    scambio = { club: null, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
    ripresa = dopoFoglio = null;
    dimenticaStrada();
    disegna();
  }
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

// Comando che cambia la partita: aggiorna lo stato, ridisegna e chiude i fogli (tieniFogli: chi chiama li aggiorna da sé)
async function azione(cmd, args = {}, messaggio = "Un momento…", tieniFogli = false) {
  try {
    const prima = stato && stato.fase;
    const s = await chiama(cmd, args, messaggio);
    if (s && s.fase) { stato = s; chiediConservazione(); }
    if (!tieniFogli) chiudiFoglio();
    disegna();
    if (stato && stato.fase !== prima) inCima();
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
  timerAvviso = setTimeout(() => (el.hidden = true), Math.max(3500, testo.length * 60));   // il tempo di leggerlo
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
  // la posizione resta in vista in tutte le schede: in stagione quella di adesso, d'estate quella finale
  const inCorso = ["stagione", "meta_stagione", "playoff", "fine_stagione"].includes(stato.fase);
  const posto = stato.posizione == null || stato.fase === "pre_stagione" ? "" : `<b>${inCorso ? "" : "Chiuso al "}${stato.posizione}°${inCorso ? " posto" : ""}</b>`;
  $("#sottotitolo").innerHTML = esc(sotto) + (posto || ob ? `<span class="obiettivo-testata">${[posto, ob && `<span class="intero">${posto ? ob.toLowerCase() : ob}</span>`].filter(Boolean).join(" · ")}</span>` : "");
  $("#fiducia").innerHTML = `<div class="anello" style="--f:${Number(stato.fiducia) || 0}"><b>${stato.fiducia}</b></div><span>fiducia</span>`;
  document.querySelectorAll("#schede button").forEach((b) => b.classList.toggle("attiva", b.dataset.tab === scheda));
}

let giro = 0;   // il numero dell'ultimo disegno: una vista che arriva tardi non copre quella nuova
function disegna() {
  testata();
  if (!stato) return;
  if (sezioneLega === "playoff" && !(stato.regole_lega || {}).playoff) sezioneLega = "classifica";
  const mio = ++giro, v = $("#vista");
  segnaPagina();
  // la pagina di prima resta finché ci sono i dati di quella nuova; se tardano, lo si dice
  setTimeout(() => { if (mio === giro && disegnata !== pagina) v.innerHTML = '<div class="vuoto">Carico…</div>'; }, 300);
  const vista = { ufficio: vistaUfficio, rosa: vistaRosa, mercato: vistaMercato, lega: vistaLega, notizie: vistaNotizie }[scheda];
  Promise.resolve(vista(v, mio))
    .catch((e) => avviso(e.message))
    .then(() => { if (mio === giro) finePagina(); });
}

document.querySelectorAll("#schede button").forEach((b) => b.addEventListener("click", () => {
  scheda = b.dataset.tab;
  if (scheda === "rosa") rosaClub = null;
  inCima();
  disegna();
}));

// ------------------------------------------------------------ tornare indietro
// La pagina ricorda da dove si è arrivati: le pagine lasciate (scheda, sezione, club della rosa) e i fogli aperti uno sopra
// l'altro. La freccia ‹ (nella testata per le pagine, nel foglio per i fogli) e il tasto Indietro del telefono o del
// browser tornano alla schermata di prima: prima i fogli, dal più recente, poi le pagine. Una pagina si ritrova com'era:
// scorsa dov'era, con i filtri, gli elenchi aperti con «Mostra altri» e, se ci si era andati da un foglio, il foglio.
// La croce chiude tutti i fogli. Il browser tiene una sola voce in più finché c'è dove tornare.
const PAGINE_RICORDATE = 30;
let strada = [];        // le pagine lasciate, dalla più vecchia: {pos, alto, quadro, scelte, fase, fogli}
let fogliSotto = [];    // i fogli coperti da quello aperto, dal più vecchio: {nodi, alto}
let pagina = null;      // la posizione della pagina disegnata
let disegnata = null;   // la posizione della pagina che si vede: finché il motore risponde è ancora quella di prima
let altoPagina = 0;     // quanto era scorsa la pagina, e con quali scelte, all'ultimo tocco
let sceltePagina = "";
let altoVisto = 0;      // quanto è scorsa adesso
let mossa = false;      // l'utente l'ha scorsa da quando è comparsa
let punto = null;       // {alto, quadro, fogli}: dove riportare la pagina che si disegna; alto null = dov'è adesso
let ritorno = null;     // la pagina lasciata a cui torna il prossimo disegno
let fogliLasciati = null;   // {stato, elenco}: i fogli aperti quando si è andati a un'altra pagina
let saltaPop = false;   // il prossimo popstate l'ha chiesto la pagina, non l'utente

const posizione = () => JSON.stringify({ scheda, ...{ rosa: { rosaClub: stato && rosaClub === stato.utente ? null : rosaClub }, mercato: { sezioneMercato },
  lega: { sezioneLega, ...(sezioneLega === "sempre" ? { sezioneSempre } : {}) }, notizie: { vistaStoria } }[scheda] });
function vaiA(pos) {
  ({ scheda, rosaClub = rosaClub, sezioneLega = sezioneLega, sezioneSempre = sezioneSempre, sezioneMercato = sezioneMercato, vistaStoria = vistaStoria } = JSON.parse(pos));
}
// Filtri e scelte dentro le pagine: non sono pagine a sé, ma tornando si ritrovano
const leggiScelte = () => JSON.stringify({ ordini, filtro, filtroMercato, filtroMovimenti, sempreGiocatori, clubTabellone, vistaCalendario, meseCalendario });
function rimettiScelte(testo) {
  ({ ordini, filtro, filtroMercato, filtroMovimenti, sempreGiocatori, clubTabellone, vistaCalendario, meseCalendario } = JSON.parse(testo));
}
// Ogni cambio di pagina parte da un tocco: scorrimento e scelte si leggono lì, prima che il tocco li cambi
document.addEventListener("click", () => { altoPagina = window.scrollY; sceltePagina = leggiScelte(); }, true);
window.addEventListener("scroll", () => { altoVisto = window.scrollY; }, { passive: true });
for (const tipo of ["touchmove", "wheel"]) window.addEventListener(tipo, () => { mossa = true; }, { passive: true });
if ("scrollRestoration" in history) history.scrollRestoration = "manual";   // lo scorrimento lo rimette la pagina

// Gli elementi della pagina con un nome che resta lo stesso quando si ridisegna: il titolo della carta e il posto lì dentro
function conNome(selettore) {
  const visti = {};
  return [...$("#vista").querySelectorAll(selettore)].map((x) => {
    const carta = x.closest(".carta"), titolo = carta && carta.querySelector("h2, h3");
    const nome = titolo ? titolo.textContent : "";
    visti[nome] = (visti[nome] || 0) + 1;
    return [`${nome}|${visti[nome]}`, x];
  });
}
function leggiQuadro() {   // che cosa è aperto nella pagina
  return { altri: conNome(".oltre").filter(([, x]) => !x.hidden).map(([k]) => k), aperti: conNome("details:not(.tendina)").map(([k, x]) => [k, x.open]) };   // le tendine si ricordano da sé
}
function rimettiQuadro(q) {
  for (const [k, x] of conNome(".oltre")) {
    if (!q.altri.includes(k)) continue;
    const bottone = [...(x.closest("table") || x).parentElement.children].find((b) => b.classList.contains("altri"));
    if (bottone) mostraAltri(bottone);
  }
  const aperti = Object.fromEntries(q.aperti);
  for (const [k, x] of conNome("details:not(.tendina)")) if (k in aperti) x.open = aperti[k];
}

// La pagina nuova prende il posto di quella di prima, subito riportata dov'era (per quanto è già lunga)
function posa(v, html) {
  v.innerHTML = html;
  disegnata = pagina;
  mossa = false;
  if (!punto) return;
  if (punto.alto == null) punto.alto = altoVisto;
  rimettiPunto();
}
function rimettiPunto() {
  if (punto.quadro) rimettiQuadro(punto.quadro);
  if (Math.abs(window.scrollY - punto.alto) > 1) window.scrollTo(0, punto.alto);
}
// Quando ci sono anche gli elenchi che arrivano dopo; se intanto l'utente ha scorso, si resta dov'è
function finePagina() {
  if (!punto) return;
  if (!mossa) rimettiPunto();
  const { fogli } = punto;
  punto = null;
  if (fogli && fogli.stato === stato && !fogliAperti()) riapriFogli(fogli.elenco);   // se intanto non è cambiato niente
}
// Una pagina che cambia (una fase nuova, la giornata dopo) si guarda dall'inizio
function inCima() {
  punto = null;
  altoVisto = 0;
  window.scrollTo(0, 0);
}

// Ricorda la pagina lasciata e dice dove riportare quella che si disegna: dov'era, se la si ritrova
function segnaPagina() {
  const p = posizione(), quadro = disegnata === pagina ? leggiQuadro() : null;
  if (ritorno) punto = altraFase(ritorno) ? { alto: 0 } : { alto: ritorno.alto, quadro: ritorno.quadro, fogli: ritorno.fogli };
  else if (p === pagina) punto = { alto: null, quadro };
  else {
    if (pagina) strada.push({ pos: pagina, alto: altoPagina, quadro, scelte: sceltePagina, fase: stato.fase, fogli: fogliLasciati });
    if (strada.length > PAGINE_RICORDATE) strada.shift();
    punto = { alto: 0 };
  }
  ritorno = fogliLasciati = null;
  pagina = p;
  aggiornaIndietro();
}
const altraFase = (l) => scheda === "ufficio" && l.fase !== stato.fase;   // l'Ufficio di un'altra fase è un'altra pagina
function dimenticaStrada() {   // si torna al menu iniziale
  giro++;
  strada = [];
  pagina = disegnata = punto = ritorno = fogliLasciati = null;
  aggiornaIndietro();
}

const fogliAperti = () => !$("#foglio").hidden;
const puoTornare = () => fogliAperti() || (!!stato && strada.length > 0);

function indietro() {
  if (fogliAperti()) {
    if (fogliSotto.length) rimettiFoglio(fogliSotto.pop());
    else chiudiFoglio();
  } else if (stato && strada.length) {
    const lasciata = strada.pop();
    vaiA(lasciata.pos);
    if (lasciata.scelte && !altraFase(lasciata)) rimettiScelte(lasciata.scelte);
    ritorno = lasciata;
    disegna();
  }
  aggiornaIndietro();
}

// Le frecce si vedono quando servono; il browser ha una voce in più solo se c'è dove tornare
function aggiornaIndietro() {
  $("#indietro").hidden = !stato || !strada.length;
  $("#foglio-indietro").hidden = !fogliSotto.length;
  const voce = !!(history.state && history.state.atl);
  if (puoTornare() && !voce) history.pushState({ atl: true }, "");
  else if (!puoTornare() && voce && !saltaPop) {
    saltaPop = true;
    history.back();
  }
}
window.addEventListener("popstate", () => {
  if (saltaPop) {
    saltaPop = false;
    return aggiornaIndietro();
  }
  if (!$("#attesa").hidden) return aggiornaIndietro();   // mentre il motore lavora si resta dove si è
  if (puoTornare()) indietro();
});

// ------------------------------------------------------------ foglio (schede di giocatori e tecnici)
// Un foglio aperto sopra un altro lo copre: quello sotto resta com'era e la freccia ci torna. alPosto: lo sostituisce
function apriFoglio(html, alPosto = false) {
  if (fogliAperti() && !alPosto) copriFoglio();
  $("#foglio-contenuto").innerHTML = html;
  mostraFoglio();
  $(".foglio-corpo").scrollTop = 0;
  apertoAlle = performance.now();
  aggiornaIndietro();
}
function mostraFoglio() {
  $("#foglio").hidden = false;
  document.body.classList.add("foglio-aperto");
}
function copriFoglio() {
  const nodi = document.createDocumentFragment(), alto = $(".foglio-corpo").scrollTop;
  nodi.append(...$("#foglio-contenuto").childNodes);
  fogliSotto.push({ nodi, alto });
}
function rimettiFoglio(f) {
  $("#foglio-contenuto").replaceChildren(f.nodi);
  $("#foglio-indietro").hidden = !fogliSotto.length;   // sta sopra il testo: se sparisce dopo, lo sposta
  $(".foglio-corpo").scrollTop = f.alto;
}
// Da un foglio si va a un'altra pagina: tornando indietro si ritrova il foglio
function lasciaFogli() {
  if (fogliAperti()) {
    copriFoglio();
    fogliLasciati = { stato, elenco: fogliSotto };
  }
  chiudiFoglio();
}
function riapriFogli(elenco) {
  fogliSotto = elenco.slice();
  mostraFoglio();
  rimettiFoglio(fogliSotto.pop());
  aggiornaIndietro();
}
let dopoFoglio = null;   // quello che aspetta la chiusura dei fogli: la festa dopo la diretta, una richiesta dopo la festa
function chiudiFoglio() {
  $("#foglio").hidden = true;
  document.body.classList.remove("foglio-aperto");
  fogliSotto = [];
  aggiornaIndietro();
  if (dopoFoglio) setTimeout(() => {
    if (!dopoFoglio || fogliAperti()) return;
    const cosa = dopoFoglio;
    dopoFoglio = null;
    cosa();
  }, 0);
}
// I dati di un foglio. Lo stesso non si apre due volte con due tocchi veloci, e se intanto si è cambiata pagina, chiuso il
// foglio di partenza o chiesto altro la risposta arriva tardi: null, e non si apre niente.
let foglioChiesto = null;
async function perFoglio(cmd, args = {}) {
  const chiave = cmd + JSON.stringify(args);
  if (foglioChiesto && foglioChiesto.chiave === chiave) return null;
  const dove = () => `${stato ? slotAttivo : ""}|${posizione()}|${fogliAperti() ? fogliSotto.length + 1 : 0}`;
  const mio = foglioChiesto = { chiave }, qui = dove();
  let dati = null;
  try { dati = await chiama(cmd, args); } catch (e) { avviso(e.message); }
  const buono = foglioChiesto === mio && qui === dove();
  if (foglioChiesto === mio) foglioChiesto = null;
  return buono ? dati : null;
}
// Il secondo di due tocchi veloci cade sul foglio appena salito: non deve né chiuderlo né aprire altro (dalla tastiera sì)
let apertoAlle = -1000;
const doppioTocco = (ev) => ev.detail > 0 && performance.now() - apertoAlle < 300 && !!ev.target.closest("#foglio");
$("#foglio").addEventListener("click", (ev) => { if (!doppioTocco(ev) && ev.target.closest("[data-chiudi]")) chiudiFoglio(); });

// Click delegati: data-giocatore, data-tecnico, data-club, data-azione, data-partita
document.addEventListener("click", (ev) => {
  const el = ev.target.closest("[data-giocatore],[data-tecnico],[data-club],[data-azione],[data-partita]");
  if (!el || el.disabled || doppioTocco(ev)) return;
  if (el.dataset.azione) return eseguiAzione(el.dataset.azione, el);
  if (el.dataset.partita) return mostraPartita(el.dataset.partita);
  if (el.dataset.giocatore) return mostraGiocatore(el.dataset.giocatore);
  if (el.dataset.tecnico) return mostraTecnico(el.dataset.tecnico);
  if (el.dataset.club) { rosaClub = Number(el.dataset.club); scheda = "rosa"; lasciaFogli(); inCima(); disegna(); }
});

// ------------------------------------------------------------ schermata iniziale
// ------------------------------------------------------------ carriere salvate (fino a 3) e salvataggio al sicuro
let salvataggi = [];      // [{slot, info | null}]: le carriere del menu iniziale
let slotAttivo = 1;       // la carriera aperta, dove si salva
let conservazioneChiesta = false;

// Se un salvataggio non riesce la partita va avanti in memoria (worker.js), e una striscia rossa lo dice finché uno riesce
let nonSalvata = null;   // perché le ultime scelte non sono salvate; null se lo sono
function segnaSalvataggio(motivo) {
  nonSalvata = motivo;
  $("#non-salvata").hidden = !motivo;
  if (motivo) $("#non-salvata-testo").textContent = `Le ultime scelte non sono salvate: ${motivo}. Se chiudi l'app si perdono.`;
}
async function riprovaSalvataggio() {
  try {
    const lista = await chiama("salva", {}, "Salvo la carriera…");
    if (!stato) vistaIniziale(lista);
    if (nonSalvata) avviso("Ancora non riesce: esporta una copia, oppure elimina dal menu una carriera che non ti serve");
    else avviso("Carriera salvata", true);
  } catch (e) { avviso(e.message); }
}
// Tornando all'app si controlla che la carriera non sia andata avanti in un'altra scheda (LEG166)
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && stato) chiama("allinea").catch((e) => avviso(e.message));
});
// Prima di aprire un'altra carriera o ricaricare l'app: quello che non è salvato si perderebbe
const lasciaNonSalvata = () => !nonSalvata || confirm("Le ultime scelte della carriera aperta non sono salvate: andando avanti si perdono.\n\n"
  + "Se vuoi tenerle, annulla e tocca prima «Esporta».");
window.addEventListener("beforeunload", (ev) => { if (nonSalvata) ev.preventDefault(); });   // chi chiude la scheda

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

// Le carriere: quelle salvate con Continua, Esporta ed Elimina, e la prima libera con Importa qui
const inVista = () => { const libera = salvataggi.find((s) => !s.info); return salvataggi.filter((s) => s.info || s === libera); };
function cartaCarriere() {
  const recente = Math.max(0, ...salvataggi.filter((s) => s.info).map((s) => s.info.quando || 0));
  const libere = salvataggi.filter((s) => !s.info).length;
  const voci = inVista().map(({ slot, info }) => (info
    ? `<div class="voce carriera-salvata ${info.quando === recente ? "mia" : ""}">${stemma(info.colori || ["#1d4ed8", "#f8fafc"], info.club)}
      <div class="corpo"><div class="nome">${esc(info.club)}</div>
        <div class="dett">Carriera ${slot} · stagione ${info.stagione} · ${esc(NOMI_FASI[info.fase] || info.fase)}${info.origine === "inventati" ? " · giocatori inventati" : ""}</div>
        <div class="dett">${info.nonSalvata ? '<b class="t-rossa">Aperta, ultime scelte non salvate</b>' : `Salvata il ${dataOra(info.quando)}${info.quando === recente ? " · l'ultima giocata" : ""}`}</div>
        <div class="dett ultima-copia" data-slot="${slot}">${testoCopia(slot)}</div>
        <div class="bottoni"><button class="bottone piccolo" data-azione="carica" data-slot="${slot}">Continua</button>
          <button class="bottone secondario piccolo" data-azione="esporta" data-slot="${slot}">Esporta</button>
          <button class="bottone secondario piccolo" data-azione="elimina-carriera" data-slot="${slot}">Elimina</button></div></div></div>`
    : `<div class="voce carriera-salvata"><div class="corpo"><div class="nome tenue">Carriera ${slot} · libera</div>${libere > 1 ? `<div class="dett">Dopo questa hai ancora ${tanti(libere - 1, "posto libero", "posti liberi")}</div>` : ""}
        <div class="bottoni"><button class="bottone secondario piccolo" data-azione="importa" data-slot="${slot}">Importa qui</button></div></div></div>`)).join("");
  return `<div class="carta"><h2>Le tue carriere</h2>
    <p class="tenue piccolo">Puoi tenere fino a ${salvataggi.length || 10} carriere, ognuna salvata da sola sul dispositivo.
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
  dopoFoglio = null;
  nascondiStriscia();
  salvataggi = Array.isArray(lista) ? lista : [];
  dimenticaStrada();
  testata();
  const ciSono = salvataggi.some((s) => s.info);
  const predefinito = slotPredefinito();
  $("#vista").innerHTML = `
    <div class="copertina"><img src="icons/icon-192.png" alt=""><h1>All-Time League</h1>
      <p class="tenue">I calciatori di tutte le epoche in una sola lega. Tu sei il direttore sportivo.</p>
      <button class="bottone secondario piccolo" data-azione="guida">Come si gioca</button></div>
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
        <div class="riga-form"><label>Squadre</label><select id="n-squadre">${Array.from({ length: SQUADRE_MAX - SQUADRE_MIN + 1 }, (_, i) => SQUADRE_MIN + i).map((n) => `<option ${n === 24 ? "selected" : ""}>${n}</option>`).join("")}</select></div>
        <div class="riga-form"><label>Difficoltà</label><select id="n-livello">${["Facile", "Normale", "Difficile", "Esperto"].map((l) => `<option ${l === "Normale" ? "selected" : ""}>${l}</option>`).join("")}</select></div>
      </div>
      <div id="n-squadre-nota" class="tenue piccolo">${notaSquadre(24)}</div>
      <details class="nomi-club"><summary>Nomi degli altri club (facoltativo)</summary>
        <textarea id="n-nomi" rows="6" maxlength="1300" aria-label="Nomi degli altri club" placeholder="Un nome per riga"></textarea>
        <div class="tenue piccolo">Un nome per riga, fino a <span id="n-nomi-massimo">23</span>. Se ne scrivi di meno, gli altri club tengono il nome dato dal gioco.</div></details>
      <div class="riga-form"><label>Posizione nel draft iniziale</label><select id="n-posizione">${opzioniPosizione(24)}</select></div>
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
      ${salvataggi.length ? `<div class="riga-form"><label>Dove salvarla</label><select id="n-slot">${inVista().map(({ slot, info }) => `<option value="${slot}" ${slot === predefinito ? "selected" : ""}>Carriera ${slot} · ${info ? `${esc(info.club)}, stagione ${info.stagione} (la sostituisce)` : "libera"}</option>`).join("")}</select></div>` : ""}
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
    playoff: Number($("#n-playoff").value), nomi: $("#n-nomi").value.split("\n").map((x) => x.trim()).filter(Boolean),
  };
  if (args.nomi.length > args.squadre - 1) return avviso(`Gli altri club sono ${args.squadre - 1}: hai scritto ${args.nomi.length} nomi`);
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
  if (!(infoSlot(slot) || {}).nonSalvata && !lasciaNonSalvata()) return;
  scheda = "ufficio";
  const prima = slotAttivo;
  slotAttivo = slot;
  const messaggio = args.giocatori === "inventati" ? "Creo calciatori e tecnici inventati, poi la lega…"
    : "Creo la lega: estraggo calciatori, tecnici e direttori…";
  if (await azione("nuova", args, messaggio)) dimenticaCopia(slot);
  else slotAttivo = prima;
}

// Squadre da 10 a 30 (gioco.SQUADRE_MINIME/MASSIME): con un numero dispari a ogni giornata una squadra riposa
const SQUADRE_MIN = 10, SQUADRE_MAX = 30;
function notaSquadre(n) {
  const giornate = n % 2 ? 2 * n : 2 * (n - 1);
  return `${n} squadre: ${giornate} giornate di campionato${n % 2 ? ", e a ogni giornata una squadra riposa (2 turni di riposo a testa)" : ""}; la coppa parte ${n >= 16 ? "dagli ottavi" : "dai quarti"}.`;
}
function opzioniPosizione(n, scelta = "") {
  return `<option value="">Sorteggio</option>` + Array.from({ length: n }, (_, i) => `<option value="${i + 1}" ${String(i + 1) === String(scelta) ? "selected" : ""}>${i + 1}ª scelta</option>`).join("");
}

// Una carriera nuova o importata prende il posto di quella salvata in quello slot: si chiede prima
function confermaSostituzione(domanda, slot) {
  const s = infoSlot(slot);
  if (!s) return true;
  return confirm(`${domanda}\n\nLa carriera ${slot} (${s.club}, stagione ${s.stagione}) verrà sostituita e non si potrà più recuperare. `
    + "Se vuoi tenerla, annulla e tocca prima «Esporta», oppure scegli una carriera libera.");
}

async function caricaCarriera(slot) {
  if (slot !== slotAttivo && !lasciaNonSalvata()) return;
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

const MASSIMO_FILE = 64 * 2 ** 20;   // byte: una carriera ne occupa pochi milioni
function importa(slot) {
  const input = $("#file-importa");
  input.onchange = async () => {
    const file = input.files[0];
    input.value = "";
    if (!file) return;
    if (file.size > MASSIMO_FILE) return avviso("Il file è troppo grande per essere una carriera");
    if (!confermaSostituzione(`Importare la carriera dal file «${file.name}»?`, slot) || !lasciaNonSalvata()) return;
    const dati = new Uint8Array(await file.arrayBuffer());
    scheda = "ufficio";
    const prima = slotAttivo;
    slotAttivo = slot;
    if (await azione("importa", { dati, slot }, "Importo la carriera…")) dimenticaCopia(slot);
    else slotAttivo = prima;
  };
  input.click();
}

// ------------------------------------------------------------ tendine
// L'Ufficio tiene aperto quello che serve adesso; il resto è una riga con il dato principale, che si apre con un tocco.
// Una riga aperta o chiusa dall'utente resta così finché non chiude l'app.
const tendine = {};   // chiave -> aperta?, per quelle toccate
// html: una carta con il suo titolo, oppure un titolo e quello che c'è sotto
function tendina(chiave, html, nota = "", { titolo = null, aperta = false, colore = "" } = {}) {
  const m = /^\s*<div class="carta[^"]*"[^>]*>\s*<h[23][^>]*>([\s\S]*?)<\/h[23]>([\s\S]*)<\/div>\s*$/.exec(html || "")
    || /^\s*<h[23][^>]*>([\s\S]*?)<\/h[23]>([\s\S]*)$/.exec(html || "");
  if (!m) return html || "";
  return `<details class="carta tendina" data-tendina="${chiave}" ${tendine[chiave] ?? aperta ? "open" : ""}>
    <summary><h3>${titolo ?? m[1]}</h3><span class="nota ${colore}">${nota}</span></summary><div class="dentro">${m[2]}</div></details>`;
}
function gruppo(titolo, voci, prima = "") {
  const righe = voci.filter(Boolean).join("");
  return righe && `<section class="gruppo">${titolo ? `<h2>${titolo}</h2>` : ""}${prima}<div class="tendine">${righe}</div></section>`;
}
document.addEventListener("click", (ev) => {
  const riga = ev.target.closest("summary"), t = riga && riga.parentElement;
  if (!t || !t.classList.contains("tendina")) return;
  tendine[t.dataset.tendina] = !t.open;   // si apre o si chiude subito dopo
  if (!t.open && t.querySelector("#consigli")) setTimeout(() => caricaConsigli().catch((e) => avviso(e.message)));
});

// Le righe dell'Ufficio che si ritrovano in più fasi, ognuna con il suo dato principale
const rigaTattica = () => { const t = stato.tattica; return t && tendina("squadra", cartaTattica(), `morale ${t.morale} · priorità ${PRIORITA[t.priorita][0].toLowerCase()}`); };
function rigaSpogliatoio() {
  const s = stato.spogliatoio;
  if (!s) return "";
  const [nota, colore] = s.chiedono ? [tanti(s.chiedono, "chiede la cessione", "chiedono la cessione"), "t-rossa"]
    : s.scontenti.length ? [tanti(s.scontenti.length, "scontento", "scontenti"), "t-rossa"] : [`umore ${esc(s.livello)}`, ""];
  return tendina("spogliatoio", cartaSpogliatoio(), nota, { colore });
}
const rigaAllenamento = () => { const a = stato.allenamento; return a && tendina("allenamento", cartaAllenamento(), `${a.intensita || "normale"} · ${a.piani.length} pian${a.piani.length === 1 ? "o" : "i"} su ${a.posti}`); };
const rigaRichieste = () => { const x = stato.richieste; return x && tendina("richieste", cartaRichieste(), x.aperte.length ? tanti(x.aperte.length, "richiesta in corso", "richieste in corso") : "nessuna richiesta"); };
const rigaRapporto = () => { const r = stato.rapporto; return r && tendina("rapporto", cartaRapporto(), tanti(r.giocatori.length, "nome", "nomi"), { titolo: "Rapporto dell'analista" }); };
function rigaCassa() {
  const c = stato.cassa;
  if (!c) return "";
  const scaduti = c.contratti.filter((x) => x[3] <= 0).length;   // d'estate si rinnovano da qui: la riga si apre da sola
  return stato.fase === "tecnico" && scaduti ? tendina("cassa-scaduti", cartaCassa(), tanti(scaduti, "contratto scaduto", "contratti scaduti"), { aperta: true, colore: "t-rossa" })
    : tendina("cassa", cartaCassa(), `${num(c.disponibile, 1)} da spendere`);
}
function rigaStaff() {
  const st = stato.staff;
  if (!st) return "";
  const manca = staffMancante(st);
  return tendina("staff", cartaStaff(st), manca ? `manca ${manca[2]}` : st.preparazione != null ? `preparazione ${st.preparazione}` : "", { colore: manca ? "t-rossa" : "" });
}

// LEG168-LEG171: durante il campionato e il draft le proposte degli altri club e la strada per il mercato
const giornateDi = (n) => tanti(n, "giornata", "giornate");
const cartaRicevuta = (p) => cartaProposta(p, `<button class="bottone" data-azione="accetta-proposta" data-indice="${p.indice}">Accetta</button>
    <button class="bottone secondario" data-azione="rifiuta-proposta" data-indice="${p.indice}">Rifiuta</button>`,
  `Proposta di ${esc(p.nome)}${p.scade ? `<small class="scade">vale ancora ${giornateDi(p.scade)}</small>` : ""}`);
function rigaMercato() {
  const f = stato.fase, sc = f === "meta_stagione" ? null : stato.scambi, sv = stato.svincolati, proposte = sc ? sc.ricevute : [];
  if (!sc && !sv) return "";
  const testo = [
    sc && (f === "draft" ? "Puoi scambiare anche durante il draft, tra una scelta e l'altra: le scelte che restano hanno già il loro numero."
      : "Gli scambi sono aperti fino a metà stagione. Una proposta di un altro club vale 3 giornate."),
    sv && (sv.aperto ? `Gli svincolati firmano ancora per ${giornateDi(sv.chiude)}; fino ad allora puoi anche tagliare un giocatore dalla sua scheda.` : "Fino all'estate gli svincolati non firmano più."),
    f === "stagione" && !sc && "Gli scambi riaprono in estate."].filter(Boolean).join(" ");
  const nota = proposte.length ? tanti(proposte.length, "proposta", "proposte") : sc ? "scambi aperti" : sv.aperto ? `svincolati per ${giornateDi(sv.chiude)}` : "chiuso";
  return tendina(proposte.length ? "mercato-proposte" : "mercato-ora", `<h3>Mercato</h3>${proposte.map(cartaRicevuta).join("")}<p class="piccolo">${testo}</p>
    <div class="bottoni">${sc ? '<button class="bottone secondario" data-azione="vai-mercato" data-sezione="trattative">Proponi uno scambio</button>' : ""}
      ${sv && sv.aperto ? '<button class="bottone secondario" data-azione="vai-mercato" data-sezione="svincolati">Svincolati</button>' : ""}</div>`,
  nota, { aperta: proposte.length > 0 && f !== "draft", colore: proposte.length ? "t-rossa" : "" });
}

// ------------------------------------------------------------ la prima stagione, passo per passo
// Una carta in cima all'Ufficio dice che cosa fare adesso, fino alla fine della prima estate. Si può nascondere, e si
// riaccende dalla guida.
const CHIAVE_GUIDATA = "atl-prima-stagione";
let guidataNascosta = false;   // senza localStorage
const guidataSpenta = () => { try { return localStorage.getItem(CHIAVE_GUIDATA) === "no"; } catch (e) { return guidataNascosta; } };
function accendiGuidata(si) {
  guidataNascosta = !si;
  try { if (si) localStorage.removeItem(CHIAVE_GUIDATA); else localStorage.setItem(CHIAVE_GUIDATA, "no"); } catch (e) { /* resta in memoria */ }
}
// Un passo: [titolo, testo, [azione, testo del bottone, altri dati] o niente]
function passoGuidato() {
  const f = stato.fase, g = stato.giornata || 0, quota = g / (stato.giornate || 1);
  if (f === "stagione") {
    if (g === 0) return ["Gioca la prima giornata", "La formazione la fa il tecnico. Tocca «Gioca la giornata» e guarda la partita in diretta: puoi accelerarla o andare alla fine."];
    if (g < 3) return ["Prepara la partita", "Prima di ogni giornata puoi dire al tecnico come affrontare l'avversario e se marcare a uomo il più forte dei loro. Se non dici niente decide lui.", ["prepara", "Prepara la partita"]];
    if (g < 6) return ["Ascolta la squadra", "Più sotto apri «Spogliatoio»: chi gioca poco si lamenta. Dalla scheda di un giocatore puoi fargli una promessa o chiedere al tecnico di farlo giocare di più."];
    if (g < 10) return ["Il mercato è aperto", "Manca qualcuno in un ruolo, o si è fatto male un titolare? Durante il campionato puoi firmare uno svincolato e, fino a metà stagione, scambiare giocatori.", ["vai-mercato", "Guarda gli svincolati", 'data-sezione="svincolati"']];
    if (quota < 0.5) return ["Vai più veloce", "Con «Fino a metà stagione» le giornate si giocano da sole. Ci si ferma se qualcuno ti chiede qualcosa o ti propone uno scambio."];
    if (quota < 0.75) return ["Comincia il ritorno", "In questo girone puoi fare un altro discorso alla squadra, dalla riga «Squadra» più sotto. Con molte partite vicine, «Turnover» fa riposare chi è stanco."];
    return ["Verso la fine", "Conta il posto in classifica rispetto all'obiettivo: è in alto, sotto il nome del club. Da lì dipende la fiducia della proprietà."];
  }
  return {
    tecnico_iniziale: ["Scegli il tecnico", "È la scelta che pesa di più. Guarda l'indice, il modulo e la flessibilità, cioè quanto ascolta le tue richieste. Non spendere tutta la cassa: serve anche per lo staff."],
    staff_iniziale: ["Scegli lo staff", "Se non sai da dove partire, «Scegli i migliori» divide la cassa tra i quattro ruoli. Poi conferma."],
    draft_iniziale: ["Costruisci la rosa", "Nei primi giri prendi i più forti, poi pensa ai ruoli che mancano: i numeri in alto dicono quanti te ne servono. Tocca un nome per la sua scheda. «Scegli per me» e «Completa il draft» fanno da soli."],
    pre_stagione: ["Dai il mandato al tecnico", "Puoi chiedergli un modulo, un modo di giocare o più minuti ai giovani. Se ti va bene com'è, lascia tutto vuoto e comincia."],
    meta_stagione: ["Metà stagione", "È il momento di correggere: puoi cambiare tecnico, fare scambi e rinnovare in anticipo. Se la squadra va bene, continua e basta."],
    playoff: ["I playoff", "Contano più di tutto per il titolo. Dalla riga «Squadra» puoi preparare la partita contro il prossimo avversario."],
    fine_stagione: ["La stagione è finita", "Leggi com'è andata e apri il resoconto: dice chi è cresciuto e chi conviene tenere. Poi comincia l'estate, un passo alla volta."],
    tecnico: ["Estate, passo 1: il tecnico", "Se ti è piaciuto confermalo, rinnovando chi ha il contratto scaduto. Altrimenti scegline un altro tra i liberi."],
    rinnovi: ["Estate, passo 2: i contratti", "Tieni prima i più forti e i giovani. Guarda quanto resta nel tetto ingaggi: ti servirà anche per gli svincolati."],
    draft: ["Estate, passo 3: il draft", "Arrivano i ragazzi. Costano poco e crescono con gli anni: scegli chi può diventare forte, non chi lo è già. Prima di cominciare ne puoi vedere 6 da vicino con i provini."],
    scambi: ["Estate, passo 4: gli scambi", "Tocca uno dei tuoi e «Cerca offerte» per sentire tutta la lega. Le offerte che vedi sono già valide. Se non ti serve niente, vai avanti."],
    svincolati: ["Estate, passo 5: gli svincolati", "Fai qualche offerta e vai avanti di una giornata: ognuno ti dice che cosa gli manca per firmare. Tieni un secondo nome per ogni ruolo."],
    completamento: ["Estate, passo 6: completa la rosa", "Servono almeno 18 giocatori e i minimi per ruolo. Poi comincia la seconda stagione, e da lì vai da solo."],
  }[f];
}
function cartaGuidata() {
  const p = stato.stagione === 1 && !guidataSpenta() ? passoGuidato() : null;
  if (!p) return "";
  const [titolo, testo, vai] = p;
  return `<div class="carta guidata"><small>Prima stagione</small><h3>${titolo}</h3><p class="piccolo">${testo}</p>
    <div class="bottoni">${vai ? `<button class="bottone piccolo" data-azione="${vai[0]}" ${vai[2] || ""}>${vai[1]}</button>` : ""}
      <button class="bottone secondario piccolo" data-azione="guida">Tutte le regole</button>
      <button class="bottone secondario piccolo" data-azione="nascondi-guidata">Nascondi</button></div></div>`;
}

// ------------------------------------------------------------ ufficio: una vista per fase
let campionato = null;   // in campionato: la classifica e la coppa lette per disegnare la pagina
async function vistaUfficio(v, mio) {
  const f = stato.fase;
  // prima si legge quello che serve alla pagina, così compare intera; se non arriva, la pagina si disegna lo stesso
  if (stato.pareri != null) await leggiPareri();
  if (f === "stagione") campionato = await Promise.all([chiama("classifica"), chiama("coppa")]).catch((e) => { avviso(e.message); return null; });
  if (mio !== giro) return;
  const viste = {
    tecnico_iniziale: ufficioTecnicoIniziale, staff_iniziale: ufficioStaffIniziale, draft_iniziale: ufficioDraft, draft: ufficioDraft,
    pre_stagione: ufficioPreStagione, stagione: ufficioStagione, meta_stagione: ufficioMeta,
    playoff: ufficioPlayoff, fine_stagione: ufficioFineStagione, esonerato: ufficioEsonerato, fine_carriera: ufficioFineCarriera,
    tecnico: ufficioTecnico, rinnovi: ufficioRinnovi, scambi: ufficioScambi, svincolati: ufficioSvincolati,
    completamento: ufficioCompletamento,
  };
  // d'estate le richieste del presidente e del tecnico stanno in cima finché aspettano una risposta, poi in fondo
  const estate = ["tecnico", "rinnovi", "draft", "scambi", "svincolati", "completamento"].includes(f) && stato.richieste && stato.richieste.aperte.length;
  const corpo = (viste[f] || (() => `<p>Fase ${esc(f)}</p>`))();
  posa(v, cartaGuidata() + (estate ? (daRispondere() ? cartaRichieste() + corpo : corpo + gruppo("", [rigaRichieste()])) : corpo));
  return Promise.all([   // gli elenchi che arrivano dopo la pagina
    ["draft_iniziale", "draft", "svincolati", "completamento"].includes(f) && caricaElenco(),
    ["draft_iniziale", "draft"].includes(f) && !stato.draft.avviato && caricaTabellone(),
    caricaConsigli(),
    (f === "scambi" || (f === "meta_stagione" && stato.scambi)) && caricaScambio(),
  ]);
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
      <div class="dett">${esc(ruolo)} · ${anni > 0 ? `${num(st)} crediti a stagione · ${stagioni(anni)}` : `<span class="t-rossa">contratto scaduto</span> · oggi ${num(oggi)} a stagione`}</div>
      ${rinnovo && anni <= 0 ? `<p class="piccolo tenue" style="margin:6px 0 0">Rinnova per quante stagioni?</p><div class="bottoni tre">${[1, 2, 3].map((n) => `<button class="bottone piccolo secondario" data-azione="rinnova-contratto" data-chi="${chi}" data-anni="${n}" aria-label="Rinnova ${esc(nome)} per ${stagioni(n)}">${n}</button>`).join("")}</div>` : ""}</div></div>`).join("")}</div>` : ""}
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
      Lo paghi dalla cassa del club, come lo staff che sceglierai dopo: un tecnico caro lascia meno per lo staff e per gli acquisti.</p>
      ${guidataSpenta() ? '<div class="bottoni"><button class="bottone secondario piccolo" data-azione="guida">Leggi come si gioca</button></div>' : ""}</div>
    ${gruppo("", [rigaCassa()])}${sceltaDurata()}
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
    ${cartaStaff(st, "La tua scelta")}${gruppo("", [rigaCassa()])}${sceltaDurata()}${elenchiStaff(stato.staff_liberi)}`;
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
      <option value="potenziale" ${filtro.ordine === "potenziale" ? "selected" : ""}>Potenziale</option>
      <option value="pubblico" ${filtro.ordine === "pubblico" ? "selected" : ""}>Notorietà</option>
      <option value="eta" ${filtro.ordine === "eta" ? "selected" : ""}>Età</option></select></div>
    <div id="elenco" class="lista"><div class="vuoto">Carico…</div></div>`;
}

// LEG179: gli ordini delle liste che la pagina ha già tutte: rosa, classe del prossimo draft, provini
const ORDINI = { ruolo: "ruolo", noti: "notorietà", posto: "posto atteso", stima: "stima", potenziale: "potenziale", eta: "età", stipendio: "stipendio" };
let ordini = { rosa: "ruolo", classe: "noti", provini: "posto" };
const CONFRONTI = { stima: (a, b) => b.stima - a.stima, eta: (a, b) => a.eta - b.eta || b.stima - a.stima, stipendio: (a, b) => b.stip - a.stip,
  potenziale: (a, b) => (a.pot == null) - (b.pot == null) || (b.pot ?? b.stima) - (a.pot ?? a.stima) || b.stima - a.stima };   // prima chi può ancora crescere
const inOrdine = (lista, dove) => (CONFRONTI[ordini[dove]] ? lista.slice().sort(CONFRONTI[ordini[dove]]) : lista);
const sceltaOrdine = (dove, voci) => `<div class="ordina"><label for="ordine-${dove}">In ordine di</label><select id="ordine-${dove}" data-ordina="${dove}">
    ${voci.map((k) => `<option value="${k}" ${ordini[dove] === k ? "selected" : ""}>${ORDINI[k]}</option>`).join("")}</select></div>`;
const potenziale = (g) => (g.pot != null ? `<small class="pot">può arrivare a ${g.pot}</small>` : "");

// Intesa con il tecnico (MOT023): punti di valore in ogni partita, da -4 a +0,5; stessi gradini di gioco.py
const giudizioIntesa = (x) => (x >= 0.25 ? "ottima" : x >= -0.5 ? "buona" : x >= -1.5 ? "discreta" : "scarsa");
const segno = (x, d = 1) => (x > 0 ? "+" : x < 0 ? "−" : "") + num(Math.abs(x), d);
const intesaB = (x) => `<span class="intesa ${giudizioIntesa(x)}" title="intesa ${giudizioIntesa(x)}"></span>`;
// Intesa tra compagni (LEG68-LEG70): da 0 a 100, neutra a 50
const giudizioCompagni = (x) => (x >= 70 ? "affiatati" : x >= 50 ? "buona" : x >= 35 ? "in crescita" : "appena formati");

function voceGiocatore(g, destra = null) {
  const inf = (g.inf ? `<span class="etichetta rossa">${esc(g.inf[0])}: ${g.inf[1] === g.inf[2] ? g.inf[1] : `${g.inf[1]}–${g.inf[2]}`} giornate</span>` : "")
    + (g.squal ? `<span class="etichetta rossa">squalificato</span>` : g.diff ? `<span class="etichetta gialla">diffidato</span>` : "");
  const extra = [g.cap ? '<span class="etichetta gialla">capitano</span>' : "", g.titolare ? '<span class="etichetta verde">titolare</span>' : "",
    g.interesse ? `<span class="etichetta">${loCercano(g.interesse)}</span>` : "", g.tagliato ? '<span class="etichetta rossa">tagliato da te</span>' : g.ex ? '<span class="etichetta gialla">tuo ex</span>' : "",
    g.club === stato.utente ? etichettaIndicazione(g.id) : "",
    g.prev ? `<span class="etichetta">previsto ${g.prev}°</span>` : "", g.prov ? '<span class="etichetta verde">provino fatto</span>' : "",
    g.offerta ? `<span class="etichetta verde">offerta ${num(g.offerta)}</span>` : "", "per_tecnico" in g ? "" : etichettaIncedibile(g.id), etichettaUmore(g),   // nell'elenco degli incedibili c'è già il perché
    g.piano ? `<span class="etichetta">${esc(g.piano)}</span>` : ""].join("");
  return `<button class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
    <div class="corpo"><div class="nome">${g.num != null && g.club === stato.utente ? `<span class="n-maglia">${g.num}</span> ` : ""}${esc(g.nome)} ${fasciaB(g.fascia)}${seguito(g.id)}</div>
      <div class="dett">${g.intesa != null ? `${intesaB(g.intesa)} ` : ""}${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${esc(g.naz || "—")} · conoscenza ${g.con}</div>
      ${inf || extra ? `<div class="etichette-voce">${inf}${extra}</div>` : ""}</div>
    <div class="valore">${destra ?? `${g.min}–${g.max}<small>stima</small>${potenziale(g)}`}</div></button>`;
}

const loCercano = (n) => (n ? `lo cerca${n === 1 ? "" : "no"} ${tanti(n, "club", "club")}` : "non lo cerca nessuno");   // LEG157

let richiestaElenco = 0;
async function caricaElenco() {
  const el = $("#elenco");
  if (!el) return;
  const mia = ++richiestaElenco;
  const args = { pos: filtro.pos || null, testo: filtro.testo, ordine: filtro.ordine };
  try {
    const r = await chiama("elenco", args);
    if (mia !== richiestaElenco || !$("#elenco")) return;
    $("#elenco").innerHTML = r.giocatori.length ? aPezzi(r.giocatori.map((g) => voceGiocatore(g,
      g.richiesta != null ? `${g.min}–${g.max}<small>chiede ~${num(g.richiesta)}</small>${potenziale(g)}` : null)))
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
  const bottonePrevisto = annuale ? '<button class="bottone secondario piccolo" data-azione="previsto">Draft previsto</button>' : "";
  const ultime = `<h3>Ultime scelte</h3><div class="carta">${d.ultime.map(([k, club, nome, pos]) => `<div class="piccolo">${k}. ${esc(club)} — ${nome ? `${esc(nome)} <span class="tenue">${pos}</span>` : "passa"}</div>`).join("") || '<span class="tenue">Nessuna</span>'}
      <div class="bottoni"><button class="bottone secondario piccolo" data-azione="tabellone">Tabellone di tutte le scelte</button>${bottonePrevisto}</div></div>`;
  const mie = d.mie.length ? `Le tue prossime scelte: n. ${d.mie.join(", ")}.` : "Non hai altre scelte.";
  if (!d.avviato) {
    const coperta = annuale && d.lotteria && !lotteriaVista(d.lotteria);   // LEG130: prima l'estrazione
    return `<div class="carta evidenza"><h2>${titolo}: l'ordine delle scelte</h2>
        <p>${d.totale} scelte in ${Math.ceil(d.totale / stato.club_tutti.length)} giri. ${coperta ? "L'ordine lo decide la lotteria qui sotto." : mie}</p>
        ${contaRuoli(d.ruoli, d.minimi, d.obiettivo)}
        <p class="tenue piccolo">${annuale ? "Le scelte segnate con «da» sono passate di mano con uno scambio. " : ""}Quando cominci, il draft va avanti una scelta alla volta e si ferma sempre al tuo turno.</p>
        <div class="bottoni"><button class="bottone" data-azione="avvia-draft">Inizia il draft</button>
          <button class="bottone secondario" data-azione="completa-draft">Completa il draft</button></div></div>
      ${annuale && d.lotteria ? cartaLotteria(d.lotteria, !coperta) : ""}${d.provini && !coperta ? cartaProvini(d.provini, bottonePrevisto) : ""}${coperta ? "" : gruppo("", [rigaMercato()])}${righePareri()}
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
      ${gruppo("", [rigaGiovani(), rigaMercato()])}${righePareri()}${ultime}`;
  }
  return `<div class="carta evidenza"><h2>${titolo}: tocca a te</h2>
      <p>Scelta <b>${d.scelta}</b> di ${d.totale} · giro ${d.giro}${d.posti != null ? ` · ti mancano ${d.posti} giocatori` : ""}</p>
      ${contaRuoli(d.ruoli, d.minimi, d.obiettivo)}
      <p class="tenue piccolo">Ruoli che puoi scegliere ora: ${d.ammessi.map((r) => RUOLI_BREVI[r]).join(", ")}.
      Osservatori: ${stato.incarichi} incarichi (ogni incarico restringe la stima di un giocatore)${stato.staff && stato.staff.osservatore ? `; il tuo capo osservatore rende di più in ${esc(stato.staff.osservatore.specialita)}` : ""}.</p>
      <div class="bottoni"><button class="bottone secondario" data-azione="scelta-auto">Scegli per me</button>
        <button class="bottone secondario" data-azione="completa-draft">Completa il draft</button></div></div>
    ${gruppo("", [rigaGiovani(), rigaMercato()])}${righePareri()}${filtriElenco(d.ammessi)}
    ${ultime}`;
}

// LEG176: chi hai scelto al draft è già in rosa, ma fino all'inizio della stagione puoi non farlo firmare
function rigaGiovani() {
  const xs = stato.scelti_draft || [];
  return xs.length > 0 && tendina("giovani", `<h3>I giovani che hai scelto</h3>
    <p class="piccolo">Firmano da soli. Se uno non ti serve più puoi rinunciare: nel monte non resta niente, diventa svincolato e fino all'estate dopo non lo puoi prendere.</p>
    <div class="lista">${xs.map((g) => `<div class="voce toccabile" data-giocatore="${esc(g.id)}">${posB(g.pos)}<div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}</div>
        <div class="dett">${g.eta} anni · ${num(g.stip)} × ${stagioni(g.anni)}</div></div>
      <div class="valore">${g.min}–${g.max}${potenziale(g)}<button class="bottone secondario piccolo" data-azione="rinuncia" data-id="${esc(g.id)}">Rinuncia</button></div></div>`).join("")}</div>`,
  xs.length === 1 ? esc(xs[0].nome) : tanti(xs.length, "giovane", "giovani"));
}

// LEG177: i provini prima del draft
const cartaProvini = ([fatti, inviti], altro) => `<div class="carta"><h3 style="margin-top:0">Provini</h3>
    <p class="piccolo">${fatti < inviti ? `Prima di cominciare puoi vedere da vicino ${inviti} giovani: la loro stima si stringe.${fatti ? ` Ne hai già visti ${fatti}.` : ""} Gli inviti che non usi li fanno gli osservatori quando parte il draft.`
      : `Hai visto da vicino ${inviti} giovani: le loro stime ora sono più strette.`}</p>
    <div class="bottoni"><button class="bottone secondario piccolo" data-azione="provini">${fatti < inviti ? `Scegli chi invitare (${inviti - fatti})` : "Rivedi i provini"}</button>${altro}</div></div>`;
function htmlProvini(p) {
  const voce = (g, destra, dett = "") => `<div class="voce toccabile" data-giocatore="${esc(g.id)}">${posB(g.pos)}<div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}${seguito(g.id)}</div>
      <div class="dett">${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${dett || `atteso ${g.posto}°`}</div></div><div class="valore">${g.min}–${g.max}${potenziale(g)}${destra}</div></div>`;
  const vengono = p.giovani.filter((g) => g.viene), altri = p.giovani.filter((g) => !g.viene);
  return `<p class="piccolo">${p.aperti ? `${p.rimasti ? `Puoi invitare ancora <b>${tanti(p.rimasti, "giovane", "giovani")}</b>.` : "Hai usato tutti gli inviti."} ${p.prima_scelta ? `La tua prima scelta è la n. ${p.prima_scelta}` : "Non hai scelte"}${altri.length ? `: chi si aspetta di essere preso tra i primi ${p.dal - 1} non viene` : ""}.`
    : "I provini si fanno d'estate, prima che cominci il draft."}</p>
    ${p.aperti && p.rimasti && vengono.length ? '<div class="bottoni" style="margin-bottom:12px"><button class="bottone secondario" data-azione="provini-staff">Fai scegliere agli osservatori</button></div>' : ""}
    ${p.fatti.length ? `<h3>Già visti</h3><div class="lista">${p.fatti.map((g) => voce(g, "", `prima ${g.prima[0]}–${g.prima[1]}`)).join("")}</div>` : ""}
    ${vengono.length ? `<div class="testa-lista"><h3>${p.rimasti ? "Chi puoi invitare" : "Gli altri"}</h3>${sceltaOrdine("provini", ["posto", "stima", "potenziale", "eta"])}</div>
      <div class="lista">${aPezzi(inOrdine(vengono, "provini").map((g) => voce(g, p.rimasti ? `<button class="bottone piccolo" data-azione="provino" data-id="${esc(g.id)}">Invita</button>` : "")), 25)}</div>` : ""}
    ${altri.length ? `<h3>Non vengono</h3><div class="lista">${aPezzi(altri.map((g) => voce(g, "")), 5)}</div>` : ""}`;
}
async function mostraProvini() {
  const p = await perFoglio("provini");
  if (p) apriFoglio(`<h2>Provini</h2><div id="provini">${htmlProvini(p)}</div>`);
}
// L'elenco dei provini può stare in un foglio coperto dalla scheda di un giovane: si aggiorna anche lì
async function rifaiProvini() {
  const p = await chiama("provini");
  for (const dove of [document, ...fogliSotto.map((f) => f.nodi)]) {
    const el = dove.querySelector("#provini");
    if (el) el.innerHTML = htmlProvini(p);
  }
}

// LEG178: il draft previsto
function htmlPrevisto(p, quanti = 100) {
  if (!p.righe.length) return '<p class="tenue piccolo">Il primo draft previsto esce prima del campionato, poi si rifà alla fine di ogni mese.</p>';
  const e = p.esito, s = p.scorso, conto = (x) => `${tanti(x.giuste, "scelta indovinata", "scelte indovinate")} su ${x.fatte}, e ${x.nel_giro} dei giovani previsti ${x.nel_giro === 1 ? "è uscito" : "sono usciti"} al primo giro`;
  return `${e ? `<p class="piccolo">Finora: ${conto(e)}.</p>` : ""}<div class="lista">${aPezzi(p.righe.map((r) => `<button class="voce ${r.club === stato.utente ? "mia" : ""}" data-giocatore="${esc(r.id)}"><b class="posto">${r.k}°</b>${posB(r.pos)}
      <div class="corpo"><div class="nome">${esc(r.nome)}</div><div class="dett a-capo">${pallino(r.colori)}${esc(r.nome_club)}${r.da ? ` <span class="tenue">(da ${esc(r.da)})</span>` : ""}</div>
        ${r.vero ? `<div class="etichette-voce">${r.vero[0] === r.id ? '<span class="etichetta verde">indovinata</span>' : `<span class="etichetta">scelto ${esc(r.vero[1])}${r.vero[2] ? ` · ${r.vero[2]}` : ""}</span>`}</div>` : ""}</div>
      <div class="valore"><small>${r.eta} anni</small><small>${r.nuovo ? '<span class="t-verde">nuovo</span>' : frecciaPosti(r.mossa)}</small></div></button>`), quanti)}</div>
    <p class="tenue piccolo">${p.definitivo ? "Con l'ordine vero delle scelte." : "L'ordine è quello che ci sarebbe con la classifica di adesso, o con la classifica di forza se il campionato non è cominciato."}
      Lo scrivono gli esperti: conoscono la fama dei giovani, i ruoli che mancano ai club e qualche voce. Sbagliano spesso, e non cambia niente nella lega.${s ? ` Nel draft della stagione ${s.stagione}: ${conto(s)}.` : ""}</p>`;
}
const uscitaPrevisto = (p) => (!p.nome ? "" : p.nome === "oggi" ? " · a oggi" : p.nome.startsWith("prima") ? ` · ${p.nome}` : ` · fine ${p.nome}`);
async function mostraPrevisto() {
  const p = await perFoglio("previsto");
  if (p) apriFoglio(`<h2>Draft previsto${esc(uscitaPrevisto(p))}</h2>${htmlPrevisto(p)}`);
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
  const tb = await perFoglio("tabellone_draft");
  if (!tb) return;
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
    ${daRispondere() ? cartaRichieste() : ""}${gruppo("Prima di cominciare", [rigaAllenamento(), rigaSpogliatoio(), rigaStaff(), rigaCassa(), !daRispondere() && rigaRichieste()])}`;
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
  if (ev.target.dataset.ordina) {
    ordini[ev.target.dataset.ordina] = ev.target.value;
    if (ev.target.closest("#provini")) rifaiProvini().catch((e) => avviso(e.message)); else disegna();
  }
  if (ev.target.dataset.calcia) azione("scegli_calcia", { quale: ev.target.dataset.calcia, id: ev.target.value || null }, null, true).then((s) => s && mostraCalci(true));
  if (ev.target.id === "opz-diretta") localStorage.setItem(CHIAVE_DIRETTA, ev.target.checked ? "si" : "no");
  if (ev.target.id === "n-tetto") $("#n-tetto-libero").hidden = ev.target.value !== "Personalizzato";   // la cifra scelta a mano
  if (ev.target.id === "n-squadre") {
    const n = Number(ev.target.value), pos = $("#n-posizione");
    $("#n-squadre-nota").textContent = notaSquadre(n);
    $("#n-nomi-massimo").textContent = n - 1;
    pos.innerHTML = opzioniPosizione(n, Number(pos.value) <= n ? pos.value : "");
  }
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
    : `Coppa: entri ${(cp.nomi || [])[1] === "Quarti" ? "ai quarti" : "agli ottavi"}; prima si gioca il turno preliminare dopo la giornata ${p.dopo}.`;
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
        L'approccio di ogni partita lo sceglie il tecnico, se non gli dici niente, da come vede la differenza di forza: chi analizza bene gli avversari sbaglia meno${t.ultimo_approccio ? `; nell'ultima partita è stato ${APPROCCI[t.ultimo_approccio]}` : ""}.</p>
      ${t.piano ? `<h3>Prossima partita: ${esc(t.piano.nome)}</h3><p class="piccolo">${pianoInBreve(t.piano)}</p>
        <div class="bottoni"><button class="bottone secondario piccolo" data-azione="prepara">Prepara la partita</button></div>` : ""}
      ${t.indicazioni.length ? `<h3>Chi gioca</h3>${elencoIndicazioni(t.indicazioni)}` : ""}
      ${t.calci && inPartita() ? `<h3>Rigori, punizioni e finali</h3><p class="piccolo">${calciInBreve(t.calci)}</p>
        <div class="bottoni"><button class="bottone secondario piccolo" data-azione="calci">Scegli chi calcia e come finire</button></div>` : ""}
      <h3>Priorità della prossima partita</h3>${sceltaPriorita(t.priorita, false)}
      ${stato.fase === "playoff" ? '<p class="tenue piccolo">Nei playoff si parte da massima, come fanno tutti i club; la scelta vale per una partita.</p>' : ""}
      ${stato.coppa_viva ? `<h3>Priorità in coppa</h3>${sceltaPriorita(t.priorita_coppa, true)}<p class="tenue piccolo">Vale per tutti i turni di coppa, finché non la cambi.</p>` : ""}
      ${t.girone == null ? "" : `<h3>Discorso alla squadra</h3>${discorso}`}</div>`;
}

// LEG174-LEG175: chi tira rigori e punizioni, e che cosa fare nei finali di gara
const CALCI = { rigori: ["Rigori", "Calcia per primo anche quando la coppa o i playoff si decidono ai rigori."], punizioni: ["Punizioni", "Quelle da cui si può tirare in porta."] };
const FINALI = {
  sotto: ["Quando perdi", "dal 60°", { "": ["Decide il tecnico", "Va un po' più avanti."], avanti: ["Tutti avanti", "Rimonti un po' più spesso, ma lasci spazio: quando va male perdi con più gol di scarto."],
    ordine: ["In ordine", "Non ti scopri: subisci meno gol, ma rimonti più di rado."] }],
  sopra: ["Quando vinci", "dal 70°", { "": ["Decide il tecnico", "Si copre un po'."], gioca: ["Continuare a giocare", "Cerchi un altro gol: aiuta la differenza reti, ma qualche volta ti riprendono. Va bene se sei più forte."],
    chiudi: ["Difendere il risultato", "Si segna poco da tutte e due le parti. Va bene contro chi è più forte."] }],
  pari: ["Quando sei in parità", "negli ultimi 20 minuti", { "": ["Decide il tecnico", "Frena un po', di più se è prudente."], vinci: ["Provare a vincere", "Non freni: più vittorie e più sconfitte. Va bene se sei più forte."],
    tieni: ["Tenere il pari", "Freni la partita. Va bene contro chi è più forte."] }] };
function calciInBreve(c) {
  const scelte = [...c.calci.map(([q, id, nome]) => `${CALCI[q][0].toLowerCase()} a <a data-giocatore="${esc(id)}">${esc(nome)}</a>`),
    ...Object.entries(c.finali).map(([q, k]) => `${FINALI[q][0].toLowerCase()} ${FINALI[q][2][k][0].toLowerCase()}`)];
  return scelte.length ? `Hai scelto: ${scelte.join("; ")}.` : "Decide tutto il tecnico: calcia il più bravo in campo.";
}
async function mostraCalci(alPosto = false) {
  const c = await perFoglio("calci");
  if (!c) return;
  const calcio = ([k, [nome, nota]]) => {
    const x = c.calci[k], suo = x.voci.find((v) => v[0] === x.tecnico), scelto = x.voci.find((v) => v[0] === x.scelto);
    const voce = (v) => `<option value="${esc(v[0])}" ${v[0] === x.scelto ? "selected" : ""}>${v[3]} · ${esc(v[1])} (${v[2]})</option>`;
    return `<div class="riga-form"><label for="calcia-${k}">${nome}</label><select id="calcia-${k}" data-calcia="${k}">
        <option value="">Decide il tecnico${suo ? `: ora ${esc(suo[1])}` : ""}</option>
        <optgroup label="Titolari probabili">${x.voci.filter((v) => v[4]).map(voce).join("")}</optgroup><optgroup label="Gli altri">${x.voci.filter((v) => !v[4]).map(voce).join("")}</optgroup></select>
      <p class="tenue piccolo">${nota}${scelto ? ` Se ${esc(scelto[1])} non è in campo, calcia il più bravo tra gli altri.` : ""}</p></div>`;
  };
  apriFoglio(`<h2>Rigori, punizioni e finali</h2>
    <p class="tenue piccolo">Non costa niente e vale in tutte le partite, finché non cambi idea.</p>
    <div class="carta"><h3 style="margin-top:0">Chi calcia</h3>${Object.entries(CALCI).map(calcio).join("")}
      <p class="tenue piccolo">Il numero è quanto è bravo a calciare, da 1 a 99, secondo le tue stime: il tecnico può pensarla in un altro modo.</p></div>
    ${Object.entries(FINALI).map(([q, [titolo, quando, scelte]]) => {
      const ora = c.finali[q] || "";
      return `<div class="carta"><h3 style="margin-top:0">${titolo} <span class="tenue piccolo">${quando}</span></h3>
        <div class="filtri">${Object.entries(scelte).map(([k, [nome]]) => `<button class="chip ${k === ora ? "attiva" : ""}" data-azione="scegli-finale" data-quando="${q}" data-cosa="${k}" ${k === ora ? 'aria-pressed="true"' : ""}>${nome}</button>`).join("")}</div>
        <p class="piccolo">${scelte[ora][1]}</p></div>`;
    }).join("")}`, alPosto);
}

// LEG172-LEG173: quello che hai chiesto al tecnico: chi gioca, chi riposa e come affrontare un avversario
const INDICAZIONI = { minuti: ["Più minuti", "più minuti", ""], titolare: ["Titolare", "titolare", "verde"], riposo: ["Riposa", "a riposo", "gialla"] };
const etichettaIndicazione = (id) => {
  const i = ((stato.tattica || {}).indicazioni || []).find((x) => x[0] === id);
  return i ? `<span class="etichetta ${INDICAZIONI[i[2]][2]}">${INDICAZIONI[i[2]][1]}</span>` : "";
};
const elencoIndicazioni = (xs) => xs.map(([id, nome, tipo]) => `<div class="piccolo"><a data-giocatore="${esc(id)}">${esc(nome)}</a>: ${INDICAZIONI[tipo][1]}</div>`).join("");
const pianoInBreve = (p) => (p.approccio || p.marca ? `Hai chiesto: ${[p.approccio && `approccio ${APPROCCI[p.approccio]}`, p.marca && "marcatura a uomo sul più forte"].filter(Boolean).join(" e ")}.` : "Decide tutto il tecnico.");
const inPartita = () => ["stagione", "meta_stagione", "playoff"].includes(stato.fase) && Boolean(stato.tecnico);
function schedaIndicazione(g) {
  if (g.club !== stato.utente || !inPartita()) return "";
  const ora = g.indicazione || "";
  const spiega = { "": "Il tecnico sceglie da solo.", minuti: "Il tecnico lo tiene più in conto quando fa la formazione.",
    titolare: "Parte titolare finché non cambi idea, se sta bene e non è squalificato.", riposo: "Salta la prossima giornata, poi decide di nuovo il tecnico." }[ora];
  return `<div class="carta"><h3 style="margin-top:0">Che cosa chiedi al tecnico?</h3>
    <div class="filtri">${[["", ["Decide lui"]], ...Object.entries(INDICAZIONI)].map(([k, [n]]) => `<button class="chip ${k === ora ? "attiva" : ""}" data-azione="indica" data-id="${esc(g.id)}" data-cosa="${k}" ${k === ora ? 'aria-pressed="true"' : ""}>${n}</button>`).join("")}</div>
    <p class="piccolo">${spiega}</p>
    <p class="tenue piccolo">Se accetta, «Più minuti» costa 4 punti del vostro rapporto (al massimo 2 giocatori), «Titolare» 2 (al massimo 3). Il riposo non costa niente (al massimo 3).</p></div>`;
}
const SPIEGA_APPROCCIO = { "": "Sceglie il tecnico, da come vede la differenza di forza.", prudente: "Meno gol fatti e meno subiti. Va bene contro chi è più forte.",
  equilibrato: "Va bene tra squadre di forza simile.", propositivo: "Più gol fatti e più subiti. Va bene contro chi è più debole." };
async function mostraPiano(club = null, alPosto = false) {
  const p = await perFoglio("piano", club == null ? {} : { club });
  if (!p) return;
  const u = p.uomo, ora = p.approccio || "", serve = u && u.scarto >= 11;
  const cambia = (approccio, marca) => `data-azione="cambia-piano" data-n="${p.n}" data-approccio="${approccio}" data-marca="${marca ? 1 : ""}"`;
  apriFoglio(`<h2>Contro ${esc(p.nome)}</h2>
    <p class="tenue piccolo">Quello che scegli vale in tutte le partite di questa stagione contro di loro.</p>
    ${p.forza ? `<div class="cifre due"><div class="cifra"><b>${num(p.forza[0], 1)}</b><span>il tuo undici</span></div><div class="cifra"><b>${num(p.forza[1], 1)}</b><span>il loro, secondo le tue stime</span></div></div>` : ""}
    <div class="carta"><h3 style="margin-top:0">Approccio</h3>
      <div class="filtri">${["", ...p.approcci].map((k) => `<button class="chip ${k === ora ? "attiva" : ""}" ${cambia(k, p.marca)}>${k ? APPROCCI[k][0].toUpperCase() + APPROCCI[k].slice(1) : "Decide il tecnico"}</button>`).join("")}</div>
      <p class="piccolo">${SPIEGA_APPROCCIO[ora]}</p></div>
    <div class="carta"><h3 style="margin-top:0">Marcatura a uomo</h3>
      ${u ? `<p class="piccolo"><a data-giocatore="${esc(u.id)}">${esc(u.nome)}</a> (${esc(u.pos)}) vale ${num(u.scarto, 0)} punti più dei compagni. Lo marcherebbe <a data-giocatore="${esc(u.marcatore_id)}">${esc(u.marcatore)}</a>:
          lui rende ${num(u.toglie, 1)} punti in meno, il tuo ${num(u.costa, 0)} in meno.</p>
        <div class="filtri"><button class="chip ${p.marca ? "" : "attiva"}" ${cambia(ora, false)}>No</button><button class="chip ${p.marca ? "attiva" : ""}" ${cambia(ora, true)}>Marcalo a uomo</button></div>
        <p class="tenue piccolo">${serve ? "Dipendono molto da lui: marcarlo può convenire." : "Non dipendono abbastanza da lui: di solito non conviene."}</p>`
      : '<p class="piccolo">Nella loro squadra nessuno spicca abbastanza: marcare a uomo non serve.</p>'}</div>
    ${stato.tattica && stato.tattica.indicazioni.length ? `<div class="carta"><h3 style="margin-top:0">Chi gioca</h3>${elencoIndicazioni(stato.tattica.indicazioni)}</div>` : ""}
    <p class="tenue piccolo">Per dire chi parte titolare e chi riposa apri la scheda di un tuo giocatore, dalla Rosa.</p>`, alPosto);
}
async function cambiaPiano(club, approccio, marca) {
  const s = await azione("piano_avversario", { club, approccio: approccio || null, marca }, null, true);
  return s && mostraPiano(club, true);
}

function ufficioStagione() {
  const p = stato.prossima;
  // squadre dispari: in questa giornata la tua squadra riposa (anche all'ultima, quando non hai più partite)
  const riposa = p ? p.g !== stato.giornata + 1 : stato.giornata < stato.giornate;
  return `<div class="carta evidenza">
      ${riposa ? `<h2>Giornata ${stato.giornata + 1}: riposi</h2>`
        : p ? `<h2>Giornata ${p.g}: ${p.casa ? `${esc(stato.club.nome)} – ${esc(p.avv)}` : `${esc(p.avv)} – ${esc(stato.club.nome)}`}</h2>` : "<h2>Campionato</h2>"}
      <div class="cifre"><div class="cifra"><b>${stato.posizione ? `${stato.posizione}°` : "–"}</b><span>posizione</span></div>
        <div class="cifra"><b>${stato.obiettivo[0]}–${stato.obiettivo[1]}</b><span>obiettivo</span></div>
        <div class="cifra"><b>${stato.giornata}/${stato.giornate}</b><span>giornate</span></div></div>
      ${p && !riposa ? `<p class="piccolo prossima">${dataBreve(p.data)}${p.derby ? ` ${etichettaDerby(p.derby)}` : ""}${p.ex && p.ex.length ? ` · ${p.ex.length === 1 ? "ex" : "gli ex"} in campo con te: ${p.ex.map(([id, n]) => `<a data-giocatore="${esc(id)}">${esc(n)}</a>`).join(", ")}` : ""}${p.ex_loro && p.ex_loro.length
        ? ` · con loro: ${p.ex_loro.map(([id, n]) => `<a data-giocatore="${esc(id)}">${esc(n)}</a>`).join(", ")}, ${p.ex_loro.length === 1 ? "tuo ex" : "tuoi ex"}` : ""}</p>` : ""}
      ${riposa ? `<p class="piccolo">In questa giornata la tua squadra non gioca${p ? `: la prossima partita è alla giornata ${p.g}, ${p.casa ? "in casa con" : "a casa di"} ${esc(p.avv)}` : ""}.</p>` : ""}
      <p class="tenue piccolo">Mandato: ${esc(stato.mandato)}</p>
      <div class="bottoni"><button class="bottone" data-azione="gioca-giornata">Gioca la giornata</button>
        <button class="bottone secondario" data-azione="gioca-tutto">${stato.giornata < stato.giornate / 2 ? "Fino a metà stagione" : "Fino alla fine"}</button>
        ${stato.tattica && stato.tattica.piano && !riposa && stato.tecnico ? '<button class="bottone secondario" data-azione="prepara">Prepara la partita</button>' : ""}</div>
      ${opzioneDiretta()}</div>
    ${daRispondere() ? cartaRichieste() : ""}
    ${stato.scambi && stato.scambi.ricevute.length ? gruppo("", [rigaMercato()]) : ""}
    ${gruppo("Il campionato", righeCampionato())}
    ${gruppo("La squadra", [rigaTattica(), rigaSpogliatoio(), rigaAllenamento()])}
    ${gruppo("Il club", [!(stato.scambi && stato.scambi.ricevute.length) && rigaMercato(), !daRispondere() && rigaRichieste(), rigaRapporto()])}`;
}

// Com'è andata a te una partita, con il colore: «vinta 2–1»
function esitoMio(m) {
  const mio = m.casa === stato.utente ? 0 : 1, a = m.gol[mio], b = m.gol[1 - mio];
  const d = m.passa == null ? a - b : m.passa === stato.utente ? 1 : -1;
  return [`${d > 0 ? "vinta" : d < 0 ? "persa" : "pari"} ${a}–${b}${m.rigori ? " ai rigori" : ""}`, d > 0 ? "t-verde" : d < 0 ? "t-rossa" : ""];
}
// L'ultima giornata, la coppa e la classifica
function righeCampionato() {
  if (!campionato) return [];
  const [c, cp] = campionato;
  const mia = (m) => m.casa === stato.utente || m.ospite === stato.utente;
  const io = c.righe.findIndex((r) => r.n === stato.utente), da = Math.max(0, io - 3);
  const partita = c.ultima.find(mia), [nota, colore] = partita ? esitoMio(partita) : ["riposo", ""];
  const turno = cp.attiva && cp.turni.length && cp.turni[cp.turni.length - 1].giornata === c.giornata ? cp.turni[cp.turni.length - 1] : null;
  const mioTurno = turno ? turno.partite.filter(mia) : [];
  const [notaCoppa, coloreCoppa] = mioTurno.length ? esitoMio(mioTurno[0]) : !cp.attiva ? [] : cp.vincitore ? [cp.eliminato ? `vinta da ${esc(cp.vincitore)}` : "l'hai vinta", cp.eliminato ? "" : "t-verde"]
    : cp.eliminato ? ["sei fuori", ""] : [`${cp.prossimo.nome.toLowerCase()} dopo la ${cp.prossimo.dopo}ª`, ""];
  return [
    c.ultima.length && tendina("giornata", `<h3>Giornata ${c.giornata}</h3>${partita ? "" : '<p class="tenue piccolo">La tua squadra ha riposato.</p>'}${partite(c.ultima)}`, nota, { colore }),
    cp.attiva && tendina("coppa", `<h3>Coppa</h3>${mioTurno.length ? `<p class="tenue piccolo">${esc(turno.nome)}</p>${partiteCoppa(mioTurno)}` : ""}
      <p class="tenue piccolo">${statoCoppa(cp)}</p><div class="bottoni"><button class="bottone secondario piccolo" data-azione="vai-lega" data-sezione="coppa">Tutta la coppa</button></div>`, notaCoppa, { colore: coloreCoppa }),
    c.ultima.length && tendina("classifica", `<h3>Classifica</h3>${tabellaClassifica(c.righe.slice(da, io + 4), da)}
      <div class="bottoni"><button class="bottone secondario piccolo" data-azione="vai-lega" data-sezione="classifica">Classifica completa</button></div>`, `${io + 1}° · ${tanti(c.righe[io].pt, "punto", "punti")}`)];
}

function ufficioMeta() {
  return `<div class="carta evidenza"><h2>Fine del girone d'andata</h2>
      <div class="cifre"><div class="cifra"><b>${stato.posizione}°</b><span>posizione</span></div>
        <div class="cifra"><b>${stato.obiettivo[0]}–${stato.obiettivo[1]}</b><span>obiettivo</span></div></div>
      <p>Puoi cambiare tecnico adesso, una sola volta in questa stagione. Il mandato resta lo stesso.
        ${stato.scambi ? "È aperta anche la finestra di scambi di metà stagione: si chiude quando riparte il campionato." : ""}</p>
      <div class="bottoni"><button class="bottone" data-azione="continua-meta">Continua con ${esc(stato.tecnico ? stato.tecnico.nome : "il traghettatore")}</button></div></div>
    ${daRispondere() ? cartaRichieste() : ""}
    ${gruppo("La squadra", [rigaTattica(), rigaSpogliatoio(), rigaAllenamento()])}
    ${gruppo("Il club", [rigaMercato(), !daRispondere() && rigaRichieste(), rigaRapporto(), rigaCassa(),
      tendina("cambia-tecnico", `<h3>Cambia tecnico</h3><p class="tenue piccolo">Chi arriva ora costa metà stipendio per questa stagione${stato.tecnico && stato.tecnico.uscita ? `; l'esonero di ${esc(stato.tecnico.nome)} costa ${num(stato.tecnico.uscita)} crediti` : ""}.</p>${sceltaDurata()}${elencoTecnici(stato.tecnici)}`,
        tanti(stato.tecnici.length, "libero", "liberi"))])}
    ${stato.scambi ? `<h2>Scambi di metà stagione</h2>${bloccoScambi()}` : ""}`;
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
        <button class="bottone secondario" data-azione="gioca-tutto">Fino alla fine</button></div>
      ${vivo ? opzioneDiretta() : ""}</div>
    ${vivo ? gruppo("", [rigaTattica()]) : ""}${htmlPlayoff(p)}`;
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

// Il riepilogo di una stagione: la testa, i traguardi e le parti, tutte aperte nella Storia e in tendine nell'Ufficio
function testaStagione(r, bottone = "") {
  const u = r.utente;
  const esito = u.posizione < u.obiettivo[0] ? "sopra l'obiettivo" : u.posizione > u.obiettivo[1] ? "sotto l'obiettivo" : "obiettivo centrato";
  return `<div class="carta evidenza"><h2>Stagione ${r.stagione}: ${u.posizione}° posto</h2>
      <p>${esc(u.club)} · obiettivo ${u.obiettivo[0]}°–${u.obiettivo[1]}° · <b>${esito}</b></p>
      <div class="cifre due"><div class="cifra"><b>${u.fiducia_prima} → ${u.fiducia_dopo}</b><span>fiducia</span></div>
        <div class="cifra parola"><b>${esc(r.campione)}</b><span>campione${r.playoff ? " (playoff)" : ""}</span></div>
        ${r.playoff ? `<div class="cifra parola"><b>${esc(r.primo)}</b><span>1° in campionato</span></div>` : ""}
        ${r.coppa ? `<div class="cifra parola"><b>${esc(r.coppa)}</b><span>coppa${u.coppa ? ` · tu: ${esc(u.coppa)}` : ""}</span></div>` : ""}</div>
      ${r.playoff ? `<p class="piccolo">Playoff: ${u.playoff === "campione" ? "<b>hai vinto il titolo</b>" : u.playoff ? `ti sei fermato ${FERMATO[u.playoff] || u.playoff}` : "non li hai giocati"}.</p>` : ""}
      <p class="tenue piccolo">Tecnico: ${esc(u.tecnico)} · mandato: ${esc(u.mandato)}</p>
      <div class="bottoni">${bottone}<button class="bottone secondario" data-azione="condividi-stagione" data-stagione="${r.stagione}">Condividi la stagione</button></div></div>
    ${r.traguardi && r.traguardi.length ? `<div class="carta"><h3 style="margin-top:0">Traguardi raggiunti</h3><p class="etichette" style="margin-bottom:0">${r.traguardi.map((n) => `<span class="etichetta premio">★ ${esc(n)}</span>`).join("")}</p></div>` : ""}`;
}
const partiStagione = (r) => ({
  andamento: cartaAndamento("Andamento in campionato", r.utente.andamento, r.classifica.length, r.utente.obiettivo),
  classifica: `<h3>Classifica finale</h3><div class="carta">${tabellaClassifica(r.classifica, 0, r.utente.obiettivo)}</div>`,
  marcatori: `<h3>Marcatori</h3><div class="carta">${r.marcatori.map((m, i) => `<div class="piccolo">${i + 1}. <a data-giocatore="${esc(m.id)}">${esc(m.nome)}</a> <span class="tenue">${esc(m.club)}</span> — ${m.gol} gol</div>`).join("")}</div>`,
});
function riepilogo(r) {
  const p = partiStagione(r);
  return testaStagione(r) + (r.playoff ? htmlPlayoff(r.playoff) : "") + htmlPremi(r) + p.andamento + p.classifica + p.marcatori;
}
function righeStagione(r) {
  const p = partiStagione(r), u = r.utente, capo = r.marcatori[0], premi = r.premi && r.premi.giocatore;
  return gruppo("La stagione", [
    r.playoff && tendina("fs-playoff", `<h3>Playoff</h3>${htmlPlayoff(r.playoff)}`, u.playoff === "campione" ? "hai vinto il titolo" : `campione ${esc(r.campione)}`),
    tendina("fs-premi", htmlPremi(r), premi ? esc(premi.nome) : ""),
    tendina("fs-andamento", p.andamento, `${u.posizione}° posto`, { titolo: "Andamento" }),
    tendina("fs-classifica", p.classifica, `1° ${esc(r.classifica[0].nome)}`),
    tendina("fs-marcatori", p.marcatori, capo ? `${esc(capo.nome)}, ${capo.gol} gol` : "")]);
}

// ------------------------------------------------------------ traguardi della carriera (LEG136)
function cartaTraguardi(lista) {
  if (!lista || !lista.length) return "";
  const fatti = lista.filter((t) => t.stagione != null).sort((a, b) => a.stagione - b.stagione);
  const voce = (t) => `<div class="traguardo ${t.stagione != null ? "fatto" : ""}"><span class="medaglia">★</span>
      <div><b>${esc(t.nome)}</b><div class="tenue piccolo">${esc(t.testo)}</div></div>${t.stagione != null ? `<small>stagione ${t.stagione}</small>` : ""}</div>`;
  const mancano = lista.filter((t) => t.stagione == null);
  return `<div class="carta"><h3 style="margin-top:0">Traguardi · ${fatti.length} su ${lista.length}</h3>
      ${fatti.length ? fatti.map(voce).join("") : '<p class="tenue piccolo">Nessun traguardo ancora: li ottieni a fine stagione.</p>'}
      ${mancano.length ? `<details class="traguardi-mancanti"><summary>Da raggiungere (${mancano.length})</summary>${mancano.map(voce).join("")}</details>` : ""}</div>`;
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
      ${riga("Rivelazione dell'anno", p.rivelazione, (x) => `voto medio ${num(x.voto, 2)}, ci si aspettava ${num(x.atteso, 2)} · ${x.eta} anni · ${x.pres} presenze · ${x.gol} gol · ${x.assist} assist`, gioc(p.rivelazione || {}))}
      ${riga("Miglior portiere", p.portiere, (x) => `voto medio ${num(x.voto, 2)} · ${x.pres} presenze`, gioc(p.portiere || {}))}
      ${riga("Miglior difensore", p.difensore, numeri, gioc(p.difensore || {}))}
      ${riga("Capocannoniere", capo, (x) => `${x.gol} gol · ${x.ass} assist`, gioc(capo || {}))}
      ${riga("Miglior assistman", p.assistman, (x) => `${x.assist} assist · ${x.gol} gol · ${x.pres} presenze`, gioc(p.assistman || {}))}
      ${riga("Tecnico dell'anno", p.tecnico, (x) => `previsto ${x.previsto}° a inizio stagione, ha chiuso ${x.posizione}°`, `data-tecnico="${esc((p.tecnico || {}).id || "")}"`)}
      <p class="tenue piccolo" style="margin-bottom:0">Ai giocatori va il voto medio più alto tra chi ha giocato almeno metà dei minuti di campionato (giovani: fino a 21 anni).
        La rivelazione è chi ha reso di più rispetto al voto che ci si aspettava dalla sua stima, tra i meno stimati del suo ruolo.
        Capocannoniere e assistman: più gol e più assist. Al tecnico, la scalata più grande rispetto al posto previsto per il suo club.</p></div>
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
  return testaStagione(stato.riepilogo, '<button class="bottone" data-azione="continua">Avanti: l\'estate</button>') + cartaResoconto()
    + righeStagione(stato.riepilogo) + gruppo("Il club", [rigaRapporto(), rigaRichieste()]) + cartaCopia();
}

function ufficioEsonerato() {
  const o = stato.offerte_club;
  return `<div class="carta" style="border-color:#7f1d1d"><h2>La proprietà ti ha esonerato</h2>
      <p>La fiducia è arrivata a zero.${o.length ? " Questi club hanno appena cambiato direttore e ti offrono il posto:" : " Nessun club ti offre il posto."}</p></div>
    <div class="lista">${o.map((c) => `<button class="voce" data-azione="nuovo-club" data-n="${c.n}">${stemma(c.colori, c.nome)}
      <div class="corpo"><div class="nome">${esc(c.nome)}</div><div class="dett">${c.posizione}° nell'ultima stagione · forza della rosa ${num(c.forza, 1)}</div></div></button>`).join("")}</div>
    <div class="bottoni" style="margin-bottom:12px"><button class="bottone pericolo" data-azione="fine-carriera">Chiudi la carriera</button></div>
    ${testaStagione(stato.riepilogo)}${righeStagione(stato.riepilogo)}`;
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
    ${righePareri()}
    ${gruppo("Il club", [rigaCassa(), rigaStaff(), rigaAllenamento()])}
    ${gruppo("Chi puoi prendere", [
      tendina(t ? "tecnici-liberi" : "tecnici-manca", `<h3>Tecnici</h3>${elencoTecnici(stato.tecnici)}`, tanti(stato.tecnici.length, "libero", "liberi"), { aperta: !t }),
      ...RUOLI_STAFF.filter(([r]) => stato.staff_liberi[r]).map(([r, titolo]) => tendina(st[r] ? `liberi-${r}` : `liberi-${r}-manca`,
        `<h3>${titolo.replace(" liberi", "")}</h3><div class="lista">${stato.staff_liberi[r].map((p) => voceStaff(p, true)).join("")}</div>`,
        st[r] ? tanti(stato.staff_liberi[r].length, "libero", "liberi") : "scegline uno", { aperta: !st[r], colore: st[r] ? "" : "t-rossa" }))], sceltaDurata())}`;
}

function ufficioRinnovi() {
  const sc = stato.scadenze;
  const nomi = { opzione: "Esercita l'opzione", prelazione: "Prelazione", rinnovo: "Rinnova", accordo: "Accordo", libera: "Lascia andare" };
  const resta = stato.tetto == null ? null : stato.tetto - stato.monte_rinnovi;
  return `<div class="carta evidenza"><h2>Contratti in scadenza</h2>
      <p>Tetto ingaggi <b>${tettoT(stato.tetto)}</b> · monte con le tue scelte <b>${num(stato.monte_rinnovi)}</b>${resta == null ? "" : ` · resta <b>${num(resta)}</b>`}</p>
      <p class="tenue piccolo">«Rinnova» accetta la cifra che chiede, per la durata normale alla sua età; con «Tratta» scegli tu durata e stipendio. Deve entrare nel tetto insieme agli altri rinnovi che scegli: un bottone spento non entra.
      Chi è scontento chiede di più, e chi è molto scontento non rinnova.
      Gli esordienti hanno anche l'opzione del club (2 stagioni a stipendio doppio). Chi lasci andare diventa svincolato: potrai fargli un'offerta sul mercato, e preferisce un poco il club di prima.</p></div>
    ${righePareri()}
    ${sc.length ? sc.map((g) => `<div class="carta">${voceGiocatore(g, `${num(g.stip)}<small>stipendio</small>`)}
      <div class="bottoni">${[...g.scelte, { tipo: "libera" }].map((s) => `<button class="bottone piccolo ${g.decisione === s.tipo ? "" : "secondario"}"
        data-azione="rinnova" data-id="${esc(g.id)}" data-tipo="${s.tipo}" ${s.entra === false ? "disabled" : ""}>${nomi[s.tipo]}${s.stipendio ? ` · ${num(s.stipendio)} × ${s.anni}` : ""}</button>`).join("")}
        ${g.motivo || g.scelte.some((s) => s.tipo === "accordo") ? "" : `<button class="bottone piccolo secondario" data-azione="tratta-contratto" data-id="${esc(g.id)}">Tratta</button>`}</div>
      ${g.motivo ? `<p class="tenue piccolo">${esc(g.motivo)}.</p>` : ""}</div>`).join("")
    : `<div class="vuoto">Nessun contratto in scadenza</div>`}
    <div class="bottoni"><button class="bottone" data-azione="conferma-rinnovi">Conferma e vai al draft</button></div>
    <p class="tenue piccolo">Puoi anche tagliare un giocatore dalla scheda Rosa: metà dello stipendio resta nel monte per la stagione.</p>`;
}

// ------------------------------------------------------------ pareri del tecnico e dell'analista (LEG150-LEG153)
// Dalla fine della stagione al completamento della rosa. stato.pareri cambia quando possono essere cambiati anche loro: solo
// allora si richiedono al motore. I nomi dei consigli chiedono più tempo e si cercano quando la riga è aperta.
let pareri = { chiave: null, resoconto: null, ruoli: null, consigli: null };
async function leggiPareri() {
  const chiave = `${slotAttivo}|${stato.pareri}`;
  if (chiave === pareri.chiave || (draftInCorso && pareri.resoconto)) return;   // mentre il draft va avanti da solo restano quelli
  const nuovi = { chiave, fase: stato.fase, resoconto: null, ruoli: null, consigli: null };
  if (pareri.fase === stato.fase) nuovi.prima = pareri.consigli || pareri.prima;   // si vedono finché arrivano i nuovi: la pagina non salta
  try {
    [nuovi.resoconto, nuovi.ruoli] = await Promise.all([chiama("resoconto"), chiama("consigli", { nomi: false })]);
    if (nuovi.ruoli && !nuovi.ruoli.bisogni.length) nuovi.consigli = nuovi.ruoli;   // non chiede nessuno: non c'è altro da cercare
  } catch (e) { avviso(e.message); }
  pareri = nuovi;
}
async function caricaConsigli() {
  const box = $("#consigli"), miei = pareri;
  if (!box || miei.consigli || !box.closest("details").open) return;
  miei.attesa = miei.attesa || chiama("consigli");
  try { miei.consigli = await miei.attesa; } catch (e) { miei.attesa = null; throw e; }
  const ora = $("#consigli");
  if (miei !== pareri || !miei.consigli || !ora) return;
  ora.innerHTML = htmlConsigli(miei.consigli);
  ora.classList.remove("ci-pensa");
}

const PERCHE_VOTO = { sorpresa: "ha reso più del previsto", delusione: "ha reso meno del previsto", protagonista: "tra i migliori del suo ruolo",
  sempre: "ha giocato quasi sempre", atteso: "ha fatto quello che ci si aspettava" };
const TRA_CHI = { Portiere: "i portieri", Difensore: "i difensori", Centrocampista: "i centrocampisti", Attaccante: "gli attaccanti" };
const traChi = (d) => (d.posto ? `${d.posto[0]}° su ${d.posto[1]} tra ${TRA_CHI[d.ruolo]}` : "");
const eUltimo = (nomi) => nomi.join(", ").replace(/, ([^,]*)$/, " e $1");

// Per chi è incedibile: «per il tecnico», «per l'analista» o «per tecnico e analista»
const perChi = (d) => (d.per_tecnico && d.per_analista ? "per tecnico e analista" : d.per_tecnico ? "per il tecnico" : "per l'analista");
const incedibile = (id) => (stato.pareri != null && pareri.resoconto ? pareri.resoconto.incedibili.find((d) => d.id === id) : undefined);
const etichettaIncedibile = (id) => { const d = incedibile(id); return d ? `<span class="etichetta verde">incedibile ${perChi(d)}</span>` : ""; };
// Prima di cederlo: che cosa ne pensano tecnico e analista. È un avviso, non un divieto
function notaIncedibili(ids) {
  const xs = ids.map(incedibile).filter(Boolean);
  return xs.length ? `<p class="piccolo t-rossa">${xs.map((d) => `<b>${esc(d.nome)}</b> è incedibile ${perChi(d)}`).join("; ")}.</p>` : "";
}
function motivoIncedibile(d) {
  const t = { forza: "senza di lui l'undici perde troppo", futuro: "può diventare molto più forte" }[d.per_tecnico];
  const a = { resa: "per rendimento è", affare: `costa ${num(d.stip)} crediti e oggi ne chiederebbe ${num(d.mercato)}; per rendimento è` }[d.per_analista];
  return [t && `<b>Tecnico:</b> ${t}.`, a && `<b>Analista:</b> ${a} ${traChi(d)}.`].filter(Boolean).join(" ");
}

const vocePagella = (d) => `<button class="voce" data-giocatore="${esc(d.id)}">${posB(d.pos)}
    <div class="corpo"><div class="nome">${esc(d.nome)} ${fasciaB(d.fascia)}</div>
      <div class="dett a-capo">${tanti(d.pres, "presenza", "presenze")} · ${d.gol} gol · ${d.ass} assist · voto medio ${num(d.voto)}<br>${traChi(d)}${d.perche ? ` · ${PERCHE_VOTO[d.perche]}` : ""}</div>
      ${d.dove || d.diff ? `<div class="etichette-voce">${d.diff ? `<span class="etichetta ${d.diff > 0 ? "verde" : "rossa"}">${d.diff > 0 ? "cresciuto" : "calato"} di ${num(Math.abs(d.diff), 1)}</span>` : ""}${d.dove ? `<span class="etichetta">${d.dove === "ritirato" ? "si ritira" : "non è più con te"}</span>` : ""}</div>` : ""}</div>
    <div class="valore">${d.tecnico != null ? `${num(d.tecnico, 1)}<small>tecnico</small>` : ""}${d.analista != null ? `${num(d.analista, 1)}<small>analista</small>` : ""}</div></button>`;

function cartaResoconto() {
  const r = pareri.resoconto;
  if (!r) return "";
  const cambi = Object.fromEntries(r.andamento.map((d) => [d.id, d.diff]));
  const nomi = (chi) => eUltimo(r.migliori[chi].map((id) => esc(r.pagelle.find((d) => d.id === id).nome)));
  const righe = r.pagelle.map((d) => vocePagella({ ...d, diff: cambi[d.id] }));
  const incedibili = r.incedibili.map((d) => `<div class="blocco-voce">${voceGiocatore({ ...d, inf: null, squal: 0, diff: 0 })}<p class="piccolo">${motivoIncedibile(d)}${d.scade ? ' <span class="t-rossa">È in scadenza.</span>' : ""}</p></div>`);
  const mossi = r.andamento.filter((d) => d.diff), su = mossi.filter((d) => d.diff > 0), giu = mossi.filter((d) => d.diff < 0).sort((a, b) => a.diff - b.diff);
  const chi = (d) => `<a data-giocatore="${esc(d.id)}">${esc(d.nome)}</a> <b class="${d.diff > 0 ? "t-verde" : "t-rossa"}">${segno(d.diff)}</b>`;
  return `<div class="carta"><h2>Il resoconto della stagione</h2>
      <p class="tenue piccolo">Voti da 4 a 10 a chi ha giocato almeno un quarto dei minuti. ${r.analista ? `${esc(r.analista)}, l'analista, guarda solo i numeri.` : "Con un analista avresti anche il giudizio dei numeri."}
        ${r.tecnico ? `${esc(r.tecnico)}, il tecnico, conta anche quanto ci si aspettava da ognuno.` : ""}</p>
      <h3>Chi ha reso meglio</h3>
      ${righe.length ? `${r.migliori.tecnico.length || r.migliori.analista.length ? `<p class="piccolo">${[r.migliori.tecnico.length && `Per il tecnico <b>${nomi("tecnico")}</b>.`, r.migliori.analista.length && `Per l'analista <b>${nomi("analista")}</b>.`].filter(Boolean).join(" ")}</p>` : ""}
        <div class="lista">${aPezzi(righe, 3, "Tutti i voti")}</div>` : '<p class="tenue piccolo">Nessuno ha giocato abbastanza.</p>'}
      <h3>Gli incedibili</h3>
      ${incedibili.length ? `<div class="lista">${incedibili.join("")}</div>` : '<p class="tenue piccolo">Nessuno: per loro si può cedere chiunque, al prezzo giusto.</p>'}
      ${r.andamento.length ? `<h3>Chi è cresciuto e chi è calato</h3>
        ${su.length ? `<p class="piccolo">Più cresciuti: ${su.slice(0, 3).map(chi).join(", ")}.</p>` : ""}${giu.length ? `<p class="piccolo">Più calati: ${giu.slice(0, 3).map(chi).join(", ")}.</p>` : ""}
        ${mossi.length ? `<details><summary>Tutta la rosa</summary><table>${r.andamento.map((d) => `<tr data-giocatore="${esc(d.id)}"><td class="club">${posB(d.pos)} ${esc(d.nome)}</td><td>${d.eta} anni</td>
          <td><b class="${d.diff > 0 ? "t-verde" : d.diff < 0 ? "t-rossa" : "tenue"}">${d.dove === "ritirato" ? "si ritira" : d.diff ? segno(d.diff) : "="}</b></td></tr>`).join("")}</table></details>` : '<p class="tenue piccolo">Nessuno: valgono tutti come un anno fa.</p>'}` : ""}</div>`;
}

const STRADE = { rinnovo: "da rinnovare", draft: "draft", scambio: "scambio", svincolato: "svincolato" };
function voceConsiglio(g, pos) {
  const come = { rinnovo: () => `il contratto è scaduto: chiede ${num(g.chiede_cifra)} × ${g.per_anni}`,
    draft: () => `previsto alla ${g.previsto}ª scelta, la tua è la ${g.scelta}ª`,
    scambio: () => `${esc(g.club_nome)} · stipendio ${num(g.stip)} × ${g.anni}`,
    svincolato: () => `${stato.fase === "completamento" ? "firma allo stipendio minimo" : `chiede circa ${num(g.chiede_cifra)}`}${g.tuo ? " · era con te" : ""}` }[g.strada]();
  const voce = `<button class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
    <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}${seguito(g.id)}</div><div class="dett a-capo">${g.eta} anni · ${g.pos !== pos ? `gioca anche ${pos} · ` : ""}${come}</div>
      <div class="etichette-voce"><span class="etichetta gialla">${STRADE[g.strada]}</span>${g.buone.map((x) => `<span class="etichetta verde">${esc(x)}</span>`).join("")}</div></div>
    <div class="valore">${g.min}–${g.max}<small>stima</small></div></button>`;
  return g.strada === "scambio" && stato.fase === "scambi" ? `<div class="blocco-voce">${voce}
    <div class="bottoni"><button class="bottone piccolo secondario" data-azione="chiedi-prezzo" data-id="${esc(g.id)}">Che cosa volete per lui?</button></div></div>` : voce;
}
function htmlConsigli(c) {
  const bisogni = c.bisogni.map((b, i) => `<h3>${i + 1}. ${esc(b.nome)}</h3>
      <p class="piccolo">${b.compito ? `Lo vorrebbe come <b>${esc(b.compito.toLowerCase())}</b>` : "Lo vorrebbe"}${b.doti.length ? `, con ${eUltimo(b.doti.map((x) => `<b>${esc(x.toLowerCase())}</b>`))}` : ""}.
        ${b.oggi ? `Oggi in quel posto c'è <a data-giocatore="${esc(b.oggi.id)}">${esc(b.oggi.nome)}</a>, stima ${b.oggi.stima}.` : "Oggi quel posto è scoperto."}</p>
      ${b.nomi.length ? `<div class="lista">${b.nomi.map((g) => voceConsiglio(g, b.pos)).join("")}</div>` : '<p class="tenue piccolo">Adesso non vede nessuno che puoi prendere.</p>'}`).join("");
  return `<p class="tenue piccolo">Con questi giocatori ${esc(c.tecnico)} schiera il ${esc(c.modulo)}${c.eta ? `, e preferisce ${c.eta === "giovani" ? "i giovani" : "gli esperti"}` : ""}. Sono consigli: decidi tu.
      ${c.scadono ? `Conta come partiti i giocatori in scadenza che non hai rinnovato (${c.scadono}).` : ""}</p>
    ${c.rosa_piena && ["svincolati", "completamento"].includes(stato.fase) ? '<p class="piccolo t-rossa">La rosa è piena: per firmare qualcuno devi prima liberare un posto.</p>' : ""}
    ${bisogni || '<p class="piccolo">Per lui la squadra va bene così: non chiede nessuno.</p>'}`;
}
// Due righe chiuse: che ruoli cerca il tecnico e quanti sono gli incedibili. Così gli elenchi sotto restano vicini
function righePareri() {
  const c = pareri.ruoli, r = pareri.resoconto;
  if (stato.pareri == null) return "";
  const n = r ? r.incedibili.length : 0, pronti = pareri.consigli || pareri.prima;
  return gruppo("", [
    c && tendina("consigli", `<h3>I consigli del tecnico</h3><div id="consigli" class="${pareri.consigli ? "" : "ci-pensa"}">${pronti ? htmlConsigli(pronti) : '<div class="vuoto">Il tecnico ci pensa…</div>'}</div>`,
      c.bisogni.length ? c.bisogni.map((b) => b.pos).join(", ") : "va bene così", { titolo: "Consigli del tecnico" }),
    r && tendina("resoconto", cartaResoconto(), n ? tanti(n, "incedibile", "incedibili") : "nessun incedibile", { titolo: "Resoconto e incedibili" })]);
}

// ------------------------------------------------------------ scambi (LEG78-LEG82, LEG91-LEG95)
let scambio = { club: null, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
let idScelte = new Set();   // id delle scelte del draft nel compositore
function ufficioScambi() {
  return `<div class="carta evidenza"><h2>Finestra degli scambi</h2>
      <p class="tenue piccolo">Non si scambia chi ha firmato quest'estate: si potrà a metà stagione.</p></div>
    ${gruppo("", [rigaGiovani()])}${righePareri()}${bloccoScambi()}
    <div class="bottoni"><button class="bottone" data-azione="chiudi-scambi">Chiudi la finestra e vai agli svincolati</button></div>`;
}

function bloccoScambi() {
  const sc = stato.scambi;
  const altri = stato.club_tutti.filter((k) => k.n !== stato.utente);
  return `${sc.contro.length ? `<h3>Controproposte</h3>${sc.contro.map((p) => cartaProposta(p,
      `<button class="bottone" data-azione="accetta-contro" data-n="${p.club}">Accetta</button>
       <button class="bottone secondario" data-azione="rifiuta-contro" data-n="${p.club}">Lascia stare</button>`,
      `${esc(p.nome)} rifiuta la tua proposta ma farebbe così`)).join("")}` : ""}
    ${sc.ricevute.length ? `<h3>Proposte ricevute</h3>${sc.ricevute.map(cartaRicevuta).join("")}` : ""}
    ${gruppo("", [
      sc.esiti.length && tendina("scambi-tuoi", `<h3>Le tue proposte</h3>${sc.esiti.map((e) => `<div class="piccolo"><b>${esc(e.club)}</b>: ${esc(e.testo)} —
        <span class="${e.accettato ? "t-verde" : "t-rossa"}">${e.accettato ? "accettato" : "rifiutato"}</span>. <span class="tenue">${esc(e.motivo)}</span></div>`).join("")}`, `${sc.esiti.filter((e) => e.accettato).length} accettate su ${sc.esiti.length}`),
      sc.computer.length && tendina("scambi-altri", `<h3>Scambi tra gli altri club</h3>${sc.computer.map((x) => `<div class="piccolo">${esc(x)}</div>`).join("")}`, String(sc.computer.length))])}
    <div class="carta"><h3 style="margin-top:0">Proponi uno scambio</h3>
      <p class="piccolo">Senza scegliere un club puoi toccare chi vuoi cedere e chiedere <b>«Cerca offerte»</b> a tutta la lega. Nella scheda di un giocatore di un altro club c'è <b>«Che cosa volete per lui?»</b>. Chiedere non conta come proposta.</p>
      <p class="tenue piccolo">Giocatori sotto contratto, da 1 a ${sc.massimo} per parte, e fino a ${sc.massimo_scelte} scelte dei prossimi tre draft;
      ogni parte dà almeno qualcosa. Il contratto passa com'è e dopo lo scambio ogni club deve stare nel tetto ingaggi (o almeno non salire).
      Il club risponde secondo le sue stime: accetta se ci guadagna e se non rafforza te più di sé. Al massimo ${sc.proposte} proposte per club${sc.andata ? " fino a metà stagione" : stato.fase === "draft" ? ", contando anche la finestra dopo il draft" : ""};
      dopo un rifiuto chiede di più, e se può ti fa una controproposta.</p>
      ${sc.andata && stato.stagione > 1 ? '<p class="tenue piccolo">Chi ha firmato in estate si può scambiare solo da metà stagione.</p>' : ""}
      <p class="tenue piccolo">Accanto a ogni club c'è il suo progetto: chi <b>punta al titolo</b> cerca giocatori pronti e cede volentieri scelte e giovani; chi <b>ricostruisce</b> vuole giovani e scelte e cede i suoi giocatori più anziani.</p>
      <div class="riga-form"><label>Club</label><select id="sc-club"><option value="">Tutta la lega: cerca offerte</option>
        ${altri.map((k) => `<option value="${k.n}" ${scambio.club === k.n ? "selected" : ""} ${sc.rimaste[k.n] > 0 ? "" : "disabled"}>${esc(k.nome)}${PROGETTI[(sc.progetti || {})[k.n]] ? ` · ${PROGETTI[sc.progetti[k.n]]}` : ""} · ${tanti(sc.rimaste[k.n], "proposta", "proposte")}</option>`).join("")}</select></div></div>
    <div id="scambio"></div>`;
}

const PROGETTI = { titolo: "punta al titolo", ricostruisce: "ricostruisce" };   // LEG159: chi sta in mezzo non ha etichetta
const quandoDraft = (x) => (x.tra ? `draft della stagione ${x.anno}` : x.certo ? "questo draft" : "prossimo draft");   // LEG161, LEG171
// Le scelte sono fino a sei per club: una riga che si apre, già aperta se ne hai toccata una
const righeScelte = (chiave, scelte, lato = null) => (scelte && scelte.length ? gruppo("", [tendina(chiave, `<h3>Scelte dei draft</h3><div class="lista">${scelte.map((x) => voceScelta(x, lato)).join("")}</div>`,
  lato && scelte.some((x) => scambio[lato].includes(x.id)) ? tanti(scelte.filter((x) => scambio[lato].includes(x.id)).length, "scelta nello scambio", "scelte nello scambio") : String(scelte.length))]) : "");
function voceScelta(x, lato = null) {
  const scelto = lato && scambio[lato].includes(x.id);
  const corpo = `<span class="pos">${x.giro}°</span>
    <div class="corpo"><div class="nome">${scelto ? "✓ " : ""}Scelta del ${x.giro}° giro</div>
      <div class="dett a-capo">${quandoDraft(x)} · di ${esc(x.di)}${x.previsto ? ` · ${x.certo ? "scelta" : "intorno alla"} n. ${x.previsto}` : ""}</div>
      ${x.bloc ? '<div class="etichette-voce"><span class="etichetta">appena scambiata</span></div>' : ""}</div>`;
  return lato ? `<button class="voce ${scelto ? "scelta" : ""}" data-azione="scambio-tocca" data-lato="${lato}" data-id="${esc(x.id)}" ${x.bloc ? "disabled" : ""}>${corpo}</button>`
    : `<div class="voce">${corpo}</div>`;
}

const voceCrediti = (x) => `<div class="voce"><span class="pos">cr</span><div class="corpo"><div class="nome">${esc(x.nome)}</div><div class="dett">dalla cassa del club</div></div></div>`;
// gli elementi da mandare al gioco: giocatori e scelte, più i crediti come "CR<importo>" (LEG111)
const partiScambio = () => ({ dai: [...scambio.dai, ...(scambio.crDai > 0 ? [`CR${scambio.crDai}`] : [])],
  ricevi: [...scambio.ricevi, ...(scambio.crRicevi > 0 ? [`CR${scambio.crRicevi}`] : [])] });

const notaLegami = (p) => (p.legami && p.legami.length ? `<p class="piccolo t-rossa">${p.legami.map(esc).join(" ")}</p>` : "");   // LEG163-LEG164
const idProposta = (p) => ({ dai: p.dai.map((x) => x.id), ricevi: p.ricevi.map((x) => x.id) });
function cartaProposta(p, bottoni, titolo) {
  const voce = (x) => (x.crediti != null ? voceCrediti(x) : x.scelta ? voceScelta(x) : voceGiocatore(x));
  return `<div class="carta"><h3 style="margin-top:0">${titolo}</h3>
    <div class="piccolo">Il tuo undici secondo le tue stime: ${num(p.undici[0], 1)} → <b>${num(p.undici[1], 1)}</b></div>${notaIncedibili(p.dai.map((x) => x.id))}${notaLegami(p)}
    <div class="tenue piccolo" style="margin:8px 0 4px">Cedi</div><div class="lista">${p.dai.map(voce).join("")}</div>
    <div class="tenue piccolo" style="margin:8px 0 4px">Ricevi</div><div class="lista">${p.ricevi.map(voce).join("")}</div>
    <div class="bottoni">${bottoni}</div></div>`;
}

const rigaProgetto = (p) => (p ? `<p class="piccolo"><b>${esc(p.nome)}</b>: ${esc(p.testo)}</p>` : "");   // LEG159

function voceScambio(g, lato) {
  const scelto = scambio[lato].includes(g.id);
  const estate = ["draft", "scambi"].includes(stato.fase);
  return `<button class="voce ${scelto ? "scelta" : ""}" data-azione="scambio-tocca" data-lato="${lato}" data-id="${esc(g.id)}" ${g.bloc || !(g.anni > 0) ? "disabled" : ""}>${posB(g.pos)}
    <div class="corpo"><div class="nome">${scelto ? "✓ " : ""}${esc(g.nome)} ${fasciaB(g.fascia)}</div>
      <div class="dett">${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${num(g.stip)} × ${g.anni}${lato === "ricevi" && (window._prezzi || {})[g.id] != null ? ` · prezzo ~${num(window._prezzi[g.id], 1)} cr` : ""}</div>
      ${g.bloc || g.inf || g.cap || etichettaUmore(g) || etichettaIncedibile(g.id) ? `<div class="etichette-voce">${g.cap ? '<span class="etichetta gialla">capitano</span>' : ""}${etichettaIncedibile(g.id)}${etichettaUmore(g)}${g.bloc ? `<span class="etichetta">${estate ? "firmato quest'estate" : "arrivato da poco"}</span>` : ""}${g.inf ? `<span class="etichetta rossa">infortunio: ${g.inf[1] === g.inf[2] ? g.inf[1] : g.inf[1] + "–" + g.inf[2]} giornate</span>` : ""}</div>` : ""}</div>
    <div class="valore">${g.min}–${g.max}<small>stima</small></div></button>`;
}

async function caricaScambio() {
  const box = $("#scambio");
  $("#sc-club").addEventListener("change", (e) => {
    scambio = { club: e.target.value === "" ? null : Number(e.target.value), dai: scambio.dai, ricevi: [], crDai: 0, crRicevi: 0 };
    caricaScambio().catch((err) => avviso(err.message));
  });
  if (scambio.club == null) {   // LEG144: chi mettere sul mercato
    const mia = await chiama("rosa"), scelte = stato.scambi.scelte_tue || [];
    if ($("#scambio") !== box || scambio.club != null) return;   // intanto si è passati ad altro
    idScelte = new Set(scelte.map((x) => x.id));
    scambio.dai = scambio.dai.filter((i) => idScelte.has(i) || mia.giocatori.some((g) => g.id === i));
    $("#scambio").innerHTML = `<h3>Chi vuoi cedere?</h3><div class="bottoni sopra-lista"><button class="bottone" data-azione="cerca-offerte" ${scambio.dai.length ? "" : "disabled"}>Cerca offerte${scambio.dai.length ? ` (${scambio.dai.length})` : ""}</button>
        ${scambio.dai.length ? '<button class="bottone secondario" data-azione="scambio-azzera">Azzera</button>' : ""}</div>${notaIncedibili(scambio.dai)}
      ${righeScelte("scelte-dai", scelte, "dai")}<div class="lista">${aPezzi(mia.giocatori.map((g) => voceScambio(g, "dai")), 30)}</div>`;
    return;
  }
  box.innerHTML = `<div class="vuoto">Carico le rose…</div>`;
  const [mia, loro, a] = await Promise.all([chiama("rosa"), chiama("rosa", { club: scambio.club }),
    chiama("anteprima_scambio", { club: scambio.club, ...partiScambio() })]);
  if ($("#scambio") !== box) return;
  idScelte = new Set([...a.scelte_tue, ...a.scelte_loro].map((x) => x.id));
  window._prezzi = a.prezzi;
  const p = partiScambio();
  const scelti = p.dai.length + p.ricevi.length;
  const conta = (lato) => `${scambio[lato].filter((i) => !idScelte.has(i)).length}/${stato.scambi.massimo}`;
  const freccia = (x) => `${num(x[0])} → <b>${num(x[1])}</b>`;
  const fuori = (x) => a.tetto != null && x[1] > a.tetto + 1e-9 && x[1] > x[0] + 1e-9;
  box.innerHTML = `<div class="carta"><h3 style="margin-top:0">Scambio con ${esc(a.nome)}</h3>${rigaProgetto(a.progetto)}
      <div class="piccolo">Monte tuo: <span class="${fuori(a.monte_tuo) ? "t-rossa" : ""}">${freccia(a.monte_tuo)}</span>
        · loro: <span class="${fuori(a.monte_loro) ? "t-rossa" : ""}">${freccia(a.monte_loro)}</span>${a.tetto == null ? " · nessun tetto" : ` · tetto ${num(a.tetto)}`}</div>
      ${scelti ? `<div class="piccolo">Il tuo undici secondo le tue stime: ${num(a.undici[0], 1)} → <b>${num(a.undici[1], 1)}</b></div>` : ""}
      ${notaIncedibili(scambio.dai)}${notaLegami(a)}${a.ostacoli.length ? `<p class="t-rossa piccolo">${a.ostacoli.map(esc).join("; ")}</p>` : ""}
      <div class="riga-form"><label>Crediti che dai (da spendere: ${num(a.cassa_tua, 1)})</label><input id="sc-cr-dai" type="number" min="0" step="0.1" value="${scambio.crDai || ""}" placeholder="0"></div>
      <div class="riga-form"><label>Crediti che chiedi (${esc(a.nome)} ne ha da spendere ${num(a.cassa_loro, 1)})</label><input id="sc-cr-ricevi" type="number" min="0" step="0.1" value="${scambio.crRicevi || ""}" placeholder="0"></div>
      <p class="tenue piccolo">Un acquisto è uno scambio in cui dai solo crediti. I crediti si danno da una parte sola. Il prezzo accanto ai giocatori è indicativo, secondo le tue stime.</p>
      <div class="bottoni"><button class="bottone" data-azione="proponi-scambio" ${p.dai.length && p.ricevi.length && !a.ostacoli.length && a.rimaste > 0 ? "" : "disabled"}>Proponi (${a.rimaste} rimaste)</button>
        ${scelti ? `<button class="bottone secondario" data-azione="scambio-azzera">Azzera</button>` : ""}</div></div>
    <h3>Cedi (${conta("dai")})</h3>${righeScelte("scelte-dai", a.scelte_tue, "dai")}<div class="lista">${aPezzi(mia.giocatori.map((g) => voceScambio(g, "dai")), 30)}</div>
    <h3>Ricevi da ${esc(a.nome)} (${conta("ricevi")})</h3>${righeScelte("scelte-ricevi", a.scelte_loro, "ricevi")}<div class="lista">${aPezzi(loro.giocatori.map((g) => voceScambio(g, "ricevi")), 30)}</div>`;
  for (const [sel, chiave] of [["#sc-cr-dai", "crDai"], ["#sc-cr-ricevi", "crRicevi"]]) {
    $(sel).addEventListener("change", (e) => {
      scambio[chiave] = Math.max(0, Math.round(Number(String(e.target.value).replace(",", ".")) * 10) / 10 || 0);
      const y = window.scrollY;
      caricaScambio().then(() => window.scrollTo(0, y)).catch((err) => avviso(err.message));
    });
  }
}

// LEG157-LEG158: sei giornate; dopo ognuna chi ha un'offerta tua ti dice a che punto è
const COLORE_RISPOSTA = { bene: "t-verde", vicino: "t-rossa", ferma: "t-rossa", aspetta: "" };
const testoRisposta = (r) => (r ? `<span class="${COLORE_RISPOSTA[r.stato] || ""}">${esc(r.testo)}</span>` : "Ti risponde dopo questa giornata.");
const voceOfferta = (o) => `<div class="richiesta"><a data-giocatore="${esc(o.id)}">${posB(o.pos)} <b>${esc(o.nome)}</b></a> · ${num(o.stipendio)} × ${o.anni} <span class="tenue">· ${loCercano(o.interesse)}</span>
    <p class="piccolo" style="margin:4px 0 0">${testoRisposta(o.risposta)}</p>
    <div class="bottoni"><button class="bottone secondario piccolo" data-giocatore="${esc(o.id)}">Cambia l'offerta</button><button class="bottone secondario piccolo" data-azione="ritira" data-id="${esc(o.id)}">Ritira</button></div></div>`;
const esitiMercato = () => (stato.esito_mercato && stato.esito_mercato.length ? stato.esito_mercato.map((e) => `<div class="piccolo">${esc(e.nome)} (${num(e.offerta)}): ${esc(e.esito)}</div>`).join("") : "");
const voceFirma = (f) => `<div class="voce" data-giocatore="${esc(f.id)}">${posB(f.pos)}<div class="corpo"><div class="nome">${esc(f.nome)}</div><div class="dett">${esc(f.club)} · ${stagioni(f.anni)}</div></div><div class="valore">${num(f.stipendio)}<small>crediti</small></div></div>`;
function ufficioSvincolati() {
  const m = stato.mercato, ultima = m.giorno >= m.giorni;
  return `<div class="carta evidenza"><h2>Mercato degli svincolati</h2><p class="piccolo"><b>Giornata ${m.giorno} di ${m.giorni}</b>${ultima ? ": è l'ultima" : ""}</p>
      <div class="cifre"><div class="cifra"><b>${stato.spazio == null ? "∞" : num(stato.spazio)}</b><span>${stato.spazio == null ? "nessun tetto" : "spazio nel tetto"}</span></div>
        <div class="cifra"><b>${stato.offerte.length}</b><span>offerte</span></div><div class="cifra"><b>${stato.rosa}</b><span>in rosa</span></div></div>
      <p class="tenue piccolo">Fai le tue offerte e vai avanti di una giornata: ogni svincolato firma con chi lo convince di più, oppure aspetta un'offerta migliore. Tra una giornata e l'altra puoi rilanciare.
      Contano stipendio, posto da titolare, club di prima e forza della squadra. La richiesta è stimata dalla tua conoscenza.
      ${stato.spazio == null ? "Senza tetto ingaggi uno stipendio oltre il 30% sopra la richiesta non convince di più." : ""}</p>
      ${esitiMercato()}${stato.offerte.map(voceOfferta).join("")}
      <div class="bottoni"><button class="bottone" data-azione="${ultima ? "chiudi-mercato" : "giornata-mercato"}">${ultima ? "Gioca l'ultima giornata" : "Avanti di una giornata"}</button>
        ${ultima ? "" : '<button class="bottone secondario" data-azione="chiudi-mercato">Fino alla fine del mercato</button>'}</div></div>
    ${gruppo("", [rigaGiovani(), m.ieri > 0 && tendina("firme-ieri", `<h3>Firme dell'ultima giornata</h3><div class="lista">${m.firme.map(voceFirma).join("")}</div>${m.ieri > m.firme.length ? `<p class="tenue piccolo">Le ${m.firme.length} più ricche su ${m.ieri}.</p>` : ""}`, String(m.ieri))])}
    ${righePareri()}${filtriElenco()}`;
}

function ufficioCompletamento() {
  const m = stato.mancanti;
  const manca = Object.values(m).some((x) => x > 0) || stato.mancanti_totale > 0;
  return `<div class="carta evidenza"><h2>Completa la rosa</h2>
      ${stato.esito_mercato.length ? `<p>Le tue offerte:</p>${esitiMercato()}` : ""}
      <p>${manca ? `Mancano: ${Object.entries(m).filter(([, x]) => x).map(([r, x]) => `${x} ${RUOLI_BREVI[r]}`).join(", ")}${stato.mancanti_totale ? ` · ${stato.mancanti_totale} per arrivare a 18` : ""}.` : "La rosa rispetta i minimi."} In rosa: ${stato.rosa}.</p>
      <p class="tenue piccolo">Ora gli svincolati rimasti firmano allo stipendio minimo per una stagione${stato.tetto == null ? "" : ", anche oltre il tetto"}.</p>
      <div class="bottoni">${manca ? `<button class="bottone secondario" data-azione="completa-minimi">Completa i minimi per me</button>` : ""}
        <button class="bottone" data-azione="inizia-stagione" ${manca ? "disabled" : ""}>Inizia la stagione ${stato.stagione + 1}</button></div></div>
    ${gruppo("", [rigaGiovani()])}${righePareri()}${filtriElenco()}`;
}

// ------------------------------------------------------------ liste lunghe a pezzi
// Sul telefono si mostrano le prime voci; il resto resta dietro un bottone, per non scorrere pagine intere.
function aPezzi(voci, n = 20, etichetta = "Mostra altri") {
  if (voci.length <= n) return voci.join("");
  return voci.slice(0, n).join("") + `<div class="oltre" hidden>${voci.slice(n).join("")}</div>`
    + `<button class="bottone secondario piccolo altri" data-azione="mostra-altri">${etichetta} (${voci.length - n})</button>`;
}
function mostraAltri(bottone) {
  bottone.parentElement.querySelectorAll(".oltre").forEach((o) => (o.hidden = false));
  bottone.remove();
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
async function vistaRosa(v, mio) {
  const r = await chiama("rosa", { club: rosaClub });
  if (mio !== giro) return;
  const mia = r.numero === stato.utente;
  const estate = ["rinnovi", "draft", "scambi", "svincolati", "completamento"].includes(stato.fase);
  const form = r.formazione;
  const righe = {};
  if (form) for (const t of form.titolari) (righe[t.posto] = righe[t.posto] || []).push(t);
  const linee = [["ATT", "ALA", "TRQ"], ["CC", "MED"], ["TER", "DC"], ["POR"]];
  const numeri = new Map(r.giocatori.map((g) => [g.id, g.num]));
  posa(v, `<div class="carta ${mia ? "evidenza" : ""}" style="display:flex;gap:12px;align-items:center">${stemma(r.colori, r.nome)}
      <div style="flex:1"><h2 style="margin:0">${esc(r.nome)}</h2><div class="tenue piccolo">${r.giocatori.length} giocatori · monte ${num(r.monte)}${r.tetto == null ? " · nessun tetto" : ` su un tetto di ${num(r.tetto)}`}</div></div>
      ${mia ? "" : `<button class="bottone secondario piccolo" data-azione="mia-rosa">La mia</button>`}</div>
    ${!mia && (finestraAperta() || inPartita()) ? `<div class="bottoni">${finestraAperta() ? `<button class="bottone" data-azione="scambio-club" data-n="${r.numero}">Proponi uno scambio</button>` : ""}
      ${inPartita() ? `<button class="bottone secondario" data-azione="prepara" data-club-n="${r.numero}">Prepara le partite contro di loro</button>` : ""}</div>` : ""}
    ${rigaProgetto(r.progetto)}
    ${r.rivali && r.rivali.length ? `<p class="piccolo rivali">Rivali: ${r.rivali.map((x) => `<a data-club="${x.n}">${pallino(x.colori)}${esc(x.nome)}</a>${x.livello > 1 ? ' <span class="etichetta rossa">derby acceso</span>' : ""}`).join(", ")}</p>` : ""}
    ${r.tecnico ? `<h3>Tecnico</h3>${voceTecnico(r.tecnico)}` : ""}
    ${cartaStaff(r.staff)}
    ${form ? `<h3>Formazione probabile · ${esc(form.modulo)}</h3><div class="carta campo">
      <p class="tenue piccolo centro" style="margin:0">Intesa con il tecnico: ${giudizioIntesa(form.intesa)}, ${segno(form.intesa)} a testa</p>
      ${form.compagni != null ? `<p class="tenue piccolo centro" style="margin-top:2px">Intesa tra compagni: ${form.compagni}/100, ${giudizioCompagni(form.compagni)} (${segno(form.effetto_compagni)} nel gioco di squadra)</p>` : ""}${linee.map((l) => {
      const giocatori = l.flatMap((p) => righe[p] || []).sort((a, b) => LATO[a.lato] - LATO[b.lato]);
      return giocatori.length ? `<div class="linea-campo">${giocatori.map((t) => `<div class="maglia" data-giocatore="${esc(t.id)}"><b>${t.posto}${t.lato !== "c" ? " " + t.lato : ""}</b>${t.posto !== "POR" ? intesaB(t.intesa + t.ruolo) : ""}${esc(t.nome.split(" ").slice(-1)[0])}${numeri.get(t.id) != null ? `<small>${numeri.get(t.id)}</small>` : ""}</div>`).join("")}</div>` : "";
    }).join("")}<p class="tenue piccolo centro">Panchina: ${form.panchina.map((p) => esc(p.nome)).join(", ")}</p>
      <p class="tenue piccolo centro legenda">${["ottima", "buona", "discreta", "scarsa"].map((k) => `${intesaB({ ottima: 1, buona: 0, discreta: -1, scarsa: -3 }[k])} ${k}`).join(" · ")}</p></div>` : ""}
    <h3>Ruoli</h3>${contaRuoli(r.ruoli, r.minimi)}
    <div class="testa-lista"><h3>Giocatori</h3>${sceltaOrdine("rosa", ["ruolo", "stima", "potenziale", "eta", "stipendio"])}</div>
    <div class="bottoni" style="margin:0 0 8px"><button class="bottone secondario piccolo" data-azione="stipendi" data-n="${r.numero}">Stipendi stagione per stagione</button></div>
    <div class="lista">${inOrdine(r.giocatori, "rosa").map((g) => voceGiocatore(g,
      ordini.rosa === "potenziale" ? null : ordini.rosa === "stipendio" ? `${g.min}–${g.max}<small>${num(g.stip)} × ${g.anni}</small>` : `${g.min}–${g.max}<small>${g.pres != null ? `${g.pres} pres · ${g.gol} gol${g.voto ? " · " + num(g.voto, 1) : ""}` : `${num(g.stip)} × ${g.anni}`}</small>`)).join("")}</div>
    ${righeScelte("scelte-rosa", r.scelte)}
    ${mia && (estate || (stato.svincolati && stato.svincolati.aperto)) ? `<p class="tenue piccolo">Puoi tagliare un giocatore dalla sua scheda: metà dello stipendio resta nel monte di questa stagione e fino all'estate dopo non lo puoi riprendere.</p>` : ""}`);
}

// La lega è divisa in sezioni (una alla volta) invece di una pagina lunga otto schermate.
const SEZIONI_LEGA = [["classifica", "Classifica"], ["risultati", "Risultati"], ["playoff", "Playoff"], ["coppa", "Coppa"], ["marcatori", "Marcatori"], ["calendario", "Calendario"], ["graduatorie", "Graduatorie"], ["mesi", "Premi del mese"], ["sempre", "Di sempre"], ["draft", "Draft"], ["club", "Club"]];
let sezioneLega = "classifica";
async function vistaLega(v, mio) {
  const [c, cp] = await Promise.all([chiama("classifica"), chiama("coppa")]);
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
    club: () => `<div class="lista">${stato.club_tutti.map((k) => `<button class="voce ${k.n === stato.utente ? "mia" : ""}" data-club="${k.n}">${stemma(k.colori, k.nome)}<div class="corpo"><div class="nome">${esc(k.nome)}</div></div></button>`).join("")}</div>`,
  };
  const conPlayoff = Boolean((stato.regole_lega || {}).playoff);
  const corpo = sezioneLega === "draft" ? await legaDraft() : sezioneLega === "sempre" ? legaSempre(await chiama("sempre"))
    : sezioneLega === "playoff" ? legaPlayoff(await chiama("playoff")) : sezioneLega === "calendario" ? legaCalendario(await chiama("calendario_mese"))
    : sezioneLega === "graduatorie" ? legaGraduatorie(await chiama("graduatorie")) : sezioneLega === "mesi" ? sempreMesi(await chiama("sempre")) : sezioni[sezioneLega]();
  if (mio !== giro) return;
  posa(v, `<div class="filtri">${SEZIONI_LEGA.filter(([k]) => k !== "playoff" || conPlayoff).map(([k, t]) => `<button class="chip ${sezioneLega === k ? "attiva" : ""}" data-azione="sezione-lega" data-sezione="${k}">${t}</button>`).join("")}</div>
    ${corpo}`);
  if (sezioneLega === "draft") return caricaTabellone();
}

// ------------------------------------------------------------ classifica di forza e corsa al giocatore dell'anno (LEG154-LEG155)
const frecciaPosti = (m) => (m == null ? "" : m > 0 ? `<span class="t-verde" aria-label="sale di ${m}">▲${m}</span>` : m < 0 ? `<span class="t-rossa" aria-label="scende di ${-m}">▼${-m}</span>` : '<span class="tenue" aria-label="come prima">=</span>');
function legaGraduatorie(x) {
  if (!x.uscite.length) return '<div class="vuoto">La classifica di forza esce prima del campionato, e poi alla fine di ogni mese</div>';
  const ultima = x.uscite[x.uscite.length - 1], tuo = x.forza.find((r) => r.n === stato.utente);
  const quando = ultima === "oggi" ? "a oggi" : ultima === "prima del campionato" ? ultima : `alla fine di ${ultima}`;
  const cammino = tuo.storia.length > 1 ? `<p class="piccolo">Tu: ${tuo.storia.map((p, i) => `${i ? esc(x.uscite[i]) : "all'inizio"} <b>${p}°</b>`).join(" · ")}</p>` : "";
  return `<h3 style="margin-top:0">Classifica di forza · ${esc(quando)}</h3>
    <div class="carta"><table><tr><th>#</th><th></th><th class="club">Club</th><th>Posto</th></tr>
        ${x.forza.map((r, i) => `<tr class="${r.n === stato.utente ? "mia" : ""}" data-club="${r.n}"><td>${i + 1}</td><td>${frecciaPosti(r.mossa)}</td>
          <td class="club">${pallino(r.colori)}${esc(r.nome)}</td><td>${r.classifica ? `${r.classifica}°` : "–"}</td></tr>`).join("")}</table>
      ${cammino}<p class="tenue piccolo">Chi è più forte adesso, non chi ha più punti: prima del campionato conta solo la rosa, poi sempre di più i gol fatti e subiti, con un peso in più per l'ultimo mese. A destra il posto in campionato.
        Le frecce dicono i posti guadagnati o persi dall'uscita prima. Si guarda e basta: non cambia niente nella lega.</p></div>
    <h3>Corsa al giocatore dell'anno</h3>
    ${x.corsa.length ? `<div class="lista">${x.corsa.map((r, i) => `<button class="voce ${r.club_n === stato.utente ? "mia" : ""}" data-giocatore="${esc(r.id)}"><b class="posto">${i + 1}°</b>${posB(r.pos)}
        <div class="corpo"><div class="nome">${esc(r.nome)}</div><div class="dett a-capo">${esc(r.club)}<br>${tanti(r.pres, "partita", "partite")} · ${r.gol} gol · ${r.assist} assist</div></div>
        <div class="valore">${num(r.voto)}<small>${r.nuovo ? '<span class="t-verde">nuovo</span>' : frecciaPosti(r.mossa) || "voto medio"}</small></div></button>`).join("")}</div>
      <p class="tenue piccolo">${x.finita ? "Il campionato è finito: il vincitore è tra i premi della stagione." : "I primi dieci per voto medio, con lo stesso conto del premio: serve almeno metà dei minuti giocati fin qui."}</p>`
    : '<p class="tenue piccolo">Comincia alla fine del primo mese di campionato.</p>'}`;
}

// ------------------------------------------------------------ statistiche di sempre (Lega → Di sempre)
const SEZIONI_SEMPRE = [["albo", "Albo d'oro"], ["tabella", "Classifica"], ["giocatori", "Giocatori"], ["record", "Record"], ["hall", "Hall of Fame"], ["tu", "La tua carriera"]];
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
  if (!s.stagioni && ["albo", "tabella", "record", "hall", "tu"].includes(sezioneSempre)) {
    return sotto + `<div class="vuoto">Questa parte si riempie quando finisce la prima stagione. Intanto in «Giocatori» trovi i numeri della stagione in corso.</div>`;
  }
  return sotto + { albo: sempreAlbo, tabella: sempreTabella, giocatori: sempreGiocatoriVista, record: sempreRecord, hall: sempreHall, tu: sempreTu }[sezioneSempre](s);
}

// ------------------------------------------------------------ mercato (LEG125-LEG128)
const SEZIONI_MERCATO = [["cerca", "Cerca"], ["svincolati", "Svincolati"], ["seguiti", "Da seguire"], ["trattative", "Le mie trattative"], ["contratti", "Contratti"], ["movimenti", "Movimenti della lega"]];
// LEG135: la stella accanto al nome di chi segui, nelle liste
const seguito = (id) => (stato && stato.da_seguire && stato.da_seguire.includes(id) ? ' <span class="stella" title="Lo segui">★</span>' : "");

async function seguiGiocatore(el) {
  let s;
  try { s = await chiama("segui_giocatore", { id: el.dataset.id }); } catch (e) { return avviso(e.message); }
  stato = s;
  const dentro = stato.da_seguire.includes(el.dataset.id);
  el.classList.toggle("attiva", dentro);
  el.textContent = dentro ? "★ Lo segui" : "☆ Segui";
  if ($("#seguiti-elenco")) mercatoSeguiti($("#mercato-corpo")).catch(() => {});
}

async function mercatoSeguiti(box) {
  const r = await chiama("seguiti");
  const riga = (g) => `<div class="voce toccabile" data-giocatore="${esc(g.id)}">${posB(g.pos)}
      <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}</div>
        <div class="dett">${esc(g.dove)} · ${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""}${g.club != null && g.club !== stato.utente ? ` · ${num(g.stip)} × ${stagioni(g.anni)} · prezzo ~${num(g.prezzo, 1)} cr` : ""}</div>
        ${g.pres != null ? `<div class="dett">${g.pres} presenze · ${g.gol} gol · ${g.ass} assist${g.voto ? ` · voto ${num(g.voto, 2)}` : ""}</div>` : ""}
        ${g.bloc ? '<div class="etichette-voce"><span class="etichetta">non scambiabile ora</span></div>' : ""}</div>
      <div class="valore">${g.min}–${g.max}<small>stima</small>
        ${r.finestra && g.club != null && g.club !== stato.utente && !g.bloc ? `<button class="bottone piccolo" data-azione="tratta" data-n="${g.club}" data-id="${esc(g.id)}">Tratta</button>` : ""}</div></div>`;
  box.innerHTML = `<div class="carta"><p class="piccolo" style="margin:0">Segui fino a ${r.massimo} giocatori di altri club, del draft o svincolati: apri la scheda e tocca «☆ Segui».
      Qui li ritrovi con stima, contratto, prezzo e statistiche della stagione; nelle liste hanno una ★ accanto al nome.</p></div>
    <div id="seguiti-elenco" class="lista">${r.giocatori.length ? r.giocatori.map(riga).join("") : '<div class="vuoto">Non segui ancora nessun giocatore</div>'}</div>`;
}
let sezioneMercato = "cerca";
let filtroMercato = { ruolo: "", pos: "", eta_max: "", stima_min: "", club: "", prezzo_max: "", testo: "", ordine: "stima" };
let filtroMovimenti = { club: "", stagione: "", tipo: "" };
const RUOLI_TUTTI = ["Portiere", "Difensore", "Centrocampista", "Attaccante"];

const TESTI_FINESTRA = {   // LEG168, LEG171
  draft: "Durante il draft puoi trattare con gli altri club, anche per le scelte che restano.",
  scambi: "La finestra degli scambi è aperta (estate): puoi trattare con gli altri club.",
  stagione: "Gli scambi sono aperti fino a metà stagione: puoi trattare con gli altri club.",
  meta_stagione: "La finestra degli scambi è aperta (metà stagione): puoi trattare con gli altri club." };
function testaMercato() {
  const aperta = stato.finestra, sv = stato.svincolati;
  return `<div class="carta ${aperta ? "evidenza" : ""}"><h2 style="margin-top:0">Mercato</h2>
      <p class="piccolo">${aperta ? TESTI_FINESTRA[stato.fase] || "Puoi trattare con gli altri club."
        : "Gli scambi sono chiusi: si tratta d'estate dal draft in poi, e in campionato fino a metà stagione. Ora puoi guardare e preparare."}${sv && sv.aperto ? ` Gli svincolati firmano ancora per ${giornateDi(sv.chiude)}.` : ""}</p></div>
    <div class="filtri">${SEZIONI_MERCATO.filter(([k]) => k !== "svincolati" || sv).map(([k, n]) => `<button class="chip ${sezioneMercato === k ? "attiva" : ""}" data-azione="sezione-mercato" data-sezione="${k}">${n}</button>`).join("")}</div>`;
}

async function vistaMercato(v) {
  if (sezioneMercato === "svincolati" && !stato.svincolati) sezioneMercato = "cerca";
  const sezioni = { cerca: mercatoCerca, svincolati: mercatoSvincolati, seguiti: mercatoSeguiti, trattative: mercatoTrattative, contratti: mercatoContratti, movimenti: mercatoMovimenti };
  posa(v, testaMercato() + `<div id="mercato-corpo"><div class="vuoto">Carico…</div></div>`);
  return sezioni[sezioneMercato]($("#mercato-corpo"));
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
        <option value="potenziale" ${f.ordine === "potenziale" ? "selected" : ""}>Potenziale</option>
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
      <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}${seguito(g.id)}</div>
        <div class="dett">${esc(g.nome_club)} · ${g.eta} anni${g.sec.length ? " · " + g.sec.join(", ") : ""} · ${num(g.stip)} × ${stagioni(g.anni)} · prezzo ~${num(g.prezzo, 1)} cr</div>
        ${g.bloc ? '<div class="etichette-voce"><span class="etichetta">non scambiabile ora</span></div>' : ""}</div>
      <div class="valore">${g.min}–${g.max}<small>stima</small>${potenziale(g)}
        ${r.finestra && !g.bloc ? `<button class="bottone piccolo" data-azione="tratta" data-n="${g.club}" data-id="${esc(g.id)}">Tratta</button>` : ""}</div></div>`), 25)
    + (r.totale > r.giocatori.length ? `<p class="tenue piccolo centro">Primi ${r.giocatori.length} di ${r.totale}: usa i filtri.</p>` : "")
    : `<div class="vuoto">Nessun giocatore con questi filtri</div>`;
}

// LEG169: durante il campionato chi è senza squadra firma quando si trova l'accordo, dalla sua scheda
function mercatoSvincolati(box) {
  const sv = stato.svincolati, spazio = stato.tetto == null ? null : stato.tetto - stato.monte;
  box.innerHTML = `<div class="carta"><p class="piccolo" style="margin:0">${sv.aperto
    ? `Tocca un giocatore e proponigli un contratto: se accetta è subito tuo. ${spazio == null ? "" : `Hai ${num(Math.max(0, spazio))} crediti di spazio nel tetto; allo stipendio minimo firma anche chi non ci starebbe. `}In rosa ne hai ${stato.rosa}.`
    : "Fino all'estate gli svincolati non firmano più."}</p>
    ${sv.aperto ? `<p class="tenue piccolo">Chiedono lo stipendio di mercato. Anche gli altri club firmano svincolati, quando un titolare resta fuori a lungo.</p>` : ""}</div>${filtriElenco()}`;
  return caricaElenco();
}

async function mercatoTrattative(box) {
  if (!stato.finestra || !stato.scambi) {
    box.innerHTML = `<div class="vuoto">Nessuna finestra aperta: le trattative si fanno d'estate dal draft in poi, e in campionato fino a metà stagione.
      Intanto puoi cercare i giocatori e vedere i movimenti della lega.</div>`;
    return;
  }
  box.innerHTML = bloccoScambi();
  return caricaScambio();
}

// LEG180: gli stipendi di un club stagione per stagione. La casella in giallo è l'ultima stagione di contratto
async function mostraStipendi(club = null) {
  const t = await perFoglio("stipendi", club == null ? {} : { club });
  if (!t) return;
  const mio = t.numero === stato.utente, prima = t.stagioni[0], ora = prima === stato.stagione;
  const casella = (r, k) => (k < r.anni ? `<td class="${k === r.anni - 1 ? "st-ultima" : ""}">${num(r.stip)}</td>`
    : k < r.anni + r.opzione ? `<td class="st-opzione">${num(r.stip_opzione)}</td>` : "<td></td>");
  const riga = (r) => `<tr data-giocatore="${esc(r.id)}"><th scope="row">${esc(r.nome)}<small>${r.pos} · ${r.eta} anni${r.prelazione ? " · prelazione" : ""}${r.anni ? "" : ` · <span class="t-rossa">${mio ? "da decidere" : "in scadenza"}</span>`}</small></th>${t.stagioni.map((_, k) => casella(r, k)).join("")}</tr>`;
  const fondo = (nome, celle, classe = "") => `<tr class="${classe}"><th scope="row">${nome}</th>${celle.map((x) => `<td>${x}</td>`).join("")}</tr>`;
  const scadono = t.righe.filter((r) => r.anni === 1), libero = t.tetto == null ? null : t.tetto - t.totali[1];
  apriFoglio(`<h2>Stipendi di ${esc(t.nome)}</h2>
    <p class="piccolo">${ora ? "In questa stagione" : `Nella stagione ${prima}`} ${mio ? "spendi" : "spende"} <b>${num(t.totali[0])}</b>${t.tetto == null ? "" : ` su un tetto di ${num(t.tetto)}`}. ${t.righe.length ? `Per la stagione ${prima + 1} ${mio ? "hai" : "ha"} già impegni per <b>${num(t.totali[1])}</b>${libero == null ? "" : `: con il tetto di oggi ${libero >= 0 ? `ne resterebbero ${num(libero)}` : `sarebbe${libero > -1 ? "" : "ro"} ${num(-libero)} di troppo`}`}.` : ""}
      ${scadono.length ? `${ora ? "A fine stagione" : `Dopo la stagione ${prima}`} ${scadono.length === 1 ? "scade 1 contratto" : `scadono ${scadono.length} contratti`}.` : ""}</p>
    <div class="carta"><table class="stipendi"><thead><tr><th>Giocatore</th>${t.stagioni.map((s) => `<th>S${s}</th>`).join("")}</tr></thead>
      <tbody>${t.righe.map(riga).join("")}</tbody>
      <tfoot>${t.morto ? fondo("Giocatori tagliati", t.stagioni.map((_, k) => (k ? "" : num(t.morto)))) : ""}
        ${fondo("Totale", t.totali.map((x) => (x ? num(x) : "")), "st-totale")}
        ${t.tetto == null ? "" : fondo("Resta nel tetto", t.totali.map((x) => `<span class="${t.tetto - x < 0 ? "t-rossa" : ""}">${num(t.tetto - x)}</span>`))}
        ${fondo("Giocatori", t.conta.map((x) => x || ""))}</tfoot></table>
      <p class="piccolo legenda"><span class="st-campione st-ultima"></span> ultima stagione del contratto <span class="st-campione st-opzione"></span> opzione del club, non contata nel totale</p>
      <p class="tenue piccolo">Il tetto delle prossime stagioni si ricalcola ogni estate: qui è quello di oggi. Con «prelazione», alla scadenza il club può tenere il giocatore allo stipendio di mercato.</p></div>
    ${t.persone.length ? `<h3>Tecnico e staff</h3><div class="carta"><p class="tenue piccolo" style="margin-top:0">Si pagano dalla cassa, non contano nel tetto.</p>
      ${t.persone.map(([ruolo, nome, cifra, anni]) => `<div class="riga-staff"><span>${esc(ruolo)}: ${esc(nome)}</span><b>${anni ? `${num(cifra)} × ${stagioni(anni)}` : "scaduto"}</b></div>`).join("")}</div>` : ""}`);
}

async function mercatoContratti(box) {
  const c = await chiama("contratti");
  box.innerHTML = `<div class="bottoni" style="margin:0 0 12px"><button class="bottone secondario" data-azione="stipendi">Stipendi stagione per stagione</button></div><div class="carta"><h3 style="margin-top:0">Rinnovi anticipati</h3>
      <p class="piccolo">Monte ingaggi ${num(c.monte)}${c.tetto == null ? " · nessun tetto" : ` · tetto ${num(c.tetto)}`}</p>
      <p class="tenue piccolo">${c.aperto ? "Puoi rinnovare adesso" : "Si rinnova in anticipo in estate e a metà stagione"} chi ha firmato un contratto di almeno 2 stagioni e non è in scadenza.
      Il nuovo contratto vale da subito: durata e stipendio li tratti con lui, ma mai meno di quello che prende. Deve entrare nel tetto.
      Un esordiente che rinnova perde opzione e prelazione.</p></div>
    <div class="lista">${c.giocatori.map((g) => `<div class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
      <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}${g.esord ? '<span class="etichetta">esordiente</span>' : ""}</div>
        <div class="dett">${g.eta} anni · ${num(g.stip)} × ${stagioni(g.anni)}${g.durata ? ` (firmato per ${g.durata})` : ""}
          ${g.nuovo ? ` · nuovo: <b>${num(g.nuovo.stipendio)} × ${stagioni(g.nuovo.anni)}</b>${g.nuovo.entra ? "" : ' <span class="t-rossa">fuori dal tetto</span>'}` : g.motivo ? ` · <span class="tenue">${esc(g.motivo)}</span>` : ""}</div></div>
      <div class="valore">${g.min}–${g.max}<small>stima</small>
        ${c.aperto && g.nuovo ? `<button class="bottone piccolo" data-azione="tratta-contratto" data-id="${esc(g.id)}">Tratta</button>` : ""}</div></div>`).join("")}</div>`;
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
  const [pc, tb, pr] = await Promise.all([chiama("prossima_classe"), chiama("tabellone_draft"), chiama("previsto")]);
  const coperta = stato.fase === "draft" && !stato.draft.avviato && stato.draft.lotteria && !lotteriaVista(stato.draft.lotteria);   // prima l'estrazione
  return `${pr.righe.length && !coperta ? `<h3 style="margin-top:0">Draft previsto${esc(uscitaPrevisto(pr))}</h3>${htmlPrevisto(pr, 5)}` : ""}<div class="carta"><h3 style="margin-top:0">Prossimo draft</h3>
      <p class="tenue piccolo">${pc.totale ? `${pc.totale} giocatori: la classe si forma a inizio stagione, con l'età che avranno al draft.
        Le stime sono larghe: al draft gli osservatori le restringono. Gli altri club ne sanno quanto te.` : "La classe del prossimo draft si conosce a inizio stagione."}</p></div>
    ${pc.totale ? `${sceltaOrdine("classe", ["noti", "stima", "potenziale", "eta"])}<div class="lista">${aPezzi(inOrdine(pc.giocatori, "classe").map((g) => voceGiocatore(g)), 20)}</div>` : ""}
    ${tb ? `<h3>Tabellone ${tb.tipo === "iniziale" ? "del draft iniziale" : `del draft della stagione ${tb.stagione}`}</h3><div id="tabellone"></div>` : ""}`;
}

let vistaStoria = false;
let storiaVista = [];   // le stagioni della Storia, per riaprirne il riepilogo
async function vistaNotizie(v, mio) {
  if (vistaStoria) {
    const [storia, traguardi] = await Promise.all([chiama("storia"), chiama("traguardi")]);
    if (mio !== giro) return;
    storiaVista = storia;
    posa(v, `<div class="filtri"><button class="chip" data-azione="notizie">Notizie</button><button class="chip attiva">Storia</button></div>
      ${cartaTraguardi(traguardi)}
      ${storia.length ? `<p class="tenue piccolo">Tocca una stagione per rivederla: premi, squadra della stagione, andamento e classifica.</p>` : ""}
      ${storia.length ? storia.map((r, i) => [r, i]).reverse().map(([r, i]) => `<div class="carta toccabile stagione-storia" data-azione="rivedi-stagione" data-i="${i}"><b>Stagione ${r.stagione}</b> · campione ${esc(r.campione)}${r.coppa ? ` · coppa ${esc(r.coppa)}` : ""}<br>
        <span class="tenue piccolo">${esc(r.utente.club)}: ${r.utente.posizione}° (obiettivo ${r.utente.obiettivo[0]}°–${r.utente.obiettivo[1]}°),
        fiducia ${r.utente.fiducia_prima} → ${r.utente.fiducia_dopo}, tecnico ${esc(r.utente.tecnico)}${r.utente.coppa ? `, coppa: ${esc(r.utente.coppa)}` : ""}.
        Capocannoniere: ${r.marcatori[0] ? `${esc(r.marcatori[0].nome)} (${r.marcatori[0].gol})` : "—"}${r.premi && r.premi.giocatore ? `. Giocatore dell'anno: ${esc(r.premi.giocatore.nome)}` : ""}</span></div>`).join("") : '<div class="vuoto">Nessuna stagione conclusa</div>'}
      <div class="bottoni"><button class="bottone secondario" data-azione="guida">Come si gioca</button><button class="bottone secondario" data-azione="menu">Menu iniziale</button></div>`);
    return;
  }
  const notizie = await chiama("notizie");
  if (mio !== giro) return;
  posa(v, `<div class="filtri"><button class="chip attiva">Notizie</button><button class="chip" data-azione="storia">Storia</button></div>
    <div class="carta">${aPezzi(notizie.map((n) => `<div class="notizia ${n.k === "utente" ? "utente" : ""}"><small>S${n.s}</small>${esc(n.t)}</div>`), 25, "Notizie precedenti") || '<div class="vuoto">Nessuna notizia</div>'}</div>
    <div class="bottoni"><button class="bottone secondario" data-azione="guida">Come si gioca</button><button class="bottone secondario" data-azione="menu">Menu iniziale</button></div>`);
}

// ------------------------------------------------------------ schede
function barre(voci, max = 100) {
  return `<div class="barre">${voci.map(([n, v]) => `<div class="barra-v"><span>${esc(n)}</span><div class="traccia"><div style="width:${Math.max(2, (v / max) * 100)}%"></div></div><b>${v}</b></div>`).join("")}</div>`;
}

// Scheda di una partita giocata: statistiche, minuti e voti di ogni giocatore, cronaca
const ICONE_EVENTO = { gol: "⚽", giallo: '<span class="cartellino"></span>', rosso: '<span class="cartellino rosso"></span>',
  infortunio: '<span class="croce">✚</span>', cambio: '<span class="cambio">⇄</span>' };
function rigaEvento(p, e) {
  return `<div class="evento lato${e.lato}"><span class="minuto">${e.min}'</span>
      <span class="segno" style="background:${p.squadre[e.lato].colori[0]}"></span>${ICONE_EVENTO[e.tipo] || ""} <span>${esc(e.testo)}</span></div>`;
}

// ------------------------------------------------------------ la festa per i trofei (LEG165)
// Il motore dice che cosa è stato assegnato con l'ultimo comando. Campionato e coppa: una schermata intera, con i coriandoli se
// vinci tu. I premi del mese: una striscia in alto, che va via da sola; se arrivano insieme a un trofeo stanno nella schermata.
const COPPA_SVG = '<svg class="coppa" viewBox="0 0 48 48" aria-hidden="true"><path d="M14 6h20v12a10 10 0 0 1-20 0V6ZM14 10H6c0 7 3 11 9 12M34 10h8c0 7-3 11-9 12" fill="none" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/><path d="M14 6h20v12a10 10 0 0 1-20 0V6Z" fill="currentColor"/><path d="M24 28v8M15 42h18l-2-6H17l-2 6Z" fill="currentColor" stroke="currentColor" stroke-width="2.4" stroke-linejoin="round"/></svg>';
let timerStriscia = null;
function nascondiStriscia() {
  clearTimeout(timerStriscia);
  $("#striscia").hidden = true;
}
function mostraTrofei(trofei, poi = null) {
  nascondiStriscia();
  const grandi = (trofei || []).filter((x) => x.tipo !== "mese"), mesi = (trofei || []).filter((x) => x.tipo === "mese");
  if (grandi.length) {
    apriFoglio(htmlTrofei(grandi, mesi));
    dopoFoglio = poi;
    return;
  }
  if (mesi.length) mostraStriscia(mesi);
  if (poi) poi();
}
const premiMese = (x) => [x.giocatore && `giocatore ${esc(x.giocatore.nome)} (${esc(x.giocatore.club)})`, x.tecnico && `tecnico ${esc(x.tecnico.nome)} (${esc(x.tecnico.club)})`].filter(Boolean).join(", ");
function mostraStriscia(mesi) {
  const miei = mesi.flatMap((x) => x.miei), el = $("#striscia"), una = mesi.length === 1;
  const sotto = miei.length ? `${una ? premiMese(mesi[0]) : `${esc(eUltimo(miei))}, del tuo club`}` : una ? premiMese(mesi[0]) : "Tocca per vedere chi li ha vinti";
  el.className = `striscia${miei.length ? " mio" : ""}`;
  el.innerHTML = `<button data-azione="striscia">${COPPA_SVG}<span><b>${una ? `Premi del mese di ${esc(mesi[0].mese)}` : `Premi di ${mesi.length} mesi`}</b><small>${sotto}</small></span></button><button class="chiudi-striscia" data-azione="chiudi-striscia" aria-label="Chiudi">✕</button>`;
  el.hidden = false;
  el.style.top = `${Math.max(8, Math.round($(".cima").getBoundingClientRect().bottom) + 8)}px`;
  timerStriscia = setTimeout(nascondiStriscia, 7000);
}
function cartaTrofeo(x) {
  const titolo = x.tipo === "titolo";
  const fatto = titolo ? (x.playoff ? `vince i playoff contro ${esc(x.contro)}` : `vince il campionato con ${x.punti} punti`) : `batte ${esc(x.contro)} in finale, ${esc(x.risultato)}`;
  const quante = titolo ? (x.quante === 1 ? "È il primo titolo del club." : `È il ${x.quante}° titolo del club.`) : x.quante === 1 ? "È la prima coppa del club." : `È la ${x.quante}ª coppa del club.`;
  return `<div class="carta trofeo ${x.mio ? "mio" : ""}"><div class="fascia-trofeo" style="background:linear-gradient(90deg, ${(x.colori || ["#555"])[0]} 50%, ${(x.colori || [])[1] || (x.colori || ["#555"])[0]} 50%)"></div>
    ${x.mio ? `<div class="coriandoli" aria-hidden="true">${"<i></i>".repeat(14)}</div>` : ""}${COPPA_SVG}
    <h2>${x.mio ? (titolo ? "Siete campioni!" : "La coppa è vostra!") : titolo ? `Stagione ${x.s}: ecco i campioni` : "Coppa assegnata"}</h2>
    <div class="club-trofeo">${stemma(x.colori, x.club)}<b>${esc(x.club)}</b></div><p>${esc(x.club)} ${fatto}. ${quante}</p></div>`;
}
function htmlTrofei(grandi, mesi) {
  const ordine = [...grandi].sort((a, b) => (a.tipo === "titolo" ? 0 : 1) - (b.tipo === "titolo" ? 0 : 1));
  const premi = ordine.flatMap((x) => x.premi || []);
  return `<div class="trofei">${ordine.map(cartaTrofeo).join("")}
    ${premi.length ? `<div class="carta"><h3 style="margin-top:0">I premi della stagione</h3>${premi.map((p) => `<div class="premio ${p.mio ? "mio" : ""}"><small>${esc(p.premio)}</small><a ${p.tecnico ? "data-tecnico" : "data-giocatore"}="${esc(p.id)}">${esc(p.chi)}</a> <span class="tenue">${esc(p.club)}</span></div>`).join("")}</div>` : ""}
    ${mesi.length ? `<div class="carta"><h3 style="margin-top:0">I premi del mese</h3>${mesi.map((x) => `<div class="premio ${x.mio ? "mio" : ""}"><small>${esc(x.mese)}</small>${premiMese(x)}</div>`).join("")}</div>` : ""}
    <div class="bottoni"><button class="bottone" data-chiudi>Avanti</button></div></div>`;
}

// ------------------------------------------------------------ partita in diretta (LEG134)
// Dopo «Gioca la giornata» la tua partita scorre minuto per minuto con gli eventi della cronaca; poi quella di coppa.
const CHIAVE_DIRETTA = "atl-diretta";
const VELOCITA = [1, 2, 4];
const direttaAccesa = () => localStorage.getItem(CHIAVE_DIRETTA) !== "no";
let diretta = null;   // { p, resto, minuto, fine, fatti, gol, velocita, timer }

function opzioneDiretta() {
  return `<label class="spunta piccolo"><input type="checkbox" id="opz-diretta" ${direttaAccesa() ? "checked" : ""}> Segui la tua partita in diretta</label>`;
}

async function giocaGiornata() {
  nascondiStriscia();
  const s = await azione("gioca", { fino: "giornata" }, "Si gioca…");
  inCima();
  if (!s) return null;
  if (!s.diretta || !s.diretta.length || !direttaAccesa()) return mostraTrofei(s.trofei);
  if (s.trofei.length) dopoFoglio = () => mostraTrofei(s.trofei);   // prima si guarda la partita
  return avviaDiretta(s.diretta.slice());
}

async function avviaDiretta(chiavi) {
  const chiave = chiavi.shift();
  let p;
  try { p = await chiama("partita", { chiave }); } catch (e) { return; }
  if (diretta) clearTimeout(diretta.timer);
  diretta = { p, resto: chiavi, minuto: 0, fine: Math.max(p.dts ? 120 : 90, ...p.eventi.map((e) => e.min)), fatti: 0,
    gol: [0, 0], velocita: diretta ? diretta.velocita : 1, timer: null };
  const [A, B] = p.squadre;
  const lato = (s) => `<div class="${s.n === p.utente ? "mia" : ""}">${stemma(s.colori, s.nome)}<span>${esc(s.nome)}</span></div>`;
  apriFoglio(`<p class="tenue piccolo" style="margin:0 0 6px">${esc(p.titolo)} · <b class="in-diretta">in diretta</b></p>
    <div class="tabellino">${lato(A)}<div class="punteggio" id="d-ris">0–0</div>${lato(B)}</div>
    <div class="diretta-tempo"><b id="d-min">0'</b><div class="traccia"><div id="d-barra"></div></div></div>
    <div class="carta" id="d-eventi"><div class="evento neutro"><span class="minuto">0'</span><span>Fischio d'inizio</span></div></div>
    <div class="bottoni" id="d-bottoni"><button class="bottone secondario" data-azione="diretta-veloce">Velocità ×${diretta.velocita}</button>
      <button class="bottone" data-azione="diretta-fine">Vai alla fine</button></div>`, true);   // la partita dopo prende il posto di quella finita
  diretta.timer = setTimeout(passoDiretta, 700);
}

// Un minuto alla volta: gli eventi di quel minuto in cima alla cronaca, una pausa sui gol, l'intervallo e i supplementari
function passoDiretta() {
  const d = diretta;
  if (!d || !$("#d-min") || $("#foglio").hidden) return;   // foglio chiuso o cambiato: la diretta si ferma
  d.minuto++;
  let pausa = 0;
  while (d.fatti < d.p.eventi.length && d.p.eventi[d.fatti].min <= d.minuto) {
    const e = d.p.eventi[d.fatti++];
    if (e.tipo === "gol") { d.gol[e.lato]++; pausa = Math.max(pausa, 1600); }
    else pausa = Math.max(pausa, 500);
    eventoDiretta(rigaEvento(d.p, e), e.tipo === "gol");
  }
  if (d.minuto === 45 || d.minuto === 90) pausa = Math.max(pausa, separaTempi(d, d.minuto + 1) ? 900 : 0);
  aggiornaDiretta();
  if (d.minuto >= d.fine) return finaleDiretta();
  d.timer = setTimeout(passoDiretta, (260 + pausa) / d.velocita);
}

// Intervallo e supplementari, una volta sola, prima di un evento (o di un minuto) che viene dopo
function separaTempi(d, min) {
  let fatto = false;
  if (min > 45 && !d.intervallo) { d.intervallo = fatto = true; eventoDiretta(rigaNeutra(45, "Fine del primo tempo")); }
  if (min > 90 && d.p.dts && !d.supplementari) { d.supplementari = fatto = true; eventoDiretta(rigaNeutra(90, "Si va ai supplementari")); }
  return fatto;
}
const rigaNeutra = (min, testo) => `<div class="evento neutro"><span class="minuto">${min}'</span><span>${testo}</span></div>`;
function eventoDiretta(html, gol = false) {
  const box = $("#d-eventi");
  if (!box) return;
  box.insertAdjacentHTML("afterbegin", html);
  if (gol) box.firstElementChild.classList.add("gol-nuovo");
}
function aggiornaDiretta() {
  const d = diretta;
  if (!$("#d-min")) return;
  $("#d-min").textContent = `${Math.min(d.minuto, d.fine)}'`;
  $("#d-barra").style.width = `${Math.min(100, (100 * d.minuto) / d.fine)}%`;
  const ris = `${d.gol[0]}–${d.gol[1]}`;
  if ($("#d-ris").textContent !== ris) { $("#d-ris").textContent = ris; $("#d-ris").classList.remove("lampo"); void $("#d-ris").offsetWidth; $("#d-ris").classList.add("lampo"); }
}

function velocitaDiretta(el) {
  if (!diretta) return;
  diretta.velocita = VELOCITA[(VELOCITA.indexOf(diretta.velocita) + 1) % VELOCITA.length];
  el.textContent = `Velocità ×${diretta.velocita}`;
}

function fineDiretta() {
  const d = diretta;
  if (!d || d.finita || !$("#d-min")) return;
  clearTimeout(d.timer);
  while (d.fatti < d.p.eventi.length) {
    const e = d.p.eventi[d.fatti++];
    separaTempi(d, e.min);
    if (e.tipo === "gol") d.gol[e.lato]++;
    eventoDiretta(rigaEvento(d.p, e));
  }
  separaTempi(d, d.fine + 1);
  d.minuto = d.fine;
  aggiornaDiretta();
  finaleDiretta();
}

function finaleDiretta() {
  const d = diretta, p = d.p;
  clearTimeout(d.timer);
  d.finita = true;
  d.gol = [...p.gol];
  aggiornaDiretta();
  $("#d-min").textContent = "Finale";
  const etichetta = document.querySelector(".in-diretta");
  if (etichetta) { etichetta.textContent = "finita"; etichetta.className = ""; }
  const extra = [p.dts ? "dopo i supplementari" : "", p.rigori ? `${p.rigori[0]}–${p.rigori[1]} ai rigori` : ""].filter(Boolean).join(", ");
  eventoDiretta(rigaNeutra(d.fine, `Fine della partita${extra ? ": " + extra : ""}`));
  const prossima = d.resto[0];
  $("#d-bottoni").innerHTML = `${prossima ? `<button class="bottone" data-azione="diretta-prossima">Segui la partita di ${prossima.startsWith("k") ? "coppa" : "playoff"}</button>` : ""}
    <button class="bottone secondario" data-partita="${esc(d.p.chiave)}">Scheda della partita</button>
    <button class="bottone secondario" data-chiudi>Chiudi</button>`;
}

async function mostraPartita(chiave) {
  const p = await perFoglio("partita", { chiave });
  if (!p) return;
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
  const eventi = p.eventi.map((e) => rigaEvento(p, e)).join("");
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

async function mostraGiocatore(id, alPosto = false) {
  const g = await perFoglio("scheda", { id });
  if (!g) return;
  const f = stato.fase;
  const mio = g.club === stato.utente;
  const turno = (f === "draft_iniziale" || f === "draft") && g.club == null;
  const ammesso = turno && stato.draft.ammessi.includes(g.ruolo);
  const azioni = [];
  const coperta = turno && stato.draft.lotteria && !stato.draft.avviato && !lotteriaVista(stato.draft.lotteria);   // LEG177: prima l'estrazione
  if (g.provino && g.provino.viene && g.provino.rimasti && !coperta) azioni.push(`<button class="bottone" data-azione="provino" data-id="${esc(g.id)}">Invitalo a un provino (${g.provino.rimasti})</button>`);
  if (turno && stato.draft.avviato && stato.draft.tocca) azioni.push(`<button class="bottone" data-azione="scegli" data-id="${esc(g.id)}" ${ammesso ? "" : "disabled"}>${ammesso ? "Sceglilo" : "Ruolo non ammesso ora"}</button>`);
  if (!mio && g.con < 100 && ["draft_iniziale", "draft", "svincolati", "completamento"].includes(f))
    azioni.push(`<button class="bottone secondario" data-azione="osserva" data-id="${esc(g.id)}" ${stato.incarichi > 0 ? "" : "disabled"}>Osserva (${stato.incarichi})</button>`);
  if (f === "completamento" && g.club == null && !g.tagliato) azioni.push(`<button class="bottone" data-azione="firma-minimo" data-id="${esc(g.id)}">Firma al minimo (1 stagione)</button>`);
  const candidato = mio && stato.allenamento ? stato.allenamento.candidati.find((c) => c.id === g.id) : null;
  if (g.piano && stato.allenamento) azioni.push(`<button class="bottone secondario" data-azione="togli-piano" data-id="${esc(g.id)}">Togli il piano</button>`);
  else if (candidato) azioni.push(`<button class="bottone secondario" data-azione="piano-giocatore" data-id="${esc(g.id)}">Piano di allenamento</button>`);
  if (g.rinunciabile && ["draft", "scambi", "svincolati", "completamento"].includes(f)) azioni.push(`<button class="bottone pericolo" data-azione="rinuncia" data-id="${esc(g.id)}">Rinuncia: non farlo firmare</button>`);
  else if (mio && (g.tagliabile || ["rinnovi", "draft", "svincolati", "completamento"].includes(f))) azioni.push(`<button class="bottone pericolo" data-azione="taglia" data-id="${esc(g.id)}">Taglia</button>`);
  const offerta = g.tagliato ? `<div class="carta"><p class="piccolo" style="margin:0">${esc(g.tagliato)}.</p></div>`
    : g.non_firma ? `<div class="carta"><p class="piccolo" style="margin:0">${esc(g.non_firma)}.</p></div>`
    : f === "svincolati" && g.club == null ? `<div class="carta"><h3 style="margin-top:0">Offerta</h3>
      ${g.non_torna ? '<p class="piccolo t-rossa">Se n\'è andato molto scontento: da te non torna.</p>' : ""}
      <p class="tenue piccolo">Richiesta stimata secondo la durata${stato.spazio == null ? "" : ` · spazio ${num(stato.spazio)}`} · ${loCercano(g.interesse)}</p>
      ${g.offerta ? `<p class="piccolo">${testoRisposta(g.risposta)}</p>` : ""}
      <div class="durate">${g.durate.map(([n, c]) => `<button class="chip ${n === (g.offerta_anni || g.durata) ? "attiva" : ""}" data-azione="offerta-durata" data-anni="${n}" data-cifra="${c.toFixed(2)}">${stagioni(n)}<small>~${num(c)}</small></button>`).join("")}</div>
      <div class="cerca"><input id="offerta" type="number" min="0.3" step="0.05" value="${(g.offerta || g.richiesta).toFixed(2)}">
      <button class="bottone" data-azione="offri" data-id="${esc(g.id)}">${g.offerta ? "Cambia" : "Offri"}</button>
      ${g.offerta ? `<button class="bottone secondario" data-azione="ritira" data-id="${esc(g.id)}">Ritira</button>` : ""}</div>
      ${g.offerta && g.risposta && g.risposta.chiede != null && g.risposta.stato !== "bene" ? `<button class="bottone secondario piccolo" data-azione="offri" data-id="${esc(g.id)}" data-cifra="${g.risposta.chiede.toFixed(2)}" data-anni="${g.risposta.anni}">Offri quello che chiede: ${num(g.risposta.chiede)} × ${g.risposta.anni}</button>` : ""}</div>` : "";
  const giornate = (n) => `${n} giornat${n === 1 ? "a" : "e"}`;
  const sal = (g.inf ? `<span class="etichetta rossa">infortunio ${esc(g.inf[0])}: ${g.inf[1] === g.inf[2] ? g.inf[1] : g.inf[1] + "–" + g.inf[2]} giornate</span>` : "")
    + (g.squal ? `<span class="etichetta rossa">squalificato in campionato: ${giornate(g.squal)}</span>` : "")
    + (g.squal_coppa ? `<span class="etichetta rossa">squalificato in coppa: ${giornate(g.squal_coppa)}</span>` : "")
    + (g.diff ? `<span class="etichetta gialla">diffidato: al prossimo giallo salta una giornata</span>` : "");
  const fisico = [g.piede ? "piede " + esc(PIEDI[g.piede] || g.piede) : "", g.altezza ? g.altezza + " cm" : ""].filter(Boolean).join(" · ");
  if (mio && finestraAperta() && !g.bloc && g.anni > 0) azioni.push(`<button class="bottone secondario" data-azione="cerca-offerte" data-id="${esc(g.id)}">Cerca offerte</button>`);
  if (!mio && g.club != null && finestraAperta()) azioni.push(`<button class="bottone" data-azione="chiedi-prezzo" data-id="${esc(g.id)}">Che cosa volete per lui?</button>`);
  if (g.trattativa) azioni.push(g.trattativa === "svincolato" ? `<button class="bottone" data-azione="tratta-contratto" data-id="${esc(g.id)}">Proponi un contratto</button>`
    : `<button class="bottone secondario" data-azione="tratta-contratto" data-id="${esc(g.id)}">Tratta il contratto</button>`);
  azioni.push(`<button class="bottone secondario" data-azione="scegli-confronto" data-id="${esc(g.id)}">Confronta</button>`);
  const segui = mio ? "" : `<button class="bottone secondario piccolo segui ${g.seguito ? "attiva" : ""}" data-azione="segui" data-id="${esc(g.id)}">${g.seguito ? "★ Lo segui" : "☆ Segui"}</button>`;
  apriFoglio(`<div class="testa-giocatore"><div class="due-figure">${campoPosizione(g.pos, g.sec, g.piede)}${g.num != null && g.club != null ? maglia(g.colori, g.nome, g.num) : ""}</div>
    <h2>${esc(g.nome)} ${fasciaB(g.fascia)}</h2>${segui}
    <div class="ruoli">${posB(g.pos)} <b>${esc(g.nome_pos)}</b>${g.sec.length ? ` <span class="tenue">anche</span> ${g.sec.map(posB).join(" ")}` : ""}</div>
    <p class="tenue piccolo">${g.eta} anni · ${esc(g.naz || "—")}${g.anno ? " · nato nel " + g.anno : ""}${fisico ? "<br>" + fisico : ""}</p>
    ${sal || g.piano || g.chiede || g.ex_club ? `<p class="etichette">${sal}${g.piano ? `<span class="etichetta">piano: ${esc(g.piano)}</span>` : ""}${g.chiede ? '<span class="etichetta rossa">chiede la cessione</span>' : ""}${g.ex_club ? `<span class="etichetta">ex ${esc(g.ex_club[0])}</span>` : ""}</p>` : ""}</div>
    <div class="carta"><div style="display:flex;justify-content:space-between;align-items:end"><div>
        <div class="stima-grande">${g.min}–${g.max}</div><div class="tenue piccolo">valore stimato oggi</div>${g.pot != null ? `<div class="piccolo">può arrivare a <b>${g.pot}</b></div>` : ""}</div>
        <div class="destra piccolo">tra 3 stagioni<br><b>${g.futuro.prudente} · ${g.futuro.probabile} · ${g.futuro.ottimista}</b><br><span class="tenue">prudente · probabile · ottimista</span></div></div>
      <div class="conoscenza"><div style="width:${g.con}%"></div></div><div class="tenue piccolo">Conoscenza ${g.con}/100: più conosci un giocatore, più la stima è stretta.${g.prima_del_provino ? ` Prima del provino la stima era ${g.prima_del_provino[0]}–${g.prima_del_provino[1]}.` : ""}${g.provino && !g.provino.viene && !coperta ? " Non viene a un provino: si aspetta di essere scelto prima del tuo turno." : ""}</div></div>
    ${azioni.length ? `<div class="bottoni">${azioni.join("")}</div>` : ""}${offerta}${schedaIndicazione(g)}${schedaUmore(g)}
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
      `<div class="piccolo">Stagione ${s}: ${esc(d)}, ${a === b ? giornate(a) : a + "–" + b + " giornate"}${ric ? ' <span class="etichetta rossa">ricaduta</span>' : ""}</div>`).join("")}` : ""}`, alPosto);
}

// "Giocatore dell'anno · S1, S3": un'etichetta per premio, con le stagioni
function premiRaggruppati(premi) {
  const per = new Map();
  for (const [s, nome] of premi) per.set(nome, [...(per.get(nome) || []), s]);
  return [...per].map(([nome, ss]) => `<span class="etichetta premio">${esc(nome)} · ${ss.map((s) => "S" + s).join(", ")}</span>`).join("");
}

function mostraTecnico(id) {
  const t = (window._tecnici || {})[id] || (stato.tecnico && stato.tecnico.id === id ? stato.tecnico : null);
  if (!t) return perFoglio("tecnico", { id }).then((x) => { if (x) { (window._tecnici = window._tecnici || {})[id] = x; mostraTecnico(id); } });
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
// ------------------------------------------------------------ guida «Come si gioca»
// Tutte le regole in una pagina, nell'ordine della carriera; le cifre sono quelle del gioco
// (direttore.py, mercato.py, conoscenza.py, simula_draft.py). Si apre nel foglio, un argomento alla volta.
// ------------------------------------------------------------ umore, promesse e richieste (LEG137-LEG141)
const COLORE_UMORE = { felice: "verde", sereno: "verde", tranquillo: "", scontento: "gialla", "molto scontento": "rossa" };
const tanti = (n, uno, piu) => `${n} ${n === 1 ? uno : piu}`;
const etichettaUmore = (g) => (g.chiede ? '<span class="etichetta rossa">chiede la cessione</span>'
  : g.liv === "scontento" || g.liv === "molto scontento" ? `<span class="etichetta gialla">${g.liv}</span>` : "");
const vocePromessa = (p) => `<div class="voce" data-giocatore="${esc(p.id)}"><div class="corpo"><div class="nome">${esc(p.nome)}: ${esc(p.tipo.toLowerCase())}</div>
  <div class="dett a-capo">${esc(p.testo)}${p.finora ? ` Finora ${esc(p.finora)}.` : ""}</div></div></div>`;

// LEG163-LEG164: la fascia, gli amici e chi non si sopporta
const persona = (x) => `<a data-giocatore="${esc(x.id)}">${esc(x.nome)}</a>`;
const persone = (xs) => xs.map(persona).join(", ").replace(/, ([^,]*)$/, " e $1");
const effettoCapitano = (c) => (c.effetto > 0 ? `sta bene e tira su i compagni (${segno(c.effetto, 0)} di umore)` : c.effetto < 0 ? `è scontento e tira giù i compagni (${segno(c.effetto, c.effetto % 1 ? 1 : 0)} di umore)` : "per ora non sposta l'umore dei compagni");
function cartaCapitano(s) {
  const c = s.capitano;
  const coppie = (xs) => aPezzi(xs.map(([a, b]) => `<div class="piccolo">${persona(a)} e ${persona(b)}</div>`), 6);
  return `${c ? `<h3>Capitano</h3><p class="piccolo">${persona(c)}, ${esc(c.autorita)}: ${effettoCapitano(c)}.</p>
      <details><summary>Dai la fascia a un altro</summary><div class="lista">${c.altri.map((x) => `<button class="voce" data-azione="dai-fascia" data-id="${esc(x.id)}"><div class="corpo"><div class="nome">${esc(x.nome)}</div><div class="dett">${esc(x.autorita)}</div></div></button>`).join("")}</div>
      <p class="tenue piccolo">Chi riceve la fascia guadagna 3 punti di umore, ${esc(c.nome)} ne perde 8.</p></details>` : ""}
    ${s.amici.length ? `<h3>Amici</h3>${coppie(s.amici)}` : ""}${s.attriti.length ? `<h3>Non vanno d'accordo</h3>${coppie(s.attriti)}` : ""}`;
}

function cartaSpogliatoio() {
  const s = stato.spogliatoio;
  if (!s) return "";
  return `<div class="carta"><h2>Spogliatoio</h2>
    <div class="cifre squadra"><div class="cifra"><b>${s.media}</b><span>umore medio (${esc(s.livello)})</span></div>
      <div class="cifra"><b>${s.scontenti.length}</b><span>${s.scontenti.length === 1 ? "scontento" : "scontenti"}</span></div>
      <div class="cifra"><b>${s.chiedono}</b><span>${s.chiedono === 1 ? "chiede" : "chiedono"} la cessione</span></div></div>
    ${s.scontenti.length ? `<div class="lista">${s.scontenti.map((g) => `<button class="voce" data-giocatore="${esc(g.id)}">${posB(g.pos)}
        <div class="corpo"><div class="nome">${esc(g.nome)} ${fasciaB(g.fascia)}</div><div class="dett a-capo">${esc(g.causa || "")}</div>
          <div class="etichette-voce">${etichettaUmore(g)}</div></div>
        <div class="valore">${g.umore}<small>umore</small></div></button>`).join("")}</div>
      <p class="tenue piccolo">Tocca un giocatore per vedere che cosa non va e fargli una promessa.</p>` : '<p class="piccolo">Nessuno si lamenta.</p>'}
    ${cartaCapitano(s)}${s.promesse.length ? `<h3>Le tue promesse</h3><div class="lista">${s.promesse.map(vocePromessa).join("")}</div>` : ""}
    ${s.spinte.length ? `<p class="piccolo">Hai chiesto al tecnico di far giocare di più ${s.spinte.map(([id, n]) => `<a data-giocatore="${esc(id)}">${esc(n)}</a>`).join(" e ")}.</p>` : ""}
    ${inPartita() ? '<p class="tenue piccolo">Chi gioca lo decide il tecnico, ma puoi dirgli la tua dalla scheda di ogni giocatore: più minuti, titolare o a riposo.</p>' : ""}</div>`;
}

const ESITI = { riuscita: ["verde", "riuscita"], fallita: ["rossa", "mancata"], rifiutata: ["", "rifiutata"] };
const daRispondere = () => (stato.richieste ? stato.richieste.aperte.filter((r) => r.risponde).length : 0);
const voceRichiesta = (r) => `<div class="richiesta"><small>${r.da === "presidente" ? "Il presidente" : "Il tecnico"} · ${esc(r.titolo.toLowerCase())}</small>
      <div>${esc(r.testo)}</div>${r.finora ? `<div class="tenue piccolo">Finora ${esc(r.finora)}.</div>` : ""}
      ${r.risponde ? `<div class="bottoni"><button class="bottone piccolo" data-azione="rispondi" data-n="${r.n}" data-risposta="accetta">Va bene</button>
        ${r.leggera ? `<button class="bottone secondario piccolo" data-azione="rispondi" data-n="${r.n}" data-risposta="leggera">Chiedi di meno</button>` : ""}
        <button class="bottone secondario piccolo" data-azione="rispondi" data-n="${r.n}" data-risposta="rifiuta">Rifiuta</button></div>
        ${r.leggera ? `<div class="tenue piccolo">Se chiedi di meno: ${esc(r.leggera[0].toLowerCase() + r.leggera.slice(1))}</div>` : ""}`
      : `<div class="etichette-voce"><span class="etichetta">${{ leggera: "accettata, più leggera", attesa: "senza risposta: vale la metà" }[r.stato] || "accettata"}</span></div>`}</div>`;
function cartaRichieste() {
  const x = stato.richieste;
  if (!x) return "";
  const chiusa = (r) => `<div class="richiesta chiusa"><div>${esc(r.testo)}</div><div class="etichette-voce"><span class="etichetta ${ESITI[r.esito][0]}">${ESITI[r.esito][1]}</span>
      ${r.punti ? `<span class="tenue piccolo">${r.da === "presidente" ? "fiducia" : "rapporto"} ${segno(r.punti)}</span>` : ""}</div></div>`;
  return `<div class="carta ${daRispondere() ? "evidenza" : ""}"><h2>Presidente e tecnico</h2>
    <p class="piccolo">Presidente: <b>${esc(x.presidente[0].toLowerCase())}</b>. ${esc(x.presidente[1])}.</p>
    <div class="cifre due"><div class="cifra"><b>${stato.fiducia ?? "–"}</b><span>fiducia della proprietà</span></div>
      <div class="cifra"><b>${x.rapporto}</b><span>rapporto col tecnico (${esc(x.livello)})</span></div></div>
    ${x.aperte.length ? x.aperte.map(voceRichiesta).join("") : '<p class="tenue piccolo">Nessuna richiesta aperta.</p>'}
    ${x.chiuse.length ? `<details><summary>Richieste chiuse in questa stagione (${x.chiuse.length})</summary>${x.chiuse.map(chiusa).join("")}</details>` : ""}
    <p class="tenue piccolo">Se accetti una richiesta del presidente, riuscirci dà 3 punti di fiducia e mancarla ne toglie 4; più leggera dà e toglie meno,
      un rifiuto costa 1,5. Si risponde prima di andare avanti: dopo, la richiesta corre lo stesso ma vale la metà. Il rapporto col tecnico decide se ti ascolta quando gli chiedi di far giocare qualcuno.</p></div>`;
}

// ------------------------------------------------------------ la simulazione si ferma alle richieste (LEG156)
// «Fino a metà stagione» e «Fino alla fine» si fermano alla giornata in cui arriva una richiesta: si risponde nella finestra
// e si riprende, oppure si decide dopo, nell'Ufficio.
let ripresa = null;   // {n, mancano, fino}: la simulazione che si è fermata
async function giocaTutto() {
  ripresa = null;
  nascondiStriscia();
  const s = await azione("gioca", { fino: "tutto", richieste: true }, "Si gioca…");
  inCima();
  if (!s) return;
  if (!s.fermata || !(daRispondere() || nuoveProposte().length)) return mostraTrofei(s.trofei);
  ripresa = s.fermata;
  mostraTrofei(s.trofei, () => (s.fermata.proposta ? nuoveProposte().length && apriFoglio(finestraProposte()) : daRispondere() && apriFoglio(finestraRichiesta())));
}
const nuoveProposte = () => (stato.fase === "stagione" && stato.scambi ? stato.scambi.ricevute.filter((p) => p.scade === 3) : []);   // LEG168: arrivate in questa giornata
const bottoneRiprendi = () => {
  if (!ripresa) return "";
  const dove = ripresa.fino === "meta" ? "a metà stagione" : "alla fine";
  return `<button class="bottone" data-azione="riprendi">${ripresa.mancano ? `Riprendi: ${tanti(ripresa.mancano, "giornata", "giornate")} ${dove}` : `Vai avanti: si è arrivati ${dove}`}</button>`;
};
function finestraProposte() {
  const nuove = nuoveProposte();
  return `<h2>${nuove.length === 1 ? "Una proposta di scambio" : "Proposte di scambio"}</h2>
    <p class="tenue piccolo">È arrivata dopo la giornata ${stato.giornata}. Se decidi dopo la trovi nell'Ufficio e vale ancora 3 giornate.</p>
    ${nuove.map(cartaRicevuta).join("")}
    <div class="bottoni">${ripresa ? '<button class="bottone secondario" data-azione="riprendi">Vai avanti senza rispondere</button>' : ""}<button class="bottone secondario" data-chiudi>Decido dopo, nell'Ufficio</button></div>`;
}
async function rispondiProposta(accetta, indice, dallaFinestra) {
  if (accetta) scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
  const s = await azione(accetta ? "accetta_proposta" : "rifiuta_proposta", { indice }, null, dallaFinestra);
  if (!s) return;
  if (!dallaFinestra || !ripresa || !fogliAperti()) {
    if (dallaFinestra) chiudiFoglio();
    if (accetta) avviso("Scambio fatto: rose e scelte sono già aggiornate.", true);
    return;
  }
  if (nuoveProposte().length) return apriFoglio(finestraProposte(), true);
  apriFoglio(`<h2>Risposta data</h2><div class="carta"><p style="margin:0">${accetta ? "Scambio fatto: rose e scelte sono già aggiornate." : "Hai detto di no."}</p></div>
    <div class="bottoni">${bottoneRiprendi()}<button class="bottone secondario" data-chiudi>Mi fermo qui</button></div>`, true);
}
function finestraRichiesta() {
  const aperte = stato.richieste.aperte.filter((r) => r.risponde), dal = aperte[0].da === "presidente";
  return `<h2>${dal ? "Il presidente" : "Il tecnico"} ti chiede</h2>
    <p class="tenue piccolo">La simulazione si è fermata dopo la giornata ${stato.giornata}: si risponde prima di andare avanti.</p>
    <div class="carta richieste-finestra">${aperte.map(voceRichiesta).join("")}</div>
    <p class="tenue piccolo">${dal ? "Riuscirci dà 3 punti di fiducia, mancarla ne toglie 4; più leggera dà e toglie meno; un rifiuto costa 1,5." : "La risposta conta per il vostro rapporto."}
      Se vai avanti senza rispondere la richiesta corre lo stesso, ma vale la metà.</p>
    <div class="bottoni"><button class="bottone secondario" data-chiudi>Decido dopo, nell'Ufficio</button></div>`;
}
async function rispondiRichiesta(n, risposta, dallaFinestra) {
  const r = stato.richieste.aperte.find((x) => x.n === n);
  const s = await azione("rispondi_richiesta", { n, risposta }, null, true);
  if (!s || !dallaFinestra || !fogliAperti()) return;
  if (daRispondere()) return apriFoglio(finestraRichiesta(), true);
  const chiusa = stato.richieste.chiuse.find((x) => x.n === n);   // un rifiuto si paga subito
  const testo = risposta === "rifiuta" ? "Hai detto di no." : risposta === "leggera" ? `Hai ottenuto una richiesta più leggera: ${r.leggera[0].toLowerCase()}${r.leggera.slice(1)}` : "Hai detto di sì.";
  const punti = chiusa && chiusa.punti ? ` ${chiusa.da === "presidente" ? "Fiducia" : "Rapporto"} ${segno(chiusa.punti)}.` : "";
  if (ripresa && nuoveProposte().length) { avviso(testo, true); return apriFoglio(finestraProposte(), true); }   // nella stessa giornata è arrivata anche una proposta
  apriFoglio(`<h2>Risposta data</h2><div class="carta"><p style="margin:0">${esc(testo)}${punti}</p></div>
    <div class="bottoni">${bottoneRiprendi()}
      <button class="bottone secondario" data-chiudi>Mi fermo qui</button></div>`, true);
}
function riprendi() {
  if (!ripresa) return null;   // un doppio tocco non fa partire due simulazioni
  chiudiFoglio();
  return giocaTutto();
}

// La parte della scheda sull'umore di un tuo giocatore
function schedaUmore(g) {
  const v = g.vita;
  if (!v) return "";
  return `<div class="carta"><h3 style="margin-top:0">Umore</h3>
    <div class="umore"><b>${v.umore}</b><div><div class="traccia-umore ${COLORE_UMORE[v.livello] || "media"}"><div style="width:${Math.max(3, v.umore)}%"></div></div>
      <div class="piccolo">${esc(v.livello)}${v.chiede ? ' · <span class="t-rossa">chiede la cessione</span>' : ""}${v.effetto ? ` · rende ${segno(v.effetto)} in campo` : ""}</div></div></div>
    <p class="piccolo">${esc(v.carattere[0])}: ${esc(v.carattere[1].toLowerCase())}. ${v.capitano ? "È il <b>capitano</b>" : "Nel gruppo"}: ${esc(v.autorita)}.</p>
    ${v.amici.length ? `<p class="piccolo">È amico di ${persone(v.amici)}.</p>` : ""}${v.attriti.length ? `<p class="piccolo t-rossa">Non va d'accordo con ${persone(v.attriti)}.</p>` : ""}
    ${v.cause.length ? `<div class="cause">${v.cause.map(([t, p]) => `<div><span>${esc(t)}</span><b class="${p < 0 ? "t-rossa" : "t-verde"}">${segno(p, 0)}</b></div>`).join("")}</div>` : ""}
    ${v.promessa ? `<p class="piccolo"><b>La tua promessa</b>: ${esc(v.promessa.testo)}${v.promessa.finora ? ` Finora ${esc(v.promessa.finora)}.` : ""}</p>` : ""}
    ${v.promesse.length ? `<h3>Che cosa gli prometti?</h3><div class="lista">${v.promesse.map(([k, nome, testo]) => `<button class="voce" data-azione="prometti" data-id="${esc(g.id)}" data-tipo="${k}">
        <div class="corpo"><div class="nome">${esc(nome)}</div><div class="dett a-capo">${esc(testo)}</div></div></button>`).join("")}</div>
      <p class="tenue piccolo">Una promessa lo calma subito. Mantenerla lo rasserena; mancarla lo delude molto e pesa un poco su tutti gli altri.</p>`
    : v.motivo && !v.promessa ? `<p class="tenue piccolo">${esc(v.motivo)}.</p>` : ""}
    ${v.capitano ? "" : `<div class="bottoni"><button class="bottone secondario piccolo" data-azione="dai-fascia" data-id="${esc(g.id)}">Dagli la fascia di capitano</button></div>`}</div>`;
}

// ------------------------------------------------------------ maglia (LEG149)
const chiaro = (c) => { const n = parseInt(String(c).slice(1), 16); return ((n >> 16) * 299 + ((n >> 8) & 255) * 587 + (n & 255) * 114) / 1000 > 150; };
function maglia(colori, nome, numero) {
  const [a, b] = [(colori || [])[0] || "#55665d", (colori || [])[1] || "#ffffff"];
  const testo = Math.abs(parseInt(a.slice(1, 3), 16) - parseInt(b.slice(1, 3), 16)) + Math.abs(parseInt(a.slice(3, 5), 16) - parseInt(b.slice(3, 5), 16))
    + Math.abs(parseInt(a.slice(5, 7), 16) - parseInt(b.slice(5, 7), 16)) > 200 ? b : chiaro(a) ? "#0f1a14" : "#ffffff";
  const cognome = nome.split(" ").slice(-1)[0].toUpperCase();
  return `<svg class="maglia-grande" viewBox="0 0 100 96" role="img" aria-label="Maglia numero ${numero}">
    <path d="M32 6 6 20l9 22 11-5v53h48V37l11 5 9-22L68 6c-4 7-10 10-18 10S36 13 32 6Z" fill="${esc(a)}" stroke="var(--bordo-forte)" stroke-width="1.5" stroke-linejoin="round"/>
    <path d="M32 6c4 7 10 10 18 10S64 13 68 6l-5-2c-3 5-8 7-13 7s-10-2-13-7Z" fill="${esc(b)}"/>
    <text x="50" y="35" text-anchor="middle" font-size="${cognome.length > 11 ? 5.5 : cognome.length > 8 ? 6.8 : 8.4}" font-weight="800" fill="${esc(testo)}">${esc(cognome)}</text>
    <text x="50" y="73" text-anchor="middle" font-size="36" font-weight="800" fill="${esc(testo)}">${numero}</text></svg>`;
}

// ------------------------------------------------------------ confronto tra due giocatori
let attesaTrova = null, giroTrova = 0;
async function scegliConfronto(id) {
  const [g, r] = await Promise.all([perFoglio("scheda", { id }), chiama("rosa").catch(() => null)]);
  if (!g) return;
  const vicini = r ? r.giocatori.filter((x) => x.id !== id && x.ruolo === g.ruolo).slice(0, 8) : [];
  apriFoglio(`<h2>Confronta ${esc(g.nome)}</h2>
    <input id="trova" type="search" placeholder="Cerca un giocatore per nome" autocomplete="off" aria-label="Cerca un giocatore">
    <div id="trovati">${vicini.length ? `<p class="tenue piccolo">Nella tua rosa, nello stesso reparto:</p>${elencoConfronto(id, vicini)}` : ""}</div>`);
  $("#trova").addEventListener("input", (e) => {
    clearTimeout(attesaTrova);
    const testo = e.target.value;
    attesaTrova = setTimeout(async () => {
      const mio = ++giroTrova;
      const x = await chiama("trova", { testo, escludi: id }).catch(() => null);
      const box = $("#trovati");
      if (!x || !box || mio !== giroTrova || testo.trim().length < 2) return;
      box.innerHTML = x.giocatori.length ? elencoConfronto(id, x.giocatori)
        + (x.totale > x.giocatori.length ? `<p class="tenue piccolo">Altri ${x.totale - x.giocatori.length}: scrivi qualche lettera in più.</p>` : "") : '<div class="vuoto">Nessuno con questo nome</div>';
    }, 200);
  });
}
const elencoConfronto = (id, lista) => `<div class="lista">${lista.map((x) => `<button class="voce" data-azione="confronta" data-a="${esc(id)}" data-b="${esc(x.id)}">${posB(x.pos)}
  <div class="corpo"><div class="nome">${esc(x.nome)} ${fasciaB(x.fascia)}</div><div class="dett">${x.eta} anni${x.dove ? ` · ${esc(x.dove)}` : ""}</div></div>
  <div class="valore">${x.min}–${x.max}<small>stima</small></div></button>`).join("")}</div>`;

async function mostraConfronto(a, b) {
  const [g, h] = await Promise.all([perFoglio("scheda", { id: a }), chiama("scheda", { id: b }).catch((e) => { avviso(e.message); return null; })]);
  if (!g || !h) return;
  // vince: 1 il valore più alto, -1 il più basso, 0 nessuno dei due
  const riga = (nome, x, y, vince = 1, testo = (v) => v) => {
    if (x == null && y == null) return "";
    const d = x == null || y == null ? 0 : Math.sign(x - y) * vince;
    return `<tr><td class="${d > 0 ? "meglio" : ""}">${x == null ? "–" : testo(x)}</td><th>${esc(nome)}</th><td class="${d < 0 ? "meglio" : ""}">${y == null ? "–" : testo(y)}</td></tr>`;
  };
  const parole = (nome, x, y) => (x || y ? `<tr><td>${x || "–"}</td><th>${esc(nome)}</th><td>${y || "–"}</td></tr>` : "");
  const coppia = (x, y) => {
    const m = new Map((y || []).map(([n, v]) => [n, v]));
    return (x || []).filter(([n]) => m.has(n)).map(([n, v]) => riga(n, v, m.get(n)));
  };
  const testa = (x) => `<button class="testa-confronto" data-giocatore="${esc(x.id)}">${x.num != null && x.club != null ? maglia(x.colori, x.nome, x.num) : `<span class="senza-maglia">${posB(x.pos)}</span>`}
    <b>${esc(x.nome)}</b> ${fasciaB(x.fascia)}<small>${x.club != null ? esc(x.nome_club) : "senza club"}</small></button>`;
  const contratto = (x) => (x.club != null ? `${num(x.stip)} × ${x.anni}` : x.richiesta != null ? `chiede ~${num(x.richiesta)}` : "");
  const aree = coppia(g.aree, h.aree), capacita = coppia(g.capacita, h.capacita);
  const tendenze = (x) => (x.tendenze ? x.tendenze.map(([n, t]) => `${esc(n.toLowerCase())}: ${esc(t)}`).join("<br>") || "nessuna marcata" : "");
  const premi = (x) => (x.premi || []).length;
  apriFoglio(`<h2>Confronto</h2><div class="due-teste">${testa(g)}${testa(h)}</div>
    <div class="carta"><table class="confronto">
      ${riga("stima", g.stima, h.stima, 1, (v) => v)}${parole("intervallo", `${g.min}–${g.max}`, `${h.min}–${h.max}`)}
      ${riga("tra 3 stagioni", g.futuro && g.futuro.probabile, h.futuro && h.futuro.probabile)}
      ${riga("età", g.eta, h.eta, -1)}${riga("conoscenza", g.con, h.con, 0)}
      ${parole("ruoli", [g.pos, ...g.sec].map(posB).join(" "), [h.pos, ...h.sec].map(posB).join(" "))}
      ${parole("contratto", contratto(g), contratto(h))}
      ${riga("altezza", g.altezza || null, h.altezza || null, 0, (v) => v + " cm")}${parole("piede", PIEDI[g.piede], PIEDI[h.piede])}
      ${riga("premi", premi(g), premi(h))}</table></div>
    ${g.pres != null || h.pres != null ? `<h3>Questa stagione</h3><div class="carta"><table class="confronto">${riga("presenze", g.pres, h.pres)}${riga("gol", g.gol, h.gol)}
      ${riga("assist", g.ass, h.ass)}${riga("voto medio", g.voto || null, h.voto || null, 1, (v) => num(v))}</table></div>` : ""}
    ${aree.length ? `<h3>Aree (stima)</h3><div class="carta"><table class="confronto">${aree.join("")}</table></div>` : ""}
    ${capacita.length ? `<h3>Capacità (stima)</h3><div class="carta"><table class="confronto">${capacita.join("")}</table></div>`
      : '<p class="tenue piccolo">Le capacità si confrontano quando conosci tutti e due almeno 60 su 100.</p>'}
    ${g.tendenze || h.tendenze ? `<h3>Tendenze</h3><div class="carta"><table class="confronto parole">${parole("", tendenze(g), tendenze(h))}</table></div>` : ""}
    <p class="tenue piccolo">In verde il dato migliore. Sono le tue stime: chi conosci poco può essere più forte o più debole.</p>
    <div class="bottoni"><button class="bottone secondario" data-azione="scegli-confronto" data-id="${esc(a)}">Confronta ${esc(g.nome)} con un altro</button></div>`);
}

// ------------------------------------------------------------ «Cerca offerte» e «Che cosa volete per lui?» (LEG144)
const finestraAperta = () => Boolean(stato && stato.finestra && stato.scambi);
// I pulsanti portano con sé la proposta: un foglio coperto da un altro resta buono quando ci si torna
const bottoniOfferta = (p) => {
  const lato = (v) => v.map((x) => (x.crediti != null ? { id: x.id, crediti: x.crediti } : { id: x.id }));
  const dati = esc(JSON.stringify({ club: p.club, dai: lato(p.dai), ricevi: lato(p.ricevi) }));
  return `<button class="bottone" data-azione="accetta-offerta" data-proposta="${dati}">Accetta</button>
    <button class="bottone secondario" data-azione="modifica-offerta" data-proposta="${dati}">Modifica</button>`;
};
async function cercaOfferte(dai) {
  attesa("I club fanno le loro offerte…");
  const r = await perFoglio("cerca_offerte", { dai }).finally(fineAttesa);
  if (!r) return;
  const nomi = r.dai.map((x) => x.nome || `scelta del ${x.giro}° giro`).join(" e ");
  apriFoglio(`<h2>Offerte per ${esc(nomi)}</h2>
    <p class="tenue piccolo">${r.offerte.length ? `${r.club === 1 ? "Un club è interessato" : `${r.club} club sono interessati`}. Le offerte sono in ordine, dalla migliore per la tua squadra. Sono già valide: se accetti, lo scambio è fatto.`
      : "Nessun club può offrirti qualcosa che gli convenga e che stia nelle regole (tetto ingaggi, rose, minimi per ruolo)."}</p>
    ${r.offerte.map((p) => cartaProposta(p, bottoniOfferta(p), esc(p.nome))).join("")}`);
}
async function chiediPrezzo(id) {
  const r = await perFoglio("chiedi_prezzo", { id });
  if (!r) return;
  apriFoglio(`<h2>Che cosa volete per ${esc(r.nome)}?</h2>
    ${r.chiede ? `<p class="piccolo"><span class="etichetta rossa">ha chiesto la cessione</span> Il suo club si accontenta di meno.</p>` : ""}
    ${r.richieste.length ? `<p class="tenue piccolo">${esc(r.nome_club)} accetterebbe ${r.richieste.length === 1 ? "questo" : "uno di questi scambi"}: se accetti, è fatto.</p>
      ${r.richieste.map((p, i) => cartaProposta(p, bottoniOfferta(p), `Richiesta ${i + 1}`)).join("")}` : `<div class="carta"><p style="margin:0">«${esc(r.motivo)}»</p><p class="tenue piccolo">${esc(r.nome_club)}</p></div>`}`);
}

// ------------------------------------------------------------ trattative sui contratti (LEG145)
async function mostraTrattativa(id, alPosto = false, risposta = null, cifra = null, anni = null) {
  const t = await perFoglio("trattativa", { id });
  if (!t) return;
  const ora = t.durate.find((d) => d.anni === anni) || t.durate.find((d) => d.anni === t.naturale) || t.durate[t.durate.length - 1];
  apriFoglio(`<h2>Contratto di ${esc(t.nome)}</h2>
    <div class="cifre">${t.libero ? `<div class="cifra"><b>${t.eta}</b><span>anni, senza squadra</span></div>` : `<div class="cifra"><b>${num(t.stipendio)}</b><span>stipendio di oggi</span></div>
      <div class="cifra"><b>${Math.max(0, t.restano)}</b><span>${t.restano > 0 ? (t.restano === 1 ? "stagione rimasta" : "stagioni rimaste") : "contratto scaduto"}</span></div>`}
      <div class="cifra"><b>${t.spazio == null ? "∞" : num(Math.max(0, t.spazio))}</b><span>${t.spazio == null ? "nessun tetto" : "spazio per lui"}</span></div></div>
    ${risposta ? `<div class="carta evidenza"><p style="margin:0">«${esc(risposta)}»</p></div>` : ""}
    ${t.tipo ? `<div class="carta"><h3 style="margin-top:0">Quanto dura?</h3>
      <div class="durate">${t.durate.map((d) => `<button class="chip ${d === ora ? "attiva" : ""}" data-azione="tratta-durata" data-id="${esc(id)}" data-anni="${d.anni}">${stagioni(d.anni)}<small>chiede ${t.circa ? "~" : ""}${num(d.chiede)}</small></button>`).join("")}</div>
      <div class="riga-form"><label for="t-stipendio">La tua proposta, in crediti a stagione</label>
        <div class="cerca"><input id="t-stipendio" type="number" inputmode="decimal" min="${t.minimo}" step="0.05" value="${(cifra ?? ora.chiede).toFixed(2)}">
        <button class="bottone" data-azione="tratta-proponi" data-id="${esc(id)}" data-anni="${ora.anni}">Proponi</button></div></div>
      <p class="tenue piccolo">${t.circa ? "La richiesta è una stima, secondo quanto lo conosci: quella vera te la dice dopo la prima proposta. " : ""}Può accettare anche un po' meno di quello che chiede. A ogni no alza la richiesta del 5%; dopo ${t.no_massimi} no non tratta più fino alla prossima stagione${t.no ? ` (finora ${t.no})` : ""}.${t.libero ? " Il contratto comincia subito e questa stagione conta come la prima." : ""}</p></div>`
    : `<div class="carta"><p style="margin:0">${esc(t.motivo)}.</p></div>`}
    <p class="piccolo"><b>${esc(t.carattere[0])}</b>: ${esc(t.carattere[1].toLowerCase())}. Umore ${t.umore} (${esc(t.livello)}).${t.nota ? ` ${esc(t.nota)}` : ""}</p>`, alPosto);
}
async function proponiContratto(id, anni) {
  const stipendio = Number(String($("#t-stipendio").value).replace(",", "."));
  if (!(stipendio > 0)) return avviso("Scrivi uno stipendio");
  let s;
  try { s = await chiama("tratta", { id, anni, stipendio }); } catch (e) { return avviso(e.message); }
  const r = s.risposta_contratto;
  stato = s;
  if (r.accettato) { chiudiFoglio(); disegna(); return avviso(r.testo, true); }
  disegna();
  return mostraTrattativa(id, true, r.testo, stipendio, anni);
}

// ------------------------------------------------------------ calendario a mese (LEG146)
const MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre"];
const GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"];
const giorno = (iso) => { const [a, m, g] = iso.split("-").map(Number); return new Date(a, m - 1, g, 12); };
const dataBreve = (iso) => { const d = giorno(iso); return `${GIORNI[(d.getDay() + 6) % 7]} ${d.getDate()} ${MESI[d.getMonth()].slice(0, 3)}`; };
let vistaCalendario = "mese", meseCalendario = null;   // null: il mese della prossima partita
const NOMI_DERBY = ["", "derby", "derby acceso"];
const etichettaDerby = (n) => (n ? `<span class="etichetta ${n > 1 ? "rossa" : "gialla"}">${NOMI_DERBY[n]}</span>` : "");
function legaCalendario(x) {
  if (!x.eventi.length) return '<div class="vuoto">Il calendario non è ancora pronto</div>';
  const scelta = `<div class="filtri">${[["mese", "Mese"], ["elenco", "Elenco"]].map(([k, t]) => `<button class="chip ${vistaCalendario === k ? "attiva" : ""}" data-azione="vista-calendario" data-valore="${k}">${t}</button>`).join("")}</div>`;
  const luogo = (e) => (e.avv_n == null ? esc(e.avv) : `${e.casa == null ? "in campo neutro con" : e.casa ? "in casa con" : "a casa di"} ${esc(e.avv)}`);
  const esito = (e) => (e.ris ? `<b class="${{ V: "t-verde", P: "t-rossa" }[e.esito] || ""}">${esc(e.ris)}</b>` : "");
  const riga = (e) => `<tr ${e.chiave ? `class="toccabile" data-partita="${esc(e.chiave)}"` : ""}><td>${dataBreve(e.data)}</td>
      <td class="club a-capo">${luogo(e)}${e.derby ? ` ${etichettaDerby(e.derby)}` : ""}<br><span class="tenue piccolo">${esc(e.nome)}${e.se ? ", se passi il turno" : ""}</span></td><td>${esito(e)}</td></tr>`;
  if (vistaCalendario === "elenco") {
    const prossima = x.eventi.findIndex((e) => !e.giocata);
    const da = prossima < 0 ? Math.max(0, x.eventi.length - 13) : Math.max(0, prossima - 3);
    return `${scelta}<div class="carta">${tabellaAPezzi("", x.eventi.map(riga), da, da + 13, "Tutto il calendario")}</div>`;
  }
  const mesi = [...new Set(x.eventi.map((e) => e.data.slice(0, 7)))].sort();
  const primo = giorno(`${mesi[0]}-01`), ultimo = giorno(`${mesi[mesi.length - 1]}-01`);
  const tutti = [];
  for (let d = primo; d <= ultimo; d = new Date(d.getFullYear(), d.getMonth() + 1, 1, 12)) tutti.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`);
  const m = tutti.includes(meseCalendario) ? meseCalendario : x.oggi.slice(0, 7);
  const i = tutti.indexOf(m), inizio = giorno(`${m}-01`);
  const quanti = new Date(inizio.getFullYear(), inizio.getMonth() + 1, 0).getDate(), vuoti = (inizio.getDay() + 6) % 7;
  const per = new Map(x.eventi.filter((e) => e.data.startsWith(m)).map((e) => [Number(e.data.slice(8)), e]));
  const cella = (n) => {
    const e = per.get(n);
    if (!e) return `<div class="giorno"><span>${n}</span></div>`;
    const tocco = e.chiave ? `data-partita="${esc(e.chiave)}"` : e.avv_n != null ? `data-club="${e.avv_n}"` : "disabled";
    const nota = e.ris ? `<b class="${e.esito}">${esc(e.ris.split(" ")[0])}</b>` : `<b>${e.casa == null ? "" : e.casa ? "casa" : "fuori"}</b>`;
    return `<button class="giorno gara ${e.tipo} ${e.data === x.oggi && !e.giocata ? "prossima" : ""} ${e.derby ? "derby" : ""}" ${tocco} aria-label="${n} ${MESI[inizio.getMonth()]}, ${esc(e.nome)}: ${esc(e.avv)}${e.ris ? `, ${esc(e.ris)}` : ""}">
      <span>${n}</span>${e.avv_n != null ? stemma(e.colori, e.avv) : '<i class="ignoto">?</i>'}${nota}</button>`;
  };
  return `${scelta}<div class="carta"><div class="testa-mese">
      <button class="bottone secondario piccolo" data-azione="mese" data-mese="${tutti[i - 1] || ""}" ${i > 0 ? "" : "disabled"} aria-label="Mese prima">‹</button>
      <b>${MESI[inizio.getMonth()][0].toUpperCase()}${MESI[inizio.getMonth()].slice(1)}</b>
      <button class="bottone secondario piccolo" data-azione="mese" data-mese="${tutti[i + 1] || ""}" ${i < tutti.length - 1 ? "" : "disabled"} aria-label="Mese dopo">›</button></div>
      <div class="mese">${GIORNI.map((g) => `<div class="nome-giorno">${g}</div>`).join("")}${"<div></div>".repeat(vuoti)}${Array.from({ length: quanti }, (_, k) => cella(k + 1)).join("")}</div>
      <p class="tenue piccolo legenda-mese"><span class="punto campionato"></span>campionato <span class="punto coppa"></span>coppa${x.eventi.some((e) => e.tipo === "playoff") ? ' <span class="punto playoff"></span>playoff' : ""} <span class="punto derby"></span>derby</p></div>
    ${per.size ? `<div class="carta"><table>${[...per.values()].sort((a, b) => (a.data < b.data ? -1 : 1)).map(riga).join("")}</table></div>` : '<div class="vuoto">Nessuna partita in questo mese</div>'}`;
}

// ------------------------------------------------------------ premi del mese e Hall of Fame (LEG147-LEG148)
function cartaPremiMese(p, stagione = false) {
  const riga = (titolo, x, dett, attr) => (x ? `<div class="premio ${x.club_n === stato.utente ? "mio" : ""}"><small>${titolo}</small><a ${attr}>${esc(x.nome)}</a> <span class="tenue">${esc(x.club)}</span>
      <div class="tenue piccolo">${dett}</div></div>` : "");
  const g = p.giocatore, t = p.tecnico;
  return `<div class="carta"><h3 style="margin-top:0">Premi di ${esc(p.mese)}${stagione ? ` · stagione ${p.s}` : ""}</h3>
    ${riga("Giocatore del mese", g, g ? `voto medio ${num(g.voto)} · ${tanti(g.pres, "partita", "partite")} · ${g.gol} gol · ${g.assist} assist` : "", `data-giocatore="${esc((g || {}).id || "")}"`)}
    ${riga("Tecnico del mese", t, t ? `${t.punti} punti in ${tanti(t.partite, "partita", "partite")}` : "", `data-tecnico="${esc((t || {}).id || "")}"`)}</div>`;
}
function sempreMesi(s) {
  if (!s.mesi.length) return '<div class="vuoto">I premi del mese arrivano alla fine del primo mese di campionato</div>';
  return `${aPezzi(s.mesi.map((p) => cartaPremiMese(p, true)), 9, "Mesi precedenti")}
    <p class="tenue piccolo">Giocatore: il voto medio più alto tra chi ha giocato almeno il 70% delle partite del mese. Tecnico: più punti a partita rispetto a quelli che ci si aspettava dal suo club.</p>`;
}
function sempreHall(s) {
  const h = s.hall;
  const voce = (x) => `<div class="membro ${x.tuo ? "mio" : ""}" data-giocatore="${esc(x.id)}"><div class="nome">${posB(x.pos)} <b>${esc(x.nome)}</b><small>${x.stagione != null ? `ritirato nella stagione ${x.stagione}` : `${x.eta} anni`}</small></div>
      <div class="tenue piccolo">${esc(x.club)} · ${stagioni(x.stagioni)} · ${x.pres} presenze · ${x.gol} gol · ${x.ass} assist<br>${[tanti(x.premi, "premio", "premi"), tanti(x.titoli, "campionato", "campionati"), tanti(x.coppe, "coppa", "coppe")].join(" · ")}</div></div>`;
  return `<div class="carta evidenza"><h2>Hall of Fame</h2><p class="tenue piccolo">Ci entra chi si ritira dopo una grande carriera nella lega: almeno ${h.stagioni_minime} stagioni e ${num(h.soglia, 0)} punti.
      I punti vengono dai premi (8 il giocatore dell'anno), dai campionati (3), dalle coppe (1,5) e dai voti sopra la media, stagione per stagione. In verde chi ha giocato nel tuo club.</p></div>
    ${h.membri.length ? `<div class="carta">${aPezzi(h.membri.map(voce), 20, "Mostra altri")}</div>` : '<div class="vuoto">Ancora nessuno: servono carriere lunghe</div>'}
    ${h.attivi.length ? `<h3>In attività, i più vicini</h3><div class="carta">${h.attivi.map((x) => `<div class="membro ${x.tuo ? "mio" : ""}" data-giocatore="${esc(x.id)}"><div class="nome">${posB(x.pos)} <b>${esc(x.nome)}</b><small>${x.eta} anni · ${esc(x.club)}</small></div>
      <div class="traccia-umore verde"><div style="width:${Math.min(100, Math.max(3, (100 * x.punti) / h.soglia))}%"></div></div><div class="tenue piccolo">${num(x.punti, 0)} punti su ${num(h.soglia, 0)}${x.punti >= h.soglia ? ": entrerà quando si ritira" : ""}</div></div>`).join("")}</div>` : ""}`;
}

// ------------------------------------------------------------ guida
const GUIDA = [
  ["Il tuo ruolo e la proprietà", `
    <p>Sei il direttore sportivo: scegli tecnico, staff e giocatori. In campo decide il tecnico: formazione, modulo, compiti e cambi.</p>
    <p>A inizio stagione la proprietà fissa l'<b>obiettivo</b>: il posto previsto per la tua rosa, con due posizioni di margine in su e in giù (per esempio 5°–9°).
      A fine stagione aggiorna la <b>fiducia</b>, che parte da 50 su 100:</p>
    <ul><li>obiettivo centrato: +5;</li>
      <li>sopra l'obiettivo: +10, e 3 in più per ogni posto più in alto;</li>
      <li>sotto l'obiettivo: −10, e 5 in meno per ogni posto più in basso;</li>
      <li>in una stagione cambia al massimo di 25 punti;</li>
      <li>vincere la coppa o i playoff vale +5, perdere la finale +2 (ma non salvano dall'esonero).</li></ul>
    <p>A zero sei esonerato, se alla creazione hai lasciato l'esonero: puoi andare in un club che ha appena cambiato direttore, oppure chiudere la carriera.
      La difficoltà decide quanto sono bravi i direttori degli altri club a giudicare i giocatori.</p>`],
  ["L'inizio: tecnico, staff e draft", `
    <p>Un sorteggio decide il tuo posto nel draft iniziale. Poi, in quest'ordine:</p>
    <ol><li><b>Tecnico</b>: si sceglie prima dei giocatori, in ordine inverso al primo giro del draft. Chi sceglie per ultimo i giocatori sceglie per primo il tecnico.</li>
      <li><b>Staff</b>: medico, preparatore atletico, capo osservatore e analista, nello stesso ordine.</li>
      <li><b>Draft iniziale</b>: 25 giri a serpentina, cioè l'ordine si inverte a ogni giro. I giocatori entrano vicini al loro momento migliore, tra 19 e 33 anni.
        Negli ultimi giri si possono prendere solo i ruoli che ti mancano.</li></ol>
    <p>La rosa deve avere almeno 18 giocatori, con almeno 2 portieri, 6 difensori, 6 centrocampisti e 4 attaccanti.
      Il draft va avanti una scelta alla volta e si ferma sempre al tuo turno; puoi anche completarlo in automatico.</p>`],
  ["Stima, conoscenza e osservatori", `
    <p>Il valore vero di un giocatore non lo vedi. Vedi una <b>stima</b>, un intervallo come 62–70, e la <b>conoscenza</b> che ne hai, da 0 a 100:
      più lo conosci, più l'intervallo si stringe. Gli altri club hanno le loro stime e sbagliano anche loro.</p>
    <ul><li>La <b>fascia</b>, da S (i fuoriclasse) a D, dice il livello del giocatore: i più forti sono anche i più conosciuti fin dall'inizio.</li>
      <li>I tuoi giocatori li conosci quasi alla perfezione dopo una stagione in rosa; quelli della lega un poco a ogni stagione di partite. Chi non si vede si dimentica piano.</li>
      <li>Gli <b>osservatori</b> guardano tutta la classe del draft e hanno degli incarichi, tanti quanti gli altri club: ogni incarico stringe la stima di un giocatore.
        Il capo osservatore rende di più nel suo reparto di specialità.</li>
      <li>I giovani restano sempre un po' incerti: il loro futuro non è mai sicuro.</li>
      <li>L'<b>analista</b> segnala chi rende più di quanto lo stimi.</li>
      <li>Sotto la stima dei giocatori fino a 29 anni leggi fin dove <b>possono arrivare</b>, se giocano e crescono come ci si aspetta. Le liste si possono mettere in ordine di potenziale: prima chi può ancora crescere.</li>
      <li>Con <b>☆ Segui</b> nella scheda metti un giocatore nella lista «Da seguire» del Mercato (fino a 40): lo ritrovi con stima, contratto, prezzo e statistiche, e nelle liste ha una ★.</li></ul>`],
  ["Tetto ingaggi, cassa e contratti", `
    <p>I conti sono due, separati.</p>
    <p><b>Tetto ingaggi</b>: il massimo degli stipendi dei giocatori, uguale per tutti i club. Si sceglie alla creazione: stretto (pari al monte ingaggi medio della lega),
      normale (+3%), largo (+15%), nessuno, oppure una cifra fissa. Tranne la cifra fissa, si ricalcola ogni estate.
      Rinnovi, firme e scambi devono starci dentro; lo possono superare solo le firme allo stipendio minimo per completare la rosa.</p>
    <p><b>Cassa del club</b>: i crediti per gli stipendi di tecnico e staff, pagati a ogni inizio stagione, e per i cartellini negli scambi.
      Ogni estate entra la stessa cifra per tutti; la cassa ha un massimo e il resto si perde. Con il tetto largo, senza tetto o con una cifra alta la cassa è più grande.
      Chi mandi via prima della scadenza costa metà degli stipendi che restano.</p>
    <p><b>Contratti dei giocatori</b>:</p>
    <ul><li>lo stipendio si fissa alla firma secondo il valore atteso: raddoppia ogni 6 punti di valore e il minimo è 0,3 crediti;</li>
      <li>la durata normale è di 4 stagioni fino a 26 anni, 3 fino a 29, 2 fino a 31, poi 1; se <b>tratti</b> la scegli tu, da 1 a una in più del normale;</li>
      <li>nelle trattative ogni durata ha la sua richiesta: ai giovani che devono crescere un contratto lungo costa di più, dai 30 anni in su costa di meno perché dà sicurezza.
        Può accettare qualcosa meno di quello che chiede, secondo il carattere; a ogni no alza del 5% e dopo tre no non tratta più per quella stagione;</li>
      <li>gli esordienti del draft annuale firmano per 3 stagioni a stipendio basso, un po' più alto per le prime scelte. Poi il club ha l'opzione per altre 2 stagioni a stipendio doppio
        e, fino a 24 anni, la prelazione: li tiene allo stipendio di mercato, se entra nel tetto;</li>
      <li>puoi <b>tagliare</b> un giocatore dalla sua scheda, in estate o finché non manca meno di un quarto del campionato: metà dello stipendio resta nel monte di quella stagione,
        e fino all'estate dopo non lo puoi riprendere, neanche a meno.</li>
      <li><b>Stipendi stagione per stagione</b>, da Mercato → Contratti o dalla Rosa di ogni club: quanto si spende in questa stagione e nelle prossime quattro, e chi scade quando.</li></ul>`],
  ["Il tecnico e il mandato", `
    <p>Il tecnico è la scelta più importante. Il suo indice è la media delle sue competenze, con le fasce da S a C; lo paghi dalla cassa.</p>
    <p>A ogni inizio stagione gli dai il <b>mandato</b>: fino a tre richieste tra modulo, dimensione di gioco (per esempio la pressione: proteggere lo spazio o aggredire il portatore)
      e più minuti ai giovani fino a 22 anni. Le accetta secondo la sua <b>flessibilità</b>: un tecnico identitario rifiuta,
      uno flessibile si adatta ma rende un po' meno se gli chiedi cose lontane dalle sue idee.</p>
    <p>Durante la stagione gli puoi dare delle <b>indicazioni</b>, ma l'ultima parola è sua:</p>
    <ul><li>dalla scheda di un tuo giocatore: <b>più minuti</b> (fino a 2 giocatori, costa 4 punti di rapporto), <b>titolare</b> finché non cambi idea (fino a 3, costa 2)
        o <b>a riposo</b> nella prossima giornata (fino a 3, non costa niente). Alle prime due dice di no se il rapporto è teso o se il giocatore è troppo lontano dai titolari;</li>
      <li>con <b>«Prepara la partita»</b>: l'approccio contro un avversario (prudente contro chi è più forte, propositivo contro chi è più debole) e la <b>marcatura a uomo</b> sul loro giocatore migliore.
        Chi è marcato rende meno, ma anche chi lo marca: conviene solo contro le squadre che dipendono da un giocatore. Vale in tutte le partite della stagione contro quel club;</li>
      <li>con <b>«Scegli chi calcia e come finire»</b>, nella riga «Squadra»: chi tira i rigori e le punizioni quando è in campo, e che cosa fare quando perdi (dal 60°), quando vinci (dal 70°) e in parità (negli ultimi 20 minuti).
        Non costa niente. Nessuna scelta è la migliore per tutti: chi è più forte guadagna qualcosa a cercare il gol, chi è più debole a difendersi.</li></ul>
    <p>A metà stagione puoi cambiarlo una volta: chi arriva costa metà stipendio per quella stagione. In estate lo confermi, lo rinnovi se il contratto è scaduto, o ne scegli un altro.</p>`],
  ["L'intesa", `
    <p><b>Con il tecnico</b>: conta lo scarto tra le tendenze del giocatore e quello che il tecnico chiede. Vale da −4 a +0,5 punti di valore in ogni partita,
      e fuori ruolo cala. Il pallino accanto al nome la mostra: verde ottima, verde chiaro buona, giallo discreta, rosso scarsa.
      Giocando, le tendenze si avvicinano a quello che chiede il tecnico, più in fretta nei giovani; aiutano un tecnico che comunica bene ed è flessibile e la familiarità con il suo sistema.</p>
    <p><b>Tra compagni</b>: da 0 a 100. Parte da 20 (30 tra connazionali) e cresce ogni settimana passata insieme, di più giocando vicini in campo.
      In partita conta quella con i compagni vicini, fino a ±1,5 punti nel gioco di squadra: una squadra appena rifatta parte con poca intesa.</p>`],
  ["Umore, promesse e minuti", `
    <p>Ogni giocatore ha un <b>umore</b> da 0 a 100, che parte da 60. Lo muovono sei cose: i minuti che gioca rispetto a quelli che si aspetta, i risultati, lo stipendio,
      il gioco del tecnico, il clima dello spogliatoio e le tue promesse. Il <b>carattere</b> decide quanto pesa ognuna: l'ambizioso guarda i risultati, l'orgoglioso vuole giocare sempre.</p>
    <ul><li>Sotto 40 è scontento: rende un po' meno, fino a −1, e per rinnovare chiede fino al 50% in più. Sotto 25 non rinnova.</li>
      <li>Se resta sotto 35 per 3 giornate <b>chiede la cessione</b>; la ritira quando torna a 45. Vale anche negli altri club: un giocatore che vuole andare via costa meno negli scambi.</li>
      <li>A chi è scontento puoi fare una <b>promessa</b> dalla sua scheda: più minuti (almeno metà nelle prossime 8 partite), la cessione, un rinforzo o l'obiettivo. Al massimo 3 insieme.
        Mantenerla lo rasserena; mancarla gli toglie 15 punti, 2 a tutti i compagni, e per quella stagione non ti crede più.</li>
      <li>Il <b>capitano</b> è chi ha più ascolto nel gruppo: contano carisma, età, stagioni nel club e quanto è forte. Se sta bene dà 1 punto di umore a tutti i compagni, 2 se è uno che trascina;
        se è scontento ne toglie 1,5 o 3. Puoi dare la fascia a un altro: chi la riceve guadagna 3 punti, chi la perde ne lascia 8. Se il capitano va via, tutti perdono 2 punti.</li>
      <li><b>Amici e attriti</b>: chi gioca insieme a lungo può diventare amico, e stare con gli amici fa bene; pochi, invece, non si sopportano. Se cedi un giocatore, i suoi amici perdono subito 3 punti: prima dello scambio sei avvisato.</li>
      <li>A chi gioca poco può servire un'<b>indicazione al tecnico</b>: più minuti o titolare, dalla sua scheda. Le regole sono in «Il tecnico e il mandato».</li></ul>`],
  ["Le richieste di presidente e tecnico", `
    <p>Tu stai in mezzo. Ogni club ha un <b>presidente</b> con il suo carattere: chi guarda la classifica, chi i conti, chi vuole nomi famosi, chi i giovani in campo, chi risultati subito.
      Chiede qualcosa a inizio stagione, dopo la metà, prima di certi derby e d'estate.</p>
    <ul><li>Se accetti: +3 di fiducia se ci riesci, −4 se manchi. Se chiedi un traguardo più leggero: +1,5 e −3. Un rifiuto costa 1,5. Si risponde prima della giornata o della fase dopo: senza risposta la richiesta corre lo stesso, ma vale la metà.</li>
      <li>In una stagione le richieste danno al massimo 5 punti di fiducia e ne tolgono al massimo 8, e da sole non portano mai all'esonero.</li>
      <li>Il <b>tecnico</b> chiede un rinforzo nel reparto più debole, a metà stagione e d'estate, e di far riposare un titolare stanco. Il vostro rapporto va da 0 a 100, parte da 50 e riparte con un tecnico nuovo.</li></ul>`],
  ["Derby, rivali ed ex", `
    <ul><li>Quasi ogni club ha un <b>rivale</b> di sempre; altre rivalità nascono da eliminazioni in coppa e ai playoff, volate per il titolo e stelle passate da un club all'altro, e d'estate si raffreddano. Le trovi nella pagina di ogni club.</li>
      <li>Un derby pesa sul morale una volta e mezza, uno acceso il doppio, e chi vince guadagna 2 o 3 punti di umore in tutta la rosa; chi perde li perde.</li>
      <li>Chi ha giocato almeno 2 stagioni in un club, per le 2 successive è un <b>ex</b>: contro il vecchio club ha voglia di rivincita (+1). Se se n'è andato chiedendo la cessione, in casa loro lo fischiano (−0,5).</li></ul>`],
  ["La stagione", `
    <ul><li>Giochi una giornata alla volta, oppure fino a metà stagione o alla fine: in questo caso la simulazione <b>si ferma</b> quando il presidente o il tecnico ti chiede qualcosa, o un club ti propone uno scambio. Rispondi e la riprendi, oppure decidi dopo nell'Ufficio.</li>
      <li>Nell'Ufficio è aperto quello che serve adesso. Il resto è in righe con il dato principale, come il risultato dell'ultima giornata o la posizione: toccale per aprirle.</li>
      <li>Con «Gioca la giornata» la tua partita va <b>in diretta</b>: gol, cartellini, cambi e infortuni minuto per minuto, poi quella di coppa se c'è.
        Puoi accelerare o andare alla fine; la diretta si spegne togliendo la spunta sotto i bottoni.</li>
      <li><b>Priorità</b> della partita: massima (giocano i titolari anche se stanchi), normale, oppure turnover (riposa chi è stanco e i giovani giocano di più). In coppa ne scegli una a parte.</li>
      <li><b>Morale</b>, da 0 a 100: sale e scende con i risultati rispetto alle attese e vale da −0,4 a +0,3 punti per tutti i giocatori in campo.</li>
      <li>Un <b>discorso</b> alla squadra per girone: incoraggia, pretendi o togli pressione. Ognuno aiuta in certi momenti e si ritorce contro in altri.</li>
      <li>L'<b>approccio</b> di ogni partita (prudente, equilibrato o propositivo) lo sceglie il tecnico, se non glielo dici tu.</li>
      <li>Le squadre sono da 10 a 30, scelte alla creazione. Con un numero dispari a ogni giornata una squadra riposa: 2 turni di riposo a testa in una stagione.</li>
      <li><b>Coppa</b>: partite secche in settimana, in casa chi era più in basso nella stagione prima, finale in campo neutro; in parità supplementari e rigori.
        Parte dagli ottavi, o dai quarti con meno di 16 squadre: le squadre in più, le ultime della stagione prima, giocano prima un turno preliminare.</li>
      <li>Il <b>mercato</b> non si ferma. Fino a metà stagione puoi scambiare con gli altri club; dalla seconda stagione chi ha firmato in estate si muove solo da metà stagione. Ogni proposta che ricevi vale 3 giornate.
        Finché non manca meno di un quarto del campionato puoi anche firmare uno svincolato, trattando dalla sua scheda, o tagliare un giocatore.
        Gli altri club fanno lo stesso, soprattutto quando un titolare resta fuori a lungo.</li>
      <li>A <b>metà stagione</b> puoi cambiare tecnico e usare la finestra di scambi, l'ultima fino all'estate.</li>
      <li>Il <b>calendario</b> a mese è nella Lega: campionato quasi sempre nel fine settimana, coppa il mercoledì, playoff a giugno. Tocca una partita giocata per rivederla.</li>
      <li>A parità di punti contano differenza reti, gol fatti, scontri diretti e infine il sorteggio.</li></ul>`],
  ["Allenamento, crescita ed età", `
    <ul><li><b>Intensità</b> degli allenamenti, leggera, normale o intensa: più è alta, più in fretta si impara, ma c'è meno recupero e ci sono più infortuni in allenamento.
        Si cambia a inizio stagione e a metà stagione.</li>
      <li><b>Piani individuali</b> per alcuni giocatori: crescita (per chi non ha raggiunto il picco), mantenimento (meno declino dai 30 anni)
        o nuova posizione (in una stagione diventa una sua posizione secondaria). Contano le settimane nel club senza infortuni.</li>
      <li><b>Crescita</b>: i giovani partono sotto il loro valore massimo e crescono ogni stagione, fino a 30 anni, finché lo raggiungono.
        Crescono di più se giocano molto e giocano bene rispetto ai pari ruolo, al netto della forza della squadra; in panchina crescono poco.</li>
      <li><b>Declino</b>: a 31 e 32 anni si perdono 1,5 punti a stagione, dai 33 in poi 3. Chi gioca molto e bene cala meno.</li>
      <li><b>Ritiro</b>: tra i 33 e i 39 anni, i portieri due anni dopo. Chi si ritira non torna come giocatore, ma può tornare come tecnico.</li></ul>`],
  ["Fine stagione: playoff e premi", `
    <p><b>Playoff</b>, se scelti alla creazione, tra le prime 4 o le prime 8: si giocano dopo l'ultima giornata. Quarti e semifinali con andata e ritorno, il ritorno in casa della meglio piazzata
      e conta il totale dei gol; la finale è secca, in campo neutro; in parità supplementari e rigori. Chi vince i playoff è il campione,
      ma la proprietà giudica sempre la posizione in campionato.</p>
    <p><b>Premi</b>: giocatore dell'anno, miglior giovane (fino a 21 anni), miglior portiere, miglior difensore e squadra della stagione in 4-3-3, per voto medio tra chi ha giocato almeno metà dei minuti.
      La rivelazione dell'anno è chi ha reso di più rispetto al voto che ci si aspettava dalla stima della lega, tra i meno stimati del suo ruolo.
      Poi il capocannoniere, il miglior assistman (più assist) e il tecnico dell'anno, quello che ha guadagnato più posti rispetto al previsto. Li ritrovi nella Storia e nella scheda di ogni giocatore.
      Dal riepilogo puoi condividere la stagione come immagine.</p>
    <p><b>Resoconto</b>: tecnico e analista danno un voto da 4 a 10 a chi ha giocato almeno un quarto dei minuti. L'analista guarda solo i numeri;
      il tecnico conta anche quanto ha giocato e quanto ci si aspettava da lui. Accanto leggi quanto ognuno è cresciuto o calato.</p>
    <p><b>Graduatorie</b>, nella Lega: la classifica di forza dei club e la corsa al giocatore dell'anno. Escono prima del campionato e alla fine di ogni mese, e si guardano e basta. Con loro esce il <b>draft previsto</b>, in Lega → Draft: chi potrebbe scegliere chi al primo giro del prossimo draft.
      La classifica di forza parte dalla rosa e poi conta sempre di più i gol fatti e subiti; la corsa mostra i primi dieci per voto medio.</p>
    <p><b>Premi del mese</b>: giocatore (voto medio più alto con almeno il 70% delle partite del mese) e tecnico (più punti di quelli attesi dal suo club). Li trovi nella Lega.</p>
    <p><b>Hall of Fame</b>: ci entra chi si ritira dopo almeno 4 stagioni nella lega con abbastanza premi, titoli e voti alti. È in «Di sempre», con chi in attività ci si avvicina.</p>
    <p><b>Trofei</b>: quando si assegna il campionato o la coppa si apre una schermata, con la festa se hai vinto tu; per i premi del mese passa una striscia in alto.</p>
    <p><b>Traguardi</b>: 16 sfide della carriera (15 senza playoff), come vincere titolo e coppa nella stessa stagione, portare un club previsto nella metà bassa al titolo
      o restare 5 stagioni di fila nello stesso club. Si controllano a fine stagione e li trovi nella Storia.</p>`],
  ["L'estate, passo per passo", `
    <p>In ogni passo hai due pareri. I <b>consigli del tecnico</b>: fino a 3 ruoli da rinforzare, che tipo di giocatore vuole e i nomi di chi puoi prendere in quel momento,
      tra contratti da rinnovare, draft, scambi e svincolati. Anche lui sbaglia: meno se analizza bene.
      Gli <b>incedibili</b>: fino a 3 per il tecnico, chi toglierebbe troppo all'undici o un giovane che può diventare molto più forte, e fino a 3 per l'analista, chi rende molto o rende bene e costa poco.
      È un avviso, non un divieto: puoi cederli lo stesso.</p>
    <ol><li><b>Tecnico e staff</b>: li confermi, rinnovi chi ha il contratto scaduto o scegli tra i liberi.</li>
      <li><b>Contratti in scadenza</b>: rinnovi chi entra nel tetto, usi opzione o prelazione sugli esordienti, oppure lasci andare.
        Chi lasci andare diventa svincolato e preferisce un poco il club di prima.</li>
      <li><b>Draft annuale</b>: 2 giri, con ragazzi tra 17 e 22 anni, più spesso 18. L'ordine è inverso alla classifica, oppure c'è la <b>lotteria</b> se l'hai scelta:
        le ultime si sorteggiano le prime scelte con le probabilità decise alla creazione, chi esce lascia l'urna e poi si va in ordine inverso.
        Con i playoff alla lotteria vanno solo le squadre rimaste fuori.<br>
        Prima di cominciare ogni club fa 6 <b>provini</b>: vede da vicino un giovane e la sua stima si stringe. Chi si aspetta di essere scelto molto prima del tuo turno non viene; gli inviti che non usi li fanno i tuoi osservatori.
        Chi scegli firma da solo, ma fino all'inizio della stagione puoi <b>rinunciare</b>: nel monte non resta niente, diventa svincolato e fino all'estate dopo non lo puoi prendere.<br>
        Tra una scelta e l'altra puoi fare <b>scambi</b>: le scelte che restano hanno già il loro numero, quindi il loro valore si conosce meglio.</li>
      <li><b>Scambi</b>: giocatori sotto contratto, scelte dei prossimi tre draft e crediti; un acquisto è uno scambio in cui dai solo crediti.
        Il club risponde secondo le sue stime: accetta se ci guadagna e se non rafforza te più di sé; dopo un rifiuto chiede di più e a volte fa una controproposta.
        Dopo lo scambio ogni club deve stare nel tetto. Chi ha firmato quest'estate si potrà scambiare a metà stagione.<br>
        <b>«Cerca offerte»</b> chiede a tutti i club che cosa darebbero per i giocatori che scegli; <b>«Che cosa volete per lui?»</b>, nella scheda di un giocatore, chiede al suo club fino a tre richieste.
        Domandare non conta come proposta, e le offerte che vedi sono già valide.<br>
        Ogni club ha un <b>progetto</b>, che cambia con la rosa: circa un quarto <b>punta al titolo</b> e cerca giocatori pronti, un quarto <b>ricostruisce</b> e vuole giovani e scelte, gli altri stanno in mezzo.
        Una <b>scelta</b> futura vale secondo il posto che si prevede per quel club: le prime tre o quattro valgono molto, dalla metà del primo giro in poi quasi niente, e più il draft è lontano meno vale.
        Una scelta appena scambiata si può cedere di nuovo dalla finestra dopo.</li>
      <li><b>Svincolati</b>: il mercato dura 6 giornate. Fai le offerte e vai avanti: ogni giorno uno svincolato firma con chi lo convince di più, oppure aspetta. Vedi quanti club lo cercano e, dopo ogni giornata, che cosa risponde a te:
        puoi rilanciare, cambiare la durata o ritirarti. Chi è molto cercato all'inizio pretende di più; con il passare dei giorni le pretese scendono, ma i posti finiscono.
        Contano stipendio, posto da titolare, club di prima e forza della squadra.</li>
      <li><b>Completa la rosa</b>: se mancano giocatori per i minimi o per arrivare a 18, firmi svincolati allo stipendio minimo per una stagione, anche oltre il tetto.</li></ol>`],
  ["Salvare le carriere", `
    <ul><li>La carriera si salva da sola sul telefono; puoi tenerne fino a 10.</li>
      <li>Se la stessa carriera è aperta in due schede, vale quella andata avanti per ultima: l'altra se ne accorge, si aggiorna e ti chiede di rifare l'ultima scelta.</li>
      <li>Con «Esporta» ne fai una copia in un file; con «Importa qui» la riapri in una carriera libera, anche su un altro telefono.</li>
      <li>Se il telefono non riesce a salvare, per esempio perché lo spazio è finito, compare una striscia rossa: puoi continuare a giocare, ma prima di chiudere l'app tocca «Riprova» o «Esporta».</li>
      <li>Su iPhone apri l'app dall'icona sulla schermata Home. Se la usi da Safari e non la apri per 7 giorni, l'iPhone può cancellare le carriere.</li>
      <li>Se togli l'icona dalla schermata Home si cancellano anche le carriere salvate: prima esportale.</li></ul>`],
];

// Le regole scelte alla creazione della carriera aperta
function cartaRegoleCarriera() {
  if (!stato) return "";
  const rl = stato.regole_lega || {};
  const tetto = stato.tipo_tetto === "Nessuno" ? "nessuno"
    : stato.tipo_tetto === "Personalizzato" ? `fisso a ${String(stato.tetto_fisso).replace(".", ",")} crediti`
    : `${String(stato.tipo_tetto || "Normale").toLowerCase()}${stato.tetto != null ? `, oggi ${num(stato.tetto)}` : ""}`;
  return `<div class="carta"><h3 style="margin-top:0">Le regole di questa carriera</h3>
    <p class="piccolo" style="margin:0">${stato.squadre} squadre${stato.squadre % 2 ? " (a ogni giornata una riposa)" : ""} · difficoltà ${esc(String(stato.livello || "Normale").toLowerCase())} · calciatori ${stato.origine === "inventati" ? "inventati" : "storici"}.<br>
      Tetto ingaggi ${tetto}. Playoff: ${rl.playoff ? `tra le prime ${rl.playoff}` : "no"}. Draft annuale: ${rl.lotteria ? "con la lotteria" : "in ordine inverso alla classifica"}.</p></div>`;
}

function htmlGuida() {
  return `<h2>Come si gioca</h2>
    <p class="tenue piccolo">Le regole in ordine, dall'inizio della carriera all'estate. Tocca un argomento per aprirlo.</p>
    ${cartaRegoleCarriera()}${stato && stato.stagione === 1 && guidataSpenta() ? '<div class="bottoni"><button class="bottone secondario piccolo" data-azione="mostra-guidata">Rimetti i consigli della prima stagione</button></div>' : ""}
    <div class="carta guida">${GUIDA.map(([titolo, testo], i) => `<details${i === 0 ? " open" : ""}><summary>${titolo}</summary><div class="guida-testo">${testo}</div></details>`).join("")}</div>`;
}

// ------------------------------------------------------------ la stagione come immagine da condividere
// Un'immagine larga 1080 px (alta quanto serve) con risultato, andamento, classifica e premi. Si prepara al primo tocco
// e si condivide al secondo: l'iPhone apre il menu Condividi solo subito dopo un tocco.
const IMG = { W: 1080, P: 60, font: "Manrope, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  sfondo: "#f4f6f5", carta: "#ffffff", bordo: "#e3e8e5", testo: "#0f1a14", tenue: "#5b6b63", verde: "#0f7a43",
  scuro: "#0a5a31", chiaro: "#e6f2ea", giallo: "#d4a017" };
const PERCORSO_TROFEO = "M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0V4ZM7 6H4a3 3 0 0 0 3 4M17 6h3a3 3 0 0 1-3 4";   // l'icona della scheda Lega
let immagine = { url: null, file: null };

const stagioneDa = (s) => [stato && stato.riepilogo, ...storiaVista].find((r) => r && r.stagione === s) || null;

function caricaFigura(src) {
  return new Promise((ok) => { const f = new Image(); f.onload = () => ok(f); f.onerror = () => ok(null); f.src = src; });
}

function tondo(c, x, y, w, h, r) {
  r = Math.min(r, w / 2, h / 2);
  c.beginPath(); c.moveTo(x + r, y);
  c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r);
  c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath();
}

// Scrive una riga: se non ci sta, rimpicciolisce il carattere fino al 75% e poi accorcia con i puntini
function scrivi(c, testo, x, y, { size = 28, peso = 600, colore = IMG.testo, max = 0, allinea = "left" } = {}) {
  let t = String(testo ?? ""), s = size;
  const font = (k) => `${peso} ${k}px ${IMG.font}`;
  c.font = font(s);
  while (max && s > size * 0.75 && c.measureText(t).width > max) c.font = font(--s);
  if (max && c.measureText(t).width > max) {
    while (t.length > 1 && c.measureText(t + "…").width > max) t = t.slice(0, -1);
    t = t.trimEnd() + "…";
  }
  c.fillStyle = colore; c.textAlign = allinea; c.textBaseline = "alphabetic";
  c.fillText(t, x, y);
  return c.measureText(t).width;
}

// Testo lungo su più righe; restituisce le righe senza disegnarle
function righeDi(c, testo, max, size, peso = 600) {
  c.font = `${peso} ${size}px ${IMG.font}`;
  const righe = [];
  let riga = "";
  for (const parola of String(testo).split(" ")) {
    const prova = riga ? `${riga} ${parola}` : parola;
    if (riga && c.measureText(prova).width > max) { righe.push(riga); riga = parola; } else riga = prova;
  }
  if (riga) righe.push(riga);
  return righe;
}

function cartaImg(c, x, y, w, h) {
  c.save();
  c.shadowColor = "rgba(15, 26, 20, .08)"; c.shadowBlur = 28; c.shadowOffsetY = 8;
  tondo(c, x, y, w, h, 36); c.fillStyle = IMG.carta; c.fill();
  c.restore();
  tondo(c, x, y, w, h, 36); c.strokeStyle = IMG.bordo; c.lineWidth = 2; c.stroke();
}

function stemmaImg(c, colori, nome, x, y, d) {
  const [a, b] = colori || ["#334155", "#fff"];
  const g = c.createLinearGradient(x, y, x + d, y + d);
  g.addColorStop(0, a); g.addColorStop(0.58, a); g.addColorStop(0.58, b); g.addColorStop(1, b);
  c.beginPath(); c.arc(x + d / 2, y + d / 2, d / 2, 0, Math.PI * 2);
  c.fillStyle = g; c.fill();
  c.lineWidth = 6; c.strokeStyle = "#fff"; c.stroke();
  scrivi(c, String(nome || "").split(" ").pop().slice(0, 3).toUpperCase(), x + d / 2, y + d / 2 + d * 0.1, { size: Math.round(d * 0.27), peso: 800, colore: b, allinea: "center" });
}

function trofeoImg(c, x, y, s, colore) {
  c.save(); c.translate(x, y); c.scale(s / 24, s / 24);
  c.strokeStyle = colore; c.lineWidth = 2; c.lineCap = "round"; c.lineJoin = "round";
  c.stroke(new Path2D(PERCORSO_TROFEO));
  c.restore();
}

// Etichette tonde su più righe (traguardi della stagione): restituisce l'altezza occupata, disegnando solo se disegna
function etichetteImg(c, voci, x, y, max, disegna) {
  const h = 56, spazio = 12, size = 26;
  let cx = x, cy = y;
  for (const v of voci) {
    c.font = `700 ${size}px ${IMG.font}`;
    const w = Math.min(max, c.measureText(v.testo).width + 40 + (v.trofeo ? 40 : 0));
    if (cx > x && cx + w > x + max) { cx = x; cy += h + spazio; }
    if (disegna) {
      tondo(c, cx, cy, w, h, h / 2); c.fillStyle = v.sfondo; c.fill();
      if (v.trofeo) trofeoImg(c, cx + 18, cy + 13, 30, v.colore);
      scrivi(c, v.testo, cx + 20 + (v.trofeo ? 40 : 0), cy + 37, { size, peso: 700, colore: v.colore, max: w - 40 - (v.trofeo ? 40 : 0) });
    }
    cx += w + spazio;
  }
  return voci.length ? cy + h - y : 0;
}

function andamentoImg(c, a, n, ob, x, y, w, h) {
  const noti = a.map((p, i) => [i + 1, p]).filter(([, p]) => p != null);
  const G = a.length, L = 56, R = 64;
  const X = (g) => x + L + ((g - 1) / Math.max(1, G - 1)) * (w - L - R);
  const Y = (p) => y + 12 + ((p - 1) / Math.max(1, n - 1)) * (h - 24);
  if (ob) {
    const y1 = Math.max(y + 12, Y(ob[0] - 0.5)), y2 = Math.min(y + h - 12, Y(ob[1] + 0.5));
    c.fillStyle = "rgba(212, 160, 23, .22)"; c.fillRect(x + L, y1, w - L - R, y2 - y1);
  }
  c.strokeStyle = IMG.bordo; c.lineWidth = 2;
  for (const p of [1, n]) {
    c.beginPath(); c.moveTo(x + L, Y(p)); c.lineTo(x + w - R, Y(p)); c.stroke();
    scrivi(c, `${p}°`, x + L - 12, Y(p) + 8, { size: 22, peso: 700, colore: IMG.tenue, allinea: "right" });
  }
  c.strokeStyle = IMG.verde; c.lineWidth = 6; c.lineJoin = "round"; c.lineCap = "round";
  c.beginPath();
  let unito = false;
  a.forEach((p, i) => {
    if (p == null) { unito = false; return; }
    if (unito) c.lineTo(X(i + 1), Y(p)); else c.moveTo(X(i + 1), Y(p));
    unito = true;
  });
  c.stroke();
  const [ug, up] = noti[noti.length - 1];
  c.beginPath(); c.arc(X(ug), Y(up), 10, 0, Math.PI * 2);
  c.fillStyle = IMG.verde; c.fill(); c.lineWidth = 5; c.strokeStyle = IMG.carta; c.stroke();
  scrivi(c, `${up}°`, X(ug) + 18, Y(up) + 9, { size: 26, peso: 800 });
}

async function immagineStagione(r) {
  try { await Promise.all(["800 40px Manrope", "700 40px Manrope", "600 40px Manrope"].map((f) => document.fonts.load(f))); } catch (e) { /* carattere di sistema */ }
  const icona = await caricaFigura("icons/icon-192.png");
  const { W, P } = IMG;
  const u = r.utente, n = r.classifica.length, ob = u.obiettivo;
  const mia = r.classifica[u.posizione - 1] || {};
  const campione = r.campione === u.club;
  const tela = document.createElement("canvas");
  tela.width = W; tela.height = 3000;
  const c = tela.getContext("2d");
  c.fillStyle = IMG.sfondo; c.fillRect(0, 0, W, tela.height);

  // striscia di campo in alto, come i titoli delle carte in evidenza
  const B = 360;
  c.fillStyle = IMG.verde; c.fillRect(0, 0, W, B);
  c.fillStyle = "rgba(0, 0, 0, .09)";
  for (let x = 0; x < W; x += 144) c.fillRect(x, 0, 72, B);
  c.strokeStyle = "rgba(255, 255, 255, .28)"; c.lineWidth = 4;
  c.beginPath(); c.moveTo(W * 0.88, 0); c.lineTo(W * 0.88, B); c.stroke();
  c.beginPath(); c.arc(W * 0.88, B / 2, 110, 0, Math.PI * 2); c.stroke();
  if (icona) {
    c.save(); tondo(c, P, 50, 84, 84, 20); c.clip(); c.drawImage(icona, P, 50, 84, 84); c.restore();
  }
  scrivi(c, "All-Time League", P + 108, 88, { size: 36, peso: 800, colore: "#fff", max: W - P * 2 - 108 });
  scrivi(c, campione ? `Campione della stagione ${r.stagione}` : `Stagione ${r.stagione}`, P + 108, 128, { size: 28, peso: 700, colore: "rgba(255, 255, 255, .9)", max: W - P * 2 - 108 });
  stemmaImg(c, mia.colori || (stato && stato.club.colori), u.club, P, 176, 112);
  scrivi(c, u.club, P + 140, 234, { size: 52, peso: 800, colore: "#fff", max: W - P * 2 - 140 });
  scrivi(c, `Tecnico: ${u.tecnico}`, P + 140, 278, { size: 26, peso: 600, colore: "rgba(255, 255, 255, .88)", max: W - P * 2 - 140 });

  // il risultato: posizione, obiettivo, fiducia e andamento
  const X0 = P + 44, larga = W - P * 2 - 88;
  const esito = u.posizione < ob[0] ? ["Sopra l'obiettivo", IMG.chiaro, IMG.scuro] : u.posizione > ob[1] ? ["Sotto l'obiettivo", "#fdecec", "#a61b1b"] : ["Obiettivo centrato", IMG.chiaro, IMG.scuro];
  const oro = { sfondo: "rgba(212, 160, 23, .22)", colore: "#5c4300" }, neutra = { sfondo: "#eef2f0", colore: IMG.testo };
  const traguardi = [];
  if (campione) traguardi.push({ testo: r.playoff ? "Campione: playoff vinti" : "Campione", trofeo: true, ...oro });
  if (r.playoff && r.primo === u.club) traguardi.push({ testo: "1° in campionato", ...(campione ? neutra : oro) });
  if (r.playoff && u.playoff && u.playoff !== "campione") traguardi.push({ testo: `Playoff: ${{ finale: "finale persa", semifinali: "semifinale", quarti: "quarti" }[u.playoff] || u.playoff}`, ...neutra });
  if (u.coppa === "vinta") traguardi.push({ testo: "Coppa vinta", trofeo: true, ...oro });
  else if (u.coppa) traguardi.push({ testo: `Coppa: ${u.coppa === "finale" ? "finale persa" : u.coppa}`, ...neutra });
  const hT = etichetteImg(c, traguardi, X0, 0, larga, false);
  const conAndamento = (u.andamento || []).filter((p) => p != null).length >= 2;
  const y1 = B - 30, h1 = 44 + 340 + (hT ? 28 + hT : 0) + 40;
  cartaImg(c, P, y1, W - P * 2, h1);
  const t = y1 + 44, colonna = conAndamento ? 400 : larga;
  scrivi(c, "IN CAMPIONATO", X0, t + 22, { size: 22, peso: 800, colore: IMG.tenue });
  const wn = scrivi(c, `${u.posizione}°`, X0 - 4, t + 168, { size: 160, peso: 800, colore: IMG.scuro });
  scrivi(c, "posto", X0 + wn + 10, t + 168, { size: 38, peso: 700 });
  c.font = `700 26px ${IMG.font}`;
  const we = c.measureText(esito[0]).width + 40;
  tondo(c, X0, t + 196, we, 52, 26); c.fillStyle = esito[1]; c.fill();
  scrivi(c, esito[0], X0 + 20, t + 231, { size: 26, peso: 700, colore: esito[2] });
  scrivi(c, `Obiettivo ${ob[0]}°–${ob[1]}°`, X0, t + 296, { size: 28, peso: 600, colore: IMG.tenue, max: colonna });
  scrivi(c, `Fiducia ${u.fiducia_prima} → ${u.fiducia_dopo}`, X0, t + 336, { size: 28, peso: 600, colore: IMG.tenue, max: colonna });
  if (conAndamento) {
    const xa = X0 + 430, wa = W - P - 44 - xa;
    scrivi(c, "ANDAMENTO", xa, t + 22, { size: 22, peso: 800, colore: IMG.tenue });
    andamentoImg(c, u.andamento, n, ob, xa, t + 44, wa, 290);
  }
  if (hT) etichetteImg(c, traguardi, X0, t + 340 + 28, larga, true);
  let y = y1 + h1 + 32;

  // classifica finale: le prime e, se più in basso, la tua riga
  const righe = u.posizione <= 8 ? r.classifica.slice(0, 8).map((x, i) => [i + 1, x])
    : [...r.classifica.slice(0, 6).map((x, i) => [i + 1, x]), null, [u.posizione, mia]];
  const hR = 58, h2 = 44 + 40 + 46 + righe.length * hR + 30;
  cartaImg(c, P, y, W - P * 2, h2);
  let yr = y + 44;
  scrivi(c, "Classifica finale", X0, yr + 30, { size: 32, peso: 800 });
  yr += 40 + 46;
  scrivi(c, "#", X0 + 44, yr - 12, { size: 22, peso: 700, colore: IMG.tenue, allinea: "right" });
  scrivi(c, "Club", X0 + 100, yr - 12, { size: 22, peso: 700, colore: IMG.tenue });
  scrivi(c, "Pt", W - P - 44, yr - 12, { size: 22, peso: 700, colore: IMG.tenue, allinea: "right" });
  for (const v of righe) {
    if (!v) { scrivi(c, "…", X0 + 100, yr + 38, { size: 30, peso: 700, colore: IMG.tenue }); yr += hR; continue; }
    const [pos, x] = v, tua = pos === u.posizione;
    if (tua) { tondo(c, X0 - 16, yr + 2, larga + 32, hR - 4, 14); c.fillStyle = IMG.chiaro; c.fill(); }
    if (pos >= ob[0] && pos <= ob[1]) { c.fillStyle = IMG.giallo; c.fillRect(X0 - 16, yr + 8, 6, hR - 16); }
    const colore = tua ? IMG.scuro : IMG.testo, peso = tua ? 800 : 600;
    scrivi(c, String(pos), X0 + 44, yr + 39, { size: 28, peso, colore, allinea: "right" });
    c.beginPath(); c.arc(X0 + 74, yr + hR / 2, 10, 0, Math.PI * 2);
    c.fillStyle = (x.colori || ["#555"])[0]; c.fill(); c.lineWidth = 2; c.strokeStyle = "rgba(15, 26, 20, .18)"; c.stroke();
    scrivi(c, x.nome, X0 + 100, yr + 39, { size: 28, peso, colore, max: larga - 100 - 90 });
    scrivi(c, String(x.pt), W - P - 44, yr + 39, { size: 28, peso: 800, colore, allinea: "right" });
    yr += hR;
  }
  y += h2 + 32;

  // premi: chi è del tuo club è in verde
  const p = r.premi || {}, capo = (r.marcatori || [])[0];
  const premi = [["Giocatore dell'anno", p.giocatore, (x) => `voto ${num(x.voto, 2)}`],
    ["Miglior giovane", p.giovane, (x) => `${x.eta} anni · voto ${num(x.voto, 2)}`],
    ["Rivelazione dell'anno", p.rivelazione, (x) => `voto ${num(x.voto, 2)} (atteso ${num(x.atteso, 2)})`],
    ["Miglior portiere", p.portiere, (x) => `voto ${num(x.voto, 2)}`],
    ["Miglior difensore", p.difensore, (x) => `voto ${num(x.voto, 2)}`],
    ["Capocannoniere", capo, (x) => `${x.gol} gol`],
    ["Miglior assistman", p.assistman, (x) => `${x.assist} assist`],
    ["Tecnico dell'anno", p.tecnico, (x) => `previsto ${x.previsto}°, chiude ${x.posizione}°`]].filter(([, x]) => x);
  const tuoi = (p.squadra || []).flat().filter((x) => x.club === u.club).map((x) => x.nome.split(" ").slice(-1)[0]);
  const riga11 = tuoi.length ? righeDi(c, `Nella squadra della stagione: ${tuoi.join(", ")}`, larga, 26) : [];
  if (premi.length) {
    const hP = 150, file = Math.ceil(premi.length / 2), cw = (larga - 48) / 2;   // due colonne
    const h3 = 44 + 40 + file * hP + (riga11.length ? 20 + riga11.length * 36 : 0) + 30;
    cartaImg(c, P, y, W - P * 2, h3);
    let yp = y + 44;
    scrivi(c, "Premi della stagione", X0, yp + 30, { size: 32, peso: 800 });
    yp += 52;
    c.fillStyle = IMG.bordo;
    c.fillRect(X0 + cw + 23, yp + 14, 2, file * hP - 28);
    for (let k = 1; k < file; k++) c.fillRect(X0, yp + k * hP, larga, 2);
    premi.forEach(([titolo, x, dato], i) => {
      const xc = X0 + (i % 2) * (cw + 48), yc = yp + Math.floor(i / 2) * hP, tuo = x.club === u.club;
      scrivi(c, titolo.toUpperCase(), xc, yc + 36, { size: 19, peso: 800, colore: tuo ? IMG.verde : IMG.tenue, max: cw });
      scrivi(c, x.nome, xc, yc + 74, { size: 30, peso: 800, colore: tuo ? IMG.scuro : IMG.testo, max: cw });
      scrivi(c, x.club, xc, yc + 106, { size: 22, peso: 600, colore: IMG.tenue, max: cw });
      scrivi(c, dato(x), xc, yc + 136, { size: 22, peso: 700, colore: tuo ? IMG.scuro : IMG.testo, max: cw });
    });
    yp += file * hP;
    if (riga11.length) {
      yp += 20;
      for (const testo of riga11) { scrivi(c, testo, X0, yp + 26, { size: 26, peso: 700, colore: IMG.scuro }); yp += 36; }
    }
    y += h3 + 32;
  }
  scrivi(c, "All-Time League · i calciatori di tutte le epoche in una sola lega", W / 2, y + 22, { size: 22, peso: 600, colore: IMG.tenue, allinea: "center", max: W - P * 2 });
  scrivi(c, indirizzoApp(), W / 2, y + 62, { size: 26, peso: 800, colore: IMG.verde, allinea: "center", max: W - P * 2 });
  const fine = document.createElement("canvas");
  fine.width = W; fine.height = Math.ceil(y + 100);
  fine.getContext("2d").drawImage(tela, 0, 0);
  return new Promise((ok) => fine.toBlob(ok, "image/png"));
}

// L'indirizzo da cui si apre l'app, senza https:// e senza la barra finale (albisiot.github.io/all-time-league)
const indirizzoApp = () => (location.host + location.pathname).replace(/\/(index\.html)?$/, "");

async function condividiStagione(s, dalFoglio) {
  const r = stagioneDa(s);
  if (!r) return avviso("Stagione non trovata: riapri la Storia");
  attesa("Preparo l'immagine…");
  let blob;
  try { blob = await immagineStagione(r); } catch (e) { blob = null; }
  fineAttesa();
  if (!blob) return avviso("Non riesco a preparare l'immagine");
  if (immagine.url) URL.revokeObjectURL(immagine.url);
  const nome = `all-time-league-${perNomeFile(r.utente.club)}-stagione-${r.stagione}.png`;
  immagine = { url: URL.createObjectURL(blob), file: new File([blob], nome, { type: "image/png" }) };
  let condivisibile = false;
  try { condivisibile = Boolean(navigator.canShare && navigator.canShare({ files: [immagine.file] })); } catch (e) { /* non supportato */ }
  apriFoglio(`<h2>Condividi la stagione ${r.stagione}</h2>
    <p class="tenue piccolo">${condivisibile ? "Tocca «Condividi» e scegli WhatsApp, Messaggi o «Salva immagine»." : "Scarica l'immagine e mandala dove vuoi."} Puoi anche tenere premuta l'immagine.</p>
    <div class="bottoni">${condivisibile ? `<button class="bottone" data-azione="invia-immagine">Condividi</button>`
      : `<a class="bottone" href="${immagine.url}" download="${esc(nome)}">Scarica l'immagine</a>`}
      ${dalFoglio ? `<button class="bottone secondario" data-azione="torna-stagione">Torna alla stagione</button>` : ""}</div>
    <img class="immagine-stagione" src="${immagine.url}" alt="Riepilogo della stagione ${r.stagione} di ${esc(r.utente.club)}: ${r.utente.posizione}° posto">`);
}

async function inviaImmagine() {
  if (!immagine.file) return;
  try {
    await navigator.share({ files: [immagine.file], title: "All-Time League" });
  } catch (e) {
    if (e && e.name !== "AbortError") avviso("Condivisione non riuscita: tieni premuta l'immagine per salvarla");
  }
}

async function eseguiAzione(nome, el) {
  const id = el.dataset.id;
  switch (nome) {
    case "nuova": return nuovaCarriera();
    case "carica": return caricaCarriera(Number(el.dataset.slot || 1));
    case "esporta": return esporta(el.dataset.slot ? Number(el.dataset.slot) : slotAttivo);
    case "importa": return importa(Number(el.dataset.slot || 1));
    case "elimina-carriera": return eliminaCarriera(Number(el.dataset.slot));
    case "menu": {
      let lista = salvataggi;
      try { lista = await chiama("info"); } catch (e) { if (nonSalvata) return avviso(e.message); }   // dal menu non ci si potrebbe tornare
      chiudiFoglio();
      return vistaIniziale(lista);
    }
    case "indietro": return indietro();
    case "riprova-salvataggio": return riprovaSalvataggio();
    case "filtro-pos": filtro.pos = el.dataset.pos; document.querySelectorAll('[data-azione="filtro-pos"]').forEach((b) => b.classList.toggle("attiva", b === el)); return caricaElenco();
    case "scegli-tecnico": return azione("scegli_tecnico", { id, anni: durata }, "Il tecnico firma…");
    case "durata": durata = Number(el.dataset.anni); return disegna();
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
      sezioneMercato = "trattative"; scheda = "mercato"; inCima(); return disegna();
    case "rinnova-anticipato": {
      const s = await azione("rinnova_anticipato", { id }, null);
      if (s) avviso(s.notizie_ultima || "Rinnovo firmato", true);
      return;
    }
    case "tratta-contratto": return mostraTrattativa(id);
    case "tratta-durata": return mostraTrattativa(id, true, null, null, Number(el.dataset.anni));
    case "tratta-proponi": return proponiContratto(id, Number(el.dataset.anni));
    case "scegli-confronto": return scegliConfronto(id);
    case "confronta": return mostraConfronto(el.dataset.a, el.dataset.b);
    case "cerca-offerte": return cercaOfferte(id ? [id] : scambio.dai);
    case "chiedi-prezzo": return chiediPrezzo(id);
    case "accetta-offerta": {
      const p = JSON.parse(el.dataset.proposta);
      const prima = scambio;
      scambio = { club: null, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };   // la pagina si ridisegna senza i giocatori ceduti
      if (await azione("accetta_offerta", { club: p.club, ...idProposta(p) }, "Si firma lo scambio…")) avviso("Scambio fatto: rose e scelte sono già aggiornate.", true);
      else scambio = prima;
      return;
    }
    case "modifica-offerta": {
      const p = JSON.parse(el.dataset.proposta);
      const crediti = (v) => (v.find((x) => x.crediti != null) || { crediti: 0 }).crediti, soli = (v) => v.filter((x) => x.crediti == null).map((x) => x.id);
      scambio = { club: p.club, dai: soli(p.dai), ricevi: soli(p.ricevi), crDai: crediti(p.dai), crRicevi: crediti(p.ricevi) };
      scheda = "mercato"; sezioneMercato = "trattative"; inCima();
      return disegna();
    }
    case "prometti": {
      const s = await azione("prometti", { id, tipo: el.dataset.tipo }, null, true);
      return s && mostraGiocatore(id, true);
    }
    case "indica": {
      if (el.classList.contains("attiva")) return;
      const cosa = el.dataset.cosa || null;
      const s = cosa === "minuti" ? await azione("chiedi_minuti", { id }, null, true) : await azione("indica", { id, cosa }, null, true);
      return s && mostraGiocatore(id, true);
    }
    case "prepara": return mostraPiano(el.dataset.clubN == null ? null : Number(el.dataset.clubN));
    case "cambia-piano": return cambiaPiano(Number(el.dataset.n), el.dataset.approccio, Boolean(el.dataset.marca));
    case "calci": return mostraCalci();
    case "scegli-finale": {
      const s = await azione("scegli_finale", { quando: el.dataset.quando, cosa: el.dataset.cosa || null }, null, true);
      return s && mostraCalci(true);
    }
    case "stipendi": return mostraStipendi(el.dataset.n == null ? null : Number(el.dataset.n));
    case "previsto": return mostraPrevisto();
    case "provini": return mostraProvini();
    case "provini-staff": return await azione("provini_staff", {}, "Gli osservatori scelgono…", true) && rifaiProvini();
    case "provino": {
      const elenco = el.closest("#provini");   // o la scheda del giovane
      const s = await azione("provino", { id }, "Il giovane si allena con voi…", true);
      if (!s) return;
      await rifaiProvini();
      return elenco ? undefined : mostraGiocatore(id, true);
    }
    case "rinuncia": if (!confirm("Rinunciare a questo giovane? Non firma e nel monte non resta niente. Diventa svincolato e tu non puoi prenderlo fino all'estate dopo.")) return; return azione("rinuncia", { id });
    case "vai-mercato": if (fogliAperti()) lasciaFogli(); scheda = "mercato"; sezioneMercato = el.dataset.sezione; inCima(); return disegna();
    case "nascondi-guidata": accendiGuidata(false); avviso("Nascosta: la riaccendi da «Come si gioca».", true); return disegna();
    case "mostra-guidata": accendiGuidata(true); chiudiFoglio(); scheda = "ufficio"; inCima(); return disegna();
    case "rispondi": return rispondiRichiesta(Number(el.dataset.n), el.dataset.risposta, !!el.closest("#foglio"));
    case "riprendi": return riprendi();
    case "vista-calendario": vistaCalendario = el.dataset.valore; return disegna();
    case "mese": meseCalendario = el.dataset.mese; return disegna();
    case "offerta-durata": document.querySelectorAll('[data-azione="offerta-durata"]').forEach((b) => b.classList.toggle("attiva", b === el)); $("#offerta").value = el.dataset.cifra; return;
    case "osserva": {
      const s = await azione("osserva", { id }, "Gli osservatori lavorano…", true);
      return s && mostraGiocatore(id, true);
    }
    case "mandato": return azione("mandato", {
      modulo: $("#m-modulo").value || null, dimensione: $("#m-dim").value || null,
      verso: Number($("#m-verso")?.value || 1), giovani: $("#m-giovani").checked,
    }, "Il tecnico valuta le richieste…");
    case "gioca-giornata": return giocaGiornata();
    case "diretta-veloce": return velocitaDiretta(el);
    case "diretta-fine": return fineDiretta();
    case "diretta-prossima": return diretta && diretta.resto.length ? avviaDiretta(diretta.resto) : null;
    case "segui": return seguiGiocatore(el);
    case "gioca-tutto": return giocaTutto();
    case "continua-meta": return azione("continua_meta");
    case "continua": return azione("continua", {}, "Comincia l'estate…");
    case "nuovo-club": return azione("nuovo_club", { club: Number(el.dataset.n) });
    case "fine-carriera": return azione("nuovo_club", { club: null });
    case "rinnova": return azione("rinnova", { id, tipo: el.dataset.tipo }, null);
    case "conferma-rinnovi": return azione("conferma_rinnovi", {}, "Il draft comincia…");
    case "taglia": if (!confirm(`${incedibile(id) ? `È incedibile ${perChi(incedibile(id))}. ` : ""}Tagliare il giocatore? Metà dello stipendio resta nel monte di questa stagione. Diventa svincolato e tu non puoi riprenderlo fino all'estate dopo.`)) return; return azione("taglia", { id });
    case "offri": return azione("offri", { id, stipendio: Number(el.dataset.cifra || $("#offerta").value), anni: Number(el.dataset.anni || ($('[data-azione="offerta-durata"].attiva') || { dataset: {} }).dataset.anni) || null }, null).then((s) => s && avviso("Offerta registrata", true));
    case "ritira": return azione("ritira_offerta", { id }, null);
    case "scambio-club": scambio = { club: Number(el.dataset.n), dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
      if (["scambi", "meta_stagione"].includes(stato.fase)) scheda = "ufficio"; else { scheda = "mercato"; sezioneMercato = "trattative"; }
      inCima(); return disegna();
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
      if (r.controproposta) inCima();
      return avviso(r.accettato ? "Scambio fatto: rose e scelte sono già aggiornate."
        : `Rifiutato: ${r.motivo}${r.controproposta ? " Il club ti fa una controproposta." : ""}`, r.accettato);
    }
    case "accetta-contro": scambio = { ...scambio, dai: [], ricevi: [], crDai: 0, crRicevi: 0 };
      return azione("accetta_controproposta", { club: Number(el.dataset.n) }, null).then((s) => s && avviso("Scambio fatto: rose e scelte sono già aggiornate.", true));
    case "rifiuta-contro": return azione("rifiuta_controproposta", { club: Number(el.dataset.n) }, null);
    case "accetta-proposta": return rispondiProposta(true, Number(el.dataset.indice), !!el.closest("#foglio"));
    case "rifiuta-proposta": return rispondiProposta(false, Number(el.dataset.indice), !!el.closest("#foglio"));
    case "chiudi-scambi": return azione("chiudi_scambi", {}, "Si apre il mercato degli svincolati…");
    case "giornata-mercato": return azione("giornata_mercato", {}, "Gli svincolati scelgono…").then((s) => { inCima(); return s; });
    case "striscia": nascondiStriscia(); if (fogliAperti()) lasciaFogli(); scheda = "lega"; sezioneLega = "mesi"; inCima(); return disegna();
    case "chiudi-striscia": return nascondiStriscia();
    case "dai-fascia": {
      const s = await azione("dai_fascia", { id }, null, true);
      return s && fogliAperti() && mostraGiocatore(id, true);
    }
    case "chiudi-mercato": return azione("chiudi_mercato", {}, "Gli svincolati scelgono…");
    case "firma-minimo": return azione("firma_minimo", { id }, null);
    case "completa-minimi": return azione("completa_minimi");
    case "inizia-stagione": return azione("inizia_stagione", {}, "I club completano le rose…");
    case "vai-lega": scheda = "lega"; sezioneLega = el.dataset.sezione || sezioneLega; inCima(); return disegna();
    case "mia-rosa": rosaClub = null; return disegna();
    case "mostra-altri": return mostraAltri(el);
    case "sezione-lega": sezioneLega = el.dataset.sezione; return disegna();
    case "sezione-sempre": sezioneSempre = el.dataset.valore; return disegna();
    case "sempre-categoria": sempreGiocatori.cat = el.dataset.valore; return disegna();
    case "sempre-chi": sempreGiocatori.chi = el.dataset.valore; return disegna();
    case "sempre-tuoi": sezioneSempre = "giocatori"; sempreGiocatori = { cat: "gol", chi: "mio" }; inCima(); return disegna();
    case "storia": vistaStoria = true; return disegna();
    case "rivedi-stagione": { const r = storiaVista[Number(el.dataset.i)]; return r && apriFoglio(riepilogo(r)); }
    case "notizie": vistaStoria = false; return disegna();
    case "guida": return apriFoglio(htmlGuida());
    case "condividi-stagione": return condividiStagione(Number(el.dataset.stagione), Boolean(el.closest("#foglio")));
    case "torna-stagione": return indietro();   // il riepilogo è il foglio sotto
    case "invia-immagine": return inviaImmagine();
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
  $("#ricarica").addEventListener("click", () => {
    if (!lasciaNonSalvata()) return;
    nonSalvata = null;   // già chiesto: non lo richiede il browser
    location.reload();
  });
}

(async () => {
  const lento = setTimeout(() => notaAvvio("La prima volta può volerci un minuto."), 10000);
  const lista = await pronto;
  clearTimeout(lento);
  fineAttesa();
  vistaIniziale(lista);
  chiudiAvvio();
})();
