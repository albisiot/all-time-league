"""Simulatore di carriere: draft, stagioni giocate dal motore partita, crescita, ritiri e tecnici.

Verifica tre cose prima di costruire il gioco:
1. nessuna posizione nel draft iniziale è troppo avvantaggiata;
2. le rose restano sempre regolari (almeno 18 giocatori, minimi per ruolo, nessun doppione);
3. il bacino non si esaurisce in 10 stagioni.

I giocatori vengono da Calciatori_valori.xlsx:
- valore al picco = Complessivo nella sua posizione (aree × pesi del foglio Modelli),
  con una piccola variazione diversa in ogni carriera;
- ruolo per le regole della rosa = macro-ruolo della posizione (DC/TER difensori,
  MED/CC/TRQ centrocampisti, ALA/ATT attaccanti), non il ruolo del database;
- forza della squadra = miglior undici tra alcuni moduli; ogni giocatore vale in
  ogni posizione quanto dicono le sue aree, meno 2 se è una posizione secondaria
  e meno 6 se non è sua.

Tutto ciò che non esiste ancora è sostituito da modelli segnaposto dichiarati:
- età: vicino al picco nel draft iniziale (19-33 anni, più spesso 27), giovani nelle classi annuali (17-22);
  crescita fino al picco e declino dai 30 anni, più veloci o più lenti secondo il
  minutaggio (titolare, riserva, svincolato) e il rendimento della stagione (voto medio
  del motore partita, rispetto ai pari ruolo e al netto della forza della squadra); ritiro tra 33 e 39 anni (portieri 35-41),
  nessun rientro dopo il ritiro;
- partite: motore_partita.py, possesso per possesso, con formazione, compiti e stile del
  tecnico. Con --senza-motore: gol con distribuzione di Poisson e rendimento casuale (rapido);
- club: tutti gestiti dal computer; valutano i giocatori secondo quanto li conoscono (DEC08, LEG38-LEG42,
  conoscenza.py): notorietà, rosa, partite, osservatori. Con --senza-conoscenza: errore fisso uguale per tutti;
- direttori sportivi del computer (DEC14, LEG44-LEG50, direttore.py): orizzonte, competenza e pazienza; obiettivo
  e fiducia della proprietà, esoneri di direttori e tecnici (anche a metà stagione), tagli. --livello-ia sceglie
  la competenza media (Facile, Normale, Difficile, Esperto); --senza-direttori torna alla regola fissa di LEG22;
  con il motore danno il mandato al tecnico (LEG32: modulo, dimensione di gioco, minuti ai giovani; --senza-mandato);
- salute e carichi (DEC09, LEG51-LEG58), con il motore: condizione tra le partite, infortuni con gravità e
  rientro, rotazione; le giornate perse contano come minuti non giocati, i gravissimi lasciano un segno
  permanente. Lo stato prosegue tra le stagioni (pausa estiva). --senza-salute lo spegne;
- competizioni (DEC12, LEG59-LEG66), con il motore: coppa della lega a eliminazione diretta in settimana (supplementari
  e rigori in parità, LEG83; piccolo premio di fiducia), squalifiche che passano alla stagione dopo. --senza-coppa la spegne;
- mercato e contratti (DEC11, LEG24-LEG30, mercato.py): tetto ingaggi uguale per tutti, stipendi dal
  valore, contratti a scadenza, esordienti con opzione e prelazione, mercato degli svincolati in cui
  ogni giocatore sceglie tra stipendio e ruolo. Con --senza-mercato: limite di 3 svincolati (LEG19);
- tecnici (Allenatori.xlsx): scelti prima del draft, con carriera, ex calciatori ed esoneri
  (LEG05, LEG20-LEG23); in partita contano filosofia, modulo, compiti e competenze
  (senza motore: un effetto segnaposto sull'indice).

Uso: python strumenti/simula_draft.py [--carriere 24] [--stagioni 10] [--seme 1] [--senza-motore]
     [--squadre 24] [--lotteria 25,20,16,13,10,8] [--lotteria-scelte 4] [--limite-svincolati 3]
     [--peso-tecnico 0.1] [--processi 8] [--senza-mercato] [--senza-conoscenza] [--senza-direttori]
     [--livello-ia Normale] [--senza-mandato] [--senza-salute] [--senza-staff] [--senza-osservatori] [--senza-allenamento] [--senza-scambi-computer] [--senza-coppa]
--carriere: predefinite 24 con il motore partita, 100 senza.
--squadre: da 20 a 30. --lotteria: percentuali di estrazione delle ultime squadre, dalla
peggiore in su (quante ne indichi, tante partecipano); si usano solo nella variante con lotteria.
Il rapporto viene scritto in Simulazione_draft.xlsx nella cartella del progetto.
"""
import argparse
import math
import os
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from multiprocessing import Pool
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import calcola_fasce
import conoscenza as cn
import direttore as dr
import allenamento
import cassa as cassa_
import tattica
import intesa as intesa_
import staff
import mercato
import scambi

CARTELLA = Path(__file__).resolve().parent.parent
USCITA = CARTELLA / "Simulazione_draft.xlsx"
VALORI = CARTELLA / "Calciatori_valori.xlsx"
ALLENATORI = CARTELLA / "Allenatori.xlsx"
RUOLI = ("Portiere", "Difensore", "Centrocampista", "Attaccante")
FASCE = ("S", "A", "B", "C", "D")
MACRO_RUOLO = {"POR": "Portiere", "DC": "Difensore", "TER": "Difensore", "MED": "Centrocampista",
               "CC": "Centrocampista", "TRQ": "Centrocampista", "ALA": "Attaccante", "ATT": "Attaccante"}
POSIZIONI_CAMPO = ("DC", "TER", "MED", "CC", "TRQ", "ALA", "ATT")
PENALITA_SECONDARIA = 2
PENALITA_FUORI_RUOLO = 6
VARIAZIONE_CARRIERA = 2  # deviazione standard del valore al picco tra una carriera e l'altra
MODULI = {
    "4-3-3": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "CC", "ALA", "ALA", "ATT"),
    "4-2-3-1": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "ALA", "ALA", "ATT"),
    "4-4-2": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "ALA", "ALA", "ATT", "ATT"),
    "4-3-1-2": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "CC", "TRQ", "ATT", "ATT"),
    "3-5-2": ("POR", "DC", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "ATT", "ATT"),
}
scambi.MODULI = MODULI
# Probabilità di ritiro a fine stagione per età; all'età massima sempre. I portieri due anni dopo.
RITIRO = {33: 0.08, 34: 0.15, 35: 0.25, 36: 0.40, 37: 0.55, 38: 0.75}
ETA_MASSIMA = 39
ANNI_IN_PIU_PORTIERI = 2
ETA_PICCO = 25           # sotto quest'età il giocatore non ha ancora raggiunto il suo valore
CRESCITA_ANNUA = 2.5     # punti all'anno verso il picco, prima del minutaggio
ULTIMA_ETA_CRESCITA = 30
DECLINO_LENTO = (31, 32, 1.5)  # età raggiunta da / a, punti persi in quella stagione
DECLINO_VELOCE = 3.0     # dall'età successiva in poi
# Moltiplicatori del minutaggio: titolare nel miglior undici, riserva in rosa, svincolato
# Tecnici (LEG20): ritiro tra 64 e 72 anni; probabilità di ritiro a fine stagione per età
RITIRO_TECNICI = {64: 0.10, 65: 0.15, 66: 0.20, 67: 0.25, 68: 0.30, 69: 0.35, 70: 0.45, 71: 0.60}
ETA_MASSIMA_TECNICI = 72
CENTRO_TECNICI = 70      # indice di competenza che non sposta la forza della squadra
INDICE_SENZA_TECNICO = 60  # squadra affidata a un traghettatore
CAMBIO_TECNICO = 2.0      # LEG113: a contratto scaduto si cambia tecnico solo per tanti punti di convenienza in più
QUOTE_FASCE_TECNICI = ((10, "S"), (40, "A"), (90, "B"))  # posizione massima nella classifica per indice
# LEG23: chi si ritira dopo almeno STAGIONI_MINIME_GENERATI stagioni in una rosa della lega e non ha una scheda da
# tecnico può riceverne una generata, con questa probabilità per fascia da calciatore.
PROBABILITA_GENERATI = {"S": 0.25, "A": 0.15, "B": 0.08, "C": 0.05, "D": 0.03}
STAGIONI_MINIME_GENERATI = 3
BASE_GENERATI = 58.0
BONUS_FASCIA_GENERATI = {"S": 6, "A": 4, "B": 2, "C": 0, "D": -1}

MINUTAGGIO_CRESCITA = {"titolare": 1.2, "riserva": 0.7, "svincolato": 0.4}
MINUTAGGIO_DECLINO = {"titolare": 0.8, "riserva": 1.0, "svincolato": 1.3}
PESO_RENDIMENTO = 0.25   # un rendimento di +1 deviazione standard vale +25% di crescita e -25% di declino


@dataclass(frozen=True)
class Regole:
    nome: str
    squadre: int = 24
    # Regola: rose libere, almeno rosa_minima giocatori e i minimi per ruolo; rosa_massima None = nessun massimo.
    rosa_minima: int = 18
    rosa_massima: object = None
    # Regola provvisoria finché non esistono contratti e stipendi: firme libere di svincolati per club e stagione,
    # escluse quelle necessarie per tornare ai minimi di ruolo. None = nessun limite.
    limite_svincolati: object = 3
    minimi: dict = field(default_factory=lambda: {"Portiere": 2, "Difensore": 6, "Centrocampista": 6, "Attaccante": 4})
    # Comportamento dei club IA, non regola: giri del draft iniziale e rosa a cui puntano con gli svincolati;
    # i massimi per ruolo evitano solo scelte assurde dell'IA.
    rosa: int = 25
    obiettivo: dict = field(default_factory=lambda: {"Portiere": 3, "Difensore": 8, "Centrocampista": 8, "Attaccante": 6})
    massimi: dict = field(default_factory=lambda: {"Portiere": 4, "Difensore": 10, "Centrocampista": 10, "Attaccante": 8})
    # Quota di ciascuna fascia estratta nel bacino iniziale; il resto è la riserva per i draft annuali
    bacino: dict = field(default_factory=lambda: {"S": 0.20, "A": 0.30, "B": 0.40, "C": 0.40, "D": 0.40})
    eta_iniziale: tuple = (19, 33, 27)  # minimo, massimo, moda
    eta_classe: tuple = (17, 22, 18)
    giri_annuali: int = 2
    candidati_per_scelta: float = 2.0  # dimensione della classe rispetto alle scelte
    ordine: str = "inverso"  # "inverso" oppure "lotteria"
    lotteria_squadre: int = 6
    lotteria_pesi: tuple = (25, 20, 16, 13, 10, 8)
    lotteria_scelte: int = 4
    playoff: int = 0         # LEG129: con il motore, squadre ai playoff dopo l'ultima giornata (4 o 8); 0 = senza
    errore_stima: float = 3.0  # senza conoscenza: deviazione standard dell'errore di valutazione dei club
    conoscenza: bool = True    # stime dei club secondo la conoscenza di ogni giocatore (conoscenza.py, DEC08)
    direttori: bool = True     # direttori sportivi del computer (direttore.py, DEC14); False = esoneri di LEG22
    livello_ia: float = 50.0   # competenza media dei direttori (LEG48)
    mandato: bool = True       # con il motore e i direttori: mandato al tecnico (LEG32)
    salute: bool = True        # con il motore: condizione e infortuni (DEC09, LEG51-LEG58)
    coppa: bool = True         # con il motore: coppa della lega (DEC12, LEG59-LEG61)
    intesa: bool = True        # con il motore: intesa tra compagni e familiarità con il tecnico (LEG68-LEG72)
    staff_medico: bool = True  # con la salute: medico e preparatore atletico dei club (LEG84-LEG86)
    osservatori: bool = True   # con lo staff: capo osservatore e analista dei club (LEG96-LEG100)
    adattamento: bool = True   # con l'intesa: tendenze che si adattano, undici e mercato con l'intesa (LEG101-LEG103)
    dettagli_salute: bool = True   # con la salute: tipo e sede, ricadute, intensità, ritmo partita (LEG105-LEG108)
    cassa: bool = True        # cassa uguale per tutti, cartellini e stipendi di tecnici e staff (LEG110-LEG115)
    tattica: bool = True      # piano partita, priorità, morale e discorsi (LEG116-LEG120)
    doppi_ruoli: bool = True  # chi ha due schede è calciatore e allenatore nello stesso tempo (LEG121)
    anticipati: bool = True   # rinnovi anticipati dei club del computer (LEG127)
    rinnovi_scadenza: bool = True   # alla scadenza il club può tenere chiunque allo stipendio di mercato
    allenamento: bool = True   # con il motore: il tecnico nella crescita e piani individuali (LEG87-LEG90)
    bonus_bisogno: float = 6.0
    # Copertura desiderata per posizione (una posizione secondaria copre a metà)
    obiettivo_posizioni: dict = field(default_factory=lambda: {
        "POR": 3, "DC": 4, "TER": 4, "MED": 3, "CC": 3, "TRQ": 2, "ALA": 3, "ATT": 3})
    bonus_posizione: float = 5.0
    stagioni: int = 10
    # Tecnici. Effetto segnaposto finché non c'è il motore partita: punti di forza per ogni punto di indice
    # sopra o sotto CENTRO_TECNICI (0 = i tecnici non contano).
    peso_tecnico: float = 0.1
    motore: bool = True             # partite giocate da motore_partita.py; False = gol di Poisson (segnaposto)
    mercato: bool = True            # contratti, tetto ingaggi e mercato degli svincolati (mercato.py, DEC11)
    margine_tetto: float = None     # tetto = margine × monte medio; None = mercato.MARGINE_TETTO, inf = senza (LEG67)
    scambi_avido: int = None        # prova LEG81: numero del club che fa l'utente avido negli scambi; None = nessuno
    scambi_computer: bool = True    # scambi tra club del computer, anche a metà stagione, e scelte (LEG91-LEG94)
    mercato_in_stagione: bool = True   # con il motore: scambi nell'andata e sostituti degli infortunati (LEG168, LEG170)
    tecnici_iniziali: float = 0.6   # quota dei tecnici disponibili che entra nella lega all'inizio
    ingressi_tecnici: int = 3       # tecnici che entrano dalla riserva a ogni stagione
    eta_tecnico: tuple = (40, 55, 46)       # chi entra dalla riserva nelle stagioni successive
    eta_tecnico_iniziale: tuple = (40, 64)  # tecnici della prima stagione: età uniforme, così i ritiri si distribuiscono
    esonero_stagioni: int = 2       # LEG22: i club IA cambiano tecnico dopo tante stagioni di fila...
    esonero_posizioni: int = 3      # ...nelle ultime tante posizioni
    errore_tecnici: float = 2.0     # errore dei club nel valutare un tecnico
    probabilita_generati: dict = field(default_factory=lambda: dict(PROBABILITA_GENERATI))  # LEG23
    soglie_fasce: tuple = (0.0, 0.0, 0.0)  # indici minimi S, A, B del catalogo: li imposta main()


@dataclass
class Giocatore:
    id: str
    nome: str
    ruolo: str
    fascia: str
    picco: float
    posizione: str = ""
    scarti: dict = field(default_factory=dict)  # posizione -> valore rispetto alla posizione principale
    secondarie: tuple = ()
    eta: int = 0
    deviazione: float = 0.0
    squadra: int | None = None
    ritirato: bool = False
    deficit: float = 0.0   # punti che mancano al picco (crescita ancora da fare)
    declino: float = 0.0   # punti persi con l'età
    titolare: bool = False
    stagioni_in_rosa: int = 0
    stagioni_titolare: int = 0
    # contratto (mercato.py, DEC11): stipendio in crediti, stagioni rimaste, esordiente con opzione del club
    stipendio: float = 0.0
    anni: int = 0
    durata: int = 0           # stagioni firmate nel contratto in corso (LEG126); 0 = contratto di prima
    esordiente: bool = False
    opzione: bool = False
    ex_squadra: int | None = None
    z_pubblico: float = 0.0  # errore della stima pubblica, in deviazioni standard (conoscenza.py)
    bloccato: bool = False   # firmato quest'estate o appena arrivato con uno scambio (scambi.py, LEG78)
    apprese: tuple = ()      # posizioni imparate con l'allenamento, già tra le secondarie (LEG88)
    assenza: float = 0.0     # finestra di metà stagione: parte del resto della stagione che salterà (scambi.py, LEG93)

    @property
    def scarto_eta(self):
        """Il portiere invecchia come un giocatore di movimento di due anni più giovane."""
        return ANNI_IN_PIU_PORTIERI if self.posizione == "POR" else 0

    def imposta_eta(self, eta):
        """Età d'ingresso nella lega: crescita mancante e declino già avvenuto coerenti con l'età."""
        self.eta = eta
        self.deficit = CRESCITA_ANNUA * max(0, ETA_PICCO - eta)
        self.declino = sum(declino_annuo(e - self.scarto_eta) for e in range(ETA_PICCO + 1, eta + 1))

    @property
    def valore(self):
        return self.picco - self.deficit - self.declino + self.deviazione

    @property
    def margine(self):
        """Crescita ancora possibile: è l'unico 'futuro' che i club vedono in positivo."""
        return self.deficit

    def declino_atteso(self, stagioni=2):
        return sum(declino_annuo(self.eta + k - self.scarto_eta) for k in range(1, stagioni + 1))


