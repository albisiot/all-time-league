"""Carriere con giocatori e tecnici inventati: nomi, nazionalità, aree, capacità e tendenze generati dal gioco.

Ogni giocatore inventato nasce da un giocatore vero del catalogo (il modello) e da un secondo giocatore vero della
stessa posizione: prende fascia, posizione e posizioni secondarie del modello e un livello vicino al suo; il profilo
delle aree, la parte personale delle capacità (quella oltre la formula di deriva_capacita) e le tendenze sono un
miscuglio dei due, con un po' di rumore. Così fasce, ruoli e livelli si distribuiscono come nel database vero, ma i
giocatori sono nuovi, di oggi (l'altezza conta rispetto ai calciatori di oggi, niente anno di nascita). Lo stesso per
i tecnici: competenze vicine a un tecnico vero, filosofia mescolata con un tecnico che gioca con un modulo di oggi.

genera() produce una forma compatta che si salva con la carriera, così la carriera non cambia se cambia il database;
espandi() la trasforma in un pacchetto come quello di crea_pwa.py (catalogo, tecnici, dati del motore, informazioni).
"""
import math
import random
from collections import defaultdict

import motore_partita as mp
import nomi as nomi_
import simula_draft as sd

VERSIONE = 1
POSIZIONI = ("POR", "DC", "TER", "MED", "CC", "TRQ", "ALA", "ATT")
AREE = ("PIE", "CON", "PAS", "TIR", "DIF", "ATL", "TEN", "LET", "MEN", "PAR", "PIA")
AREE_POR = ("PIE", "CON", "PAS", "ATL", "TEN", "LET", "MEN", "PAR")
CAP_POR = tuple(f"POR{i:03d}" for i in range(1, 11))   # capacità dei portieri, che contano anche nel complessivo
TAT = tuple(f"TAT{i:03d}" for i in range(1, 13))
TAT_POR = ("POR013", "POR015")
FASCE = "SABCD"
PIEDI = "DSA"
ALTEZZA_MAX_EFFETTO = 8   # come in deriva_capacita
ALTEZZA_OGGI = 182        # altezza media dei calciatori di oggi (deriva_capacita.altezza_media_epoca(2000))
MODULI_DI_OGGI = tuple(m for m in mp.MODULI_MOTORE if m not in ("WM", "MM", "Metodo"))
LIVELLO_SD = 1.5          # punti: livello del giocatore inventato intorno a quello del modello
RUMORE_AREE = 2.5         # punti di rumore su ogni area
RUMORE_TENDENZE = 3.0
SCELTI_PER_SECONDO = 8    # candidati tra cui si sceglie il secondo giocatore, il più vicino per livello


def _limita(v, basso=1, alto=99):
    return basso if v < basso else alto if v > alto else v


def _altezza_media_epoca(anno):
    return 182 - 0.06 * max(0, 2000 - anno)


def _pesi_per_posizione(pesi):
    """{posizione: [(chiave, peso normalizzato)]}: il complessivo di una posizione è la somma dei valori per i pesi."""
    return {pos: [(k, v / sum(w.values())) for k, v in w.items()] for pos, w in pesi.items()}


def _media(pesi, valori, pos):
    return sum(valori[k] * w for k, w in pesi[pos])


def _chiavi(pos):
    """Valori che compongono il complessivo: le aree, e per i portieri anche le loro capacità."""
    return AREE_POR + CAP_POR if pos == "POR" else AREE


