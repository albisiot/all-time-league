"""Il gioco: una lega all-time in cui l'utente è il direttore sportivo di un club (DEC19, LEG31-LEG37).

Usa gli stessi moduli del simulatore (simula_draft, motore_partita, mercato, direttore, conoscenza): i club del
computer decidono come in carriera(); il club dell'utente si ferma e aspetta le sue scelte. Le fasi seguono
carriera() e LEG17:

  tecnico_iniziale -> staff_iniziale -> draft_iniziale -> pre_stagione (mandato) -> stagione (giornate) -> meta_stagione
  (tecnico e finestra di scambi, LEG93) -> stagione -> fine_stagione -> tecnico -> rinnovi -> draft -> scambi
  -> svincolati -> completamento -> pre_stagione ...

Se la proprietà esonera l'utente (LEG35): fase esonerato, con i club che offrono il posto, oppure fine_carriera.
L'utente vede solo dati pubblici e stime secondo la conoscenza del suo club (LEG38-LEG40), mai il valore reale.
api() è il punto d'ingresso della PWA (cartella pwa, Pyodide): comandi e viste in JSON.
Ricorda: se cambia la sequenza di carriera() in simula_draft.py, va riportata anche qui.
"""
import copy
import io
import json
import math
import os
import re
import pickle
import random
import statistics
import sys
import zlib
from collections import Counter, OrderedDict, defaultdict, deque

import albo
import calendario as date_
import conoscenza as cn
import consigli
import direttore as dr
import graduatorie
import intesa as intesa_
import inventati
import maglie
import mercato
import motore_partita as mp
import presidente as pres
import rivali
import scambi
import spogliatoio as sp
import staff
import allenamento
import cassa as cassa_
import nomi as nomi_
import simula_draft as sd
import tattica

VERSIONE_SALVATAGGIO = 1
MASSIMO_SALVATAGGIO = 128 * 2**20   # byte di una carriera non compressa: oltre, il file non si apre
SOGLIA_CAPACITA = 60   # conoscenza da cui si vedono le singole capacità, non solo le aree (LEG39, da tarare)
SOGLIA_TENDENZE = 40   # conoscenza da cui si vedono le tendenze a parole (LEG39, da tarare)
ADATTAMENTO_VISIBILE = 3   # LEG104: punti di spostamento di una tendenza da cui la scheda lo mostra
ADATTAMENTO_NOTIZIA = 5    # punti di spostamento in una stagione per la notizia di fine stagione
ROSA_MASSIMA = 30      # limite pratico della rosa dell'utente, come per i club del computer
ELENCO = 80            # righe massime nelle liste di candidati e svincolati

NOMI_POSIZIONI = {"POR": "Portiere", "DC": "Difensore centrale", "TER": "Terzino", "MED": "Mediano",
                  "CC": "Centrocampista", "TRQ": "Trequartista", "ALA": "Ala", "ATT": "Attaccante"}
AREE = {"PIE": "Piede debole", "CON": "Controllo", "PAS": "Passaggio", "TIR": "Tiro", "DIF": "Difesa",
        "ATL": "Atletismo", "TEN": "Tenuta", "LET": "Lettura", "MEN": "Mentalità", "PAR": "Partecipazione",
        "PIA": "Piazzati"}
DIMENSIONI = {
    "DIM01": ("Rischio nel passaggio", "conservativo", "ambizioso"),
    "DIM02": ("Direzione del gioco", "consolidare", "verticalizzare"),
    "DIM03": ("Gestione del pallone", "giocare rapido", "trattenere"),
    "DIM04": ("Ricerca della palla", "venire incontro", "attaccare la profondità"),
    "DIM05": ("Posizione offensiva", "restare largo", "occupare spazi interni"),
    "DIM06": ("Libertà di movimento", "mantenere la posizione", "muoversi liberamente"),
    "DIM07": ("Uno contro uno", "scaricare", "tentare il dribbling"),
    "DIM08": ("Inserimenti", "restare a sostegno", "attaccare l'area"),
    "DIM09": ("Difesa individuale", "contenere", "cercare l'anticipo"),
    "DIM10": ("Pressione", "proteggere lo spazio", "aggredire il portatore"),
}
TENDENZE_PORTIERI = {"POR013": ("Uscite", "resta tra i pali", "esce spesso"),
                     "POR015": ("Rinvio", "rinvio lungo", "costruzione corta")}
FILOSOFIA = {"ritmo": ("Ritmo", "paziente", "azioni rapide"),
             "verticalita": ("Verticalità", "consolidare", "profondità rapida"),
             "ampiezza": ("Ampiezza", "stretta", "larga"),
             "liberta": ("Libertà", "compiti rigidi", "libertà creativa"),
             "costruzione": ("Costruzione", "rinvio lungo", "uscita organizzata"),
             "linea": ("Linea difensiva", "bassa", "alta"),
             "pressing": ("Pressing", "attesa", "pressione continua"),
             "compattezza": ("Compattezza", "reparti distanti", "squadra cortissima"),
             "dopo_perdita": ("Dopo la perdita", "ripiego", "contropressing"),
             "dopo_recupero": ("Dopo il recupero", "controllo del possesso", "contropiede")}
COMPETENZE = {"ins_tecnico": "Insegnamento tecnico", "ins_tattico": "Insegnamento tattico",
              "prep_fisica": "Preparazione fisica", "sviluppo": "Sviluppo dei giovani", "analisi": "Analisi",
              "piano": "Piano partita", "lettura": "Lettura della partita", "sostituzioni": "Sostituzioni",
              "motivazione": "Motivazione", "comunicazione": "Comunicazione", "flessibilita": "Flessibilità tattica"}
# Club inventati (LEG36): nessun club reale da riprodurre
CLUB = [("Atletico Valmora", "#b91c1c", "#f8fafc"), ("Sporting Castelbruno", "#15803d", "#f8fafc"),
        ("Unione Rivalta", "#1d4ed8", "#facc15"), ("Real Montescuro", "#6d28d9", "#f8fafc"),
        ("Dinamo Ferrania", "#0f172a", "#f97316"), ("Olimpia Sabbiadoro", "#eab308", "#1e3a8a"),
        ("Racing Portalba", "#0284c7", "#f8fafc"), ("Victoria Sermonte", "#7f1d1d", "#fde68a"),
        ("Pro Calvenzo", "#166534", "#fef08a"), ("Audace Torrebianca", "#f8fafc", "#111827"),
        ("Libertas Brenvalle", "#9a3412", "#f8fafc"), ("Fortitudo Acquarossa", "#be123c", "#1e293b"),
        ("Virtus Lagomaro", "#0369a1", "#e0f2fe"), ("Aurora Pietrafitta", "#f59e0b", "#111827"),
        ("Ardita Valdorso", "#047857", "#111827"), ("Fulgor Montecorvo", "#4338ca", "#f8fafc"),
        ("Esperia Rocca Alta", "#0e7490", "#fef3c7"), ("Concordia Selvanera", "#14532d", "#f8fafc"),
        ("Vigor Campobasso Alto", "#991b1b", "#e5e7eb"), ("Robur Castelfonte", "#1e3a8a", "#f8fafc"),
        ("Spes Marinella", "#2563eb", "#f8fafc"), ("Tenax Borgoserra", "#78350f", "#fde68a"),
        ("Invicta Ponterosso", "#dc2626", "#111827"), ("Gloria Valtorre", "#a16207", "#f8fafc"),
        ("Polisportiva Lucemonte", "#7c3aed", "#fde047"), ("Accademia Nevelate", "#334155", "#38bdf8"),
        ("Folgore Sant'Erasmo", "#c2410c", "#f8fafc"), ("Atletica Pradolungo", "#065f46", "#fcd34d"),
        ("Rapid Castellaro", "#0f766e", "#f8fafc"), ("Edera Valfonda", "#15803d", "#a7f3d0")]

# Premi di fine stagione (LEG131)
PREMI_MINUTI = 0.5        # quota dei minuti di campionato da giocare per entrare nei premi (come i titolari)
PREMI_ETA_GIOVANE = 21    # miglior giovane: fino a 21 anni
# squadra della stagione, 4-3-3: posto, posizioni che lo occupano, quanti
SQUADRA_STAGIONE = (("POR", ("POR",), 1), ("TER", ("TER",), 2), ("DC", ("DC",), 2), ("MED", ("MED",), 1),
                    ("CC", ("CC", "TRQ"), 2), ("ALA", ("ALA",), 2), ("ATT", ("ATT",), 1))
NOMI_PREMI = (("giocatore", "Giocatore dell'anno"), ("giovane", "Miglior giovane"), ("rivelazione", "Rivelazione dell'anno"),
              ("portiere", "Miglior portiere"), ("difensore", "Miglior difensore"), ("assistman", "Miglior assistman"))


# Traguardi della carriera (LEG136): codice, nome, come si ottiene. Si controllano a fine stagione sul record della Storia.
TRAGUARDI = (
    ("campione", "Campione", "Vinci il titolo."),
    ("primo", "Re della classifica", "Chiudi il campionato al primo posto."),
    ("coppa", "Coppa in bacheca", "Vinci la coppa."),
    ("doppietta", "Doppietta", "Vinci titolo e coppa nella stessa stagione."),
    ("impresa", "Impresa", "Vinci il titolo con un club previsto nella metà bassa della classifica."),
    ("rimonta", "Rimonta ai playoff", "Vinci i playoff partendo dal 4° posto o più in basso."),
    ("oltre", "Oltre le attese", "Chiudi almeno 5 posti sopra il posto previsto."),
    ("imbattibile", "Quasi imbattibile", "Chiudi il campionato con al massimo 2 sconfitte."),
    ("fiducia", "Fiducia totale", "Porta la fiducia della proprietà a 90 o più."),
    ("pallone", "Il migliore è tuo", "Un tuo giocatore è il giocatore dell'anno."),
    ("bomber", "Bomber di casa", "Il capocannoniere della lega gioca per te."),
    ("vivaio", "Talento di casa", "Un tuo giocatore è il miglior giovane."),
    ("panchina", "Panchina d'oro", "Il tuo tecnico è il tecnico dell'anno."),
    ("ideale", "Mezza squadra ideale", "Almeno 4 tuoi giocatori nella squadra della stagione."),
    ("bandiera", "Bandiera", "5 stagioni di fila con lo stesso club."),
    ("veterano", "Veterano", "10 stagioni da direttore sportivo."),
)
NOMI_TRAGUARDI = {k: nome for k, nome, _ in TRAGUARDI}
MASSIMO_DA_SEGUIRE = 40   # LEG135: giocatori nella lista da seguire


def _traguardi_di(storia, i):
    """LEG136: i traguardi ottenuti nella stagione storia[i], dal solo record (vale anche per le stagioni già giocate)."""
    r = storia[i]
    u = r.get("utente") or {}
    club, premi, righe = u.get("club"), r.get("premi") or {}, r.get("classifica") or []
    mio = lambda x: bool(x) and x.get("club") == club
    fatti = set()
    campione, coppa = r.get("campione") == club, u.get("coppa") == "vinta"
    previsto = _posto_previsto(u["obiettivo"], len(righe)) if u.get("obiettivo") and righe else None
    posizione = u.get("posizione")
    riga = next((x for x in righe if x.get("nome") == club), None)
    for codice, vero in (
            ("campione", campione),
            ("primo", bool(righe) and righe[0].get("nome") == club),
            ("coppa", coppa),
            ("doppietta", campione and coppa),
            ("impresa", campione and previsto is not None and previsto > len(righe) / 2),
            ("rimonta", campione and bool(r.get("playoff")) and (posizione or 0) >= 4),
            ("oltre", previsto is not None and posizione is not None and posizione <= previsto - 5),
            ("imbattibile", riga is not None and riga.get("g", 0) >= 2 * (len(righe) - 1) - 2 and riga.get("p", 99) <= 2),
            ("fiducia", (u.get("fiducia_dopo") or 0) >= 90),
            ("pallone", mio(premi.get("giocatore"))),
            ("bomber", bool(r.get("marcatori")) and r["marcatori"][0].get("club") == club),
            ("vivaio", mio(premi.get("giovane"))),
            ("panchina", mio(premi.get("tecnico"))),
            ("ideale", sum(mio(x) for linea in premi.get("squadra", []) for x in linea) >= 4),
            ("bandiera", i >= 4 and all((storia[j].get("utente") or {}).get("club") == club for j in range(i - 4, i + 1))),
            ("veterano", i >= 9)):
        if vero:
            fatti.add(codice)
    return [k for k, _, _ in TRAGUARDI if k in fatti]


def _posto_previsto(obiettivo, n):
    """Il posto previsto a inizio stagione: il centro dell'obiettivo (posizione prevista ± 2), anche quando
    l'intervallo è tagliato in cima o in fondo alla classifica."""
    a, b = obiettivo
    amp = dr.OBIETTIVO_AMPIEZZA
    if a == 1 and b < n:
        posto = b - amp
    elif b == n and a > 1:
        posto = a + amp
    else:
        posto = round((a + b) / 2)
    return max(1, min(n, posto))


# Dati statici, caricati una volta (carica_dati_gioco) e mai salvati con la partita
CATALOGO, CATALOGO_TECNICI, DATI = [], [], None


def _crediti(x):
    """Crediti per i testi: fino a due decimali, con la virgola."""
    return f"{round(x, 2):g}".replace(".", ",")


def _elenco(nomi):
    return nomi[0] if len(nomi) == 1 else ", ".join(nomi[:-1]) + " e " + nomi[-1]


PROGETTI = {   # LEG159
    scambi.TITOLO: ("Punta al titolo", "Cerca giocatori pronti e guarda al massimo due stagioni avanti: cede più "
                    "facilmente giovani e scelte dei draft."),
    scambi.EQUILIBRIO: ("In equilibrio", "Guarda a presente e futuro secondo il suo direttore sportivo."),
    scambi.RICOSTRUISCE: ("Ricostruisce", "Pensa alle stagioni dopo la prossima: vuole giovani e scelte dei draft, e cede "
                          "più facilmente chi ha trent'anni o quasi."),
}


def _stagioni(n):
    return f"{n} stagion{'e' if n == 1 else 'i'}"


INFO, INFO_TECNICI, COMPITI, CAPACITA = {}, {}, {}, {}
NAZIONI = {}   # id -> nazionalità principale, per l'intesa di partenza (LEG68)
LEGA = None
STORICI = None              # pacchetto con i calciatori e i tecnici veri
_INVENTATI = (None, None)   # (chiave, pacchetto) dell'ultima carriera con giocatori inventati, per non rifarlo


def carica_dati_gioco(pacchetto):
    """pacchetto: dict scritto da crea_pwa.py (catalogo, tecnici, dati del motore, informazioni pubbliche)."""
    global STORICI
    STORICI = pacchetto
    staff.NOMI_VIETATI = frozenset(nomi_.normalizza(g["nome"]) for g in pacchetto["catalogo"])
    _usa(pacchetto)


def _dati_di(compatto):
    """Pacchetto di una carriera: quello dei calciatori veri, o quello dei giocatori inventati della carriera
    (espanso una volta sola anche se la carriera si ricarica)."""
    global _INVENTATI
    if compatto is None:
        return STORICI
    G = compatto["giocatori"]
    chiave = (compatto["seme"], compatto["versione"], len(G["nomi"]), zlib.crc32(G["valori"]))
    if _INVENTATI[0] != chiave:
        _INVENTATI = (chiave, inventati.espandi(compatto, STORICI))
    return _INVENTATI[1]


def _usa(pacchetto):
    """Dati statici della carriera aperta. INFO, NAZIONI e gli altri dizionari si aggiornano sul posto: l'intesa
    tiene un riferimento a NAZIONI."""
    global CATALOGO, CATALOGO_TECNICI, DATI
    CATALOGO, CATALOGO_TECNICI, DATI = pacchetto["catalogo"], pacchetto["tecnici"], pacchetto["dati"]
    cassa_.RIFERIMENTO["tecnici"] = statistics.fmean(t["indice"] for t in CATALOGO_TECNICI)   # LEG113
    for destinazione, chiave in ((INFO, "info"), (INFO_TECNICI, "info_tecnici"), (COMPITI, "compiti"),
                                 (CAPACITA, "capacita")):
        destinazione.clear()
        destinazione.update(pacchetto.get(chiave, {}))
    NAZIONI.clear()
    NAZIONI.update({gid: str(i.get("naz") or "").split(" / ")[0] for gid, i in INFO.items() if i.get("naz")})


def _caso(*parti):
    """Generatore fisso per (seme, ...): le viste non consumano il generatore della partita."""
    return random.Random(zlib.crc32(":".join(map(str, parti)).encode()))


class ConoscenzaUtente(cn.Conoscenza):
    """Conoscenza del club dell'utente: stesso modello dei club del computer (LEG42), ma lo scarto personale su ogni
    giocatore è fisso per partita e giocatore, così guardare una scheda non cambia il corso della partita."""

    def __init__(self, seme, livelli=None, scarti=None, giovani=None):
        super().__init__()
        self.seme = seme
        self.livelli = dict(livelli or {})
        self.scarti = dict(scarti or {})
        self.giovani.update(giovani or {})

    def errore(self, g, rnd):
        z = self.scarti.get(g.id)
        if z is None:
            z = self.scarti[g.id] = _caso(self.seme, "scarto", g.id).gauss(0, 1)
        return z * self.deviazione(g)


class DirettoreUtente(dr.Direttore):
    """L'utente come direttore: obiettivo e fiducia della proprietà come per il computer (LEG34-LEG35). Il giudizio
    è il suo: nessun errore aggiunto. Le scelte automatiche che delega usano solo la conoscenza del club."""

    def errore_giudizio(self, g, rnd):
        return 0.0


def direttore_utente():
    return DirettoreUtente(orizzonte=0.5, competenza=100.0, pazienza=99)


SQUADRE_MINIME, SQUADRE_MASSIME = 10, 30   # con un numero dispari a ogni giornata una squadra riposa


class Lega:
    """Una carriera dell'utente. Lo stato si salva con pickle (salva/apri) senza i dati statici, tranne i
    calciatori e i tecnici inventati (self.inventati, in forma compatta), che sono di questa carriera soltanto."""

    def __init__(self, nome_club="", colori=None, squadre=24, livello="Normale", posizione=None, seme=None,
                 esonero=True, tetto="Normale", tetto_valore=None, giocatori="storici", avanzamento=None,
                 playoff=0, lotteria=None, nomi=None):
        self.seme = seme if seme is not None else random.randrange(2 ** 31)
        self.rnd = rnd = random.Random(self.seme)
        self.livello, self.esonero = livello, esonero
        self.tetto_fisso = None
        if tetto == "Personalizzato":   # la cifra la sceglie l'utente e resta la stessa per tutta la carriera
            try:
                valore = float(tetto_valore)
            except (TypeError, ValueError):
                raise ValueError("Scrivi la cifra del tetto ingaggi") from None
            basso, alto = mercato.TETTO_LIBERO
            if not basso <= valore <= alto:
                raise ValueError(f"Il tetto ingaggi va da {basso:g} a {alto:g} crediti")
            self.tetto_fisso = round(valore, 2)
            margine = self.tetto_fisso / mercato.MONTE_MEDIO_TIPICO   # equivalente, per la cassa del club
        elif tetto in mercato.TETTI:
            margine = mercato.TETTI[tetto]
        else:
            raise ValueError("Tetto ingaggi sconosciuto")
        self.tipo_tetto = tetto     # LEG67: Stretto, Normale, Largo, Nessuno o Personalizzato
        if giocatori not in ("storici", "inventati"):
            raise ValueError("Scegli calciatori storici o inventati")
        squadre = int(squadre)
        if not SQUADRE_MINIME <= squadre <= SQUADRE_MASSIME:
            raise ValueError(f"Le squadre vanno da {SQUADRE_MINIME} a {SQUADRE_MASSIME}")
        playoff = int(playoff or 0)   # LEG129: playoff tra le prime 4 o 8 dopo l'ultima giornata
        if playoff not in mp.SQUADRE_PLAYOFF:
            raise ValueError("I playoff si giocano tra le prime 4 o le prime 8")
        pesi, scelte = (), 0          # LEG130: lotteria del draft annuale tra le ultime, con le probabilità scelte
        if lotteria:
            try:
                pesi = tuple(float(x) for x in lotteria.get("pesi", ()))
                scelte = int(lotteria.get("scelte", 0))
            except (TypeError, ValueError, AttributeError):
                raise ValueError("Probabilità della lotteria non valide") from None
            fuori = squadre - playoff
            if not 2 <= len(pesi) <= fuori:
                raise ValueError(f"Alla lotteria partecipano da 2 a {fuori} squadre"
                                 + (" (quelle fuori dai playoff)" if playoff else ""))
            if any(not 0 < x <= 100 for x in pesi):
                raise ValueError("Ogni probabilità della lotteria va da più di 0 a 100")
            if not 1 <= scelte <= len(pesi):
                raise ValueError(f"Le scelte sorteggiate vanno da 1 a {len(pesi)}")
        # calciatori e tecnici inventati: generati per questa carriera e salvati con lei (inventati.py)
        self.inventati = None
        if giocatori == "inventati":
            fatto = (lambda x: avanzamento(round(100 * x), 100, "Creo calciatori e tecnici inventati…")) if avanzamento else None
            self.inventati = inventati.genera(self.seme, STORICI, fatto)
        _usa(_dati_di(self.inventati))
        self.regole = sd.Regole(nome="gioco", squadre=squadre, limite_svincolati=None,
                                livello_ia=dr.LIVELLI[livello], margine_tetto=margine,
                                soglie_fasce=sd.soglie_fasce_tecnici(CATALOGO_TECNICI), playoff=playoff,
                                ordine="lotteria" if pesi else "inverso",
                                **({"lotteria_squadre": len(pesi), "lotteria_pesi": pesi, "lotteria_scelte": scelte}
                                   if pesi else {}))
        self.giocatori = sd.crea_giocatori(CATALOGO, rnd)
        self.per_id = {g.id: g for g in self.giocatori}
        bacino, self.riserva = sd.estrai_bacino(self.giocatori, self.regole, rnd)
        self.squadre = [sd.Squadra(numero=i, peso_futuro=rnd.uniform(0.2, 0.8)) for i in range(squadre)]
        for s in self.squadre:
            s.direttore = dr.nuovo(rnd, self.regole.livello_ia, orizzonte=s.peso_futuro)
        # LEG36: posizione nel draft iniziale sorteggiata (o scelta); la squadra dell'utente è quella
        ordine = list(self.squadre)
        rnd.shuffle(ordine)
        for posto, s in enumerate(ordine, start=1):
            s.posizione_iniziale = posto
        posto = posizione if posizione and 1 <= posizione <= squadre else rnd.randint(1, squadre)
        self.utente = ordine[posto - 1].numero
        u = self.u
        u.peso_futuro, u.direttore, u.conoscenza = 0.5, direttore_utente(), ConoscenzaUtente(self.seme)
        del_gioco = _caso(self.seme, "club").sample(CLUB, squadre)
        self.club = {s.numero: {"nome": n, "colori": [c1, c2]} for s, (n, c1, c2) in zip(self.squadre, del_gioco)}
        if nome_club.strip():
            self.club[self.utente]["nome"] = nome_club.strip()[:40]
        if colori:
            self.club[self.utente]["colori"] = list(colori)[:2]
        self._nomi_scelti(nomi)
        cn.prepara(self.giocatori, self.ai(), bacino, rnd, osserva=False)  # stime pubbliche (osservatori: dopo lo staff)
        self.iniziali_osservati = False
        self.incarichi = cn.INCARICHI                      # osservatori dell'utente (LEG41)
        cassa_.ATTIVA = True
        cassa_.imposta_scala(self.regole.margine_tetto)   # più grande con il tetto Largo o senza
        self.entrata_cassa = cassa_.ENTRATA
        cassa_.inizia(self.squadre)   # LEG110: un'entrata a ogni club
        self.tecnici = sd.tecnici_iniziali(CATALOGO_TECNICI, self.riserva, self.regole, rnd)
        self.caso_staff = _caso(self.seme, "staff")              # staff medico (LEG84-LEG86), generatore a parte
        self.mercato_staff = staff.crea(squadre, self.caso_staff)
        self.turni_staff = []
        self.caso_allenamento = _caso(self.seme, "allenamento")   # piani dei club del computer (LEG89)
        self.ordine = ordine
        self.bacino_iniziale = bacino
        self.stagione = 1
        self.fase = "tecnico_iniziale"
        self.storia, self.notizie, self.carriere = [], [], {}
        self.record_partite = []   # statistiche di sempre: le partite con lo scarto più largo e con più gol
        self.gol_coppa = {}        # statistiche di sempre: id -> [[stagione, squadra, gol in coppa]]
        self.rapporto = None                                     # rapporto dell'analista (LEG99)
        self.contatori = Counter()
        self.ritirati_ids = set()
        self.salute = {}
        self.storia_infortuni = {}   # id -> [[stagione, descrizione, gravità, giornate (min, max), ricaduta]] (LEG109)
        self.u.intensita = "normale"   # LEG107: intensità degli allenamenti scelta dall'utente
        self.stato_intesa = intesa_.StatoIntesa(NAZIONI)   # intesa tra compagni e familiarità (LEG68-LEG72)
        self.squalifiche = {}       # DEC12: non scontate, passano alla stagione dopo (LEG65)
        self.ordine_coppa = []      # classifica della stagione prima per la coppa; vuota: sorteggio (LEG59)
        self.liberi = []
        self.tetto = 0.0
        self.campionato = self.esito = self.per_motore = None
        self.candidati = self.draft = self.finestra_scambi = None
        self.mandato = None
        self.meta_fatta = False
        self.risultati = {}
        self.andamento = {}          # LEG132: giornata -> posizione dell'utente in classifica
        self.in_scadenza, self.decisioni = [], {}
        self.offerte, self.esito_mercato = {}, []
        self.movimenti = []          # LEG128: scambi, acquisti, firme e rinnovi anticipati della lega
        self.archivio_draft = []     # LEG123: i draft conclusi
        self.lotteria = None         # LEG130: l'estrazione del draft in corso
        self.lotterie = []           # LEG130: tutte le estrazioni della carriera
        self.prossima_classe = None  # LEG124: classe del draft della prossima estate
        self.da_seguire = []         # LEG135: giocatori che l'utente segue (id, nell'ordine in cui li ha aggiunti)
        self.traguardi = {}          # LEG136: codice del traguardo -> stagione in cui l'ha ottenuto
        self.diretta = []            # LEG134: le partite dell'utente giocate con l'ultimo «gioca una giornata»
        for k, v in self._vita_vuota().items():   # LEG137-LEG149: umore, richieste, rivali, premi del mese, maglie
            setattr(self, k, v)
        scambi.AL_ESEGUI = self._registra_scambio
        self.ultima_classifica = list(ordine)
        self.ordine_annuale = list(ordine)
        self.club_offerti = []
        self.riepilogo = None
        self.riferimento = mercato.RIFERIMENTO["valore"]
        # LEG05: i tecnici si scelgono in ordine inverso al primo giro; prima dell'utente sceglie il computer
        self.turni_tecnici = [s.numero for s in ordine[::-1]]
        self._assumi_fino_all_utente()

    # ------------------------------------------------------------ utilità
    @property
    def u(self):
        return self.squadre[self.utente]

    def ai(self):
        return [s for s in self.squadre if s.numero != self.utente]

    def nome(self, numero):
        return self.club[numero]["nome"] if numero is not None else None

    def notizia(self, testo, tipo="lega"):
        self.notizie.append({"s": self.stagione, "t": testo, "k": tipo})
        del self.notizie[:-300]

    def __getstate__(self):
        stato = dict(self.__dict__)
        stato.pop("_prezzi_chiesti", None)
        stato.pop("_affini", None)
        stato["trofei"] = []   # LEG165: si festeggia una volta sola, non riaprendo la carriera
        stato["riferimento"] = mercato.RIFERIMENTO["valore"]  # globale del mercato: va salvato con la partita
        return stato

    def __setstate__(self, stato):
        stato.setdefault("inventati", None)   # carriere con i calciatori veri (e salvataggi di prima)
        _usa(_dati_di(stato["inventati"]))     # prima di tutto: l'intesa e il campionato usano i dati della carriera
        stato.setdefault("squalifiche", {})   # salvataggi di prima della DEC12
        stato.setdefault("ordine_coppa", [])
        stato.setdefault("tipo_tetto", "Normale")   # salvataggi di prima della LEG67
        stato.setdefault("tetto_fisso", None)       # tetto scelto come cifra dall'utente
        stato.setdefault("finestra_scambi", None)   # salvataggi di prima della LEG78
        prossimo = stato["stagione"] + (stato["fase"] in ("scambi", "svincolati", "completamento"))
        future = False
        for s in stato["squadre"]:                   # salvataggi di prima della LEG94 o della LEG161: le scelte future
            sue = s.__dict__.setdefault("scelte", scambi.nuove_scelte(s.numero, stato["regole"].giri_annuali, prossimo))
            if any("anno" not in x.__dict__ for x in sue):   # quelle del prossimo draft, con i loro proprietari di adesso
                future = True
                for x in sue:
                    x.fissa_anno(prossimo)
        if future:
            for s in stato["squadre"]:
                s.scelte = s.scelte + [x for x in scambi.nuove_scelte(s.numero, stato["regole"].giri_annuali, prossimo)
                                       if x.anno > prossimo]
        for s in stato["squadre"]:                   # salvataggi di prima della LEG167
            s.__dict__.setdefault("tagliati", set())
            s.__dict__.setdefault("sostituiti", set())
        if "caso_allenamento" not in stato:          # salvataggi di prima della LEG87: piani dalla prossima stagione
            stato["caso_allenamento"] = _caso(stato["seme"], "allenamento")
            for s in stato["squadre"]:
                s.__dict__.setdefault("piani", {})
        self.__dict__.update(stato)
        mercato.RIFERIMENTO["valore"] = self.riferimento
        if "stato_intesa" not in stato:   # salvataggi di prima della LEG68: l'intesa parte da ora
            self.stato_intesa = intesa_.StatoIntesa()
            c = self.campionato
            if c is not None and not c.finito:
                c.intesa = self.stato_intesa
                self.stato_intesa.allinea(c.squadre)
        self.stato_intesa.nazioni = NAZIONI
        self.__dict__.setdefault("iniziali_osservati", True)
        self.__dict__.setdefault("storia_infortuni", {})   # salvataggi di prima della LEG105
        self.__dict__.setdefault("record_partite", [])     # statistiche di sempre: partite e gol in coppa contano
        self.__dict__.setdefault("gol_coppa", {})          # da quando la versione le raccoglie
        if getattr(self.u, "intensita", None) is None:     # salvataggi di prima della LEG107
            self.u.intensita = "normale"
            if self.per_motore:
                self.per_motore[self.utente].update(intensita="normale", intensita_auto=False)
        self.__dict__.setdefault("rapporto", None)
        self.__dict__.setdefault("lotteria", None)   # LEG130
        self.__dict__.setdefault("lotterie", [])
        self.__dict__.setdefault("andamento", {})   # LEG132: dalla prossima giornata
        volte = cassa_.imposta_scala(self.regole.margine_tetto)   # la cassa segue il tetto ingaggi della lega
        prima = self.__dict__.get("entrata_cassa")
        if prima is None:   # salvate quando l'entrata era 6,5 (per le volte del tetto, se c'erano già)
            prima = 6.5 * self.__dict__.get("scala_cassa", 1.0)
        if cassa_.ENTRATA > prima + 1e-9 and hasattr(self.u, "cassa"):
            # l'entrata è cresciuta (tetto largo o senza tetto, entrata più alta): ogni club riceve subito la
            # differenza (entro il nuovo massimo), così si può già prendere chiunque
            extra = round(cassa_.ENTRATA - prima, 2)
            for s in self.squadre:
                cassa_.muovi(s, min(extra, max(0.0, cassa_.MASSIMO - cassa_.cassa(s))), "Cassa adeguata")
            tetto = ("" if volte == 1 else " senza tetto ingaggi" if self.tipo_tetto == "Nessuno"
                     else " con il tetto ingaggi più alto" if self.tipo_tetto == "Personalizzato"
                     else f" con il tetto ingaggi {self.tipo_tetto.lower()}")
            self.notizia(f"La cassa dei club cresce{tetto}: entrano {_crediti(cassa_.ENTRATA)} crediti a stagione, fino a "
                         f"{_crediti(cassa_.MASSIMO)}, e i prezzi dei giocatori in crediti crescono in proporzione. "
                         f"Ogni club riceve subito {_crediti(extra)} credit{'o' if extra == 1 else 'i'} in più.", "utente")
        self.entrata_cassa = cassa_.ENTRATA
        self.__dict__.pop("scala_cassa", None)
        if not hasattr(self.u, "cassa"):   # salvataggi di prima della LEG110: un'entrata e contratti di 2 stagioni
            c = self.campionato
            cassa_.adegua(self.squadre, pagata=c is not None and not c.finito)
            self.notizia(f"Arriva la cassa del club: {cassa_.ENTRATA:g} crediti. Tecnico e staff hanno un contratto "
                         f"di {cassa_.DURATA_IA} stagioni.".replace(".0 ", " "), "utente")
        if "mercato_staff" in stato and "osservatore" not in staff.ruoli_presenti(self.mercato_staff):
            # salvataggi di prima della LEG96: osservatore e analista arrivano adesso, scelti in automatico
            staff.crea(len(self.squadre), self.caso_staff, staff.CONOSCENZA, m=self.mercato_staff)
            ordine = list(self.ultima_classifica)[::-1] if self.ultima_classifica else self.ordine[::-1]
            staff.iniziali(ordine, self.mercato_staff, self.caso_staff, staff.CONOSCENZA)
            u = self.u
            self.notizia(f"Arrivano il capo osservatore e l'analista: {u.osservatore.nome} e {u.analista.nome}. "
                         f"In estate puoi cambiarli.", "utente")
        if "mercato_staff" not in stato:   # salvataggi di prima della LEG84: lo staff arriva adesso, scelto in automatico
            self.caso_staff = _caso(self.seme, "staff")
            self.mercato_staff = staff.crea(len(self.squadre), self.caso_staff)
            self.turni_staff = []
            staff.iniziali(list(self.ultima_classifica)[::-1], self.mercato_staff, self.caso_staff)
            for sq, s in zip(self.per_motore or [], self.squadre):
                sq["staff"] = staff.profilo(s)
            u = self.u
            self.notizia(f"Arriva lo staff: il tuo medico è {u.medico.nome}, il preparatore atletico "
                         f"{u.preparatore.nome}, il capo osservatore {u.osservatore.nome}, l'analista {u.analista.nome}. "
                         f"In estate puoi cambiarli.", "utente")
        for sq, s in zip(self.per_motore or [], self.squadre):   # salvataggi di prima della LEG116
            if "obiettivo" not in sq:
                self._prepara_tattica(sq, s)
        if self.campionato is not None:
            self.campionato.dati = DATI
            if not self.squalifiche:
                self.squalifiche = {"campionato": self.campionato.squalificati,
                                    "coppa": self.campionato.squalificati_coppa}
            self.campionato.segui = {self.utente}   # dettaglio delle partite dell'utente (scheda partita)
        if not hasattr(self, "movimenti"):   # salvataggi di prima della LEG123-LEG128
            self.movimenti, self.archivio_draft = [], []
        if not hasattr(self, "da_seguire"):   # salvataggi di prima della LEG134-LEG136
            self.da_seguire, self.diretta = [], []
        if not hasattr(self, "traguardi"):   # i traguardi delle stagioni già giocate si ricavano dalla Storia
            self.traguardi = {}
            for i, r in enumerate(self.storia):
                for k in _traguardi_di(self.storia, i):
                    self.traguardi.setdefault(k, r["stagione"])
        nuovi = {k: v for k, v in self._vita_vuota().items() if k not in stato}   # salvataggi di prima della LEG137
        self.__dict__.update(nuovi)
        if "maglie" in nuovi:
            self._aggiorna_maglie()
        if "hall" in nuovi:   # chi si è già ritirato entra con le regole di oggi, nell'anno del ritiro
            self._hall_di_prima()
        if not hasattr(self, "prossima_classe"):
            self.prossima_classe = None
            if self.fase in ("pre_stagione", "stagione", "meta_stagione", "fine_stagione"):
                self.prossima_classe, _ = sd.estrai_classe(self.riserva, self.regole, self.rnd)
        if future and self.finestra_scambi is not None:   # la finestra aperta riparte con progetti e scelte future
            self._prevedi(self.finestra_scambi.meta)
        if self.finestra_scambi is None:   # salvataggi di prima della LEG168 e della LEG171
            if self.fase == "stagione" and not self.meta_fatta and not self.campionato.a_meta:
                self._apri_andata()
            elif self.fase == "draft":
                self._apri_finestra_draft()
        scambi.AL_ESEGUI = self._registra_scambio

    def _nomi_scelti(self, nomi):
        """I nomi degli altri club scritti dall'utente, nell'ordine in cui li ha scritti; per quelli che mancano restano
        i nomi del gioco (cambiati se ne ripeterebbero uno)."""
        nomi = [n for n in (" ".join(str(x).split())[:40].strip() for x in nomi or ()) if n]
        if not nomi:
            return
        altri = [s.numero for s in self.squadre if s.numero != self.utente]
        if len(nomi) > len(altri):
            raise ValueError(f"Gli altri club sono {len(altri)}: hai scritto {len(nomi)} nomi")
        usati = {self.club[self.utente]["nome"].casefold()}
        for n in nomi:
            if n.casefold() in usati:
                raise ValueError(f"Il nome {n} c'è due volte")
            usati.add(n.casefold())
        for numero, n in zip(altri, nomi):
            self.club[numero]["nome"] = n
        liberi = [n for n, *_ in CLUB if n.casefold() not in usati | {v["nome"].casefold() for v in self.club.values()}]
        for numero in altri[len(nomi):]:
            if self.club[numero]["nome"].casefold() in usati:
                self.club[numero]["nome"] = liberi.pop(0)

    def _stile(self, t):
        """Tecnico com'è in campo (senza mandato). I tecnici generati ricevono uno stile fisso per partita."""
        if t is not None and t.id not in DATI.allenatori and getattr(t, "stile", None) is None:
            t.stile = mp.Allenatore.generico(t.id, t.nome, t.indice, _caso(self.seme, "stile", t.id))
        return mp.allenatore_di(t, DATI, _caso(self.seme, "traghettatore", self.stagione))

    def _assumi(self, s, t):
        t.stato, t.squadra, s.tecnico = "squadra", s.numero, t

    def _tecnico_libero(self, id_):
        t = next((t for t in self.tecnici if t.id == id_ and t.stato == "libero"), None)
        if t is None:
            raise ValueError("Tecnico non disponibile")
        return t

    # ------------------------------------------------------------ stime dell'utente (LEG39-LEG40)
    def stima(self, g):
        c = self.u.conoscenza
        livello = c.livello(g)
        return g.valore + c.errore(g, None), c.deviazione(g), livello

    def futuro(self, g, stima):
        """Tre scenari tra tre stagioni (LEG39): crescita e declino lenti, attesi, favorevoli."""
        esito = {}
        k = 0.3 * self.u.conoscenza.giovani.get(g.id, 1.0)   # LEG96: l'osservatore restringe gli scenari
        for nome, piu, meno in (("prudente", 1 - k, 1 + k), ("probabile", 1.0, 1.0), ("ottimista", 1 + k, 1 - k)):
            v, deficit = stima, g.margine
            for k in range(1, 4):
                eta = g.eta + k
                if deficit > 0 and eta <= sd.ULTIMA_ETA_CRESCITA:
                    passo = min(deficit, sd.CRESCITA_ANNUA * piu)
                    v, deficit = v + passo, deficit - passo
                v -= sd.declino_annuo(eta - g.scarto_eta) * meno
            esito[nome] = round(v)
        return esito

    @staticmethod
    def potenziale(g, stima):
        """LEG179: fin dove può arrivare, secondo la stima del club, se gioca e cresce come ci si aspetta."""
        return stima + min(g.margine, sd.CRESCITA_ANNUA * max(0, sd.ULTIMA_ETA_CRESCITA - g.eta))

    def _per_potenziale(self, g):
        """Chiave per mettere in ordine: prima chi può ancora crescere, dal potenziale più alto; poi gli altri per stima."""
        stima = self.stima(g)[0]
        pot = self.potenziale(g, stima)
        return round(pot) <= round(stima), -pot, g.id

    def stipendio_indicativo(self, g):
        """Stipendio di mercato calcolato sulla stima del club, non sul valore reale (che resta nascosto)."""
        stima, _, _ = self.stima(g)
        atteso = stima + 0.5 * (g.margine - g.declino_atteso())
        return max(mercato.MINIMO, 2 ** ((atteso - mercato.RIFERIMENTO["valore"]) / mercato.RADDOPPIO))

    def soglie_titolari(self):
        """Stima del titolare più debole per ruolo nella rosa dell'utente."""
        u = self.u
        u.forza()
        soglie = {}
        for g in u.rosa:
            if g.id in u.titolari:
                soglie[g.ruolo] = min(soglie.get(g.ruolo, 999.0), self.stima(g)[0])
        return soglie

    # ------------------------------------------------------------ tecnici (LEG05, LEG22, LEG33)
    def _assumi_fino_all_utente(self):
        """Tecnici iniziali: assumono i club del computer prima dell'utente; dopo la sua scelta, gli altri."""
        while self.turni_tecnici and self.turni_tecnici[0] != self.utente:
            s = self.squadre[self.turni_tecnici.pop(0)]
            if not sd.assumi([s], self.tecnici, self.regole, self.rnd):
                raise RuntimeError("tecnici insufficienti")

    @staticmethod
    def _anni(anni):
        anni = cassa_.DURATA_IA if anni is None else int(anni)
        if not 1 <= anni <= 3:
            raise ValueError("Il contratto dura da 1 a 3 stagioni")
        return anni

    def _controlla_cassa(self, vecchio, nuovo):
        """LEG113: si firma solo chi si può pagare (con l'eventuale uscita anticipata di chi lascia il posto)."""
        u = self.u
        if not cassa_.puo_sostituire(u, vecchio, nuovo):
            costo = cassa_.stipendio(nuovo) * (0.5 if getattr(u, "pagata", False) else 1.0)
            uscita = cassa_.costo_uscita(u, vecchio) if vecchio is not None else 0.0
            raise ValueError(f"Cassa insufficiente: servono {_crediti(costo + uscita)} crediti"
                             + (f" (con {_crediti(uscita)} di uscita anticipata di {vecchio.nome})" if uscita else "")
                             + f", disponibili {_crediti(cassa_.disponibile(u))}")
        # resta da pagare almeno lo staff più economico per i posti ancora vuoti
        ruolo = getattr(nuovo, "ruolo", None) if hasattr(nuovo, "valori") else None
        vuoti = [r for r in staff.RUOLI if r != ruolo and staff.attuale(u, r) is None]
        riserva = sum(min((cassa_.stipendio(p) for p in self.mercato_staff.liberi(r)), default=0.0) for r in vuoti)
        if riserva and not cassa_.puo_sostituire(u, vecchio, nuovo, riserva):
            raise ValueError(f"Cassa insufficiente: tieni almeno {_crediti(riserva)} crediti per lo staff ancora da "
                             f"scegliere")

    def scegli_tecnico(self, id_, anni=None):
        t = self._tecnico_libero(id_)
        u = self.u
        anni = self._anni(anni)
        self._controlla_cassa(u.tecnico if self.fase != "tecnico_iniziale" else None, t)
        if self.fase == "tecnico_iniziale":
            self._assumi(u, t)
            cassa_.firma(u, t, anni)
            self.turni_tecnici.pop(0)
            while self.turni_tecnici:
                s = self.squadre[self.turni_tecnici.pop(0)]
                sd.assumi([s], self.tecnici, self.regole, self.rnd)
            self.notizia(f"Hai scelto {t.nome} come tecnico.", "utente")
            self._inizia_staff_iniziale()
        elif self.fase == "tecnico":
            vecchio = u.tecnico
            if vecchio is not None:
                sd.libera_tecnico(u)
            self._assumi(u, t)
            cassa_.firma(u, t, anni)
            self.notizia(f"Nuovo tecnico: {t.nome}" + (f" al posto di {vecchio.nome}." if vecchio else ".")
                         + f" Contratto di {anni} stagion{'e' if anni == 1 else 'i'}.", "utente")
        elif self.fase == "meta_stagione":
            if self.meta_fatta:
                raise ValueError("Il tecnico si può cambiare una sola volta a metà stagione")
            vecchio = u.tecnico
            if vecchio is not None:
                sd.libera_tecnico(u)
            self._assumi(u, t)
            cassa_.firma(u, t, anni)
            # il mandato è del direttore: le stesse richieste valgono per il nuovo tecnico
            m = self.mandato[0] if self.mandato else mp.Mandato()
            allenatore, esito = mp.applica_mandato(self._stile(t), m)
            self.per_motore[self.utente]["allenatore"] = allenatore
            self.campionato.cambia_allenatore(self.utente, allenatore)
            self.mandato = (m, esito)
            u.mandati.append((m, esito))
            self.notizia(f"Esonerato {vecchio.nome if vecchio else 'il traghettatore'}: arriva {t.nome}.", "utente")
            self.risolvi_meta()
        else:
            raise ValueError("Ora non si può scegliere il tecnico")

    def rinnova_contratto(self, chi, anni=None):
        """LEG113: rinnovo di tecnico (chi="tecnico") o staff (chi=ruolo) a contratto scaduto, allo stipendio di oggi."""
        if self.fase != "tecnico":
            raise ValueError("I contratti si rinnovano in estate")
        u = self.u
        x = u.tecnico if chi == "tecnico" else staff.attuale(u, chi)
        if x is None or getattr(x, "anni", 1) > 0:
            raise ValueError("Il contratto non è scaduto")
        anni = self._anni(anni)
        if not cassa_.accessibile(u, x):
            raise ValueError(f"Cassa insufficiente: il rinnovo costa {_crediti(cassa_.stipendio(x))} crediti a "
                             f"stagione, disponibili {_crediti(cassa_.disponibile(u))}")
        cassa_.rinnova(u, x, anni)
        self.notizia(f"Rinnovato {x.nome} per {anni} stagion{'e' if anni == 1 else 'i'} a "
                     f"{_crediti(x.stipendio)} crediti a stagione.", "utente")

    def tieni_tecnico(self):
        if self.fase != "tecnico":
            raise ValueError("Fase sbagliata")
        if self.u.tecnico is None:
            raise ValueError("Serve un tecnico")
        self._controlla_staff()
        u = self.u
        scaduti = cassa_.scaduti(u)
        if sum(cassa_.stipendio(x) for x in scaduti) > cassa_.disponibile(u) + 1e-9:
            raise ValueError("Cassa insufficiente per rinnovare " + ", ".join(x.nome for x in scaduti)
                             + ": sostituisci qualcuno con chi costa meno")
        for x in scaduti:   # chi non è stato rinnovato né sostituito: rinnovo di una stagione
            cassa_.rinnova(u, x, 1)
            self.notizia(f"Rinnovato {x.nome} per una stagione a {_crediti(x.stipendio)} crediti.", "utente")
        self.fase = "rinnovi"

    # ------------------------------------------------------------ staff medico (LEG84-LEG86)
    def _inizia_staff_iniziale(self):
        """Lo staff si sceglie dopo il tecnico, nello stesso ordine: prima i club del computer davanti all'utente."""
        self.turni_staff = [s.numero for s in self.ordine[::-1]]
        while self.turni_staff and self.turni_staff[0] != self.utente:
            staff.scegli(self.squadre[self.turni_staff.pop(0)], self.mercato_staff, self.caso_staff)
        self.fase = "staff_iniziale"

    def _controlla_staff(self):
        for ruolo in staff.RUOLI:
            if staff.attuale(self.u, ruolo) is None:
                raise ValueError(f"Serve un {staff.NOMI_RUOLI[ruolo].lower()}")

    def scegli_staff(self, id_, anni=None):
        if self.fase not in ("staff_iniziale", "tecnico"):
            raise ValueError("Lo staff si sceglie a inizio carriera e in estate")
        p = self.mercato_staff.per_id(id_)
        if p is None or p.stato != "libero":
            raise ValueError("Non disponibile")
        anni = self._anni(anni)
        self._controlla_cassa(staff.attuale(self.u, p.ruolo), p)
        vecchio = staff.prendi(self.u, p, anni)
        if self.fase == "tecnico":
            self.notizia(f"Nuovo {staff.NOMI_RUOLI[p.ruolo].lower()}: {p.nome}"
                         + (f" al posto di {vecchio.nome}." if vecchio else "."), "utente")

    def conferma_staff(self):
        """Fine della scelta iniziale: scelgono i club del computer dopo l'utente, poi il draft iniziale."""
        if self.fase != "staff_iniziale":
            raise ValueError("Fase sbagliata")
        self._controlla_staff()
        self.turni_staff.pop(0)
        while self.turni_staff:
            staff.scegli(self.squadre[self.turni_staff.pop(0)], self.mercato_staff, self.caso_staff)
        u = self.u
        self.notizia(f"Staff: {u.medico.nome} (medico), {u.preparatore.nome} (preparatore atletico), "
                     f"{u.osservatore.nome} (capo osservatore) e {u.analista.nome} (analista).", "utente")
        self._inizia_draft_iniziale()

    def vista_staff(self, p):
        if p is None:
            return None
        return {"id": p.id, "nome": p.nome, "ruolo": p.ruolo, "ruolo_nome": staff.NOMI_RUOLI[p.ruolo], "eta": p.eta,
                "valori": [[staff.NOMI_COMPETENZE[k], v] for k, v in p.valori.items()],
                "specialita": staff.NOMI_REPARTI.get(getattr(p, "specialita", None)),
                "indice": round(p.indice), "club": self.nome(p.squadra) if p.squadra is not None else None,
                **self._contratto(p, cassa_.stipendio_staff(p))}

    def _contratto(self, x, prezzo):
        """LEG113: stipendio di mercato; per chi è nel club dell'utente, stipendio e stagioni del contratto."""
        d = {"prezzo": round(prezzo, 2)}
        if x.squadra == self.utente and getattr(x, "anni", None) is not None:
            d["contratto"] = [round(getattr(x, "stipendio", 0.0), 2), x.anni]
            d["uscita"] = cassa_.costo_uscita(self.u, x)
        return d

    def vista_cassa(self):
        """LEG110: la cassa del club dell'utente per la carta in Ufficio."""
        u = self.u
        return {"cassa": round(cassa_.cassa(u), 2), "disponibile": round(cassa_.disponibile(u), 2),
                "impegni": round(cassa_.impegni(u), 2), "pagata": getattr(u, "pagata", False),
                "entrata": cassa_.ENTRATA, "massimo": cassa_.MASSIMO, "volte": cassa_.VOLTE,
                "movimenti": [[v, i] for v, i in getattr(u, "movimenti", [])],
                "contratti": [[("Tecnico" if x is u.tecnico else staff.NOMI_RUOLI[x.ruolo]), x.nome,
                               round(getattr(x, "stipendio", 0.0), 2), getattr(x, "anni", 0),
                               "tecnico" if x is u.tecnico else x.ruolo, round(cassa_.stipendio(x), 2)]
                              for x in cassa_.persone(u)]}

    def staff_club(self, numero):
        s = self.squadre[numero]
        d = {r: self.vista_staff(staff.attuale(s, r)) for r in staff.RUOLI}
        a = self._allenatore_in_campo(numero) if s.tecnico is not None else None
        if a is not None:
            d["prep_tecnico"] = round(a.comp["prep_fisica"])
            d["preparazione"] = round(mp.preparazione(a, staff.profilo(s)))
        return d

    # ------------------------------------------------------------ rapporto dell'analista (LEG99)
    RAPPORTO = 5              # giocatori segnalati
    RAPPORTO_MINUTI = 0.4     # quota dei minuti possibili per entrare nel rapporto
    RAPPORTO_RUMORE = 1.0     # rumore sullo scarto (in deviazioni dello scarto) con analisi zero

    def _rapporto_analista(self, statistiche, giornate, quando):
        """Giocatori degli altri club che rendono più di quanto il club li stima: per reparto, voto medio contro stima
        del club; lo scarto viene letto dall'analista con un errore che cala con la sua analisi dei dati."""
        a = getattr(self.u, "analista", None)
        if a is None or not statistiche or not giornate:
            return
        minimo = self.RAPPORTO_MINUTI * giornate * 90
        per_reparto = {}
        for gid, p in statistiche.items():
            g = self.per_id.get(gid)
            if g is None or g.squadra in (None, self.utente) or g.ritirato or p["minuti"] < minimo or not p["voti"]:
                continue
            per_reparto.setdefault(g.ruolo, []).append((g, statistics.fmean(p["voti"]), p["presenze"]))
        segnalati = []
        for ruolo, righe in per_reparto.items():
            if len(righe) < 5:
                continue
            stime = [self.stima(g)[0] for g, _, _ in righe]
            voti = [v for _, v, _ in righe]
            pendenza, intercetta = statistics.linear_regression(stime, voti)
            scarti = [v - (intercetta + pendenza * s) for s, v in zip(stime, voti)]
            dev = statistics.pstdev(scarti) or 1.0
            for (g, voto, pres), sc in zip(righe, scarti):
                letto = sc / dev + _caso(self.seme, "analista", self.stagione, quando, g.id).gauss(
                    0, self.RAPPORTO_RUMORE * (1 - a.valori["analisi"] / 100))
                segnalati.append((letto, g, voto, pres))
        segnalati.sort(key=lambda x: -x[0])
        scelti = [x for x in segnalati if x[0] > 0][:self.RAPPORTO]
        self.rapporto = {"stagione": self.stagione, "quando": quando, "analista": a.nome,
                         "giocatori": [[g.id, round(voto, 2), pres] for _, g, voto, pres in scelti]}
        if scelti:
            self.notizia(f"Rapporto dell'analista ({quando}): {', '.join(g.nome for _, g, _, _ in scelti)} rendono più "
                         f"di quanto li stimi.", "utente")

    def vista_rapporto(self):
        r = self.rapporto
        if not r:
            return None
        giocatori = []
        for gid, voto, pres in r["giocatori"]:
            g = self.per_id[gid]
            if g.ritirato or g.squadra == self.utente:
                continue
            giocatori.append({**self.breve(g), "voto": voto, "pres": pres,
                              "club_nome": self.nome(g.squadra) if g.squadra is not None else "svincolato"})
        return {"stagione": r["stagione"], "quando": r["quando"], "analista": r["analista"], "giocatori": giocatori}

    FASI_ESTATE = ("tecnico", "rinnovi", "draft", "scambi", "svincolati", "completamento")

    # ------------------------------------------------------------ resoconto di fine stagione (LEG150-LEG151)
    FASI_RESOCONTO = ("fine_stagione", "esonerato") + FASI_ESTATE

    def _fa_resoconto(self, club=None):
        """LEG150: i voti di tecnico e analista a chi ha giocato, con la rosa com'è a fine campionato (il valore di
        adesso serve per dire poi chi è cresciuto). club: numeri dei club, di solito tutti."""
        c = self.campionato
        possibili = 90 * len(c.giornate)
        righe = {}
        for gid, p in c.giocatori.items():
            g = self.per_id.get(gid)
            if g is not None and p["voti"] and p["minuti"] >= consigli.QUOTA_GIUDIZIO * possibili:
                righe[gid] = (g.ruolo, statistics.fmean(p["voti"]), p["gol"], p["assist"], p["minuti"], self.stima(g)[0])
        voci = consigli.giudizi(righe)
        r = {"s": self.stagione, "club": {}}
        for n in range(len(self.squadre)) if club is None else club:
            s = self.squadre[n]
            t, a = s.tecnico, getattr(s, "analista", None)
            bravura = {"tecnico": self._stile(t).comp["analisi"] if t is not None else None,
                       "analista": a.valori["analisi"] if a is not None else None}
            elenco = []
            for g in s.rosa:
                p, v, z = c.giocatori.get(g.id), voci.get(g.id), {}
                if v:
                    for chi, pesi in (("tecnico", consigli.PESI_TECNICO), ("analista", consigli.PESI_ANALISTA)):
                        if bravura[chi] is not None:
                            errore = _caso(self.seme, "pagella", self.stagione, chi, g.id).gauss(
                                0, consigli.ERRORE_VOTO * (1 - bravura[chi] / 100))
                            z[chi] = round(consigli.giudizio(pesi, v, errore), 3)
                elenco.append({"id": g.id, "valore": round(g.valore, 3), "pres": p["presenze"] if p else 0,
                               "minuti": p["minuti"] if p else 0, "gol": p["gol"] if p else 0,
                               "assist": p["assist"] if p else 0,
                               "voto": round(statistics.fmean(p["voti"]), 2) if p and p["voti"] else None,
                               "z": z, "perche": consigli.motivo(v, p["minuti"] / possibili) if v else None,
                               "posto": [v["posto"], v["su"]] if v else None})
            r["club"][n] = {"tecnico": [t.id, t.nome] if t is not None else None,
                            "analista": [a.id, a.nome] if a is not None else None, "giocatori": elenco}
        return r

    def _resoconto(self):
        """Il resoconto della stagione appena finita per il club dell'utente: (voci del club, si sa chi è cresciuto?)."""
        if self.fase not in self.FASI_RESOCONTO or self.campionato is None or not self.campionato.finito:
            return None, False
        r = self.resoconto
        if r and r["s"] == self.stagione and self.utente in r["club"]:
            return r["club"][self.utente], not r.get("tardi")
        if self.fase == "esonerato":
            return None, False
        # salvataggio di prima, già in estate: i voti si possono dare lo stesso, ma i valori di prima non ci sono più
        self.resoconto = {**self._fa_resoconto([self.utente]), "tardi": True}
        return self.resoconto["club"][self.utente], False

    def _posti_modulo(self, s):
        """(modulo che il tecnico di un club userebbe adesso, i suoi posti, la formazione se è il club dell'utente)."""
        f = self._formazione(s.numero) if s.numero == self.utente else None
        modulo = f.modulo if f else self._stile(s.tecnico).modulo
        return modulo, mp.MODULI_MOTORE[modulo], f

    def _valori_posti(self, g, stima=None):
        """{posizione: quanto vale lì secondo l'utente}: un portiere solo in porta, gli altri mai."""
        sc = mp.scheda_di(g, DATI)
        delta = (self.stima(g)[0] if stima is None else stima) - sc.livello
        posti = ("POR",) if sc.posizione == "POR" else [p for p in NOMI_POSIZIONI if p != "POR"]
        return {p: sc.valore_in(p) + delta for p in posti}

    def _incedibili(self, voci):
        """LEG151: [{id, tecnico, analista}] dal più importante. voci: la pagella del club dell'utente."""
        u = self.u
        rosa = [g for g in u.rosa if not g.ritirato and not sp.chiede(g)]
        esito = {}
        z = {x["id"]: x["z"].get("analista") for x in voci["giocatori"]} if voci else {}
        scelti = []
        for g in rosa:
            if z.get(g.id) is not None:
                perche = consigli.dell_analista(z[g.id], g.eta, g.ruolo == "Portiere", g.stipendio, self.stipendio_indicativo(g))
                if perche:
                    scelti.append((z[g.id], g.id, perche))
        for x, i, perche in sorted(scelti, reverse=True)[:consigli.INCEDIBILI]:
            esito[i] = {"id": i, "tecnico": None, "analista": perche, "punti": x}
        if u.tecnico is not None and len(u.rosa) >= 11:
            posti = self._posti_modulo(u)[1]
            valori = {g.id: self._valori_posti(g) for g in u.rosa}
            tutti = consigli.undici(list(valori.values()), posti)[0]
            livelli = self._livelli_posti()
            giovani, scelti = self._stile(u.tecnico).giovani, []
            for g in rosa:
                perdita = tutti - consigli.undici([v for i, v in valori.items() if i != g.id], posti)[0]
                stima = self.stima(g)[0]
                domani = self.futuro(g, stima)["probabile"]
                t = consigli.del_tecnico(perdita, domani - stima, domani - livelli[g.posizione][0], giovani, g.eta,
                                         g.ruolo == "Portiere")
                if t:
                    scelti.append((t[0], g.id, t[1]))
            for x, i, perche in sorted(scelti, reverse=True)[:consigli.INCEDIBILI]:
                d = esito.setdefault(i, {"id": i, "analista": None, "punti": 0.0})
                d["tecnico"], d["punti"] = perche, d["punti"] + x / 4
        return sorted(esito.values(), key=lambda d: (-(d["tecnico"] is not None and d["analista"] is not None), -d["punti"], d["id"]))

    def vista_resoconto(self):
        """LEG150-LEG151: pagelle, incedibili e quanto è cresciuto o calato ognuno. None fuori dall'estate."""
        voci, cresciuti = self._resoconto()
        if voci is None:
            return None
        u, pagelle, andamento = self.u, [], []
        for x in voci["giocatori"]:
            g = self.per_id.get(x["id"])
            if g is None:
                continue
            dove = "ritirato" if g.ritirato else None if g.squadra == self.utente else "altrove"
            base = {**self.breve(g), "dove": dove, "pres": x["pres"], "gol": x["gol"], "ass": x["assist"], "voto": x["voto"]}
            if x["z"]:
                pagelle.append({**base, "z": x["z"], "perche": x["perche"], "posto": x["posto"],
                                "tecnico": consigli.voto(x["z"]["tecnico"]) if "tecnico" in x["z"] else None,
                                "analista": consigli.voto(x["z"]["analista"]) if "analista" in x["z"] else None})
            if cresciuti:
                andamento.append({**base, "diff": round(g.valore - x["valore"], 1)})
        pagelle.sort(key=lambda d: (-statistics.fmean(d["z"].values()), d["id"]))
        migliori = {chi: [d["id"] for d in sorted((d for d in pagelle if chi in d["z"]), key=lambda d: -d["z"][chi])
                          if d[chi] > consigli.VOTO_MEDIO][:consigli.MIGLIORI] for chi in ("tecnico", "analista")}
        for d in pagelle:
            del d["z"]
        andamento.sort(key=lambda d: (d["dove"] == "ritirato", -d["diff"], -d["stima"], d["id"]))
        incedibili = []
        for d in self._incedibili(voci) if self.fase != "esonerato" else ():
            g = self.per_id[d["id"]]
            voce = next((x for x in voci["giocatori"] if x["id"] == g.id), None)
            incedibili.append({**self.breve(g), "per_tecnico": d["tecnico"], "per_analista": d["analista"],
                               "scade": g.id in self.in_scadenza, "mercato": round(self.stipendio_indicativo(g), 2),
                               "posto": voce["posto"] if voce else None})
        t = voci["tecnico"]
        return {"stagione": self.stagione, "tecnico": t[1] if t else None, "analista": voci["analista"][1] if voci["analista"] else None,
                "tecnico_ora": u.tecnico.nome if u.tecnico is not None else None,
                "pagelle": pagelle, "migliori": migliori, "incedibili": incedibili, "andamento": andamento}

    # ------------------------------------------------------------ consigli del tecnico per l'estate (LEG152-LEG153)
    def _livelli_posti(self):
        """Per ogni posizione il titolare medio della lega, secondo l'utente: {posizione: (valore, [Giocatori])}."""
        chi = {}
        for s in self.squadre:
            if len(s.rosa) < 11:
                continue
            posti = mp.MODULI_MOTORE[self._stile(s.tecnico).modulo]
            valori = [self._valori_posti(g) for g in s.rosa]
            for j, i in consigli.undici(valori, posti)[1].items():
                chi.setdefault(posti[j], []).append((valori[i][posti[j]], s.rosa[i]))
        tutti = [v for x in chi.values() for v, _ in x]
        media = statistics.fmean(tutti) if tutti else 70.0
        return {p: (statistics.fmean(v for v, _ in chi[p]) if len(chi.get(p, ())) >= 3 else media,
                    [g for _, g in chi.get(p, ())]) for p in NOMI_POSIZIONI}

    def _doti_di(self, g):
        """Le capacità di un giocatore adesso, come nella sua scheda, senza guardare quanto lo si conosce."""
        sc = mp.scheda_di(g, DATI)
        delta = self.stima(g)[0] - sc.livello
        return {k: v + delta for k, v in sc.cap.items()}

    def _scelta_al_draft(self):
        """Il numero della prossima scelta dell'utente al draft dell'estate, e quanti sono già stati scelti."""
        if self.fase == "draft":
            d = self.draft
            return next((k + 1 for k in range(d["indice"], len(d["turni"])) if d["turni"][k] == self.utente), None), d["indice"]
        n, dal_fondo = len(self.squadre), {s.numero: k + 1 for k, s in enumerate(reversed(self.ultima_classifica or []))}
        numeri = [(x.giro - 1) * n + dal_fondo.get(x.origine, n) for x in self.u.scelte if x.anno == self.stagione]
        return min(numeri, default=None), 0

    def _candidati_consigli(self, canale):
        """I giocatori che si possono prendere da una strada: [(giocatore, notizie da aggiungere)]. Degli svincolati la
        cifra si guarda dopo, solo per quelli che interessano."""
        u, spazio = self.u, self.spazio()
        if canale == consigli.RINNOVO:
            esito = []
            for id_ in self.in_scadenza:
                g = self.per_id[id_]
                scelta = next((x for x in self.scelte_rinnovo(g) if x.get("entra", True)), None)
                if scelta and self.decisioni.get(id_, "libera") == "libera":
                    esito.append((g, {"chiede_cifra": scelta["stipendio"], "per_anni": scelta["anni"]}))
            return esito
        if canale == consigli.DRAFT:
            classe = self.candidati.rimasti() if self.fase == "draft" else self.prossima_classe or []
            numero, gia = self._scelta_al_draft()
            if numero is None:
                return []
            esito = []
            for k, g in enumerate(sorted(classe, key=cn.chiave_pubblica)):
                previsto = gia + k + 1
                if numero - consigli.ANTICIPO_DRAFT <= previsto <= numero + consigli.RITARDO_DRAFT:
                    esito.append((g, {"previsto": previsto, "scelta": numero}))
            return esito
        if canale == consigli.SCAMBIO:
            fissi = {d["id"] for d in self._incedibili(self._resoconto()[0])}
            cedibili = sorted((g.stipendio for g in u.rosa if g.id not in fissi and not g.bloccato and g.anni > 0), reverse=True)
            massimo = max(0.0, spazio) + sum(cedibili[:2])
            esito = []
            for s in self.ai():
                primi = {g.id for g in sorted(s.rosa, key=cn.chiave_pubblica)[:consigli.STELLE_VIETATE]}
                esito += [(g, {}) for g in s.rosa if not g.bloccato and g.anni > 0 and g.stipendio <= massimo
                          and (sp.chiede(g) or g.id not in primi)]
            return esito
        chiuso = self.fase == "completamento"
        return [(g, {"tuo": g.ex_squadra == self.utente}) for g in self.liberi if not g.ritirato
                and not (self.fase == "svincolati" and g.id in self.offerte)
                and (chiuso or g.ex_squadra != self.utente or not sp.rifiuta(g))]

    def _chiave_pareri(self):
        """Un numero che cambia quando resoconto o consigli possono essere cambiati: la pagina li richiede solo allora."""
        u, d = self.u, self.draft if self.fase == "draft" else None
        parti = (self.seme, self.stagione, self.fase, self.utente, u.tecnico.id if u.tecnico is not None else None,
                 sorted((g.id, round(g.stipendio, 2), g.anni) for g in u.rosa), len(u.scelte), sorted(self.decisioni.items()),
                 sorted(self.offerte.items()), self.incarichi, len(self.liberi), d["indice"] if d else None)
        return zlib.crc32(repr(parti).encode())

    def vista_consigli(self, nomi=True):
        """LEG152-LEG153: che cosa serve secondo il tecnico, che tipo di giocatore e chi. None fuori dall'estate.
        Senza nomi si dicono solo i ruoli: è la parte svelta, quella che si legge sulla riga chiusa."""
        u = self.u
        if self.fase not in consigli.CANALI or u.tecnico is None:
            return None
        a = self._stile(u.tecnico)
        modulo, posti, f = self._posti_modulo(u)
        fuori = {i for i in self.in_scadenza if self.decisioni.get(i, "libera") == "libera"}
        rosa = [g for g in u.rosa if g.id not in fuori]
        valori = [self._valori_posti(g) for g in rosa]
        livelli = self._livelli_posti()
        ideali = {p: v + consigli.PIU_DI_UN_TITOLARE for p, (v, _) in livelli.items()}
        serve = consigli.bisogni(valori, posti, ideali)
        risposta = {"tecnico": u.tecnico.nome, "modulo": modulo, "scadono": len(fuori),
                    "eta": "giovani" if a.giovani >= consigli.VUOLE_GIOVANI else "esperti" if a.giovani <= consigli.VUOLE_ESPERTI else None,
                    "rosa_piena": len(u.rosa) >= ROSA_MASSIMA}
        if not nomi:
            return {**risposta, "bisogni": [{"pos": p, "nome": NOMI_POSIZIONI[p]} for p, _ in serve]}
        in_campo = consigli.undici(valori, posti)[1]
        compiti_ora = {sc.id: cm.id if hasattr(cm, "id") else cm for sc, _, _, _, cm, _ in f.titolari} if f else {}
        strade = {k: self._candidati_consigli(k) for k in consigli.CANALI[self.fase]} if serve else {}
        esito, chieste, usati, valori_ora = [], [], set(), list(valori)
        for posto, _ in serve:
            miei = sorted(((valori[i][posto], rosa[i]) for j, i in in_campo.items() if posti[j] == posto), key=lambda x: x[0])
            oggi = miei[0] if miei else None
            medie = {d: DATI.medie_tendenze.get(posto, {}).get(t, 50.0) for d, t in mp.DIM_TAT.items()}
            compito = consigli.compito_voluto(posto, a, DATI.compiti, medie, {compiti_ora.get(g.id) for _, g in miei[1:]})
            titolari = [self._doti_di(g) for g in livelli[posto][1]]
            capacita = [k for k in (compito.capacita if compito else ()) if k in CAPACITA]
            lega = {}
            for k in capacita:
                x = [t[k] for t in titolari if k in t]
                lega[k] = (statistics.fmean(x), statistics.pstdev(x)) if len(x) >= 3 else (livelli[posto][0], 6.0)
            mie = [self._doti_di(g) for _, g in miei]
            doti = consigli.doti(capacita, {k: statistics.fmean(m.get(k, 50.0) for m in mie) if mie else None for k in capacita},
                                 lega, gia=chieste)
            chieste += doti
            nomi = []
            for strada, quanti in consigli.CANALI[self.fase].items():
                nomi += self._nomi_per(posto, strada, quanti, strade[strada], a, posti, valori_ora, livelli[posto][0], lega, doti, usati)
            esito.append({"pos": posto, "nome": NOMI_POSIZIONI[posto], "compito": COMPITI.get(compito.id) if compito else None,
                          "doti": [CAPACITA[k] for k in doti],
                          "oggi": {"id": oggi[1].id, "nome": oggi[1].nome, "stima": round(oggi[0])} if oggi else None, "nomi": nomi})
            valori_ora.append({posto: ideali[posto]})
        return {**risposta, "bisogni": esito}

    def _nomi_per(self, posto, strada, quanti, candidati, a, posti, valori, livello, lega, doti, usati):
        """LEG153: i nomi di una strada per un posto, dal più interessante per il tecnico."""
        base, provati = consigli.undici(valori, posti)[0], []
        for g, note in candidati:
            sc = mp.scheda_di(g, DATI)
            if g.id in usati or posto != sc.posizione and posto not in sc.secondarie:
                continue
            stima, _, conosce = self.stima(g)
            if strada == consigli.DRAFT:   # un giovane del draft si guarda tra qualche stagione
                stima = self.futuro(g, stima)["probabile"]
            provati.append((sc.valore_in(posto) - sc.livello + stima, conosce, g, note))
        provati.sort(key=lambda x: (-x[0], x[2].id))
        spazio = self.spazio() - (sum(self.offerte.values()) if self.fase == "svincolati" else 0.0)
        scelti, visti = [], 0
        for v, conosce, g, note in provati:
            if strada == consigli.SVINCOLATO:   # costa di più di quello che resta nel tetto?
                cifra = mercato.MINIMO if self.fase == "completamento" else round(self.stipendio_indicativo(g), 2)
                if self.fase != "completamento" and cifra > spazio + 1e-9:
                    continue
                note = {**note, "chiede_cifra": cifra}
            visti += 1
            if visti > consigli.DA_VAGLIARE:
                break
            v += _caso(self.seme, "consiglio", self.stagione, a.id, g.id).gauss(
                0, consigli.ERRORE_NOMI * (1.3 - a.comp["analisi"] / 100))
            guadagno = consigli.undici([*valori, {posto: v}], posti)[0] - base
            if strada != consigli.DRAFT and guadagno < consigli.NOME_MINIMO:
                continue
            sopra, buone = 0.0, []
            if conosce >= SOGLIA_CAPACITA and doti:
                sue = self._doti_di(g)
                attese = v - livello   # le doti di un titolare del suo livello
                scarti = {k: sue.get(k, 0.0) - lega[k][0] - attese for k in doti}
                sopra = statistics.fmean(scarti.values())
                buone = [CAPACITA[k] for k in doti if sue.get(k, 0.0) >= lega[k][0] + consigli.DOTE_BUONA]
            scelti.append((consigli.interesse(guadagno, sopra, g.eta, a.giovani), g, note, buone))
        scelti.sort(key=lambda x: (-x[0], x[1].id))
        esito, sentiti = [], 0
        for _, g, note, buone in scelti:
            if len(esito) == quanti:
                break
            if strada == consigli.SCAMBIO and self.fase == "scambi":
                sentiti += 1
                if sentiti > consigli.DA_CHIEDERE:
                    break
                if not self._si_puo_chiedere(g):
                    continue
            usati.add(g.id)
            esito.append({**self.breve(g), "strada": strada, "buone": buone, **note,
                          "club_nome": self.nome(g.squadra) if g.squadra is not None else None})
        return esito

    _prezzi_chiesti = {}   # non si salva

    def _si_puo_chiedere(self, g):
        """Il suo club ha un prezzo per lui (come «Che cosa volete per lui?»)? Si ricorda finché le rose sono quelle."""
        chiave = (self.stagione, tuple(sorted(x.id for x in self.u.rosa)), len(self.u.scelte), round(cassa_.disponibile(self.u), 2))
        if self._prezzi_chiesti.get("chiave") != chiave:
            self._prezzi_chiesti = {"chiave": chiave}
        if g.id not in self._prezzi_chiesti:
            self._prezzi_chiesti[g.id] = bool(self.chiedi_prezzo(g.id)["richieste"])
        return self._prezzi_chiesti[g.id]

    # ------------------------------------------------------------ classifica di forza e corsa al premio (LEG154-LEG155)
    def _uscita_graduatorie(self, nome):
        """Una uscita: l'ordine dei club e i primi della corsa al giocatore dell'anno."""
        c = self.campionato
        n = len(self.squadre)
        rose = [scambi.undici(s.rosa, {g.id: cn.pubblico(g) for g in s.rosa})[0] + sd.effetto_tecnico(s, self.regole)
                for s in self.squadre]
        giocate = [c.vinte[i] + c.pari[i] + c.perse[i] for i in range(n)] if c is not None else [0] * n
        diff = list(c.diff) if c is not None else [0] * n
        r = self.graduatorie
        prima = r["prima"] if r and r["s"] == self.stagione else None
        forza = graduatorie.ordine(graduatorie.punti_forza(rose, diff, giocate, prima))
        corsa = []
        if c is not None and c.numero_giornata:
            minimo = PREMI_MINUTI * c.numero_giornata * 90
            voti = []
            for gid, p in c.giocatori.items():
                g = self.per_id.get(gid)
                if g is not None and p["voti"] and p.get("squadra") is not None and p["minuti"] >= minimo:
                    voti.append((-round(statistics.fmean(p["voti"]), 2), -p["minuti"], gid, p))
            for v, _, gid, p in sorted(voti, key=lambda x: x[:3])[:graduatorie.CORSA]:
                corsa.append([gid, p["squadra"], -v, p["presenze"], p["gol"], p["assist"]])
        return {"nome": nome, "g": c.numero_giornata if c is not None else 0, "forza": forza, "corsa": corsa}, [diff, giocate]

    def _nuova_uscita(self, nome, apre=False):
        """Aggiunge un'uscita alla stagione. apre: la prima, prima del campionato."""
        uscita, conti = self._uscita_graduatorie(nome)
        if apre or not self.graduatorie or self.graduatorie["s"] != self.stagione:
            self.graduatorie = {"s": self.stagione, "uscite": [], "prima": None}
        r = self.graduatorie
        r["uscite"].append(uscita)
        r["prima"] = conti
        self._nuovo_previsto(nome, self.prossima_classe, uscita["forza"])   # LEG178
        if len(r["uscite"]) > 1 or not apre:
            posto = uscita["forza"].index(self.utente) + 1
            corsa = uscita["corsa"]
            self.notizia(f"Classifica di forza di {nome}: prima {self.nome(uscita['forza'][0])}, tu sei {posto}°."
                         + (f" Nella corsa al giocatore dell'anno guida {self.per_id[corsa[0][0]].nome}"
                            f" ({self.nome(corsa[0][1])})." if corsa else ""), "lega")

    # ------------------------------------------------------------ draft previsto (LEG178)
    def _previsto(self, nome, classe, forza=None, turni=None):
        """Il primo giro del prossimo draft secondo gli esperti: [[club che sceglie, club di origine, giovane]]. turni: l'ordine
        vero, [(club, origine)]; prima che si conosca vale il campionato di adesso, o la classifica di forza se non è
        cominciato. Per il club dell'utente voci non ce ne sono: conta solo la stima pubblica."""
        if turni is None:
            c = self.campionato
            ordine = (c.classifica_finale or c.classifica_parziale()) if c is not None and c.numero_giornata else forza
            di_chi = scambi.proprietari(self.squadre, self.stagione)
            turni = [(di_chi.get((n, 1), self.squadre[n]).numero, n) for n in reversed(ordine)]
        voti = {g.id: _caso(self.seme, "previsto", self.stagione, g.id).gauss(0, graduatorie.ERRORE_ANNO)
                + _caso(self.seme, "previsto", self.stagione, nome, g.id).gauss(0, graduatorie.ERRORE_USCITA)
                - cn.chiave_pubblica(g) for g in classe}
        club, bisogni = {}, {}

        def voce(n, g):
            if n == self.utente:
                return None
            c = self.squadre[n].conoscenza
            z = c.scarti.get(g.id)   # il giudizio vero, se il club lo ha già; se no uno inventato, senza toccare il caso
            if z is None:
                z = _caso(self.seme, "voci", n, g.id).gauss(0, 1)
            return g.valore + z * c.deviazione(g) + 0.5 * g.margine

        def mancanza(n, g, presi):
            chiave = (n, len(presi), g.ruolo, g.posizione, *g.secondarie)
            if chiave not in bisogni:
                if (n, len(presi)) not in club:
                    s = copy.copy(self.squadre[n])
                    s.rosa = list(s.rosa) + list(presi)
                    club[n, len(presi)] = s, s.copertura()
                s, copertura = club[n, len(presi)]
                bisogni[chiave] = sd.mancanza(s, g, self.regole, copertura)
            return bisogni[chiave]

        scelti = graduatorie.draft_previsto([n for n, _ in turni], classe, voti, voce, mancanza)
        return [[n, origine, gid] for (n, origine), gid in zip(turni, scelti)]

    def _nuovo_previsto(self, nome, classe, forza=None, turni=None):
        """Una uscita del draft previsto; restano l'ultima e quella di prima."""
        if not classe:
            return
        p = self.previsto
        if not p or p["s"] != self.stagione:
            p = self.previsto = {"s": self.stagione, "uscite": []}
        scelte = self._previsto(nome, classe, forza, turni)
        prima = p["uscite"][-1]["scelte"] if p["uscite"] else None
        p["uscite"] = p["uscite"][-1:] + [{"nome": nome, "scelte": scelte}]
        if scelte and (prima is None or prima[0][2] != scelte[0][2]):
            g = self.per_id[scelte[0][2]]
            self.notizia(f"Draft previsto di {nome}: alla prima scelta {g.nome} ({g.posizione}, {g.eta} anni), "
                         f"a {self.nome(scelte[0][0])}." if prima is not None else
                         f"È uscito il draft previsto: alla prima scelta {g.nome} ({g.posizione}, {g.eta} anni), "
                         f"a {self.nome(scelte[0][0])}.", "draft")

    @staticmethod
    def _confronto_previsto(d):
        """Di un draft con la previsione: quante scelte del primo giro erano giuste e quanti dei previsti sono usciti lì."""
        vere = [gid for _, _, gid in d["scelte"][:len(d["previsto"])]]
        return {"stagione": d.get("stagione"), "quante": len(d["previsto"]), "fatte": len(vere),
                "giuste": sum(a == b for a, b in zip(vere, d["previsto"])), "nel_giro": len(set(vere) & set(d["previsto"]))}

    def _ultimo_previsto(self):
        """L'uscita da mostrare; con un salvataggio di prima, a stagione in corso, una fatta adesso (non si salva)."""
        p = self.previsto
        if p and p["s"] == self.stagione and p["uscite"]:
            return p["uscite"]
        r = self.graduatorie
        forza = r["uscite"][-1]["forza"] if r and r["s"] == self.stagione and r["uscite"] else None
        c = self.campionato
        if not self.prossima_classe or (forza is None and (c is None or not c.numero_giornata)):
            return []
        return [{"nome": "oggi", "scelte": self._previsto("oggi", self.prossima_classe, forza)}]

    def vista_previsto(self):
        """LEG178: l'ultima uscita, con chi sale e chi scende; durante e dopo il draft anche chi è stato scelto davvero."""
        uscite, d = self._ultimo_previsto(), self.draft
        if d is None or d["tipo"] != "annuale" or not d.get("previsto") or d.get("stagione", self.stagione) != self.stagione:
            d = None
        scorso = next((x for x in reversed(self.archivio_draft) if x.get("previsto") and x is not d), None)
        righe = []
        if uscite:
            ids = [x[2] for x in uscite[-1]["scelte"]]
            mosse = graduatorie.mosse(ids, [x[2] for x in uscite[-2]["scelte"]] if len(uscite) > 1 else None)
            for k, (club, origine, gid) in enumerate(uscite[-1]["scelte"]):
                if d is not None:
                    club = d["turni"][k]   # dopo uno scambio la scelta è di un altro
                g = self.per_id[gid]
                r = {"k": k + 1, "club": club, "nome_club": self.nome(club), "colori": self.club[club]["colori"],
                     "da": self.nome(origine) if origine != club else None, "id": gid, "nome": g.nome, "pos": g.posizione,
                     "eta": g.eta, "mossa": mosse.get(gid), "nuovo": gid in mosse and mosse[gid] is None}
                if d is not None and k < len(d["scelte"]):
                    x = self.per_id.get(d["scelte"][k][2])
                    r["vero"] = [x.id, x.nome, x.posizione] if x is not None else ["", "nessuno", ""]
                righe.append(r)
        return {"nome": uscite[-1]["nome"] if uscite else None, "righe": righe, "definitivo": d is not None,
                "esito": self._confronto_previsto(d) if d is not None and d["scelte"] else None,
                "scorso": self._confronto_previsto(scorso) if scorso is not None else None}

    def vista_graduatorie(self):
        """LEG154-LEG155: l'ultima uscita, con chi sale e chi scende, e tutte quelle di prima."""
        r = self.graduatorie
        c = self.campionato
        uscite = r["uscite"] if r and r["s"] == self.stagione else []
        if not uscite:
            if c is None or not c.numero_giornata or c.finito:
                return {"stagione": self.stagione, "uscite": [], "forza": [], "corsa": []}
            uscite = [self._uscita_graduatorie("oggi")[0]]   # salvataggio di prima, a stagione in corso
        ora, prima = uscite[-1], uscite[-2] if len(uscite) > 1 else None
        mosse = graduatorie.mosse(ora["forza"], prima["forza"] if prima else None)
        classifica = {n: k + 1 for k, n in enumerate(c.classifica_parziale())} if c is not None and c.numero_giornata else {}
        forza = [{"n": n, "nome": self.nome(n), "colori": self.club[n]["colori"], "mossa": mosse.get(n),
                  "classifica": classifica.get(n), "storia": [x["forza"].index(n) + 1 for x in uscite]} for n in ora["forza"]]
        mosse = graduatorie.mosse([x[0] for x in ora["corsa"]], [x[0] for x in prima["corsa"]] if prima and prima["corsa"] else None)
        corsa = []
        for gid, club, voto, pres, gol, assist in ora["corsa"]:
            g = self.per_id[gid]
            corsa.append({"id": gid, "nome": g.nome, "pos": g.posizione, "club": self.nome(club), "club_n": club, "voto": voto,
                          "pres": pres, "gol": gol, "assist": assist, "mossa": mosse.get(gid), "nuovo": gid in mosse and mosse[gid] is None})
        return {"stagione": self.stagione, "uscite": [x["nome"] for x in uscite], "forza": forza, "corsa": corsa,
                "finita": bool(c is not None and c.finito)}

    # ------------------------------------------------------------ allenamento (LEG87-LEG90)
    FASI_SENZA_ALLENAMENTO = ("tecnico_iniziale", "staff_iniziale", "draft_iniziale", "esonerato", "fine_carriera")

    def allenamento_vista(self):
        u = self.u
        a = self._allenatore_in_campo(self.utente)
        piani = []
        for gid, p in u.piani.items():
            g = self.per_id[gid]
            piani.append({"id": gid, "nome": g.nome, "pos": g.posizione, "eta": g.eta, "tipo": p["tipo"],
                          "tipo_nome": allenamento.NOMI_TIPI[p["tipo"]], "verso": p["pos"],
                          "fatto": min(99, round(100 * p["fatto"] / allenamento.SOGLIA_POSIZIONE))
                          if p["tipo"] == "posizione" else None})
        candidati = []
        for g in sorted(u.rosa, key=lambda g: (g.eta, g.nome)):
            tipi = allenamento.ammessi(g)
            if not tipi:
                continue
            nuove = sorted(allenamento.posizioni_nuove(g), key=lambda p: -g.scarti.get(p, -99))[:3]
            candidati.append({"id": g.id, "nome": g.nome, "pos": g.posizione, "eta": g.eta, "tipi": tipi,
                              "posizioni": [[p, round(g.scarti.get(p, -99)), round(g.scarti.get(p, -99)) + 4]
                                            for p in nuove]})
        d = {"posti": allenamento.POSTI, "piani": piani, "candidati": candidati,
             "intensita": getattr(u, "intensita", "normale") or "normale",   # LEG107
             "intensita_si_cambia": self.fase in self.FASI_INTENSITA}
        if a is not None:
            d["tecnico"] = {"sviluppo": a.comp["sviluppo"], "ins_tecnico": a.comp["ins_tecnico"],
                            "fattore": round(allenamento.insegnamento(a), 2),
                            "preparazione": round(mp.preparazione(a, staff.profilo(u)))}
        return d

    FASI_INTENSITA = ("pre_stagione", "meta_stagione")   # LEG107: si sceglie in pre-stagione e a metà

    def scegli_intensita(self, intensita):
        if self.fase not in self.FASI_INTENSITA:
            raise ValueError("L'intensità si sceglie in pre-stagione e a metà stagione")
        if intensita not in mp.INTENSITA:
            raise ValueError("Intensità sconosciuta")
        self.u.intensita = intensita
        if self.per_motore is not None:
            self.per_motore[self.utente].update(intensita=intensita, intensita_auto=False)
        self.notizia(f"Allenamenti: intensità {intensita} fino alla prossima scelta.", "utente")

    def _aggiorna_piani(self):
        if self.per_motore is not None and (self.campionato is None or not self.campionato.finito):
            self.per_motore[self.utente]["piani"] = allenamento.per_motore(self.u)

    def assegna_piano(self, id_, tipo, pos=None):
        if self.fase in self.FASI_SENZA_ALLENAMENTO:
            raise ValueError("Ora non si possono dare piani di allenamento")
        g = self.per_id[id_]
        allenamento.assegna(self.u, g, tipo, pos)
        self._aggiorna_piani()

    def togli_piano(self, id_):
        if self.fase in self.FASI_SENZA_ALLENAMENTO:
            raise ValueError("Ora non si possono cambiare i piani")
        allenamento.togli(self.u, id_)
        self._aggiorna_piani()

    def piani_automatici(self):
        """Come i club del computer, con il giudizio dell'utente (senza errore)."""
        if self.fase in self.FASI_SENZA_ALLENAMENTO:
            raise ValueError("Ora non si possono dare piani di allenamento")
        allenamento.scegli(self.u, self.caso_allenamento, competenza=1.0)
        self._aggiorna_piani()

    def staff_liberi(self):
        return {r: [self.vista_staff(p) for p in sorted(self.mercato_staff.liberi(r), key=lambda p: -p.indice)]
                for r in staff.ruoli_presenti(self.mercato_staff)}

    # ------------------------------------------------------------ draft (LEG07, LEG09)
    def _inizia_draft_iniziale(self):
        if not self.iniziali_osservati:   # LEG96: gli osservatori del computer lavorano con lo staff scelto
            cn.osservatori_iniziali(self.ai(), self.bacino_iniziale)
            self.iniziali_osservati = True
        turni = []
        for giro in range(self.regole.rosa):
            turni += [s.numero for s in (self.ordine if giro % 2 == 0 else self.ordine[::-1])]
        self.candidati = sd.Candidati(self.bacino_iniziale, sd.chiave_candidati(self.regole))
        self.draft = {"tipo": "iniziale", "turni": turni, "indice": 0, "scelte": [], "avviato": False}
        self.fase = "draft_iniziale"

    def _posti(self, s):
        return self.regole.rosa - len(s.rosa) if self.draft["tipo"] == "iniziale" else None

    def _registra_scelta(self, s, g):
        d = self.draft
        d["scelte"].append((d["indice"] + 1, s.numero, g.id if g else None))
        if g is not None and d["tipo"] == "annuale":
            fatte = sum(1 for x in d["scelte"] if x[2])
            mercato.contratto_esordiente(g, s, fatte, len(d["turni"]))
            if s.numero == self.utente:
                self.scelti_draft.append(g.id)   # LEG176: può ancora rinunciare a lui
        origine = d.get("origini", d["turni"])[d["indice"]]
        if g is not None and (s.numero == self.utente or d["indice"] < len(self.squadre) or origine != s.numero):
            chi = "Hai scelto" if s.numero == self.utente else f"{self.nome(s.numero)} sceglie"
            di = f" con la scelta di {self.nome(origine)}" if origine != s.numero else ""
            self.notizia(f"Draft, scelta {d['indice'] + 1}: {chi}{di} {g.nome} ({g.posizione}, {g.eta} anni).",
                         "utente" if s.numero == self.utente else "draft")
        d["indice"] += 1
        if d["tipo"] == "annuale":
            scambi.nel_draft(self.squadre, d["origini"], d["indice"], self.stagione)   # LEG171

    def _tocca_utente(self):
        d = self.draft
        return d["indice"] < len(d["turni"]) and d["turni"][d["indice"]] == self.utente

    def _nel_draft(self):
        if self.fase not in ("draft_iniziale", "draft"):
            raise ValueError("Non c'è un draft in corso")
        if not self.draft.get("avviato", True):
            raise ValueError("Il draft non è ancora cominciato")

    def _scelta_computer(self):
        d = self.draft
        s = self.squadre[d["turni"][d["indice"]]]
        g = sd.scelta(s, self.candidati, self.regole, self.rnd, self._posti(s))
        self._registra_scelta(s, g)

    def _controlla_fine_draft(self):
        if self.draft["indice"] >= len(self.draft["turni"]):
            self._fine_draft()

    def avvia_draft(self):
        """LEG122: l'ordine si vede prima; il draft comincia quando l'utente lo avvia."""
        if self.fase not in ("draft_iniziale", "draft"):
            raise ValueError("Non c'è un draft da cominciare")
        if self.draft.get("avviato", True):
            raise ValueError("Il draft è già cominciato")
        self._comincia_draft()

    def _comincia_draft(self):
        if self._provini_aperti():   # LEG177: i provini dei club del computer, e quelli che l'utente non ha usato
            classe, s = self.candidati.rimasti(), self._provini()
            cn.provini(self.ai(), classe, self.draft["turni"], len(self.squadre), sd.priorita_osservatori(self.squadre, self.regole))
            if len(s["fatti"]) < cn.INVITI:
                self.provini_staff()
        self.draft["avviato"] = True

    def avanza_draft(self, modo="una"):
        """LEG123: le scelte del computer una alla volta ('una') o fino al turno dell'utente ('fino_a_me')."""
        self._nel_draft()
        if self._tocca_utente():
            raise ValueError("Tocca a te")
        self._scelta_computer()
        if modo == "fino_a_me":
            d = self.draft
            while d["indice"] < len(d["turni"]) and not self._tocca_utente():
                self._scelta_computer()
        self._controlla_fine_draft()

    def _avanza_draft(self):   # salvataggi e prove di prima della LEG123: il computer sceglie fino all'utente
        d = self.draft
        while d["indice"] < len(d["turni"]) and not self._tocca_utente():
            self._scelta_computer()
        self._controlla_fine_draft()

    def tabellone_draft(self, indice=None):
        """Ordine e scelte del draft in corso o dell'ultimo concluso (indice: uno dell'archivio, dal più recente)."""
        if indice is not None:
            d = self.archivio_draft[-1 - int(indice)]
        elif self.draft is not None:
            d = self.draft
        elif self.archivio_draft:
            d = self.archivio_draft[-1]
        else:
            return None
        origini = d.get("origini", d["turni"])
        fatte = {k: (club, gid) for k, club, gid in d["scelte"]}
        righe = []
        for k, club in enumerate(d["turni"], start=1):
            r = {"k": k, "club": club, "origine": origini[k - 1] if origini[k - 1] != club else None}
            if k in fatte:
                gid = fatte[k][1]
                g = self.per_id.get(gid) if gid else None
                r["fatta"] = True
                if g is not None:
                    r.update(id=g.id, nome=g.nome, pos=g.posizione, ruolo=g.ruolo, eta=g.eta)
            righe.append(r)
        return {"tipo": d["tipo"], "stagione": d.get("stagione", self.stagione), "squadre": len(self.squadre),
                "indice": d["indice"], "avviato": d.get("avviato", True), "utente": self.utente,
                "club": [self.nome(s.numero) for s in self.squadre], "scelte": righe,
                "archivio": len(self.archivio_draft)}

    def ruoli_ammessi(self):
        return sd.ruoli_ammessi(self.u, self.regole, self._posti(self.u))

    def scegli_giocatore(self, id_):
        self._nel_draft()
        if self.draft["turni"][self.draft["indice"]] != self.utente:
            raise ValueError("Non tocca a te")
        g = self.per_id.get(id_)
        disponibili = self.candidati.per_posizione.get(g.posizione, []) if g else []
        if g is None or g.id in self.candidati.presi or g not in disponibili:
            raise ValueError("Giocatore non disponibile")
        if g.ruolo not in self.ruoli_ammessi():
            raise ValueError(f"Ruolo non ammesso ora: {g.ruolo}")
        self.candidati.presi.add(g.id)
        g.squadra = self.utente
        self.u.rosa.append(g)
        self._registra_scelta(self.u, g)
        self._controlla_fine_draft()

    def scelta_automatica(self):
        """La scelta che farebbe il computer con la conoscenza del club dell'utente."""
        self._nel_draft()
        if self.draft["turni"][self.draft["indice"]] != self.utente:
            raise ValueError("Non tocca a te")
        g = sd.scelta(self.u, self.candidati, self.regole, self.rnd, self._posti(self.u))
        self._registra_scelta(self.u, g)
        self._controlla_fine_draft()

    def completa_draft(self):
        if self.fase in ("draft_iniziale", "draft") and not self.draft.get("avviato", True):
            self._comincia_draft()
        while self.fase in ("draft_iniziale", "draft"):
            if self._tocca_utente():
                self.scelta_automatica()
            else:
                self.avanza_draft("fino_a_me")

    def _fine_draft(self):
        self.draft["stagione"] = self.stagione
        self.archivio_draft.append(self.draft)
        if self.draft["tipo"] == "iniziale":
            self.liberi = self.candidati.rimasti()
            mercato.contratti_iniziali(self.squadre, self.rnd)
            self.tetto = self._nuovo_tetto()
            self.candidati = None
            for s in self.squadre:   # LEG94, LEG161: le scelte dei primi draft annuali
                s.scelte = scambi.nuove_scelte(s.numero, self.regole.giri_annuali, self.stagione)
            self._prepara_stagione()
        else:
            self.liberi += self.candidati.rimasti()
            self.candidati = None
            scambi.rinnova_scelte(self.squadre, self.regole.giri_annuali, self.stagione)   # LEG161
            prima, self.fase = self.finestra_scambi, "scambi"   # LEG78: tra il draft e gli svincolati
            self._apri_finestra(meta=False)
            if prima is not None:   # LEG171: le proposte per club sono le stesse per tutta l'estate
                self.finestra_scambi.proposte.update(prima.proposte)
                self.finestra_scambi.rifiuti.update(prima.rifiuti)
                self.finestra_scambi.esiti = prima.esiti + self.finestra_scambi.esiti

    # ------------------------------------------------------------ provini prima del draft (LEG177)
    def _provini_aperti(self):
        d = self.draft
        return self.fase == "draft" and d["tipo"] == "annuale" and not d.get("avviato", True)

    def _provini(self):
        """I provini dell'utente in questa estate: {s, fatti: id, prima: {id: stima di prima, minima e massima}}."""
        if not self.provini or self.provini["s"] != self.stagione:
            self.provini = {"s": self.stagione, "fatti": [], "prima": {}}
        return self.provini

    def _chi_viene(self):
        """{id: posto nella classe} e il posto da cui i giovani accettano l'invito dell'utente."""
        return (cn.posti_nella_classe(self.candidati.rimasti()),
                cn.primo_che_viene(self.draft["turni"], self.utente, len(self.squadre)))

    def _segna_provino(self, g):
        stima, dev, _ = self.stima(g)
        self._provini()["fatti"].append(g.id)
        self._provini()["prima"][g.id] = [round(stima - dev), round(stima + dev)]

    def provino(self, id_):
        """L'utente invita un giovane della classe: lo vede da vicino, una volta sola."""
        if not self._provini_aperti():
            raise ValueError("I provini si fanno prima che cominci il draft")
        fatti = self._provini()["fatti"]
        posti, dal = self._chi_viene()
        if id_ not in posti:
            raise ValueError("Non è nella classe del draft")
        if id_ in fatti:
            raise ValueError("Ha già fatto il provino con te")
        if len(fatti) >= cn.INVITI:
            raise ValueError(f"Hai già fatto {cn.INVITI} provini")
        if posti[id_] < dal:
            raise ValueError("Non viene: si aspetta di essere scelto prima del tuo turno")
        g = self.per_id[id_]
        self._segna_provino(g)
        cn.provino(self.u, g)

    def provini_staff(self):
        """Gli inviti che restano li sceglie il capo osservatore."""
        if not self._provini_aperti():
            raise ValueError("I provini si fanno prima che cominci il draft")
        fatti, (posti, dal) = self._provini()["fatti"], self._chi_viene()
        priorita = sd.priorita_osservatori([self.u], self.regole)
        for g in cn.inviti_dello_staff(self.u, self.candidati.rimasti(), posti, dal,
                                       lambda g: priorita(self.u, g) + 0.5 * g.margine, tuple(fatti)):
            self._segna_provino(g)
            cn.provino(self.u, g)

    def vista_provini(self):
        """Chi viene a un provino con l'utente, i provini fatti con quello che si sapeva prima, e quanti ne restano."""
        aperti, s = self._provini_aperti(), self.provini
        fatti = s["fatti"] if s and s["s"] == self.stagione else []
        d = {"aperti": aperti, "inviti": cn.INVITI, "rimasti": cn.INVITI - len(fatti) if aperti else 0, "giovani": [],
             "fatti": [{**self.breve(self.per_id[i]), "prima": s["prima"][i]} for i in fatti]}
        if aperti:
            posti, dal = self._chi_viene()
            turni = self.draft["turni"]
            d["dal"] = dal
            d["prima_scelta"] = turni.index(self.utente) + 1 if self.utente in turni else None
            d["giovani"] = [{**self.breve(self.per_id[i]), "posto": k, "viene": k >= dal}
                            for i, k in sorted(posti.items(), key=lambda x: x[1]) if i not in fatti]
        return d

    def osserva(self, id_):
        """Un incarico degli osservatori (LEG41) su un giocatore che non è nella rosa."""
        if self.incarichi <= 0:
            raise ValueError("Incarichi finiti per questa stagione")
        g = self.per_id[id_]
        c = self.u.conoscenza
        if c.livello(g) >= 100:
            raise ValueError("Lo conosci già del tutto")
        cn.incarico(self.u, g)   # LEG96: quanto rende dipende dal capo osservatore
        self.incarichi -= 1

    # ------------------------------------------------------------ stagione (LEG32-LEG34, DEC09)
    def _prepara_stagione(self):
        """Inizio stagione come in carriera(): pausa estiva, obiettivi della proprietà, mandati del computer."""
        if not getattr(self.u, "pagata", True):
            cassa_.paga(self.squadre)   # LEG113: stipendi della stagione di tecnico e staff
            pagati = -sum(i for v, i in self.u.movimenti if v.startswith("Stipendi"))
            if pagati:
                self.notizia(f"Pagati gli stipendi di tecnico e staff: {_crediti(pagati)} crediti.", "utente")
        else:
            cassa_.paga(self.squadre)
        mp.pausa_estiva(self.salute)
        if self.prossima_classe is None:   # LEG124: la classe del draft della prossima estate si vede da subito
            self.prossima_classe, _ = sd.estrai_classe(self.riserva, self.regole, self.rnd)
            self.notizia(f"È nota la classe del prossimo draft: {len(self.prossima_classe)} giocatori. "
                         f"La trovi nella scheda Lega.", "draft")
        dr.fissa_obiettivi(self.squadre, lambda s: s.forza() + sd.effetto_tecnico(s, self.regole))
        for s in self.ai():   # LEG89: piani individuali dei club del computer
            allenamento.scegli(s, self.caso_allenamento)
        for g, p in allenamento.pulisci(self.u, self.per_id):
            if g is None or g.squadra != self.utente or g.ritirato:
                continue
            motivo = {"crescita": "ha raggiunto il suo picco o non cresce più",
                      "posizione": "la posizione è già sua"}.get(p["tipo"], "non serve più")
            self.notizia(f"Piano di allenamento concluso per {g.nome}: {motivo}. Il posto è libero.", "utente")
        self.per_motore = []
        for s in self.squadre:
            sq = mp.squadra_per_motore(s, DATI, self.rnd)
            sq["nome"] = self.nome(s.numero)
            s.mandati = []
            if s.numero == self.utente:
                sq["allenatore"] = self._stile(s.tecnico)
            else:
                sq["allenatore"] = sd.dai_mandato(s, sq, self.regole, DATI, self.rnd)
            sq["staff"] = staff.profilo(s)   # LEG84-LEG85
            self._prepara_tattica(sq, s)
            self.per_motore.append(sq)
        self.campionato = self.esito = None
        self.mandato, self.meta_fatta = None, False
        self.risultati = {}
        self.andamento = {}
        self._inizio_vita()   # LEG137-LEG149
        self.resoconto = None
        self._nuova_uscita("prima del campionato", apre=True)   # LEG154
        self.fase = "pre_stagione"
        a, b = self.u.direttore.obiettivo
        self.notizia(f"Stagione {self.stagione}: la proprietà chiede di arrivare tra il {a}° e il {b}° posto.",
                     "utente")

    def dai_mandato(self, modulo=None, dimensione=None, verso=1, giovani=False):
        """LEG32: fino a 3 richieste al tecnico, poi comincia il campionato."""
        if self.fase != "pre_stagione":
            raise ValueError("Il mandato si dà a inizio stagione")
        if modulo and modulo not in mp.MODULI_MOTORE:
            raise ValueError("Modulo sconosciuto")
        if dimensione and dimensione not in mp.DIM_FILOSOFIA:
            raise ValueError("Dimensione sconosciuta")
        m = mp.Mandato(modulo or None, (dimensione, 1 if verso >= 0 else -1) if dimensione else None, bool(giovani))
        sq = self.per_motore[self.utente]
        allenatore, esito = mp.applica_mandato(sq["allenatore"], m)
        sq["allenatore"] = allenatore
        self.mandato = (m, esito)
        self.u.mandati.append((m, esito))
        if m.richieste():
            self.notizia("Mandato al tecnico: " + self.descrivi_mandato(), "utente")
        self.campionato = mp.Campionato(self.per_motore, DATI, self.rnd, salute=self.salute,
                                        coppa=self.ordine_coppa, squalifiche=self.squalifiche, intesa=self.stato_intesa)
        self.campionato.segui = {self.utente}
        self.tendenze_inizio = {g.id: dict(self.stato_intesa.tendenze(g.id) or {}) for g in self.u.rosa}   # LEG104
        self.fase = "stagione"
        self._apri_andata()
        self._vita_al_motore()
        self._chiede_presidente("inizio")

    def descrivi_mandato(self):
        if not self.mandato:
            return "nessuna richiesta"
        m, esito = self.mandato
        parti = []
        if m.modulo:
            parti.append(f"modulo {m.modulo} ({'accettato' if esito.get('modulo') else 'rifiutato'})")
        if m.dimensione:
            dim, verso = m.dimensione
            nome, basso, alto = DIMENSIONI[dim]
            quota = esito.get("dimensione", 0.0)
            stato = "accettata" if quota >= 1 else "accettata in parte" if quota > 0 else "rifiutata"
            parti.append(f"{nome.lower()}: {alto if verso > 0 else basso} ({stato})")
        if m.giovani:
            parti.append(f"più minuti ai giovani ({'accettato' if esito.get('giovani') else 'rifiutato'})")
        return "; ".join(parti) or "nessuna richiesta"

    def gioca(self, fino="giornata", avanzamento=None, richieste=False):
        """fino: 'giornata' oppure 'tutto' (si ferma comunque a metà stagione per la scelta sul tecnico e dopo
        l'ultima giornata, se ci sono i playoff). LEG156: con richieste si ferma anche quando arriva una richiesta a cui
        rispondere, e restituisce {n: il suo numero, mancano: giornate fino a dove si doveva arrivare}."""
        if self.fase == "playoff":
            return self.gioca_playoff(fino, avanzamento)
        if self.fase != "stagione":
            raise ValueError("Ora non si gioca")
        c = self.campionato
        self.diretta = []
        while not c.finito:
            if c.a_meta and not self.meta_fatta:
                self.fase = "meta_stagione"
                self.notizia("Fine del girone d'andata: si apre la finestra di scambi di metà stagione.", "lega")
                self._rapporto_analista(c.giocatori, c.numero_giornata, "fine andata")
                self._apri_finestra(meta=True)
                return
            c.gioca_giornata()
            arrivate, proposte = self.numero_richiesta, self.numero_proposta
            self._dopo_giornata()
            if avanzamento is not None:
                avanzamento(c.numero_giornata, len(c.giornate))
            nuova = next((r["n"] for r in self.richieste if r["n"] > arrivate and r["esito"] is None and r["stato"] == "attesa"),
                         None) if richieste and fino != "giornata" and not c.finito else None
            if nuova is not None:
                fine = len(c.giornate) if self.meta_fatta else len(c.giornate) // 2
                return {"n": nuova, "mancano": fine - c.numero_giornata, "fino": "fine" if self.meta_fatta else "meta"}
            if richieste and fino != "giornata" and self.numero_proposta > proposte and not c.a_meta:   # LEG168
                return {"proposta": True, "mancano": len(c.giornate) // 2 - c.numero_giornata, "fino": "meta"}
            if fino == "giornata":   # LEG134: la partita di campionato e poi quella di coppa della settimana
                self.diretta = self._partite_utente(c.ultima) + self._partite_utente((c.ultima_coppa or {}).get("partite", []))
                break
        if c.finito:
            if self.regole.playoff and c.playoff is None:
                self._apri_playoff()
                return
            self._chiudi_stagione()

    # ------------------------------------------------------------ trofei (LEG165)
    def _festa(self, tipo, club, **altro):
        """Un trofeo assegnato da questo comando: la pagina lo festeggia. Restano fino al comando dopo."""
        self.trofei.append({"tipo": tipo, "mio": club == self.utente, "club_n": club, "club": self.nome(club),
                            "colori": self.club[club]["colori"], "s": self.stagione, **altro})

    # ------------------------------------------------------------ playoff (LEG129)
    def _apri_playoff(self):
        c = self.campionato
        c.avvia_playoff(self.regole.playoff)
        P = c.playoff
        dentro = sorted(P.squadre(), key=P.posto.get)
        self.fase = "playoff"
        self.notizia(f"Fine del campionato: {self.nome(c.classifica_finale[0])} chiude al primo posto. Ai playoff: "
                     + ", ".join(f"{self.nome(i)} ({P.posto[i]}ª)" for i in dentro) + ".", "lega")
        pos = P.posto[self.utente]
        self.notizia(f"{self.nome(self.utente)} chiude il campionato al {pos}° posto"
                     + (": sei ai playoff." if self.utente in dentro else ": niente playoff per te quest'anno."), "utente")

    def gioca_playoff(self, fino="giornata", avanzamento=None):
        """Una giornata dei playoff (andata, ritorno o finale), oppure tutte; alla fine si chiude la stagione."""
        if self.fase != "playoff":
            raise ValueError("Ora non si giocano i playoff")
        c = self.campionato
        P = c.playoff
        self.diretta = []
        while not P.finito:
            giornata = c.gioca_playoff()
            self._dopo_playoff(giornata)
            if avanzamento is not None:
                avanzamento(P.giocate, P.giornate, f"Playoff: {giornata['nome'].lower()}")
            if fino == "giornata":
                self.diretta = self._partite_utente(giornata["partite"])
                break
        if P.finito:
            self._chiudi_stagione()

    def _partite_utente(self, partite):
        """LEG134: le chiavi delle partite dell'utente con il dettaglio conservato (per la diretta)."""
        return [m["chiave"] for m in partite if self.utente in (m["casa"], m["ospite"]) and m.get("chiave")]

    @staticmethod
    def _nome_gara(nome, gara):
        return nome if nome == "Finale" else f"{nome}, {'andata' if gara == 0 else 'ritorno'}"

    def _dopo_playoff(self, giornata):
        c = self.campionato
        P = c.playoff
        quando = self._nome_gara(giornata["nome"], giornata["gara"]).lower()
        for m in giornata["partite"]:
            self._registra_partita(m, "Playoff", quando)
            if self.utente not in (m["casa"], m["ospite"]):
                continue
            ris = f"{m['gol'][0]}–{m['gol'][1]}"
            if m.get("dts"):
                ris += " dopo i supplementari"
            if m.get("totale"):
                ris += f" (totale {m['totale'][0]}–{m['totale'][1]})"
            if m.get("rigori"):
                ris += f", {m['rigori'][0]}–{m['rigori'][1]} ai rigori"
            esito = ""
            if m["passa"] is not None:
                esito = (" Sei campione!" if giornata["nome"] == "Finale" else " Passi il turno.") \
                    if m["passa"] == self.utente else " Sei eliminato."
            self.notizia(f"Playoff, {quando}: {self.nome(m['casa'])}–{self.nome(m['ospite'])} {ris}.{esito}", "utente")
            self._gol_dell_ex(m)
        self.riposi_chiesti = []   # LEG172
        for m in giornata["partite"]:
            if m["passa"] is not None:   # LEG142: chi si elimina a vicenda se lo ricorda
                rivali.scalda(self.caldo, m["casa"], m["ospite"],
                              rivali.ELIMINAZIONE.get(giornata["nome"], 8.0) * rivali.PLAYOFF)
        self._vita_al_motore()
        self._notizie_infortuni(len(c.giornate) + P.giocate - 1)
        if P.finito:
            self.notizia(f"{self.nome(P.vincitore)} vince i playoff contro {self.nome(P.finalista)}.", "lega")

    def _turni_playoff(self, turni, posto, dettagli=False):
        """Il tabellone per l'app: sfide con i nomi, le posizioni in campionato e le partite giocate."""
        c = self.campionato
        out = []
        for t in turni:
            sfide = []
            for x in t["sfide"]:
                partite = []
                for m in x["partite"]:
                    p = {"casa": m["casa"], "ospite": m["ospite"], "gol": list(m["gol"]), "dts": bool(m.get("dts")),
                         "rigori": list(m["rigori"]) if m.get("rigori") else None,
                         "totale": list(m["totale"]) if m.get("totale") else None}
                    if dettagli:
                        p["marcatori"] = [[self.per_id[gid].nome if gid in self.per_id else gid, n,
                                           c.squadra_del_giocatore.get(gid) == m["casa"]] for gid, n in m["marcatori"]]
                        k = m.get("chiave")
                        p["chiave"] = k if k in c.dettagli or k in c.dettagli_settimana else None
                    partite.append(p)
                sfide.append({"alta": x["alta"], "bassa": x["bassa"], "na": self.nome(x["alta"]), "nb": self.nome(x["bassa"]),
                              "pa": posto[x["alta"]], "pb": posto[x["bassa"]], "passa": x["passa"], "partite": partite})
            out.append({"nome": t["nome"], "sfide": sfide})
        return out

    def vista_playoff(self):
        """Tabellone dei playoff in corso, con la prossima partita dell'utente."""
        c = self.campionato
        P = c.playoff if c is not None else None
        if P is None:   # fuori dai playoff: quelli dell'ultima stagione che li ha avuti
            ultima = next((r for r in reversed(self.storia) if r.get("playoff")), None)
            return {"archivio": True, "stagione": ultima["stagione"], **ultima["playoff"]} if ultima else None
        u = self.utente
        d = {"n": P.n, "nomi": list(P.nomi), "turni": self._turni_playoff(P.turni, P.posto, True),
             "giocate": P.giocate, "giornate": P.giornate, "posto": P.posto[u], "dentro": u in P.squadre(),
             "eliminato": P.eliminata(u), "primo": self.nome(c.classifica_finale[0]),
             "vincitore": self.nome(P.vincitore), "finalista": self.nome(P.finalista), "prossima": None}
        if not P.finito:
            nome_t, gara = P.prossima()
            finale = nome_t == "Finale"
            d["prossima"] = {"turno": nome_t, "gara": gara, "finale": finale, "nome": self._nome_gara(nome_t, gara)}
            mia = next((x for x in P.turni[-1]["sfide"] if u in (x["alta"], x["bassa"])), None)
            if mia:
                casa = mia["alta"] if (gara == 1 or finale) else mia["bassa"]
                d["prossima"]["avv"] = self.nome(mia["bassa"] if u == mia["alta"] else mia["alta"])
                d["prossima"]["casa"] = None if finale else casa == u
                if gara == 1:
                    g0 = mia["partite"][0]
                    mio = 0 if g0["casa"] == u else 1
                    d["prossima"]["andata"] = [g0["gol"][mio], g0["gol"][1 - mio]]
        return d

    def _playoff_utente(self, po):
        """Fin dove è arrivato l'utente nei playoff: 'campione', 'finale', 'semifinali', 'quarti'; None se non c'era."""
        if not po:
            return None
        if po["vincitore"] == self.utente:
            return "campione"
        ultimo = None
        for t in po["turni"]:
            if any(self.utente in (x["alta"], x["bassa"]) for x in t["sfide"]):
                ultimo = t["nome"]
        return ultimo.lower() if ultimo else None

    RECORD_PARTITE = 8   # statistiche di sempre: partite tenute per ogni record (scarto più largo, più gol)

    def _registra_partita(self, m, competizione, quando):
        """Statistiche di sempre: tiene le partite con lo scarto più largo e quelle con più gol di tutte le stagioni.
        A parità resta la più vecchia (chi ha fatto il record per primo)."""
        ga, gb = m["gol"]
        self.record_partite.append({"s": self.stagione, "comp": competizione, "quando": quando, "casa": m["casa"],
                                    "ospite": m["ospite"], "gol": [ga, gb], "dts": bool(m.get("dts")),
                                    "rigori": list(m["rigori"]) if m.get("rigori") else None})
        scarto = lambda x: abs(x["gol"][0] - x["gol"][1])
        n = self.RECORD_PARTITE
        tenute = {id(x) for x in sorted(self.record_partite, key=lambda x: (-scarto(x), -sum(x["gol"])))[:n]}
        tenute |= {id(x) for x in sorted(self.record_partite, key=lambda x: (-sum(x["gol"]), -scarto(x)))[:n]}
        self.record_partite = [x for x in self.record_partite if id(x) in tenute]

    def _dopo_giornata(self):
        c = self.campionato
        n = c.numero_giornata - 1
        for m in c.ultima:
            self._registra_partita(m, "Campionato", f"giornata {n + 1}")
            if self.utente in (m["casa"], m["ospite"]):
                self.risultati[n + 1] = f"{m['gol'][0]}–{m['gol'][1]}"
        self.andamento[n + 1] = 1 + c.classifica_parziale().index(self.utente)   # LEG132: per il grafico
        self._notizie_infortuni(n)
        turno = c.ultima_coppa
        if turno:  # coppa in settimana (LEG59-LEG60)
            self._notizie_coppa(turno)
        self.riposi_chiesti = []   # LEG172: il riposo vale per una giornata
        self._settimana_vita(n + 1)   # LEG137-LEG147
        self._mercato_giornata()   # LEG168-LEG170

    def _notizie_infortuni(self, n):
        """Infortuni della giornata n (in partita e in allenamento): storia del giocatore e notizia per l'utente."""
        c = self.campionato
        for gid, squadra, gravita, _, causa, giornata, *resto in c.infortuni:
            if giornata != n:
                continue
            stato = self.salute[gid]
            a, b = stato.stima
            descrizione, ricaduta = (resto + ["", False])[:2] if resto else ("", False)
            storia = self.storia_infortuni.setdefault(gid, [])   # LEG109: storia degli infortuni
            storia.append([self.stagione, descrizione or gravita, gravita, a, b, bool(ricaduta)])
            del storia[:-12]
            if squadra == self.utente:
                durata = f"{a} giornat{'a' if a == 1 else 'e'}" if a == b else f"{a}–{b} giornate"
                tipo = f"{descrizione}, " if descrizione else ""
                self.notizia(f"Infortunio ({tipo}{gravita}, {'in allenamento' if causa == 'allenamento' else 'in partita'}"
                             f"{', ricaduta nello stesso muscolo' if ricaduta else ''}): "
                             f"{self.per_id[gid].nome}, fuori {durata}.", "utente")

    def _notizie_coppa(self, turno):
        """Coppa in settimana (LEG59-LEG60): il turno dell'utente e la vincitrice."""
        c = self.campionato
        for p in turno["partite"]:
            if self.utente in (p["casa"], p["ospite"]):
                ris = f"{p['gol'][0]}–{p['gol'][1]}"
                if p.get("dts"):  # LEG83
                    ris += " dopo i supplementari"
                if p["rigori"]:
                    ris += f", {p['rigori'][0]}–{p['rigori'][1]} ai rigori"
                esito = ("vinci la coppa" if turno["nome"] == "Finale" else "passi il turno") \
                    if p["passa"] == self.utente else "sei eliminato"
                self.notizia(f"Coppa, {turno['nome'].lower()}: {self.nome(p['casa'])}–{self.nome(p['ospite'])} "
                             f"{ris}. {esito.capitalize()}.", "utente")
        if turno["nome"] == "Finale":
            self.notizia(f"{self.nome(c.coppa.vincitore)} vince la coppa.", "lega")
            v, p = c.coppa.vincitore, turno["partite"][0]
            casa = p["casa"] == v
            gol = p["gol"] if casa else p["gol"][::-1]
            come = (" ai rigori" if p["rigori"] else " dopo i supplementari" if p.get("dts") else "")
            self._festa("coppa", v, contro=self.nome(p["ospite"] if casa else p["casa"]), risultato=f"{gol[0]}–{gol[1]}{come}",
                        quante=1 + sum(r.get("coppa_n") == v for r in self.storia))

    def risolvi_meta(self):
        """Fine del girone d'andata: i club del computer decidono come in carriera() (LEG33), poi si riparte."""
        if self.fase != "meta_stagione":
            raise ValueError("Fase sbagliata")
        c = self.campionato
        parziale = c.classifica_parziale()
        for posizione, i in enumerate(parziale, start=1):
            s = self.squadre[i]
            if s.numero == self.utente or not s.tecnico or not dr.cambia_tecnico_meta(s, posizione) \
                    or not sd.puo_esonerare(s, self.tecnici):
                continue
            vecchio = s.tecnico.nome
            sd.libera_tecnico(s)
            if sd.assumi([s], self.tecnici, self.regole, self.rnd) and s.tecnico is not None:
                sq = self.per_motore[i]
                sq["allenatore"] = mp.allenatore_di(s.tecnico, DATI, self.rnd)
                c.cambia_allenatore(i, sd.dai_mandato(s, sq, self.regole, DATI, self.rnd))
                self.notizia(f"{self.nome(i)} esonera {vecchio}: arriva {s.tecnico.nome}.", "tecnici")
        self._chiudi_finestra()
        self.meta_fatta = True
        self.fase = "stagione"
        self._fine_finestra_vita("meta")
        self._vita_al_motore()
        self._chiede_presidente("meta")

    # ------------------------------------------------------------ tattica (LEG116-LEG120)
    def _prepara_tattica(self, sq, s):
        """Chi decide priorità e discorsi: l'utente, oppure il direttore del computer con la sua competenza."""
        sq["utente"] = s.numero == self.utente
        sq["competenza"] = s.direttore.competenza if s.direttore else 50.0
        sq["obiettivo"] = tuple(s.direttore.obiettivo) if s.direttore else None

    def imposta_priorita(self, priorita, coppa=False):
        """LEG117: priorità della prossima partita di campionato, oppure di tutte le partite di coppa. Nei playoff
        (LEG129) vale per la prossima partita e di base è massima."""
        if self.fase not in ("stagione", "meta_stagione", "playoff") or self.campionato is None:
            raise ValueError("La priorità si sceglie durante la stagione")
        if priorita not in tattica.PRIORITA:
            raise ValueError("Priorità sconosciuta")
        sq = self.per_motore[self.utente]
        if coppa:
            sq["priorita_coppa"] = None if priorita == "normale" else priorita
        elif self.fase == "playoff":
            sq["priorita"] = priorita
        else:
            sq["priorita"] = None if priorita == "normale" else priorita

    def discorso(self, tono):
        """LEG119: discorso alla squadra, uno per girone."""
        if self.fase not in ("stagione", "meta_stagione") or self.campionato is None:
            raise ValueError("Alla squadra si parla durante la stagione")
        c = self.campionato
        _, testo = c.parla(self.utente, tono)
        self.notizia(f"{testo} (morale {round(c.tattica.morale[self.utente])}).", "utente")

    def _piano_in_breve(self):
        n = self._prossimo_avversario()
        return None if n is None else {"n": n, "nome": self.nome(n), **(self.piani_avversari.get(n) or {})}

    def vista_tattica(self):
        c = self.campionato
        if c is None or c.tattica is None:
            return None
        T, i = c.tattica, self.utente
        sq = self.per_motore[i]
        m = T.morale[i]
        d = {"morale": round(m), "effetto": round(tattica.effetto_morale(m), 2), "motivo": T.motivo[i],
             "priorita": sq.get("priorita") or ("massima" if self.fase == "playoff" else "normale"),
             "priorita_coppa": sq.get("priorita_coppa") or "normale",
             "priorita_nomi": list(tattica.PRIORITA),
             "indicazioni": [[g.id, g.nome, self._indicazione(g.id)] for g in self.u.rosa if self._indicazione(g.id)],
             "piano": self._piano_in_breve(), "calci": self._calci_in_breve(),
             "toni": [[k, tattica.NOMI_TONI[k]] for k in tattica.TONI],
             "discorsi": [{"girone": g + 1, "tono": tattica.NOMI_TONI[tono], "delta": round(delta, 1)}
                          for (j, g), (tono, delta) in sorted(T.discorsi.items()) if j == i]}
        if not c.finito:
            girone, dist, mancano, vicino = c.contesto_discorso(i)
            d["girone"] = girone + 1
            d["discorso_fatto"] = (i, girone) in T.discorsi
            d["distanza"] = dist
            d["mancano"] = mancano
            # approccio probabile del tecnico per la prossima partita, dalla forza degli ultimi undici schierati
            giornata = c.giornate[c.numero_giornata]
            coppia = next(((a, b) for a, b in giornata if i in (a, b)), None)
            forze = getattr(c, "forze", {})
            if coppia and all(x in forze for x in coppia):
                a, b = coppia
                diff = (forze[a] - forze[b] + tattica.CASA_PUNTI) * (1 if a == i else -1)
                d["approccio_previsto"] = tattica.classe(diff)
        ultimo = T.approcci.get(i)
        if ultimo:
            d["ultimo_approccio"] = ultimo["approccio"]
        return d

    # ------------------------------------------------------------ fine stagione (LEG17, LEG35)
    def _notizia_adattamento(self):
        """LEG104: a fine stagione, i giocatori dell'utente le cui tendenze si sono spostate in modo visibile."""
        inizio = getattr(self, "tendenze_inizio", None) or {}
        voci = []
        for g in self.u.rosa:
            ora = self.stato_intesa.tendenze(g.id) or {}
            prima = inizio.get(g.id, {})
            delta = {k: v - prima.get(k, 0.0) for k, v in ora.items()}
            a = self._adattamento(delta, ADATTAMENTO_NOTIZIA, 1)
            if a:
                voci.append((a[0][2], f"{g.nome} ({a[0][1]}, +{a[0][2]})"))
        if voci:
            voci.sort(key=lambda x: -x[0])
            self.notizia("Adattamento al tecnico: " + ", ".join(v for _, v in voci[:5]) + ".", "utente")
        self.tendenze_inizio = {}

    def _chiudi_stagione(self):
        """Come la fine stagione di carriera(): salute, rendimento, conoscenza, età e ritiri, tecnici e proprietà."""
        c = self.campionato
        esito = self.esito = c.esito()
        classifica = [self.squadre[i] for i in esito["classifica"]]
        self.ultima_classifica = classifica
        u = self.u
        posizione = 1 + esito["classifica"].index(self.utente)
        self._fine_stagione_vita(posizione)   # LEG138-LEG139: promesse e richieste ancora aperte
        fiducia_prima, obiettivo = u.direttore.fiducia, u.direttore.obiettivo
        sd.statistiche_salute(self.squadre, esito, self.salute, self.per_id)  # toglie i segni permanenti (LEG56)
        competizioni = sd.statistiche_competizioni(self.squadre, esito)       # premi della coppa (LEG61)
        self.ordine_coppa = list(esito["classifica"])
        titolari, rendimenti = sd.prestazioni_stagione(esito, self.per_id)
        for gid, p in esito["giocatori"].items():
            if p["presenze"]:
                voto = round(statistics.fmean(p["voti"]), 2) if p["voti"] else None
                self.carriere.setdefault(gid, []).append(
                    [self.stagione, p["squadra"], p["presenze"], p["minuti"], p["gol"], p["assist"], voto])
        coppa = esito.get("coppa")
        if coppa:   # statistiche di sempre: partite da record e gol in coppa
            gol_coppa = Counter()
            for turno in coppa["turni"]:
                for m in turno["partite"]:
                    self._registra_partita(m, "Coppa", turno["nome"].lower())
                    for gid, gol in m["marcatori"]:
                        gol_coppa[gid] += gol
            for gid, gol in gol_coppa.items():
                g = self.per_id.get(gid)
                squadra = c.squadra_del_giocatore.get(gid, g.squadra if g is not None else None)
                self.gol_coppa.setdefault(gid, []).append([self.stagione, squadra, gol])
        premi = self._premi_stagione(esito)   # LEG131: prima dei ritiri, dell'età nuova e dei cambi di tecnico
        po = esito.get("playoff")   # LEG129: con i playoff il campione è chi li vince
        campione = po["vincitore"] if po else esito["classifica"][0]
        posto = {i: k + 1 for k, i in enumerate(esito["classifica"])}
        record = {"stagione": self.stagione, "classifica": self._righe_classifica(esito, esito["classifica"]),
                  "campione": self.nome(campione), "campione_n": campione, "primo": self.nome(esito["classifica"][0]),
                  "playoff": ({"n": po["n"], "vincitore": self.nome(po["vincitore"]), "finalista": self.nome(po["finalista"]),
                               "turni": self._turni_playoff(po["turni"], posto)} if po else None),
                  "coppa_n": coppa["vincitore"] if coppa else None,
                  "finalista": self.nome(coppa["finalista"]) if coppa and coppa.get("finalista") is not None else None,
                  "marcatori": self._marcatori(esito["giocatori"], 10),
                  "utente": {"club": self.nome(self.utente), "posizione": posizione, "obiettivo": list(obiettivo),
                             "fiducia_prima": round(fiducia_prima),
                             "tecnico": u.tecnico.nome if u.tecnico else "traghettatore",
                             "mandato": self.descrivi_mandato(), "coppa": self._coppa_utente(esito),
                             "playoff": self._playoff_utente(po), "andamento": self._andamento(len(c.giornate))},
                  "premi": premi,
                  "coppa": self.nome(esito["coppa"]["vincitore"]) if esito.get("coppa") else None}
        self._rapporto_analista(esito["giocatori"], esito["giornate"], "fine stagione")   # prima della conoscenza nuova
        self.resoconto = self._fa_resoconto()   # LEG150: prima dell'età nuova, con la rosa della stagione
        cn.fine_stagione(self.squadre, [self.per_id[i] for i in titolari if i in self.per_id], self.per_id)
        fattori, imparate = allenamento.fine_stagione(self.squadre, esito, self.per_id)   # LEG87-LEG88
        for numero, g, pos in imparate:
            if numero == self.utente:
                self.notizia(f"Allenamento: {g.nome} ora gioca anche da {NOMI_POSIZIONI[pos].lower()}.", "utente")
        self._notizia_adattamento()   # LEG104
        ritirati = sd.invecchia([g for s in self.squadre for g in s.rosa] + self.liberi, titolari, self.rnd, rendimenti,
                                fattori)
        self.stato_intesa.dimentica(g.id for g in ritirati)
        for g in ritirati:
            self.ritirati_ids.add(g.id)
            if g.squadra is not None:
                s = self.squadre[g.squadra]
                s.rosa.remove(g)
                if s.numero == self.utente or g.fascia in "SA":
                    self.notizia(f"Si ritira {g.nome} ({self.nome(s.numero)}, {g.eta} anni).",
                                 "utente" if s.numero == self.utente else "lega")
                g.squadra = None
        self.liberi = [g for g in self.liberi if not g.ritirato]
        # Tecnici, direttori del computer e giudizio della proprietà sull'utente (stessa funzione di carriera())
        direttori = {s.numero: s.direttore for s in self.squadre}
        tecnici = {s.numero: s.tecnico for s in self.squadre}
        info = {"ex_calciatori_entrati": 0}
        cassa_.estate(self.squadre)   # LEG110: entrata e una stagione in meno nei contratti di tecnici e staff
        sd.fine_stagione_tecnici(self.squadre, classifica, self.tecnici, self.riserva, ritirati, self.regole, self.rnd,
                                 info, Counter(), premi=competizioni["premi"], utente_cassa={self.utente})
        for tipo, numero, ruolo, uscito, entrato in staff.fine_stagione(self.squadre, classifica, self.mercato_staff,
                                                                        self.caso_staff, utente=self.utente):
            nome_ruolo = staff.NOMI_RUOLI[ruolo].lower()
            if numero == self.utente:
                self.notizia(f"Il tuo {nome_ruolo} {uscito.nome} si ritira: scegline un altro in estate.", "utente")
            elif tipo == "cambio" or entrato is not None:
                self.notizia(f"{self.nome(numero)}: nuovo {nome_ruolo}, {entrato.nome}"
                             + (f" ({uscito.nome} si ritira)." if tipo == "ritiro" else f" al posto di {uscito.nome}."),
                             "tecnici")
        self.notizia(f"Entrata della stagione: la cassa ora è di {_crediti(cassa_.cassa(u))} crediti.", "utente")
        scaduti = cassa_.scaduti(u)
        if scaduti:
            self.notizia("Contratti scaduti: " + ", ".join(x.nome for x in scaduti)
                         + ". In estate rinnovali o scegli qualcun altro.", "utente")
        premio = competizioni["premi"].get(self.utente)
        if premio and u.direttore is direttori[self.utente]:
            dove = " e ".join(x for x, k in (("in coppa", "premi_coppa"), ("nei playoff", "premi_playoff"))
                              if competizioni.get(k, {}).get(self.utente))
            self.notizia(f"La proprietà apprezza il cammino {dove or 'in coppa'}: fiducia +{premio}.", "utente")
        esonerato = u.direttore is not direttori[self.utente]
        for s in self.squadre:
            if s.numero == self.utente:
                continue
            if s.direttore is not direttori[s.numero]:
                self.notizia(f"{self.nome(s.numero)} esonera il direttore sportivo.", "lega")
            prima = tecnici[s.numero]
            if s.tecnico is not prima and s.tecnico is not None:
                self.notizia(f"{self.nome(s.numero)}: via {prima.nome if prima else 'nessuno'}, arriva {s.tecnico.nome}.",
                             "tecnici")
        if u.tecnico is not tecnici[self.utente]:
            self.notizia(f"Il tuo tecnico {tecnici[self.utente].nome} si ritira: la società chiama "
                         f"{u.tecnico.nome if u.tecnico else 'nessuno'}. Puoi cambiarlo.", "utente")
        record["utente"]["fiducia_dopo"] = 0 if esonerato else round(u.direttore.fiducia)
        record["utente"]["esonerato"] = esonerato and self.esonero
        self.storia.append(record)
        nuovi = [k for k in _traguardi_di(self.storia, len(self.storia) - 1) if k not in self.traguardi]   # LEG136
        for k in nuovi:
            self.traguardi[k] = self.stagione
        record["traguardi"] = [NOMI_TRAGUARDI[k] for k in nuovi]
        self.notizia(f"{record['campione']} vince i playoff ed è campione della stagione {self.stagione}." if po
                     else f"{record['campione']} vince la stagione {self.stagione}.", "lega")
        self.notizia(f"{self.nome(self.utente)} chiude al {posizione}° posto (obiettivo {obiettivo[0]}°–{obiettivo[1]}°).",
                     "utente")
        self._notizie_premi(premi)
        self._festa("titolo", campione, contro=self.nome(po["finalista"]) if po else None,
                    punti=None if po else record["classifica"][0]["pt"], playoff=bool(po),
                    quante=sum(r.get("campione_n") == campione for r in self.storia),
                    premi=[{"premio": nome, "chi": x["nome"], "id": x["id"], "club": x["club"], "mio": x["club_n"] == self.utente,
                            "tecnico": nome == "Tecnico dell'anno"}
                           for nome, x in [(nome, premi.get(k)) for k, nome in NOMI_PREMI]
                           + [("Tecnico dell'anno", premi.get("tecnico"))] if x])
        self._hall_of_fame(ritirati, self.stagione)   # LEG148
        testi = {k: testo for k, _, testo in TRAGUARDI}
        for k in nuovi:
            self.notizia(f"Traguardo raggiunto: {NOMI_TRAGUARDI[k]}. {testi[k]}", "utente")
        self.riepilogo = record
        if esonerato and not self.esonero:  # modalità senza esonero (LEG35): resta con fiducia zero
            u.direttore, u.peso_futuro = direttori[self.utente], 0.5
            esonerato = False
        if esonerato:
            self.club_offerti = [s.numero for s in self.ai() if s.direttore is not direttori[s.numero]]
            self.notizia("La proprietà ti ha esonerato.", "utente")
            self.fase = "esonerato"
        else:
            self.fase = "fine_stagione"
        interessano = {self.utente, *(self.club_offerti if esonerato else ())}   # gli altri club non si vedranno
        self.resoconto["club"] = {n: x for n, x in self.resoconto["club"].items() if n in interessano}

    def _premi_stagione(self, esito):
        """LEG131: giocatore dell'anno, miglior giovane, miglior portiere e miglior difensore (il voto medio più alto
        tra chi ha giocato almeno metà dei minuti di campionato), squadra della stagione (4-3-3, i voti migliori per
        posizione) e tecnico dell'anno (chi ha portato il club più in alto rispetto al posto previsto a inizio
        stagione). LEG133: miglior assistman (più assist, poi più gol, poi meno minuti) e rivelazione dell'anno: tra
        chi ha giocato metà dei minuti ed era nella metà meno stimata del suo ruolo (stima pubblica), escluso il
        giocatore dell'anno, chi ha superato di più il voto atteso; il voto atteso è la retta dei voti sulla stima
        pubblica, ruolo per ruolo (portieri, difensori, centrocampisti e attaccanti hanno voti diversi)."""
        possibili = esito["giornate"] * 90
        candidati = []
        for gid, p in esito["giocatori"].items():
            g = self.per_id.get(gid)
            if g is None or not p["voti"] or p.get("squadra") is None or p["minuti"] < PREMI_MINUTI * possibili:
                continue
            candidati.append((round(statistics.fmean(p["voti"]), 2), p["minuti"], gid, g, p))
        candidati.sort(key=lambda x: (-x[0], -x[1], x[2]))

        def voce(x, posto=None):
            voto, _, gid, g, p = x
            return {"id": gid, "nome": g.nome, "club": self.nome(p["squadra"]), "club_n": p["squadra"],
                    "pos": posto or g.posizione, "eta": g.eta, "voto": voto, "pres": p["presenze"], "gol": p["gol"],
                    "assist": p["assist"]}

        def primo(filtro):
            return next((voce(x) for x in candidati if filtro(x[3])), None)

        scelti, usati = {}, set()
        for posto, posizioni, quanti in SQUADRA_STAGIONE:
            qui = [x for x in candidati if x[3].posizione in posizioni and x[2] not in usati][:quanti]
            if len(qui) < quanti:   # pochi nella posizione: chi la gioca come secondaria
                qui += [x for x in candidati if x[2] not in usati and x not in qui
                        and any(q in x[3].secondarie for q in posizioni)][:quanti - len(qui)]
            usati |= {x[2] for x in qui}
            scelti[posto] = [voce(x, x[3].posizione if x[3].posizione in posizioni else posto) for x in qui]
        ali, cc, ter, dc = scelti["ALA"], scelti["CC"], scelti["TER"], scelti["DC"]
        squadra = [ali[:1] + scelti["ATT"] + ali[1:], cc[:1] + scelti["MED"] + cc[1:],   # da sinistra a destra
                   ter[:1] + dc + ter[1:], scelti["POR"]]
        n = len(self.squadre)
        posto = {k: i + 1 for i, k in enumerate(esito["classifica"])}
        tecnici = [(_posto_previsto(s.direttore.obiettivo, n) - posto[s.numero], -posto[s.numero], s)
                   for s in self.squadre if s.tecnico is not None and s.direttore is not None]
        tecnico = None
        if tecnici:
            salto, _, s = max(tecnici, key=lambda x: x[:2])
            tecnico = {"id": s.tecnico.id, "nome": s.tecnico.nome, "club": self.nome(s.numero), "club_n": s.numero,
                       "previsto": posto[s.numero] + salto, "posizione": posto[s.numero]}
        giocatore = primo(lambda g: True)
        rivelazione = None   # LEG133
        per_ruolo, scarti = {}, []
        for x in candidati:
            per_ruolo.setdefault(x[3].ruolo, []).append(x)
        for gruppo in per_ruolo.values():
            if len(gruppo) < 3:
                continue
            xs = [cn.pubblico(x[3]) for x in gruppo]
            ys = [x[0] for x in gruppo]
            mx, my, mediana = statistics.fmean(xs), statistics.fmean(ys), statistics.median(xs)
            var = sum((a - mx) ** 2 for a in xs)
            b = sum((a - mx) * (v - my) for a, v in zip(xs, ys)) / var if var else 0.0
            scarti += [(v - (my + b * (a - mx)), my + b * (a - mx), x) for a, v, x in zip(xs, ys, gruppo)
                       if a <= mediana and not (giocatore and x[2] == giocatore["id"])]
        if scarti:
            _, atteso, x = max(scarti, key=lambda t: (t[0], t[2][0], t[2][1]))
            rivelazione = dict(voce(x), atteso=round(atteso, 2))
        assist = max(((p["assist"], p["gol"], -p["minuti"], gid) for gid, p in esito["giocatori"].items()
                      if p.get("assist") and p.get("squadra") is not None and gid in self.per_id), default=None)
        assistman = None
        if assist is not None:
            gid = assist[3]
            g, p = self.per_id[gid], esito["giocatori"][gid]
            assistman = {"id": gid, "nome": g.nome, "club": self.nome(p["squadra"]), "club_n": p["squadra"],
                         "pos": g.posizione, "eta": g.eta, "voto": round(statistics.fmean(p["voti"]), 2) if p["voti"] else None,
                         "pres": p["presenze"], "gol": p["gol"], "assist": p["assist"]}
        return {"giocatore": giocatore, "giovane": primo(lambda g: g.eta <= PREMI_ETA_GIOVANE),
                "rivelazione": rivelazione, "portiere": primo(lambda g: g.posizione == "POR"),
                "difensore": primo(lambda g: g.ruolo == "Difensore"), "assistman": assistman,
                "squadra": [linea for linea in squadra if linea], "tecnico": tecnico}

    def _notizie_premi(self, premi):
        voci = [(nome, premi.get(k)) for k, nome in NOMI_PREMI] + [("Tecnico dell'anno", premi.get("tecnico"))]
        testo = "; ".join(f"{nome.lower()} {x['nome']} ({x['club']})" for nome, x in voci if x)
        if testo:
            self.notizia(f"Premi della stagione {self.stagione}: {testo[0].upper()}{testo[1:]}.", "lega")
        miei = [nome.lower() for nome, x in voci if x and x["club_n"] == self.utente]
        in_squadra = [x["nome"] for linea in premi.get("squadra", []) for x in linea if x["club_n"] == self.utente]
        elenco = lambda x: x[0] if len(x) == 1 else ", ".join(x[:-1]) + " e " + x[-1]
        parti = ([elenco(miei)] if miei else []) + ([f"nella squadra della stagione {elenco(in_squadra)}"] if in_squadra else [])
        if parti:
            self.notizia(f"Premi per il tuo club: {'; '.join(parti)}.", "utente")

    def _andamento(self, giornate):
        """LEG132: la posizione dell'utente dopo ogni giornata di campionato (None se non registrata)."""
        return [self.andamento.get(g) for g in range(1, giornate + 1)]

    def _premi_di(self, gid):
        """I premi di un giocatore, stagione per stagione: [stagione, nome del premio]."""
        premi = []
        for r in self.storia:
            p = r.get("premi") or {}
            for k, nome in NOMI_PREMI:
                if (p.get(k) or {}).get("id") == gid:
                    premi.append([r["stagione"], nome])
            if r.get("marcatori") and r["marcatori"][0]["id"] == gid:
                premi.append([r["stagione"], "Capocannoniere"])
            if any(x["id"] == gid for linea in p.get("squadra", []) for x in linea):
                premi.append([r["stagione"], "Squadra della stagione"])
        premi += [[x["s"], "Giocatore del mese"] for x in self.premi_mese if (x["giocatore"] or {}).get("id") == gid]
        if any(x["id"] == gid for x in self.hall):
            premi.append([next(x["stagione"] for x in self.hall if x["id"] == gid), "Hall of Fame"])
        return premi

    def nuovo_club(self, numero=None):
        """Dopo l'esonero: un club che ha appena cambiato direttore offre il posto (LEG35, LEG47)."""
        if self.fase != "esonerato":
            raise ValueError("Fase sbagliata")
        if numero is None:
            self.fase = "fine_carriera"
            return
        if numero not in self.club_offerti:
            raise ValueError("Questo club non ti ha offerto il posto")
        self.u.intensita = None   # LEG107: il vecchio club torna a scegliere con il suo tecnico
        self.utente = numero
        u = self.u
        u.intensita = "normale"
        u.direttore, u.peso_futuro = direttore_utente(), 0.5
        u.conoscenza = ConoscenzaUtente(self.seme, u.conoscenza.livelli, u.conoscenza.scarti, u.conoscenza.giovani)
        self._cambia_club_vita()
        self.notizia(f"Riparti da {self.nome(numero)}.", "utente")
        self.fase = "fine_stagione"

    def _nuovo_tetto(self):
        """Tetto ingaggi dell'estate: margine × monte medio, oppure la cifra fissa scelta dall'utente (mercato.tetto
        aggiorna comunque il riferimento degli stipendi e i tagli della stagione)."""
        tetto = mercato.tetto(self.squadre, self.regole.margine_tetto)
        return tetto if self.tetto_fisso is None else self.tetto_fisso

    def continua(self):
        """Dal riepilogo della stagione all'estate: tetto, scadenze dei club del computer, contratti dell'utente."""
        if self.fase != "fine_stagione":
            raise ValueError("Fase sbagliata")
        for g in self.liberi:
            mercato.libera(g)
        self.tetto = self._nuovo_tetto()
        competenza = lambda s: s.direttore.competenza if s.direttore else 50.0
        mercato.scadenze(self.ai(), self.liberi, self.tetto, self.regole, self.contatori, self.rnd, competenza)
        prima = {g.id: (g.stipendio, g.anni) for s in self.ai() for g in s.rosa}
        mercato.rinnovi_anticipati(self.ai(), self.tetto, self.rnd, self.contatori, competenza)
        for s in self.ai():
            for g in s.rosa:
                if g.id in prima and prima[g.id][1] == 1 and g.anni > 1:
                    self.movimenti.append({"s": self.stagione + 1, "f": "estate", "tipo": "rinnovo", "club": [s.numero],
                                           "testo": f"{g.nome} rinnova in anticipo per {g.anni} stagioni a "
                                                    f"{_crediti(g.stipendio)} crediti"})
        for g in self.u.rosa:
            g.anni -= 1
        self.in_scadenza = [g.id for g in sorted(self.u.rosa, key=lambda g: -self.stima(g)[0]) if g.anni <= 0]
        self.decisioni, self.accordi = {}, {}
        self.incarichi = cn.INCARICHI
        self.fase = "tecnico"
        self._chiede_presidente("estate")
        self._chiede_tecnico_rinforzo("estate")

    # ------------------------------------------------------------ contratti (LEG24-LEG29)
    def _stipendio_rinnovo(self, g, tipo):
        if tipo == "opzione":
            return g.stipendio * mercato.AUMENTO_OPZIONE
        if tipo == "accordo":   # LEG145: la cifra trattata
            return self.accordi[g.id][0]
        if tipo == "rinnovo":   # quello che chiede per la durata naturale
            return mercato.richiesta(g, mercato.durata(g), self._no(g))
        return mercato.stipendio_di_mercato(g)

    def _monte_rinnovi(self, escludi=None):
        """Monte del club dell'utente senza i contratti in scadenza, più i rinnovi già scelti (tranne `escludi`)."""
        monte = mercato.monte(self.u)
        for id_ in self.in_scadenza:
            g, tipo = self.per_id[id_], self.decisioni.get(id_, "libera")
            monte -= g.stipendio
            if tipo != "libera" and id_ != escludi:
                monte += self._stipendio_rinnovo(g, tipo)
        return monte

    def scelte_rinnovo(self, g):
        """Che cosa può fare l'utente con un giocatore in scadenza: opzione, prelazione, rinnovo o lasciarlo andare.
        Il rinnovo entra se entra nel tetto insieme agli altri rinnovi già scelti."""
        scelte, base = [], self._monte_rinnovi(escludi=g.id)
        if g.esordiente and g.opzione:
            scelte.append({"tipo": "opzione", "stipendio": round(g.stipendio * mercato.AUMENTO_OPZIONE, 2),
                           "anni": mercato.OPZIONE_ESORDIENTE})
        prelazione = g.esordiente and g.eta <= mercato.ETA_PRELAZIONE
        if prelazione or (getattr(self.regole, "rinnovi_scadenza", True) and self._no_di_rinnovo(g) is None):
            tipo = "prelazione" if prelazione else "rinnovo"
            nuovo = self._stipendio_rinnovo(g, tipo)
            scelte.append({"tipo": tipo, "stipendio": round(nuovo, 2),
                           "anni": mercato.durata(g), "entra": base + nuovo <= self.tetto + 1e-9})
        if g.id in self.accordi:   # LEG145
            stipendio, anni = self.accordi[g.id]
            scelte.append({"tipo": "accordo", "stipendio": stipendio, "anni": anni,
                           "entra": base + stipendio <= self.tetto + 1e-9})
        return scelte

    def rinnova(self, id_, tipo):
        if self.fase != "rinnovi" or id_ not in self.in_scadenza:
            raise ValueError("Giocatore non in scadenza")
        if tipo == "libera":
            self.decisioni[id_] = "libera"
            return
        scelta = next((x for x in self.scelte_rinnovo(self.per_id[id_]) if x["tipo"] == tipo), None)
        if scelta is None or not scelta.get("entra", True):
            raise ValueError("Scelta non possibile")
        self.decisioni[id_] = tipo

    def conferma_rinnovi(self):
        if self.fase != "rinnovi":
            raise ValueError("Fase sbagliata")
        u = self.u
        monte = mercato.monte(u) - sum(self.per_id[i].stipendio for i in self.in_scadenza)
        for id_ in self.in_scadenza:
            g = self.per_id[id_]
            tipo = self.decisioni.get(id_, "libera")
            if tipo == "opzione":
                g.anni, g.stipendio, g.opzione = mercato.OPZIONE_ESORDIENTE, g.stipendio * mercato.AUMENTO_OPZIONE, False
                monte += g.stipendio
                self.notizia(f"Opzione esercitata su {g.nome}.", "utente")
                continue
            if tipo in ("prelazione", "rinnovo", "accordo"):
                nuovo = self._stipendio_rinnovo(g, tipo)
                if monte + nuovo <= self.tetto + 1e-9:
                    mercato.firma(g, u, nuovo, self.accordi[id_][1] if tipo == "accordo" else mercato.durata(g))
                    monte += nuovo
                    self.notizia(f"{'Prelazione' if tipo == 'prelazione' else 'Rinnovo'}: {g.nome} resta per "
                                 f"{g.anni} {'stagione' if g.anni == 1 else 'stagioni'} a {_crediti(nuovo)} crediti.", "utente")
                    continue
                self.notizia(f"{g.nome} non entra più nel tetto ingaggi.", "utente")
            u.rosa.remove(g)
            g.squadra, g.stipendio, g.anni, g.esordiente, g.opzione = None, 0.0, 0, False, False
            g.ex_squadra = u.numero
            self.liberi.append(g)
            self.notizia(f"{g.nome} è svincolato: puoi fargli un'offerta sul mercato.", "utente")
        self.in_scadenza, self.decisioni, self.accordi = [], {}, {}
        self._prepara_draft()

    def taglia(self, id_):
        """LEG29: svincolare un proprio giocatore; metà dello stipendio resta nel monte per la stagione. Non si può
        riprendere fino all'estate dopo (LEG167). Durante la stagione finché firmano gli svincolati (LEG169)."""
        in_corso = self.fase in ("stagione", "meta_stagione")
        if self.fase not in ("rinnovi", "draft", "scambi", "svincolati", "completamento") and not in_corso:
            raise ValueError("Ora non si può tagliare")
        if id_ in self.scelti_draft and not in_corso:   # LEG176: non ha ancora firmato
            return self.rinuncia(id_)
        g = self.per_id[id_]
        if g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        if in_corso:
            if not self._svincolati_aperti():
                raise ValueError("Mancano poche giornate: fino all'estate non si può più tagliare")
            if len(self.u.rosa) <= self.regole.rosa_minima:
                raise ValueError(f"In rosa devono restare almeno {self.regole.rosa_minima} giocatori")
            if self.u.conta(g.ruolo) <= self.regole.minimi[g.ruolo]:
                raise ValueError(f"In rosa devono restare almeno {self.regole.minimi[g.ruolo]} "
                                 + {"Portiere": "portieri", "Difensore": "difensori", "Centrocampista": "centrocampisti",
                                    "Attaccante": "attaccanti"}[g.ruolo])
        if id_ in self.in_scadenza:
            raise ValueError("È già in scadenza")
        mercato.taglia(g, self.u)
        self._ha_lasciato(g, self.utente, rivali.CEDUTO)   # LEG143
        self.liberi.append(g)
        self.notizia(f"Hai tagliato {g.nome}.", "utente")
        if in_corso:
            self._rose_al_motore()
        if self.fase == "svincolati":   # LEG157: anche lui è sul mercato
            m = self._mercato()
            self._sessione(m).sondaggio(self.liberi)

    def rinuncia(self, id_):
        """LEG176: fino all'inizio della stagione l'utente può non firmare un giovane che ha scelto al draft. Diventa svincolato
        e nel monte non resta niente."""
        g = self.per_id[id_]
        if id_ not in self.scelti_draft or g.squadra != self.utente or self.fase not in ("draft", "scambi", "svincolati", "completamento"):
            raise ValueError("Si può rinunciare solo ai giovani scelti in questo draft, prima che cominci la stagione")
        mercato.rinuncia(g, self.u)
        self.scelti_draft.remove(id_)
        self.liberi.append(g)
        self.notizia(f"Hai rinunciato a {g.nome}: diventa svincolato.", "utente")
        if self.fase == "svincolati":
            self._sessione(self._mercato()).sondaggio(self.liberi)

    # ------------------------------------------------------------ draft annuale (LEG09-LEG10)
    def _registra_lotteria(self, estrazione, ordine):
        """LEG130: chi partecipava con quale probabilità della prima scelta, chi è stato estratto e la notizia."""
        posto = {s.numero: k + 1 for k, s in enumerate(self.ultima_classifica)}
        totale = sum(p for _, p in estrazione["partecipanti"])
        estratte = [s.numero for s in estrazione["estratte"]]
        scelta = {s.numero: k + 1 for k, s in enumerate(ordine)}
        lot = {"stagione": self.stagione, "scelte": len(estratte),
               "partecipanti": [{"n": s.numero, "nome": self.nome(s.numero), "posto": posto[s.numero],
                                 "quota": round(100 * p / totale, 1), "scelta": scelta[s.numero]}
                                for s, p in estrazione["partecipanti"]],
               "estratte": estratte}
        self.lotterie.append(lot)
        primo = next(x for x in lot["partecipanti"] if x["n"] == estratte[0])
        self.notizia(f"Lotteria del draft: la prima scelta va a {primo['nome']} ({primo['posto']}ª in classifica, "
                     f"{_crediti(primo['quota'])}% di probabilità).", "lega")
        mio = next((x for x in lot["partecipanti"] if x["n"] == self.utente), None)
        if mio:
            self.notizia(f"Lotteria del draft: sceglierai per {mio['scelta']}° (eri {mio['posto']}° in classifica, "
                         f"{_crediti(mio['quota'])}% di probabilità per la prima scelta).", "utente")
        return lot

    def _prepara_draft(self):
        estrazione = {}
        ordine = sd.ordine_annuale(self.ultima_classifica, self.regole, self.rnd, estrazione)
        self.ordine_annuale = ordine
        self.lotteria = self._registra_lotteria(estrazione, ordine) if estrazione else None
        if self.prossima_classe is not None:   # LEG124: formata a inizio stagione
            classe, self.prossima_classe = self.prossima_classe, None
        else:
            classe, _ = sd.estrai_classe(self.riserva, self.regole, self.rnd)
        ai = self.ai()
        cn.osservatori(ai, classe, self.liberi, sd.priorita_osservatori(ai, self.regole))
        for g in classe:
            cn.incarico(self.u, g, cn.CLASSE)
        self.candidati = sd.Candidati(classe, sd.chiave_candidati(self.regole))
        proprietario = scambi.proprietari(self.squadre, self.stagione)   # LEG94: chi possiede la scelta la usa
        turni, origini = [], []
        for giro in range(1, self.regole.giri_annuali + 1):
            for s in ordine:
                turni.append(proprietario.get((s.numero, giro), s).numero)
                origini.append(s.numero)
        self.draft = {"tipo": "annuale", "turni": turni, "indice": 0, "scelte": [], "origini": origini,
                      "avviato": False}
        self.fase = "draft"
        self.scelti_draft = []
        n = len(self.squadre)
        self._nuovo_previsto("prima del draft", classe, turni=list(zip(turni[:n], origini[:n])))   # LEG178
        self.draft["previsto"] = [x[2] for x in self.previsto["uscite"][-1]["scelte"]] if classe else []
        self._apri_finestra_draft()
        scambi.proposte_all_utente(self.u, self.squadre, self.tetto, self.rnd, self.finestra_scambi, ROSA_MASSIMA)
        self._avvisa_proposte()

    # ------------------------------------------------------------ scambi (LEG78-LEG82, LEG91-LEG95)
    FASI_SCAMBI = ("draft", "scambi", "stagione", "meta_stagione")

    def _apri_finestra_draft(self):
        """LEG171: durante il draft annuale scambia solo l'utente; le scelte di quel draft hanno il loro numero vero. Non
        usa il caso."""
        self.finestra_scambi = scambi.Finestra()
        self._prevedi(False)
        scambi.prepara_inserimento(self.squadre, self.stato_intesa)
        scambi.nel_draft(self.squadre, self.draft["origini"], self.draft["indice"], self.stagione)

    def _turni_draft(self):
        """Dopo uno scambio durante il draft: a chi tocca ogni scelta non ancora fatta."""
        d, n = self.draft, len(self.squadre)
        di_chi = scambi.proprietari(self.squadre, self.stagione)
        for k in range(d["indice"], len(d["turni"])):
            d["turni"][k] = di_chi[d["origini"][k], k // n + 1].numero

    def _apri_andata(self):
        """LEG168: la finestra del girone d'andata, dall'inizio del campionato. Non usa il caso."""
        self.finestra_scambi = scambi.apri_andata(self.squadre, self.stato_intesa, self.salute, self._restano(),
                                                  self.stagione == 1, {self.utente})

    def _avvisa_proposte(self):
        n = len(self.finestra_scambi.ricevute)
        if n:
            self.notizia(f"Hai ricevuto {n} propost{'a' if n == 1 else 'e'} di scambio.", "utente")

    def _notizia_scambio(self, x):
        """Uno scambio tra due club del computer, nella finestra e tra le notizie."""
        testo = (f"{self.nome(x['da'])} cede {self._elenca(x['cede_da'])} a {self.nome(x['a'])} "
                 f"per {self._elenca(x['cede_a'])}.")
        self.finestra_scambi.computer.append(testo)
        self.notizia("Scambio: " + testo, "lega")

    def _mercato_giornata(self):
        """LEG168-LEG170: dopo ogni giornata gli scambi dell'andata, le proposte all'utente e i sostituti degli
        infortunati, come in carriera()."""
        c, f = self.campionato, self.finestra_scambi
        if c.finito:
            return
        n, totale = c.numero_giornata, len(c.giornate)
        if f is not None and f.andata and not c.a_meta:
            for x in scambi.giornata_in_stagione(self.squadre, self.tetto, self.rnd, f, self.salute, totale - n,
                                                 {self.utente}):
                self._notizia_scambio(x)
            p = scambi.proposta_in_stagione(self.u, self.squadre, self.tetto, self.rnd, f, ROSA_MASSIMA)
            if p:
                self.numero_proposta += 1
                self.notizia(f"{self.nome(p['club'])} ti propone uno scambio: {self._elenca(p['cede_s'])} per "
                             f"{self._elenca(p['cede_u'])}. Vale {scambi.DURATA_RICEVUTA} giornate.", "utente")
        if mercato.aperto(n, totale):
            prima = {g.id: g.ex_squadra for g in self.liberi}
            for s, g, x in mercato.sostituti(self.squadre, self.liberi, self.tetto, self.salute, self.rnd,
                                             self._valuta_fissa, sd.chiave_candidati(self.regole), {self.utente}):
                self._registra_firme({g.id: prima[g.id]})
                self.notizia(f"{self.nome(s.numero)} firma {g.nome} fino a fine stagione: sostituisce {x.nome}, infortunato.",
                             "mercato")
        for g in self.liberi:   # chi non ha un club guarisce lo stesso
            stato = self.salute.get(g.id)
            if stato is not None and stato.fuori > 0:
                stato.fuori -= 1
        self._rose_al_motore()

    def _prevedi(self, meta):
        """I numeri attesi delle scelte e i progetti dei club (LEG159, LEG161), all'apertura di una finestra."""
        parziale = [self.squadre[i] for i in self.campionato.classifica_parziale()] if meta else None
        scambi.prevedi(self.squadre, parziale, senza={self.utente})

    def _apri_finestra(self, meta):
        """Apre una finestra di scambi: i club del computer scambiano tra loro (LEG91) e fanno proposte all'utente
        (LEG92). A metà stagione (LEG93) tutti tornano scambiabili e gli infortunati valgono secondo la diagnosi."""
        f = self.finestra_scambi = scambi.Finestra(scambi.PROPOSTE_META if meta else scambi.PROPOSTE_MASSIME, meta)
        if meta:
            for s in self.squadre:
                for g in s.rosa:
                    g.bloccato = False
            scambi.segna_assenze(self.squadre, self.salute, len(self.squadre) - 1)
        self._prevedi(meta)
        scambi.prepara_inserimento(self.squadre, self.stato_intesa, 0.5 if meta else 1.0)   # LEG103
        for x in scambi.tra_computer(self.squadre, self.tetto, self.rnd, f.massimo, esclusi={self.utente}):
            self._notizia_scambio(x)
        scambi.proposte_all_utente(self.u, self.squadre, self.tetto, self.rnd, f, ROSA_MASSIMA)
        if meta:
            self._chiede_tecnico_rinforzo("meta")   # LEG140
        self._avvisa_proposte()
        self._rose_al_motore()

    def _chiudi_finestra(self):
        if self.finestra_scambi is not None and self.finestra_scambi.meta:
            scambi.azzera_assenze(self.squadre)
            self._rose_al_motore()
        self.finestra_scambi = None

    def _rose_al_motore(self):
        """Le rose cambiate con scambi, firme e tagli passano al campionato in corso (LEG93, LEG168-LEG170)."""
        c = self.campionato
        if c is None or c.finito or self.per_motore is None:
            return
        nuove = {i: mp.rosa_per_motore(s, DATI) for i, s in enumerate(self.squadre)
                 if {x.id for x, _ in self.per_motore[i]["rosa"]} != {g.id for g in s.rosa}}
        c.aggiorna_rose(nuove)
        if nuove and self.fase == "stagione":   # a metà stagione ci pensa risolvi_meta
            self._vita_al_motore()

    def _nome_elemento(self, x):
        if isinstance(x, scambi.Crediti):
            return f"{_crediti(x.importo)} crediti"
        if isinstance(x, scambi.Scelta):
            return f"la scelta del {x.giro}° giro di {self.nome(x.origine)} (draft della stagione {x.anno})"
        return x.nome

    def _elenca(self, cede):
        return ", ".join(self._nome_elemento(x) for x in cede)

    def _vista_elemento(self, x):
        if isinstance(x, scambi.Crediti):
            return {"id": x.id, "crediti": x.importo, "nome": f"{_crediti(x.importo)} crediti"}
        if isinstance(x, scambi.Scelta):
            return {"id": x.id, "scelta": True, "giro": x.giro, "di": self.nome(x.origine), "anno": x.anno,
                    "sua": x.origine == self.utente, "nome": f"Scelta del {x.giro}° giro, draft {x.anno} ({self.nome(x.origine)})",
                    "previsto": None if x.tra else x.numero_previsto, "certo": x.certo, "tra": x.tra, "bloc": x.bloccato}
        return self.breve(x)

    def _vista_scelte(self, s):
        return [self._vista_elemento(x) for x in sorted(s.scelte, key=lambda x: (x.anno, x.giro, x.origine != s.numero,
                                                                                 x.origine))]

    def _vista_progetto(self, s):
        """LEG159: il progetto di un club del computer nell'ultima finestra di scambi, con quello che vuol dire."""
        k = getattr(s, "progetto", None)
        return None if k is None or s.numero == self.utente else {"id": k, "nome": PROGETTI[k][0], "testo": PROGETTI[k][1]}

    def _vista_proposta(self, s, cede_u, cede_s):
        """Una proposta tra l'utente e il club s, con l'effetto sull'undici secondo le stime dell'utente."""
        valori = {g.id: self.stima(g)[0] for g in self.u.rosa + s.rosa}
        prima, _ = scambi.undici(self.u.rosa, valori)
        dopo, _ = scambi.undici(scambi.dopo(self.u.rosa, cede_u, cede_s), valori)
        return {"club": s.numero, "nome": self.nome(s.numero), "legami": self._avviso_legami(cede_u),
                "dai": [self._vista_elemento(x) for x in cede_u],
                "ricevi": [self._vista_elemento(x) for x in cede_s], "undici": [round(prima, 1), round(dopo, 1)]}

    def _elemento(self, s, id_):
        if isinstance(id_, str) and id_.startswith("CR"):   # LEG111: crediti della cassa
            try:
                importo = round(float(id_[2:].replace(",", ".")), 1)
            except ValueError:
                raise ValueError("Importo non valido") from None
            if importo <= 0:
                raise ValueError("Importo non valido")
            return scambi.Crediti(importo)
        for x in s.scelte:
            if x.id == id_:
                return x
        try:
            return self.per_id[id_]
        except KeyError:
            raise ValueError("Giocatore sconosciuto") from None

    def _parti_scambio(self, club, dai, ricevi):
        if self.fase not in self.FASI_SCAMBI or self.finestra_scambi is None:
            raise ValueError("La finestra degli scambi è chiusa")
        club = int(club)
        if club == self.utente or not 0 <= club < len(self.squadre):
            raise ValueError("Scegli un altro club")
        s = self.squadre[club]
        return s, [self._elemento(self.u, i) for i in dai], [self._elemento(s, i) for i in ricevi]

    def anteprima_scambio(self, club, dai=(), ricevi=()):
        """Effetto dello scambio sul tetto dei due club e sull'undici dell'utente secondo le sue stime."""
        s, cede_u, cede_s = self._parti_scambio(club, dai, ricevi)
        u = self.u

        def monti(x, via, arriva):
            prima = mercato.monte(x)
            return [round(prima, 2), round(prima - sum(g.stipendio for g in via) + sum(g.stipendio for g in arriva), 2)]
        vista = self._vista_proposta(s, cede_u, cede_s)
        f = self.finestra_scambi
        return {"club": s.numero, "nome": self.nome(s.numero), "monte_tuo": monti(u, cede_u, cede_s),
                "monte_loro": monti(s, cede_s, cede_u), "tetto": self._cifra_tetto(self.tetto),
                "undici": vista["undici"], "legami": vista["legami"], "rimaste": f.rimaste(s.numero),
                "cassa_tua": round(cassa_.disponibile(u), 2), "cassa_loro": round(cassa_.disponibile(s), 2),
                "prezzi": {g.id: self._prezzo(g) for g in s.rosa},
                "scelte_tue": self._vista_scelte(u), "scelte_loro": self._vista_scelte(s),
                "progetto": self._vista_progetto(s),
                "ostacoli": scambi.ostacoli(u, s, cede_u, cede_s, self.tetto, ROSA_MASSIMA, mercato.ROSA_MASSIMA_IA,
                                            self._nome_scambio) if (cede_u or cede_s) else []}

    def _nome_scambio(self, s):
        return "il tuo club" if s.numero == self.utente else self.nome(s.numero)

    def _scambio_fatto(self, s, cede_u, cede_s, come=""):
        self.notizia(f"Scambio con {self.nome(s.numero)}{come}: ceduti {self._elenca(cede_u)}, arrivano "
                     f"{self._elenca(cede_s)}.", "utente")
        self._rose_al_motore()

    def proponi_scambio(self, club, dai, ricevi):
        """Restituisce (accettata, motivo, controproposta del club o None) (LEG80, LEG92)."""
        s, cede_u, cede_s = self._parti_scambio(club, dai, ricevi)
        self._stime_fisse(s, self.u.rosa + s.rosa)   # LEG144: le stesse stime delle domande
        accetta, motivo, contro = scambi.proponi(self.u, s, cede_u, cede_s, self.tetto, self.rnd, self.finestra_scambi,
                                                 ROSA_MASSIMA, mercato.ROSA_MASSIMA_IA, self._nome_scambio)
        if accetta:
            self._scambio_fatto(s, cede_u, cede_s)
        esito = self.finestra_scambi.esiti[-1]
        esito["testo"] = f"{self._elenca(cede_u)} per {self._elenca(cede_s)}"
        return accetta, motivo, self._vista_proposta(s, *contro) if contro else None

    def accetta_controproposta(self, club):
        s = self._parti_scambio(club, (), ())[0]
        cede_u, cede_s = scambi.accetta_controproposta(self.u, s, self.finestra_scambi, self.tetto, ROSA_MASSIMA,
                                                       mercato.ROSA_MASSIMA_IA, self._nome_scambio)
        self.finestra_scambi.esiti[-1]["testo"] = f"{self._elenca(cede_u)} per {self._elenca(cede_s)}"
        self._scambio_fatto(s, cede_u, cede_s, " (controproposta)")

    # -------------------------------------------- domande ai club (LEG144)
    def _stime_fisse(self, s, giocatori):
        """Le stime che il club s non ha ancora fatto, da un generatore fisso per club e giocatore: così una domanda e la
        proposta che la segue danno la stessa risposta. Restituisce che cosa ha aggiunto."""
        nuove = []
        for g in giocatori:
            for voci, nome in ((s.conoscenza.scarti, "scarto"), (s.direttore.giudizi if s.direttore else None, "giudizio")):
                if voci is not None and g.id not in voci:
                    voci[g.id] = _caso(self.seme, nome, s.numero, g.id).gauss(0, 1)
                    nuove.append((voci, g.id))
        return nuove

    def _tavolo(self, s):
        return scambi.Tavolo(s, self.u, self.tetto, _caso(self.seme, "tavolo", s.numero),
                             self.finestra_scambi.rifiuti[s.numero], ROSA_MASSIMA, mercato.ROSA_MASSIMA_IA, self._nome_scambio)

    def cerca_offerte(self, dai):
        """«Cerca offerte»: che cosa darebbe ogni club per i miei giocatori o le mie scelte, dalla migliore."""
        if isinstance(dai, str):
            dai = [dai]
        cede_u = self._parti_scambio((self.utente + 1) % len(self.squadre), dai, ())[1]
        if not cede_u or not scambi.giocatori(cede_u) + scambi.scelte_in(cede_u):
            raise ValueError("Scegli chi mettere sul mercato")
        for g in scambi.giocatori(cede_u):
            if g.squadra != self.utente:
                raise ValueError(f"{g.nome} non è nella tua rosa")
            if g.bloccato:
                raise ValueError(f"{g.nome} ha firmato o cambiato club da poco: per ora non si può scambiare")
        trovate = []
        for s in self.ai():
            nuove = self._stime_fisse(s, self.u.rosa + s.rosa)
            try:
                o = scambi.offerta_migliore(self._tavolo(s), cede_u)
            finally:
                for voci, k in nuove:
                    del voci[k]
            if o is not None:
                trovate.append((o[0], s, o[1]))
        trovate.sort(key=lambda x: -x[0])
        if scambi.giocatori(cede_u):
            buone = [x for x in trovate if x[0] >= -scambi.PERDITA_MASSIMA] or trovate[:3]
        else:   # LEG162: per le sole scelte si mostrano solo le offerte che le pagano davvero
            buone = [x for x in trovate if x[0] >= -scambi.PERDITA_MASSIMA * scambi.QUOTA_SENZA_GIOCATORI
                     or scambi.giocatori(x[2]) and x[0] >= -scambi.PERDITA_MASSIMA]
        return {"dai": [self._vista_elemento(x) for x in cede_u], "club": len(trovate),
                "offerte": [self._vista_proposta(s, cede_u, cede_s) for _, s, cede_s in buone[:scambi.OFFERTE_MASSIME]]}

    def chiedi_prezzo(self, id_):
        """«Che cosa volete per lui?»: fino a tre richieste del club di un giocatore, o il motivo per cui non c'è accordo."""
        g = self.per_id.get(id_)
        if g is None or g.squadra is None or g.squadra == self.utente:
            raise ValueError("Non è in un altro club")
        s = self._parti_scambio(g.squadra, (), ())[0]
        nuove = self._stime_fisse(s, self.u.rosa + s.rosa)
        try:
            richieste, motivo = scambi.prezzi_di(self._tavolo(s), g)
        finally:
            for voci, k in nuove:
                del voci[k]
        testo = None
        if not richieste:
            if g.bloccato:
                testo = f"{g.nome} ha firmato da poco: non si può scambiare fino alla prossima finestra."
            elif motivo and motivo.startswith("regole: "):
                testo = f"Un accordo ci sarebbe, ma le regole lo impediscono: {motivo[8:]}."
            else:
                testo = "Con quello che avete da offrire non lo cediamo: per noi vale di più."
        return {"id": g.id, "nome": g.nome, "club": s.numero, "nome_club": self.nome(s.numero), "motivo": testo,
                "chiede": sp.chiede(g), "richieste": [self._vista_proposta(s, c, [g]) for c in richieste]}

    def accetta_offerta(self, club, dai, ricevi):
        """Conclude uno scambio visto con «Cerca offerte» o «Che cosa volete per lui?»: non consuma proposte."""
        s, cede_u, cede_s = self._parti_scambio(club, dai, ricevi)
        problemi = scambi.ostacoli(self.u, s, cede_u, cede_s, self.tetto, ROSA_MASSIMA, mercato.ROSA_MASSIMA_IA,
                                   self._nome_scambio)
        if problemi:
            raise ValueError("; ".join(problemi))
        self._stime_fisse(s, self.u.rosa + s.rosa)
        f = self.finestra_scambi
        accetta, _, _, _ = scambi.valuta(s, self.u, cede_s, cede_u, self.tetto, _caso(self.seme, "tavolo", s.numero),
                                         f.rifiuti[s.numero])
        if not accetta:
            raise ValueError(f"{self.nome(s.numero)} non è più d'accordo: chiedi di nuovo")
        scambi.esegui(self.u, s, cede_u, cede_s)
        f.contro.pop(s.numero, None)
        f.esiti.append({"club": s.numero, "cede": [g.id for g in cede_u], "riceve": [g.id for g in cede_s],
                        "accettato": True, "motivo": "Accordo trovato.",
                        "testo": f"{self._elenca(cede_u)} per {self._elenca(cede_s)}"})
        self._scambio_fatto(s, cede_u, cede_s)

    def rifiuta_controproposta(self, club):
        self._parti_scambio(club, (), ())
        self.finestra_scambi.contro.pop(int(club), None)

    def _ricevuta(self, indice):
        self._parti_scambio((self.utente + 1) % len(self.squadre), (), ())
        indice = int(indice)
        if not 0 <= indice < len(self.finestra_scambi.ricevute):
            raise ValueError("Proposta non più disponibile")
        return indice

    def accetta_proposta(self, indice):
        """Accetta la proposta numero `indice` ricevuta da un club del computer (LEG92)."""
        indice = self._ricevuta(indice)
        s = self.squadre[self.finestra_scambi.ricevute[indice]["club"]]
        p = scambi.accetta_ricevuta(self.u, s, self.finestra_scambi, indice, self.tetto, ROSA_MASSIMA,
                                    mercato.ROSA_MASSIMA_IA, self._nome_scambio)
        self.finestra_scambi.esiti[-1]["testo"] = f"{self._elenca(p['cede_u'])} per {self._elenca(p['cede_s'])}"
        self._scambio_fatto(s, p["cede_u"], p["cede_s"], " (sua proposta)")

    def rifiuta_proposta(self, indice):
        indice = self._ricevuta(indice)
        p = self.finestra_scambi.ricevute.pop(indice)
        self.notizia(f"Hai rifiutato la proposta di {self.nome(p['club'])}.", "utente")

    def _vista_scambi(self):
        f = self.finestra_scambi
        u = self.u

        def valida(club, cede_u, cede_s):
            return not scambi.ostacoli(u, self.squadre[club], cede_u, cede_s, self.tetto, ROSA_MASSIMA,
                                       mercato.ROSA_MASSIMA_IA)
        f.ricevute = [p for p in f.ricevute if valida(p["club"], p["cede_u"], p["cede_s"])]
        f.contro = {k: v for k, v in f.contro.items() if valida(k, *v)}
        return {"esiti": [{"club": self.nome(e["club"]), "testo": e.get("testo", ""), "accettato": e["accettato"],
                           "motivo": e["motivo"]} for e in f.esiti][::-1],
                "rimaste": {s.numero: f.rimaste(s.numero) for s in self.squadre if s.numero != self.utente},
                "massimo": scambi.MASSIMO_PER_PARTE, "massimo_scelte": scambi.MASSIMO_SCELTE,
                "proposte": f.massimo, "meta": f.meta, "andata": f.andata,
                "ricevute": [{**self._vista_proposta(self.squadre[p["club"]], p["cede_u"], p["cede_s"]), "indice": k,
                              "scade": scambi.DURATA_RICEVUTA - (f.giornata - p["g"]) if "g" in p else None}
                             for k, p in enumerate(f.ricevute)],
                "contro": [self._vista_proposta(self.squadre[k], *v) for k, v in f.contro.items()],
                "computer": list(f.computer), "scelte_tue": self._vista_scelte(u),
                "progetti": {s.numero: self._vista_progetto(s)["id"] for s in self.ai() if self._vista_progetto(s)},
                "cassa": round(cassa_.disponibile(u), 2)}

    def chiudi_scambi(self):
        if self.fase != "scambi":
            raise ValueError("La finestra degli scambi è chiusa")
        self._chiudi_finestra()
        self.offerte, self.offerte_anni, self.esito_mercato = {}, {}, []
        self.fase = "svincolati"
        self.mercato_estate, self.risposte = None, {}
        self._mercato()

    # ------------------------------------------------------------ svincolati (LEG28)
    def spazio(self):
        return self.tetto - mercato.monte(self.u)

    @staticmethod
    def _cifra_tetto(x):
        """Tetto o spazio per l'app: None senza tetto (il JSON non ha l'infinito)."""
        return round(x, 2) if math.isfinite(x) else None

    def _valuta_fissa(self, s, g):
        self._stime_fisse(s, (g,))
        return s.stima_attuale(g, self.rnd)

    def _sessione(self, m):
        return mercato.Sessione(m, self.squadre, self.tetto, self.regole, sd.bisogno_posizione, valuta=self._valuta_fissa,
                                chiave=sd.chiave_candidati(self.regole), utente=self.utente, offerte=self.offerte,
                                durate=self.offerte_anni, contatori=self.contatori)

    def _mercato(self):
        """LEG157: il mercato di quest'estate, aperto se non lo è ancora. Il suo caso è fisso, così guardare non lo
        cambia."""
        if self.mercato_estate is None:
            scambi.prepara_inserimento(self.squadre, self.stato_intesa)   # LEG103
            self.mercato_estate = mercato.Mercato(f"{self.seme}|mercato|{self.stagione}")
            self._sessione(self.mercato_estate).sondaggio(self.liberi)
        return self.mercato_estate

    def offri(self, id_, stipendio, anni=None):
        if self.fase != "svincolati":
            raise ValueError("Il mercato non è aperto")
        g = self.per_id[id_]
        if g not in self.liberi:
            raise ValueError("Non è svincolato")
        stipendio = round(float(stipendio), 2)
        anni = int(anni) if anni else mercato.durata(g)
        if anni not in mercato.durate(g):
            raise ValueError("Durata non possibile")
        if g.id in self.u.tagliati:   # LEG167
            raise ValueError(mercato.NON_SI_RIPRENDE)
        if g.ex_squadra == self.utente and sp.rifiuta(g):   # LEG137
            raise ValueError(f"{g.nome} se n'è andato scontento: non torna da te")
        if stipendio < mercato.MINIMO:
            raise ValueError(f"Lo stipendio minimo è {mercato.MINIMO}")
        if len(self.u.rosa) + len(self.offerte) + (id_ not in self.offerte) > ROSA_MASSIMA:
            raise ValueError(f"Rosa massima {ROSA_MASSIMA}")
        altre = sum(v for k, v in self.offerte.items() if k != id_)
        if altre + stipendio > self.spazio() + 1e-9:
            raise ValueError("Le offerte superano lo spazio nel tetto ingaggi")  # mai senza tetto: spazio infinito
        self.offerte[id_], self.offerte_anni[id_] = stipendio, anni

    def ritira_offerta(self, id_):
        self.offerte.pop(id_, None)
        self.offerte_anni.pop(id_, None)

    def giornata_mercato(self):
        """LEG157: una giornata del mercato degli svincolati, con le offerte dell'utente; l'ultima lo chiude."""
        if self.fase != "svincolati":
            raise ValueError("Il mercato non è aperto")
        m = self._mercato()
        prima = {g.id: g.ex_squadra for g in self.liberi}
        sessione = self._sessione(m)
        self.liberi = sessione.giornata(self.liberi)
        for id_, offerta in list(self.offerte.items()):
            g = self.per_id[id_]
            if g.squadra == self.utente:
                esito = f"firma per {_stagioni(g.anni)} a {_crediti(g.stipendio)}"
                self.notizia(f"{g.nome} firma con te ({_stagioni(g.anni)}, {_crediti(g.stipendio)} crediti).", "utente")
            elif g.squadra is not None:
                esito = f"sceglie {self.nome(g.squadra)}, {_stagioni(g.anni)} a {_crediti(g.stipendio)}"
                self.notizia(f"{g.nome} rifiuta la tua offerta e sceglie {self.nome(g.squadra)}.", "utente")
            elif m.finito:
                esito = "nessuna firma: l'offerta non entrava nel tetto"
            else:
                continue
            self.esito_mercato.append({"id": id_, "nome": g.nome, "offerta": offerta, "esito": esito})
            if not m.finito:
                self.ritira_offerta(id_)
        for id_, ex in prima.items():
            g = self.per_id[id_]
            if g.squadra is not None and g.squadra != self.utente and (ex == self.utente or g.fascia in "SA"):
                self.notizia(f"{g.nome} firma con {self.nome(g.squadra)}.", "mercato")
        self._registra_firme(prima)
        self.risposte = {} if m.finito else {id_: sessione.risposta(self.per_id[id_]) for id_ in self.offerte}
        if m.finito:
            self.offerte, self.offerte_anni = {}, {}
            self.fase = "completamento"

    def chiudi_mercato(self):
        """LEG157: tutte le giornate che restano, con le offerte di adesso."""
        if self.fase != "svincolati":
            raise ValueError("Il mercato non è aperto")
        while self.fase == "svincolati":
            self.giornata_mercato()

    def _risposta_svincolato(self, g):
        """LEG158: la risposta di uno svincolato all'offerta dell'utente, in parole, con quello che chiede per la durata
        offerta. None se non gli ha ancora risposto."""
        r = self.risposte.get(g.id)
        if r is None:
            return None
        offerta, anni = self.offerte.get(g.id), self.offerte_anni.get(g.id) or mercato.durata(g)
        chiede = None if r["chiede"] is None else mercato.cifra(r["chiede"], g, anni)
        altre = sum(v for k, v in self.offerte.items() if k != g.id)
        spazio = self.spazio() - altre
        costo = None if chiede is None else f"{_crediti(chiede)} crediti a stagione per {_stagioni(anni)}"
        if chiede is not None and chiede > spazio + 1e-9:
            costo += ", ma adesso non entrano nel tetto"
        stato, vicino = "aspetta", self.nome(r["vicino"]) if r["vicino"] is not None else None
        if offerta is not None and offerta > spazio + 1e-9:
            stato, testo = "ferma", "Non può firmare con te: la tua offerta non entra più nel tetto."
        elif offerta is not None and chiede is not None and chiede <= offerta + 1e-9:
            stato, testo = "bene", "Ci pensa: la tua offerta gli va bene, se domani non ne arriva una migliore."
        elif vicino:
            stato = "vicino"
            testo = f"Sta per firmare con {vicino}: " + ("i soldi non bastano a fargli cambiare idea." if costo is None
                                                         else f"per convincerlo servono {costo}.")
        elif costo is None:
            testo = "Aspetta: i soldi non bastano, cerca un posto più importante o una squadra più forte."
        else:
            testo = f"Aspetta: per firmare domani chiede {costo}."
        return {"stato": stato, "testo": testo, "chiede": chiede, "anni": anni}

    def _vista_mercato(self):
        """LEG157: a che giornata è il mercato e le firme più ricche dell'ultima."""
        m = self._mercato()
        ieri = sorted((f for f in m.firme if f[0] == m.giorno), key=lambda f: (-f[3], f[1]))
        firme = []
        for _, id_, club, stipendio, anni in ieri[:8]:
            g = self.per_id[id_]
            firme.append({"id": id_, "nome": g.nome, "pos": g.posizione, "club": self.nome(club), "n": club,
                          "stipendio": round(stipendio, 2), "anni": anni})
        return {"giorno": m.giorno + 1, "giorni": mercato.GIORNATE, "ieri": len(ieri), "firmati": len(m.firme),
                "firme": firme}

    # ------------------------------------------------------------ mercato (LEG125-LEG128)
    def _registra_scambio(self, a, b, cede_a, cede_b):
        """Chiamata da scambi.esegui dopo ogni scambio (anche tra club del computer)."""
        solo_crediti = [all(isinstance(x, scambi.Crediti) for x in c) and c for c in (cede_a, cede_b)]
        tipo = "acquisto" if any(solo_crediti) else "scambio"
        stagione, quando = self._quando()
        self.movimenti.append({"s": stagione, "f": quando, "tipo": tipo, "club": [a.numero, b.numero],
                               "cede": [self._elenca(cede_a) or "niente", self._elenca(cede_b) or "niente"]})
        for da, verso, cede in ((a, b, cede_a), (b, a, cede_b)):   # LEG137, LEG142, LEG143
            for g in scambi.giocatori(cede):
                self._ha_lasciato(g, da.numero, rivali.ANDATO if sp.chiede(g) else rivali.CEDUTO)
                sp.riparti(g)
                if g.fascia == "S":
                    rivali.scalda(self.caldo, a.numero, b.numero, rivali.STELLA)
        if self.fase == "draft":
            self._turni_draft()   # LEG171

    def _quando(self):
        """(stagione, momento) di un movimento di adesso: quelli dell'estate valgono per la stagione che comincia."""
        if self.fase == "meta_stagione":
            return self.stagione, "metà stagione"
        return (self.stagione, "stagione") if self.fase == "stagione" else (self.stagione + 1, "estate")

    def _registra_firme(self, prima):
        """prima: {id: club di prima} degli svincolati prima di una sessione di firme."""
        stagione, quando = self._quando()
        for id_, ex in prima.items():
            g = self.per_id.get(id_)
            if g is None or g.squadra is None:
                continue
            if g.squadra != ex:   # LEG137, LEG143: cambia club
                if ex is not None:
                    self._ha_lasciato(g, ex, rivali.ANDATO if sp.umore(g) < sp.SCONTENTO else rivali.CEDUTO)
                sp.riparti(g)
            self.movimenti.append({"s": stagione, "f": quando, "tipo": "firma", "club": [g.squadra],
                                   "da": ex, "testo": f"{g.nome} firma per {g.anni} "
                                   f"stagion{'e' if g.anni == 1 else 'i'} a {_crediti(g.stipendio)} crediti"})
        del self.movimenti[:-3000]

    def vista_movimenti(self, club=None, stagione=None, tipo=None):
        righe = []
        for m in reversed(self.movimenti):
            if club is not None and int(club) not in m["club"] and m.get("da") != int(club):
                continue
            if stagione is not None and m["s"] != int(stagione):
                continue
            if tipo and m["tipo"] != tipo:
                continue
            r = {"s": m["s"], "f": m["f"], "tipo": m["tipo"], "club": [self.nome(c) for c in m["club"]],
                 "n": list(m["club"])}
            if m["tipo"] in ("scambio", "acquisto"):
                r["cede"] = m["cede"]
            else:
                r["testo"] = m["testo"]
                if m.get("da") is not None:
                    r["da"] = self.nome(m["da"])
            righe.append(r)
            if len(righe) >= 300:
                break
        return {"movimenti": righe, "stagioni": sorted({m["s"] for m in self.movimenti}, reverse=True)}

    def mercato_cerca(self, filtro=None):
        """LEG125: i giocatori degli altri club con stima, contratto e prezzo di riferimento."""
        f = filtro or {}
        club = f.get("club")
        testo = (f.get("testo") or "").lower().strip()
        righe = []
        for s in self.squadre:
            if s.numero == self.utente or (club not in (None, "") and s.numero != int(club)):
                continue
            for g in s.rosa:
                if f.get("ruolo") and g.ruolo != f["ruolo"]:
                    continue
                if f.get("pos") and g.posizione != f["pos"] and f["pos"] not in g.secondarie:
                    continue
                if f.get("eta_max") and g.eta > int(f["eta_max"]):
                    continue
                if testo and testo not in g.nome.lower():
                    continue
                d = self.breve(g)
                if f.get("stima_min") and d["stima"] < int(f["stima_min"]):
                    continue
                d["prezzo"] = self._prezzo(g)
                if f.get("prezzo_max") not in (None, "") and d["prezzo"] > float(f["prezzo_max"]):
                    continue
                d["nome_club"] = self.nome(s.numero)
                righe.append(d)
        ordine = f.get("ordine", "stima")
        chiave = {"prezzo": lambda d: (d["prezzo"], -d["stima"]), "eta": lambda d: (d["eta"], -d["stima"]),
                  "potenziale": lambda d: self._per_potenziale(self.per_id[d["id"]])}.get(ordine, lambda d: -d["stima"])
        righe.sort(key=chiave)
        return {"giocatori": righe[:80], "totale": len(righe),
                "finestra": getattr(self, "finestra_scambi", None) is not None and self.fase in self.FASI_SCAMBI}

    def _restano_per_anticipato(self):
        """Stagioni di contratto che devono restare: 1 in estate (dopo le scadenze), 2 a metà stagione (LEG126)."""
        return 1 if self.fase in self.FASI_ESTATE else 2 if self.fase == "meta_stagione" else None

    def _anticipato(self, g):
        restano = self._restano_per_anticipato()
        if restano is None:
            return None, "Si rinnova in anticipo in estate o a metà stagione"
        if g.id in self.in_scadenza:
            return None, "È in scadenza: si decide tra i rinnovi"
        if getattr(g, "rinnovo_stagione", None) == self.stagione:
            return None, "Già rinnovato in questa stagione"
        if not mercato.rinnovabile_in_anticipo(g, restano):
            if getattr(g, "durata", 0) == 1 or (getattr(g, "durata", 0) == 0 and g.anni < 2):
                return None, "Il contratto in corso era di una sola stagione"
            return None, "È all'ultima stagione di contratto: si rinnova alla scadenza"
        motivo = self._no_di_rinnovo(g)   # LEG137, LEG145
        if motivo:
            return None, motivo
        anni = next((n for n in [mercato.durata(g)] + mercato.durate(g)[::-1] if n > g.anni), None)
        if anni is None:
            return None, "Alla sua età il nuovo contratto non sarebbe più lungo di quello in corso"
        stipendio = max(mercato.richiesta(g, anni, self._no(g)), g.stipendio)
        entra = stipendio <= g.stipendio + 1e-9 or mercato.monte(self.u) - g.stipendio + stipendio <= self.tetto + 1e-9
        return {"stipendio": round(stipendio, 2), "anni": anni, "entra": entra}, None

    def vista_contratti(self):
        righe = []
        for g in sorted(self.u.rosa, key=lambda g: -self.stima(g)[0]):
            d = self.breve(g)
            d["durata"] = getattr(g, "durata", 0) or None
            nuovo, motivo = self._anticipato(g)
            d["nuovo"], d["motivo"] = nuovo, motivo
            righe.append(d)
        return {"giocatori": righe, "tetto": self._cifra_tetto(self.tetto), "monte": round(mercato.monte(self.u), 2),
                "aperto": self._restano_per_anticipato() is not None}

    STAGIONI_STIPENDI = 5   # quante stagioni può durare un contratto, opzione dell'esordiente compresa

    def vista_stipendi(self, numero=None):
        """LEG180: gli stipendi di un club stagione per stagione, con chi scade quando. Le stagioni dell'opzione si vedono a
        parte: le decide il club, e non contano nel totale."""
        numero = self.utente if numero is None else int(numero)
        s, mio = self.squadre[numero], numero == self.utente
        finita = self.fase in ("fine_stagione", "esonerato", "fine_carriera")   # quella appena giocata non conta più
        prima = self.stagione + (finita or self.fase in self.FASI_ESTATE)
        quante = self.STAGIONI_STIPENDI
        righe, totali, conta = [], [0.0] * quante, [0] * quante
        for g in s.rosa:
            stipendio, anni, opzione = g.stipendio, max(0, g.anni - finita), g.esordiente and g.opzione
            if mio and g.id in self.in_scadenza:
                anni, tipo = 0, self.decisioni.get(g.id, "libera")
                if tipo != "libera":   # già deciso tra i rinnovi
                    stipendio, opzione = self._stipendio_rinnovo(g, tipo), False
                    anni = (mercato.OPZIONE_ESORDIENTE if tipo == "opzione" else self.accordi[g.id][1] if tipo == "accordo"
                            else mercato.durata(g))
            anni = min(anni, quante)
            for k in range(anni):
                totali[k] += stipendio
                conta[k] += 1
            in_piu = min(mercato.OPZIONE_ESORDIENTE, quante - anni) if opzione else 0
            righe.append({"id": g.id, "nome": g.nome, "pos": g.posizione, "eta": g.eta, "stip": round(stipendio, 2), "anni": anni,
                          "opzione": in_piu, "stip_opzione": round(stipendio * mercato.AUMENTO_OPZIONE, 2) if in_piu else None,
                          "prelazione": bool(g.esordiente and not opzione and g.eta + anni <= mercato.ETA_PRELAZIONE)})
        righe.sort(key=lambda r: (-r["stip"], r["nome"]))
        morto = 0.0 if finita else s.morto
        totali[0] += morto
        persone = [[nome, x.nome, round(getattr(x, "stipendio", 0.0), 2), max(0, getattr(x, "anni", 1) or 0)]
                   for nome, x in [("Tecnico", s.tecnico)] + [(staff.NOMI_RUOLI[r], staff.attuale(s, r)) for r in staff.RUOLI]
                   if x is not None] if mio else []
        return {"numero": numero, "nome": self.nome(numero), "stagioni": [prima + k for k in range(quante)], "righe": righe,
                "totali": [round(x, 2) for x in totali], "conta": conta, "morto": round(morto, 2),
                "tetto": self._cifra_tetto(self.tetto), "persone": persone, "aumento": mercato.AUMENTO_OPZIONE}

    # -------------------------------------------- trattative sui contratti (LEG145)
    def _no(self, g):
        """Quante volte ha già detto di no in questa trattativa (vale fino alla stagione dopo)."""
        s, n = self.no_contratto.get(g.id, (0, 0))
        return n if s == self.stagione else 0

    def _no_di_rinnovo(self, g):
        if sp.rifiuta(g):
            return "È troppo scontento: non vuole rinnovare"
        if self._no(g) >= mercato.NO_MASSIMI:
            return "Le trattative sono saltate: se ne riparla la prossima stagione"
        return None

    def _svincolati_aperti(self):
        """LEG169: durante la stagione gli svincolati firmano, e si può tagliare, finché non manca meno di un quarto del
        campionato."""
        c = self.campionato
        return self.fase in ("stagione", "meta_stagione") and mercato.aperto(c.numero_giornata, len(c.giornate))

    def _tipo_svincolato(self, g):
        """('svincolato', None) se durante la stagione può firmare con l'utente, altrimenti (None, motivo)."""
        if not self._svincolati_aperti():
            return None, "Fino all'estate gli svincolati non firmano più"
        if g.id in self.u.tagliati:
            return None, mercato.NON_SI_RIPRENDE
        if g.ex_squadra == self.utente and sp.rifiuta(g):
            return None, "Se n'è andato scontento: non torna da te"
        if len(self.u.rosa) >= ROSA_MASSIMA:
            return None, f"La rosa è piena: al massimo {ROSA_MASSIMA} giocatori"
        if self._no(g) >= mercato.NO_MASSIMI:
            return None, "Le trattative sono saltate: se ne riparla in estate"
        return "svincolato", None

    def _tipo_trattativa(self, g):
        """'scadenza' tra i rinnovi, 'anticipo' durante l'estate o a metà stagione, 'svincolato' durante la stagione;
        altrimenti (None, motivo)."""
        if g.squadra is None and self.fase in ("stagione", "meta_stagione") and g in self.liberi:
            return self._tipo_svincolato(g)
        if g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        if g.id in self.in_scadenza:
            if self.fase != "rinnovi":
                return None, "I contratti in scadenza si trattano ai rinnovi, dopo la scelta del tecnico"
            motivo = self._no_di_rinnovo(g)
            return ("scadenza", None) if motivo is None else (None, motivo)
        nuovo, motivo = self._anticipato(g)
        return ("anticipo", None) if nuovo else (None, motivo)

    def trattativa(self, id_):
        """Che cosa chiede un giocatore per ogni durata, e com'è la trattativa."""
        g = self.per_id[id_]
        tipo, motivo = self._tipo_trattativa(g)
        no = self._no(g)
        base = self._monte_rinnovi(escludi=g.id) if tipo == "scadenza" else mercato.monte(self.u) - g.stipendio
        di_fuori = g.squadra is None and g.ex_squadra != self.utente   # LEG169
        circa = tipo == "svincolato" and no == 0   # quanto chiede davvero lo dice dopo la prima proposta, come d'estate
        indicativo = self.stipendio_indicativo(g) if circa else None
        durate = []
        for anni in mercato.durate(g) if tipo else ():
            if tipo == "anticipo" and anni <= g.anni:
                continue
            cifra = mercato.richiesta(g, anni, no, di_fuori, indicativo)
            if tipo == "anticipo":
                cifra = max(cifra, round(g.stipendio, 2))
            durate.append({"anni": anni, "chiede": cifra})
        nome, testo, _ = sp.CARATTERI[sp.carattere(self.seme, g.id)]
        umore = sp.umore(g)
        return {"id": g.id, "nome": g.nome, "tipo": tipo, "motivo": motivo, "durate": durate, "naturale": mercato.durata(g),
                "no": no, "no_massimi": mercato.NO_MASSIMI, "stipendio": round(g.stipendio, 2), "restano": g.anni,
                "minimo": mercato.MINIMO, "spazio": self._cifra_tetto(self.tetto - base), "eta": g.eta,
                "carattere": [nome, testo], "umore": round(umore), "livello": sp.livello(umore),
                "libero": g.squadra is None, "circa": circa,
                "nota": (None if di_fuori else "È scontento: per restare chiede di più." if umore < sp.SCONTENTO
                         else "Sta bene qui: si accontenta di un po' meno." if umore > mercato.SERENO[0] else None)}

    def tratta(self, id_, anni, stipendio):
        """L'utente propone durata e stipendio. Restituisce (accettato, risposta del giocatore)."""
        g = self.per_id[id_]
        tipo, motivo = self._tipo_trattativa(g)
        if tipo is None:
            raise ValueError(motivo)
        anni, stipendio = int(anni), round(float(stipendio), 2)
        if anni not in mercato.durate(g) or (tipo == "anticipo" and anni <= g.anni):
            raise ValueError("Durata non possibile")
        if not mercato.MINIMO <= stipendio < 1000:
            raise ValueError(f"Lo stipendio minimo è {_crediti(mercato.MINIMO)}")
        base = self._monte_rinnovi(escludi=g.id) if tipo == "scadenza" else mercato.monte(self.u) - g.stipendio
        if base + stipendio > self.tetto + 1e-9 and (tipo == "scadenza" or stipendio > g.stipendio + 1e-9) \
                and not (tipo == "svincolato" and stipendio <= mercato.MINIMO + 1e-9):   # al minimo anche oltre il tetto
            raise ValueError("Lo stipendio non entra nel tetto ingaggi")
        if tipo == "scadenza" and id_ in self.accordi:
            raise ValueError("Avete già un accordo: puoi confermarlo o lasciarlo andare")
        no = self._no(g)
        basta = mercato.gli_basta(g, anni, no, self.seme, self.stagione,
                                  tipo == "svincolato" and g.ex_squadra != self.utente)
        if tipo == "anticipo":
            basta = max(basta, round(g.stipendio, 2))   # LEG126: mai meno di quello che prende
        if stipendio >= basta - 1e-9:
            if tipo == "scadenza":
                self.accordi[id_], self.decisioni[id_] = [stipendio, anni], "accordo"
            elif tipo == "svincolato":
                self._firma_svincolato(g, stipendio, anni)
            else:
                self._firma_anticipato(g, stipendio, anni)
            return True, f"{g.nome} accetta: {anni} {'stagione' if anni == 1 else 'stagioni'} a {_crediti(stipendio)} crediti."
        self.no_contratto[id_] = [self.stagione, no + 1]
        if no + 1 >= mercato.NO_MASSIMI:
            if self.decisioni.get(id_) in ("rinnovo", "accordo"):
                self.decisioni[id_] = "libera"
            self.accordi.pop(id_, None)
            return False, f"{g.nome} si alza dal tavolo: non tratta più fino alla prossima stagione."
        manca = basta / stipendio - 1
        testo = ("Ci siamo quasi, ma serve ancora qualcosa." if manca < 0.03 else "Non basta: siamo ancora distanti."
                 if manca < 0.12 else "Così non cominciamo neanche: è molto meno di quello che vale.")
        return False, testo + (" Adesso sai quanto chiede davvero." if tipo == "svincolato" and no == 0 else " Adesso chiede il 5% in più.")

    def _firma_svincolato(self, g, stipendio, anni):
        """LEG169: uno svincolato firma con l'utente durante la stagione e può giocare dalla prossima partita."""
        ex = g.ex_squadra
        self.liberi.remove(g)
        mercato.firma(g, self.u, stipendio, anni)
        self._registra_firme({g.id: ex})
        self.notizia(f"{g.nome} firma con te ({_stagioni(anni)}, {_crediti(stipendio)} crediti).", "utente")
        self._rose_al_motore()

    def _firma_anticipato(self, g, stipendio, anni):
        esordiente = g.esordiente
        mercato.rinnova_anticipato(g, stipendio, anni)
        g.rinnovo_stagione = self.stagione
        self.notizia(f"{g.nome} rinnova in anticipo: {anni} stagioni a {_crediti(stipendio)} crediti"
                     + (" (niente più opzione né prelazione)." if esordiente else "."), "utente")
        stagione, quando = self._quando()
        self.movimenti.append({"s": stagione, "f": quando, "tipo": "rinnovo", "club": [self.utente],
                                "testo": f"{g.nome} rinnova in anticipo per {anni} "
                                                              f"stagioni a {_crediti(stipendio)} crediti"})

    def rinnova_anticipato(self, id_):
        g = self.per_id.get(id_)
        if g is None or g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        nuovo, motivo = self._anticipato(g)
        if nuovo is None:
            raise ValueError(motivo)
        if not nuovo["entra"]:
            raise ValueError("Il nuovo stipendio non entra nel tetto ingaggi")
        self._firma_anticipato(g, nuovo["stipendio"], nuovo["anni"])

    # ------------------------------------------------------------ giocatori da seguire (LEG135)
    def segui_giocatore(self, id_):
        """Aggiunge il giocatore alla lista da seguire, o lo toglie se c'è già."""
        if id_ not in self.per_id:
            raise ValueError("Giocatore sconosciuto")
        if id_ in self.da_seguire:
            self.da_seguire.remove(id_)
        elif len(self.da_seguire) >= MASSIMO_DA_SEGUIRE:
            raise ValueError(f"Segui al massimo {MASSIMO_DA_SEGUIRE} giocatori: togline qualcuno dalla lista")
        else:
            self.da_seguire.append(id_)

    def vista_seguiti(self):
        """I giocatori seguiti, dal più recente: stima, contratto, prezzo e dove sono adesso."""
        classe = {g.id for g in (self.prossima_classe or [])}
        al_draft = {g.id for g in self.candidati.rimasti()} if self.candidati is not None and self.fase in (
            "draft_iniziale", "draft") else set()
        liberi = {g.id for g in self.liberi}
        statistiche = self.statistiche()
        righe = []
        for id_ in reversed(self.da_seguire):
            g = self.per_id.get(id_)
            if g is None:
                continue
            d = self.breve(g, statistiche)
            if g.ritirato:
                d["dove"] = "si è ritirato"
            elif g.squadra == self.utente:
                d["dove"] = "nel tuo club"
            elif g.squadra is not None:
                d["dove"], d["prezzo"] = self.nome(g.squadra), self._prezzo(g)
            elif id_ in al_draft:
                d["dove"] = "candidato al draft"
            elif id_ in classe:
                d["dove"] = "nella classe del prossimo draft"
            elif id_ in liberi:
                d["dove"] = "svincolato"
            else:
                d["dove"] = "senza club"
            righe.append(d)
        return {"giocatori": righe, "massimo": MASSIMO_DA_SEGUIRE,
                "finestra": getattr(self, "finestra_scambi", None) is not None and self.fase in self.FASI_SCAMBI}

    def vista_traguardi(self):
        """LEG136: tutti i traguardi, con la stagione in cui sono stati ottenuti (None se non ancora).
        Senza playoff la rimonta non si può ottenere: resta solo se è già stata raggiunta."""
        return [{"codice": k, "nome": nome, "testo": testo, "stagione": self.traguardi.get(k)}
                for k, nome, testo in TRAGUARDI
                if k != "rimonta" or self.regole.playoff or k in self.traguardi]

    def vista_prossima_classe(self):
        """LEG124: la classe del prossimo draft, con quello che il club ne sa adesso."""
        classe = self.prossima_classe
        if classe is None and self.candidati is not None and self.fase == "draft":
            classe = self.candidati.rimasti()
        if not classe:
            return {"giocatori": [], "totale": 0}
        righe = [self.breve(g) for g in sorted(classe, key=cn.chiave_pubblica)]
        uscite = self._ultimo_previsto()
        posti = {gid: k for k, (_, _, gid) in enumerate(uscite[-1]["scelte"], start=1)} if uscite else {}
        for d in righe:
            if d["id"] in posti:
                d["prev"] = posti[d["id"]]   # LEG178
        return {"giocatori": righe, "totale": len(righe)}

    # ------------------------------------------------------------ spogliatoio, richieste, rivali (LEG137-LEG149)
    @staticmethod
    def _vita_vuota():
        """Lo stato delle novità LEG137-LEG165, anche per i salvataggi di prima."""
        return {"promesse": [], "richieste": [], "numero_richiesta": 0, "spinte": [], "rapporto_tecnico": None,
                "guadagno_presidente": 0.0, "riposi": 0, "caldo": {}, "ex": {}, "accordi": {}, "no_contratto": {},
                "offerte_anni": {}, "mese": None, "premi_mese": [], "hall": [], "maglie": {}, "resoconto": None,
                "graduatorie": None, "mercato_estate": None, "risposte": {},
                "fascia_scelta": False, "attriti_visti": [], "trofei": [],
                "titolari_chiesti": [], "riposi_chiesti": [], "piani_avversari": {}, "numero_proposta": 0,
                "calci": {}, "finali": {}, "scelti_draft": [], "provini": None, "previsto": None}

    def _date(self):
        """LEG146: le date della stagione in corso."""
        c = self.campionato
        P = c.playoff
        quante = P.giornate if P is not None else 2 * self.regole.playoff.bit_length() - 3 if self.regole.playoff else 0
        return date_.date(self.stagione, len(c.giornate), c.coppa.dopo if c.coppa is not None else (), quante)

    def _inizio_vita(self):
        """Inizio stagione: si chiudono le richieste dell'estate, l'umore torna in parte verso 60, le rivalità si
        raffreddano, i numeri di maglia si sistemano."""
        self._fine_finestra_vita("estate")
        for s in self.squadre:
            for g in s.rosa:
                if getattr(g, "club_umore", None) == s.numero and hasattr(g, "umore"):
                    sp.estate(g)
                else:
                    sp.riparti(g)
        if self.stagione > 1:
            rivali.estate(self.caldo)
        self.ex = {gid: v for gid, v in self.ex.items() if self.stagione - v[2] < rivali.DURATA_EX}
        self.guadagno_presidente, self.riposi, self.spinte = 0.0, 0, []
        self.titolari_chiesti, self.riposi_chiesti, self.piani_avversari = [], [], {}   # LEG172-LEG173
        self.scelti_draft, self.provini = [], None   # LEG176-LEG177: chi c'è ha firmato
        self.promesse = [p for p in self.promesse if p["stato"] == "aperta"]   # quelle decise valgono per la stagione
        self.richieste = [r for r in self.richieste if r["esito"] is None or self.stagione - r["s"] <= 1]
        if self.rapporto_tecnico:
            self.rapporto_tecnico[1] += pres.STAGIONE * (pres.RAPPORTO_INIZIO - self.rapporto_tecnico[1])
        self.mese = None
        self._aggiorna_maglie()
        for s in self.squadre:
            self._capitano(s)

    def _cambia_club_vita(self):
        """L'utente passa a un altro club: richieste e promesse del vecchio non valgono più."""
        self.promesse, self.richieste, self.spinte, self.rapporto_tecnico = [], [], [], None
        self.titolari_chiesti, self.riposi_chiesti, self.piani_avversari = [], [], {}
        self.calci, self.finali = {}, {}
        self.fascia_scelta = False
        self.guadagno_presidente = 0.0

    def _aggiorna_maglie(self):
        """LEG149: numeri di maglia per le rose di adesso; chi resta tiene il suo."""
        for s in self.squadre:
            prima = self.maglie.get(s.numero) or {}
            if len(prima) != len(s.rosa) or any(g.id not in prima for g in s.rosa):
                self.maglie[s.numero] = maglie.assegna(prima, s.rosa, self.seme)

    def _maglia(self, g):
        return (self.maglie.get(g.squadra) or {}).get(g.id) if g.squadra is not None else None

    # -------------------------------------------- capitano e rapporti (LEG163-LEG164)
    def _autorita(self, s):
        """id -> autorità di tutta la rosa."""
        ordine = sorted(s.rosa, key=lambda g: (-g.valore, g.id))
        return {g.id: sp.autorita(self.seme, g, k, sum(r[1] == s.numero for r in self.carriere.get(g.id, ())))
                for k, g in enumerate(ordine)}

    def _capitano(self, s):
        """Il capitano del club (id) e la sua autorità; se manca, o se un altro lo ha superato, la fascia passa. Quella
        data dall'utente resta finché il giocatore resta nel club."""
        voti, prima = self._autorita(s), getattr(s, "capitano", None)
        scelta = s.numero == self.utente and self.fascia_scelta and prima in voti
        nuovo = prima if scelta else sp.scegli_capitano(voti, prima)
        if nuovo != prima:
            s.capitano = nuovo
            if s.numero == self.utente:
                self.fascia_scelta = False
                if nuovo is not None and self.fase != "draft_iniziale":
                    self.notizia(f"{self.per_id[nuovo].nome} è il nuovo capitano.", "utente")
        return nuovo, voti.get(nuovo, 0.0)

    def dai_fascia(self, id_):
        """LEG163: l'utente sceglie il capitano. Chi perde la fascia non la prende bene."""
        g = self.per_id[id_]
        if g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        prima, _ = self._capitano(self.u)
        if prima == id_:
            raise ValueError(f"{g.nome} è già il capitano")
        self.u.capitano, self.fascia_scelta = id_, True
        g.umore = sp.limita(sp.umore(g) + sp.FASCIA[0])
        testo = f"Fascia di capitano a {g.nome}"
        if prima is not None:
            vecchio = self.per_id[prima]
            vecchio.umore = sp.limita(sp.umore(vecchio) + sp.FASCIA[1])
            testo += f": {vecchio.nome} non l'ha presa bene"
        self.notizia(testo + ".", "utente")

    def _rapporti(self, s):
        """LEG164: le coppie di amici e quelle che non si sopportano nella rosa."""
        ids = tuple(sorted(g.id for g in s.rosa))
        memoria = self.__dict__.setdefault("_affini", {})   # non si salva
        if memoria.get(s.numero, (None,))[0] != ids:
            memoria[s.numero] = (ids, *sp.affini(self.seme, ids))
        _, amiche, nemiche = memoria[s.numero]
        return [k for k in amiche if self.stato_intesa.coppia(*k) >= sp.INTESA_AMICI], nemiche

    def _legami(self, s):
        """id -> (amici, chi non sopporta), solo per chi ne ha."""
        legami = {}
        for quale, coppie in enumerate(self._rapporti(s)):
            for a, b in coppie:
                legami.setdefault(a, ([], []))[quale].append(b)
                legami.setdefault(b, ([], []))[quale].append(a)
        return legami

    def _amici_di(self, g, s):
        """Gli amici di g nella rosa di s, anche se g è appena andato via."""
        return [x for x in s.rosa if x is not g and sp.impronta(self.seme, "affinita", *sorted((g.id, x.id)))
                >= sp.AFFINITA_AMICI and self.stato_intesa.coppia(g.id, x.id) >= sp.INTESA_AMICI]

    def _addio(self, g, s):
        """LEG163-LEG164: chi se ne va lascia il segno sugli amici e, se era il capitano, su tutti."""
        amici = self._amici_di(g, s)
        for x in amici:
            x.umore = sp.limita(sp.umore(x) + sp.ADDIO_AMICO)
        era_capitano = getattr(s, "capitano", None) == g.id
        if era_capitano:
            for x in s.rosa:
                x.umore = sp.limita(sp.umore(x) + sp.ADDIO_CAPITANO)
            s.capitano = None
        if s.numero == self.utente:
            if era_capitano:
                self.fascia_scelta = False
                self.notizia(f"Se ne va il capitano, {g.nome}: lo spogliatoio ne risente.", "utente")
            if amici:
                nomi = _elenco([x.nome for x in amici])
                self.notizia(f"{nomi} ci rest{'a' if len(amici) == 1 else 'ano'} male: {g.nome} era un amico.", "utente")
        if era_capitano:
            self._capitano(s)

    def _avviso_legami(self, cede):
        """Che cosa succede nello spogliatoio dell'utente se cede questi giocatori."""
        voci, via = [], {g.id for g in scambi.giocatori(cede)}
        for g in scambi.giocatori(cede):
            if g.squadra != self.utente:
                continue
            if getattr(self.u, "capitano", None) == g.id:
                voci.append(f"{g.nome} è il capitano: se va via ne risente tutto lo spogliatoio.")
            amici = [x.nome for x in self._amici_di(g, self.u) if x.id not in via]
            if amici:
                voci.append(f"{g.nome} è amico di {_elenco(amici)}: ci {'resterebbe' if len(amici) == 1 else 'resterebbero'} male.")
        return voci

    # -------------------------------------------- rivali ed ex (LEG142-LEG143)
    def _rivalita(self, a, b):
        return rivali.livello(rivali.punti(rivali.di_sempre(self.seme, range(len(self.squadre))), self.caldo, a, b))

    def rivali_di(self, n):
        sempre = rivali.di_sempre(self.seme, range(len(self.squadre)))
        voci = [(rivali.punti(sempre, self.caldo, n, s.numero), s.numero) for s in self.squadre if s.numero != n]
        return [{"n": i, "nome": self.nome(i), "colori": self.club[i]["colori"], "livello": rivali.livello(p),
                 "testo": rivali.NOMI[rivali.livello(p)], "sempre": sempre.get(n) == i}
                for p, i in sorted(voci, reverse=True) if rivali.livello(p)]

    def _ha_lasciato(self, g, club, come):
        """LEG143: chi ha giocato almeno 2 stagioni in un club se ne ricorda per 2 stagioni."""
        self._addio(g, self.squadre[club])
        meta = self.fase in ("stagione", "meta_stagione")   # la stagione in corso conta già
        stagioni = {r[0] for r in self.carriere.get(g.id, []) if r[1] == club}
        if len(stagioni) + meta >= rivali.STAGIONI_EX:
            self.ex[g.id] = [club, come, self.stagione + (0 if meta else 1)]

    def _ex_di(self, n, avversario):
        """Gli ex del club `avversario` nella rosa di n: [[giocatore, come]]."""
        return [[g, self.ex[g.id][1]] for g in self.squadre[n].rosa
                if rivali.bonus_ex(self.ex.get(g.id), avversario, True, self.stagione)]

    def _gol_dell_ex(self, m):
        """Notizia quando un ex segna contro il vecchio club, nelle partite dell'utente."""
        if self.utente not in (m["casa"], m["ospite"]):
            return
        for gid, _ in m["marcatori"]:
            g, voce = self.per_id.get(gid), self.ex.get(gid)
            if g is None or not voce or self.stagione - voce[2] >= rivali.DURATA_EX or g.squadra == voce[0]:
                continue
            if voce[0] in (m["casa"], m["ospite"]) and g.squadra in (m["casa"], m["ospite"]):
                self.notizia(f"Gol dell'ex: {g.nome} segna contro {self.nome(voce[0])}.", "utente")

    # -------------------------------------------- umore (LEG137)
    def _gradimento(self, i, sq, giornata):
        """Intesa di ogni giocatore con il gioco del tecnico, rifatta ogni tanto (cambia piano)."""
        a = sq["allenatore"]
        voce = sq.get("gradimento")
        if not voce or voce[0] != a.id or giornata % 8 == 0:
            voce = sq["gradimento"] = (a.id, {})
        punti = voce[1]
        for g in self.squadre[i].rosa:
            if g.id not in punti:
                scheda = DATI.schede.get(g.id)
                if scheda is None or scheda.posizione == "POR":
                    punti[g.id] = None
                    continue
                ad = mp.adesione(scheda, scheda.posizione, None, a, DATI, self.stato_intesa.tendenze(g.id))
                punti[g.id] = self.stato_intesa.adesione(ad - a.dissonanza, a.dissonanza, g.id,
                                                         self.stato_intesa.familiarita_con(g.id, a.id))
        return punti

    def _riferimenti(self):
        """Per ogni macro-ruolo, il valore medio dei titolari della lega."""
        valori = {r: [] for r in sp.POSTI}
        for s in self.squadre:
            for r, n in sp.POSTI.items():
                valori[r] += sorted((g.valore for g in s.rosa if g.ruolo == r), reverse=True)[:n]
        return {r: statistics.fmean(v) if v else 70.0 for r, v in valori.items()}

    def _settimana_vita(self, giornata):
        """Dopo ogni giornata: umore di tutti, derby, ex, promesse, richieste e premi del mese."""
        c = self.campionato
        self._umore_settimana(giornata)
        for m in c.ultima:
            self._derby_giocato(m)
            self._gol_dell_ex(m)
        turno = c.ultima_coppa
        if turno:
            for m in turno["partite"]:
                rivali.scalda(self.caldo, m["casa"], m["ospite"], rivali.ELIMINAZIONE.get(turno["nome"], 6.0))
                self._gol_dell_ex(m)
        self._promesse_settimana()
        self._richieste_settimana(giornata, turno)
        self._mese_settimana(giornata)
        self._vita_al_motore()
        if not c.finito and not c.a_meta:
            self._chiede_derby()
            self._chiede_riposo()

    def _umore_settimana(self, giornata):
        c = self.campionato
        minuti, T = c.minuti_ultimi, c.tattica
        in_campo = Counter(i for m in c.ultima for i in (m["casa"], m["ospite"]))
        in_campo.update(i for m in (c.ultima_coppa or {}).get("partite", []) for i in (m["casa"], m["ospite"]))
        posto = {i: k + 1 for k, i in enumerate(c.classifica_parziale())}
        rif = self._riferimenti()
        promesse = Counter()
        for p in self.promesse:
            promesse[p["id"]] += sp.PUNTI_PROMESSA.get(p["stato"], 0.0)
        for i, s in enumerate(self.squadre):
            sq = self.per_motore[i]
            gradimento = self._gradimento(i, sq, giornata)
            media = statistics.fmean(sp.umore(g) for g in s.rosa) if s.rosa else sp.INIZIO
            clima = sp.per_spogliatoio(T.morale[i] if T is not None else 60.0, media)
            capitano, peso = self._capitano(s)   # LEG163
            dal_capitano = sp.punti_capitano(sp.umore(self.per_id[capitano]), peso) if capitano is not None else 0.0
            legami = self._legami(s)   # LEG164
            if i == self.utente:
                for a, b in self._rapporti(s)[1]:
                    if [a, b] not in self.attriti_visti:
                        self.attriti_visti.append([a, b])
                        self.notizia(f"{self.per_id[a].nome} e {self.per_id[b].nome} non vanno d'accordo.", "utente")
            distanza = tattica.distanza_obiettivo(sq.get("obiettivo"), posto[i])
            per_ruolo = {}
            for g in sorted(s.rosa, key=lambda g: -g.valore):
                k = per_ruolo[g.ruolo] = per_ruolo.get(g.ruolo, -1) + 1
                attesi = sp.minuti_attesi(g.valore, rif[g.ruolo], k, g.ruolo)
                quota = getattr(g, "quota_minuti", None)
                quota = attesi if quota is None else quota
                stato = self.salute.get(g.id)
                fuori = (stato is not None and stato.fuori > 0) or c.squalificati.get(g.id, 0) > 0
                giocati = minuti.get(g.id, 0)
                if in_campo[i] and (giocati or not fuori):   # chi non può giocare non se la prende
                    quota += sp.MEMORIA_MINUTI * (min(1.0, giocati / (90 * in_campo[i])) - quota)
                g.quota_minuti = quota
                cause = (sp.per_minuti(quota, attesi, g.eta), sp.per_risultati(distanza, giornata),
                         sp.per_contratto(g.stipendio, mercato.stipendio_di_mercato(g), g.esordiente),
                         sp.per_tecnico(gradimento.get(g.id)),
                         clima + (dal_capitano if g.id != capitano else 0.0)
                         + sp.per_rapporti(*map(len, legami.get(g.id, ((), ())))), promesse[g.id])
                esito = sp.giornata(g, sp.pesate(sp.carattere(self.seme, g.id), cause))
                if esito is None:
                    continue
                if i == self.utente:
                    if esito == "chiede":
                        k = sp.causa(g)
                        self.notizia(f"{g.nome} chiede la cessione{': ' + self._testo_causa(k) if k else ''}.", "utente")
                    else:
                        self.notizia(f"{g.nome} ritira la richiesta di cessione: ora sta meglio.", "utente")
                elif esito == "chiede" and (g.fascia in "SA" or g.id in self.da_seguire):
                    self.notizia(f"{g.nome} ({self.nome(i)}) chiede la cessione.", "mercato")

    TESTI_CAUSE = {"minuti": ("gioca meno di quanto si aspetta", "gioca quanto vuole"),
                   "risultati": ("la squadra va peggio delle attese", "la squadra va bene"),
                   "contratto": ("guadagna molto meno di quanto vale", "è contento dello stipendio"),
                   "tecnico": ("non si trova con il gioco del tecnico", "si trova bene con il tecnico"),
                   "spogliatoio": ("nello spogliatoio c'è un brutto clima", "nello spogliatoio c'è un buon clima"),
                   "promesse": ("non si fida più di te", "conta sulla tua promessa")}

    def _testo_causa(self, k, punti=-1):
        return self.TESTI_CAUSE[k][punti > 0]

    def _derby_giocato(self, m):
        """LEG142: un derby vinto o perso si sente in tutto lo spogliatoio."""
        a, b = m["casa"], m["ospite"]
        livello = self._rivalita(a, b)
        if not livello:
            return
        ga, gb = m["gol"]
        if ga != gb:
            vince, perde = (a, b) if ga > gb else (b, a)
            for i, segno in ((vince, 1), (perde, -1)):
                for g in self.squadre[i].rosa:
                    g.umore = sp.limita(sp.umore(g) + segno * rivali.UMORE[livello])
        if self.utente in (a, b):
            altro = b if a == self.utente else a
            mio, suo = (ga, gb) if a == self.utente else (gb, ga)
            testo = "vinto: festa nello spogliatoio" if mio > suo else "perso: brucia a tutti" if mio < suo else "finito in parità"
            self.notizia(f"Derby con {self.nome(altro)} {testo} ({ga}–{gb}).", "utente")

    def _vita_al_motore(self):
        """Umore, minuti chiesti, rivalità ed ex passano al campionato in corso."""
        c = self.campionato
        if c is None or self.per_motore is None:
            return
        self._pulisci_spinte()
        for i, s in enumerate(self.squadre):
            self.per_motore[i]["umore"] = {g.id: round(sp.effetto(sp.umore(g)), 2) for g in s.rosa
                                           if sp.umore(g) < sp.SCONTENTO}
        self._indicazioni_al_motore()
        sempre = rivali.di_sempre(self.seme, range(len(self.squadre)))
        coppie = {rivali.coppia(a, b) for a, b in sempre.items()} | set(self.caldo)
        c.calore = {k: rivali.MORALE[rivali.livello(rivali.punti(sempre, self.caldo, *k))] for k in coppie}
        c.ex = {}
        for gid, voce in self.ex.items():
            punti = [rivali.bonus_ex(voce, voce[0], in_casa_loro, self.stagione) for in_casa_loro in (False, True)]
            if any(punti):
                c.ex[gid] = (voce[0], *punti)

    # -------------------------------------------- promesse (LEG138)
    def _restano(self):
        """Giornate di campionato ancora da giocare."""
        c = self.campionato
        return len(c.giornate) - c.numero_giornata if c is not None and not c.finito else 0

    def _promessa_aperta(self, gid):
        return next((p for p in self.promesse if p["id"] == gid and p["stato"] == "aperta"), None)

    def promesse_possibili(self, g):
        """Che cosa si può promettere a un giocatore dell'utente: ({tipo: testo}, motivo se niente)."""
        if g.squadra != self.utente:
            return {}, None
        if self._promessa_aperta(g.id):
            return {}, "Aspetta che tu mantenga la promessa che gli hai fatto"
        if any(p["id"] == g.id and p["stato"] == "mancata" for p in self.promesse):
            return {}, "Per questa stagione non crede più alle tue promesse"
        if sp.umore(g) >= sp.RITIRA and not sp.chiede(g):
            return {}, None
        if self.fase not in ("stagione", "meta_stagione"):
            return {}, "Alle promesse ci pensa durante la stagione"
        if sum(p["stato"] == "aperta" for p in self.promesse) >= sp.MASSIMO_APERTE:
            return {}, f"Hai già {sp.MASSIMO_APERTE} promesse aperte"
        prossima = ("alla chiusura di questa finestra" if self.fase == "meta_stagione" else
                    "alla prossima finestra di mercato" if self.meta_fatta else "entro la finestra di metà stagione")
        restano = self._restano()
        testi = {"minuti": f"Nelle prossime {min(restano, sp.GARE_MINUTI)} partite giocherà almeno metà dei minuti.",
                 "cessione": f"Lo cederai {prossima}.",
                 "rinforzo": f"Arriverà un nuovo titolare {prossima}.",
                 "obiettivo": f"Chiuderete il campionato almeno al {self.u.direttore.obiettivo[1]}° posto."}
        voci = {k: testi[k] for k in sp.interessa(g, restano)}
        return voci, None if voci else "Non c'è una promessa che possa interessargli"

    def prometti(self, id_, tipo):
        g = self.per_id[id_]
        voci, motivo = self.promesse_possibili(g)
        if tipo not in voci:
            raise ValueError(motivo or "Questa promessa non gli interessa")
        p = {"id": id_, "tipo": tipo, "s": self.stagione, "g": self.campionato.numero_giornata, "stato": "aperta",
             "testo": voci[tipo], "minuti": 0, "possibili": 0}
        if tipo == "rinforzo":
            p["rosa"] = [x.id for x in self.u.rosa]
        self.promesse.append(p)
        g.umore, g.chiede, g.triste = sp.limita(sp.umore(g) + sp.SUBITO["fatta"]), False, 0
        self.notizia(f"Promessa a {g.nome}: {voci[tipo][0].lower()}{voci[tipo][1:]}", "utente")

    def _chiudi_promessa(self, p, stato):
        g = self.per_id[p["id"]]
        p["stato"] = stato
        if stato == "annullata":
            return
        g.umore = sp.limita(sp.umore(g) + sp.SUBITO[stato])
        if stato == "mantenuta":
            self.notizia(f"Promessa mantenuta: {g.nome} ti ringrazia.", "utente")
            return
        for x in self.u.rosa:
            if x is not g:
                x.umore = sp.limita(sp.umore(x) + sp.COMPAGNI)
        self.notizia(f"Promessa mancata: {g.nome} non si fida più di te, e nello spogliatoio se ne parla.", "utente")

    def _promesse_settimana(self):
        c = self.campionato
        partite = sum(self.utente in (m["casa"], m["ospite"]) for m in c.ultima)
        for p in self.promesse:
            if p["stato"] != "aperta":
                continue
            g = self.per_id[p["id"]]
            if g.squadra != self.utente and p["tipo"] != "cessione":
                self._chiudi_promessa(p, "annullata")
            elif p["tipo"] == "minuti" and partite:
                stato = self.salute.get(g.id)
                giocati = min(90, c.minuti_ultimi.get(g.id, 0))
                if giocati or not ((stato is not None and stato.fuori > 0) or c.squalificati.get(g.id, 0) > 0):
                    p["minuti"] += giocati
                    p["possibili"] += 90
                if p["possibili"] >= 90 * sp.GARE_MINUTI:
                    self._giudica_minuti(p)

    def _giudica_minuti(self, p):
        if p["possibili"] < 90 * sp.GARE_MINIME:
            self._chiudi_promessa(p, "annullata")
        else:
            self._chiudi_promessa(p, "mantenuta" if p["minuti"] >= sp.QUOTA_PROMESSA * p["possibili"] else "mancata")

    def _fine_finestra_vita(self, quando):
        """Chiusura di una finestra di mercato ("meta") o dell'estate ("estate"): promesse e richieste di mercato."""
        u = self.u
        u.forza()
        for p in self.promesse:
            if p["stato"] != "aperta" or p["tipo"] not in ("cessione", "rinforzo"):
                continue
            if quando == "estate" and p["s"] == self.stagione:
                continue
            if p["tipo"] == "cessione":
                self._chiudi_promessa(p, "mancata" if self.per_id[p["id"]].squadra == self.utente else "mantenuta")
            elif self.per_id[p["id"]].squadra != self.utente:
                self._chiudi_promessa(p, "annullata")
            else:
                arrivati = {g.id for g in u.rosa} - set(p["rosa"])
                self._chiudi_promessa(p, "mantenuta" if arrivati & u.titolari else "mancata")
        for r in self.richieste:
            if r["esito"] is None and r["scade"] == quando:
                self._chiudi_richiesta(r, self._verifica_mercato(r))

    # -------------------------------------------- richieste del presidente e del tecnico (LEG139-LEG140)
    def _presidente(self):
        return pres.carattere(self.seme, self.utente)

    def _rapporto(self):
        """Rapporto con il tecnico di adesso: con uno nuovo si riparte da 50."""
        t = self.u.tecnico
        r = self.rapporto_tecnico
        return r[1] if r and t is not None and r[0] == t.id else pres.RAPPORTO_INIZIO

    def _muovi_rapporto(self, punti):
        t = self.u.tecnico
        if t is not None:
            self.rapporto_tecnico = [t.id, sp.limita(self._rapporto() + punti)]

    def _muovi_fiducia(self, punti):
        """Le richieste danno al massimo 5 punti a stagione, ne tolgono al massimo 8 e da sole non portano all'esonero."""
        d = self.u.direttore
        if punti > 0:
            punti = min(punti, pres.GUADAGNO_MASSIMO - self.guadagno_presidente)
        else:
            punti = max(punti, -pres.PERDITA_MASSIMA - self.guadagno_presidente)
        self.guadagno_presidente += punti
        prima = d.fiducia
        d.fiducia = max(min(pres.MINIMO_FIDUCIA, prima), min(100.0, prima + punti))
        return d.fiducia - prima

    def _nuova_richiesta(self, da, tipo, testo, scade, leggera=None, **dati):
        self.numero_richiesta += 1
        c = self.campionato
        r = {"n": self.numero_richiesta, "da": da, "tipo": tipo, "testo": testo, "scade": scade, "leggera": leggera,
             "stato": "attesa", "esito": None, "s": self.stagione, "g": c.numero_giornata if c is not None else 0, **dati}
        self.richieste.append(r)
        chi = "Il presidente" if da == "presidente" else "Il tecnico"
        self.notizia(f"{chi} chiede: {testo[0].lower()}{testo[1:]}", "utente")
        return r

    def _chiede_presidente(self, quando):
        """Una richiesta del presidente, secondo il suo carattere e quello che si può chiedere adesso."""
        possibili = {}
        u, c, n = self.u, self.campionato, len(self.squadre)
        previsto = _posto_previsto(u.direttore.obiettivo, n)
        if quando in ("inizio", "meta"):
            giovani = [g for g in u.rosa if g.eta <= pres.ETA_GIOVANE and g.posizione != "POR"]
            titolari = self._titolari_ruolo()
            giovani = [g for g in giovani if g.id not in titolari]
            if giovani and self._restano() >= pres.GARE_GIOVANE:
                g = max(giovani, key=lambda g: (g.valore + g.margine, g.id))
                piena, leggera = (round(90 * pres.GARE_GIOVANE * q / 10) * 10 for q in pres.QUOTA_GIOVANE)
                testo = f"Far giocare a {g.nome} almeno {{}} minuti nelle prossime {pres.GARE_GIOVANE} partite di campionato."
                possibili["giovane"] = dict(testo=testo.format(piena), leggera=[leggera, testo.format(leggera)],
                                            scade="partite", chi=g.id, bersaglio=piena, fatto=0, partite=0)
            if self._restano() >= pres.GARE:
                atteso = 1.75 - 0.8 * (previsto - 1) / (n - 1)   # punti a partita di chi è previsto a quel posto
                piena = round(pres.GARE * atteso)
                testo = f"Fare almeno {{}} punti nelle prossime {pres.GARE} partite."
                possibili["punti"] = dict(testo=testo.format(piena), leggera=[piena - 2, testo.format(piena - 2)],
                                          scade="partite", bersaglio=piena, base=c.punti[self.utente], partite=0)
        if quando == "inizio":
            posto = max(1, previsto)
            piu = min(n - 1, posto + 3)
            testo = "Essere almeno al {}° posto a metà campionato."
            possibili["posizione"] = dict(testo=testo.format(posto), leggera=[piu, testo.format(piu)], scade="girone",
                                          bersaglio=posto)
            if c.coppa is not None:
                nomi = list(c.coppa.nomi)
                k = len(nomi) - (2 if previsto <= n / 4 else 3)
                possibili["coppa"] = dict(testo=f"Arrivare almeno {self._al_turno(nomi[k])} di coppa.", scade="coppa",
                                          bersaglio=nomi[k], leggera=[nomi[k - 1], f"Arrivare almeno {self._al_turno(nomi[k - 1])} di coppa."]
                                          if k > 1 or (k == 1 and nomi[0] != "Turno preliminare") else None)
        if quando == "estate":
            stime = sorted((self.stima(g)[0] for g in u.rosa if g.anni > 0), reverse=True)
            if len(stime) > 6:
                piena = round(stime[2])
                testo = "Portare in rosa un giocatore nuovo che per i nostri osservatori valga almeno {}."
                possibili["stella"] = dict(testo=testo.format(piena), scade="estate", bersaglio=piena,
                                           leggera=[piena - pres.SCARTO_STELLA, testo.format(piena - pres.SCARTO_STELLA)],
                                           rosa=[g.id for g in u.rosa])
            medio = statistics.fmean(mercato.monte(s) for s in self.squadre)
            base = min(self.tetto, medio)
            if mercato.monte(u) > 0.97 * base:
                piena, leggera = (round(q * base, 1) for q in pres.QUOTA_MONTE)
                testo = "Cominciare la stagione con un monte ingaggi di al massimo {} crediti."
                possibili["monte"] = dict(testo=testo.format(_crediti(piena)), scade="estate", bersaglio=piena,
                                          leggera=[leggera, testo.format(_crediti(leggera))])
            quanti = sum(g.eta + 1 <= pres.ETA_VIVAIO for g in u.rosa if g.anni > 0)
            piena = max(3, quanti + 2)
            testo = f"Avere almeno {{}} giocatori fino a {pres.ETA_VIVAIO} anni all'inizio della stagione."
            possibili["vivaio"] = dict(testo=testo.format(piena), scade="estate", bersaglio=piena,
                                       leggera=[piena - 1, testo.format(piena - 1)])
        tipo = pres.scegli(self.seme, self.stagione, f"{quando}{self.utente}", self._presidente(), sorted(possibili))
        if tipo:
            self._nuova_richiesta("presidente", tipo, **possibili[tipo])

    @staticmethod
    def _al_turno(nome):
        return {"Finale": "in finale", "Semifinali": "in semifinale", "Quarti": "ai quarti", "Ottavi": "agli ottavi"}.get(
            nome, "al turno preliminare")

    def _titolari_ruolo(self):
        """I migliori di ogni macro-ruolo dell'utente, tanti quanti i posti (LEG137)."""
        ids = set()
        for r, n in sp.POSTI.items():
            ids |= {g.id for g in sorted((g for g in self.u.rosa if g.ruolo == r), key=lambda g: -g.valore)[:n]}
        return ids

    def _prossima_utente(self):
        """(giornata da 1, avversario, in casa) della prossima partita di campionato dell'utente, o None."""
        c = self.campionato
        for k in range(c.numero_giornata, len(c.giornate)):
            for a, b in c.giornate[k]:
                if self.utente in (a, b):
                    return k + 1, b if a == self.utente else a, a == self.utente
        return None

    def _chiede_derby(self):
        """LEG139: a volte, prima di un derby, il presidente chiede di vincerlo."""
        p = self._prossima_utente()
        if p is None or not self._rivalita(self.utente, p[1]):
            return
        giornata, avv, _ = p
        if any(r["tipo"] == "derby" and r["s"] == self.stagione and (r["esito"] is None or r["avv"] == avv)
               for r in self.richieste) or _caso(self.seme, "derby", self.stagione, giornata).random() > pres.P_DERBY:
            return
        self._nuova_richiesta("presidente", "derby", f"Vincere il derby con {self.nome(avv)}.", "derby",
                              [1, f"Non perdere il derby con {self.nome(avv)}."], avv=avv, giornata=giornata, bersaglio=3)

    def _chiede_tecnico_rinforzo(self, quando):
        """LEG140: il tecnico chiede un rinforzo nel reparto più lontano dalla media della lega."""
        u = self.u
        if u.tecnico is None or any(r["tipo"] == "rinforzo" and r["esito"] is None for r in self.richieste):
            return
        rif = self._riferimenti()
        scarti = {}
        for r, n in sp.POSTI.items():
            migliori = sorted((g.valore for g in u.rosa if g.ruolo == r and g.anni > 0), reverse=True)[:n]
            scarti[r] = (sum(migliori) / n if migliori else 0.0) - rif[r]
        ruolo = min(scarti, key=scarti.get)
        if scarti[ruolo] > -pres.SCARTO_RUOLO:
            return
        nome = {"Portiere": "un portiere", "Difensore": "un difensore", "Centrocampista": "un centrocampista",
                "Attaccante": "un attaccante"}[ruolo]
        entro = "prima della chiusura del mercato" if quando == "meta" else "prima della nuova stagione"
        self._nuova_richiesta("tecnico", "rinforzo", f"Prendere {nome} che giochi titolare, {entro}.", quando, ruolo=ruolo,
                              rosa=[g.id for g in u.rosa])

    def _chiede_riposo(self):
        """LEG140: il tecnico vuole far riposare uno dei migliori che è stanco."""
        u, c = self.u, self.campionato
        if u.tecnico is None or self.riposi >= pres.RIPOSI or self._restano() < 2:
            return
        for r in self.richieste:   # quella di prima non ha avuto risposta
            if r["tipo"] == "riposo" and r["esito"] is None:
                return
        migliori = sorted(u.rosa, key=lambda g: -g.valore)[:6]
        stanchi = [g for g in migliori if g.id in self.salute and self.salute[g.id].fuori == 0
                   and self.salute[g.id].condizione < pres.CONDIZIONE_RIPOSO and not c.squalificati.get(g.id)]
        if not stanchi:
            return
        g = min(stanchi, key=lambda g: self.salute[g.id].condizione)
        self.riposi += 1
        self._nuova_richiesta("tecnico", "riposo", f"Far riposare {g.nome} nella prossima partita: è stanco "
                              f"(condizione {round(self.salute[g.id].condizione)}).", "riposo", chi=g.id)

    def _adesso(self):
        return [self.stagione, self.fase, self.campionato.numero_giornata if self.campionato is not None else 0]

    def rispondi_richiesta(self, n, risposta):
        """Si risponde prima di andare avanti (altra giornata o altra fase): aspettare per vedere come va non conviene."""
        r = next((r for r in self.richieste if r["n"] == int(n) and r["esito"] is None), None)
        if r is None:
            raise ValueError("Questa richiesta non è più aperta")
        if r["stato"] != "attesa":
            raise ValueError("Hai già risposto")
        if r.get("vista") not in (None, self._adesso()):
            raise ValueError("È tardi per rispondere: la richiesta è già cominciata")
        if risposta == "rifiuta":
            self._chiudi_richiesta(r, "rifiutata")
        elif risposta == "leggera" and r.get("leggera"):
            r["bersaglio"], r["testo"] = r["leggera"]
            r["stato"] = "leggera"
            self.notizia(f"Il presidente si accontenta di meno: {r['testo'][0].lower()}{r['testo'][1:]}", "utente")
        elif risposta == "accetta":
            r["stato"] = "accettata"
            if r["tipo"] == "riposo":
                self._togli_indicazione(r["chi"])
                self.riposi_chiesti.append(r["chi"])
                self._indicazioni_al_motore()
                self._chiudi_richiesta(r, "riuscita")
        else:
            raise ValueError("Risposta sconosciuta")

    def _chiudi_richiesta(self, r, esito):
        """esito: riuscita, fallita, rifiutata o annullata."""
        if esito is None:
            return
        r["esito"], r["fine"] = esito, [self.stagione, self.campionato.numero_giornata if self.campionato else 0]
        if esito == "annullata":
            return
        if r["da"] == "tecnico":
            punti = pres.RAPPORTO.get((r["tipo"], esito), 0.0)
            r["punti"] = round(punti * (pres.SENZA_RISPOSTA if r["stato"] == "attesa" and esito != "rifiutata" else 1.0), 1)
            self._muovi_rapporto(r["punti"])
            testo = {"riuscita": "il tecnico apprezza", "fallita": "il tecnico ci è rimasto male",
                     "rifiutata": "il tecnico non l'ha presa bene"}[esito]
            if r["tipo"] == "riposo" and esito == "riuscita":
                testo = f"{self.per_id[r['chi']].nome} riposa nella prossima partita"
            self.notizia(f"{pres.NOMI[r['tipo']]}: {testo} (rapporto {round(self._rapporto())}).", "utente")
            return
        r["punti"] = round(self._muovi_fiducia(pres.fiducia(r, esito)), 1)
        testo = {"riuscita": "richiesta del presidente riuscita", "fallita": "richiesta del presidente mancata",
                 "rifiutata": "hai detto di no al presidente"}[esito]
        self.notizia(f"{pres.NOMI[r['tipo']]}: {testo}, fiducia {'+' if r['punti'] >= 0 else '−'}{_crediti(abs(r['punti']))}.",
                     "utente")

    def _richieste_settimana(self, giornata, turno):
        """Le richieste che si decidono sul campo."""
        c, u = self.campionato, self.utente
        mia = next((m for m in c.ultima if u in (m["casa"], m["ospite"])), None)
        for r in self.richieste:
            if r["esito"] is not None:
                continue
            if r["tipo"] == "riposo":   # non ha avuto risposta in tempo: il tecnico lascia perdere
                self._chiudi_richiesta(r, "annullata")
            elif r["tipo"] == "derby" and mia and giornata >= r["giornata"]:
                k = 0 if mia["casa"] == u else 1
                punti = 3 if mia["gol"][k] > mia["gol"][1 - k] else 1 if mia["gol"][0] == mia["gol"][1] else 0
                self._chiudi_richiesta(r, "riuscita" if punti >= r["bersaglio"] else "fallita")
            elif r["tipo"] == "punti" and mia:
                r["partite"] += 1
                if c.punti[u] - r["base"] >= r["bersaglio"]:
                    self._chiudi_richiesta(r, "riuscita")
                elif r["partite"] >= pres.GARE:
                    self._chiudi_richiesta(r, "fallita")
            elif r["tipo"] == "giovane" and mia:
                g = self.per_id[r["chi"]]
                if g.squadra != u:
                    self._chiudi_richiesta(r, "fallita")
                    continue
                stato = self.salute.get(g.id)
                giocati = min(90, c.minuti_ultimi.get(g.id, 0))
                if giocati or not ((stato is not None and stato.fuori > 0) or c.squalificati.get(g.id, 0) > 0):
                    r["partite"] += 1
                    r["fatto"] += giocati
                if r["fatto"] >= r["bersaglio"]:
                    self._chiudi_richiesta(r, "riuscita")
                elif r["partite"] >= pres.GARE_GIOVANE:
                    self._chiudi_richiesta(r, "fallita")
            elif r["tipo"] == "posizione" and c.a_meta:
                posto = 1 + c.classifica_parziale().index(u)
                self._chiudi_richiesta(r, "riuscita" if posto <= r["bersaglio"] else "fallita")
            elif r["tipo"] == "coppa" and turno:
                nomi = list(c.coppa.nomi)
                if u in c.coppa.partecipanti() and len(c.coppa.turni) >= nomi.index(r["bersaglio"]) \
                        or any(u in (m["casa"], m["ospite"]) for t in c.coppa.turni if t["nome"] == r["bersaglio"]
                               for m in t["partite"]):
                    self._chiudi_richiesta(r, "riuscita")
                elif c.coppa.eliminata(u):
                    self._chiudi_richiesta(r, "fallita")

    def _verifica_mercato(self, r):
        """Le richieste di mercato, alla chiusura della finestra o all'inizio della stagione."""
        u = self.u
        nuovi = [g for g in u.rosa if g.id not in r.get("rosa", ())]
        if r["tipo"] == "stella":
            riuscita = any(round(self.stima(g)[0]) >= r["bersaglio"] for g in nuovi)
        elif r["tipo"] == "monte":
            riuscita = mercato.monte(u) <= r["bersaglio"] + 0.05
        elif r["tipo"] == "vivaio":
            riuscita = sum(g.eta <= pres.ETA_VIVAIO for g in u.rosa) >= r["bersaglio"]
        elif r["tipo"] == "rinforzo":
            titolari = self._titolari_ruolo()
            riuscita = any(g.ruolo == r["ruolo"] and g.id in titolari for g in nuovi)
        else:
            return None
        return "riuscita" if riuscita else "fallita"

    def _fine_stagione_vita(self, posizione):
        """Fine della stagione, prima del giudizio della proprietà."""
        for p in self.promesse:
            if p["stato"] != "aperta":
                continue
            if self.per_id[p["id"]].squadra != self.utente and p["tipo"] != "cessione":
                self._chiudi_promessa(p, "annullata")
            elif p["tipo"] == "obiettivo":
                self._chiudi_promessa(p, "mantenuta" if posizione <= self.u.direttore.obiettivo[1] else "mancata")
            elif p["tipo"] == "minuti":
                self._giudica_minuti(p)
        for r in self.richieste:
            if r["esito"] is None:
                self._chiudi_richiesta(r, "annullata")
        c = self.campionato
        a, b = self.ultima_classifica[0].numero, self.ultima_classifica[1].numero
        if abs(c.punti[a] - c.punti[b]) <= rivali.VOLATA[0]:
            rivali.scalda(self.caldo, a, b, rivali.VOLATA[1])

    # -------------------------------------------- minuti chiesti al tecnico (LEG141)
    def _pulisci_spinte(self):
        mio = lambda i: self.per_id[i].squadra == self.utente and not self.per_id[i].ritirato
        self.spinte = [i for i in self.spinte if mio(i)]
        self.titolari_chiesti = [i for i in self.titolari_chiesti if mio(i)]
        self.riposi_chiesti = [i for i in self.riposi_chiesti if mio(i)]
        self.calci = {k: i for k, i in self.calci.items() if mio(i)}

    def _indicazioni_al_motore(self):
        """Minuti, titolari, riposi e piani per gli avversari chiesti dall'utente (LEG141, LEG172, LEG173)."""
        sq = self.per_motore[self.utente]
        sq["voluti"] = {**dict.fromkeys(self.spinte, pres.SPINTA_MINUTI),
                        **dict.fromkeys(self.titolari_chiesti, pres.SPINTA_TITOLARE)}
        sq["riposa"] = list(self.riposi_chiesti)
        sq["piani_avv"] = self.piani_avversari
        sq["calci"], sq["finali"] = dict(self.calci), dict(self.finali)   # LEG174-LEG175

    def _togli_indicazione(self, id_):
        for voci in (self.spinte, self.titolari_chiesti, self.riposi_chiesti):
            if id_ in voci:
                voci.remove(id_)

    def _con_il_tecnico(self):
        if self.fase not in ("stagione", "meta_stagione", "playoff") or self.per_motore is None:
            raise ValueError("Al tecnico si chiede durante la stagione")
        if self.u.tecnico is None:
            raise ValueError("Senza un tecnico non c'è nessuno a cui chiederlo")

    def _ascolta(self, g):
        if not pres.ascolta(self._rapporto(), self._distanza_titolare(g)):
            raise ValueError("Il tecnico dice di no: " + ("il vostro rapporto è troppo teso" if self._rapporto() < pres.RAPPORTO_MINIMO
                                                          else "per lui è troppo lontano dai titolari"))

    def indica(self, id_, cosa=None):
        """LEG172: 'titolare' finché non si toglie, 'riposo' per la prossima giornata, None per lasciar decidere il tecnico."""
        self._con_il_tecnico()
        g = self.per_id[id_]
        if g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        self._pulisci_spinte()
        voci = {"titolare": self.titolari_chiesti, "riposo": self.riposi_chiesti}.get(cosa)
        if voci is None and cosa:
            raise ValueError("Indicazione sconosciuta")
        if voci is not None:
            if id_ in voci:
                return
            if len(voci) >= pres.MASSIMO_INDICAZIONI:
                raise ValueError(f"Al massimo {pres.MASSIMO_INDICAZIONI} giocatori "
                                 + ("a riposo insieme" if cosa == "riposo" else "titolari per forza"))
            if cosa == "titolare":
                self._ascolta(g)
                self._muovi_rapporto(pres.COSTO_TITOLARE)
        self._togli_indicazione(id_)
        if voci is not None:
            voci.append(id_)
        self._indicazioni_al_motore()
        self.notizia({"titolare": f"Il tecnico è d'accordo: {g.nome} parte titolare.",
                      "riposo": f"{g.nome} resta a riposo nella prossima giornata.",
                      None: f"Il tecnico torna a scegliere da solo su {g.nome}."}[cosa or None], "utente")

    def _indicazione(self, id_):
        return ("titolare" if id_ in self.titolari_chiesti else "riposo" if id_ in self.riposi_chiesti
                else "minuti" if id_ in self.spinte else None)

    def _prossimo_avversario(self):
        """Il club della prossima partita di campionato o dei playoff, o None."""
        c = self.campionato
        if c is None or self.fase not in ("stagione", "meta_stagione", "playoff"):
            return None
        if c.playoff is not None:
            sfida = next((x for x in c.playoff.turni[-1]["sfide"] if x["passa"] is None
                          and self.utente in (x["alta"], x["bassa"])), None)
            return None if sfida is None else sfida["bassa"] if sfida["alta"] == self.utente else sfida["alta"]
        p = self._prossima_utente()
        return p[1] if p else None

    def vista_piano(self, club=None):
        """LEG173: il piano per il prossimo avversario (o per un altro club), con chi si marcherebbe a uomo secondo le
        formazioni probabili e le stime dell'utente."""
        n = self._prossimo_avversario() if club is None else int(club)
        if n is None or n == self.utente or not 0 <= n < len(self.squadre):
            raise ValueError("Non c'è una partita da preparare")
        p = self.piani_avversari.get(n) or {}
        d = {"n": n, "nome": self.nome(n), "colori": self.club[n]["colori"], "approccio": p.get("approccio"),
             "marca": bool(p.get("marca")), "approcci": list(tattica.APPROCCI), "uomo": None}
        noi, loro = self._formazione(self.utente), self._formazione(n)
        if noi is None or loro is None:
            return d
        stimato = lambda f: [(s.id, p, self.stima(self.per_id[s.id])[0] + s.valore_in(p) - s.livello)
                             for s, _, p, *_ in f.titolari]
        nostro, suo = stimato(noi), stimato(loro)
        m = tattica.marcatura(nostro, suo)
        if m:
            g, x = self.per_id[m["uomo"]], self.per_id[m["marcatore"]]
            d["uomo"] = {"id": g.id, "nome": g.nome, "pos": g.posizione, "scarto": round(m["scarto"], 1),
                         "toglie": round(m["toglie"], 1), "costa": m["costa"], "marcatore": x.nome, "marcatore_id": x.id}
        d["forza"] = [round(statistics.fmean(v for _, _, v in y), 1) for y in (nostro, suo)]
        return d

    def piano_avversario(self, club, approccio=None, marca=False):
        """LEG173: vale in tutte le partite della stagione contro quel club."""
        self._con_il_tecnico()
        club = int(club)
        if club == self.utente or not 0 <= club < len(self.squadre):
            raise ValueError("Scegli un altro club")
        if approccio and approccio not in tattica.APPROCCI:
            raise ValueError("Approccio sconosciuto")
        if approccio or marca:
            self.piani_avversari[club] = {"approccio": approccio or None, "marca": bool(marca)}
        else:
            self.piani_avversari.pop(club, None)
        self._indicazioni_al_motore()

    def vista_calci(self):
        """LEG174-LEG175: chi tira rigori e punizioni, con quanto è bravo ognuno secondo le stime dell'utente, e che cosa
        fare nei finali. 'tecnico': chi calcerebbe se decidesse lui, tra i titolari probabili."""
        self._con_il_tecnico()
        f = self._formazione(self.utente)
        titolari = [(s, d + ad + s.penalita(p)) for s, d, p, _, _, ad in f.titolari if p != "POR"] if f else []
        in_campo = {s.id for s, _ in titolari}
        calci = {}
        for quale, cap in tattica.CALCI.items():
            voci = []
            for g in self.u.rosa:
                scheda = DATI.schede.get(g.id)
                if scheda is not None and g.posizione != "POR":
                    v = scheda.cap.get(cap, 0) + self.stima(g)[0] - scheda.livello
                    voci.append([g.id, g.nome, g.posizione, round(max(1, min(99, v))), g.id in in_campo])
            voci.sort(key=lambda x: (-x[3], x[1]))
            suo = max(titolari, key=lambda x: x[0].cap.get(cap, 0) + x[1])[0].id if titolari else None
            calci[quale] = {"scelto": self.calci.get(quale), "tecnico": suo, "voci": voci}
        return {"calci": calci, "finali": {q: self.finali.get(q) for q in tattica.FINALI}}

    def scegli_calcia(self, quale, id_=None):
        """LEG174: chi tira i rigori o le punizioni quando è in campo; None: il più bravo, come fa il tecnico."""
        self._con_il_tecnico()
        if quale not in tattica.CALCI:
            raise ValueError("Scelta sconosciuta")
        if id_:
            g = self.per_id[id_]
            if g.squadra != self.utente or g.posizione == "POR":
                raise ValueError("Scegli un giocatore di movimento della tua rosa")
            self.calci[quale] = id_
        else:
            self.calci.pop(quale, None)
        self._indicazioni_al_motore()

    def scegli_finale(self, quando, cosa=None):
        """LEG175: che cosa fare nel finale quando si è sotto, in vantaggio o in parità; None: decide il tecnico."""
        self._con_il_tecnico()
        if quando not in tattica.FINALI or (cosa or None) not in tattica.FINALI[quando]:
            raise ValueError("Scelta sconosciuta")
        if cosa:
            self.finali[quando] = cosa
        else:
            self.finali.pop(quando, None)
        self._indicazioni_al_motore()

    def _calci_in_breve(self):
        """Le scelte fatte, per la carta della squadra."""
        return {"calci": [[q, i, self.per_id[i].nome] for q, i in self.calci.items()], "finali": dict(self.finali)}

    def _distanza_titolare(self, g):
        """Quanto vale in meno del titolare più debole del suo ruolo (negativo: è già tra i titolari)."""
        altri = sorted((x.valore for x in self.u.rosa if x.ruolo == g.ruolo and x is not g), reverse=True)
        n = sp.POSTI[g.ruolo]
        return (altri[n - 1] if len(altri) >= n else 0.0) - g.valore

    def chiedi_minuti(self, id_):
        """Chiede al tecnico di far giocare di più un giocatore, o toglie la richiesta."""
        g = self.per_id[id_]
        if g.squadra != self.utente:
            raise ValueError("Non è nella tua rosa")
        self._con_il_tecnico()
        self._pulisci_spinte()
        if id_ in self.spinte:
            self.spinte.remove(id_)
            self._indicazioni_al_motore()
            self.notizia(f"Il tecnico torna a scegliere da solo su {g.nome}.", "utente")
            return
        if len(self.spinte) >= pres.MASSIMO_SPINTE:
            raise ValueError(f"Il tecnico accetta al massimo {pres.MASSIMO_SPINTE} richieste insieme")
        self._ascolta(g)
        self._togli_indicazione(id_)
        self.spinte.append(id_)
        self._indicazioni_al_motore()
        self._muovi_rapporto(pres.COSTO_MINUTI)
        self.notizia(f"Il tecnico è d'accordo: {g.nome} giocherà di più.", "utente")

    # -------------------------------------------- premi del mese e Hall of Fame (LEG147-LEG148)
    def _foto_mese(self):
        c = self.campionato
        self.mese = {"s": self.stagione, "da": c.numero_giornata, "punti": list(c.punti),
                     "giocate": [c.vinte[i] + c.pari[i] + c.perse[i] for i in range(c.n)],
                     "base": {gid: (len(p["voti"]), p["gol"], p["assist"]) for gid, p in c.giocatori.items()}}

    def _mese_settimana(self, giornata):
        """Quando cambia il mese (o finisce il campionato) si danno i premi."""
        c = self.campionato
        if self.mese is None or self.mese["s"] != self.stagione:
            if giornata > 1:   # salvataggio di prima: si comincia a contare da adesso
                self._foto_mese()
                return
            self.mese = {"s": self.stagione, "da": 0, "punti": [0] * c.n, "giocate": [0] * c.n, "base": {}}
        date = self._date()["giornate"]
        if giornata < len(date) and date[giornata][:7] == date[giornata - 1][:7]:
            return
        quante = giornata - self.mese["da"]
        if quante < albo.GIORNATE_MESE:
            return
        nome, m = date_.mese(date[giornata - 1]), self.mese
        x = albo.giocatore_del_mese(m["base"], c.giocatori, quante)
        giocatore = tecnico = None
        if x:
            g = self.per_id[x[0]]
            giocatore = {"id": g.id, "nome": g.nome, "pos": g.posizione, "club": self.nome(g.squadra), "club_n": g.squadra,
                         "voto": x[1], "pres": x[2], "gol": x[3], "assist": x[4]}
        giocate = {i: c.vinte[i] + c.pari[i] + c.perse[i] - m["giocate"][i] for i in range(c.n)}
        punti = {i: c.punti[i] - m["punti"][i] for i in range(c.n)}
        previsti = {s.numero: _posto_previsto(s.direttore.obiettivo, c.n) for s in self.squadre if s.tecnico is not None}
        i = albo.tecnico_del_mese(punti, giocate, previsti)
        if i is not None:
            t = self.squadre[i].tecnico
            tecnico = {"id": t.id, "nome": t.nome, "club": self.nome(i), "club_n": i, "punti": punti[i], "partite": giocate[i]}
        self.premi_mese.append({"s": self.stagione, "mese": nome, "giocatore": giocatore, "tecnico": tecnico})
        if giocatore or tecnico:
            miei = [v["nome"] for v in (giocatore, tecnico) if v and v["club_n"] == self.utente]
            self.trofei.append({"tipo": "mese", "mio": bool(miei), "miei": miei, "mese": nome, "s": self.stagione,
                                "giocatore": giocatore, "tecnico": tecnico})
        for ruolo, v in (("Giocatore", giocatore), ("Tecnico", tecnico)):
            if v and v["club_n"] == self.utente:
                self.notizia(f"{ruolo} del mese di {nome}: {v['nome']}, del tuo club.", "utente")
        voci = [f"giocatore {giocatore['nome']} ({giocatore['club']})"] if giocatore else []
        voci += [f"tecnico {tecnico['nome']} ({tecnico['club']})"] if tecnico else []
        if voci:
            self.notizia(f"Premi del mese di {nome}: {', '.join(voci)}.", "lega")
        self._nuova_uscita(nome)   # LEG154-LEG155
        self._foto_mese()

    def _conto_hall(self, gid):
        """Punti di una carriera per la Hall of Fame e i suoi numeri."""
        righe = self.carriere.get(gid, [])
        dove = {r["stagione"]: r for r in self.storia}
        titoli = sum(1 for r in righe if r[1] is not None and dove.get(r[0], {}).get("campione_n") == r[1])
        coppe = sum(1 for r in righe if r[1] is not None and dove.get(r[0], {}).get("coppa_n") == r[1])
        premi = [nome for _, nome in self._premi_di(gid) if nome != "Hall of Fame"]
        return albo.punti(righe, premi, titoli, coppe), titoli, coppe, premi

    def _voce_hall(self, gid, stagione):
        g, righe = self.per_id.get(gid), self.carriere.get(gid, [])
        if g is None or len({r[0] for r in righe}) < albo.STAGIONI_MINIME:
            return None
        punti, titoli, coppe, premi = self._conto_hall(gid)
        club = Counter()
        for r in righe:
            club[r[1]] += r[2]
        n = club.most_common(1)[0][0]
        return {"id": gid, "nome": g.nome, "pos": g.posizione, "stagione": stagione, "punti": punti,
                "stagioni": len({r[0] for r in righe}), "club": self.nome(n), "club_n": n, "pres": sum(r[2] for r in righe),
                "gol": sum(r[4] for r in righe), "ass": sum(r[5] for r in righe), "titoli": titoli, "coppe": coppe,
                "premi": len(premi), "tuo": any(r[1] == self.utente for r in righe)}

    def _hall_of_fame(self, ritirati, stagione, notizie=True):
        dentro = {x["id"] for x in self.hall}
        voci = [v for v in (self._voce_hall(g.id, stagione) for g in ritirati if g.id not in dentro)
                if v and v["punti"] >= albo.SOGLIA]
        for v in sorted(voci, key=lambda v: -v["punti"]):
            self.hall.append(v)
            if notizie:
                self.notizia(f"{v['nome']} entra nella Hall of Fame: {v['stagioni']} stagioni, {v['premi']} premi, "
                             f"{v['titoli']} titol{'o' if v['titoli'] == 1 else 'i'}.", "utente" if v["tuo"] else "lega")

    def _hall_di_prima(self):
        ultima = {}
        for gid in self.ritirati_ids:
            righe = self.carriere.get(gid)
            if righe and gid in self.per_id:
                ultima.setdefault(righe[-1][0], []).append(self.per_id[gid])
        for stagione in sorted(ultima):
            self._hall_of_fame(ultima[stagione], stagione, notizie=False)

    def _vista_hall(self):
        """I membri della Hall of Fame, dal più recente, e chi in attività ci si avvicina di più."""
        attivi = []
        for gid, righe in self.carriere.items():
            g = self.per_id.get(gid)
            if g is None or g.ritirato or len({r[0] for r in righe}) < albo.STAGIONI_MINIME:
                continue
            v = self._voce_hall(gid, None)
            if v and v["punti"] >= albo.SOGLIA / 3:
                attivi.append({**v, "eta": g.eta, "club": self.nome(g.squadra) if g.squadra is not None else "svincolato"})
        attivi.sort(key=lambda v: -v["punti"])
        return {"membri": sorted(self.hall, key=lambda v: (-v["stagione"], -v["punti"])), "attivi": attivi[:12],
                "soglia": albo.SOGLIA, "stagioni_minime": albo.STAGIONI_MINIME}

    # -------------------------------------------- viste delle novità
    def _umore_vista(self, g):
        """L'umore di un giocatore dell'utente, con le cause e che cosa si può fare."""
        umore = sp.umore(g)
        nome, testo, _ = sp.CARATTERI[sp.carattere(self.seme, g.id)]
        cause = [[self._testo_causa(k, v), v] for k, v in zip(sp.CAUSE, getattr(g, "cause", ()) or ()) if abs(v) >= 1]
        cause.sort(key=lambda x: -abs(x[1]))
        voci, motivo = self.promesse_possibili(g)
        p = self._promessa_aperta(g.id)
        in_stagione = self.fase in ("stagione", "meta_stagione", "playoff")
        amici, attriti = self._legami(self.u).get(g.id, ((), ()))
        persone = lambda ids: [{"id": i, "nome": self.per_id[i].nome} for i in ids]
        return {"capitano": getattr(self.u, "capitano", None) == g.id, "autorita": self._vista_autorita(g),
                "amici": persone(amici), "attriti": persone(attriti),
                "umore": round(umore), "livello": sp.livello(umore), "chiede": sp.chiede(g), "carattere": [nome, testo],
                "cause": cause, "effetto": round(sp.effetto(umore), 1), "promesse": [[k, sp.PROMESSE[k], t] for k, t in voci.items()],
                "motivo": motivo, "promessa": self._vista_promessa(p) if p else None,
                "spinta": g.id in self.spinte, "minuti": in_stagione and self.u.tecnico is not None}

    def _vista_autorita(self, g):
        return sp.livello_autorita(self._autorita(self.u).get(g.id, 0.0))

    def _vista_capitano(self):
        """LEG163: il capitano dell'utente, che cosa porta ai compagni e chi altro potrebbe avere la fascia."""
        id_ = getattr(self.u, "capitano", None)
        voti = self._autorita(self.u)
        if id_ not in voti:
            return None
        g, u = self.per_id[id_], sp.umore(self.per_id[id_])
        altri = sorted((i for i in voti if i != id_), key=lambda i: -voti[i])[:5]
        return {"id": id_, "nome": g.nome, "umore": round(u), "livello": sp.livello(u), "autorita": sp.livello_autorita(voti[id_]),
                "effetto": sp.punti_capitano(u, voti[id_]), "scelto": self.fascia_scelta,
                "altri": [{"id": i, "nome": self.per_id[i].nome, "autorita": sp.livello_autorita(voti[i])} for i in altri]}

    def _vista_promessa(self, p):
        g = self.per_id[p["id"]]
        d = {"id": p["id"], "nome": g.nome, "tipo": sp.PROMESSE[p["tipo"]], "testo": p["testo"], "stato": p["stato"]}
        if p["tipo"] == "minuti" and p["possibili"]:
            d["finora"] = f"{p['minuti']} minuti in {p['possibili'] // 90} partit{'a' if p['possibili'] == 90 else 'e'}"
        return d

    def vista_spogliatoio(self):
        u = self.u
        if not u.rosa:
            return None
        ordine = sorted(u.rosa, key=sp.umore)
        media = statistics.fmean(sp.umore(g) for g in u.rosa)
        voce = lambda g: {**self.breve(g), "causa": self._testo_causa(sp.causa(g)) if sp.causa(g) else None}
        coppie = lambda elenco: [[{"id": i, "nome": self.per_id[i].nome} for i in k] for k in elenco]
        amici, attriti = self._rapporti(u)
        return {"capitano": self._vista_capitano(), "amici": coppie(amici), "attriti": coppie(attriti),
                "media": round(media), "livello": sp.livello(media),
                "scontenti": [voce(g) for g in ordine if sp.umore(g) < sp.SCONTENTO or sp.chiede(g)][:8],
                "chiedono": sum(sp.chiede(g) for g in u.rosa),
                "promesse": [self._vista_promessa(p) for p in self.promesse if p["stato"] == "aperta"],
                "spinte": [[i, self.per_id[i].nome] for i in self.spinte]}

    def _vista_richiesta(self, r):
        d = {k: r[k] for k in ("n", "da", "tipo", "testo", "stato", "esito", "s")}
        d["titolo"], d["punti"], d["chi"] = pres.NOMI[r["tipo"]], r.get("punti"), r.get("chi")
        if r["esito"] is None:
            d["risponde"] = r["stato"] == "attesa" and r.get("vista") in (None, self._adesso())
            if d["risponde"] and r.get("leggera"):
                d["leggera"] = r["leggera"][1]
            if r["tipo"] == "giovane":
                d["finora"] = f"{r['fatto']} minuti in {r['partite']} partit{'a' if r['partite'] == 1 else 'e'}"
            elif r["tipo"] == "punti":
                punti = self.campionato.punti[self.utente] - r["base"]
                d["finora"] = f"{punti} punt{'o' if punti == 1 else 'i'} in {r['partite']} partit{'a' if r['partite'] == 1 else 'e'}"
        return d

    def vista_richieste(self):
        nome, testo, _ = pres.CARATTERI[self._presidente()]
        rapporto = self._rapporto()
        for r in self.richieste:   # da quando l'utente la vede ha tempo fino alla mossa dopo
            if r["esito"] is None and r["stato"] == "attesa" and r.get("vista") is None:
                r["vista"] = self._adesso()
        aperte = [self._vista_richiesta(r) for r in self.richieste if r["esito"] is None]
        chiuse = [self._vista_richiesta(r) for r in self.richieste
                  if r["esito"] not in (None, "annullata") and r["s"] == self.stagione]
        return {"presidente": [nome, testo], "rapporto": round(rapporto), "livello": pres.livello_rapporto(rapporto),
                "aperte": aperte, "chiuse": chiuse[::-1][:6]}

    def trova(self, testo, escludi=None):
        """Cerca un giocatore per nome tra tutti quelli della lega, per il confronto."""
        testo = nomi_.normalizza((testo or "").strip())
        if len(testo) < 2:
            return {"giocatori": []}
        classe = {g.id: g for g in (self.prossima_classe or [])}
        if self.candidati is not None and self.fase in ("draft_iniziale", "draft"):
            classe.update({g.id: g for g in self.candidati.rimasti()})
        tutti = {g.id: g for s in self.squadre for g in s.rosa}
        tutti.update({g.id: g for g in self.liberi})
        tutti.update(classe)
        tutti.update({i: self.per_id[i] for i in self.ritirati_ids if i in self.per_id})
        trovati = [g for g in tutti.values() if g.id != escludi and testo in nomi_.normalizza(g.nome)]
        trovati.sort(key=lambda g: (g.ritirato, -self.stima(g)[0]))
        righe = []
        for g in trovati[:20]:
            d = self.breve(g)
            d["dove"] = "ritirato" if g.ritirato else self.nome(g.squadra) if g.squadra is not None else \
                "draft" if g.id in classe else "svincolato"
            righe.append(d)
        return {"giocatori": righe, "totale": len(trovati)}

    def calendario_mese(self):
        """LEG146: tutte le partite dell'utente con la data: campionato, coppa e playoff, giocate o da giocare."""
        c = self.campionato
        if c is None:
            return {"stagione": self.stagione, "eventi": [], "oggi": None}
        date, u = self._date(), self.utente
        eventi = []
        for p in self.calendario():
            eventi.append({**p, "tipo": "campionato", "data": date["giornate"][p["g"] - 1], "nome": f"Giornata {p['g']}"})

        def giocata(m, tipo, nome, data):
            casa = m["casa"] == u
            avv = m["ospite"] if casa else m["casa"]
            chiave = m.get("chiave")
            rigori = m.get("rigori")
            return {"tipo": tipo, "nome": nome, "data": data, "casa": casa, "avv": self.nome(avv), "avv_n": avv, "giocata": True,
                    "colori": self.club[avv]["colori"], "derby": self._rivalita(u, avv),
                    "ris": f"{m['gol'][0]}–{m['gol'][1]}" + (f" ({rigori[0]}–{rigori[1]} rig.)" if rigori else ""),
                    "esito": self._esito_partita(m), "chiave": chiave if chiave in c.dettagli else None}
        if c.coppa is not None:
            for k, nome in enumerate(c.coppa.nomi):
                if k < len(c.coppa.turni):
                    m = next((m for m in c.coppa.turni[k]["partite"] if u in (m["casa"], m["ospite"])), None)
                    if m:
                        eventi.append(giocata(m, "coppa", f"Coppa, {nome.lower()}", date["coppa"][k]))
                elif not c.coppa.eliminata(u) and (k > len(c.coppa.turni) or u in c.coppa.partecipanti()
                                                   or nome == "Turno preliminare"):
                    if nome == "Turno preliminare" and u not in c.coppa.partecipanti():
                        continue
                    eventi.append({"tipo": "coppa", "nome": f"Coppa, {nome.lower()}", "data": date["coppa"][k], "giocata": False,
                                   "avv": "da sorteggiare", "avv_n": None, "se": k > len(c.coppa.turni)})
        P = c.playoff
        if P is not None:
            k = 0
            for t in P.turni:
                mia = next((x for x in t["sfide"] if u in (x["alta"], x["bassa"])), None)
                gare = 1 if t["nome"] == "Finale" else 2
                for gara in range(gare):
                    nome = "Playoff, " + self._nome_gara(t["nome"], gara).lower()
                    if mia and gara < len(mia["partite"]):
                        eventi.append(giocata(mia["partite"][gara], "playoff", nome, date["playoff"][k]))
                    elif mia:
                        avv = mia["bassa"] if u == mia["alta"] else mia["alta"]
                        eventi.append({"tipo": "playoff", "nome": nome, "data": date["playoff"][k], "giocata": False,
                                       "avv": self.nome(avv), "avv_n": avv, "colori": self.club[avv]["colori"],
                                       "casa": None if gare == 1 else (u == mia["alta"]) == (gara == 1)})
                    k += 1
        eventi.sort(key=lambda e: e["data"])
        prossimo = next((e["data"] for e in eventi if not e["giocata"]), None)
        return {"stagione": self.stagione, "eventi": eventi, "oggi": prossimo or (eventi[-1]["data"] if eventi else None),
                "giornata": c.numero_giornata, "giornate": len(c.giornate)}

    def _esito_partita(self, m):
        """V, N o P per l'utente; nelle sfide a eliminazione conta chi passa."""
        if m.get("passa") is not None and m.get("totale") is None:
            return "V" if m["passa"] == self.utente else "P"
        k = 0 if m["casa"] == self.utente else 1
        mio, suo = m["gol"][k], m["gol"][1 - k]
        return "V" if mio > suo else "P" if mio < suo else "N"

    # ------------------------------------------------------------ completamento e nuova stagione
    def mancanti(self):
        u = self.u
        ruoli = {r: max(0, self.regole.minimi[r] - u.conta(r)) for r in sd.RUOLI}
        return ruoli, max(0, self.regole.rosa_minima - len(u.rosa))

    def firma_minimo(self, id_):
        """Firme dopo la sessione: allo stipendio minimo per una stagione, anche oltre il tetto (LEG28)."""
        if self.fase != "completamento":
            raise ValueError("Fase sbagliata")
        g = self.per_id[id_]
        if g not in self.liberi:
            raise ValueError("Non è svincolato")
        if g.id in self.u.tagliati:   # LEG167
            raise ValueError(mercato.NON_SI_RIPRENDE)
        if len(self.u.rosa) >= ROSA_MASSIMA:
            raise ValueError(f"Rosa massima {ROSA_MASSIMA}")
        ex = g.ex_squadra
        self.liberi.remove(g)
        mercato.firma(g, self.u, mercato.MINIMO, 1)
        self._registra_firme({g.id: ex})
        self.notizia(f"{g.nome} firma al minimo per una stagione.", "utente")

    def completa_minimi(self):
        """Il computer completa i minimi di ruolo dell'utente con i migliori svincolati secondo la sua stima."""
        ruoli, totale = self.mancanti()
        liberi = lambda: [g for g in self.liberi if g.id not in self.u.tagliati]   # LEG167
        for ruolo, n in ruoli.items():
            for _ in range(n):
                scelti = sorted((g for g in liberi() if g.ruolo == ruolo), key=lambda g: -self.stima(g)[0])
                if scelti:
                    self.firma_minimo(scelti[0].id)
                else:
                    dalla_riserva = [g for g in self.riserva if g.ruolo == ruolo]
                    if not dalla_riserva:
                        continue
                    g = min(dalla_riserva, key=lambda g: g.picco)
                    self.riserva.remove(g)
                    g.imposta_eta(round(self.rnd.triangular(*self.regole.eta_classe)))
                    mercato.firma(g, self.u, mercato.MINIMO, 1)
        ruoli, totale = self.mancanti()
        for _ in range(totale):
            if liberi():
                self.firma_minimo(max(liberi(), key=lambda g: self.stima(g)[0]).id)

    def inizia_stagione(self):
        if self.fase != "completamento":
            raise ValueError("Fase sbagliata")
        ruoli, totale = self.mancanti()
        if any(ruoli.values()) or totale:
            raise ValueError("La rosa non rispetta ancora i minimi")
        ordine = [s for s in self.ordine_annuale if s.numero != self.utente]
        prima = {g.id: g.ex_squadra for g in self.liberi}
        self.liberi = sd.completa_rose(ordine, self.regole, self.liberi, self.riserva, self.rnd, self.contatori)
        mercato.completa_contratti(self.squadre)
        self._registra_firme(prima)
        problemi = sd.controlla(self.squadre, self.regole, self.ritirati_ids)
        if problemi:
            self.notizia("Controllo rose: " + "; ".join(problemi[:3]), "lega")
        self.stagione += 1
        self._prepara_stagione()

    # ------------------------------------------------------------ viste (JSON)
    def breve(self, g, statistiche=None):
        stima, dev, livello = self.stima(g)
        info = INFO.get(g.id, {})
        d = {"id": g.id, "nome": g.nome, "eta": g.eta, "pos": g.posizione, "sec": list(g.secondarie),
             "ruolo": g.ruolo, "fascia": g.fascia, "naz": info.get("naz", ""), "stima": round(stima),
             "min": round(stima - dev), "max": round(stima + dev), "con": round(livello),
             "club": g.squadra, "stip": round(g.stipendio, 2), "anni": g.anni, "esord": g.esordiente,
             "opz": g.opzione}
        pot = round(self.potenziale(g, stima))
        if pot > d["stima"]:   # LEG179
            d["pot"] = pot
        if self.provini and g.id in self.provini["prima"]:   # LEG177
            d["prov"] = True
        piano = self.u.piani.get(g.id) if g.squadra == self.utente else None
        if piano:
            d["piano"] = allenamento.NOMI_TIPI[piano["tipo"]] + (f" ({piano['pos']})" if piano["pos"] else "")
        if g.bloccato:
            d["bloc"] = True   # firmato quest'estate o appena arrivato con uno scambio (LEG78)
        numero = self._maglia(g)   # LEG149
        if numero is not None:
            d["num"] = numero
        if g.squadra is not None and getattr(self.squadre[g.squadra], "capitano", None) == g.id:   # LEG163
            d["cap"] = True
        if g.squadra is not None and sp.chiede(g):   # LEG137: chi chiede la cessione lo sanno tutti
            d["chiede"] = True
        if g.squadra == self.utente:
            d["umore"], d["liv"] = round(sp.umore(g)), sp.livello(sp.umore(g))
        stato = self.salute.get(g.id)
        if stato is not None:
            d["cond"] = round(stato.condizione)
            d["ritmo"] = round(getattr(stato, "ritmo", 85.0))   # LEG108
            if stato.fuori > 0:
                d["inf"] = [getattr(stato, "descrizione", "") or stato.gravita, *stato.stima]
        if statistiche is not None:
            p = statistiche.get(g.id)
            if p:
                d["pres"], d["gol"], d["ass"] = p["presenze"], p["gol"], p["assist"]
                d["voto"] = round(statistics.fmean(p["voti"]), 2) if p["voti"] else None
        squal = self.squalifiche.get("campionato", {}).get(g.id)
        if squal:
            d["squal"] = squal
        squal = self.squalifiche.get("coppa", {}).get(g.id)
        if squal:
            d["squal_coppa"] = squal
        if self.campionato is not None and not self.campionato.finito and g.id in self.campionato.diffidati:
            d["diff"] = True
        return d

    def _prezzo(self, g):
        return cassa_.prezzo_riferimento(self.stipendio_indicativo(g), g.stipendio, g.anni)

    def statistiche(self):
        return self.campionato.giocatori if self.campionato is not None else None

    def scheda(self, id_):
        g = self.per_id[id_]
        d = self.breve(g, self.statistiche())
        stima, dev, livello = self.stima(g)
        info = INFO.get(g.id, {})
        d.update({"anno": info.get("anno"), "piede": info.get("piede"), "altezza": info.get("alt"),
                  "nome_pos": NOMI_POSIZIONI.get(g.posizione, g.posizione), "dev": round(dev, 1),
                  "futuro": self.futuro(g, stima), "ritirato": g.ritirato,
                  "stagioni_lega": g.stagioni_in_rosa, "stagioni_titolare": g.stagioni_titolare,
                  "carriera": [[s, self.nome(c), *resto] for s, c, *resto in self.carriere.get(g.id, [])],
                  "premi": self._premi_di(g.id),   # LEG131
                  "seguito": g.id in self.da_seguire,   # LEG135
                  "nome_club": self.nome(g.squadra), "colori": self.club[g.squadra]["colori"] if g.squadra is not None else None,
                  "tuo": g.squadra == self.utente and not g.ritirato,
                  "storia_inf": self.storia_infortuni.get(g.id, [])})   # LEG109
        if d.get("prov"):
            d["prima_del_provino"] = self.provini["prima"][g.id]
        elif g.squadra is None and self._provini_aperti():   # LEG177
            posti, dal = self._chi_viene()
            if g.id in posti:
                d["provino"] = {"viene": posti[g.id] >= dal, "rimasti": cn.INVITI - len(self._provini()["fatti"])}
        d["rinunciabile"] = g.id in self.scelti_draft and g.squadra == self.utente   # LEG176
        scheda = DATI.schede.get(g.id)
        if scheda is not None:
            delta = stima - scheda.livello
            d["aree"] = [[AREE.get(k, k), round(max(1, min(99, v + delta)))] for k, v in info.get("aree", {}).items()]
            if livello >= SOGLIA_CAPACITA:
                d["capacita"] = sorted(([CAPACITA[k], round(max(1, min(99, v + delta)))]
                                        for k, v in scheda.cap.items() if k in CAPACITA), key=lambda x: -x[1])
            spost = self.stato_intesa.tendenze(g.id)
            if livello >= SOGLIA_TENDENZE:
                d["tendenze"] = self._tendenze(scheda, spost)
            if livello >= SOGLIA_TENDENZE or g.squadra == self.utente:
                d["adattamento"] = self._adattamento(spost)
        if (livello >= SOGLIA_TENDENZE or g.squadra == self.utente) and not g.ritirato:
            posto = compito = None
            if g.squadra is not None:
                f = self._formazione(g.squadra)
                for sc, _, p, _, cm, _ in (f.titolari if f else []):
                    if sc.id == g.id:
                        posto, compito = p, cm
            i = self.intesa(g, posto, compito)
            if i:
                i["posto"] = posto
                i["compito"] = COMPITI.get(compito, "") if compito else ""
                sc = mp.scheda_di(g, DATI)
                i["ruolo"] = round(sc.valore_in(posto) - sc.livello) if posto else 0
                d["intesa"] = i
        if d["tuo"]:   # LEG137, LEG145
            d["vita"] = self._umore_vista(g)
            tipo, motivo = self._tipo_trattativa(g) if self.fase in self.FASI_ESTATE + ("meta_stagione",) else (None, None)
            d["trattativa"] = tipo
            d["indicazione"] = self._indicazione(g.id)   # LEG172
            d["tagliabile"] = self._svincolati_aperti()   # LEG169
        voce = self.ex.get(g.id)   # LEG143
        if voce and g.squadra is not None and self.stagione - voce[2] < rivali.DURATA_EX and voce[0] != g.squadra:
            d["ex_club"] = [self.nome(voce[0]), voce[1]]
        if g.squadra is not None and not g.ritirato:
            d["compagni"] = self.compagni(g)
        if g.squadra is not None and not g.ritirato:
            d["prezzo"] = self._prezzo(g)   # LEG112: stima del club dell'utente
        if g.squadra is None and g.id in self.u.tagliati:   # LEG167
            d["tagliato"] = mercato.NON_SI_RIPRENDE
        if g.squadra is None and self.fase in ("stagione", "meta_stagione") and g in self.liberi:   # LEG169
            d["trattativa"], d["non_firma"] = self._tipo_svincolato(g)
            d["richiesta"] = round(self.stipendio_indicativo(g), 2)
        if g.squadra is None and self.fase == "svincolati":
            d["richiesta"] = round(self.stipendio_indicativo(g), 2)
            d["durata"] = mercato.durata(g)
            d["offerta"] = self.offerte.get(g.id)
            d["offerta_anni"] = self.offerte_anni.get(g.id)
            d["durate"] = self._durate_mercato(g)
            d["non_torna"] = g.ex_squadra == self.utente and sp.rifiuta(g)
            d["interesse"] = self._mercato().interesse.get(g.id, 0)
            d["risposta"] = self._risposta_svincolato(g)
        return d

    def _durate_mercato(self, g):
        """LEG145: le durate che si possono offrire a uno svincolato, con quello che chiede per ognuna."""
        base = self.stipendio_indicativo(g)
        return [[n, max(mercato.MINIMO, round(base * mercato.fattore_durata(g, n), 2))] for n in mercato.durate(g)]

    def compagni(self, g):
        """LEG73: intesa media con i compagni di rosa, i 3 migliori e peggiori, familiarità con il sistema."""
        s = self.squadre[g.squadra]
        elenco = self.stato_intesa.compagni(g.id, [x.id for x in s.rosa])
        if not elenco:
            return None
        nome = lambda i: self.per_id[i].nome if i in self.per_id else i
        a = self._allenatore_in_campo(g.squadra)
        return {"media": round(statistics.fmean(v for _, v in elenco)),
                "migliori": [[i, nome(i), round(v)] for i, v in elenco[:3]],
                "peggiori": [[i, nome(i), round(v)] for i, v in elenco[-3:][::-1]] if len(elenco) > 3 else [],
                "familiarita": round(self.stato_intesa.familiarita_con(g.id, a.id)) if a is not None else None,
                "tecnico": a.nome if a is not None else None}

    @staticmethod
    def _tendenze(scheda, spost=None):
        esito = []
        etichette = {tat: DIMENSIONI[dim] for dim, tat in mp.DIM_TAT.items()}
        etichette.update(TENDENZE_PORTIERI)
        for codice, (nome, basso, alto) in etichette.items():
            v = scheda.tat.get(codice)
            if v is not None and spost:
                v += spost.get(codice, 0.0)   # LEG101: tendenze adattate al tecnico
            if v is not None and (v <= 35 or v >= 65):
                esito.append([nome, basso if v <= 35 else alto, v <= 20 or v >= 80])
        return esito

    @staticmethod
    def _adattamento(spost, soglia=ADATTAMENTO_VISIBILE, quante=2):
        """LEG104: le tendenze che si sono spostate di più verso le richieste dei tecnici: [[dimensione, verso,
        punti]], verso = l'estremo verso cui si è spostata."""
        if not spost:
            return []
        dims = {tat: DIMENSIONI[d] for d, tat in mp.DIM_TAT.items()}
        voci = sorted(((v, tat) for tat, v in spost.items() if tat in dims and abs(v) >= soglia),
                      key=lambda x: -abs(x[0]))[:quante]
        return [[dims[tat][0], dims[tat][2] if v > 0 else dims[tat][1], round(abs(v))] for v, tat in voci]

    def vista_tecnico(self, t):
        if t is None:
            return None
        a = self._stile(t)
        info = INFO_TECNICI.get(t.id, {})
        return {"id": t.id, "nome": t.nome, "eta": t.eta, "fascia": t.fascia, "indice": round(t.indice, 1),
                "modulo": a.modulo, "ex": t.ex_calciatore, "generato": t.generato, "naz": info.get("naz", ""),
                "periodo": info.get("periodo", ""), "stile": info.get("stile", ""), "club": t.squadra,
                "filosofia": [[nome, a.fil[k], basso, alto] for k, (nome, basso, alto) in FILOSOFIA.items()],
                "marcatura": a.fil.get("marcatura", ""),
                "competenze": [[nome, a.comp[k]] for k, nome in COMPETENZE.items()],
                "giovani": round(a.giovani), "rotazione": round(a.rotazione),
                "compiti": [COMPITI.get(c, c) for c in a.compiti],
                "premi": [r["stagione"] for r in self.storia if ((r.get("premi") or {}).get("tecnico") or {}).get("id") == t.id],
                **self._contratto(t, cassa_.stipendio_tecnico(t))}

    def tecnici_liberi(self):
        liberi = sorted((t for t in self.tecnici if t.stato == "libero"), key=lambda t: -t.indice)
        return [self.vista_tecnico(t) for t in liberi]

    def _allenatore_in_campo(self, numero):
        """Il tecnico com'è in campo: con il mandato in stagione, altrimenti com'è di suo. None senza tecnico."""
        if self.campionato is not None and not self.campionato.finito and self.per_motore is not None:
            return self.per_motore[numero]["allenatore"]
        t = self.squadre[numero].tecnico
        return self._stile(t) if t is not None else None

    @staticmethod
    def giudizio_intesa(x):
        return "ottima" if x >= 0.25 else "buona" if x >= -0.5 else "discreta" if x >= -1.5 else "scarsa"

    def intesa(self, g, posto=None, compito=None, numero=None):
        """Intesa con il tecnico (MOT023): punti di valore guadagnati o persi in ogni partita per lo stile, e le
        tendenze più lontane da quanto chiede. Tecnico del club, o dell'utente per chi non ha club."""
        numero = (g.squadra if g.squadra is not None else self.utente) if numero is None else numero
        allenatore = self._allenatore_in_campo(numero)
        scheda = DATI.schede.get(g.id)
        if allenatore is None or scheda is None:
            return None
        posto = posto or scheda.posizione
        if posto == "POR":   # i portieri non hanno tendenze di gioco: nessuna intesa da misurare
            return None
        familiarita = self.stato_intesa.familiarita_con(g.id, allenatore.id)   # LEG71: la penalità di stile cala
        spost = self.stato_intesa.tendenze(g.id)   # LEG101: tendenze adattate al tecnico
        valore = self.stato_intesa.adesione(mp.adesione(scheda, posto, compito, allenatore, DATI, spost)
                                            - allenatore.dissonanza, allenatore.dissonanza, g.id, familiarita)
        contrasti = []
        if posto != "POR":
            richieste = mp.richieste_tendenze(posto, compito, allenatore, DATI)
            for d, tat in mp.DIM_TAT.items():
                scarto = mp.tendenza(scheda, tat, spost) - richieste[d]
                if abs(scarto) >= 20:
                    nome, basso, alto = DIMENSIONI[d]
                    contrasti.append((abs(scarto), [nome, alto if scarto < 0 else basso, basso if scarto < 0 else alto]))
        contrasti = [c for _, c in sorted(contrasti, key=lambda x: -x[0])[:3]]
        return {"valore": round(valore, 1) + 0.0, "giudizio": self.giudizio_intesa(valore), "contrasti": contrasti,
                "mandato": round(allenatore.dissonanza, 2), "tecnico": allenatore.nome, "tuo": numero == self.utente,
                "familiarita": round(familiarita)}

    def _formazione(self, numero):
        s = self.squadre[numero]
        if len(s.rosa) < 11 or not any(g.posizione == "POR" for g in s.rosa):
            return None
        c = self.campionato
        if c is not None and not c.finito and self.per_motore is not None:
            sq = self.per_motore[numero]
            fuori = {g.id for g, _ in sq["rosa"] if c.squalificati.get(g.id, 0) > 0
                     or (self.salute.get(g.id) and self.salute[g.id].fuori > 0)}
            rosa, allenatore, giovani = [x for x in sq["rosa"] if x[0].id not in fuori], sq["allenatore"], sq["giovani"]
            scelta = c.per_scelta(numero, rosa)   # LEG101-LEG102: come la sceglierà il tecnico
            riposo = {i: -p for i, p in (sq.get("voluti") or {}).items()}   # LEG141, LEG172
            for i in sq.get("riposa") or ():
                riposo[i] = riposo.get(i, 0.0) + mp.RIPOSO_CHIESTO
            scelta["riposo"] = riposo or None
        else:
            rosa = [(mp.scheda_di(g, DATI), g.valore - DATI.schede[g.id].livello) for g in s.rosa]
            allenatore = self._stile(s.tecnico)
            giovani = frozenset(g.id for g in s.rosa if g.eta <= mp.ETA_GIOVANI)
            scelta = {"spostamenti": self.stato_intesa.spostamenti}
        try:
            return mp.prepara_formazione(rosa, allenatore, DATI, giovani=giovani, **scelta)
        except (ValueError, KeyError, IndexError):
            return None

    def formazione(self, numero=None):
        numero = self.utente if numero is None else numero
        f = self._formazione(numero)
        if f is None:
            return None
        a, I = self._allenatore_in_campo(numero), self.stato_intesa
        in_campo = [(sc.id, p) for sc, _, p, _, _, _ in f.titolari]
        titolari = []
        for sc, _, p, lato, cm, ad in f.titolari:
            if a is not None:   # con la familiarità con il sistema del tecnico, come in partita (LEG71)
                ad = I.adesione(ad, a.dissonanza, sc.id, I.familiarita_con(sc.id, a.id))
            m = I.media(sc.id, p, in_campo)
            titolari.append({"id": sc.id, "nome": sc.nome, "posto": p, "lato": lato,
                             "compito": COMPITI.get(cm.id if hasattr(cm, "id") else cm, ""),
                             "intesa": round(ad, 1) + 0.0, "ruolo": round(sc.valore_in(p) - sc.livello),  # 0 nel suo posto
                             "compagni": round(m if m is not None else intesa_.BASE)})
        return {"modulo": f.modulo, "titolari": titolari,
                "intesa": round(statistics.fmean(x["intesa"] + x["ruolo"] for x in titolari), 1) + 0.0,
                "compagni": round(I.squadra(in_campo)),          # intesa tra compagni (LEG68, LEG70)
                "effetto_compagni": round(statistics.fmean(I.effetto(i, p, in_campo) for i, p in in_campo), 1) + 0.0,
                "panchina": [{"id": sc.id, "nome": sc.nome, "pos": sc.posizione} for sc, _ in f.panchina]}

    def rosa(self, numero=None):
        numero = self.utente if numero is None else numero
        s = self.squadre[numero]
        ordine = {p: i for i, p in enumerate(("POR", "DC", "TER", "MED", "CC", "TRQ", "ALA", "ATT"))}
        stat = self.statistiche()
        giocatori = sorted((self.breve(g, stat) for g in s.rosa), key=lambda d: (ordine.get(d["pos"], 9), -d["stima"]))
        f = self._formazione(numero)
        in_campo = {sc.id: (p, cm) for sc, _, p, _, cm, _ in f.titolari} if f else {}
        for d in giocatori:   # intesa con il tecnico nel posto in cui gioca (o nel suo), se si conoscono le tendenze
            g = self.per_id[d["id"]]
            if numero == self.utente or self.stima(g)[2] >= SOGLIA_TENDENZE:  # i tuoi: lo dice il tuo tecnico
                posto, compito = in_campo.get(g.id, (None, None))
                i = self.intesa(g, posto, compito, numero=numero)
                if i:   # come in formazione e nella scheda: stile più l'eventuale fuori ruolo
                    sc = mp.scheda_di(g, DATI)
                    d["intesa"] = round(i["valore"] + (sc.valore_in(posto) - sc.livello if posto else 0), 1) + 0.0
        return {"numero": numero, "nome": self.nome(numero), "colori": self.club[numero]["colori"],
                "giocatori": giocatori, "tecnico": self.vista_tecnico(s.tecnico), "staff": self.staff_club(numero),
                "monte": round(mercato.monte(s), 2), "tetto": self._cifra_tetto(self.tetto),
                "ruoli": {r: s.conta(r) for r in sd.RUOLI}, "minimi": self.regole.minimi,
                "formazione": self.formazione(numero),
                "obiettivo": list(s.direttore.obiettivo) if s.direttore and numero == self.utente else None,
                "rivali": self.rivali_di(numero),   # LEG142
                "progetto": self._vista_progetto(s), "scelte": self._vista_scelte(s)}   # LEG159, LEG161

    # ------------------------------------------------------------ statistiche di sempre
    MIN_PRESENZE_VOTO = 40   # presenze minime per la classifica del voto medio di sempre
    PRIMI_SEMPRE = 50        # giocatori in ogni classifica di sempre

    def _numero_club(self, nome):
        return next((n for n, c in self.club.items() if c["nome"] == nome), None)

    def _classifiche_giocatori(self, righe, coppa, solo=None):
        """righe: [gid, stagione, squadra, presenze, minuti, gol, assist, voto]; coppa: [gid, stagione, squadra, gol].
        solo: numero di un club (contano solo le stagioni lì) oppure None."""
        tot = {}
        def voce(gid):
            return tot.setdefault(gid, {"pres": 0, "gol": 0, "ass": 0, "coppa": 0, "voti": 0.0, "pres_voto": 0,
                                        "stagioni": set(), "club": Counter()})
        for gid, stagione, squadra, pres, _, gol, ass, voto in righe:
            if solo is not None and squadra != solo:
                continue
            t = voce(gid)
            t["pres"] += pres
            t["gol"] += gol
            t["ass"] += ass
            t["stagioni"].add(stagione)
            t["club"][squadra] += pres
            if voto is not None and pres:
                t["voti"] += voto * pres
                t["pres_voto"] += pres
        for gid, stagione, squadra, gol in coppa:
            if solo is None or squadra == solo:
                voce(gid)["coppa"] += gol
        for t in tot.values():
            t["voto"] = round(t["voti"] / t["pres_voto"], 2) if t["pres_voto"] else None

        def riga(gid, t):
            g = self.per_id.get(gid)
            club = t["club"].most_common(1)[0][0] if t["club"] else None
            return {"id": gid, "nome": g.nome if g is not None else gid, "pos": g.posizione if g is not None else "",
                    "ritirato": bool(g is not None and g.ritirato), "club": self.nome(club) if club is not None else "",
                    "pres": t["pres"], "gol": t["gol"], "ass": t["ass"], "coppa": t["coppa"], "voto": t["voto"],
                    "stagioni": len(t["stagioni"])}
        n = self.PRIMI_SEMPRE
        criteri = {"gol": lambda t: (t["gol"], -t["pres"]), "presenze": lambda t: (t["pres"], t["gol"]),
                   "assist": lambda t: (t["ass"], -t["pres"]), "coppa": lambda t: (t["coppa"], t["gol"])}
        esito = {}
        for k, chiave in criteri.items():
            campo = {"gol": "gol", "presenze": "pres", "assist": "ass", "coppa": "coppa"}[k]
            migliori = sorted((x for x in tot.items() if x[1][campo] > 0), key=lambda x: chiave(x[1]), reverse=True)[:n]
            esito[k] = [riga(gid, t) for gid, t in migliori]
        votati = [x for x in tot.items() if x[1]["voto"] is not None and x[1]["pres_voto"] >= self.MIN_PRESENZE_VOTO]
        esito["voto"] = [riga(gid, t) for gid, t in sorted(votati, key=lambda x: (x[1]["voto"], x[1]["pres"]),
                                                             reverse=True)[:n]]
        return esito

    def sempre(self):
        """Statistiche di sempre della lega: albo d'oro, titoli, classifica di sempre, giocatori, record e la carriera
        dell'utente. Club e record contano le stagioni concluse; i giocatori anche le partite della stagione in corso."""
        storia = self.storia
        # albo d'oro e titoli
        albo, titoli = [], {}
        con_playoff = any(r.get("playoff") for r in storia)   # LEG129: il primo posto si conta a parte
        def titolo(n):
            return titoli.setdefault(n, {"n": n, "nome": self.nome(n), "colori": self.club[n]["colori"],
                                         "campionati": 0, "coppe": 0, "primi": 0, "secondi": 0, "terzi": 0})
        for r in storia:
            righe = r.get("classifica") or []
            for pos, x in enumerate(righe[:3]):   # piazzamenti in campionato
                titolo(x["n"])[("primi", "secondi", "terzi")[pos]] += 1
            campione = r.get("campione_n")        # con i playoff chi li vince, senza la prima in classifica
            if campione is None:
                campione = righe[0]["n"] if righe else self._numero_club(r["campione"])
            if campione is not None:
                titolo(campione)["campionati"] += 1
            n_coppa = r.get("coppa_n")
            if n_coppa is None and r.get("coppa"):
                n_coppa = self._numero_club(r["coppa"])
            if n_coppa is not None:
                titolo(n_coppa)["coppe"] += 1
            u = r["utente"]
            albo.append({"stagione": r["stagione"], "campione": r["campione"],
                         "campione_n": campione, "primo": righe[0]["nome"] if righe else None,
                         "playoff": bool(r.get("playoff")),
                         "finalista_playoff": (r.get("playoff") or {}).get("finalista"),
                         "punti": righe[0]["pt"] if righe else None, "secondo": righe[1]["nome"] if len(righe) > 1 else None,
                         "coppa": r.get("coppa"), "finalista": r.get("finalista"),
                         "capocannoniere": r["marcatori"][0] if r.get("marcatori") else None,
                         "giocatore_anno": (r.get("premi") or {}).get("giocatore"),
                         "tu": {"club": u["club"], "posizione": u["posizione"], "obiettivo": u["obiettivo"]}})
        titoli = sorted(titoli.values(), key=lambda t: (-t["campionati"], -t["coppe"], -t["primi"], -t["secondi"],
                                                        -t["terzi"]))
        # classifica di sempre
        tabella = {}
        for r in storia:
            for pos, x in enumerate(r.get("classifica") or [], 1):
                t = tabella.setdefault(x["n"], {"n": x["n"], "nome": self.nome(x["n"]), "colori": self.club[x["n"]]["colori"],
                                                "stagioni": 0, "g": 0, "v": 0, "x": 0, "p": 0, "gf": 0, "gs": 0, "pt": 0,
                                                "migliore": pos})
                t["stagioni"] += 1
                for k in ("g", "v", "x", "p", "gf", "gs", "pt"):
                    t[k] += x[k]
                t["migliore"] = min(t["migliore"], pos)
        tabella = sorted(tabella.values(), key=lambda t: (-t["pt"], t["gs"] - t["gf"], -t["gf"]))
        # giocatori: stagioni concluse più la stagione in corso
        righe = [[gid, *x] for gid, lista in self.carriere.items() for x in lista]
        c = self.campionato
        in_corso = c is not None and self.esito is None and c.numero_giornata > 0   # anche durante i playoff
        if in_corso:
            for gid, x in c.giocatori.items():
                if x["presenze"]:
                    voto = statistics.fmean(x["voti"]) if x["voti"] else None
                    righe.append([gid, self.stagione, x["squadra"], x["presenze"], x["minuti"], x["gol"], x["assist"], voto])
        coppa = [[gid, *x] for gid, lista in self.gol_coppa.items() for x in lista]
        if in_corso and c.coppa is not None:
            gol_coppa = Counter()
            for turno in c.coppa.turni:
                for m in turno["partite"]:
                    for gid, gol in m["marcatori"]:
                        gol_coppa[gid] += gol
            coppa += [[gid, self.stagione, c.squadra_del_giocatore.get(gid), gol] for gid, gol in gol_coppa.items()]
        giocatori = {"tutti": self._classifiche_giocatori(righe, coppa),
                     "mio": self._classifiche_giocatori(righe, coppa, solo=self.utente)}
        # record di una stagione (stagioni concluse)
        def stagione_giocatore(indice):
            migliori = sorted((x for x in righe if x[1] != self.stagione or not in_corso), key=lambda x: -x[indice])[:5]
            return [{"id": x[0], "nome": self.per_id[x[0]].nome if x[0] in self.per_id else x[0], "stagione": x[1],
                     "club": self.nome(x[2]) if x[2] is not None else "", "v": x[indice]} for x in migliori if x[indice] > 0]
        def stagione_club(chiave, inverso=False):
            tutte = [(r["stagione"], pos, x) for r in storia for pos, x in enumerate(r.get("classifica") or [], 1)]
            tutte.sort(key=lambda y: chiave(y[2]) if inverso else -chiave(y[2]))
            return [{"n": x["n"], "nome": self.nome(x["n"]), "stagione": s, "posizione": pos, "v": chiave(x)}
                    for s, pos, x in tutte[:3]]
        scarto = lambda x: abs(x["gol"][0] - x["gol"][1])
        def partita(x):
            return {"s": x["s"], "comp": x["comp"], "quando": x["quando"], "casa": x["casa"], "ospite": x["ospite"],
                    "nc": self.nome(x["casa"]), "no": self.nome(x["ospite"]), "gol": x["gol"], "dts": x["dts"],
                    "rigori": x["rigori"]}
        record = {
            "gol_stagione": stagione_giocatore(5), "assist_stagione": stagione_giocatore(6),
            "punti_max": stagione_club(lambda x: x["pt"]), "punti_min": stagione_club(lambda x: x["pt"], True),
            "attacco": stagione_club(lambda x: x["gf"]), "difesa": stagione_club(lambda x: x["gs"], True),
            "vittorie": stagione_club(lambda x: x["v"]),
            "scarto": [partita(x) for x in sorted(self.record_partite, key=lambda x: (-scarto(x), -sum(x["gol"])))[:5]],
            "gol_partita": [partita(x) for x in sorted(self.record_partite, key=lambda x: (-sum(x["gol"]), -scarto(x)))[:5]],
        }
        # la carriera dell'utente
        mie = [r["utente"] for r in storia]
        club_guidati = Counter(u["club"] for u in mie)
        tu = {"stagioni": len(mie),
              "campionati": sum(r["campione"] == r["utente"]["club"] for r in storia),
              "coppe": sum(r.get("coppa") == r["utente"]["club"] for r in storia),
              "migliore": min((u["posizione"] for u in mie), default=None),
              "peggiore": max((u["posizione"] for u in mie), default=None),
              "media": round(statistics.fmean(u["posizione"] for u in mie), 1) if mie else None,
              "obiettivi": sum(u["posizione"] <= u["obiettivo"][1] for u in mie),
              "sopra": sum(u["posizione"] < u["obiettivo"][0] for u in mie),
              "esoneri": sum(bool(u.get("esonerato")) for u in mie),
              "club": [{"nome": k, "stagioni": v} for k, v in club_guidati.items()]}
        return {"hall": self._vista_hall(), "mesi": self.premi_mese[::-1][:60],   # LEG147-LEG148
                "stagioni": len(storia), "in_corso": in_corso, "stagione": self.stagione, "albo": albo[::-1],
                "con_playoff": con_playoff,
                "titoli": titoli, "tabella": tabella, "giocatori": giocatori, "record": record, "tu": tu,
                "min_presenze_voto": self.MIN_PRESENZE_VOTO, "utente": self.utente}

    def _righe_classifica(self, fonte, ordine):
        righe = []
        for i in ordine:
            v, n, p = fonte["vinte"][i], fonte["pari"][i], fonte["perse"][i]
            gf = fonte["fatti"][i]
            righe.append({"n": i, "nome": self.nome(i), "colori": self.club[i]["colori"], "g": v + n + p, "v": v,
                          "x": n, "p": p, "gf": gf, "gs": gf - fonte["differenza"][i], "pt": fonte["punti"][i]})
        return righe

    def _marcatori(self, giocatori, n):
        migliori = sorted(((p["gol"], p["assist"], gid) for gid, p in giocatori.items() if p["gol"]), reverse=True)[:n]
        return [{"id": gid, "nome": self.per_id[gid].nome, "club": self.nome(giocatori[gid]["squadra"]), "gol": gol,
                 "ass": ass} for gol, ass, gid in migliori]

    def classifica(self):
        c = self.campionato
        if c is None:
            ultima = self.storia[-1] if self.storia else None
            return {"righe": ultima["classifica"] if ultima else [], "giornata": 0, "giornate": 0,
                    "marcatori": ultima["marcatori"] if ultima else [], "finale": bool(ultima), "ultima": [],
                    "andamento": ultima["utente"].get("andamento") if ultima else None,
                    "obiettivo": ultima["utente"]["obiettivo"] if ultima else None,
                    "squadre": len(ultima["classifica"]) if ultima else len(self.squadre)}
        fonte = {"vinte": c.vinte, "pari": c.pari, "perse": c.perse, "fatti": c.fatti, "differenza": c.diff,
                 "punti": c.punti}
        ordine = self.esito["classifica"] if self.esito else (c.classifica_finale or c.classifica_parziale())
        ultima = []
        for m in c.ultima:
            marcatori = [[self.per_id[gid].nome if gid in self.per_id else gid, n,
                          c.squadra_del_giocatore.get(gid) == m["casa"]] for gid, n in m["marcatori"]]
            sc, so = m["stat"]
            ultima.append({"casa": m["casa"], "ospite": m["ospite"], "nc": self.nome(m["casa"]),
                           "no": self.nome(m["ospite"]), "gol": list(m["gol"]), "marcatori": marcatori,
                           "possesso": round(100 * sc.get("possesso", 0.5)), "tiri": [sc["tiri"], so["tiri"]],
                           "in_porta": [sc["in_porta"], so["in_porta"]], "chiave": m.get("chiave")})
        return {"righe": self._righe_classifica(fonte, ordine), "giornata": c.numero_giornata,
                "giornate": len(c.giornate), "marcatori": self._marcatori(c.giocatori, 15),
                "finale": self.esito is not None, "ultima": ultima,
                "andamento": self._andamento(len(c.giornate)),   # tutta la stagione: le giornate da giocare restano vuote
                "obiettivo": list(self.u.direttore.obiettivo),
                "squadre": len(self.squadre)}

    def _coppa_utente(self, esito):
        """Fin dove è arrivato l'utente in coppa: 'vinta', 'finale', 'semifinali'... oppure None senza coppa."""
        c = esito.get("coppa")
        if not c:
            return None
        if c["vincitore"] == self.utente:
            return "vinta"
        ultimo = None
        for t in c["turni"]:
            if any(self.utente in (p["casa"], p["ospite"]) for p in t["partite"]):
                ultimo = t["nome"]
        return ultimo.lower() if ultimo else None

    def coppa(self):
        """Tabellone della coppa della stagione (LEG59): turni giocati, prossimo turno e cammino dell'utente."""
        c = self.campionato
        if c is None or c.coppa is None:
            ultima = self.storia[-1] if self.storia else None
            return {"attiva": False, "ultima": ultima.get("coppa") if ultima else None}
        k, nome = c.coppa, self.nome
        turni = []
        for t in k.turni:
            partite = []
            for p in t["partite"]:
                marcatori = [[self.per_id[gid].nome if gid in self.per_id else gid, n,
                              c.squadra_del_giocatore.get(gid) == p["casa"]] for gid, n in p["marcatori"]]
                partite.append({"casa": p["casa"], "ospite": p["ospite"], "nc": nome(p["casa"]), "no": nome(p["ospite"]),
                                "gol": list(p["gol"]), "rigori": list(p["rigori"]) if p["rigori"] else None,
                                "dts": bool(p.get("dts")), "passa": p["passa"], "marcatori": marcatori,
                                "chiave": p.get("chiave") if p.get("chiave") in c.dettagli
                                or p.get("chiave") in c.dettagli_settimana else None})
            turni.append({"nome": t["nome"], "giornata": t["giornata"], "partite": partite})
        prossimo = None
        if not k.finita:
            dentro = k.partecipanti()
            prossimo = {"nome": k.nomi[len(k.turni)], "dopo": k.dopo[len(k.turni)], "squadre": len(dentro),
                        "utente": self.utente in dentro}
        return {"attiva": True, "turni": turni, "prossimo": prossimo,
                "vincitore": nome(k.vincitore) if k.vincitore is not None else None,
                "eliminato": k.eliminata(self.utente), "giornate": k.dopo, "nomi": list(k.nomi)}

    def calendario(self):
        """Le partite dell'utente: avversario, casa o trasferta e risultato se giocata."""
        c = self.campionato
        if c is None:
            return []
        esito = []
        sempre, date = rivali.di_sempre(self.seme, range(len(self.squadre))), self._date()["giornate"]
        for k, giornata in enumerate(c.giornate):
            for a, b in giornata:
                if self.utente in (a, b):
                    avv = b if a == self.utente else a
                    esito.append({"g": k + 1, "casa": a == self.utente, "avv": self.nome(avv), "avv_n": avv,
                                  "colori": self.club[avv]["colori"], "derby": rivali.livello(rivali.punti(
                                      sempre, self.caldo, self.utente, avv)), "data": date[k],
                                  "giocata": k < c.numero_giornata})
        for partita in esito:
            if partita["g"] in self.risultati:
                partita["ris"] = self.risultati[partita["g"]]
                x, y = (int(n) for n in partita["ris"].split("–"))
                partita["esito"] = "N" if x == y else "V" if (x > y) == partita["casa"] else "P"
        for k, giornata in enumerate(c.giornate[:c.numero_giornata]):
            for a, b in giornata:
                if self.utente in (a, b) and f"c{k + 1}-{a}-{b}" in c.dettagli:
                    next(p for p in esito if p["g"] == k + 1)["chiave"] = f"c{k + 1}-{a}-{b}"
        return esito

    TIPI_GOL = {"area": "in area", "fuori": "da fuori", "volo": "al volo", "testa": "di testa",
                "ravvicinato": "da vicino", "ribattuta": "su ribattuta", "testa_piazzato": "di testa su piazzato",
                "punizione": "su punizione", "rigore": "su rigore"}

    def _evento(self, testo):
        """Evento della cronaca in forma leggibile: (tipo, testo)."""
        m = re.match(r"GOL di (.+?) \((\w+)(?:, assist (.+))?\) (\d+-\d+)$", testo)
        if m:
            nome, tipo, assist, ris = m.groups()
            return "gol", f"{nome} {self.TIPI_GOL.get(tipo, tipo)}" + (f", assist {assist}" if assist else "") + f" ({ris})"
        for prefisso, tipo in (("giallo a ", "giallo"), ("espulso ", "rosso"), ("infortunio a ", "infortunio"),
                               ("entra ", "cambio")):
            if testo.startswith(prefisso):
                resto = testo[len(prefisso):]
                if tipo == "cambio":
                    dentro, _, fuori = resto.partition(" per ")
                    return tipo, f"{dentro} per {fuori}"
                if tipo == "infortunio":
                    return tipo, resto.replace(" (contrasto)", ", in un contrasto")
                return tipo, resto
        return "altro", testo

    def partita(self, chiave):
        """Scheda di una partita giocata (dell'utente, o di qualunque squadra nell'ultima settimana):
        risultato, statistiche, minuti e voti di ogni giocatore, cronaca."""
        c = self.campionato
        d = c.dettagli.get(chiave) or c.dettagli_settimana.get(chiave) if c is not None else None
        if d is None:
            raise ValueError("Dettaglio della partita non disponibile")
        if chiave.startswith("k"):
            turno = int(chiave[1:].split("-")[0])
            titolo = "Coppa · " + c.coppa.nomi[turno - 1]
        elif chiave.startswith("p") and c.playoff is not None:   # LEG129: p{turno}{a|r|f}-casa-ospite
            testa = chiave[1:].split("-")[0]
            nome = c.playoff.nomi[int(testa[:-1]) - 1]
            titolo = "Playoff · " + self._nome_gara(nome, 0 if testa[-1] == "a" else 1).lower()
        else:
            titolo = f"Giornata {chiave[1:].split('-')[0]}"
        squadre = [{"n": i, "nome": self.nome(i), "colori": self.club[i]["colori"], "giocatori": []}
                   for i in (d["casa"], d["ospite"])]
        for gid, lato, posto, minuti, voto, gol, assist, gialli, rosso, infortunio, entrato in d["giocatori"]:
            g = self.per_id.get(gid)
            squadre[lato]["giocatori"].append({
                "id": gid, "nome": g.nome if g else str(gid), "posto": posto, "min": minuti, "voto": voto,
                "gol": gol, "ass": assist, "gialli": gialli, "rosso": bool(rosso), "inf": bool(infortunio),
                "entrato": entrato, "titolare": entrato == 0})
        ordine = {p: k for k, p in enumerate(("POR", "TER", "DC", "MED", "CC", "ALA", "TRQ", "ATT"))}
        for s in squadre:
            s["giocatori"].sort(key=lambda x: (not x["titolare"], x["entrato"] if not x["titolare"] else 0,
                                               ordine.get(x["posto"], 9)))
        stat = [{k: (round(v, 2) if k == "xg" else round(100 * v) if k == "possesso" else v) for k, v in s.items()}
                for s in d["stat"]]
        eventi = [{"min": m, "lato": lato, "tipo": tipo, "testo": testo}
                  for m, lato, (tipo, testo) in ((m, lato, self._evento(x)) for m, lato, x in d["eventi"])]
        return {"chiave": chiave, "titolo": titolo, "squadre": squadre, "gol": list(d["gol"]),
                "rigori": list(d["rigori"]) if d["rigori"] else None, "dts": bool(d.get("dts")),
                "stat": stat, "eventi": eventi, "approcci": list(d["approcci"]) if d.get("approcci") else None,
                "priorita": list(d["priorita"]) if d.get("priorita") else None,
                "utente": self.utente}

    def elenco(self, filtro=None):
        """Candidati del draft o svincolati, ordinati per stima del club dell'utente.
        filtro: {pos, ruolo, testo, ordine ('stima', 'potenziale', 'eta', 'pubblico')}."""
        filtro = filtro or {}
        if self.fase in ("draft_iniziale", "draft") and self.candidati is not None:
            fonte = self.candidati.rimasti()
        elif self.fase in ("svincolati", "completamento", "stagione", "meta_stagione"):
            fonte = self.liberi
        else:
            return {"giocatori": [], "totale": 0}
        pos, ruolo, testo = filtro.get("pos"), filtro.get("ruolo"), (filtro.get("testo") or "").lower().strip()
        scelti = [g for g in fonte if (not pos or g.posizione == pos or pos in g.secondarie)
                  and (not ruolo or g.ruolo == ruolo) and (not testo or testo in g.nome.lower())]
        ordine = filtro.get("ordine", "stima")
        if ordine == "eta":
            scelti.sort(key=lambda g: (g.eta, -self.stima(g)[0]))
        elif ordine == "pubblico":
            scelti.sort(key=cn.chiave_pubblica)
        elif ordine == "potenziale":   # LEG179
            scelti.sort(key=self._per_potenziale)
        else:
            scelti.sort(key=lambda g: -self.stima(g)[0])
        soglie = self.soglie_titolari() if fonte is self.liberi else {}
        righe = []
        for g in scelti[:ELENCO]:
            d = self.breve(g)
            if self.fase == "svincolati":
                d["richiesta"] = round(self.stipendio_indicativo(g), 2)
                d["durata"] = mercato.durata(g)
                d["offerta"] = self.offerte.get(g.id)
                d["offerta_anni"] = self.offerte_anni.get(g.id)
                d["interesse"] = self._mercato().interesse.get(g.id, 0)
            elif self.fase in ("stagione", "meta_stagione"):   # LEG169
                d["richiesta"] = round(self.stipendio_indicativo(g), 2)
            if soglie:
                d["titolare"] = d["stima"] > soglie.get(g.ruolo, -1)
            d["ex"] = g.ex_squadra == self.utente
            if g.id in self.u.tagliati:
                d["tagliato"] = True   # LEG167
            righe.append(d)
        return {"giocatori": righe, "totale": len(scelti)}

    def stato(self):
        u, fase = self.u, self.fase
        d = {"fase": fase, "stagione": self.stagione, "utente": self.utente, "club": self.club[self.utente],
             "origine": "inventati" if self.inventati else "storici",
             "fiducia": round(u.direttore.fiducia), "obiettivo": list(u.direttore.obiettivo),
             "tetto": self._cifra_tetto(self.tetto), "tipo_tetto": self.tipo_tetto, "tetto_fisso": self.tetto_fisso,
             "monte": round(mercato.monte(u), 2), "incarichi": self.incarichi,
             "tecnico": self.vista_tecnico(u.tecnico), "rosa": len(u.rosa), "livello": self.livello,
             "staff": self.staff_club(self.utente), "rapporto": self.vista_rapporto(), "cassa": self.vista_cassa(),
             "allenamento": self.allenamento_vista() if fase not in self.FASI_SENZA_ALLENAMENTO else None,
             "squadre": len(self.squadre), "notizie": self.notizie[-40:][::-1],
             "da_seguire": list(self.da_seguire), "diretta": list(self.diretta),   # LEG135, LEG134
             "trofei": list(self.trofei),   # LEG165
             "club_tutti": [{"n": s.numero, **self.club[s.numero]} for s in self.squadre],
             "finestra": getattr(self, "finestra_scambi", None) is not None and fase in self.FASI_SCAMBI,
             "prossima_classe": len(self.prossima_classe) if self.prossima_classe else 0,
             "regole_lega": {"playoff": self.regole.playoff, "lotteria": self.regole.ordine == "lotteria"}}
        if fase not in ("tecnico_iniziale", "staff_iniziale", "draft_iniziale", "esonerato", "fine_carriera"):
            d["spogliatoio"], d["richieste"] = self.vista_spogliatoio(), self.vista_richieste()   # LEG137-LEG141
        if fase in self.FASI_RESOCONTO and fase != "esonerato":
            d["pareri"] = self._chiave_pareri()   # LEG150-LEG153
        if fase in ("draft", "scambi", "svincolati", "completamento"):   # LEG176
            d["scelti_draft"] = [self.breve(self.per_id[i]) for i in self.scelti_draft if self.per_id[i].squadra == self.utente]
        d["premi_mese"] = self.premi_mese[-1] if self.premi_mese and self.premi_mese[-1]["s"] == self.stagione else None
        c = self.campionato
        if c is not None:
            d["giornata"], d["giornate"] = c.numero_giornata, len(c.giornate)
            ordine = self.esito["classifica"] if self.esito else (c.classifica_finale or c.classifica_parziale())
            d["posizione"] = 1 + ordine.index(self.utente) if c.numero_giornata else None
        if fase == "tecnico_iniziale":
            d["posizione_draft"] = u.posizione_iniziale
            d["tecnici"] = self.tecnici_liberi()
        elif fase == "staff_iniziale":
            d["staff_liberi"] = self.staff_liberi()
        elif fase in ("draft_iniziale", "draft"):
            dr_ = self.draft
            n = len(self.squadre)
            d["draft"] = {"tipo": dr_["tipo"], "scelta": dr_["indice"] + 1, "totale": len(dr_["turni"]),
                          "giro": dr_["indice"] // n + 1, "ammessi": self.ruoli_ammessi(),
                          "posti": self._posti(u), "ruoli": {r: u.conta(r) for r in sd.RUOLI},
                          "obiettivo": self.regole.obiettivo, "minimi": self.regole.minimi,
                          "ultime": [[k, self.nome(s), self.per_id[g].nome if g else None,
                                      self.per_id[g].posizione if g else None] for k, s, g in dr_["scelte"][-12:]][::-1],
                          "prossime": [self.nome(x) for x in dr_["turni"][dr_["indice"]:dr_["indice"] + 6]],
                          "copertura": dict(u.copertura()), "avviato": dr_.get("avviato", True),
                          "lotteria": self.lotteria if dr_["tipo"] == "annuale" else None,
                          "tocca": self._tocca_utente(),
                          "turno_di": self.nome(dr_["turni"][dr_["indice"]]) if dr_["indice"] < len(dr_["turni"]) else None,
                          "mie": [k + 1 for k in range(dr_["indice"], len(dr_["turni"]))
                                  if dr_["turni"][k] == self.utente][:6]}
            if self._provini_aperti():
                d["draft"]["provini"] = [len(self._provini()["fatti"]), cn.INVITI]   # LEG177
            if self.finestra_scambi is not None:   # LEG171
                d["scambi"] = self._vista_scambi()
        elif fase == "pre_stagione":
            d["moduli"] = list(mp.MODULI_MOTORE)
            d["dimensioni"] = [[k, *v] for k, v in DIMENSIONI.items()]
            a = self.per_motore[self.utente]["allenatore"]
            d["tolleranza"] = round(mp.tolleranza(a))
            d["giovani_rosa"] = sum(1 for g in u.rosa if g.eta <= mp.ETA_GIOVANI)
        elif fase in ("stagione", "meta_stagione"):
            d["mandato"] = self.descrivi_mandato()
            if fase == "meta_stagione":
                d["tecnici"] = self.tecnici_liberi()
            if self.finestra_scambi is not None:
                d["scambi"] = self._vista_scambi()
            d["svincolati"] = {"aperto": self._svincolati_aperti(), "quanti": len(self.liberi),   # LEG169
                               "chiude": sum(mercato.aperto(k, len(c.giornate)) for k in range(c.numero_giornata, len(c.giornate)))}
            prossima = next((p for p in self.calendario() if not p["giocata"]), None)
            if prossima:   # LEG143
                n = prossima["avv_n"]
                prossima["ex"] = [[g.id, g.nome, come] for g, come in self._ex_di(self.utente, n)]
                prossima["ex_loro"] = [[g.id, g.nome, come] for g, come in self._ex_di(n, self.utente)]
            d["prossima"] = prossima
            d["tattica"] = self.vista_tattica()
            if self.campionato.coppa is not None and not self.campionato.coppa.finita                     and self.utente in self.campionato.coppa.partecipanti():
                d["coppa_viva"] = True
        elif fase == "playoff":   # LEG129
            d["playoff"] = self.vista_playoff()
            d["tattica"] = self.vista_tattica()
        elif fase in ("fine_stagione", "esonerato", "fine_carriera"):
            d["riepilogo"] = self.riepilogo
            if fase == "esonerato":
                d["offerte_club"] = [{"n": n, "nome": self.nome(n), "colori": self.club[n]["colori"],
                                      "posizione": 1 + [s.numero for s in self.ultima_classifica].index(n),
                                      "forza": round(self.squadre[n].forza(), 1)} for n in self.club_offerti]
        elif fase == "tecnico":
            d["tecnici"] = self.tecnici_liberi()
            d["staff_liberi"] = self.staff_liberi()
        elif fase == "rinnovi":
            d["scadenze"] = []
            for id_ in self.in_scadenza:
                g = self.per_id[id_]
                d["scadenze"].append({**self.breve(g), "scelte": self.scelte_rinnovo(g),
                                      "decisione": self.decisioni.get(id_, "libera"), "motivo": self._no_di_rinnovo(g)})
            d["monte_rinnovi"] = round(self._monte_rinnovi(), 2)
        elif fase == "scambi":
            d["scambi"] = self._vista_scambi()
        elif fase == "svincolati":
            d["mercato"] = self._vista_mercato()
            interesse = self._mercato().interesse
            d["offerte"] = [{"id": k, "nome": self.per_id[k].nome, "pos": self.per_id[k].posizione, "stipendio": v,
                             "anni": self.offerte_anni.get(k) or mercato.durata(self.per_id[k]),
                             "interesse": interesse.get(k, 0),
                             "risposta": self._risposta_svincolato(self.per_id[k])} for k, v in self.offerte.items()]
            d["esito_mercato"] = self.esito_mercato
            d["spazio"] = self._cifra_tetto(self.spazio())
        elif fase == "completamento":
            ruoli, totale = self.mancanti()
            d["mancanti"], d["mancanti_totale"] = ruoli, totale
            d["esito_mercato"] = self.esito_mercato
        return d


# ---------------------------------------------------------------- punto d'ingresso della PWA

def salva():
    return zlib.compress(pickle.dumps({"versione": VERSIONE_SALVATAGGIO, "lega": LEGA}, protocol=5), 6)


class NonLeggibile(ValueError):
    """Il file non è una carriera di questo gioco."""


class _Lettore(pickle.Unpickler):
    """Legge un salvataggio senza eseguire codice. Un pickle qualsiasi può chiamare qualunque funzione di Python, e un file
    .atl può arrivare da chiunque: qui si accettano solo le classi del gioco e quelle innocue di DI_PYTHON. Un pickle può
    anche riscrivere gli attributi di una classe che nomina: alla fine si rimettono com'erano e il file si rifiuta."""
    DI_PYTHON = {(c.__module__, c.__name__): c
                 for c in (random.Random, Counter, OrderedDict, defaultdict, deque, range, list, dict, set, int, float)}

    def __init__(self, byte):
        super().__init__(io.BytesIO(byte))
        self.com_erano = {}   # classe -> i suoi attributi prima di leggere

    def find_class(self, modulo, nome):
        classe = self.DI_PYTHON.get((modulo, nome))
        if classe is None:
            m = sys.modules.get(modulo)
            if os.path.dirname(getattr(m, "__file__", None) or "") == os.path.dirname(__file__):
                classe = vars(m).get(nome)
            if not isinstance(classe, type) or classe.__module__ != modulo:
                raise NonLeggibile("Salvataggio non leggibile")
        self.com_erano.setdefault(classe, dict(vars(classe)))
        return classe

    def leggi(self):
        try:
            return self.load()
        finally:
            if any([self._rimetti(classe, prima) for classe, prima in self.com_erano.items()]):
                raise NonLeggibile("Salvataggio non leggibile")

    @staticmethod
    def _rimetti(classe, prima):
        adesso = dict(vars(classe))
        cambiati = [k for k in {**prima, **adesso} if k not in prima or k not in adesso or prima[k] is not adesso[k]]
        for k in cambiati:
            if k in prima:
                setattr(classe, k, prima[k])
            else:
                delattr(classe, k)
        return bool(cambiati)


def _leggi_salvataggio(dati):
    z = zlib.decompressobj()
    byte = z.decompress(dati, MASSIMO_SALVATAGGIO)
    if not z.eof:   # troncato, o molto più grande di una carriera vera
        raise NonLeggibile("Salvataggio non leggibile")
    contenuto = _Lettore(byte).leggi()
    if not isinstance(contenuto, dict) or not isinstance(contenuto.get("lega"), Lega):
        raise NonLeggibile("Salvataggio non leggibile")
    if contenuto.get("versione") != VERSIONE_SALVATAGGIO:
        raise NonLeggibile("Salvataggio di una versione diversa del gioco")
    return contenuto["lega"]


def _impostazioni():
    """Quello che leggere o creare un'altra carriera cambia fuori da LEGA, oltre ai dati e alla cassa."""
    return mercato.RIFERIMENTO["valore"], scambi.AL_ESEGUI


def _rimetti_aperta(impostazioni):
    """Dopo un errore: di nuovo i dati e le impostazioni della carriera aperta."""
    if STORICI is not None:
        _usa(_dati_di(getattr(LEGA, "inventati", None)))
    mercato.RIFERIMENTO["valore"], scambi.AL_ESEGUI = impostazioni
    if LEGA is not None:
        cassa_.imposta_scala(LEGA.regole.margine_tetto)


def apri(dati):
    """Apre un salvataggio e restituisce lo stato in JSON, come api(). Se il file non va bene resta aperta la carriera di
    prima: LEGA cambia solo quando quella letta ha dato il suo stato."""
    global LEGA
    prima = _impostazioni()
    try:
        lega = _leggi_salvataggio(bytes(dati))
        risposta = _risposta(lega.stato(), False)
    except Exception as errore:   # un file rovinato può dare qualunque errore
        _rimetti_aperta(prima)
        testo = str(errore) if isinstance(errore, NonLeggibile) else "Salvataggio non leggibile"
        return json.dumps({"ok": False, "errore": testo}, ensure_ascii=False)
    LEGA = lega
    return risposta


COMANDI_DI_LETTURA = {"stato", "rosa", "scheda", "tecnici", "classifica", "calendario", "elenco", "storia",
                      "notizie", "tecnico", "coppa", "playoff", "partita", "tabellone_draft", "prossima_classe", "mercato_cerca",
                      "movimenti", "contratti", "sempre", "seguiti", "traguardi", "trova", "calendario_mese",
                      "cerca_offerte", "chiedi_prezzo", "trattativa", "resoconto", "consigli", "graduatorie", "piano",
                      "stipendi", "calci", "provini", "previsto"}


def api(comando, argomenti="{}", avanzamento=None):
    """Esegue un comando e restituisce JSON: {ok, dati} oppure {ok: false, errore}.
    I comandi che cambiano la partita restituiscono lo stato aggiornato e 'salva': true."""
    global LEGA
    a = json.loads(argomenti) if isinstance(argomenti, str) else dict(argomenti or {})
    try:
        if comando == "nuova":
            prima = _impostazioni()
            try:
                nuova = Lega(nome_club=a.get("nome", ""), colori=a.get("colori"), squadre=int(a.get("squadre", 24)),
                             livello=a.get("livello", "Normale"), posizione=a.get("posizione"),
                             seme=a.get("seme"), esonero=a.get("esonero", True), tetto=a.get("tetto", "Normale"),
                             tetto_valore=a.get("tetto_valore"), giocatori=a.get("giocatori", "storici"),
                             avanzamento=avanzamento, playoff=a.get("playoff", 0), lotteria=a.get("lotteria"),
                             nomi=a.get("nomi"))
            except Exception:
                _rimetti_aperta(prima)
                raise
            LEGA = nuova
            return _risposta(LEGA.stato(), True)
        if LEGA is None:
            raise ValueError("Nessuna partita in corso")
        L = LEGA
        letture = {
            "stato": lambda: L.stato(),
            "rosa": lambda: L.rosa(a.get("club")),
            "scheda": lambda: L.scheda(a["id"]),
            "tecnici": lambda: L.tecnici_liberi(),
            "staff_liberi": lambda: L.staff_liberi(),
            "tecnico": lambda: L.vista_tecnico(next(t for t in L.tecnici if t.id == a["id"])),
            "classifica": lambda: L.classifica(),
            "calendario": lambda: L.calendario(),
            "coppa": lambda: L.coppa(),
            "playoff": lambda: L.vista_playoff(),
            "partita": lambda: L.partita(a["chiave"]),
            "elenco": lambda: L.elenco(a),
            "anteprima_scambio": lambda: L.anteprima_scambio(a["club"], a.get("dai", []), a.get("ricevi", [])),
            "storia": lambda: L.storia,
            "sempre": lambda: L.sempre(),
            "notizie": lambda: L.notizie[::-1],
            "tabellone_draft": lambda: L.tabellone_draft(a.get("indice")),
            "prossima_classe": lambda: L.vista_prossima_classe(),
            "mercato_cerca": lambda: L.mercato_cerca(a),
            "movimenti": lambda: L.vista_movimenti(a.get("club"), a.get("stagione"), a.get("tipo")),
            "contratti": lambda: L.vista_contratti(),
            "seguiti": lambda: L.vista_seguiti(),
            "traguardi": lambda: L.vista_traguardi(),
            "trova": lambda: L.trova(a.get("testo"), a.get("escludi")),
            "calendario_mese": lambda: L.calendario_mese(),
            "resoconto": lambda: L.vista_resoconto(),
            "consigli": lambda: L.vista_consigli(a.get("nomi", True)),
            "graduatorie": lambda: L.vista_graduatorie(),
            "cerca_offerte": lambda: L.cerca_offerte(a["dai"]),
            "chiedi_prezzo": lambda: L.chiedi_prezzo(a["id"]),
            "trattativa": lambda: L.trattativa(a["id"]),
            "piano": lambda: L.vista_piano(a.get("club")),
            "stipendi": lambda: L.vista_stipendi(a.get("club")),
            "calci": lambda: L.vista_calci(),
            "provini": lambda: L.vista_provini(),
            "previsto": lambda: L.vista_previsto(),
        }
        if comando in letture:
            return _risposta(letture[comando](), False)
        L.trofei = []   # LEG165: quelli del comando di prima sono già stati festeggiati
        azioni = {
            "scegli_tecnico": lambda: L.scegli_tecnico(a["id"], a.get("anni")),
            "rinnova_contratto": lambda: L.rinnova_contratto(a["chi"], a.get("anni")),
            "tieni_tecnico": lambda: L.tieni_tecnico(),
            "scegli_staff": lambda: L.scegli_staff(a["id"], a.get("anni")),
            "conferma_staff": lambda: L.conferma_staff(),
            "scegli_giocatore": lambda: L.scegli_giocatore(a["id"]),
            "scelta_automatica": lambda: L.scelta_automatica(),
            "completa_draft": lambda: L.completa_draft(),
            "osserva": lambda: L.osserva(a["id"]),
            "mandato": lambda: L.dai_mandato(a.get("modulo"), a.get("dimensione"), int(a.get("verso", 1)),
                                             bool(a.get("giovani"))),
            "continua_meta": lambda: L.risolvi_meta(),
            "continua": lambda: L.continua(),
            "nuovo_club": lambda: L.nuovo_club(a.get("club")),
            "rinnova": lambda: L.rinnova(a["id"], a["tipo"]),
            "conferma_rinnovi": lambda: L.conferma_rinnovi(),
            "taglia": lambda: L.taglia(a["id"]),
            "rinuncia": lambda: L.rinuncia(a["id"]),
            "provino": lambda: L.provino(a["id"]),
            "provini_staff": lambda: L.provini_staff(),
            "scegli_calcia": lambda: L.scegli_calcia(a["quale"], a.get("id")),
            "scegli_finale": lambda: L.scegli_finale(a["quando"], a.get("cosa")),
            "offri": lambda: L.offri(a["id"], a["stipendio"], a.get("anni")),
            "ritira_offerta": lambda: L.ritira_offerta(a["id"]),
            "chiudi_mercato": lambda: L.chiudi_mercato(),
            "giornata_mercato": lambda: L.giornata_mercato(),
            "dai_fascia": lambda: L.dai_fascia(a["id"]),
            "chiudi_scambi": lambda: L.chiudi_scambi(),
            "accetta_controproposta": lambda: L.accetta_controproposta(a["club"]),
            "rifiuta_controproposta": lambda: L.rifiuta_controproposta(a["club"]),
            "accetta_proposta": lambda: L.accetta_proposta(a["indice"]),
            "rifiuta_proposta": lambda: L.rifiuta_proposta(a["indice"]),
            "firma_minimo": lambda: L.firma_minimo(a["id"]),
            "completa_minimi": lambda: L.completa_minimi(),
            "inizia_stagione": lambda: L.inizia_stagione(),
            "assegna_piano": lambda: L.assegna_piano(a["id"], a["tipo"], a.get("pos")),
            "togli_piano": lambda: L.togli_piano(a["id"]),
            "scegli_intensita": lambda: L.scegli_intensita(a["intensita"]),
            "piani_automatici": lambda: L.piani_automatici(),
            "priorita": lambda: L.imposta_priorita(a["priorita"], bool(a.get("coppa"))),
            "avvia_draft": lambda: L.avvia_draft(),
            "avanza_draft": lambda: L.avanza_draft(a.get("modo", "una")),
            "rinnova_anticipato": lambda: L.rinnova_anticipato(a["id"]),
            "discorso": lambda: L.discorso(a["tono"]),
            "segui_giocatore": lambda: L.segui_giocatore(a["id"]),
            "accetta_offerta": lambda: L.accetta_offerta(a["club"], a.get("dai", []), a.get("ricevi", [])),
            "prometti": lambda: L.prometti(a["id"], a["tipo"]),
            "chiedi_minuti": lambda: L.chiedi_minuti(a["id"]),
            "indica": lambda: L.indica(a["id"], a.get("cosa")),
            "piano_avversario": lambda: L.piano_avversario(a["club"], a.get("approccio"), bool(a.get("marca"))),
            "rispondi_richiesta": lambda: L.rispondi_richiesta(a["n"], a["risposta"]),
        }
        if comando == "proponi_scambio":
            accetta, motivo, contro = L.proponi_scambio(a["club"], a.get("dai", []), a.get("ricevi", []))
            return _risposta({**L.stato(), "risposta_scambio": {"accettato": accetta, "motivo": motivo,
                                                                "controproposta": contro}}, True)
        if comando == "gioca":   # LEG156
            fermata = L.gioca(a.get("fino", "giornata"), avanzamento, bool(a.get("richieste")))
            L._aggiorna_maglie()   # LEG149
            return _risposta({**L.stato(), **({"fermata": fermata} if fermata else {})}, True)
        if comando == "tratta":   # LEG145
            accettato, testo = L.tratta(a["id"], a["anni"], a["stipendio"])
            return _risposta({**L.stato(), "risposta_contratto": {"accettato": accettato, "testo": testo}}, True)
        if comando not in azioni:
            raise ValueError(f"Comando sconosciuto: {comando}")
        azioni[comando]()
        L._aggiorna_maglie()   # LEG149
        return _risposta(L.stato(), True)
    except (ValueError, KeyError) as errore:
        return json.dumps({"ok": False, "errore": str(errore).strip("'")}, ensure_ascii=False)


def _risposta(dati, salva_dopo):
    return json.dumps({"ok": True, "dati": dati, "salva": salva_dopo}, ensure_ascii=False)