def declino_annuo(eta):
    """Punti persi nella stagione in cui si compie quest'età (giocatore di movimento, minutaggio normale)."""
    da, a, punti = DECLINO_LENTO
    if eta < da:
        return 0.0
    return punti if eta <= a else DECLINO_VELOCE


@dataclass
class Squadra:
    numero: int
    peso_futuro: float
    rosa: list = field(default_factory=list)
    posizione_iniziale: int = 0
    modulo: str = ""
    in_posizione: int = 0  # titolari del miglior undici nella loro posizione principale
    titolari: set = field(default_factory=set)
    tecnico: object = None
    conoscenza: object = field(default_factory=cn.Conoscenza)
    direttore: object = None   # direttore sportivo del computer (direttore.py); None = nessuno
    morto: float = 0.0         # metà degli stipendi dei tagliati nella stagione (LEG29)
    tagliati: set = field(default_factory=set)   # id di chi ha tagliato dall'ultima estate: non lo riprende (LEG167)
    sostituiti: set = field(default_factory=set)   # id degli infortunati per cui ha già cercato un sostituto (LEG170)
    mandati: list = field(default_factory=list)  # (Mandato, esito) della stagione, anche al cambio di tecnico
    medico: object = None      # staff medico (staff.py, LEG84); None = nessuno
    preparatore: object = None
    osservatore: object = None  # capo osservatore (staff.py, LEG96); None = incarichi come senza staff
    analista: object = None     # analista (staff.py, LEG99)
    piani: dict = field(default_factory=dict)  # piani individuali di allenamento (allenamento.py, LEG88)
    scelte: list = field(default_factory=list)  # scelte del prossimo draft annuale possedute (scambi.Scelta, LEG94)

    def conta(self, ruolo):
        return sum(1 for g in self.rosa if g.ruolo == ruolo)

    def forza(self):
        """Media del miglior undici tra i moduli: abbinamento goloso giocatore-posto."""
        migliore = (0.0, "", 0, ())
        valori = [(g.valore, g.scarti) for g in self.rosa]
        for nome, posti in MODULI.items():
            coppie = sorted(((v + scarti[p], i, j) for i, (v, scarti) in enumerate(valori)
                             for j, p in enumerate(posti) if p in scarti), reverse=True)
            usati_g, usati_p, totale, propri = set(), set(), 0.0, 0
            for v, i, j in coppie:
                if i not in usati_g and j not in usati_p:
                    usati_g.add(i)
                    usati_p.add(j)
                    totale += v
                    propri += self.rosa[i].posizione == posti[j]
                    if len(usati_p) == len(posti):
                        break
            if usati_p:
                media = totale / len(posti)  # un posto scoperto conta zero
                if media > migliore[0]:
                    migliore = (media, nome, propri, tuple(usati_g))
        self.modulo, self.in_posizione = migliore[1], migliore[2]
        self.titolari = {self.rosa[i].id for i in migliore[3]}
        return migliore[0]

    def copertura(self, escluso=None):
        """Quanti giocatori coprono ogni posizione: 1 la principale, 0,5 ogni secondaria."""
        esito = Counter()
        for g in self.rosa:
            if g is escluso:
                continue
            esito[g.posizione] += 1
            for p in g.secondarie:
                esito[p] += 0.5
        return esito

    def stima(self, g, rnd, errore=None):
        # I club guardano avanti: premiano la crescita possibile e scontano il declino delle prossime due stagioni.
        # errore None: l'errore del club su quel giocatore secondo la conoscenza; altrimenti uno nuovo a ogni stima.
        if errore is not None:
            return g.valore + self.peso_futuro * (g.margine - g.declino_atteso()) + rnd.gauss(0, errore)
        if self.direttore is not None and dr.PROIEZIONE:
            return self.stima_attuale(g, rnd) + proiezione(g, self.direttore.stagioni_orizzonte) - g.valore
        return self.stima_attuale(g, rnd) + self.peso_futuro * (g.margine - g.declino_atteso())

    def stima_attuale(self, g, rnd):
        """Valore di oggi secondo il club: conoscenza, giudizio del direttore e diffidenza verso le stime incerte."""
        sbaglio = self.conoscenza.errore(g, rnd)
        d = self.direttore
        if d is not None:
            sbaglio += d.errore_giudizio(g, rnd)
            incertezza = math.hypot(self.conoscenza.deviazione(g),
                                    dr.GIUDIZIO_MASSIMO * (1 - d.quota))
            sbaglio -= d.diffidenza(incertezza)
        return g.valore + sbaglio


def proiezione(g, stagioni):
    """Valore medio atteso nelle prossime stagioni: crescita media fino a ULTIMA_ETA_CRESCITA, declino per età."""
    totale, crescita, declino = 0.0, 0.0, 0.0
    for k in range(stagioni):
        totale += g.valore + crescita - declino
        if g.eta + k + 1 <= ULTIMA_ETA_CRESCITA:
            crescita = min(g.deficit, crescita + CRESCITA_ANNUA)
        declino += declino_annuo(g.eta + k + 1 - g.scarto_eta)
    return totale / stagioni


def bisogno_posizione(g, copertura, regole):
    """Da 0 a 1: quanto manca nella rosa la posizione del giocatore (la secondaria conta a metà)."""
    def manca(p):
        obiettivo = regole.obiettivo_posizioni.get(p, 0)
        return max(0.0, obiettivo - copertura[p]) / obiettivo if obiettivo else 0.0
    return max([manca(g.posizione)] + [0.5 * manca(p) for p in g.secondarie])


def mancanza(squadra, g, regole, copertura):
    """Quanto serve al club: i bonus per ruolo e posizione scoperti."""
    manca = max(0, regole.obiettivo[g.ruolo] - squadra.conta(g.ruolo)) / regole.obiettivo[g.ruolo]
    peso = squadra.direttore.peso_bisogni() if squadra.direttore else 1.0
    return peso * (regole.bonus_bisogno * manca + regole.bonus_posizione * bisogno_posizione(g, copertura, regole))


def punteggio(squadra, g, regole, rnd, copertura, errore=None):
    """Valutazione del club: valore stimato più quanto gli serve."""
    if errore is None and not regole.conoscenza:
        errore = regole.errore_stima
    return squadra.stima(g, rnd, errore) + mancanza(squadra, g, regole, copertura)


# ---------------------------------------------------------------- tecnici

@dataclass
class Tecnico:
    id: str
    nome: str
    indice: float
    fascia: str
    id_calciatore: str | None = None
    stato: str = "riserva"   # riserva, attesa (ex calciatore appena ritirato), libero, squadra, ritirato
    eta: int = 0
    eta_ingresso: int = 0     # per chi è in attesa: età a cui entra nel mercato
    squadra: int | None = None
    ex_calciatore: bool = False
    generato: bool = False


def indice_generato(g, rnd):
    """LEG23, segnaposto: indice da fascia e stagioni da titolare nella lega, con una parte casuale."""
    indice = (BASE_GENERATI + BONUS_FASCIA_GENERATI[g.fascia] + min(6.0, 0.5 * g.stagioni_titolare)
              + rnd.gauss(0, 3))
    return max(50.0, min(80.0, indice))


def fascia_da_indice(indice, soglie):
    """soglie: indici minimi di S, A e B nel catalogo."""
    return next((f for f, minimo in zip("SAB", soglie) if indice >= minimo), "C")


def carica_tecnici(percorso=ALLENATORI):
    """Tecnici di Allenatori.xlsx. Indice = media di ALL016-ALL025 e ALL027 (colonne W-AG), fascia per classifica."""
    ws = openpyxl.load_workbook(percorso, read_only=True)["Allenatori"]
    righe = []
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not r[0]:
            break
        competenze = [v for v in r[22:33] if isinstance(v, (int, float))]
        assert len(competenze) == 11, f"{r[1]}: competenze incomplete"
        righe.append({"id": r[0], "nome": r[1], "indice": statistics.fmean(competenze), "id_calciatore": r[5] or None})
    ordinati = sorted(righe, key=lambda t: -t["indice"])
    for t in righe:
        posto = 1 + sum(1 for x in ordinati if x["indice"] > t["indice"])  # come RANK di Excel
        t["fascia"] = next((f for limite, f in QUOTE_FASCE_TECNICI if posto <= limite), "C")
    return righe


def soglie_fasce_tecnici(catalogo_tecnici):
    """Indice minimo delle fasce S, A e B nel catalogo, per classificare i tecnici generati."""
    return tuple(min((t["indice"] for t in catalogo_tecnici if t["fascia"] == f), default=0.0) for f in "SAB")


def effetto_tecnico(s, regole):
    indice = s.tecnico.indice if s.tecnico else INDICE_SENZA_TECNICO
    return regole.peso_tecnico * (indice - CENTRO_TECNICI)


DOPPI_RUOLI = True   # LEG121: chi ha due schede è calciatore e allenatore nello stesso tempo (False: regola LEG21)


def entra_nel_mercato(t, eta, riserva_per_id, riserva):
    """Il tecnico diventa disponibile. Con la LEG21 (DOPPI_RUOLI falso) la sua scheda da calciatore, se non è ancora
    entrata, non entra più; con la LEG121 il calciatore resta nella riserva ed entra come gli altri."""
    t.stato, t.eta = "libero", eta
    if not DOPPI_RUOLI and t.id_calciatore in riserva_per_id:
        riserva.remove(riserva_per_id.pop(t.id_calciatore))


def entrabili(tecnici, riserva_per_id, ritirati_ids):
    """In riserva e liberi di entrare: senza scheda da calciatore, o con il calciatore ancora fuori dalla lega."""
    return [t for t in tecnici if t.stato == "riserva"
            and (DOPPI_RUOLI or t.id_calciatore is None or t.id_calciatore in riserva_per_id)]


def assumi(squadre_senza, tecnici, regole, rnd):
    """Le squadre scelgono, nell'ordine dato, il miglior tecnico libero secondo la loro valutazione; con la cassa
    (LEG113) tra quelli che possono pagare, confrontando indice stimato e stipendio. Chi non può pagare nessuno resta
    con il traghettatore."""
    for s in squadre_senza:
        liberi = [t for t in tecnici if t.stato == "libero"]
        if not liberi:
            return False
        errore = (dr.errore_tecnici(s.direttore, regole.errore_tecnici) if s.direttore is not None
                  else regole.errore_tecnici)
        pagabili = [t for t in liberi if cassa_.accessibile(s, t)]
        if not pagabili:
            continue
        t = max(pagabili, key=lambda t: cassa_.utilita_tecnico(s, t, t.indice + rnd.gauss(0, errore)))
        t.stato, t.squadra, s.tecnico = "squadra", s.numero, t
        cassa_.firma(s, t, cassa_.DURATA_IA)
    return True


def tecnici_iniziali(catalogo_tecnici, riserva, regole, rnd):
    """Istanze della carriera: una quota dei tecnici disponibili entra subito, per fascia; il resto in riserva."""
    tecnici = [Tecnico(**t) for t in catalogo_tecnici]
    riserva_per_id = {g.id: g for g in riserva}
    gruppi = defaultdict(list)
    for t in entrabili(tecnici, riserva_per_id, set()):
        gruppi[t.fascia].append(t)
    for elenco in gruppi.values():
        rnd.shuffle(elenco)
        for t in elenco[:round(regole.tecnici_iniziali * len(elenco))]:
            entra_nel_mercato(t, rnd.randint(*regole.eta_tecnico_iniziale), riserva_per_id, riserva)
    return tecnici


def puo_esonerare(s, tecnici):
    """LEG113: il club esonera solo se può pagare l'uscita anticipata e almeno un tecnico libero al suo posto."""
    return not cassa_.ATTIVA or any(cassa_.puo_sostituire(s, s.tecnico, t) for t in tecnici if t.stato == "libero")


def libera_tecnico(s, esonero=True):
    """Il tecnico torna libero; esonero prima della scadenza: metà degli stipendi che restano (LEG113)."""
    if esonero and getattr(s.tecnico, "anni", 0) > 0:
        cassa_.esci(s, s.tecnico, f"Esonero di {s.tecnico.nome}")
    s.tecnico.stato, s.tecnico.squadra, s.tecnico = "libero", None, None


def fine_stagione_tecnici(squadre, classifica, tecnici, riserva, ritirati_calciatori, regole, rnd, stagione, storico,
                          premi=None, utente_cassa=None):
    """LEG20-LEG22: età e ritiri, ex calciatori, ingressi dalla riserva, esoneri e nuove assunzioni.
    premi: {numero del club: fiducia dalla coppa} (LEG61)."""
    riserva_per_id = {g.id: g for g in riserva}
    per_calciatore = {t.id_calciatore: t for t in tecnici if t.id_calciatore}
    # Ex calciatori appena ritirati: entreranno nel mercato tra i 40 e i 45 anni
    generati = 0
    for g in ritirati_calciatori:
        t = per_calciatore.get(g.id)
        if t is None and g.stagioni_in_rosa >= STAGIONI_MINIME_GENERATI                 and rnd.random() < regole.probabilita_generati.get(g.fascia, 0.0):
            indice = indice_generato(g, rnd)
            t = Tecnico(id=f"GEN-{g.id}", nome=g.nome, indice=indice, fascia=fascia_da_indice(indice, regole.soglie_fasce),
                        id_calciatore=g.id, generato=True)
            tecnici.append(t)
            generati += 1
        if t and t.stato == "riserva" and (t.generato or not DOPPI_RUOLI):   # LEG121: i tecnici del catalogo no
            t.stato, t.eta, t.ex_calciatore = "attesa", g.eta, True
            t.eta_ingresso = max(g.eta + 1, rnd.randint(40, 45))
    ritiri = 0
    for t in tecnici:
        if t.stato in ("libero", "squadra", "attesa"):
            t.eta += 1
        if t.stato == "attesa" and t.eta >= t.eta_ingresso:
            entra_nel_mercato(t, t.eta, riserva_per_id, riserva)
            stagione["ex_calciatori_entrati"] += 1
        elif t.stato in ("libero", "squadra") and (t.eta >= ETA_MASSIMA_TECNICI
                                                     or rnd.random() < RITIRO_TECNICI.get(t.eta, 0.0)):
            if t.squadra is not None:
                next(s for s in squadre if s.numero == t.squadra).tecnico = None
            t.stato, t.squadra = "ritirato", None
            ritiri += 1
    nuovi = entrabili(tecnici, riserva_per_id, set())
    rnd.shuffle(nuovi)
    for t in nuovi[:regole.ingressi_tecnici]:
        entra_nel_mercato(t, round(rnd.triangular(*regole.eta_tecnico)), riserva_per_id, riserva)
    esoneri = esoneri_direttori = 0
    if regole.direttori:
        # DEC14: la proprietà giudica il direttore rispetto all'obiettivo; il direttore giudica il tecnico
        for posizione, s in enumerate(classifica, start=1):
            if dr.giudizio_proprieta(s, posizione, (premi or {}).get(s.numero, 0)):
                s.direttore = dr.nuovo(rnd, regole.livello_ia)
                s.peso_futuro = s.direttore.orizzonte
                esoneri_direttori += 1
            elif dr.cambia_tecnico_fine(s) and s.tecnico and puo_esonerare(s, tecnici):
                libera_tecnico(s)
                s.direttore.stagioni_sotto = 0
                esoneri += 1
    else:
        # Esoneri (LEG22): stagioni di fila nelle ultime posizioni
        for s in classifica[-regole.esonero_posizioni:]:
            storico[s.numero] += 1
        for s in classifica[:-regole.esonero_posizioni]:
            storico[s.numero] = 0
        for s in squadre:
            if storico[s.numero] >= regole.esonero_stagioni and s.tecnico:
                libera_tecnico(s)
                storico[s.numero] = 0
                esoneri += 1
    for s in squadre:   # LEG113: contratto scaduto: rinnovo allo stipendio del momento o un libero che conviene di più
        t = s.tecnico
        if t is not None and getattr(t, "anni", 1) <= 0 and s.numero not in (utente_cassa or ()):
            if cassa_.accessibile(s, t):
                errore = (dr.errore_tecnici(s.direttore, regole.errore_tecnici) if s.direttore is not None
                          else regole.errore_tecnici)
                pagabili = [x for x in tecnici if x.stato == "libero" and cassa_.accessibile(s, x)]
                migliore = max((cassa_.utilita_tecnico(s, x, x.indice + rnd.gauss(0, errore)) for x in pagabili),
                               default=-math.inf)
                if migliore <= cassa_.utilita_tecnico(s, t, t.indice) + CAMBIO_TECNICO:
                    cassa_.rinnova(s, t)
                    continue
            libera_tecnico(s, esonero=False)
    senza = [s for s in classifica[::-1] if s.tecnico is None]
    completo = assumi(senza, tecnici, regole, rnd)
    stagione.update({
        "ritiri_tecnici": ritiri, "esoneri": esoneri, "esoneri_direttori": esoneri_direttori,
        "cambi_tecnico": len(senza),
        "senza_tecnico": sum(s.tecnico is None for s in squadre),
        "tecnici_liberi": sum(t.stato == "libero" for t in tecnici),
        "tecnici_riserva": sum(t.stato == "riserva" for t in tecnici),
        "indice_panchine": statistics.fmean(s.tecnico.indice if s.tecnico else INDICE_SENZA_TECNICO for s in squadre),
        "eta_tecnici": statistics.fmean(s.tecnico.eta for s in squadre if s.tecnico) if any(s.tecnico for s in squadre) else 0,
        "ex_in_panchina": sum(1 for s in squadre if s.tecnico and s.tecnico.ex_calciatore),
        "generati_creati": generati,
        "generati_in_panchina": sum(1 for s in squadre if s.tecnico and s.tecnico.generato),
    })
    return completo