class _Posizione:
    """Per una posizione: i valori del complessivo con i loro pesi e le formule delle capacità, tutto per indice
    (liste invece di dizionari: nel browser la generazione è parecchio più lenta)."""

    def __init__(self, pos, pesi, formule):
        self.chiavi = _chiavi(pos)
        w = pesi[pos]
        totale = sum(w.values())
        self.pesi = [w.get(k, 0.0) / totale for k in self.chiavi]
        self.portiere = pos == "POR"
        self.aree = AREE_POR if self.portiere else AREE
        self.tat = TAT_POR if self.portiere else TAT
        indice = {a: i for i, a in enumerate(AREE)}
        self.formule = [(f["p1"], indice[f["a1"]], indice[f["a2"] or f["a1"]], f["scarti"].get(pos, 0), f["altezza"])
                        for f in formule]

    def livello(self, valori):
        return sum(w * v for w, v in zip(self.pesi, valori))

    def aree_complete(self, valori):
        """Le 11 aree in ordine; ai portieri le aree di movimento mancanti valgono poco, come in deriva_capacita."""
        if not self.portiere:
            return valori
        aree = dict(zip(self.aree, valori))
        base = sum(aree.values()) / len(aree) - 25
        return [aree.get(a, base) for a in AREE]

    def formula(self, aree, effetto_h):
        """Capacità secondo la formula di deriva_capacita, senza la parte personale."""
        m = ALTEZZA_MAX_EFFETTO
        esito = []
        for p1, a1, a2, scarto, altezza in self.formule:
            h = altezza * effetto_h
            esito.append(p1 * aree[a1] + (1 - p1) * aree[a2] + scarto + (m if h > m else -m if h < -m else h))
        return esito


class _Modelli:
    """Profili dei giocatori veri come scarti dalla media della loro posizione: mescolare due giocatori così non
    esagera i tratti tipici del ruolo. Profilo: (posizione, aree, parte personale delle capacità, tendenze,
    altezza rispetto alla media dell'epoca, piede)."""

    def __init__(self, storici):
        self.formule = storici["modello"]["formule"]
        self.pos = {p: _Posizione(p, storici["modello"]["pesi"], self.formule) for p in POSIZIONI}
        info, schede = storici["info"], storici["dati"].schede
        grezzi = {g["id"]: self._grezzo(g["posizione"], info[g["id"]], schede[g["id"]]) for g in storici["catalogo"]}
        self.medie = {}
        for p in POSIZIONI:
            gruppo = [x for x in grezzi.values() if x[0] == p]
            n = len(gruppo)
            self.medie[p] = tuple([sum(col) / n for col in zip(*(x[k] for x in gruppo))] for k in (1, 2, 3)) + (
                sum(x[4] for x in gruppo) / n,)
        self.profili = {}
        for gid, (p, aree, residui, tat, h, piede) in grezzi.items():
            m = self.medie[p]
            self.profili[gid] = (p, [v - x for v, x in zip(aree, m[0])], [v - x for v, x in zip(residui, m[1])],
                                 [v - x for v, x in zip(tat, m[2])], h - m[3], piede)

    def _grezzo(self, pos, i, s):
        P = self.pos[pos]
        aree = i["aree"]
        media_aree = sum(aree.values()) / len(aree) if aree else 50.0
        valori = [aree.get(k, media_aree) if k in aree or k in P.aree else s.cap.get(k, media_aree) for k in P.chiavi]
        livello = P.livello(valori)
        effetto_h = float(i["alt"]) - _altezza_media_epoca(i.get("anno") or 2000) if i.get("alt") else 0.0
        formula = P.formula(P.aree_complete(valori), effetto_h)
        residui = [s.cap.get(f["id"], 50.0) - v for f, v in zip(self.formule, formula)]
        tat = [s.tat.get(k, 50.0) for k in P.tat]
        return pos, [v - livello for v in valori], residui, tat, effetto_h, i.get("piede") or "D"


def _giocatore(modello, secondo, livello, w, M, rnd):
    """Valori di un giocatore inventato: aree (con le capacità dei portieri), capacità, tendenze; altezza e piede."""
    pos = modello["posizione"]
    P, m = M.pos[pos], M.medie[pos]
    a, b = M.profili[modello["id"]], M.profili[secondo["id"]]
    norma = math.hypot(w, 1 - w)
    wa, wb = w / norma, (1 - w) / norma
    g = rnd.gauss
    valori = [livello + mk + wa * x + wb * y + g(0, RUMORE_AREE) for mk, x, y in zip(m[0], a[1], b[1])]
    spostamento = livello - P.livello(valori)   # il complessivo torna al livello voluto
    valori = [_limita(round(v + spostamento)) for v in valori]
    h = m[3] + wa * a[4] + wb * b[4] + g(0, 1.5)
    altezza = round(_limita(ALTEZZA_OGGI + h, 160, 205))
    formula = P.formula(P.aree_complete(valori), altezza - ALTEZZA_OGGI)
    cal = [_limita(round(v + mk + wa * x + wb * y)) for v, mk, x, y in zip(formula, m[1], a[2], b[2])]
    tat = [_limita(round(mk + wa * x + wb * y + g(0, RUMORE_TENDENZE))) for mk, x, y in zip(m[2], a[3], b[3])]
    piede = a[5] if rnd.random() < w else b[5]
    return valori + cal + tat, altezza, piede