# ---------------------------------------------------------------- catalogo

def leggi_pesi(ws):
    """Pesi del Complessivo dal foglio Modelli: {posizione: {area: peso}}, portiere compreso."""
    righe = list(ws.iter_rows(values_only=True))
    pesi = {}
    for k, riga in enumerate(righe):
        if riga[0] in ("Posizione", "Portiere") and riga[2]:
            intestazioni = [c for c in riga[2:] if c]
            for dati in righe[k + 1:]:
                if not dati[0] or dati[0] in pesi:
                    break
                pesi[dati[0]] = {a: float(v) for a, v in zip(intestazioni, dati[2:]) if v is not None}
            if "POR" in pesi:
                break
    return pesi


def leggi_valori(percorso=VALORI):
    """Per ogni ID: posizione, posizioni secondarie e valore in ogni posizione giocabile."""
    wb = openpyxl.load_workbook(percorso, read_only=True)
    pesi = leggi_pesi(wb["Modelli"])

    def media(aree, p):
        w = pesi[p]
        return sum(aree[a] * w[a] for a in w) / sum(w.values())

    valori = {}
    for foglio in ("Calciatori", "Portieri"):
        righe = wb[foglio].iter_rows(values_only=True)
        intestazioni = [str(c).split("\n")[0] if c else None for c in next(righe)]
        for riga in righe:
            r = dict(zip(intestazioni, riga))
            if not r.get("ID"):
                continue
            aree = {k: float(v) for k, v in r.items() if k and v is not None and isinstance(v, (int, float))}
            if foglio == "Portieri":
                valori[r["ID"]] = {"posizione": "POR", "picco": media(aree, "POR"), "scarti": {"POR": 0.0},
                                   "secondarie": ()}
                continue
            pos = r["Posizione"]
            secondarie = set(re.findall(r"[A-Z]+", str(r.get("Posizioni secondarie") or "")))
            base = media(aree, pos)
            scarti = {p: media(aree, p) - base - (0 if p == pos else PENALITA_SECONDARIA if p in secondarie
                                                  else PENALITA_FUORI_RUOLO) for p in POSIZIONI_CAMPO}
            valori[r["ID"]] = {"posizione": pos, "picco": base, "scarti": scarti,
                               "secondarie": tuple(sorted(secondarie & set(POSIZIONI_CAMPO) - {pos}))}
    wb.close()
    return valori


def carica_catalogo():
    """Tutti i giocatori del database (fasce S-D) con fascia finale, posizione e valori da Calciatori_valori.xlsx."""
    giocatori = calcola_fasce.calcola(calcola_fasce.leggi())
    attivi = [g for g in giocatori if (g["fascia_manuale"] or g["fascia"]) in FASCE]
    valori = leggi_valori()
    mancanti = [g["id"] for g in attivi if g["id"] not in valori]
    if mancanti:
        raise SystemExit(f"{len(mancanti)} giocatori attivi senza valori in {VALORI.name}, es. {mancanti[:5]}: "
                         "rigenerare il file con crea_valori_calciatori.py --forza")
    for g in attivi:
        g["fascia_finale"] = g["fascia_manuale"] or g["fascia"]
        g.update(valori[g["id"]])
        g["ruolo_sim"] = MACRO_RUOLO[g["posizione"]]
    return attivi


def crea_giocatori(catalogo, rnd):
    """Istanze della carriera: stesso catalogo, valori leggermente diversi ogni volta."""
    return [Giocatore(id=g["id"], nome=g["nome"], ruolo=g["ruolo_sim"], fascia=g["fascia_finale"],
                      picco=g["picco"] + rnd.gauss(0, VARIAZIONE_CARRIERA), posizione=g["posizione"],
                      scarti=g["scarti"], secondarie=g["secondarie"])
            for g in catalogo]


def estrai_bacino(giocatori, regole, rnd):
    """Bacino iniziale stratificato per fascia e ruolo; il resto va in riserva."""
    gruppi = defaultdict(list)
    for g in giocatori:
        gruppi[(g.fascia, g.ruolo)].append(g)
    bacino, riserva = [], []
    for (fascia, _), elenco in gruppi.items():
        rnd.shuffle(elenco)
        n = round(regole.bacino[fascia] * len(elenco))
        bacino += elenco[:n]
        riserva += elenco[n:]
    for g in bacino:
        g.imposta_eta(round(rnd.triangular(*regole.eta_iniziale)))
    return bacino, riserva


# ---------------------------------------------------------------- draft

def chiave_candidati(regole):
    """Ordine dei candidati: stima pubblica con la conoscenza, altrimenti valore reale."""
    return cn.chiave_pubblica if regole.conoscenza else (lambda g: -(g.valore + 0.5 * g.margine))


class Candidati:
    """Candidati ancora liberi, ordinati per ruolo secondo il valore pubblico."""

    def __init__(self, giocatori, chiave):
        self.per_posizione = {p: sorted((g for g in giocatori if g.posizione == p), key=chiave) for p in MACRO_RUOLO}
        self.presi = set()

    def migliori(self, ruolo, n):
        """I migliori n liberi per ciascuna posizione del ruolo."""
        return [g for p, r in MACRO_RUOLO.items() if r == ruolo for g in self.migliori_posizione(p, n)]

    def migliori_posizione(self, posizione, n):
        risultato = []
        for g in self.per_posizione[posizione]:
            if g.id not in self.presi:
                risultato.append(g)
                if len(risultato) == n:
                    break
        return risultato

    def rimasti(self):
        return [g for elenco in self.per_posizione.values() for g in elenco if g.id not in self.presi]


def ruoli_ammessi(squadra, regole, posti_da_coprire):
    """Con pochi posti rimasti si possono scegliere solo i ruoli sotto il minimo."""
    mancanti = {r: max(0, regole.minimi[r] - squadra.conta(r)) for r in RUOLI}
    if posti_da_coprire is not None and sum(mancanti.values()) >= posti_da_coprire:
        return [r for r in RUOLI if mancanti[r] > 0]
    return [r for r in RUOLI if squadra.conta(r) < regole.massimi[r]]


def scelta(squadra, candidati, regole, rnd, posti_da_coprire=None):
    migliore, punteggio_migliore = None, -math.inf
    copertura = squadra.copertura()
    for ruolo in ruoli_ammessi(squadra, regole, posti_da_coprire):
        for g in candidati.migliori(ruolo, 6):
            valutazione = punteggio(squadra, g, regole, rnd, copertura)
            if valutazione > punteggio_migliore:
                migliore, punteggio_migliore = g, valutazione
    if migliore is not None:
        candidati.presi.add(migliore.id)
        migliore.squadra = squadra.numero
        squadra.rosa.append(migliore)
    return migliore


def draft_iniziale(squadre, bacino, regole, rnd, ordine=None):
    if ordine is None:
        ordine = list(squadre)
        rnd.shuffle(ordine)
    for posizione, s in enumerate(ordine, start=1):
        s.posizione_iniziale = posizione
    candidati = Candidati(bacino, chiave_candidati(regole))
    prime_scelte = []
    for giro in range(regole.rosa):
        for s in (ordine if giro % 2 == 0 else ordine[::-1]):
            g = scelta(s, candidati, regole, rnd, posti_da_coprire=regole.rosa - len(s.rosa))
            if giro == 0:
                prime_scelte.append(g.nome if g else None)
    return candidati.rimasti(), prime_scelte


def ordine_annuale(classifica, regole, rnd, dettagli=None):
    """classifica: squadre dalla prima all'ultima. Restituisce l'ordine di scelta. Con la lotteria le ultime
    lotteria_squadre sorteggiano le prime lotteria_scelte scelte con i pesi dati (dalla peggiore in su; chi è
    estratto esce dall'urna), poi l'ordine inverso. dettagli: dict da riempire con partecipanti (squadra, peso) ed
    estratte, per mostrare l'estrazione."""
    inverso = classifica[::-1]
    if regole.ordine != "lotteria":
        return inverso
    partecipanti = inverso[:regole.lotteria_squadre]
    pesi = list(regole.lotteria_pesi[:len(partecipanti)])
    if dettagli is not None:
        dettagli["partecipanti"] = list(zip(partecipanti, pesi))
    estratte = []
    for _ in range(min(regole.lotteria_scelte, len(partecipanti))):
        i = rnd.choices(range(len(partecipanti)), weights=pesi)[0]
        estratte.append(partecipanti.pop(i))
        pesi.pop(i)
    if dettagli is not None:
        dettagli["estratte"] = list(estratte)
    return estratte + [s for s in inverso if s not in estratte]


def estrai_classe(riserva, regole, rnd):
    """Classe annuale dalla riserva, in proporzione a ciò che resta per fascia e ruolo."""
    richiesti = round(regole.giri_annuali * regole.squadre * regole.candidati_per_scelta)
    rnd.shuffle(riserva)
    classe = riserva[:richiesti]
    del riserva[:len(classe)]
    for g in classe:
        g.imposta_eta(round(rnd.triangular(*regole.eta_classe)))
    return classe, richiesti


def taglia_esuberi(squadra, regole, rnd, liberi):
    """Tagli obbligatori solo se la lega ha un massimo di rosa (oggi nessuno)."""
    if regole.rosa_massima is None:
        return
    # Lascia spazio per i ruoli sotto il minimo (es. un portiere ritirato non sostituito nel draft)
    mancanti = sum(max(0, regole.minimi[r] - squadra.conta(r)) for r in RUOLI)
    while len(squadra.rosa) > regole.rosa_massima - mancanti:
        tagliabili = [g for g in squadra.rosa if squadra.conta(g.ruolo) > regole.minimi[g.ruolo]]
        # Si taglia chi vale meno contando anche quanto resterebbe scoperta la sua posizione
        peggiore = min(tagliabili, key=lambda g: squadra.stima(g, rnd, 0.0) + regole.bonus_posizione
                       * bisogno_posizione(g, squadra.copertura(escluso=g), regole))
        squadra.rosa.remove(peggiore)
        peggiore.squadra = None
        liberi.append(peggiore)


def completa_rose(ordine, regole, liberi, riserva, rnd, contatori):
    """Svincolati, nell'ordine del draft: obbligatori fino ai minimi, poi i club IA puntano a regole.rosa.

    Restituisce gli svincolati rimasti.
    """
    mercato = Candidati(liberi, chiave_candidati(regole))
    firme_libere = Counter()  # firme che non servono a tornare ai minimi

    def sotto_minimo(s):
        return [r for r in RUOLI if s.conta(r) < regole.minimi[r]]

    def puo_firmare(s):
        return regole.limite_svincolati is None or firme_libere[s.numero] < regole.limite_svincolati

    for _ in range(regole.rosa * len(ordine)):
        # Obbligatorio: chi è sotto un minimo di ruolo. Facoltativo, entro il limite: chi è sotto la rosa obiettivo.
        da_completare = [s for s in ordine if sotto_minimo(s) or (len(s.rosa) < regole.rosa and puo_firmare(s))]
        if not da_completare:
            break
        for s in da_completare:
            mancanti = sotto_minimo(s)
            if mancanti:
                ammessi = mancanti
            elif puo_firmare(s):
                ammessi = ruoli_ammessi(s, regole, max(0, regole.rosa - len(s.rosa)))
                firme_libere[s.numero] += 1
            else:
                continue
            disponibili = [g for r in ammessi for g in mercato.migliori(r, 6) if g.id not in s.tagliati]   # LEG167
            if disponibili:
                copertura = s.copertura()
                g = max(disponibili, key=lambda g: punteggio(s, g, regole, rnd, copertura))
                mercato.presi.add(g.id)
                contatori["svincolati"] += 1
            else:
                dalla_riserva = [g for g in riserva if g.ruolo in ammessi]
                if not dalla_riserva:
                    contatori["carenze"] += 1
                    continue
                g = min(dalla_riserva, key=lambda g: g.picco)  # integrazione con il profilo più basso
                riserva.remove(g)
                g.imposta_eta(round(rnd.triangular(*regole.eta_classe)))
                contatori["integrazioni_riserva"] += 1
            g.squadra = s.numero
            s.rosa.append(g)
    contatori["firme_libere_max"] = max(contatori["firme_libere_max"], max(firme_libere.values(), default=0))
    return mercato.rimasti()


# ---------------------------------------------------------------- stagione

def poisson(lam, rnd):
    soglia, k, p = math.exp(-lam), 0, rnd.random()
    while p > soglia:
        k += 1
        p *= rnd.random()
    return k


def dai_mandato(s, sq, regole, dati, rnd):
    """LEG32: il direttore dà il mandato al tecnico; restituisce il tecnico com'è in campo."""
    if not (regole.mandato and s.direttore is not None):
        return sq["allenatore"]
    import motore_partita
    m = dr.proponi_mandato(s, sq, dati, rnd)
    allenatore, esito = motore_partita.applica_mandato(sq["allenatore"], m)
    s.mandati.append((m, esito))
    return allenatore


def statistiche_mandato(squadre, esito, per_id):
    """Richieste e quote accettate per tipo; minuti e titolari giovani nei club con e senza mandato sui giovani."""
    import motore_partita
    richieste, accettate = Counter(), Counter()
    for s in squadre:
        for m, e in s.mandati:
            for k in m.richieste():
                richieste[k] += 1
                accettate[k] += e.get(k, 0.0)
    minuti, giovani, titolari = defaultdict(float), defaultdict(float), Counter()
    possibili = esito["giornate"] * 90
    for gid, p in esito["giocatori"].items():
        i, g = p.get("squadra"), per_id.get(gid)
        if i is None or g is None:
            continue
        minuti[i] += p["minuti"]
        if g.eta <= motore_partita.ETA_GIOVANI:
            giovani[i] += p["minuti"]
            titolari[i] += p["minuti"] >= SOGLIA_TITOLARE * possibili
    gruppi = {True: [], False: []}
    for i, s in enumerate(squadre):
        if minuti[i] and any(g.eta <= motore_partita.ETA_GIOVANI for g in s.rosa):
            con = bool(s.mandati) and s.mandati[-1][1].get("giovani", 0.0) > 0
            gruppi[con].append((giovani[i] / minuti[i], titolari[i]))
    media = lambda xs, k: round(statistics.fmean(x[k] for x in xs), 3) if xs else None
    return {"richieste": richieste, "accettate": accettate, "club": len(squadre),
            "quota_giovani_lega": sum(giovani.values()) / max(1.0, sum(minuti.values())),
            "quota_giovani": {k: media(v, 0) for k, v in gruppi.items()},
            "titolari_giovani": {k: media(v, 1) for k, v in gruppi.items()}}


def statistiche_salute(squadre, esito, salute, per_id):
    """DEC09: infortuni della stagione e segni permanenti dei gravissimi (tolti qui, LEG56)."""
    giocatori = sum(len(s.rosa) for s in squadre)
    infortuni = esito["infortuni"]
    gravita = Counter(x[2] for x in infortuni)
    segni = []
    for i, stato in salute.items():
        if stato.segno and i in per_id:
            per_id[i].declino += stato.segno
            segni.append(stato.segno)
            stato.segno = 0.0
    titolari = [stato.condizione for i, stato in salute.items()
                if esito["giocatori"].get(i, {}).get("minuti", 0) >= 0.7 * 90 * esito["giornate"]]
    return {"per_giocatore": len(infortuni) / giocatori, "indisponibili": esito["indisponibili"],
            "gravi": (gravita["grave"] + gravita["gravissima"]) / max(1, len(infortuni)),
            "gravissimi": gravita["gravissima"], "in_partita": sum(x[4] != "allenamento" for x in infortuni)
            / max(1, len(infortuni)), "segno": statistics.fmean(segni) if segni else None,
            "condizione_titolari": statistics.fmean(titolari) if titolari else None}


def statistiche_staff(squadre, esito, salute):
    """LEG84-LEG86: per club valori dello staff, infortuni e giornate perse nella stagione."""
    out = {}
    for i, s in enumerate(squadre):
        mie = [x for x in esito["infortuni"] if x[1] == i]
        out[s.numero] = {"staff": staff.profilo(s), "indice": staff.indice_club(s), "infortuni": len(mie),
                         "giornate": sum(x[3] for x in mie), "giocatori": len(s.rosa),
                         "tecnico": s.tecnico.indice if s.tecnico else None}
    return out


def statistiche_osservatori(squadre):
    """LEG96-LEG100: per club osservatore, analista e incertezza media delle stime sui giocatori degli altri club e
    sui giovani (deviazione dell'errore secondo la conoscenza)."""
    altri = [g for s in squadre for g in s.rosa]
    out = {}
    for s in squadre:
        o, a = s.osservatore, s.analista
        fuori = [g for g in altri if g.squadra != s.numero]
        giovani = [g for g in fuori if g.eta < cn.ETA_PICCO]
        out[s.numero] = {"attuale": o.valori["attuale"] if o else None, "sviluppo": o.valori["sviluppo"] if o else None,
                         "analisi": a.valori["analisi"] if a else None,
                         "incertezza": statistics.fmean(s.conoscenza.deviazione(g) for g in fuori),
                         "incertezza_giovani": statistics.fmean(s.conoscenza.deviazione(g) for g in giovani)
                         if giovani else None,
                         "tecnico": s.tecnico.indice if s.tecnico else None,
                         "competenza": s.direttore.competenza if s.direttore else None}
    return out


def statistiche_allenamento(squadre, esito, fattori, imparate):
    """LEG90: per misurare l'allenamento. Per ogni giocatore in rosa: club, età, margine di crescita, se titolare,
    sviluppo e insegnamento del tecnico, piano, moltiplicatori; più le posizioni imparate."""
    titolari = {i for i, p in esito["giocatori"].items() if p["minuti"] >= SOGLIA_TITOLARE * esito["giornate"] * 90}
    righe = []
    for i, s in enumerate(squadre):
        c = esito["allenatori"][i].comp
        for g in s.rosa:
            p = s.piani.get(g.id)
            righe.append((s.numero, g.eta, g.deficit, g.id in titolari, c["sviluppo"], c["ins_tecnico"],
                          p["tipo"] if p else None, *fattori.get(g.id, (1.0, 1.0)), g.valore))
    return {"giocatori": righe, "imparate": len(imparate)}


def statistiche_intesa(squadre, esito, stato, forze, dati=None):
    """LEG73: per ogni club a fine stagione intesa media tra gli 11 più impiegati, loro familiarità, forza della
    rosa e posizione; per misurare quanto vale l'intesa a parità di forza. LEG104: con dati anche l'adesione di
    stile dei giocatori di movimento tra gli 11 con il tecnico del club nella loro posizione, con le tendenze
    adattate e con quelle di partenza, e lo spostamento massimo medio delle tendenze."""
    import motore_partita
    ordine = esito["classifica"]
    out = []
    caso = random.Random(0)
    for i, s in enumerate(squadre):
        minuti = esito["giocatori"]
        ids = sorted((g.id for g in s.rosa), key=lambda x: -minuti.get(x, {}).get("minuti", 0))[:11]
        coppie = [stato.coppia(a, b) for k, a in enumerate(ids) for b in ids[k + 1:]]
        fam = [stato.familiarita.get(x, intesa_.BASE) for x in ids]
        voce = {"intesa": statistics.fmean(coppie) if coppie else intesa_.BASE,
                "familiarita": statistics.fmean(fam) if fam else intesa_.BASE,
                "forza": forze[s.numero], "pos": ordine.index(i) + 1,
                "tecnico": s.tecnico.id if s.tecnico is not None else None}
        if dati is not None and s.tecnico is not None:
            a = motore_partita.allenatore_di(s.tecnico, dati, caso)
            con, senza, sp = [], [], []
            for x in ids:
                sc = dati.schede.get(x)
                if sc is None or sc.posizione == "POR":
                    continue
                sposta = stato.tendenze(x)
                f = stato.familiarita.get(x, intesa_.BASE)
                for lista, spo in ((con, sposta), (senza, None)):
                    ad = motore_partita.adesione(sc, sc.posizione, None, a, dati, spo)
                    lista.append(stato.adesione(ad, 0.0, x, f))
                sp.append(max((abs(v) for v in (sposta or {}).values()), default=0.0))
            if con:
                voce.update(stile=statistics.fmean(con), stile_base=statistics.fmean(senza),
                            spostamento=statistics.fmean(sp))
        out.append(voce)
    return out


def statistiche_competizioni(squadre, esito):
    """DEC12: squalifiche della stagione, coppa (posizione in campionato di vincitrice e finalista, rigori) e
    premi di fiducia per i club (LEG61)."""
    n, s = len(squadre), esito["sanzioni"]
    out = {"squalifiche": s["squalifiche"] / n, "giornate_squalifica": s["giornate"] / n,
           "rossi_diretti": s["rossi_diretti"], "per_gialli": s["per_gialli"] / n, "premi": {}}
    c = esito.get("coppa")
    if c and c["vincitore"] is not None:
        partite = [p for t in c["turni"] for p in t["partite"]]
        out["vincitore"] = esito["classifica"].index(c["vincitore"]) + 1
        out["finalista"] = esito["classifica"].index(c["finalista"]) + 1
        out["rigori"] = sum(p["rigori"] is not None for p in partite) / len(partite)
        out["supplementari"] = sum(bool(p.get("dts")) for p in partite) / len(partite)
        out["sorprese"] = sum(esito["classifica"].index(p["passa"]) > esito["classifica"].index(
            p["ospite"] if p["passa"] == p["casa"] else p["casa"]) for p in partite) / len(partite)
        out["premi"] = {squadre[c["vincitore"]].numero: dr.PREMIO_COPPA[0],
                        squadre[c["finalista"]].numero: dr.PREMIO_COPPA[1]}
    out["premi_coppa"] = dict(out["premi"])
    p = esito.get("playoff")
    out["premi_playoff"] = {}
    if p and p["vincitore"] is not None:   # LEG129: anche i playoff portano fiducia
        out["playoff_campione"] = esito["classifica"].index(p["vincitore"]) + 1
        out["playoff_finalista"] = esito["classifica"].index(p["finalista"]) + 1
        out["premi_playoff"] = {squadre[p["vincitore"]].numero: dr.PREMIO_PLAYOFF[0],
                                squadre[p["finalista"]].numero: dr.PREMIO_PLAYOFF[1]}
        for numero, premio in out["premi_playoff"].items():
            out["premi"][numero] = out["premi"].get(numero, 0) + premio
    return out


def gioca_stagione(squadre, rnd, regole=None, dati=None, a_meta=None, salute=None, coppa=None, squalifiche=None,
                   intesa=None, scambi_meta=None, dopo_giornata=None):
    """Doppio girone. Restituisce le squadre in ordine di classifica, le forze delle rose (senza il tecnico)
    e le prestazioni dei giocatori ({id: minuti, voti, gol, assist}).

    Con il motore partita (regole.motore e dati caricati) ogni partita è giocata possesso per possesso.
    Senza: la forza è quella della rosa più l'effetto segnaposto del tecnico, gol di Poisson, prestazioni None.
    a_meta(classifica parziale): dopo il girone d'andata; restituisce le squadre che hanno cambiato tecnico.
    salute: {id: motore_partita.Salute} della carriera (DEC09), aggiornato sul posto; None = senza infortuni.
    coppa: indici della classifica della stagione prima ([] = sorteggio), None = senza coppa (DEC12).
    squalifiche: quelle non ancora scontate della carriera, aggiornate sul posto (LEG65).
    intesa: intesa.StatoIntesa della carriera, aggiornata sul posto (LEG68-LEG72); None = senza.
    scambi_meta(classifica parziale): finestra di metà stagione (LEG93); restituisce le squadre con la rosa cambiata.
    dopo_giornata(giocate, totale): il mercato durante la stagione (LEG168-LEG170), solo con il motore; come scambi_meta.
    """
    rose = {s.numero: s.forza() for s in squadre}
    if dati is not None and regole is not None and regole.motore:
        import motore_partita
        per_motore = [motore_partita.squadra_per_motore(s, dati, rnd) for s in squadre]
        indice = {s.numero: i for i, s in enumerate(squadre)}
        for s, sq in zip(squadre, per_motore):
            s.mandati = []
            sq["allenatore"] = dai_mandato(s, sq, regole, dati, rnd)
            sq["staff"] = staff.profilo(s)   # LEG84-LEG85; None senza staff medico
            sq["competenza"] = s.direttore.competenza if s.direttore else 50.0   # LEG117, LEG119
            sq["obiettivo"] = s.direttore.obiettivo if s.direttore else None

        def cambi(parziale):
            cambiate = a_meta([squadre[i] for i in parziale])
            nuovi = {}
            for s in cambiate:
                sq = per_motore[indice[s.numero]]
                sq["allenatore"] = motore_partita.allenatore_di(s.tecnico, dati, rnd)
                nuovi[indice[s.numero]] = dai_mandato(s, sq, regole, dati, rnd)
            return nuovi

        def rose_meta(parziale):
            return {indice[s.numero]: motore_partita.rosa_per_motore(s, dati)
                    for s in scambi_meta([squadre[i] for i in parziale])}

        def rose_giornata(giocate, totale):
            return {indice[s.numero]: motore_partita.rosa_per_motore(s, dati) for s in dopo_giornata(giocate, totale)}

        esito = motore_partita.gioca_campionato(per_motore, dati, rnd, a_meta=cambi if a_meta else None,
                                                dopo_giornata=rose_giornata if dopo_giornata else None,
                                                salute=salute, coppa=coppa, squalifiche=squalifiche,
                                                intesa=intesa, rose_meta=rose_meta if scambi_meta else None,
                                                playoff=regole.playoff)
        return [squadre[i] for i in esito["classifica"]], rose, esito
    forze = {s.numero: rose[s.numero] + (effetto_tecnico(s, regole) if regole else 0.0) for s in squadre}
    punti, differenza = Counter(), Counter()
    if a_meta is None and scambi_meta is None:
        partite = [(c, o) for c in squadre for o in squadre if c is not o]
    else:  # andata e ritorno, con il punto di metà stagione
        andata = [(c, o) for i, c in enumerate(squadre) for o in squadre[i + 1:]]
        partite = andata + [None] + [(o, c) for c, o in andata]
    for coppia in partite:
        if coppia is None:
            spareggio = {s.numero: rnd.random() for s in squadre}
            parziale = sorted(squadre, key=lambda s: (-punti[s.numero], -differenza[s.numero], spareggio[s.numero]))
            for s in (a_meta(parziale) if a_meta else []):
                forze[s.numero] = rose[s.numero] + effetto_tecnico(s, regole)
            for s in (scambi_meta(parziale) if scambi_meta else []):
                rose[s.numero] = s.forza()
                forze[s.numero] = rose[s.numero] + (effetto_tecnico(s, regole) if regole else 0.0)
            continue
        casa, ospite = coppia
        scarto = 0.07 * (forze[casa.numero] - forze[ospite.numero])
        gol_casa = poisson(1.35 * math.exp(scarto + 0.12), rnd)
        gol_ospite = poisson(1.35 * math.exp(-scarto - 0.12), rnd)
        differenza[casa.numero] += gol_casa - gol_ospite
        differenza[ospite.numero] += gol_ospite - gol_casa
        if gol_casa > gol_ospite:
            punti[casa.numero] += 3
        elif gol_casa < gol_ospite:
            punti[ospite.numero] += 3
        else:
            punti[casa.numero] += 1
            punti[ospite.numero] += 1
    spareggio = {s.numero: rnd.random() for s in squadre}
    classifica = sorted(squadre, key=lambda s: (-punti[s.numero], -differenza[s.numero], spareggio[s.numero]))
    return classifica, rose, None


SOGLIA_TITOLARE = 0.5     # quota dei minuti possibili oltre la quale la stagione conta da titolare
MINUTI_PER_IL_VOTO = 900  # sotto questi minuti il rendimento della stagione è neutro


def prestazioni_stagione(esito, giocatori_per_id):
    """Dal motore partita: titolari (minuti) e rendimento della stagione.

    Rendimento = voto medio rispetto ai pari ruolo, al netto della forza della squadra: in ogni macro-ruolo il voto
    si spiega con il valore del giocatore e con i punti a partita della sua squadra, e si toglie solo la parte dovuta
    alla squadra. Così chi gioca bene in una squadra debole cresce come chi gioca bene in una forte, e i risultati
    non diventano un vantaggio di crescita per chi vince già.
    """
    possibili = esito["giornate"] * 90
    titolari = {i for i, p in esito["giocatori"].items() if p["minuti"] >= SOGLIA_TITOLARE * possibili}
    medie = defaultdict(list)
    for i, p in esito["giocatori"].items():
        if p["minuti"] >= MINUTI_PER_IL_VOTO and p["voti"] and i in giocatori_per_id and p.get("squadra") is not None:
            g = giocatori_per_id[i]
            ppg = esito["punti"][p["squadra"]] / esito["giornate"]
            medie[g.ruolo].append((i, statistics.fmean(p["voti"]), g.valore, ppg))
    rendimenti = {}
    for gruppo in medie.values():
        if len(gruppo) < 3:
            continue
        b = effetto_squadra(gruppo) if len(gruppo) >= 6 else 0.0
        media_ppg = statistics.fmean(x[3] for x in gruppo)
        netti = [v - b * (ppg - media_ppg) for _, v, _, ppg in gruppo]
        m = statistics.fmean(netti)
        sd = statistics.pstdev(netti) or 1.0
        for (i, *_), v in zip(gruppo, netti):
            rendimenti[i] = max(-2.5, min(2.5, (v - m) / sd))
    return titolari, rendimenti


def effetto_squadra(gruppo):
    """Coefficiente dei punti a partita della squadra nella regressione voto ~ valore + punti a partita."""
    mv = statistics.fmean(x[1] for x in gruppo)
    mx = statistics.fmean(x[2] for x in gruppo)
    my = statistics.fmean(x[3] for x in gruppo)
    sxx = sum((x[2] - mx) ** 2 for x in gruppo)
    syy = sum((x[3] - my) ** 2 for x in gruppo)
    sxy = sum((x[2] - mx) * (x[3] - my) for x in gruppo)
    sxv = sum((x[2] - mx) * (x[1] - mv) for x in gruppo)
    syv = sum((x[3] - my) * (x[1] - mv) for x in gruppo)
    det = sxx * syy - sxy ** 2
    return (sxx * syv - sxy * sxv) / det if det > 1e-9 else 0.0


def invecchia(giocatori, titolari, rnd, rendimenti=None, fattori=None):
    """Fine stagione: crescita e declino secondo minutaggio e rendimento, età, forma, ritiri.

    rendimenti: voto della stagione standardizzato (motore partita); chi ha giocato poco vale 0.
    Senza motore (None) il rendimento è un numero casuale.
    fattori: {id: (moltiplicatore della crescita, del declino)} dell'allenamento (LEG87-LEG88); None = senza.
    """
    ritirati = []
    for g in giocatori:
        minutaggio = "titolare" if g.id in titolari else "riserva" if g.squadra is not None else "svincolato"
        rendimento = rendimenti.get(g.id, 0.0) if rendimenti is not None else rnd.gauss(0, 1)
        crescita_, declino_ = fattori.get(g.id, (1.0, 1.0)) if fattori else (1.0, 1.0)
        g.stagioni_in_rosa += g.squadra is not None
        g.stagioni_titolare += minutaggio == "titolare"
        g.eta += 1
        if g.deficit > 0 and g.eta <= ULTIMA_ETA_CRESCITA:
            crescita = (CRESCITA_ANNUA * MINUTAGGIO_CRESCITA[minutaggio] * max(0.0, 1 + PESO_RENDIMENTO * rendimento)
                        * crescita_)
            g.deficit = max(0.0, g.deficit - crescita)
        g.declino += (declino_annuo(g.eta - g.scarto_eta) * MINUTAGGIO_DECLINO[minutaggio]
                      * max(0.0, 1 - PESO_RENDIMENTO * rendimento) * declino_)
        g.deviazione = max(-4.0, min(4.0, g.deviazione + rnd.gauss(0, 1)))
        eta = g.eta - g.scarto_eta
        if eta >= ETA_MASSIMA or rnd.random() < RITIRO.get(eta, 0.0):
            g.ritirato = True
            ritirati.append(g)
    return ritirati


def controlla(squadre, regole, ritirati_ids):
    problemi = []
    visti = Counter(g.id for s in squadre for g in s.rosa)
    problemi += [f"{i} in più rose" for i, n in visti.items() if n > 1]
    for s in squadre:
        if len(s.rosa) < regole.rosa_minima or (regole.rosa_massima is not None and len(s.rosa) > regole.rosa_massima):
            problemi.append(f"squadra {s.numero}: {len(s.rosa)} giocatori")
        for r in RUOLI:
            if s.conta(r) < regole.minimi[r]:
                problemi.append(f"squadra {s.numero}: {s.conta(r)} {r}")
        problemi += [f"{g.id} ritirato in rosa" for g in s.rosa if g.id in ritirati_ids]
    return problemi


# ---------------------------------------------------------------- carriera

PESO_OSSERVATORI = 6.0  # interesse in più per uno svincolato della posizione che manca, con competenza 100


PESO_SPECIALITA = 2.0   # interesse in più per uno svincolato del reparto dell'osservatore, con competenza 100


def priorita_osservatori(squadre, regole):
    """LEG46: il direttore competente manda gli osservatori sulle posizioni che gli mancano e, un poco, nel reparto
    che il suo capo osservatore conosce meglio (LEG100)."""
    coperture = {s.numero: s.copertura() for s in squadre}

    def priorita(s, g):
        if s.direttore is None:
            return cn.pubblico(g)
        bisogno = bisogno_posizione(g, coperture[s.numero], regole)
        o = getattr(s, "osservatore", None)
        specialita = 1.0 if o is not None and o.specialita == g.ruolo else 0.0
        return cn.pubblico(g) + s.direttore.quota * (PESO_OSSERVATORI * bisogno + PESO_SPECIALITA * specialita)
    return priorita