# ------------------------------------------------------------------ tecnici

STILI = {   # filosofia: (alta, bassa)
    "pressing": ("pressing alto", "attesa nella propria metà campo"),
    "linea": ("difesa alta", "difesa bassa"),
    "costruzione": ("costruzione dal basso", "lanci lunghi dalla difesa"),
    "verticalita": ("gioco verticale", "possesso paziente"),
    "ampiezza": ("gioco largo sulle fasce", "gioco stretto per vie centrali"),
    "ritmo": ("ritmo alto", "ritmo compassato"),
    "liberta": ("libertà di inventare davanti", "movimenti codificati"),
    "compattezza": ("reparti stretti", "squadra lunga"),
    "dopo_perdita": ("riaggressione immediata", "ripiegamento a palla persa"),
    "dopo_recupero": ("ripartenze rapide", "possesso consolidato dopo il recupero"),
}
MARCATURE = ("Zona", "Mista", "Uomo")


def descrivi_stile(fil, modulo):
    """Frase sullo stile dai tratti più marcati della filosofia (come la colonna Stile di Allenatori.xlsx)."""
    tratti = sorted(((abs(fil[k] - 50), testi[0] if fil[k] >= 50 else testi[1]) for k, testi in STILI.items()
                     if abs(fil[k] - 50) >= 15), reverse=True)[:3]
    parti = [t for _, t in tratti]
    if fil.get("marcatura") == "Uomo":
        parti.append("marcature a uomo")
    elif fil.get("marcatura") == "Mista":
        parti.append("marcatura mista")
    if not parti:
        return f"{modulo} equilibrato, senza eccessi"
    elenco = parti[0] if len(parti) == 1 else ", ".join(parti[:-1]) + " e " + parti[-1]
    return f"{modulo}: {elenco}"


def _tecnico(a, b, w, rnd):
    """Un tecnico inventato: competenze vicine al tecnico vero a, filosofia mescolata con b (modulo di oggi)."""
    norma = math.hypot(w, 1 - w)
    comp = tuple(_limita(round(a.comp[k] + rnd.gauss(0, 4)), 20, 98) for k in mp.COMPETENZE)
    numeri = [k for k in mp.FILOSOFIA if k != "marcatura"]
    fil = tuple(_limita(round(50 + (w * (a.fil[k] - 50) + (1 - w) * (b.fil[k] - 50)) / norma + rnd.gauss(0, 5)), 5, 95)
                for k in numeri)
    marcatura = b.fil.get("marcatura") or "Zona"
    di_oggi = a.modulo in MODULI_DI_OGGI
    modulo = a.modulo if di_oggi else b.modulo
    compiti = tuple(a.compiti if di_oggi else b.compiti)
    giovani = _limita(round(w * a.giovani + (1 - w) * b.giovani + rnd.gauss(0, 8)), 10, 90)
    rotazione = _limita(round(w * a.rotazione + (1 - w) * b.rotazione + rnd.gauss(0, 8)), 10, 90)
    return comp, fil, marcatura, modulo, compiti, giovani, rotazione


# ------------------------------------------------------------------ generazione e forma compatta

def genera(seme, storici, avanzamento=None):
    """Giocatori e tecnici inventati per una carriera, in forma compatta (si salva con la carriera).
    storici: il pacchetto con i dati veri e il modello (pesi del complessivo e formule delle capacità).
    avanzamento: funzione(frazione) per mostrare a che punto si è."""
    rnd = random.Random(f"inventati:{seme}")
    M = _Modelli(storici)
    catalogo = list(storici["catalogo"])
    rnd.shuffle(catalogo)   # l'ordine dei modelli (per epoca nel catalogo) non si vede negli identificativi
    per_posizione, per_profilo = defaultdict(list), defaultdict(list)
    for g in storici["catalogo"]:
        per_posizione[g["posizione"]].append(g)
        per_profilo[(g["posizione"], g["secondarie"])].append(g)
    intervallo = {}   # livello minimo e massimo di ogni fascia nel database vero: niente fuoriclasse oltre i veri
    for g in storici["catalogo"]:
        basso, alto = intervallo.get(g["fascia_finale"], (g["picco"], g["picco"]))
        intervallo[g["fascia_finale"]] = (min(basso, g["picco"]), max(alto, g["picco"]))
    vietati = ({nomi_.normalizza(g["nome"]) for g in storici["catalogo"]}
               | {nomi_.normalizza(t["nome"]) for t in storici["tecnici"]})
    usati, nazioni = set(), list(nomi_.NAZIONI)
    indice_nazione = {n: i for i, n in enumerate(nazioni)}
    nomi, naz, pos, sec, fascia, piede, alt = [], bytearray(), bytearray(), bytearray(), bytearray(), bytearray(), bytearray()
    valori = bytearray()
    for n, modello in enumerate(catalogo):
        p = modello["posizione"]
        simili = per_profilo[(p, modello["secondarie"])]
        candidati = simili if len(simili) >= 5 else per_posizione[p]
        scelti = [rnd.choice(candidati) for _ in range(SCELTI_PER_SECONDO)]
        secondo = min((g for g in scelti if g["id"] != modello["id"]), default=scelti[0],
                      key=lambda g: abs(g["picco"] - modello["picco"]))
        w = rnd.uniform(0.35, 0.65)
        livello = _limita(modello["picco"] + rnd.gauss(0, LIVELLO_SD), *intervallo[modello["fascia_finale"]])
        v, h, pd = _giocatore(modello, secondo, livello, w, M, rnd)
        nome, nazione = nomi_.genera(rnd, vietati=vietati, usati=usati)
        nomi.append(nome)
        naz.append(indice_nazione[nazione])
        pos.append(POSIZIONI.index(p))
        sec.append(sum(1 << POSIZIONI.index(x) for x in modello["secondarie"] if x in POSIZIONI))
        fascia.append(FASCE.index(modello["fascia_finale"]))
        piede.append(PIEDI.index(pd) if pd in PIEDI else 0)
        alt.append(h - 100)
        valori += bytes(v)
        if avanzamento and n % 500 == 0:
            avanzamento(n / (len(catalogo) + 1))
    allenatori = storici["dati"].allenatori
    di_oggi = [a for a in allenatori.values() if a.modulo in MODULI_DI_OGGI]
    tecnici = []
    for t in storici["tecnici"]:
        a = allenatori[t["id"]]
        b = rnd.choice(di_oggi)
        comp, fil, marcatura, modulo, compiti, giovani, rotazione = _tecnico(a, b, rnd.uniform(0.35, 0.65), rnd)
        nome, nazione = nomi_.genera(rnd, vietati=vietati, usati=usati)
        tecnici.append((nome, indice_nazione[nazione], comp, fil, MARCATURE.index(marcatura), modulo, compiti,
                        giovani, rotazione))
    if avanzamento:
        avanzamento(1.0)
    return {"versione": VERSIONE, "seme": seme, "nazioni": nazioni, "cal": [f["id"] for f in M.formule],
            "giocatori": {"nomi": nomi, "naz": bytes(naz), "pos": bytes(pos), "sec": bytes(sec), "fascia": bytes(fascia),
                          "piede": bytes(piede), "alt": bytes(alt), "valori": bytes(valori)},
            "tecnici": tecnici}