def carriera(catalogo, regole, seme, catalogo_tecnici, dati=None):
    rnd = random.Random(seme)
    giocatori = crea_giocatori(catalogo, rnd)
    per_id = {g.id: g for g in giocatori}
    bacino, riserva = estrai_bacino(giocatori, regole, rnd)
    squadre = [Squadra(numero=i, peso_futuro=rnd.uniform(0.2, 0.8)) for i in range(regole.squadre)]
    if regole.direttori:
        for s in squadre:
            s.direttore = dr.nuovo(rnd, regole.livello_ia, orizzonte=s.peso_futuro)
    if regole.conoscenza:   # gli osservatori lavorano dopo la scelta dello staff (LEG96)
        cn.prepara(giocatori, squadre, bacino, rnd, osserva=False)
    # LEG110: cassa uguale per tutti; i tecnici e lo staff si pagano dalla cassa (LEG113)
    cassa_.ATTIVA = regole.cassa and regole.mercato
    tattica.ATTIVA = regole.tattica
    global DOPPI_RUOLI
    DOPPI_RUOLI = regole.doppi_ruoli
    cassa_.RIFERIMENTO["tecnici"] = statistics.fmean(t["indice"] for t in catalogo_tecnici)
    cassa_.imposta_scala(regole.margine_tetto)   # cassa più grande con il tetto Largo o senza tetto
    cassa_.inizia(squadre)
    # LEG05: i tecnici si scelgono prima del draft, in ordine inverso al primo giro dei giocatori
    tecnici = tecnici_iniziali(catalogo_tecnici, riserva, regole, rnd)
    ordine = list(squadre)
    rnd.shuffle(ordine)
    assert assumi(ordine[::-1], tecnici, regole, rnd), "tecnici insufficienti per il draft iniziale"
    # LEG86: lo staff medico si sceglie dopo il tecnico, nello stesso ordine; generatore a parte
    caso_staff = random.Random(seme * 7919 + 17)
    con_allenamento = regole.allenamento and regole.motore and dati is not None   # LEG87-LEG90
    caso_allenamento = random.Random(seme * 104729 + 29)
    mercato_staff = None
    if regole.staff_medico and regole.salute and regole.motore and dati is not None:
        ruoli = staff.RUOLI if regole.osservatori else staff.MEDICI
        mercato_staff = staff.crea(len(squadre), caso_staff, ruoli)
        staff.iniziali(ordine[::-1], mercato_staff, caso_staff, ruoli)
    if regole.conoscenza:
        cn.osservatori_iniziali(squadre, bacino)
    liberi, prime_scelte = draft_iniziale(squadre, bacino, regole, rnd, ordine)
    if regole.mercato:
        mercato.contratti_iniziali(squadre, rnd)
    # LEG91-LEG94: scambi tra club del computer in estate e a metà stagione, scelte del prossimo draft
    con_scambi = regole.mercato and regole.scambi_computer
    valore_tetto = scambi.tetto_corrente(squadre, regole.margine_tetto) if regole.mercato else math.inf
    for s in squadre:
        s.scelte = scambi.nuove_scelte(s.numero, regole.giri_annuali, 1)   # LEG161
    avido = next(s for s in squadre if s.numero == regole.scambi_avido) if regole.scambi_avido is not None else None
    esclusi_scambi = {avido.numero} if avido is not None else set()
    finestra_meta = {}
    storico_esoneri = Counter()
    contatori = Counter()
    ritirati_ids = set()
    iniziali = {g.id for s in squadre for g in s.rosa}
    risultato = {
        "prime_scelte": prime_scelte,
        "posizioni": {s.numero: s.posizione_iniziale for s in squadre},
        "forza_iniziale": {s.numero: s.forza() for s in squadre},
        "s_iniziali": {s.numero: sum(1 for g in s.rosa if g.fascia == "S") for s in squadre},
        "tecnico_iniziale": {s.numero: (s.tecnico.indice, s.tecnico.fascia) for s in squadre},
        "tecnici_liberi_iniziali": sum(t.stato == "libero" for t in tecnici),
        "problemi": controlla(squadre, regole, ritirati_ids),
        "stagioni": [],
    }
    def a_meta(parziale):
        """LEG33: dopo il girone d'andata i direttori impazienti molto sotto l'obiettivo cambiano tecnico."""
        cambiate = []
        for posizione, s in enumerate(parziale, start=1):
            if s.tecnico and dr.cambia_tecnico_meta(s, posizione) and puo_esonerare(s, tecnici):
                libera_tecnico(s)
                if assumi([s], tecnici, regole, rnd):
                    cambiate.append(s)
        contatori["esoneri_meta"] += len(cambiate)
        return cambiate

    def scambi_meta(parziale):
        """LEG93: finestra di metà stagione; chi ha firmato o è arrivato in estate ora si può scambiare."""
        for s in squadre:
            for g in s.rosa:
                g.bloccato = False
        prima = {s.numero: [g.id for g in s.rosa] for s in squadre}
        scambi.prevedi(squadre, parziale, esclusi_scambi)
        scambi.prepara_inserimento(squadre, intesa_inserimento, 0.5)   # LEG103: resta mezza stagione
        if salute:
            scambi.segna_assenze(squadre, salute, len(squadre) - 1)
        finestra_meta["computer"] = scambi.tra_computer(squadre, valore_tetto, rnd, scambi.PROPOSTE_META,
                                                        esclusi_scambi)
        if avido is not None:
            finestra_meta["avido"] = scambi.avido(avido, squadre, valore_tetto, regole, rnd,
                                                  massimo=scambi.PROPOSTE_META)
        scambi.azzera_assenze(squadre)
        return [s for s in squadre if [g.id for g in s.rosa] != prima[s.numero]]

    def in_stagione(giocate, totale):
        """LEG168-LEG170: dopo ogni giornata scambi tra club del computer (nell'andata) e sostituti degli infortunati."""
        prima = {s.numero: {g.id for g in s.rosa} for s in squadre}
        if giocate < totale // 2:
            finestra_andata["fatti"] += scambi.giornata_in_stagione(squadre, valore_tetto, rnd, finestra_andata["f"],
                                                                    salute, totale - giocate, esclusi_scambi)
        if mercato.aperto(giocate, totale):
            finestra_andata["firme"] += mercato.sostituti(squadre, liberi, valore_tetto, salute or {}, rnd,
                                                          lambda s, g: s.stima_attuale(g, rnd), chiave_candidati(regole),
                                                          esclusi_scambi)
        return [s for s in squadre if {g.id for g in s.rosa} != prima[s.numero]]

    finestra_andata = {}
    salute = {} if (regole.salute and regole.motore and dati is not None) else None
    squalifiche = {}            # DEC12: le squalifiche non scontate passano alla stagione dopo (LEG65)
    stato_intesa = (intesa_.StatoIntesa({g["id"]: g.get("nazione_principale") for g in catalogo})
                    if (regole.intesa and regole.motore and dati is not None) else None)   # LEG68-LEG72
    import motore_partita as _mp
    _mp.DETTAGLI_SALUTE = regole.dettagli_salute   # LEG105-LEG108 (prove senza)
    if stato_intesa is not None and not regole.adattamento:   # prove senza LEG101-LEG102
        stato_intesa.adatta = stato_intesa.scelta = False
    intesa_inserimento = stato_intesa if regole.adattamento else None   # LEG103
    ordine_coppa = [] if (regole.coppa and regole.motore and dati is not None) else None  # prima stagione: sorteggio
    for numero_stagione in range(1, regole.stagioni + 1):
        cassa_.paga(squadre)   # LEG113: stipendi della stagione di tecnico e staff
        if salute:
            import motore_partita
            motore_partita.pausa_estiva(salute)
        if regole.direttori:
            dr.fissa_obiettivi(squadre, lambda s: s.forza() + effetto_tecnico(s, regole))
            direttori = {s.numero: (s.direttore.orizzonte, s.direttore.competenza, s.direttore.pazienza,
                                    s.direttore.stagioni)
                         for s in squadre}
            esoneri_meta = contatori["esoneri_meta"]
        if con_allenamento:
            for s in squadre:
                allenamento.scegli(s, caso_allenamento)
        finestra_meta.clear()
        finestra_andata.update(fatti=[], firme=[])
        aperta = con_scambi and regole.mercato_in_stagione and regole.motore and dati is not None
        if aperta:   # LEG168
            finestra_andata["f"] = scambi.apri_andata(squadre, intesa_inserimento, salute,
                                                      2 * (len(squadre) - 1 + len(squadre) % 2), numero_stagione == 1,
                                                      esclusi_scambi)
            if avido is not None:
                finestra_andata["avido"] = scambi.avido(avido, squadre, valore_tetto, regole, rnd)
        classifica, forze, esito = gioca_stagione(squadre, rnd, regole, dati,
                                                  dopo_giornata=in_stagione if aperta else None,
                                                  a_meta=a_meta if regole.direttori else None, salute=salute,
                                                  coppa=ordine_coppa, squalifiche=squalifiche, intesa=stato_intesa,
                                                  scambi_meta=scambi_meta if con_scambi else None)
        if ordine_coppa is not None:
            ordine_coppa = [squadre.index(s) for s in classifica]
        stagione = {
            "classifica": [s.numero for s in classifica],
            # LEG129: con i playoff il campione è chi li vince
            "campione": (squadre[esito["playoff"]["vincitore"]].numero if esito is not None and esito.get("playoff")
                         else classifica[0].numero),
            "forza_media": statistics.fmean(forze.values()),
            "forza_max": max(forze.values()), "forza_min": min(forze.values()),
            "eta_media": statistics.fmean(g.eta for s in squadre for g in s.rosa),
            "dal_draft_iniziale": sum(g.id in iniziali for s in squadre for g in s.rosa) / sum(len(s.rosa) for s in squadre),
            "forza_dev": statistics.pstdev(forze.values()),
            "forza_club": {s.numero: forze[s.numero] - statistics.fmean(forze.values()) for s in squadre},
            "moduli": Counter(s.modulo for s in squadre),
            "in_posizione": statistics.fmean(s.in_posizione for s in squadre) / 11,
        }
        if regole.direttori:
            stagione["direttori"] = direttori
            stagione["esoneri_meta"] = contatori["esoneri_meta"] - esoneri_meta
        if con_scambi:
            stagione["scambi_computer"] = {"meta": statistiche_scambi(finestra_meta.get("computer", []), squadre)}
            if aperta:
                stagione["scambi_computer"]["andata"] = statistiche_scambi(finestra_andata["fatti"], squadre)
                stagione["sostituti"] = [(s.numero, g.valore - x.valore, g.stipendio) for s, g, x in finestra_andata["firme"]]
                if avido is not None:
                    stagione["scambi_andata"] = finestra_andata["avido"]
            if "avido" in finestra_meta:
                stagione["scambi_meta"] = finestra_meta["avido"]
        if esito is not None and regole.direttori:
            stagione["mandato"] = statistiche_mandato(squadre, esito, per_id)
        if esito is not None and salute is not None:
            stagione["salute"] = statistiche_salute(squadre, esito, salute, per_id)
            if mercato_staff is not None:
                stagione["staff"] = statistiche_staff(squadre, esito, salute)
        if regole.conoscenza:
            stagione["osservatori"] = statistiche_osservatori(squadre)
        if esito is not None:
            stagione["competizioni"] = statistiche_competizioni(squadre, esito)
        if esito is not None and stato_intesa is not None:
            stagione["intesa"] = statistiche_intesa(squadre, esito, stato_intesa, forze, dati)
        # Fine stagione: età e ritiri (in rosa e tra gli svincolati)
        if esito is not None:
            titolari, rendimenti = prestazioni_stagione(esito, per_id)
            partite = esito["giornate"] * len(squadre) / 2
            stagione["gol_partita"] = sum(p["gol"] for p in esito["giocatori"].values()) / partite
            stagione["titolari_motore"] = len(titolari) / len(squadre)
            stagione["emergenze"] = esito.get("emergenze", 0)
            stagione["intensita"] = esito.get("intensita")   # LEG107: scelta di ogni club nel ritorno
        else:
            titolari, rendimenti = set().union(*(s.titolari for s in squadre)), None
        if regole.conoscenza:
            cn.fine_stagione(squadre, [per_id[i] for i in titolari if i in per_id], per_id)
        fattori = None
        if con_allenamento and esito is not None:
            fattori, imparate = allenamento.fine_stagione(squadre, esito, per_id)
            stagione["allenamento"] = statistiche_allenamento(squadre, esito, fattori, imparate)
        ritirati_ora = invecchia([g for s in squadre for g in s.rosa] + liberi, titolari, rnd, rendimenti, fattori)
        if stato_intesa is not None:
            stato_intesa.dimentica(g.id for g in ritirati_ora)
        for g in ritirati_ora:
            ritirati_ids.add(g.id)
            if g.squadra is not None:
                next(s for s in squadre if s.numero == g.squadra).rosa.remove(g)
                g.squadra = None
        liberi = [g for g in liberi if not g.ritirato]
        stagione["ritiri"] = len(ritirati_ids)
        stagione["ex_calciatori_entrati"] = 0
        if cassa_.ATTIVA:
            stagione["cassa"] = statistiche_cassa(squadre)
        if esito is not None and esito.get("tattica"):   # LEG116-LEG119
            stagione["tattica"] = {**esito["tattica"], "punti": esito["punti"], "numeri": [s.numero for s in squadre]}
        cassa_.estate(squadre)   # LEG110: entrata e contratti di tecnico e staff con una stagione in meno
        if not fine_stagione_tecnici(squadre, classifica, tecnici, riserva, ritirati_ora, regole, rnd,
                                     stagione, storico_esoneri,
                                     premi=stagione["competizioni"]["premi"] if esito is not None else None):
            stagione["problemi"] = ["squadra senza tecnico"]
        if mercato_staff is not None:
            staff.fine_stagione(squadre, classifica, mercato_staff, caso_staff)

        # Contratti in scadenza (DEC11): opzione e prelazione sugli esordienti, gli altri diventano svincolati
        prima_mercato = Counter(contatori)
        if regole.mercato:
            for g in liberi:
                mercato.libera(g)
            valore_tetto = mercato.tetto(squadre, regole.margine_tetto)
            competenza = lambda s: s.direttore.competenza if s.direttore else 50.0
            mercato.scadenze(squadre, liberi, valore_tetto, regole, contatori, rnd, competenza)
            if regole.anticipati:   # LEG127
                mercato.rinnovi_anticipati(squadre, valore_tetto, rnd, contatori, competenza)

        # Draft annuale
        ordine = ordine_annuale(classifica, regole, rnd)
        classe, richiesti = estrai_classe(riserva, regole, rnd)
        stagione["classe_richiesta"], stagione["classe"] = richiesti, len(classe)
        stagione["classe_fasce"] = Counter(g.fascia for g in classe)
        if regole.conoscenza:
            cn.osservatori(squadre, classe, liberi, priorita_osservatori(squadre, regole))
        candidati = Candidati(classe, chiave_candidati(regole))
        scelte = 0
        proprietario = scambi.proprietari(squadre, numero_stagione)   # LEG94: chi possiede la scelta la usa
        stagione["scelte_scambiate"] = sum(o != s.numero for (o, _), s in proprietario.items())
        if regole.conoscenza:   # LEG177
            cn.provini(squadre, classe, [proprietario.get((s.numero, giro), s).numero
                                         for giro in range(1, regole.giri_annuali + 1) for s in ordine],
                       len(squadre), priorita_osservatori(squadre, regole))
        for giro in range(1, regole.giri_annuali + 1):
            for s in ordine:
                chi = proprietario.get((s.numero, giro), s)
                g = scelta(chi, candidati, regole, rnd)
                if g:
                    scelte += 1
                    if regole.mercato:
                        mercato.contratto_esordiente(g, chi, scelte, regole.giri_annuali * len(ordine))
        stagione["scelte"] = scelte
        liberi += candidati.rimasti()
        scambi.rinnova_scelte(squadre, regole.giri_annuali, numero_stagione)
        scambi.prepara_inserimento(squadre, intesa_inserimento)   # LEG103: per scambi e svincolati
        if con_scambi:   # LEG91: finestra degli scambi tra i club del computer
            scambi.prevedi(squadre, senza=esclusi_scambi)
            fatti = scambi.tra_computer(squadre, valore_tetto, rnd, esclusi=esclusi_scambi)
            stagione["scambi_computer"]["estate"] = statistiche_scambi(fatti, squadre)
        if regole.mercato and avido is not None:  # finestra degli scambi (LEG78, prova LEG81)
            scambi.prevedi(squadre, senza=esclusi_scambi)
            stagione["scambi"] = scambi.avido(avido, squadre, valore_tetto, regole, rnd)
        if regole.mercato:
            liberi = mercato.mercato_svincolati(
                squadre, liberi, valore_tetto, regole, rnd, contatori, bisogno_posizione,
                valuta=(lambda s, g: s.stima_attuale(g, rnd)) if regole.conoscenza else None,
                chiave=chiave_candidati(regole))
        for s in squadre:
            taglia_esuberi(s, regole, rnd, liberi)
        prima = Counter(contatori)
        liberi = completa_rose(ordine, regole, liberi, riserva, rnd, contatori)
        for chiave in ("svincolati", "integrazioni_riserva", "carenze"):
            stagione[chiave] = contatori[chiave] - prima[chiave]
        if regole.mercato:
            mercato.completa_contratti(squadre)
            stagione["mercato"] = {**mercato.riepilogo(squadre, valore_tetto),
                                   **{k: contatori[k] - prima_mercato[k] for k in
                                      ("scaduti", "opzioni", "prelazioni", "rinnovi_scadenza", "rinnovi",
                                       "cambi_forti", "firme_mercato", "tagli", "anticipati")}}
        stagione["riserva"] = Counter(g.fascia for g in riserva)
        stagione["liberi"] = len(liberi)
        stagione["firme_libere_max"] = contatori.pop("firme_libere_max", 0)
        dimensioni = [len(s.rosa) for s in squadre]
        stagione["rosa_media"] = statistics.fmean(dimensioni)
        stagione["rosa_min"], stagione["rosa_max"] = min(dimensioni), max(dimensioni)
        stagione["problemi"] = stagione.get("problemi", []) + controlla(squadre, regole, ritirati_ids)
        risultato["stagioni"].append(stagione)
    return risultato


def statistiche_cassa(squadre):
    """LEG115: cassa a fine stagione e movimenti dall'ultima estate (entrata, stipendi, uscite, cartellini)."""
    voci = Counter()
    for s in squadre:
        for voce, importo in getattr(s, "movimenti", []):
            chiave = ("entrata" if voce.startswith("Entrata") else "stipendi" if voce.startswith("Stipendi")
                      else "meta_stipendio" if voce.startswith("Metà") else "cartellini" if voce.startswith("Cartellin")
                      else "uscite")
            voci[chiave] += importo
    n = len(squadre)
    return {"media": statistics.fmean(cassa_.cassa(s) for s in squadre),
            "minima": min(cassa_.cassa(s) for s in squadre), "massima": max(cassa_.cassa(s) for s in squadre),
            "tecnico": statistics.fmean(getattr(s.tecnico, "stipendio", 0.0) for s in squadre if s.tecnico) if any(s.tecnico for s in squadre) else 0.0,
            "staff": statistics.fmean(sum(getattr(p, "stipendio", 0.0) for p in cassa_.persone(s) if p is not s.tecnico)
                                      for s in squadre),
            "senza_tecnico": sum(s.tecnico is None for s in squadre),
            "indice_tecnici": statistics.fmean(s.tecnico.indice if s.tecnico else INDICE_SENZA_TECNICO for s in squadre),
            "voci": {k: v / n for k, v in voci.items()},
            "cartellini_spesi": sum(-v for s in squadre for voce, v in getattr(s, "movimenti", [])
                                    if voce.startswith("Cartellin") and v < 0) / n,
            "per_club": {s.numero: (cassa_.cassa(s), getattr(s.tecnico, "stipendio", 0.0) if s.tecnico else 0.0,
                                    sum(getattr(p, "stipendio", 0.0) for p in cassa_.persone(s) if p is not s.tecnico),
                                    sum(v for voce, v in getattr(s, "movimenti", []) if voce.startswith("Cartellin")))
                         for s in squadre}}


def statistiche_scambi(fatti, squadre):
    """Scambi tra club del computer di una finestra: quanti, con quante scelte, guadagno vero dell'undici per la
    competenza del direttore (LEG95)."""
    per_numero = {s.numero: s for s in squadre}
    lati = []
    for f in fatti:
        for chi, vero in ((f["da"], f["vero_da"]), (f["a"], f["vero_a"])):
            d = per_numero[chi].direttore
            lati.append((d.competenza if d else 50.0, vero))
    return {"n": len(fatti), "con_scelte": sum(any(isinstance(x, scambi.Scelta) for x in f["cede_da"] + f["cede_a"])
                                                for f in fatti),
            "giocatori": sum(len(scambi.giocatori(f["cede_da"] + f["cede_a"])) for f in fatti), "lati": lati,
            "con_crediti": sum(f.get("crediti", 0) > 0 for f in fatti),
            "crediti": sum(f.get("crediti", 0) for f in fatti)}


# ---------------------------------------------------------------- analisi

def effetto_direttori(risultati):
    """LEG50: posizione media per orizzonte (dalla 6ª stagione) e per competenza (direttori in carica da 3+)."""
    righe = [(d, st["classifica"].index(num) + 1, k) for r in risultati for k, st in enumerate(r["stagioni"])
             for num, d in st.get("direttori", {}).items()]
    esito = {}
    for nome, (a, b) in (("breve", (0, 0.4)), ("medio", (0.4, 0.6)), ("lungo", (0.6, 1.0))):
        pos = [p for d, p, k in righe if k >= 5 and a <= d[0] < b]
        esito[f"Posizione media, orizzonte {nome} (dalla 6ª stagione)"] = round(statistics.fmean(pos), 2) if pos else "-"
    lunghi = [(d[1], p) for d, p, _ in righe if d[3] >= 3]
    for nome, (a, b) in (("sotto 35", (0, 35)), ("35-65", (35, 65)), ("65 e oltre", (65, 101))):
        pos = [p for c, p in lunghi if a <= c < b]
        esito[f"Posizione media, competenza {nome} (in carica da 3+ stagioni)"] = round(statistics.fmean(pos), 2) if pos else "-"
    esito["Posizioni guadagnate con 60 punti di competenza"] = "-"
    if len({c for c, _ in lunghi}) > 2:
        pendenza = statistics.linear_regression([c for c, _ in lunghi], [p for _, p in lunghi]).slope
        esito["Posizioni guadagnate con 60 punti di competenza"] = round(-pendenza * 60, 2)
    return esito


def analizza(risultati, regole):
    n = len(risultati)
    t = regole.squadre
    per_posizione = []
    for p in range(1, t + 1):
        forza, s_iniziali, rank1, titoli1, titoli13, rank_fasce = [], [], [], 0, 0, defaultdict(list)
        indici, fasce_tecnico = [], Counter()
        for r in risultati:
            squadra = next(k for k, v in r["posizioni"].items() if v == p)
            indici.append(r["tecnico_iniziale"][squadra][0])
            fasce_tecnico[r["tecnico_iniziale"][squadra][1]] += 1
            forza.append(r["forza_iniziale"][squadra])
            s_iniziali.append(r["s_iniziali"][squadra])
            if r["stagioni"]:
                classifiche = [st["classifica"] for st in r["stagioni"]]
                campioni_r = [st.get("campione", st["classifica"][0]) for st in r["stagioni"]]
                rank1.append(classifiche[0].index(squadra) + 1)
                titoli1 += campioni_r[0] == squadra
                titoli13 += sum(c == squadra for c in campioni_r[:3])
                for i, c in enumerate(classifiche, start=1):
                    rank_fasce["1-3" if i <= 3 else "4-6" if i <= 6 else "7-10"].append(c.index(squadra) + 1)
        per_posizione.append({
            "Posizione nel draft iniziale": p,
            "Forza media dopo il draft": round(statistics.fmean(forza), 2),
            "Giocatori S in rosa": round(statistics.fmean(s_iniziali), 2),
            "Scelta del tecnico": t + 1 - p,
            "Indice del tecnico (media)": round(statistics.fmean(indici), 1),
            **({} if regole.motore else {"Effetto del tecnico sulla forza":
                                         round(regole.peso_tecnico * (statistics.fmean(indici) - CENTRO_TECNICI), 2)}),
            "Tecnico S o A (%)": round(100 * (fasce_tecnico["S"] + fasce_tecnico["A"]) / n, 1),
            "Piazzamento medio stagione 1": round(statistics.fmean(rank1), 1) if rank1 else None,
            "Titoli stagione 1 (%)": round(100 * titoli1 / n, 1),
            "Titoli stagioni 1-3 (%)": round(100 * titoli13 / (3 * n), 1) if rank1 else None,
            "Piazzamento medio stagioni 4-6": round(statistics.fmean(rank_fasce["4-6"]), 1) if rank_fasce["4-6"] else None,
            "Piazzamento medio stagioni 7-10": round(statistics.fmean(rank_fasce["7-10"]), 1) if rank_fasce["7-10"] else None,
        })

    per_stagione = []
    for i in range(regole.stagioni):
        st = [r["stagioni"][i] for r in risultati if len(r["stagioni"]) > i]
        if not st:
            break
        riga = {
            "Stagione": i + 1,
            "Forza media della lega": round(statistics.fmean(x["forza_media"] for x in st), 2),
            "Età media in rosa": round(statistics.fmean(x["eta_media"] for x in st), 1),
            "Rose dal draft iniziale (%)": round(100 * statistics.fmean(x["dal_draft_iniziale"] for x in st), 1),
            "Scarto forza prima-ultima": round(statistics.fmean(x["forza_max"] - x["forza_min"] for x in st), 2),
            "Deviazione forza": round(statistics.fmean(x["forza_dev"] for x in st), 2),
            "Classe richiesta": st[0]["classe_richiesta"],
            "Classe disponibile (media)": round(statistics.fmean(x["classe"] for x in st), 1),
            "Carriere con classe incompleta (%)": round(100 * sum(x["classe"] < x["classe_richiesta"] for x in st) / len(st), 1),
            "S nella classe (media)": round(statistics.fmean(x["classe_fasce"]["S"] for x in st), 2),
            "A nella classe (media)": round(statistics.fmean(x["classe_fasce"]["A"] for x in st), 2),
            "Scelte effettuate (media)": round(statistics.fmean(x["scelte"] for x in st), 1),
            "Svincolati firmati (media)": round(statistics.fmean(x["svincolati"] for x in st), 1),
            "Integrazioni dalla riserva (media)": round(statistics.fmean(x["integrazioni_riserva"] for x in st), 2),
            "Carenze (totale)": sum(x["carenze"] for x in st),
            "Svincolati disponibili (media)": round(statistics.fmean(x["liberi"] for x in st), 1),
            "Ritirati dall'inizio (media)": round(statistics.fmean(x["ritiri"] for x in st), 1),
        }
        for f in FASCE:
            riga[f"Riserva {f} (media)"] = round(statistics.fmean(x["riserva"][f] for x in st), 1)
        riga["Giocatori per rosa (media)"] = round(statistics.fmean(x["rosa_media"] for x in st), 1)
        riga["Rosa più piccola / più grande"] = f'{min(x["rosa_min"] for x in st)} / {max(x["rosa_max"] for x in st)}'
        riga["Firme libere: massimo di un club"] = max(x["firme_libere_max"] for x in st)
        riga["Rose irregolari (totale)"] = sum(bool(x["problemi"]) for x in st)
        riga["Indice medio dei tecnici in panchina"] = round(statistics.fmean(x["indice_panchine"] for x in st), 1)
        riga["Età media dei tecnici in panchina"] = round(statistics.fmean(x["eta_tecnici"] for x in st), 1)
        riga["Esoneri (media)"] = round(statistics.fmean(x["esoneri"] for x in st), 2)
        if all("direttori" in x for x in st):
            riga["Esoneri a metà stagione (media)"] = round(statistics.fmean(x["esoneri_meta"] for x in st), 2)
            riga["Direttori sportivi esonerati (media)"] = round(statistics.fmean(x["esoneri_direttori"] for x in st), 2)
        riga["Tecnici ritirati (media)"] = round(statistics.fmean(x["ritiri_tecnici"] for x in st), 2)
        riga["Ex calciatori entrati in panchina (media)"] = round(statistics.fmean(x["ex_calciatori_entrati"] for x in st), 2)
        riga["Ex calciatori in panchina (media)"] = round(statistics.fmean(x["ex_in_panchina"] for x in st), 2)
        riga["Tecnici liberi (media)"] = round(statistics.fmean(x["tecnici_liberi"] for x in st), 1)
        riga["Tecnici in riserva (media)"] = round(statistics.fmean(x["tecnici_riserva"] for x in st), 1)
        riga["Squadre senza tecnico (totale)"] = sum(x["senza_tecnico"] for x in st)
        riga["Tecnici generati creati (media)"] = round(statistics.fmean(x["generati_creati"] for x in st), 2)
        riga["Tecnici generati in panchina (media)"] = round(statistics.fmean(x["generati_in_panchina"] for x in st), 2)
        if all("mercato" in x for x in st):
            mm = lambda k: round(statistics.fmean(x["mercato"][k] for x in st), 2)
            riga["Tetto ingaggi (crediti)"] = mm("tetto") if all(x["mercato"]["tetto"] is not None for x in st) else "nessuno"
            riga["Monte ingaggi: medio / più alto / più basso"] = f'{mm("monte_medio")} / {mm("monte_max")} / {mm("monte_min")}'
            riga["Club sopra il tetto (media)"] = mm("sopra_tetto")
            riga["Contratti scaduti (media)"] = mm("scaduti")
            riga["Opzioni sugli esordienti (media)"] = mm("opzioni")
            riga["Prelazioni (media)"] = mm("prelazioni")
            riga["Rinnovi alla scadenza (media)"] = mm("rinnovi_scadenza")
            riga["Svincolati rimasti al loro club (media)"] = mm("rinnovi")
            riga["Firme nel mercato degli svincolati (media)"] = mm("firme_mercato")
            riga["Giocatori da 75 in su che cambiano club (media)"] = mm("cambi_forti")
            riga["Tagli (media)"] = mm("tagli")
        if all("mandato" in x for x in st):
            riga["Minuti ai giovani fino a 22 anni, lega (%)"] = round(
                100 * statistics.fmean(x["mandato"]["quota_giovani_lega"] for x in st), 1)
            for k, nome in (("modulo", "modulo"), ("dimensione", "dimensione di gioco"), ("giovani", "giovani")):
                rich = sum(x["mandato"]["richieste"][k] for x in st)
                riga[f"Mandato: richieste {nome} per club (%)"] = round(
                    100 * rich / sum(x["mandato"]["club"] for x in st), 1)
                riga[f"Mandato: {nome} accettate (%)"] = (
                    round(100 * sum(x["mandato"]["accettate"][k] for x in st) / rich, 1) if rich else "-")
            for con, nome in ((True, "con il mandato"), (False, "senza")):
                q = [x["mandato"]["quota_giovani"][con] for x in st if x["mandato"]["quota_giovani"][con] is not None]
                n_tit = [x["mandato"]["titolari_giovani"][con] for x in st
                         if x["mandato"]["titolari_giovani"][con] is not None]
                riga[f"Minuti ai giovani fino a 22 anni, {nome} (%)"] = round(100 * statistics.fmean(q), 1) if q else "-"
                riga[f"Giocatori fino a 22 anni titolari per club, {nome}"] = (
                    round(statistics.fmean(n_tit), 2) if n_tit else "-")
        if all("salute" in x for x in st):
            ms = lambda k: statistics.fmean(x["salute"][k] for x in st)
            riga["Infortuni per giocatore"] = round(ms("per_giocatore"), 2)
            riga["Indisponibili per infortunio a squadra (media delle giornate)"] = round(ms("indisponibili"), 2)
            riga["Infortuni gravi o gravissimi (%)"] = round(100 * ms("gravi"), 1)
            riga["Infortuni in partita (%)"] = round(100 * ms("in_partita"), 1)
            riga["Infortuni gravissimi nella lega (media)"] = round(ms("gravissimi"), 2)
            cond = [x["salute"]["condizione_titolari"] for x in st if x["salute"]["condizione_titolari"] is not None]
            riga["Condizione dei titolari a fine stagione (media)"] = round(statistics.fmean(cond), 1) if cond else "-"
        if all("competizioni" in x for x in st):
            mc = lambda k: statistics.fmean(x["competizioni"][k] for x in st)
            riga["Squalifiche per squadra"] = round(mc("squalifiche"), 2)
            riga["Squalifiche per somma di gialli per squadra"] = round(mc("per_gialli"), 2)
            riga["Giornate di squalifica per squadra"] = round(mc("giornate_squalifica"), 2)
            riga["Rossi diretti nella lega"] = round(mc("rossi_diretti"), 2)
            coppe = [x["competizioni"] for x in st if "vincitore" in x["competizioni"]]
            if coppe:
                riga["Coppa: posizione in campionato della vincitrice (media)"] = round(
                    statistics.fmean(x["vincitore"] for x in coppe), 2)
                riga["Coppa: vinta dalla prima in campionato (%)"] = round(
                    100 * sum(x["vincitore"] == 1 for x in coppe) / len(coppe), 1)
                riga["Coppa: vinta da una squadra della metà bassa (%)"] = round(
                    100 * sum(x["vincitore"] > regole.squadre / 2 for x in coppe) / len(coppe), 1)
                riga["Coppa: partite ai supplementari (%)"] = round(
                    100 * statistics.fmean(x["supplementari"] for x in coppe), 1)
                riga["Coppa: partite decise ai rigori (%)"] = round(100 * statistics.fmean(x["rigori"] for x in coppe), 1)
                riga["Coppa: passa la squadra più in basso in campionato (%)"] = round(
                    100 * statistics.fmean(x["sorprese"] for x in coppe), 1)
        if all("gol_partita" in x for x in st):
            riga["Gol a partita (motore)"] = round(statistics.fmean(x["gol_partita"] for x in st), 2)
            riga["Titolari per squadra (motore, almeno metà dei minuti)"] = round(
                statistics.fmean(x["titolari_motore"] for x in st), 1)
        per_stagione.append(riga)

    forze_iniziali = [p["Forza media dopo il draft"] for p in per_posizione]
    prime = Counter(r["prime_scelte"][0] for r in risultati)
    nome_frequente, volte = prime.most_common(1)[0]
    campione = lambda st: st.get("campione", st["classifica"][0])   # LEG129: con i playoff chi li vince
    campioni = [len({campione(st) for st in r["stagioni"]}) for r in risultati if r["stagioni"]]
    max_titoli = [Counter(campione(st) for st in r["stagioni"]).most_common(1)[0][1]
                  for r in risultati if r["stagioni"]]
    titoli_top3 = sum(p["Titoli stagione 1 (%)"] for p in per_posizione[:3])
    sintesi = {
        "Configurazione": regole.nome,
        "Squadre": regole.squadre,
        "Ordine draft annuale": regole.ordine,
        "Bacino iniziale": "completo" if all(v >= 1 for v in regole.bacino.values()) else "estratto a sorte",
        "Carriere simulate": n,
        "Partite": f"motore partita {__import__('motore_partita').VERSIONE}" if regole.motore else "gol di Poisson (segnaposto)",
        "Mercato": ("senza contratti, limite LEG19" if not regole.mercato else "contratti senza tetto ingaggi"
                    if regole.margine_tetto is not None and math.isinf(regole.margine_tetto)
                    else f"contratti e tetto ingaggi {regole.margine_tetto or mercato.MARGINE_TETTO:g} (DEC11)"),
        "Forza: 1ª scelta meno media": round(forze_iniziali[0] - statistics.fmean(forze_iniziali), 2),
        "Forza: posizione migliore meno peggiore": round(max(forze_iniziali) - min(forze_iniziali), 2),
        "Titoli stagione 1 delle prime 3 posizioni (%)": round(titoli_top3, 1),
        "Atteso senza vantaggi (%)": round(300 / regole.squadre, 1),
        "Prima scelta più frequente": f"{nome_frequente} ({100 * volte / n:.0f}% delle carriere)",
        "Stagioni simulate": regole.stagioni,
        "Campioni diversi (media)": round(statistics.fmean(campioni), 1),
        "Titoli della squadra più vincente (media)": round(statistics.fmean(max_titoli), 1),
        "Rose irregolari dopo il draft iniziale": sum(bool(r["problemi"]) for r in risultati),
        "Rose irregolari nelle stagioni": sum(bool(st["problemi"]) for r in risultati for st in r["stagioni"]),
        "Carenze totali": sum(st["carenze"] for r in risultati for st in r["stagioni"]),
        "Tecnici liberi dopo la scelta iniziale (media)": round(statistics.fmean(
            r["tecnici_liberi_iniziali"] for r in risultati), 1),
        "Indice del tecnico: chi lo sceglie per primo meno chi per ultimo": round(
            per_posizione[-1]["Indice del tecnico (media)"] - per_posizione[0]["Indice del tecnico (media)"], 1),
    }
    moduli = Counter()
    for r in risultati:
        for st in r["stagioni"]:
            moduli += st["moduli"]
    if any(r["stagioni"] for r in risultati):
        sintesi["Titolari nella posizione principale (%)"] = round(100 * statistics.fmean(
            st["in_posizione"] for r in risultati for st in r["stagioni"]), 1)
    if moduli:
        totale = sum(moduli.values())
        sintesi["Moduli del miglior undici (% squadre-stagione)"] = ", ".join(
            f"{m} {100 * v / totale:.0f}%" for m, v in moduli.most_common())
    if per_stagione:
        ultima = per_stagione[-1]
        sintesi["Classi incomplete (% carriere, ultima stagione)"] = ultima["Carriere con classe incompleta (%)"]
        sintesi["Riserva S/A all'ultima stagione"] = f"{ultima['Riserva S (media)']} / {ultima['Riserva A (media)']}"
        sintesi["Firme libere: massimo di un club in una stagione"] = max(
            x["Firme libere: massimo di un club"] for x in per_stagione)
        sintesi["Giocatori per rosa, ultima stagione (media; min / max)"] = (
            f"{ultima['Giocatori per rosa (media)']}; {ultima['Rosa più piccola / più grande']}")
        sintesi["Esoneri per stagione (media)"] = round(statistics.fmean(x["Esoneri (media)"] for x in per_stagione), 2)
        if regole.direttori:
            sintesi["Esoneri a metà stagione per stagione (media)"] = round(statistics.fmean(
                x["Esoneri a metà stagione (media)"] for x in per_stagione), 2)
            sintesi["Direttori sportivi esonerati per stagione (media)"] = round(statistics.fmean(
                x["Direttori sportivi esonerati (media)"] for x in per_stagione), 2)
            sintesi.update(effetto_direttori(risultati))
        for chiave in ("Mandato: richieste giovani per club (%)", "Mandato: giovani accettate (%)",
                       "Mandato: richieste modulo per club (%)", "Mandato: modulo accettate (%)",
                       "Mandato: richieste dimensione di gioco per club (%)", "Mandato: dimensione di gioco accettate (%)",
                       "Minuti ai giovani fino a 22 anni, con il mandato (%)", "Minuti ai giovani fino a 22 anni, senza (%)"):
            valori = [x[chiave] for x in per_stagione if isinstance(x.get(chiave), (int, float))]
            if valori:
                sintesi[chiave + ", media delle stagioni"] = round(statistics.fmean(valori), 1)
        for chiave, cifre in (("Squalifiche per squadra", 2), ("Rossi diretti nella lega", 2),
                              ("Coppa: posizione in campionato della vincitrice (media)", 2),
                              ("Coppa: vinta dalla prima in campionato (%)", 1),
                              ("Coppa: vinta da una squadra della metà bassa (%)", 1),
                              ("Coppa: partite ai supplementari (%)", 1),
                              ("Coppa: partite decise ai rigori (%)", 1),
                              ("Coppa: passa la squadra più in basso in campionato (%)", 1),
                              ("Infortuni per giocatore", 2),
                              ("Indisponibili per infortunio a squadra (media delle giornate)", 2),
                              ("Infortuni gravi o gravissimi (%)", 1), ("Infortuni in partita (%)", 1)):
            valori = [x[chiave] for x in per_stagione if isinstance(x.get(chiave), (int, float))]
            if valori:
                sintesi[chiave + ", media delle stagioni"] = round(statistics.fmean(valori), cifre)
        sintesi["Ex calciatori in panchina, ultima stagione (media)"] = ultima["Ex calciatori in panchina (media)"]
        sintesi["Tecnici liberi / in riserva, ultima stagione"] = (
            f"{ultima['Tecnici liberi (media)']} / {ultima['Tecnici in riserva (media)']}")
        sintesi["Squadre senza tecnico (totale)"] = sum(x["Squadre senza tecnico (totale)"] for x in per_stagione)
    esempi = [p for r in risultati for p in r["problemi"]][:5]
    esempi += [p for r in risultati for st in r["stagioni"] for p in st["problemi"]][:5]
    if regole.playoff:   # LEG129
        posti = [st["classifica"].index(campione(st)) + 1 for r in risultati for st in r["stagioni"]]
        if posti:
            sintesi["Playoff: campione primo in campionato (%)"] = round(100 * sum(p == 1 for p in posti) / len(posti), 1)
            sintesi["Playoff: posizione in campionato del campione (media)"] = round(statistics.fmean(posti), 2)
    sintesi["Esempi di problemi"] = "; ".join(esempi) or "nessuno"
    return sintesi, per_posizione, per_stagione