def espandi(compatto, storici):
    """Pacchetto di gioco dalla forma compatta: stesse chiavi di quello di crea_pwa.py."""
    pesi = _pesi_per_posizione(storici["modello"]["pesi"])
    nazioni, cal = compatto["nazioni"], compatto["cal"]
    G = compatto["giocatori"]
    valori = G["valori"]
    catalogo, schede, info = [], {}, {}
    k = 0
    for n, nome in enumerate(G["nomi"]):
        gid = f"X-{n + 1:05d}"
        pos = POSIZIONI[G["pos"][n]]
        chiavi = _chiavi(pos)
        tat_chiavi = TAT_POR if pos == "POR" else TAT
        lunghezza = len(chiavi) + len(cal) + len(tat_chiavi)
        riga = valori[k:k + lunghezza]
        k += lunghezza
        base = {c: float(v) for c, v in zip(chiavi, riga)}
        cap = {c: float(v) for c, v in zip(cal, riga[len(chiavi):])}
        tat = {c: float(v) for c, v in zip(tat_chiavi, riga[len(chiavi) + len(cal):])}
        picco = _media(pesi, base, pos)
        if pos == "POR":
            secondarie, scarti = (), {"POR": 0.0}
            cap.update({c: base[c] for c in CAP_POR})
            cap.update(tat)   # come in motore_partita.carica_schede: POR013 e POR015 anche tra le capacità
        else:
            bit = G["sec"][n]
            secondarie = tuple(sorted(p for i, p in enumerate(POSIZIONI) if bit >> i & 1 and p != pos))
            scarti = {p: _media(pesi, base, p) - picco - (0 if p == pos else sd.PENALITA_SECONDARIA if p in secondarie
                                                          else sd.PENALITA_FUORI_RUOLO) for p in sd.POSIZIONI_CAMPO}
        fascia = FASCE[G["fascia"][n]]
        catalogo.append({"id": gid, "nome": nome, "ruolo_sim": sd.MACRO_RUOLO[pos], "fascia_finale": fascia,
                         "picco": picco, "posizione": pos, "scarti": scarti, "secondarie": secondarie})
        schede[gid] = mp.Scheda(gid, nome, pos, secondarie, picco, scarti, cap, tat, 0)
        info[gid] = {"naz": nazioni[G["naz"][n]], "anno": None, "piede": PIEDI[G["piede"][n]], "alt": G["alt"][n] + 100,
                     "aree": {c: base[c] for c in (AREE_POR if pos == "POR" else AREE)}}
    tecnici, allenatori, info_tecnici = [], {}, {}
    numeri = [c for c in mp.FILOSOFIA if c != "marcatura"]
    for n, (nome, nz, comp, fil, marcatura, modulo, compiti, giovani, rotazione) in enumerate(compatto["tecnici"]):
        tid = f"XT-{n + 1:03d}"
        filosofia = dict(zip(numeri, fil))
        filosofia["marcatura"] = MARCATURE[marcatura]
        a = mp.Allenatore(tid, nome, filosofia, dict(zip(mp.COMPETENZE, comp)), modulo, tuple(compiti),
                          float(giovani), rotazione=float(rotazione))
        allenatori[tid] = a
        tecnici.append({"id": tid, "nome": nome, "indice": a.indice, "id_calciatore": None})
        info_tecnici[tid] = {"naz": nazioni[nz], "nato": None, "periodo": "", "stile": descrivi_stile(filosofia, modulo)}
    for t in tecnici:   # fascia per posto in classifica, come simula_draft.carica_tecnici
        posto = 1 + sum(1 for x in tecnici if x["indice"] > t["indice"])
        t["fascia"] = next((f for limite, f in sd.QUOTE_FASCE_TECNICI if posto <= limite), "C")
    d = storici["dati"]
    return {"catalogo": catalogo, "tecnici": tecnici, "dati": mp.Dati(schede, d.medie_tendenze, d.compiti, allenatori),
            "info": info, "info_tecnici": info_tecnici, "compiti": storici.get("compiti", {}),
            "capacita": storici.get("capacita", {}), "modello": storici["modello"]}