# ---------------------------------------------------------------- rapporto

def tabella(ws, righe, riga_iniziale=1):
    if not righe:
        return
    intestazioni = list(righe[0])
    for c, h in enumerate(intestazioni, start=1):
        cella = ws.cell(row=riga_iniziale, column=c, value=h)
        cella.font = Font(bold=True)
        cella.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(c)].width = 14
    for r, riga in enumerate(righe, start=riga_iniziale + 1):
        for c, h in enumerate(intestazioni, start=1):
            ws.cell(row=r, column=c, value=riga[h])
    ws.row_dimensions[riga_iniziale].height = 60
    ws.freeze_panes = ws.cell(row=riga_iniziale + 1, column=2)


def descrivi_lotteria(regole):
    pesi = regole.lotteria_pesi[:regole.lotteria_squadre]
    totale = sum(pesi)
    quote = ", ".join(f"{100 * p / totale:.0f}%" for p in pesi)
    return (f"Le ultime {len(pesi)} sorteggiano le prime {regole.lotteria_scelte} scelte; probabilità per la prima "
            f"scelta, dalla peggiore in su: {quote}. Poi ordine inverso. Nella lega la lotteria è disattivata: "
            "resta come variante di confronto.")


def scrivi_rapporto(esiti, configurazioni):
    import motore_partita as mp
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Confronto"
    voci = list(esiti[0][0])
    ws.cell(row=1, column=1, value="Voce").font = Font(bold=True)
    ws.column_dimensions["A"].width = 46
    for c, (sintesi, _, _) in enumerate(esiti, start=2):
        ws.cell(row=1, column=c, value=sintesi["Configurazione"]).font = Font(bold=True)
        ws.column_dimensions[get_column_letter(c)].width = 30
    for r, voce in enumerate(voci[1:], start=2):
        ws.cell(row=r, column=1, value=voce).font = Font(bold=True)
        for c, (sintesi, _, _) in enumerate(esiti, start=2):
            cella = ws.cell(row=r, column=c, value=sintesi[voce])
            cella.alignment = Alignment(wrap_text=True, vertical="top")
    for (sintesi, per_posizione, per_stagione), regole in zip(esiti, configurazioni):
        breve = regole.nome[:24]
        tabella(wb.create_sheet(f"Posizioni {breve}"[:31]), per_posizione)
        if per_stagione:
            tabella(wb.create_sheet(f"Stagioni {breve}"[:31]), per_stagione)
    ws = wb.create_sheet("Regole")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 100
    righe = [
        ("Valore del giocatore", "Complessivo di Calciatori_valori.xlsx nella posizione principale (aree per i pesi "
         f"del foglio Modelli), più una variazione casuale di carriera (deviazione standard {VARIAZIONE_CARRIERA}). "
         "È il valore al picco: chi entra prima dei 25 anni parte più basso di 2,5 punti per ogni anno mancante."),
        ("Ruolo nella rosa", "Dalla posizione: DC e TER difensori, MED, CC e TRQ centrocampisti, ALA e ATT attaccanti, "
         "POR portieri. Regola della lega: rose libere, almeno 18 giocatori con almeno 2 portieri, 6 difensori, "
         "6 centrocampisti e 4 attaccanti; nessun massimo, quindi nessun taglio obbligatorio. Comportamento dei club "
         "IA: draft iniziale di 25 giri, svincolati firmati fino a 25 in rosa, al massimo 4 portieri, 10 difensori, "
         "10 centrocampisti e 8 attaccanti."),
        ("Età", "Draft iniziale: vicino al picco, 19-33 anni, più spesso 27. Classi annuali e integrazioni: 17-22 anni, più "
         "spesso 18. La data di nascita reale non conta: l'età è quella simulata nella carriera."),
        ("Crescita", f"Fino a {ULTIMA_ETA_CRESCITA} anni, {CRESCITA_ANNUA} punti a stagione verso il picco, moltiplicati per "
         f"il minutaggio ({MINUTAGGIO_CRESCITA}) e per il rendimento (+-{int(PESO_RENDIMENTO * 100)}% per deviazione "
         "standard). Con il motore partita: titolare chi gioca almeno metà dei minuti possibili; rendimento = voto "
         f"medio della stagione rispetto ai pari ruolo (almeno {MINUTI_PER_IL_VOTO} minuti, altrimenti neutro), al netto "
         "della forza della squadra: si toglie la parte del voto spiegata dai punti a partita del club, a parità di "
         "valore del giocatore, così vincere non diventa un vantaggio di crescita. "
         "Senza motore il rendimento è casuale."),
        ("Declino", "1,5 punti nelle stagioni in cui si compiono 31 e 32 anni, 3 punti dai 33, moltiplicati per il "
         f"minutaggio ({MINUTAGGIO_DECLINO}) e ridotti da un buon rendimento. Portieri: due anni dopo."),
        ("Ritiro", f"Probabilità a fine stagione {RITIRO}; a {ETA_MASSIMA} anni sempre. Portieri: due anni dopo "
         f"(35-{ETA_MASSIMA + ANNI_IN_PIU_PORTIERI}). Chi si ritira non rientra: ogni persona entra una sola volta per lega."),
        ("Forza e partite", f"Forza = media del miglior undici tra i moduli {', '.join(MODULI)}. In ogni posto il "
         "giocatore vale quanto le sue aree con i pesi di quella posizione, meno "
         f"{PENALITA_SECONDARIA} se è una posizione secondaria e meno {PENALITA_FUORI_RUOLO} se non è sua; un posto "
         "scoperto vale zero. La forza guida draft e mercato dei club IA. Partite: doppio girone giocato da "
         "motore_partita.py (possessi e zone, modulo e compiti del tecnico, squalifiche secondo la riga Competizioni). Senza motore: gol con distribuzione di Poisson (media 1,35, fattore campo, scarto di forza pesato 0,07)."),
        ("Club", "Tutti gestiti dal computer, ciascuno con un direttore sportivo (vedi la riga Direttori sportivi). "
         "Valuta i giocatori secondo quanto li conosce (DEC08, LEG38-LEG42, conoscenza.py: errore personale e costante, da "
         "5 punti con conoscenza zero a quasi nulla per la propria rosa, più 0,3 per anno sotto i 25; conoscenza "
         "dalla notorietà, dalla rosa, dalle partite e da 30 incarichi di osservazione più la classe del draft) e "
         "dà un bonus ai ruoli scoperti (fino a 6 punti) e alle posizioni "
         "scoperte (fino a 5 punti). Copertura desiderata in rosa: POR 3, DC 4, TER 4, MED 3, CC 3, TRQ 2, ALA 3, "
         "ATT 3; una posizione secondaria copre a metà. Anche gli svincolati firmati ne tengono conto."),
        ("Direttori sportivi", "DEC14, regole LEG44-LEG50, in direttore.py (si spengono con --senza-direttori). Stesse "
         "informazioni e regole per tutti; la difficoltà è la competenza media (--livello-ia: Facile 35, Normale 50, "
         f"Difficile 65, Esperto 80; dispersione {dr.DISPERSIONE_COMPETENZA}). Orizzonte da {dr.ORIZZONTE_STAGIONI[0]} a "
         f"{dr.ORIZZONTE_STAGIONI[1]} stagioni: il club valuta un giocatore con la media dei valori previsti in quelle "
         "stagioni (crescita media fino a 30 anni, declino per età). Competenza 0-100: errore di giudizio sui "
         f"giocatori da {dr.GIUDIZIO_MASSIMO:g} punti (competenza zero) a zero, errore sui tecnici da "
         f"{dr.TECNICI_MASSIMO:g} a zero, peso dei ruoli e posizioni scoperte da {dr.POSIZIONI_MINIMA:g} a 1, osservatori "
         f"sulle posizioni che mancano (fino a {PESO_OSSERVATORI:g} punti di interesse). Pazienza 1-3: stagioni di fila "
         "sotto l'obiettivo prima di cambiare tecnico; con pazienza 1 anche a metà stagione, se "
         f"{dr.META_STAGIONE} posizioni sotto. La proprietà fissa l'obiettivo (posizione prevista ± "
         f"{dr.OBIETTIVO_AMPIEZZA}) e aggiorna la fiducia (partenza {dr.FIDUCIA_INIZIALE}; +{dr.FIDUCIA_DENTRO} se "
         f"centrato, sopra +{dr.FIDUCIA_SOPRA[0]} +{dr.FIDUCIA_SOPRA[1]} a posizione, sotto -{dr.FIDUCIA_SOTTO[0]} "
         f"-{dr.FIDUCIA_SOTTO[1]} a posizione, al massimo {dr.FIDUCIA_MASSIMA_PASSO}); a zero arriva un nuovo "
         "direttore estratto a caso. Taglio (LEG29): una riserva, se lo svincolato giocherebbe titolare e vale almeno "
         f"{dr.SCARTO_TAGLIO:g} punti di più secondo il club; al massimo {dr.TAGLI_MASSIMI} a sessione."),
        ("Mandato al tecnico", "LEG32, con il motore partita (si spegne con --senza-mandato). A inizio stagione e a ogni "
         "cambio di tecnico il direttore può chiedere un modulo, una dimensione di gioco (20 punti di filosofia in più o "
         f"in meno) e più minuti ai giovani (fino a {mp.ETA_GIOVANI} anni, {mp.BONUS_GIOVANI:g} punti di vantaggio "
         f"nella scelta dell'undici). Chiede i giovani se ha un orizzonte di almeno {dr.MANDATO_GIOVANI} stagioni; "
         "modulo e dimensione se prevede che l'undici renda di più, con un errore di "
         f"{dr.MANDATO_ERRORE:g} punti a competenza zero e un margine pari al proprio errore. Il tecnico accetta modulo "
         f"e dimensione entro una tolleranza di {mp.TOLLERANZA[1]:g} punti per punto di flessibilità sopra "
         f"{mp.TOLLERANZA[0]} (un altro modulo costa {mp.DISTANZA_MODULO[0]} punti, {mp.DISTANZA_MODULO[1]} se cambia la "
         "linea difensiva; una dimensione anche in parte, se almeno metà), i giovani se la preferenza per i giovani più "
         f"metà della flessibilità sopra 50 arriva a {mp.GIOVANI_ACCETTA}. Ogni 20 punti di distanza dalla sua filosofia "
         f"costano a tutti {mp.DISSONANZA:g} punti con comunicazione 50, meno se comunica meglio."),
        ("Salute e carichi", "DEC09, LEG51-LEG58, con il motore partita (si spegne con --senza-salute). Condizione "
         f"tra le partite da 0 a 100: {mp.CONDIZIONE_PARTITA:g} punti in meno per 90 minuti (di più con il pressing), ogni "
         f"settimana risale il {int(mp.RECUPERO * 100)}% di ciò che manca a 100 (recupero tra partite, preparazione "
         f"fisica, età); chi parte sotto 100 comincia con {mp.PARTENZA:g} punti di energia in meno per punto. Infortuni "
         f"(rischio 1): {mp.INFORTUNIO_CONTATTO * 100:g}% per fallo subito, {mp.INFORTUNIO_SFORZO * 100:g}% in 90 minuti "
         f"senza contatto (di più con poca energia), {mp.INFORTUNIO_SETTIMANA * 100:g}% a settimana in allenamento; il "
         "rischio cresce con suscettibilità nascosta, età dopo i 29, condizione bassa e ricaduta (8 giornate dopo il "
         "rientro). Gravità: lieve 1 giornata (45%), media 2-4 (35%), grave 5-12 (16%), gravissima 20-40 (4%, da 1 a 3 "
         "punti persi per sempre). In partita cambio forzato, o in dieci a cambi finiti. Rientro dai gravi con "
         f"condizione {mp.RIENTRO:g}; il tecnico fa riposare chi è sotto {mp.RIPOSO[0]:g} secondo la propensione alla "
         f"rotazione. Pausa estiva di {mp.PAUSA_ESTIVA} settimane: gli infortuni lunghi proseguono."),
        ("Competizioni", "DEC12, LEG59-LEG66, con il motore partita (la coppa si spegne con --senza-coppa). Coppa della "
         "lega a eliminazione diretta in partita secca, giocata in settimana dopo alcune giornate: turno preliminare "
         "tra le ultime della stagione prima fino a 16 squadre, poi ottavi, quarti, semifinali e finale (con meno di 16 "
         "squadre il preliminare porta a 8 e si parte dai quarti) in campo "
         "neutro; in casa chi era più in basso; in parità due supplementari da 15 minuti (LEG83: fatica ×"
         f"{mp.FATICA_SUPPLEMENTARI:g} oltre il 90', un cambio e una finestra in più, prudenza in parità "
         f"{mp.PAREGGIO_SUPPLEMENTARI:g}), poi rigori (5 a testa, poi a oltranza). Nella settimana "
         f"di coppa il recupero si divide in due metà e il tecnico fa riposare sotto {mp.RIPOSO_COPPA:g}. Fiducia: "
         f"+{dr.PREMIO_COPPA[0]} alla vincitrice e +{dr.PREMIO_COPPA[1]} alla finalista, se il direttore non è già "
         "esonerato. Squalifiche: doppio giallo 1 giornata, rosso diretto da 1 a 3 (60%, 30%, 10%), una giornata ogni "
         f"{mp.GIALLI_PER_SQUALIFICA['campionato']} gialli in campionato e ogni {mp.GIALLI_PER_SQUALIFICA['coppa']} in "
         "coppa, conteggi separati; le squalifiche non scontate passano alla stagione dopo. A parità di punti: "
         "differenza reti, gol fatti, scontri diretti, sorteggio."),
        ("Catalogo", "Tutti i giocatori del database, fasce S-D. Il bacino iniziale estrae a sorte, per fascia e ruolo, "
         "il 20% degli S, il 30% degli A e il 40% di B, C e D; il resto è la riserva da cui escono le classi annuali."),
        ("Draft iniziale", "Ordine sorteggiato, invertito a ogni giro, fino a 25 giocatori. Negli ultimi giri si "
         "possono scegliere solo i ruoli sotto il minimo."),
        ("Draft annuale", "Classe estratta dalla riserva (2 candidati per scelta), 2 giri con lo stesso ordine. "
         "Nessun taglio: le rose possono superare 25. Chi è sotto un minimo di ruolo firma svincolati finché lo "
         "raggiunge; i club IA completano la rosa fino a 25. Senza mercato: oltre i minimi al massimo 3 svincolati a "
         "stagione (regola provvisoria LEG19). Se gli svincolati mancano, integrazione dalla riserva."),
        ("Mercato e contratti", "DEC11, regole LEG24-LEG30, in mercato.py (si spegne con --senza-mercato). Tetto ingaggi uguale per "
         f"tutti, rigido: {mercato.MARGINE_TETTO:g} volte il monte ingaggi medio della lega a inizio estate (con --tetto: "
         "Stretto 1, Largo 1,15, Nessuno; senza tetto lo stipendio convince solo fino al 30% sopra la richiesta, LEG67). Stipendio "
         "fissato alla firma: 1 credito per un giocatore che vale quanto la forza media degli undici della lega, "
         f"raddoppia ogni {mercato.RADDOPPIO:g} punti (valore atteso: crescita possibile e declino delle prossime "
         f"stagioni a metà), minimo {mercato.MINIMO:g}. Contratti: draft iniziale da {mercato.DURATA_INIZIALE[0]} a "
         f"{mercato.DURATA_INIZIALE[1]} stagioni a sorte; esordienti del draft annuale {mercato.DURATA_ESORDIENTE} "
         f"stagioni a stipendio basso secondo la scelta (da {mercato.ESORDIENTE_MASSIMO:g} al minimo), opzione del club per "
         f"altre {mercato.OPZIONE_ESORDIENTE} a stipendio doppio; prelazione del club sugli esordienti fino a "
         f"{mercato.ETA_PRELAZIONE} anni. Rinnovi e nuovi contratti: 4 stagioni fino a 26 anni, 3 fino a 29, 2 fino a 31, "
         "poi 1. Gli altri contratti in scadenza diventano svincolati: ogni svincolato sceglie tra i club che hanno "
         f"spazio nel tetto e lo vogliono (titolare o ruolo scoperto). Conta lo stipendio (chi ha spazio offre fino al "
         f"{int(mercato.PREMIO_MASSIMO * 100)}% in più), il ruolo (titolare e quanto più forte dei titolari del suo ruolo), "
         "poi un poco il club di prima e la forza della squadra. Firme per i minimi e per completare la rosa: allo "
         "stipendio minimo anche oltre il tetto. Taglio con metà dello stipendio nel monte della stagione (LEG29): "
         "vedi Direttori sportivi."),
        ("Lotteria", descrivi_lotteria(next((c for c in configurazioni if c.ordine == "lotteria"), configurazioni[0]))),
        ("Tecnici", f"Da Allenatori.xlsx ({ALLENATORI.name}): indice = media delle competenze, fasce S-C per classifica. "
         "LEG05: si scelgono prima del draft, in ordine inverso al primo giro dei giocatori; i club scelgono per indice, "
         f"con un errore di valutazione (deviazione standard {Regole.errore_tecnici}). All'inizio entra il "
         f"{int(Regole.tecnici_iniziali * 100)}% dei tecnici disponibili per fascia, poi {Regole.ingressi_tecnici} a "
         f"stagione dalla riserva. LEG20: i tecnici della prima stagione hanno 40-64 anni (distribuzione uniforme), chi entra dopo 40-55; ritiro con probabilità {RITIRO_TECNICI}, a "
         f"{ETA_MASSIMA_TECNICI} anni sempre. LEG21: chi ha una scheda da calciatore nella lega entra nel mercato solo "
         "dopo il ritiro del calciatore, tra 40 e 45 anni; se il calciatore è ancora in riserva, il tecnico può entrare "
         "e la scheda da calciatore esce dalla riserva. Esoneri: li decide il direttore sportivo secondo la pazienza "
         "(senza direttori, LEG22: dopo 2 stagioni di fila nelle ultime 3 posizioni); chi resta senza (esonero o "
         "ritiro) sceglie tra i liberi, dalla peggiore in classifica, con l'errore di valutazione del suo direttore."),
        ("Tecnici generati", "LEG23: chi si ritira dopo almeno 3 stagioni in una rosa della lega e non ha una scheda da "
         f"tecnico la riceve con probabilità {PROBABILITA_GENERATI} secondo la fascia da calciatore; entra nel mercato "
         f"tra 40 e 45 anni. Indice segnaposto: {BASE_GENERATI:g} + bonus di fascia {BONUS_FASCIA_GENERATI} + 0,5 per "
         "stagione da titolare (al massimo 6) + una parte casuale (deviazione standard 3), tra 50 e 80. Nel gioco la "
         "scheda completa (filosofia e competenze) andrà generata dalla carriera del calciatore."),
        ("Effetto del tecnico", "Con il motore partita: il tecnico decide modulo (un tecnico flessibile lo adatta alla "
         "rosa), compiti, stile di gioco (lanci, pressing, ampiezza, rischio, contropiede) e cambi; piano partita e "
         "analisi, lettura e motivazione danno piccoli vantaggi; la preparazione fisica riduce la fatica; chi gioca "
         "contro le proprie tendenze rende meno, e il tecnico che insegna e comunica bene riduce la perdita. Senza tecnico "
         f"la squadra è affidata a un traghettatore di indice {INDICE_SENZA_TECNICO}; i tecnici generati hanno filosofia "
         f"casuale e competenze vicine all'indice. Senza motore: segnaposto di {Regole.peso_tecnico} punti di forza per "
         f"punto di indice sopra o sotto {CENTRO_TECNICI}. Le forze nelle tabelle sono quelle delle rose, senza il tecnico."),
        ("Limiti", "Nessun utente umano; i tecnici generati non hanno ancora una "
         "scheda ricavata dalla carriera del calciatore. Con il motore le carriere sono meno numerose (è più lento): "
         "le percentuali vanno lette con il loro margine d'errore."),
    ]
    for r, (a, b) in enumerate(righe, start=1):
        ws.cell(row=r, column=1, value=a).font = Font(bold=True)
        ws.cell(row=r, column=2, value=b).alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(USCITA)


_PROCESSO = {}


def _prepara_processo(con_motore):
    """Ogni processo carica una volta catalogo, tecnici e, se serve, i dati del motore partita."""
    _PROCESSO["catalogo"] = carica_catalogo()
    _PROCESSO["tecnici"] = carica_tecnici()
    if con_motore:
        import motore_partita
        _PROCESSO["dati"] = motore_partita.carica_dati()


def _carriera_processo(compito):
    regole, seme = compito
    return carriera(_PROCESSO["catalogo"], regole, seme, _PROCESSO["tecnici"], _PROCESSO.get("dati"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--carriere", type=int, default=None,
                        help="carriere per configurazione (predefinite 24 con il motore partita, 100 senza)")
    parser.add_argument("--senza-mercato", action="store_true",
                        help="senza contratti e tetto ingaggi: svincolati con il limite di LEG19")
    parser.add_argument("--senza-conoscenza", action="store_true",
                        help="club con un errore di valutazione fisso, uguale per tutti i giocatori")
    parser.add_argument("--senza-direttori", action="store_true",
                        help="club senza direttore sportivo: esoneri dei tecnici con la regola fissa di LEG22")
    parser.add_argument("--senza-mandato", action="store_true",
                        help="i direttori non danno il mandato al tecnico (LEG32)")
    parser.add_argument("--senza-salute", action="store_true",
                        help="con il motore: senza condizione tra le partite e infortuni (DEC09)")
    parser.add_argument("--playoff", type=int, default=0, choices=(0, 4, 8),
                        help="con il motore: playoff tra le prime 4 o 8 dopo l'ultima giornata (LEG129); 0 = senza")
    parser.add_argument("--senza-coppa", action="store_true",
                        help="con il motore: senza la coppa della lega (DEC12)")
    parser.add_argument("--senza-staff", action="store_true",
                        help="con la salute: senza medico e preparatore atletico (LEG84-LEG86)")
    parser.add_argument("--senza-osservatori", action="store_true",
                        help="con lo staff: senza capo osservatore e analista (LEG96-LEG100)")
    parser.add_argument("--prima-calciatori", action="store_true",
                        help="regola LEG21: chi ha due schede entra come tecnico solo se il calciatore non c'è")
    parser.add_argument("--senza-anticipati", action="store_true", help="senza rinnovi anticipati del computer (LEG127)")
    parser.add_argument("--senza-rinnovi-scadenza", action="store_true",
                        help="alla scadenza restano solo gli esordienti (opzione e prelazione)")
    parser.add_argument("--senza-tattica", action="store_true",
                        help="senza piano partita, priorità, morale e discorsi (LEG116-LEG120)")
    parser.add_argument("--senza-cassa", action="store_true",
                        help="senza cassa, cartellini e stipendi di tecnici e staff (LEG110-LEG115)")
    parser.add_argument("--senza-dettagli-salute", action="store_true",
                        help="con la salute: senza tipo e sede, ricadute per tipo, intensità e ritmo (LEG105-LEG108)")
    parser.add_argument("--senza-adattamento", action="store_true",
                        help="con l'intesa: tendenze fisse, undici e mercato senza intesa (LEG101-LEG103)")
    parser.add_argument("--senza-scambi-computer", action="store_true",
                        help="senza scambi tra club del computer, finestra di metà stagione e scelte (LEG91-LEG94)")
    parser.add_argument("--senza-allenamento", action="store_true",
                        help="con il motore: senza piani individuali né tecnico nella crescita (LEG87-LEG90)")
    parser.add_argument("--tetto", default="Normale", choices=list(mercato.TETTI),
                        help="tetto ingaggi (LEG67): Stretto 1, Normale 1,03, Largo 1,15 volte il monte medio; Nessuno")
    parser.add_argument("--livello-ia", default="Normale", choices=list(dr.LIVELLI),
                        help="competenza media dei direttori sportivi del computer (LEG48)")
    parser.add_argument("--senza-motore", action="store_true",
                        help="partite con gol di Poisson e rendimento casuale (rapido, segnaposto)")
    parser.add_argument("--processi", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--stagioni", type=int, default=10)
    parser.add_argument("--seme", type=int, default=1)
    parser.add_argument("--squadre", type=int, default=24, choices=range(20, 31), metavar="20-30",
                        help="numero di squadre della lega, da 20 a 30")
    parser.add_argument("--lotteria", default="25,20,16,13,10,8",
                        help="percentuali di estrazione delle ultime squadre, dalla peggiore in su")
    parser.add_argument("--lotteria-scelte", type=int, default=4,
                        help="quante scelte iniziali si sorteggiano")
    parser.add_argument("--peso-tecnico", type=float, default=Regole.peso_tecnico,
                        help="punti di forza per punto di indice del tecnico (segnaposto); 0 = i tecnici non contano")
    parser.add_argument("--limite-svincolati", default="3",
                        help="senza mercato: firme libere di svincolati per club e stagione oltre ai minimi; "
                             "'nessuno' = senza limite")
    args = parser.parse_args()
    if args.limite_svincolati.lower() == "nessuno":
        limite = None
    elif args.limite_svincolati.isdigit():
        limite = int(args.limite_svincolati)
    else:
        parser.error("--limite-svincolati: un numero intero da 0 in su, oppure 'nessuno'")
    try:
        pesi = tuple(float(x) for x in args.lotteria.split(","))
    except ValueError:
        parser.error("--lotteria: scrivi numeri separati da virgole, per esempio 25,20,16,13,10,8")
    if not pesi or any(p <= 0 for p in pesi) or len(pesi) > args.squadre:
        parser.error("--lotteria: servono numeri positivi, al massimo uno per squadra")
    if not 1 <= args.lotteria_scelte <= len(pesi):
        parser.error("--lotteria-scelte: da 1 al numero di squadre in lotteria")

    n = args.squadre
    altra = 20 if n != 20 else 30
    base = Regole(nome=f"{n} squadre, ordine inverso", squadre=n, stagioni=args.stagioni,
                  lotteria_squadre=len(pesi), lotteria_pesi=pesi, lotteria_scelte=args.lotteria_scelte,
                  limite_svincolati=limite if args.senza_mercato else None, mercato=not args.senza_mercato,
                  peso_tecnico=args.peso_tecnico, motore=not args.senza_motore,
                  conoscenza=not args.senza_conoscenza,
                  direttori=not args.senza_direttori, livello_ia=dr.LIVELLI[args.livello_ia],
                  mandato=not args.senza_mandato, salute=not args.senza_salute, coppa=not args.senza_coppa,
                  playoff=args.playoff, staff_medico=not args.senza_staff, osservatori=not args.senza_osservatori, adattamento=not args.senza_adattamento, dettagli_salute=not args.senza_dettagli_salute, cassa=not args.senza_cassa, tattica=not args.senza_tattica, doppi_ruoli=not args.prima_calciatori, anticipati=not args.senza_anticipati, rinnovi_scadenza=not args.senza_rinnovi_scadenza, allenamento=not args.senza_allenamento, scambi_computer=not args.senza_scambi_computer, margine_tetto=mercato.TETTI[args.tetto], soglie_fasce=soglie_fasce_tecnici(carica_tecnici()))
    configurazioni = [
        base,
        replace(base, nome=f"{n} squadre, lotteria", ordine="lotteria"),
        replace(base, nome=f"{n} squadre, 3 giri annuali", giri_annuali=3),
        replace(base, nome=f"{altra} squadre, ordine inverso", squadre=altra),
        replace(base, nome=f"{altra} squadre, lotteria", squadre=altra, ordine="lotteria"),
        replace(base, nome=f"{n} squadre, bacino completo", stagioni=1,
                bacino={f: 1.0 for f in FASCE}),
    ]
    carriere = args.carriere or (100 if args.senza_motore else 24)
    catalogo = carica_catalogo()
    catalogo_tecnici = carica_tecnici()
    print(f"Catalogo attivo: {len(catalogo)} giocatori, {len(catalogo_tecnici)} tecnici; "
          f"{'gol di Poisson' if args.senza_motore else 'motore partita'}, {carriere} carriere per configurazione")
    esiti = []
    with Pool(max(1, args.processi), initializer=_prepara_processo, initargs=(not args.senza_motore,)) as pool:
        for regole in configurazioni:
            inizio = time.time()
            compiti = [(regole, args.seme * 100_000 + i) for i in range(carriere)]
            risultati = pool.map(_carriera_processo, compiti, chunksize=1)
            esiti.append(analizza(risultati, regole))
            print(f"{regole.nome}: {time.time() - inizio:.0f}s")
    scrivi_rapporto(esiti, configurazioni)
    for sintesi, _, _ in esiti:
        print()
        for k, v in sintesi.items():
            print(f"  {k}: {v}")
    print("\nScritto", USCITA)


if __name__ == "__main__":
    main()
