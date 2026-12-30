"""Motore partita per possessi e zone (DEC04, DEC05; schede MOT001-MOT019 del catalogo).

Una partita è una sequenza di possessi. Il campo ha 3 fasce (difesa, centrocampo,
ultimo terzo) e 3 corridoi (sinistra, centro, destra). Ogni possesso attraversa fasi:

  costruzione  (o lancio lungo)  ->  risalita  ->  rifinitura  ->  conclusione

In ogni fase la squadra che attacca e quella che difende si confrontano con un
valore di fase: media delle capacità adatte a quella fase, pesata secondo posizione,
corridoio e compito dei giocatori in campo. La probabilità di riuscita è logistica:

  p = 1 / (1 + e^-(base della fase + K × (attacco − difesa) + contesto))

Le scelte (lanciare o costruire, corridoio, canale di rifinitura, rischio) vengono
dalla filosofia del tecnico (Allenatori.xlsx) e dalle tendenze dei giocatori; il
compito (CMP01-CMP14) decide chi partecipa a ogni fase. Chi gioca contro le proprie
tendenze rende un po' meno (adesione); chi gioca fuori posizione rende meno.
La superiorità numerica conta: uomini in più sulla fascia, a centrocampo e in area.
K è basso di proposito: le leghe all-time partono equilibrate ma in carriera le squadre
si allontanano, e con una sensibilità alta le partite diventerebbero sbilanciate e piene di gol.
Calibrazione e verifica: calibra_motore.py (indicatori in Calibrazione_motore.xlsx).

Contesto: fatica (tenuta e preparazione fisica), punteggio e minuto, campo di casa,
inferiorità numerica, competenze del tecnico (piano partita, analisi, lettura,
motivazione, sostituzioni). Nessuna correzione per epoca: la scala è già relativa.

Salute e carichi (DEC09, LEG51-LEG58): energia in gara, condizione tra le partite e infortuni sono stati distinti.
La condizione (0-100) cala con i minuti e risale ogni settimana; chi parte sotto 100 comincia con meno energia e
rischia di più. Infortuni in partita (falli subiti, sforzi con poca energia) e in settimana; gravità in quattro
classi, cambio forzato o squadra in dieci, ricaduta dopo il rientro. Lo stato vive in gioca_campionato(salute=...).
Staff medico (LEG84-LEG86, staff.py): nella squadra del motore "staff" = {prep, riab, diag}; il preparatore si combina
con la preparazione fisica del tecnico (preparazione), il medico cambia durata, stima e ricaduta (nuovo_infortunio).

Competizioni (DEC12, LEG59-LEG66): campionato a doppio girone e coppa a eliminazione diretta giocata in settimana
(Coppa, Campionato.turno_coppa), con supplementari e rigori in parità (LEG83) e finale in campo neutro. Rosso diretto da 1 a
3 giornate, squalifica ogni 5 gialli in campionato e ogni 2 in coppa, squalifiche che passano alla stagione dopo.
A parità di punti: differenza reti, gol fatti, scontri diretti, sorteggio.

Mandato del direttore sportivo (LEG32, applica_mandato): modulo, dimensione di gioco e minuti ai giovani, che il
tecnico accetta secondo flessibilità e preferenza per i giovani; le richieste lontane dalla sua filosofia costano
un po' di adesione a tutti.

Ogni partita produce risultato, statistiche di squadra e, per ogni giocatore,
minuti, voto (1-10), gol, assist e cartellini. A parità di seme la partita è identica.

Uso: python strumenti/motore_partita.py [--seme 1]   partita di prova tra due squadre del draft
"""
import argparse
import bisect
import math
import random
import re
import statistics
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path

import openpyxl

import allenamento
import tattica

CARTELLA = Path(__file__).resolve().parent.parent
VALORI = CARTELLA / "Calciatori_valori.xlsx"
ALLENATORI = CARTELLA / "Allenatori.xlsx"
CATALOGO = CARTELLA / "Manageriale_calcio_attributi_e_sistemi.xlsx"
VERSIONE = "1.0"

# ------------------------------------------------------------------ parametri di calibrazione
K = 0.07              # logit per punto di differenza tra valore d'attacco e valore di difesa
CASA = 0.08           # logit a favore della squadra di casa in ogni confronto e conclusione
INFERIORITA = 0.45    # logit in meno per ogni giocatore in meno
# punti di valore di fase per ogni giocatore in più dell'avversario nella zona del confronto
SUPERIORITA = {"fascia": 4.3, "centro": 2.1, "area": 4.3}
BASE = {"costruzione": 1.40, "lancio": -0.10, "risalita": 0.0, "cross": -2.39, "filtrante": -2.69,
        "dribbling": -2.39, "combinazione": -2.29}
FALLO = {"costruzione": 0.035, "lancio": 0.07, "risalita": 0.065, "cross": 0.015, "filtrante": 0.04,
         "dribbling": 0.12, "combinazione": 0.05}
RIGORE = {"cross": 0.08, "filtrante": 0.06, "dribbling": 0.032, "combinazione": 0.022}
XG = {"fuori": 0.042, "area": 0.122, "volo": 0.090, "testa": 0.086, "ravvicinato": 0.303, "ribattuta": 0.179,
      "testa_piazzato": 0.081, "punizione": 0.073, "rigore": 0.76}
BLOCCO = {"fuori": 0.30, "area": 0.20, "volo": 0.12, "testa": 0.06, "ravvicinato": 0.08, "ribattuta": 0.25,
          "testa_piazzato": 0.06, "punizione": 0.20, "rigore": 0.0}
IN_PORTA = {"fuori": 0.29, "area": 0.37, "volo": 0.30, "testa": 0.33, "ravvicinato": 0.55, "ribattuta": 0.35,
            "testa_piazzato": 0.33, "punizione": 0.33, "rigore": 0.72}
TIRO_CAP = {"fuori": (("CAL019", .7), ("CAL020", .3)), "area": (("CAL018", .75), ("CAL043", .25)),
            "volo": (("CAL018", .7), ("CAL020", .3)), "testa": (("CAL021", .8), ("CAL041", .2)),
            "ravvicinato": (("CAL018", .6), ("CAL043", .4)), "ribattuta": (("CAL018", .7), ("CAL038", .3)),
            "testa_piazzato": (("CAL021", .8), ("CAL033", .2)), "punizione": (("CAL049", 1.0),),
            "rigore": (("CAL050", .7), ("CAL043", .3))}
PARATA_CAP = {"fuori": (("POR001", .3), ("POR002", .4), ("POR004", .3)),
              "area": (("POR001", .5), ("POR002", .3), ("POR004", .2)),
              "volo": (("POR001", .5), ("POR002", .3), ("POR004", .2)),
              "testa": (("POR001", .5), ("POR002", .3), ("POR006", .2)),
              "ravvicinato": (("POR005", .5), ("POR001", .3), ("POR007", .2)),
              "ribattuta": (("POR001", .6), ("POR004", .4)),
              "testa_piazzato": (("POR001", .4), ("POR002", .3), ("POR006", .3)),
              "punizione": (("POR002", .5), ("POR001", .5)),
              "rigore": (("POR001", .5), ("POR005", .5))}
TIRO_K, PARATA_K = 0.021, 0.019   # logit per punto di capacità sopra o sotto 70
GIALLO, ROSSO_DIRETTO = 0.16, 0.0015
DURATA = {"costruzione": 10, "lancio": 7, "risalita": 9, "rifinitura": 8, "tiro": 25, "gol": 70,
          "fallo": 25, "corner": 35, "punizione": 35, "rigore": 80}
FINESTRE_CAMBI = (46, 60, 70, 80)
PAREGGIO = (72, 0.3)   # in parità dal minuto dato: logit in meno in attacco e in più in difesa
                       # (78 e 0,15 fino al 07/12/2026: col mandato i pareggi scendevano sotto 0,24)
CAMBI_MASSIMI = 5
# Supplementari di coppa (LEG83): due tempi da 15 minuti; oltre il 90' la fatica cresce di più; un cambio e una
# finestra in più; nelle pause al 90' e al 105' si cambia senza consumare finestre.
SUPPLEMENTARI = True          # False: in coppa rigori subito dopo i 90 minuti (com'era fino al 09/12/2026)
FATICA_SUPPLEMENTARI = 1.25   # fatica per minuto oltre il 90', rispetto ai 90 minuti
FINESTRE_SUPPLEMENTARI = (113,)
PAREGGIO_SUPPLEMENTARI = 0.1   # prudenza in parità nei supplementari, minore che nei 90 minuti: i rigori sono una
                               # lotteria (0,3 come nei 90: 0,51 gol e 68% ai rigori; 0,1: 0,75 gol e 54%)

# ------------------------------------------------------------------ moduli
MODULI_MOTORE = {
    "4-3-3": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "CC", "ALA", "ALA", "ATT"),
    "4-2-3-1": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "ALA", "ALA", "ATT"),
    "4-4-2": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "ALA", "ALA", "ATT", "ATT"),
    "4-3-1-2": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "CC", "TRQ", "ATT", "ATT"),
    "3-5-2": ("POR", "DC", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "ATT", "ATT"),
    "3-4-3": ("POR", "DC", "DC", "DC", "TER", "TER", "MED", "CC", "ALA", "ALA", "ATT"),
    "4-2-2-2": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "TRQ", "ATT", "ATT"),
    "3-4-2-1": ("POR", "DC", "DC", "DC", "TER", "TER", "MED", "CC", "TRQ", "TRQ", "ATT"),
    "4-3-2-1": ("POR", "DC", "DC", "TER", "TER", "MED", "CC", "CC", "TRQ", "TRQ", "ATT"),
    "3-3-1-3": ("POR", "DC", "DC", "DC", "MED", "CC", "CC", "TRQ", "ALA", "ALA", "ATT"),
    "WM": ("POR", "DC", "DC", "DC", "MED", "CC", "TRQ", "TRQ", "ALA", "ALA", "ATT"),
    "MM": ("POR", "DC", "DC", "DC", "MED", "CC", "TRQ", "ALA", "ALA", "ATT", "ATT"),
    "Metodo": ("POR", "DC", "DC", "TER", "TER", "MED", "TRQ", "TRQ", "ALA", "ALA", "ATT"),
}
MODULI_COMUNI = ("4-3-3", "4-2-3-1", "4-4-2", "4-3-1-2", "3-5-2")
LATI_DOPPI = ("TER", "ALA")  # il primo dei due gioca a sinistra, il secondo a destra
OPPOSTO = {"sx": "dx", "dx": "sx", "c": "c"}


def modulo_motore(testo):
    """Moduli storici del catalogo Allenatori -> uno dei MODULI_MOTORE."""
    t = (testo or "").lower()
    for chiave, nome in (("3-4-3 (rombo)", "3-3-1-3"), ("wm", "WM"), ("metodo", "Metodo"), ("(mm)", "MM"),
                         ("2-3-5", "Metodo"), ("rombo", "4-3-1-2"), ("libero", "3-5-2"), ("verrou", "3-5-2"),
                         ("1-3-3-3", "3-5-2"), ("senza ali", "4-3-1-2"), ("4-1-4-1", "4-3-3"), ("4-2-4", "4-4-2"),
                         ("3-4-1-2", "3-5-2")):
        if chiave in t:
            return nome
    base = t.split(" ")[0]
    return base if base in MODULI_MOTORE else "4-4-2"


# ------------------------------------------------------------------ fasi: chi partecipa e con quali capacità
PESI = {
    "costruzione": {"POR": 0.25, "DC": 1.0, "TER": 0.6, "MED": 1.0, "CC": 0.7},
    "pressing": {"ATT": 1.0, "ALA": 0.9, "TRQ": 0.8, "CC": 0.6, "MED": 0.3},
    "lancio": {"POR": 0.6, "DC": 0.6, "MED": 0.5, "CC": 0.4, "TER": 0.3},
    "bersaglio": {"ATT": 1.0, "ALA": 0.4, "TRQ": 0.3},
    "aereo": {"DC": 1.0, "MED": 0.4, "TER": 0.3},
    "risalita": {"MED": 0.8, "CC": 1.0, "TRQ": 0.9, "TER": 0.5, "ALA": 0.5, "ATT": 0.3},
    "filtro": {"MED": 1.0, "CC": 0.9, "TRQ": 0.8, "DC": 0.5, "TER": 0.4, "ALA": 0.3, "ATT": 0.2},
    "cross": {"TER": 0.7, "ALA": 1.0},
    "testa": {"ATT": 1.0, "ALA": 0.4, "CC": 0.3, "TRQ": 0.3, "DC": 0.15, "MED": 0.1},
    "testa_piazzato": {"ATT": 1.0, "DC": 0.9, "CC": 0.4, "MED": 0.4, "ALA": 0.3, "TRQ": 0.3, "TER": 0.2},
    "difesa_area": {"DC": 1.0, "TER": 0.5, "MED": 0.4},
    "rifinitore": {"TRQ": 1.0, "CC": 0.9, "MED": 0.5, "ALA": 0.4, "ATT": 0.3},
    "taglio": {"ATT": 1.0, "ALA": 0.6, "CC": 0.3, "TRQ": 0.4},
    "copertura": {"DC": 1.0, "TER": 0.4, "MED": 0.4},
    "dribbling": {"ALA": 1.0, "TRQ": 0.8, "ATT": 0.7, "TER": 0.3, "CC": 0.4},
    "uno_contro_uno": {"TER": 1.0, "DC": 0.6, "MED": 0.5, "ALA": 0.2},
    "combinazione": {"TRQ": 1.0, "CC": 0.9, "ATT": 0.7, "ALA": 0.6, "MED": 0.4, "TER": 0.2},
    "chiusura": {"DC": 1.0, "MED": 0.9, "CC": 0.5, "TER": 0.4, "TRQ": 0.35},
    "finalizzatori": {"ATT": 1.0, "ALA": 0.6, "TRQ": 0.6, "CC": 0.3, "MED": 0.08, "TER": 0.05, "DC": 0.04},
    "tiratori": {"TRQ": 1.0, "CC": 0.8, "ALA": 0.7, "ATT": 0.6, "MED": 0.5, "TER": 0.15, "DC": 0.1},
}
VALORI_FASE = {
    "costruzione": (("CAL014", .35), ("CAL009", .15), ("CAL013", .1), ("CAL043", .2), ("CAL037", .2)),
    "pressing": (("CAL034", .25), ("CAL035", .25), ("CAL038", .25), ("CAL046", .15), ("CAL028", .1)),
    "lancio": (("CAL015", .7), ("CAL037", .3)),
    "bersaglio": (("CAL027", .4), ("CAL021", .2), ("CAL032", .2), ("CAL033", .2)),
    "aereo": (("CAL027", .5), ("CAL033", .25), ("CAL032", .25)),
    "risalita": (("CAL014", .3), ("CAL015", .15), ("CAL011", .1), ("CAL013", .1), ("CAL037", .2), ("CAL039", .15)),
    "filtro": (("CAL026", .3), ("CAL040", .25), ("CAL038", .25), ("CAL023", .2)),
    "cross": (("CAL017", .8), ("CAL028", .1), ("CAL011", .1)),
    "testa": (("CAL021", .5), ("CAL041", .3), ("CAL033", .2)),
    "testa_piazzato": (("CAL021", .5), ("CAL027", .2), ("CAL033", .3)),
    "difesa_area": (("CAL027", .4), ("CAL040", .35), ("CAL025", .25)),
    "rifinitore": (("CAL016", .45), ("CAL037", .35), ("CAL039", .2)),
    "taglio": (("CAL041", .4), ("CAL028", .2), ("CAL029", .2), ("CAL038", .2)),
    "copertura": (("CAL040", .4), ("CAL029", .25), ("CAL038", .25), ("CAL044", .1)),
    "dribbling": (("CAL012", .5), ("CAL028", .2), ("CAL030", .15), ("CAL031", .15), ("CAL007", .1)),
    "uno_contro_uno": (("CAL023", .4), ("CAL028", .2), ("CAL040", .2), ("CAL030", .2)),
    "combinazione": (("CAL014", .35), ("CAL009", .3), ("CAL039", .2), ("CAL041", .15), ("CAL007", .1)),
    "chiusura": (("CAL040", .35), ("CAL038", .3), ("CAL026", .2), ("CAL025", .15)),
}
# Esponente della capacità nella scelta di chi conclude: i migliori tirano più spesso
SCELTA_TIRATORE = {"finalizzatori": ("CAL018", 3), "tiratori": ("CAL019", 4), "testa": ("CAL021", 3),
                   "testa_piazzato": ("CAL021", 3)}
FASI_PER_LATO = ("cross", "dribbling", "uno_contro_uno")
# Capacità che entrano come scarto dalla media della lega (bonus o malus), fuori dalla somma dei pesi a 1:
# il piede debole (LEG76) premia chi usa entrambi i piedi senza abbassare in media le fasi d'attacco
CENTRATE = {"CAL007": 70.0}   # circa la media dei titolari offensivi in lega
DISCIPLINA_MASSIMA = 1.1   # LEG76: penalità di stile ×1,1 a disciplina 0, ×0,9 a disciplina 100
RILANCIO = 0.25            # LEG76: quota della propensione al contropiede dopo una parata con presa
# Fasi di squadra in cui conta l'intesa tra compagni (LEG70): coordinamento, non tecnica individuale
FASI_INTESA = frozenset({"costruzione", "risalita", "lancio", "rifinitore", "taglio", "combinazione",
                         "pressing", "filtro", "copertura", "chiusura"})
# Compiti: moltiplicatori del peso nella fase
COMPITO = {
    ("costruzione", "CMP01"): 3.0, ("costruzione", "CMP14"): 0.3, ("lancio", "CMP14"): 1.6, ("lancio", "CMP01"): 0.7,
    ("costruzione", "CMP06"): 1.6, ("risalita", "CMP06"): 1.4, ("rifinitore", "CMP06"): 1.5,
    ("filtro", "CMP02"): 1.8, ("filtro", "CMP05"): 1.6, ("risalita", "CMP05"): 0.7, ("chiusura", "CMP05"): 1.3,
    ("copertura", "CMP03"): 1.4, ("chiusura", "CMP03"): 1.2, ("copertura", "CMP02"): 0.8,
    ("cross", "CMP04"): 1.5, ("cross", "CMP13"): 0.3, ("uno_contro_uno", "CMP13"): 1.3, ("dribbling", "CMP13"): 0.3,
    ("dribbling", "CMP04"): 1.3, ("combinazione", "CMP13"): 0.5,
    ("taglio", "CMP07"): 2.5, ("finalizzatori", "CMP07"): 2.5, ("testa", "CMP07"): 2.0, ("tiratori", "CMP07"): 1.3,
    ("combinazione", "CMP08"): 1.5, ("rifinitore", "CMP08"): 1.3, ("taglio", "CMP08"): 0.5,
    ("dribbling", "CMP09"): 1.2, ("finalizzatori", "CMP09"): 1.5, ("tiratori", "CMP09"): 1.4, ("cross", "CMP09"): 0.5,
    ("cross", "CMP10"): 1.3, ("dribbling", "CMP10"): 1.3, ("finalizzatori", "CMP10"): 0.7,
    ("bersaglio", "CMP11"): 1.8, ("combinazione", "CMP11"): 1.6, ("taglio", "CMP11"): 0.5, ("testa", "CMP11"): 1.3,
    ("taglio", "CMP12"): 1.8, ("finalizzatori", "CMP12"): 1.2, ("bersaglio", "CMP12"): 0.6,
}
# Difesa che risponde a ogni fase d'attacco
DIFESA_DI = {"costruzione": "pressing", "lancio": "aereo", "risalita": "filtro", "cross": "difesa_area",
             "filtrante": "copertura", "dribbling": "uno_contro_uno", "combinazione": "chiusura"}
DIM_TAT = {"DIM01": "TAT001", "DIM02": "TAT002", "DIM03": "TAT003", "DIM04": "TAT004", "DIM05": "TAT005",
           "DIM06": "TAT006", "DIM07": "TAT008", "DIM08": "TAT011", "DIM09": "TAT009", "DIM10": "TAT010"}


def sig(x):
    return 1.0 / (1.0 + math.exp(-x))


def logit(p):
    return math.log(p / (1 - p))


# ------------------------------------------------------------------ dati

@dataclass
class Scheda:
    """Dati fissi di un calciatore, ai valori del picco."""
    id: str
    nome: str
    posizione: str
    secondarie: tuple
    livello: float            # complessivo nella posizione principale
    scarti: dict              # posizione -> valore rispetto alla principale (penalità comprese)
    cap: dict                 # capacità CAL e, per i portieri, POR
    tat: dict                 # tendenze (portieri: POR013, POR015)
    anno: int = 0

    def valore_in(self, pos):
        if (pos == "POR") != (self.posizione == "POR"):
            return self.livello - 40
        return self.livello + self.scarti.get(pos, -6)

    def penalita(self, pos):
        if pos == self.posizione:
            return 0
        if (pos == "POR") != (self.posizione == "POR"):
            return -30
        return -2 if pos in self.secondarie else -6


@dataclass
class Compito:
    id: str
    posizioni: tuple
    capacita: tuple
    richieste: dict           # DIMxx -> (minimo, massimo)
    por015: str = ""          # "corta" o "rinvio" per i portieri


FILOSOFIA = ("ritmo", "verticalita", "ampiezza", "liberta", "costruzione", "linea", "pressing", "compattezza",
             "marcatura", "dopo_perdita", "dopo_recupero")
COMPETENZE = ("ins_tecnico", "ins_tattico", "prep_fisica", "sviluppo", "analisi", "piano", "lettura",
              "sostituzioni", "motivazione", "comunicazione", "flessibilita")


@dataclass
class Allenatore:
    id: str
    nome: str
    fil: dict
    comp: dict
    modulo: str = "4-4-2"
    compiti: tuple = ()
    giovani: float = 50.0       # ALL029 preferenza per i giovani
    dissonanza: float = 0.0     # punti persi da tutti per richieste del mandato lontane dalla filosofia (LEG32)
    bonus_giovani: float = 0.0  # vantaggio dei giovani nella scelta dell'undici (mandato, LEG32)
    rotazione: float = 50.0     # ALL030 propensione alla rotazione (LEG55)

    @property
    def indice(self):
        return statistics.fmean(self.comp.values())

    @property
    def dim(self):
        f = self.fil
        m = lambda a, b: (f[a] + f[b]) / 2
        return {"DIM01": m("verticalita", "liberta"), "DIM02": f["verticalita"], "DIM03": 100 - f["ritmo"],
                "DIM04": m("verticalita", "dopo_recupero"), "DIM05": 100 - f["ampiezza"], "DIM06": f["liberta"],
                "DIM07": m("liberta", "dopo_recupero"), "DIM08": m("ritmo", "verticalita"),
                "DIM09": m("linea", "pressing"), "DIM10": f["pressing"]}

    @classmethod
    def generico(cls, id_, nome, indice, rnd):
        """Tecnico senza scheda (generato o traghettatore): filosofia casuale, competenze vicine all'indice."""
        fil = {k: max(10, min(90, round(rnd.gauss(50, 15)))) for k in FILOSOFIA if k != "marcatura"}
        fil["marcatura"] = "Zona"
        comp = {k: max(20, min(98, round(rnd.gauss(indice, 4)))) for k in COMPETENZE}
        giovani = max(10, min(90, round(rnd.gauss(55, 15))))
        rotazione = max(10, min(90, round(rnd.gauss(50, 15))))
        return cls(id_, nome, fil, comp, rnd.choice(MODULI_COMUNI), (), giovani, rotazione=rotazione)


def _tabella_modelli(ws, titolo):
    righe = list(ws.iter_rows(values_only=True))
    k = next(i for i, r in enumerate(righe) if r[0] == titolo)
    intestazioni = righe[k + 2]
    dati = {}
    for r in righe[k + 3:]:
        if not r[0]:
            break
        dati[r[0]] = dict(zip(intestazioni, r))
    return dati


def carica_schede(percorso=VALORI):
    """Tutti i calciatori di Calciatori_valori.xlsx: capacità, tendenze, posizioni e valore per posizione."""
    import simula_draft  # import qui: simula_draft usa questo modulo
    valori = simula_draft.leggi_valori(percorso)
    wb = openpyxl.load_workbook(percorso, read_only=True)
    righe = wb["Capacità"].iter_rows(values_only=True)
    codici = next(righe)
    next(righe)
    cap = {r[0]: {c: float(v) for c, v in zip(codici[3:], r[3:]) if v is not None} for r in righe if r[0]}
    medie = {p: {c: float(v) for c, v in d.items() if str(c).startswith("TAT")}
             for p, d in _tabella_modelli(wb["Modelli"], "Tendenze medie per posizione").items()}
    tat, anni = {}, {}
    for foglio, prefissi in (("Calciatori", ("TAT",)), ("Portieri", ("POR",))):
        it = wb[foglio].iter_rows(values_only=True)
        intest = [str(c).split("\n")[0] if c else "" for c in next(it)]
        for r in it:
            d = dict(zip(intest, r))
            if not d.get("ID"):
                continue
            anni[d["ID"]] = int(d["Anno"])
            tat[d["ID"]] = {c: float(v) for c, v in d.items() if c.startswith(prefissi) and isinstance(v, (int, float))}
            if foglio == "Portieri":
                cap[d["ID"]].update(tat[d["ID"]])  # POR001-POR010 sono capacità
                tat[d["ID"]] = {c: tat[d["ID"]].get(c, 50.0) for c in ("POR013", "POR015")}
    wb.close()
    schede = {}
    for i, v in valori.items():
        if i not in cap:
            continue
        schede[i] = Scheda(i, "", v["posizione"], v["secondarie"], v["picco"], v["scarti"], cap[i], tat.get(i, {}),
                           anni.get(i, 0))
    nomi = openpyxl.load_workbook(percorso, read_only=True)["Capacità"].iter_rows(min_row=3, max_col=2, values_only=True)
    for i, n in nomi:
        if i in schede:
            schede[i].nome = n
    return schede, medie


def carica_compiti(percorso=CATALOGO):
    ws = openpyxl.load_workbook(percorso, read_only=True)["Compiti"]
    compiti = {}
    for r in ws.iter_rows(min_row=7, values_only=True):
        if not (r[0] and str(r[0]).startswith("CMP")):
            continue
        richieste = {d: (int(a), int(b)) for d, a, b in re.findall(r"(DIM\d\d)\s*(\d+)\s*[–-]\s*(\d+)", str(r[6]))}
        por = "corta" if "costruzione corta" in str(r[6]) else "rinvio" if "rinvio" in str(r[6]) else ""
        compiti[r[0]] = Compito(r[0], tuple(re.findall(r"[A-Z]{2,3}", str(r[2]))),
                                tuple(re.findall(r"(?:CAL|POR)\d{3}", str(r[5]))), richieste, por)
    return compiti


def carica_allenatori(percorso=ALLENATORI):
    ws = openpyxl.load_workbook(percorso, read_only=True)["Allenatori"]
    tecnici = {}
    for r in ws.iter_rows(min_row=4, values_only=True):
        if not r[0]:
            break
        fil = dict(zip(FILOSOFIA, r[7:18]))
        comp = dict(zip(COMPETENZE, r[22:33]))
        compiti = tuple(c.strip() for c in str(r[42] or "").split(",") if c.strip())
        giovani = float(r[34]) if isinstance(r[34], (int, float)) else 50.0
        rotazione = float(r[35]) if isinstance(r[35], (int, float)) else 50.0
        tecnici[r[0]] = Allenatore(r[0], r[1], fil, comp, modulo_motore(r[18]), compiti, giovani,
                                   rotazione=rotazione)
    return tecnici


@dataclass
class Dati:
    schede: dict
    medie_tendenze: dict
    compiti: dict
    allenatori: dict


def carica_dati():
    schede, medie = carica_schede()
    return Dati(schede, medie, carica_compiti(), carica_allenatori())


# ------------------------------------------------------------------ formazione

class Interprete:
    """Un calciatore in campo in questa partita."""
    __slots__ = ("s", "pos", "lato", "compito", "base", "fatica90", "pen", "entrato", "uscito", "gol", "assist",
                 "tiri", "in_porta", "parate", "occasioni", "dv", "dp", "falli", "gialli", "rosso", "subiti",
                 "adesione", "valore_posto", "vf", "pen0", "rischio", "controllo", "infortunio", "coord", "oltre",
                 "recidiva")

    def __init__(self, scheda, delta, pos, lato, compito, adesione, fatica90, minuto, salute=(0.0, 0.0)):
        """salute: (energia che manca all'inizio, rischio di infortunio[, punti persi per il ritmo partita (LEG108),
        rischio in più degli infortuni senza contatto dopo una lesione muscolare (LEG106)])."""
        self.s, self.pos, self.lato, self.compito = scheda, pos, lato, compito
        ritmo = salute[2] if len(salute) > 2 else 0.0
        self.recidiva = salute[3] if len(salute) > 3 else 1.0
        spost = delta + adesione + scheda.penalita(pos) - ritmo
        self.base = {k: v + spost for k, v in scheda.cap.items()}
        self.adesione, self.fatica90, self.entrato, self.uscito = adesione, fatica90, minuto, None
        self.valore_posto = scheda.valore_in(pos) + delta + adesione - ritmo
        self.gol = self.assist = self.tiri = self.in_porta = self.parate = self.occasioni = 0
        self.dv = self.dp = self.falli = self.gialli = self.subiti = 0
        self.rosso = False
        self.pen0, self.rischio = salute[:2]   # energia che manca già all'inizio (condizione) e rischio di infortunio
        self.pen = self.pen0
        self.controllo, self.infortunio = minuto, None
        self.coord = 0.0   # intesa con i compagni vicini nelle fasi di squadra (LEG70)
        self.oltre = 0.0   # fatica in più per minuto oltre il 90', solo nei supplementari (LEG83)
        self.ricalcola()

    def ricalcola(self):
        """Valori di fase senza fatica (le formule hanno pesi che sommano a 1: la fatica si toglie dopo)."""
        b = self.base
        self.vf = {f: sum((b.get(k, CENTRATE[k]) - CENTRATE[k] if k in CENTRATE else b.get(k, 40.0)) * w
                          for k, w in formula) for f, formula in VALORI_FASE.items()}

    def penalita_fatica(self, minuto):
        pen = self.pen0 + self.fatica90 * max(0.0, minuto - self.entrato) / 90
        if self.oltre and minuto > 90:
            pen += self.oltre * self.fatica90 * max(0.0, minuto - max(90.0, self.entrato)) / 90
        return pen

    def aggiorna(self, minuto):
        self.pen = self.penalita_fatica(minuto)

    def c(self, codice, predefinito=40.0):
        return self.base.get(codice, predefinito) - self.pen

    def v(self, formula):
        b = self.base
        return sum(b.get(k, 40.0) * w for k, w in formula) - self.pen


def tendenza(scheda, tat, spost=None):
    """Tendenza del giocatore: quella di partenza più lo spostamento verso le richieste del tecnico (LEG101)."""
    return scheda.tat.get(tat, 50.0) + (spost.get(tat, 0.0) if spost else 0.0)


def punteggio_compito(scheda, compito, req_squadra, spost=None):
    """Quanto un calciatore è adatto a un compito: capacità richieste e tendenze vicine alle richieste."""
    cap = statistics.fmean(scheda.cap.get(c, 40.0) for c in compito.capacita) if compito.capacita else 50.0
    dist = 0.0
    for d, (a, b) in compito.richieste.items():
        t = tendenza(scheda, DIM_TAT[d], spost)
        dist += max(0.0, a - t, t - b)
    if compito.por015:
        t = scheda.tat.get("POR015", 50.0)
        dist += max(0.0, 50 - t) if compito.por015 == "corta" else max(0.0, t - 50)
    return cap - 0.15 * dist


def assegna_compiti(posti, schede, allenatore, dati, spostamenti=None):
    """Un compito per giocatore: prima i compiti preferiti del tecnico, poi il più adatto per posizione.
    spostamenti: {id: spostamenti delle tendenze} (LEG101)."""
    sp = spostamenti or {}
    compiti = [None] * len(posti)
    for cid in allenatore.compiti:
        c = dati.compiti.get(cid)
        if not c:
            continue
        candidati = [j for j, p in enumerate(posti) if compiti[j] is None and p in c.posizioni]
        if candidati:
            j = max(candidati, key=lambda j: punteggio_compito(schede[j], c, None, sp.get(schede[j].id)))
            compiti[j] = cid
    for j, p in enumerate(posti):
        if compiti[j] is None:
            adatti = [c for c in dati.compiti.values() if p in c.posizioni]
            if p == "POR":  # portiere: decide anche il tecnico
                corta = allenatore.fil["costruzione"] >= 55
                adatti = [c for c in adatti if (c.por015 == "corta") == corta] or adatti
            compiti[j] = (max(adatti, key=lambda c: punteggio_compito(schede[j], c, None, sp.get(schede[j].id))).id
                          if adatti else "")
    return compiti


def richieste_tendenze(pos, compito, allenatore, dati):
    """Tendenza che il tecnico chiede in ogni dimensione a chi gioca in quel posto con quel compito."""
    medie = dati.medie_tendenze.get(pos, {})
    c = dati.compiti.get(compito)
    esito = {}
    for d, tat in DIM_TAT.items():
        if c and d in c.richieste:
            a, b = c.richieste[d]
            esito[d] = (a + b) / 2
        else:
            esito[d] = medie.get(tat, 50.0) + 0.6 * (allenatore.dim[d] - 50)
    return esito


def adesione(scheda, pos, compito, allenatore, dati, spost=None):
    """Punti persi giocando contro le proprie tendenze (0 se coerente, fino a −4); spost: spostamenti delle
    tendenze verso le richieste del tecnico (LEG101)."""
    if pos == "POR":
        return 0.0
    richieste = richieste_tendenze(pos, compito, allenatore, dati)
    dist = [abs(tendenza(scheda, tat, spost) - richieste[d]) for d, tat in DIM_TAT.items()]
    scala = 1.3 - 0.6 * statistics.fmean((allenatore.comp["ins_tattico"], allenatore.comp["comunicazione"],
                                          allenatore.comp["flessibilita"])) / 100
    stile = -0.25 * (statistics.fmean(dist) - 13) * scala
    if stile < 0:   # LEG76: la disciplina tattica (CAL045) cambia la penalità da +10% a −10%
        stile *= DISCIPLINA_MASSIMA - 2 * (DISCIPLINA_MASSIMA - 1) * scheda.cap.get("CAL045", 50.0) / 100
    return max(-4.0, min(0.5, stile))


def schiera(rosa, posti, bonus=None):
    """Abbinamento goloso giocatore-posto. rosa: lista di (Scheda, delta). Restituisce (media, {posto: indice}).
    bonus: {id: punti} in più nella scelta (giovani con il mandato), non nel valore."""
    if bonus:
        coppie = sorted(((s.valore_in(p) + d + bonus.get(s.id, 0.0), i, j) for i, (s, d) in enumerate(rosa)
                         for j, p in enumerate(posti)), reverse=True)
    else:
        coppie = sorted(((s.valore_in(p) + d, i, j) for i, (s, d) in enumerate(rosa) for j, p in enumerate(posti)),
                        reverse=True)
    usati_g, scelta, totale = set(), {}, 0.0
    for v, i, j in coppie:
        if i not in usati_g and j not in scelta:
            usati_g.add(i)
            scelta[j] = i
            totale += v
            if len(scelta) == len(posti):
                break
    return totale / len(posti), scelta


def scegli_modulo(rosa, allenatore, bonus=None):
    """Il modulo del tecnico; un tecnico flessibile passa a un modulo comune se la rosa vi si adatta meglio."""
    proprio = allenatore.modulo
    media, scelta = schiera(rosa, MODULI_MOTORE[proprio], bonus)
    migliore = (media, proprio, scelta)
    for nome in MODULI_COMUNI:
        if nome != proprio:
            m, s = schiera(rosa, MODULI_MOTORE[nome], bonus)
            if m > migliore[0]:
                migliore = (m, nome, s)
    soglia = 3.0 * (1 - allenatore.comp["flessibilita"] / 100)
    if migliore[0] - media > soglia:
        return migliore[1], migliore[2]
    return proprio, scelta


@dataclass
class Formazione:
    """Undici, compiti e panchina decisi prima della partita (riutilizzabile tra partite)."""
    modulo: str
    titolari: list    # (Scheda, delta, posto, lato, compito, adesione)
    panchina: list    # (Scheda, delta)


def prepara_formazione(rosa, allenatore, dati, panchina_max=9, giovani=frozenset(), riposo=None, spostamenti=None,
                       affiatati=None):
    """giovani: id dei giovani della rosa, favoriti nella scelta se il tecnico ha accettato il mandato (LEG32).
    riposo: {id: punti} di svantaggio nella scelta per chi ha la condizione bassa (rotazione, LEG55).
    spostamenti: {id: spostamenti delle tendenze} (LEG101). affiatati: {id: punti} di vantaggio nella scelta per
    l'intesa con i titolari della partita prima (LEG102)."""
    bonus = dict.fromkeys(giovani, allenatore.bonus_giovani) if allenatore.bonus_giovani and giovani else None
    if riposo:
        bonus = dict(bonus or {})
        for i, p in riposo.items():
            bonus[i] = bonus.get(i, 0.0) - p
    if affiatati:
        bonus = dict(bonus or {})
        for i, p in affiatati.items():
            bonus[i] = bonus.get(i, 0.0) + p
    modulo, scelta = scegli_modulo(rosa, allenatore, bonus)
    posti = MODULI_MOTORE[modulo]
    schede = [rosa[scelta[j]][0] for j in range(len(posti))]
    compiti = assegna_compiti(posti, schede, allenatore, dati, spostamenti)
    sp = spostamenti or {}
    visti, titolari = {}, []
    for j, p in enumerate(posti):
        s, d = rosa[scelta[j]]
        visti[p] = visti.get(p, 0) + 1
        lato = ("sx" if visti[p] == 1 else "dx") if p in LATI_DOPPI and posti.count(p) == 2 else "c"
        titolari.append((s, d, p, lato, compiti[j],
                         adesione(s, p, compiti[j], allenatore, dati, sp.get(s.id)) - allenatore.dissonanza))
    usati = set(scelta.values())
    resto = sorted((rosa[i] for i in range(len(rosa)) if i not in usati),
                   key=lambda x: -(x[0].livello + x[1]))
    portieri = [x for x in resto if x[0].posizione == "POR"][:1]
    panchina = portieri + [x for x in resto if x not in portieri][:panchina_max - len(portieri)]
    return Formazione(modulo, titolari, panchina)


def valore_formazione(rosa, allenatore, dati, giovani=frozenset()):
    """Valore medio dell'undici che il tecnico schiera: valore nel posto più adesione (senza fatica né stile)."""
    f = prepara_formazione(rosa, allenatore, dati, giovani=giovani)
    return statistics.fmean(s.valore_in(p) + d + ad for s, d, p, _, _, ad in f.titolari)


# ------------------------------------------------------------------ mandato al tecnico (LEG32)
# Il direttore sportivo può chiedere un modulo, una dimensione di gioco e più minuti ai giovani. Modulo e dimensione
# consumano la tolleranza del tecnico (dalla flessibilità, ALL027): chi è identitario rifiuta, chi è flessibile
# accetta. I giovani dipendono dalla sua preferenza (ALL029). Ogni richiesta accettata lontana dalla sua filosofia
# costa a tutti un po' di adesione (MOT023), meno se comunica bene (ALL025). Valori da tarare.
MANDATO_PASSO = 20             # punti di filosofia di una richiesta di dimensione
TOLLERANZA = (25, 0.6)         # flessibilità sotto la quale non cambia nulla; punti di tolleranza per punto sopra
DISTANZA_MODULO = (15, 30)     # distanza di un altro modulo: stessa linea difensiva, linea diversa
GIOVANI_ACCETTA = 45           # preferenza per i giovani + metà della flessibilità sopra 50 che serve per accettare
ETA_GIOVANI = 22               # giovani: fino a questa età
BONUS_GIOVANI = 6.0            # punti di vantaggio nella scelta dell'undici
DISSONANZA = 0.15              # punti persi da tutti per 20 punti di distanza, con comunicazione 50
                               # (0,5 provato il 07/12/2026: costava più di quanto l'adattamento rendesse)
DIM_FILOSOFIA = {              # tratti di filosofia che formano ogni dimensione (segno: verso)
    "DIM01": (("verticalita", 1), ("liberta", 1)), "DIM02": (("verticalita", 1),), "DIM03": (("ritmo", -1),),
    "DIM04": (("verticalita", 1), ("dopo_recupero", 1)), "DIM05": (("ampiezza", -1),), "DIM06": (("liberta", 1),),
    "DIM07": (("liberta", 1), ("dopo_recupero", 1)), "DIM08": (("ritmo", 1), ("verticalita", 1)),
    "DIM09": (("linea", 1), ("pressing", 1)), "DIM10": (("pressing", 1),)}


@dataclass
class Mandato:
    """Fino a 3 richieste, una per tipo. dimensione: (DIMxx, +1 per di più, -1 per di meno)."""
    modulo: str | None = None
    dimensione: tuple | None = None
    giovani: bool = False

    def richieste(self):
        return [k for k in ("modulo", "dimensione", "giovani") if getattr(self, k)]


def tolleranza(allenatore):
    zero, pendenza = TOLLERANZA
    return max(0.0, pendenza * (allenatore.comp["flessibilita"] - zero))


def linea_difensiva(modulo):
    return MODULI_MOTORE[modulo].count("DC")


def applica_mandato(allenatore, mandato):
    """Il tecnico com'è in campo dopo il mandato ed esito {richiesta: quota accettata da 0 a 1}.
    Ordine: modulo, dimensione, giovani; modulo e dimensione consumano la stessa tolleranza."""
    if mandato is None or not mandato.richieste():
        return allenatore, {}
    c = allenatore.comp
    resto, distanza, esito = tolleranza(allenatore), 0.0, {}
    fil, modulo, bonus = dict(allenatore.fil), allenatore.modulo, 0.0
    if mandato.modulo:
        if mandato.modulo == allenatore.modulo:
            esito["modulo"] = 1.0
        else:
            d = DISTANZA_MODULO[linea_difensiva(mandato.modulo) != linea_difensiva(allenatore.modulo)]
            esito["modulo"] = float(d <= resto)
            if d <= resto:
                modulo, resto, distanza = mandato.modulo, resto - d, distanza + d
    if mandato.dimensione:
        dim, verso = mandato.dimensione
        passo = min(MANDATO_PASSO, resto)
        if passo >= MANDATO_PASSO / 2:  # accetta anche in parte, fino a dove arriva
            for k, segno in DIM_FILOSOFIA[dim]:
                fil[k] = max(0, min(100, fil[k] + verso * segno * passo))
            resto, distanza = resto - passo, distanza + passo
            esito["dimensione"] = passo / MANDATO_PASSO
        else:
            esito["dimensione"] = 0.0
    if mandato.giovani:
        accetta = allenatore.giovani + 0.5 * (c["flessibilita"] - 50) >= GIOVANI_ACCETTA
        esito["giovani"] = float(accetta)
        if accetta:
            bonus = BONUS_GIOVANI
            distanza += max(0.0, 50 - allenatore.giovani) / 2
    dissonanza = DISSONANZA * distanza / 20 * (1.3 - 0.6 * c["comunicazione"] / 100)
    return replace(allenatore, fil=fil, modulo=modulo, dissonanza=dissonanza, bonus_giovani=bonus), esito


# ------------------------------------------------------------------ squadra in partita

def scegli(pool, rnd):
    giocatori, cumulati = pool
    if not giocatori:
        return None
    return giocatori[bisect.bisect_right(cumulati, rnd() * cumulati[-1])]


class InCampo:
    def __init__(self, nome, formazione, allenatore, casa, salute=None, intesa=None, staff=None):
        """casa: True, False, oppure None in campo neutro (finale di coppa).
        salute: {id: (energia che manca all'inizio, rischio di infortunio)}; None = senza salute e infortuni.
        intesa: intesa.StatoIntesa della carriera (LEG68-LEG72); None = senza intesa né familiarità.
        staff: staff medico del club {prep, riab, diag} per gli infortuni senza contatto (LEG85); None = senza."""
        self.nome, self.formazione, self.all, self.casa = nome, formazione, allenatore, casa
        self.intesa = intesa
        self.andata = 0   # nel ritorno di una sfida dei playoff: i gol segnati all'andata (conta il totale)
        self.vantaggio_casa = 0.0 if casa is None else CASA if casa else -CASA
        f, c = allenatore.fil, allenatore.comp
        self.fattore_fatica = (0.85 + 0.3 * f["pressing"] / 100) * (1.15 - 0.3 * c["prep_fisica"] / 100)
        self.salute = salute
        self.senza_contatto = senza_contatto(preparazione(allenatore, staff), staff)
        self.campo = [Interprete(s, d, p, l, cmp, self.adesione(ad, s), self.fatica90(s, d), 0, self.stato(s))
                      for s, d, p, l, cmp, ad in formazione.titolari]
        self.panchina = list(formazione.panchina)
        self.usciti = []
        self.cambi = self.finestre = self.mancanti = 0
        self.massimo_cambi, self.massimo_finestre = CAMBI_MASSIMI, 3   # +1 e +1 nei supplementari (LEG83)
        self.gol = 0
        self.stat = dict.fromkeys(("tiri", "in_porta", "xg", "falli", "gialli", "rossi", "corner", "rigori",
                                   "tempo", "possessi", "gol_testa", "gol_fuori", "gol_rigore", "gol_piazzato"), 0)
        self.stat["xg"] = 0.0
        self.stat["infortuni"] = 0
        self.mod_att = self.mod_def = 0.0
        self.extra = self.spinta = 0.0   # LEG116-LEG118: morale (logit su attacco e difesa) e approccio
        self.approccio = None
        self.calci, self.finali = {}, {}   # LEG174-LEG175: chi calcia e che cosa fare nel finale, se lo ha detto l'utente
        self.stile()

    def adesione(self, ad, s):
        """Con la familiarità con il sistema del tecnico la penalità di stile cala (LEG71)."""
        return ad if self.intesa is None else self.intesa.adesione(ad, self.all.dissonanza, s.id)

    def fatica90(self, s, d):
        return 6.0 * (1.4 - (s.cap.get("CAL034", 50) + d) / 100) * self.fattore_fatica

    def stato(self, s):
        return self.salute.get(s.id, (0.0, 1.0)) if self.salute is not None else (0.0, 0.0)

    @property
    def portiere(self):
        return next((g for g in self.campo if g.pos == "POR"), self.campo[0])

    def stile(self):
        """Parametri di gioco dalla filosofia del tecnico."""
        f = self.all.fil
        self.p_lancio = max(0.03, min(0.5, 0.10 + 0.30 * f["verticalita"] / 100 - 0.22 * f["costruzione"] / 100))
        self.press_logit = 0.55 * (f["pressing"] - 50) / 50 + 0.15 * (f["linea"] - 50) / 50
        self.spazi_concessi = 0.25 * max(0.0, (f["pressing"] - 50) / 50) * (1 - 0.5 * f["compattezza"] / 100)
        self.p_largo = 0.25 + 0.45 * f["ampiezza"] / 100
        self.pazienza = 0.55 * (1 - f["ritmo"] / 100) + 0.30 * f["costruzione"] / 100
        self.ritmo = 1.15 - 0.30 * f["ritmo"] / 100
        self.slancio = 0.20 * (f["ritmo"] - 50) / 50  # ritmo alto: difesa avversaria meno ordinata
        self.p_contro = 0.20 + 0.60 * f["dopo_recupero"] / 100
        self.bonus_contro = 0.55
        self.riorganizza = 0.35 * f["compattezza"] / 100 + 0.15 * (1 - f["dopo_perdita"] / 100)
        self.contropressing = 0.04 + 0.14 * f["dopo_perdita"] / 100
        self.linea_alta = (f["linea"] - 50) / 50
        self.aggressivita = 0.8 + 0.4 * self.all.dim["DIM09"] / 100
        c = self.all.comp
        self.bonus_tecnico = 0.15 * ((c["analisi"] + c["piano"]) / 2 - 70) / 30

    def valuta(self, minuto):
        """Valori di fase con la fatica di questo minuto; gruppi e scelte solo se è cambiata la formazione."""
        for g in self.campo:
            g.aggiorna(minuto)
        if not getattr(self, "composta", False):
            self.componi()
        self.r = {}
        for chiave, (gioc, pesi, tot) in self.gruppi.items():
            fase, lato = chiave
            if tot and fase in VALORI_FASE:
                if self.intesa is not None and fase in FASI_INTESA:
                    valore = sum(w * (g.vf[fase] - g.pen + g.coord) for g, w in zip(gioc, pesi)) / tot
                else:
                    valore = sum(w * (g.vf[fase] - g.pen) for g, w in zip(gioc, pesi)) / tot
            else:
                valore = 40.0
            if lato is None:
                self.r[fase] = valore
            else:
                self.r.setdefault(fase, {})[lato] = valore

    def componi(self):
        """Chi partecipa a ogni fase e con quale peso; rigoristi e battitori; canali di rifinitura."""
        self.composta = True
        if self.intesa is not None:   # intesa con i compagni vicini, ricalcolata a ogni cambio (LEG70)
            in_campo = [(g.s.id, g.pos) for g in self.campo]
            for g in self.campo:
                g.coord = self.intesa.effetto(g.s.id, g.pos, in_campo)
        self.gruppi, self.pool = {}, {}
        for fase, pesi_pos in PESI.items():
            per_lato = fase in FASI_PER_LATO
            for lato in (("sx", "c", "dx") if per_lato else (None,)):
                gioc, pesi, cum, tot = [], [], [], 0.0
                for g in self.campo:
                    w = pesi_pos.get(g.pos, 0.0) * COMPITO.get((fase, g.compito), 1.0)
                    if per_lato:
                        if lato == "c":
                            w *= 1.0 if g.lato == "c" else 0.3
                        else:
                            w *= 1.0 if g.lato == lato else (0.25 if g.lato == "c" else 0.0)
                    if w <= 0:
                        continue
                    if fase in SCELTA_TIRATORE:
                        cap, esp = SCELTA_TIRATORE[fase]
                        w *= (max(10.0, g.base.get(cap, 40.0)) / 70) ** esp
                    tot += w
                    gioc.append(g)
                    pesi.append(w)
                    cum.append(tot)
                self.gruppi[(fase, lato)] = (gioc, pesi, tot)
                if per_lato:
                    self.pool.setdefault(fase, {})[lato] = (gioc, cum)
                else:
                    self.pool[fase] = (gioc, cum)
        por = self.portiere
        self.gk_alte = por.base.get("POR006", 50.0) - 70
        self.gk_profondita = por.base.get("POR008", 50.0) - 70
        self.gk_org = por.base.get("POR010", 50.0) - 70
        self.p_lancio_gk = 0.12 if por.compito == "CMP14" else 0.0
        movimento = [g for g in self.campo if g.pos != "POR"] or self.campo
        self.rigorista = self.calcia("rigori", movimento)
        self.punizionista = self.calcia("punizioni", movimento)
        self.battitore = max(movimento, key=lambda g: g.base.get("CAL051", 0))
        # superiorità numerica: quanti giocatori occupano ogni fascia, il centrocampo e l'area
        self.n_lato = {l: sum(1 for g in self.campo if g.lato == l and g.pos != "POR") for l in ("sx", "dx")}
        self.n_centro = sum(1.0 if g.pos in ("MED", "CC", "TRQ") else 0.5 if g.pos == "ALA" else 0.0 for g in self.campo)
        self.n_punte = sum(1 for g in self.campo if g.pos == "ATT")
        self.n_centrali = sum(1 for g in self.campo if g.pos == "DC")
        # canali di rifinitura
        f = self.all.fil
        lib = 0.6 + 0.8 * f["liberta"] / 100
        tat = lambda gruppo, t: statistics.fmean([g.s.tat.get(t, 50.0) for g in gruppo]) / 100 if gruppo else 0.5
        self.canali_largo = {}
        quote = {}
        for lato in ("sx", "dx"):
            esterni = [g for g in self.campo if g.lato == lato]
            quote[lato] = sum(PESI["cross"].get(g.pos, 0) + PESI["dribbling"].get(g.pos, 0) for g in esterni) + 0.2
            pesi = (("cross", 1.0 + 0.6 * (1 - f["liberta"] / 100)),
                    ("dribbling", 0.4 + 1.0 * tat(esterni, "TAT008") * lib),
                    ("combinazione", 0.5 + 0.6 * f["costruzione"] / 100))
            self.canali_largo[lato] = self._cumula(pesi)
        self.quota_sx = quote["sx"] / (quote["sx"] + quote["dx"])
        centrali = [g for g in self.campo if g.pos in ("CC", "TRQ", "MED")]
        attaccanti = [g for g in self.campo if g.pos in ("TRQ", "ATT", "ALA")]
        lungo = max((g.base.get("CAL019", 40.0) for g in self.campo if g.pos != "POR"), default=50.0)
        pesi = (("filtrante", 0.4 + 0.8 * f["verticalita"] / 100 + 0.4 * tat(centrali, "TAT001")),
                ("dribbling", 0.3 + 0.8 * tat(attaccanti, "TAT008") * lib),
                ("combinazione", 0.6 + 0.6 * (1 - f["verticalita"] / 100) + 0.3 * f["costruzione"] / 100),
                ("lungo", max(0.10, 0.26 + 0.40 * (lungo - 70) / 30)))
        self.canali_centro = self._cumula(pesi)

    def calcia(self, quale, movimento):
        """LEG174: chi l'utente ha scelto, se è in campo; altrimenti il più bravo tra chi c'è."""
        voluto = self.calci.get(quale)
        return (next((g for g in movimento if g.s.id == voluto), None)
                or max(movimento, key=lambda g: g.base.get(tattica.CALCI[quale], 0)))

    @staticmethod
    def _cumula(pesi):
        nomi, cum, t = [], [], 0.0
        for n, w in pesi:
            t += w
            nomi.append(n)
            cum.append(t)
        return nomi, cum


# ------------------------------------------------------------------ partita

class Partita:
    def __init__(self, casa, ospite, seme, registro=False):
        """casa, ospite: InCampo. registro=True conserva la cronaca degli eventi principali (MOT016)."""
        self.casa, self.ospite = casa, ospite
        self.rng = random.Random(seme)
        self.rnd = self.rng.random
        self.registro = [] if registro else None
        self.t = 0.0
        self.tempo = 1
        self.durata = 90      # 120 con i supplementari (LEG83)
        self.oltre = 0.0

    @property
    def minuto(self):
        return min(self.t / 60, 45.0) if self.tempo == 1 else 45 + (self.t - 2700) / 60

    def nota(self, squadra, testo):
        if self.registro is not None:
            self.registro.append((int(self.minuto) + 1, squadra.nome, testo))

    def altra(self, s):
        return self.ospite if s is self.casa else self.casa

    # -------------------------------------------- confronti
    def duello(self, A, D, fase, a, d, extra=0.0, lato="c"):
        """Esito di una fase. Restituisce 'ok', 'no' oppure 'fallo'."""
        rnd = self.rnd
        dfase = DIFESA_DI[fase]
        if rnd() < FALLO[fase] * D.aggressivita:
            pool = D.pool[dfase][OPPOSTO[lato]] if dfase in FASI_PER_LATO else D.pool[dfase]
            colpevole = scegli(pool, rnd) or D.campo[-1]
            self.fallo(D, colpevole)
            if A.salute is not None:
                afase = "testa" if fase == "cross" else ("rifinitore" if fase == "filtrante" else fase)
                if fase == "lancio":
                    afase = "bersaglio"
                pa = A.pool[afase][lato] if afase in FASI_PER_LATO else A.pool[afase]
                vittima = scegli(pa, rnd)
                if vittima is not None and vittima in A.campo and rnd() < INFORTUNIO_CONTATTO * vittima.rischio:
                    self.infortunio(A, vittima, "contatto")
            return "fallo"
        x = (BASE[fase] + K * (a - d) + extra + A.mod_att - D.mod_def + A.vantaggio_casa
             - INFERIORITA * (A.mancanti - D.mancanti))
        ok = rnd() < sig(x)
        afase = "testa" if fase == "cross" else ("rifinitore" if fase == "filtrante" else fase)
        if fase == "lancio":
            afase = "bersaglio"
        pa = A.pool[afase][lato] if afase in FASI_PER_LATO else A.pool[afase]
        pd = D.pool[dfase][OPPOSTO[lato]] if dfase in FASI_PER_LATO else D.pool[dfase]
        ga, gd = scegli(pa, rnd), scegli(pd, rnd)
        if ok:
            if ga:
                ga.dv += 1
            if gd:
                gd.dp += 1
        else:
            if ga:
                ga.dp += 1
            if gd:
                gd.dv += 1
        return "ok" if ok else "no"

    def fallo(self, D, g):
        D.stat["falli"] += 1
        g.falli += 1
        self.t += DURATA["fallo"]
        rnd = self.rnd
        if rnd() < ROSSO_DIRETTO:
            self.espelli(D, g, "rosso diretto")
        elif rnd() < GIALLO * (0.7 + 0.6 * g.s.tat.get("TAT012", 50.0) / 100) * (0.30 if g.gialli else 1.0):
            g.gialli += 1
            D.stat["gialli"] += 1
            self.nota(D, f"giallo a {g.s.nome}")
            if g.gialli == 2:
                self.espelli(D, g, "secondo giallo")

    def espelli(self, D, g, motivo):
        if g not in D.campo:
            return
        g.rosso = True
        D.stat["rossi"] += 1
        self.nota(D, f"espulso {g.s.nome} ({motivo})")
        self.togli(D, g)

    def togli(self, D, g):
        """Fuori senza cambio (espulso, o infortunato a cambi finiti): la squadra resta in dieci."""
        g.uscito = self.minuto
        D.campo.remove(g)
        D.usciti.append(g)
        D.mancanti += 1
        if g.pos == "POR":  # entra il portiere di riserva al posto di un giocatore di movimento
            riserva = next((x for x in D.panchina if x[0].posizione == "POR"), None)
            if riserva and D.cambi < D.massimo_cambi and len(D.campo) > 1:
                fuori = min((x for x in D.campo), key=lambda x: x.valore_posto)
                self.sostituisci(D, fuori, riserva, "POR", "c", "CMP14")
            elif D.campo:
                sost = max(D.campo, key=lambda x: x.base.get("CAL027", 0))
                sost.pos = "POR"
                sost.base = {k: v - 30 for k, v in sost.base.items()}
                for k in ("POR001", "POR002", "POR003", "POR004", "POR005", "POR006", "POR007", "POR008"):
                    sost.base[k] = 25.0
                sost.ricalcola()
        D.composta = False
        D.valuta(self.minuto)

    def infortunio(self, S, g, tipo):
        """LEG54: esce con un cambio forzato (conta tra i 5); a cambi finiti la squadra resta in dieci."""
        if g not in S.campo or g.infortunio:
            return
        g.infortunio = tipo
        S.stat["infortuni"] += 1
        self.nota(S, f"infortunio a {g.s.nome}" + (" (contrasto)" if tipo == "contatto" else ""))
        por = g.pos == "POR"
        entra = None
        if S.cambi < S.massimo_cambi:
            adatti = [x for x in S.panchina if (x[0].posizione == "POR") == por]
            entra = max(adatti, key=lambda x: x[0].valore_in(g.pos) + x[1], default=None)
        if entra is not None:
            self.sostituisci(S, g, entra, g.pos, g.lato, g.compito)
            S.valuta(self.minuto)
        else:
            self.togli(S, g)

    def controlla_infortuni(self, S):
        """Infortuni senza contatto dall'ultimo controllo: più probabili con poca energia (LEG53)."""
        if S.salute is None:
            return
        m = self.minuto
        for g in list(S.campo):
            durata = m - g.controllo
            if durata <= 0:
                continue
            g.controllo = m
            energia = 1 + g.penalita_fatica(m) / 3
            p = INFORTUNIO_SFORZO * g.rischio * g.recidiva * S.senza_contatto * energia * durata / 90
            if self.rnd() < p:
                self.infortunio(S, g, "sforzo")

    def sostituisci(self, S, fuori, entra, pos, lato, compito):
        s, d = entra
        S.panchina.remove(entra)
        ad = (adesione(s, pos, compito, S.all, self.dati, S.intesa.tendenze(s.id) if S.intesa is not None else None)
              if getattr(self, "dati", None) else 0.0)
        ad = S.adesione(ad - S.all.dissonanza, s) + S.all.dissonanza if S.intesa is not None else ad
        nuovo = Interprete(s, d, pos, lato, compito, ad, S.fatica90(s, d), self.minuto, S.stato(s))
        nuovo.oltre = self.oltre
        fuori.uscito = self.minuto
        S.campo[S.campo.index(fuori)] = nuovo
        S.usciti.append(fuori)
        S.cambi += 1
        S.composta = False
        self.nota(S, f"entra {s.nome} per {fuori.s.nome}")

    # -------------------------------------------- possesso
    def possesso(self, A, D, linea, trans):
        """Gioca un possesso di A. Restituisce (prossima squadra in possesso, fascia di partenza, transizione)."""
        rnd = self.rnd
        A.stat["possessi"] += 1
        inizio = self.t
        spazi = 0.0
        try:
            while True:
                if linea == 0:
                    if trans:  # contropiede da dietro: si salta la costruzione
                        linea = 1
                        continue
                    if rnd() < max(A.p_lancio, A.p_lancio_gk) + (0.10 if A.mod_att > 0.05 else 0.0):
                        self.t += DURATA["lancio"] * A.ritmo
                        e = self.duello(A, D, "lancio", 0.5 * A.r["lancio"] + 0.5 * A.r["bersaglio"], D.r["aereo"])
                        if e == "ok":
                            linea = 2 if rnd() < 0.25 + 0.25 * max(0.0, D.linea_alta) else 1
                            continue
                        if e == "fallo":
                            linea = 1
                            continue
                        return self.perdita(A, D, 1)
                    self.t += DURATA["costruzione"] * A.ritmo
                    e = self.duello(A, D, "costruzione", A.r["costruzione"], D.r["pressing"], -D.press_logit)
                    if e == "ok":
                        linea, spazi = 1, D.spazi_concessi
                        continue
                    if e == "fallo":
                        continue
                    return self.perdita(A, D, 0)
                if linea == 1:
                    self.t += DURATA["risalita"] * A.ritmo
                    extra = (spazi + A.slancio - 0.25 * D.linea_alta
                             + ((A.bonus_contro - D.riorganizza) if trans else 0.0))
                    spazi = 0.0
                    e = self.duello(A, D, "risalita", A.r["risalita"] + SUPERIORITA["centro"] * (A.n_centro - D.n_centro),
                                    D.r["filtro"], extra)
                    if e == "ok":
                        linea = 2
                        continue
                    trans = False
                    if e == "fallo":
                        continue
                    if rnd() < self.p_riciclo(A):
                        linea = 0
                        continue
                    return self.perdita(A, D, 1)
                esito = self.rifinitura(A, D, trans)
                trans = False
                if esito is None:  # pallone tornato indietro, possesso conservato
                    linea = 1
                    self.t += DURATA["risalita"] * A.ritmo
                    continue
                return esito
        finally:
            A.stat["tempo"] += self.t - inizio

    def p_riciclo(self, A):
        p = 0.15 + 0.40 * A.pazienza
        if A.mod_att > 0.05:
            p *= 0.5
        elif A.mod_def > 0.05:
            p *= 1.5
        return min(0.75, p)

    def perdita(self, A, D, zona):
        """A perde palla nella sua fascia 'zona': contropressing, altrimenti riparte D (forse in contropiede)."""
        rnd = self.rnd
        if zona >= 1 and rnd() < A.contropressing * (1 + 0.3 * (A.r["pressing"] - D.r["risalita"]) / 10):
            return A, zona, False
        return D, 2 - zona, rnd() < D.p_contro * (0.6 if zona == 0 else 1.0)

    def rifinitura(self, A, D, trans):
        rnd = self.rnd
        self.t += DURATA["rifinitura"] * A.ritmo
        extra = A.slancio + ((A.bonus_contro - D.riorganizza) if trans else 0.0)
        if rnd() < A.p_largo:
            lato = "sx" if rnd() < A.quota_sx else "dx"
            nomi, cum = A.canali_largo[lato]
        else:
            lato = "c"
            nomi, cum = A.canali_centro
        canale = nomi[bisect.bisect_right(cum, rnd() * cum[-1])]
        if canale == "lungo":
            return self.tiro(A, D, "fuori", scegli(A.pool["tiratori"], rnd), None)
        if canale == "cross":
            a = 0.55 * A.r["cross"][lato] + 0.45 * A.r["testa"]
            d = D.r["difesa_area"] + 0.15 * D.gk_alte + 0.05 * D.gk_org
        elif canale == "filtrante":
            a = 0.5 * A.r["rifinitore"] + 0.5 * A.r["taglio"]
            d = D.r["copertura"] + 0.10 * D.gk_profondita - 3.0 * D.linea_alta + 0.05 * D.gk_org
        elif canale == "dribbling":
            a = A.r["dribbling"][lato]
            d = D.r["uno_contro_uno"][OPPOSTO[lato]]
        else:
            a = A.r["combinazione"]
            d = D.r["chiusura"] + 0.05 * D.gk_org
        if lato != "c" and canale in ("cross", "dribbling"):
            a += SUPERIORITA["fascia"] * (A.n_lato[lato] - D.n_lato[OPPOSTO[lato]])
        if canale in ("cross", "filtrante"):
            a += SUPERIORITA["area"] * (A.n_punte - 1) - SUPERIORITA["area"] * (D.n_centrali - 2)
        e = self.duello(A, D, canale, a, d, extra, lato)
        if e == "fallo":
            if rnd() < RIGORE[canale]:
                return self.rigore(A, D)
            return self.punizione(A, D)
        if e == "ok":
            if canale == "cross":
                crossatore = scegli(A.pool["cross"][lato], rnd)
                if rnd() < 0.6:
                    return self.tiro(A, D, "testa", scegli(A.pool["testa"], rnd), crossatore)
                return self.tiro(A, D, "volo", scegli(A.pool["finalizzatori"], rnd), crossatore)
            if canale == "filtrante":
                rifinitore = scegli(A.pool["rifinitore"], rnd)
                ricevitore = scegli(A.pool["taglio"], rnd)
                if ricevitore is rifinitore:
                    rifinitore = None
                return self.tiro(A, D, "ravvicinato" if rnd() < 0.7 else "area", ricevitore, rifinitore)
            if canale == "dribbling":
                dribblatore = scegli(A.pool["dribbling"][lato], rnd)
                if rnd() < (0.65 if lato == "c" else 0.45):
                    return self.tiro(A, D, "area", dribblatore, None)
                tiratore = scegli(A.pool["finalizzatori"], rnd)
                return self.tiro(A, D, "area", tiratore, dribblatore if dribblatore is not tiratore else None)
            passatore = scegli(A.pool["combinazione"], rnd)
            tiratore = scegli(A.pool["finalizzatori"], rnd)
            if tiratore is passatore:
                tiratore = scegli(A.pool["finalizzatori"], rnd)
            return self.tiro(A, D, "area", tiratore, passatore if passatore is not tiratore else None)
        if canale == "cross" and rnd() < 0.30:
            return self.corner(A, D)
        if rnd() < self.p_riciclo(A):
            return None
        return self.perdita(A, D, 2)

    def tiro(self, A, D, tipo, tiratore, assistente):
        rnd = self.rnd
        self.t += DURATA["tiro"]
        if tiratore is None:
            tiratore = A.campo[-1]
        por = D.portiere
        x = (logit(XG[tipo]) + TIRO_K * (tiratore.v(TIRO_CAP[tipo]) - 70) - PARATA_K * (por.v(PARATA_CAP[tipo]) - 70)
             + 0.5 * (A.mod_att - D.mod_def) + A.vantaggio_casa)
        p = sig(x)
        A.stat["tiri"] += 1
        A.stat["xg"] += p
        A.stat["t_" + tipo] = A.stat.get("t_" + tipo, 0) + 1
        tiratore.tiri += 1
        if assistente:
            assistente.occasioni += 1
        if rnd() < p:
            A.stat["in_porta"] += 1
            tiratore.in_porta += 1
            self.segna(A, D, tiratore, assistente, tipo)
            return D, 0, False
        if rnd() < BLOCCO[tipo]:
            if rnd() < 0.38:
                return self.corner(A, D)
            return self.perdita(A, D, 2)
        if rnd() < IN_PORTA[tipo]:
            A.stat["in_porta"] += 1
            tiratore.in_porta += 1
            por.parate += 1
            r = rnd()
            if r < 0.20:
                return self.corner(A, D)
            if r < 0.28 and tipo != "ribattuta":
                return self.tiro(A, D, "ribattuta", scegli(A.pool["finalizzatori"], rnd), None)
            # LEG76: palla bloccata, il portiere può far ripartire subito in contropiede (rilancio con le mani, POR009)
            return D, 0, rnd() < D.p_contro * RILANCIO * (0.8 + 0.4 * por.c("POR009", 50.0) / 100)
        return D, 0, False

    def segna(self, A, D, tiratore, assistente, tipo):
        A.gol += 1
        tiratore.gol += 1
        if assistente and assistente is not tiratore:
            assistente.assist += 1
        for g in D.campo:
            g.subiti += 1
        chiave = {"testa": "gol_testa", "testa_piazzato": "gol_testa", "fuori": "gol_fuori", "rigore": "gol_rigore",
                  "punizione": "gol_fuori"}.get(tipo)
        if chiave:
            A.stat[chiave] += 1
        if tipo in ("testa_piazzato", "punizione"):
            A.stat["gol_piazzato"] += 1
        self.t += DURATA["gol"]
        extra = f", assist {assistente.s.nome}" if assistente and assistente is not tiratore else ""
        self.nota(A, f"GOL di {tiratore.s.nome} ({tipo}{extra}) {self.casa.gol}-{self.ospite.gol}")
        self.contesto()

    def corner(self, A, D):
        rnd = self.rnd
        self.t += DURATA["corner"]
        A.stat["corner"] += 1
        x = -1.35 + K * (A.r["testa_piazzato"] - D.r["difesa_area"]) + 0.02 * (A.battitore.base.get("CAL051", 60) - 70) \
            - 0.01 * D.gk_alte
        if rnd() < sig(x):
            return self.tiro(A, D, "testa_piazzato", scegli(A.pool["testa_piazzato"], rnd), A.battitore)
        return self.perdita(A, D, 2)

    def punizione(self, A, D):
        rnd = self.rnd
        self.t += DURATA["punizione"]
        if rnd() < 0.20:
            return self.tiro(A, D, "punizione", A.punizionista, None)
        x = -1.65 + K * (A.r["testa_piazzato"] - D.r["difesa_area"]) + 0.02 * (A.punizionista.base.get("CAL049", 60) - 70)
        if rnd() < sig(x):
            return self.tiro(A, D, "testa_piazzato", scegli(A.pool["testa_piazzato"], rnd), A.punizionista)
        return self.perdita(A, D, 2)

    def rigore(self, A, D):
        self.t += DURATA["rigore"]
        A.stat["rigori"] += 1
        self.nota(A, "rigore")
        return self.tiro(A, D, "rigore", A.rigorista, None)

    # -------------------------------------------- contesto e cambi
    def contesto(self):
        m = self.minuto
        for S in (self.casa, self.ospite):
            O = self.altra(S)
            diff = S.gol + S.andata - O.gol - O.andata   # nel ritorno dei playoff conta il totale delle due partite
            att = dif = S.bonus_tecnico + S.extra
            att, dif = att + S.spinta, dif - S.spinta   # LEG116: approccio della partita
            if m >= 60 and diff < 0:
                a, d = tattica.finale(S.finali, "sotto")   # LEG175
                att, dif = att + a, dif + d
            if m >= 70 and diff > 0:
                a, d = tattica.finale(S.finali, "sopra")
                att, dif = att + a, dif + d
            if m >= PAREGGIO[0] and diff == 0:  # pareggio nel finale: nessuno vuole perdere
                prudenza = PAREGGIO[1] if self.tempo <= 2 else PAREGGIO_SUPPLEMENTARI
                a, d = tattica.finale(S.finali, "pari")
                att, dif = att + a * prudenza, dif + d * prudenza
            if self.tempo >= 2 and getattr(S, "diff_intervallo", 1) <= 0:
                lett = 0.15 * (S.all.comp["lettura"] - 70) / 30
                att, dif = att + lett, dif + lett
            if m >= 75 and diff <= 0:
                mot = 0.15 * (S.all.comp["motivazione"] - 70) / 30
                att, dif = att + mot, dif + mot
            S.mod_att, S.mod_def = att, dif
            S.ritmo_stato = 1.1 if (m >= 70 and diff > 0) else 1.0

    def cambi(self, S, pausa=False):
        """Il tecnico cambia i giocatori più stanchi o meno utili, se in panchina c'è di meglio.
        pausa: prima dei supplementari o tra i due tempi supplementari, senza consumare finestre (LEG83)."""
        m = self.minuto
        if S.cambi >= S.massimo_cambi or not S.panchina:
            return
        if m > 50 and S.finestre >= S.massimo_finestre and not pausa:
            return
        rumore = (100 - S.all.comp["sostituzioni"]) / 25
        soglia = 3.0 if m < 50 else 1.0
        fatti = 0
        candidati = []
        for g in S.campo:
            if g.pos == "POR" or g.entrato > 0:  # chi è entrato dalla panchina resta in campo
                continue
            attuale = g.valore_posto - g.penalita_fatica(m) - (1.5 if g.gialli else 0.0)
            migliore = max((x for x in S.panchina if x[0].posizione != "POR"),
                           key=lambda x: x[0].valore_in(g.pos) + x[1], default=None)
            if migliore is None:
                continue
            guadagno = migliore[0].valore_in(g.pos) + migliore[1] - attuale + self.rng.gauss(0, rumore)
            candidati.append((guadagno, g, migliore))
        candidati.sort(key=lambda x: -x[0])
        usati = set()
        for guadagno, g, entra in candidati:
            if guadagno < soglia or fatti >= 2 or S.cambi >= S.massimo_cambi:
                break
            if id(entra) in usati or entra not in S.panchina:
                continue
            usati.add(id(entra))
            self.sostituisci(S, g, entra, g.pos, g.lato, g.compito)
            fatti += 1
        if fatti:
            if m > 50 and not pausa:
                S.finestre += 1
            S.valuta(m)

    def gioca(self, dati=None, supplementari=False):
        """supplementari: in parità dopo i 90 minuti due tempi da 15 (coppa, LEG83)."""
        self.dati = dati
        rng = self.rng
        for S in (self.casa, self.ospite):
            S.valuta(0)
        self.contesto()
        fine_primo = 2700 + 60 * rng.randint(1, 3)
        fine_secondo = 5400 + 60 * rng.randint(2, 6)
        att = self.casa if rng.random() < 0.5 else self.ospite
        primo = att
        controlli = [15, 30]
        linea, trans = 0, False
        while self.t < fine_primo:
            if controlli and self.minuto >= controlli[0]:
                controlli.pop(0)
                for S in (self.casa, self.ospite):
                    self.controlla_infortuni(S)
                    S.valuta(self.minuto)
            att, linea, trans = self.possesso(att, self.altra(att), linea, trans)
        # intervallo
        self.t, self.tempo = 2700.0, 2
        for S in (self.casa, self.ospite):
            self.controlla_infortuni(S)
            S.diff_intervallo = S.gol + S.andata - self.altra(S).gol - self.altra(S).andata
            self.cambi(S)
            S.valuta(45)
        self.contesto()
        att, linea, trans = self.altra(primo), 0, False
        controlli = [60, 70, 75, 80, 90]
        while self.t < fine_secondo:
            if controlli and self.minuto >= controlli[0]:
                m = controlli.pop(0)
                for S in (self.casa, self.ospite):
                    self.controlla_infortuni(S)
                    if m in FINESTRE_CAMBI:
                        self.cambi(S)
                    S.valuta(self.minuto)
                self.contesto()
            att, linea, trans = self.possesso(att, self.altra(att), linea, trans)
        for S in (self.casa, self.ospite):
            self.controlla_infortuni(S)
        if supplementari and self.casa.gol + self.casa.andata == self.ospite.gol + self.ospite.andata:
            self.supplementari()
        return self.chiudi()

    def supplementari(self):
        """LEG83: due tempi da 15 minuti con 0-2 di recupero. Le pause non fanno recuperare energia; il tecnico può
        cambiare in entrambe senza consumare finestre; un cambio e una finestra in più; oltre il 90' la fatica
        cresce di FATICA_SUPPLEMENTARI."""
        rng = self.rng
        self.gol_90 = (self.casa.gol, self.ospite.gol)
        self.durata = 120
        self.oltre = FATICA_SUPPLEMENTARI - 1
        for S in (self.casa, self.ospite):
            S.massimo_cambi += 1
            S.massimo_finestre += 1
            for g in S.campo:
                g.oltre = self.oltre
        att = self.casa if rng.random() < 0.5 else self.ospite
        for tempo, inizio, controlli in ((3, 5400.0, [100]), (4, 6300.0, [110, FINESTRE_SUPPLEMENTARI[0], 118])):
            self.t, self.tempo = inizio, tempo
            for S in (self.casa, self.ospite):
                self.controlla_infortuni(S)
                self.cambi(S, pausa=True)
                S.valuta(self.minuto)
            self.contesto()
            fine = inizio + 900 + 60 * rng.randint(0, 2)
            linea, trans = 0, False
            while self.t < fine:
                if controlli and self.minuto >= controlli[0]:
                    m = controlli.pop(0)
                    for S in (self.casa, self.ospite):
                        self.controlla_infortuni(S)
                        if m in FINESTRE_SUPPLEMENTARI:
                            self.cambi(S)
                        S.valuta(self.minuto)
                    self.contesto()
                att, linea, trans = self.possesso(att, self.altra(att), linea, trans)
            att = self.altra(att)
        for S in (self.casa, self.ospite):
            self.controlla_infortuni(S)

    def serie_rigori(self):
        """Rigori dopo i 90 minuti o i supplementari (LEG59, LEG83): 5 per squadra, poi a oltranza; tirano i giocatori in campo, i più bravi
        prima; ogni tiro come un rigore in partita, senza vantaggio di casa."""
        rnd = self.rnd
        tiratori = {S: sorted(S.campo, key=lambda g: (g.s.id != S.calci.get("rigori"), -g.v(TIRO_CAP["rigore"])))
                    for S in (self.casa, self.ospite)}   # LEG174: comincia chi ha scelto l'utente

        def tira(A, D, k):
            t = tiratori[A][k % len(tiratori[A])]
            x = (logit(XG["rigore"]) + TIRO_K * (t.v(TIRO_CAP["rigore"]) - 70)
                 - PARATA_K * (D.portiere.v(PARATA_CAP["rigore"]) - 70))
            return int(rnd() < sig(x))

        segnati, tirati = [0, 0], [0, 0]
        squadre = (self.casa, self.ospite)
        for k in range(5):
            for s in (0, 1):
                segnati[s] += tira(squadre[s], squadre[1 - s], k)
                tirati[s] += 1
                if segnati[0] > segnati[1] + 5 - tirati[1] or segnati[1] > segnati[0] + 5 - tirati[0]:
                    return tuple(segnati)
        k = 5
        while segnati[0] == segnati[1] and k < 40:
            segnati[0] += tira(self.casa, self.ospite, k)
            segnati[1] += tira(self.ospite, self.casa, k)
            k += 1
        if segnati[0] == segnati[1]:
            segnati[0] += 1
        return tuple(segnati)

    def chiudi(self):
        fine = self.minuto
        esito = {"gol": (self.casa.gol, self.ospite.gol), "stat": (self.casa.stat, self.ospite.stat),
                 "giocatori": {}, "cronaca": self.registro}
        if self.durata > 90:
            esito["supplementari"], esito["gol_90"] = True, self.gol_90
        tot = self.casa.stat["tempo"] + self.ospite.stat["tempo"] or 1
        self.casa.stat["possesso"] = self.casa.stat["tempo"] / tot
        self.ospite.stat["possesso"] = self.ospite.stat["tempo"] / tot
        rnd = self.rng
        for S in (self.casa, self.ospite):
            O = self.altra(S)
            risultato = 0.25 if S.gol > O.gol else -0.25 if S.gol < O.gol else 0.0
            for g in S.campo + S.usciti:
                uscita = g.uscito if g.uscito is not None else fine
                minuti = max(0.0, min(float(self.durata), uscita) - g.entrato)
                voto = None
                if minuti >= 20:
                    dif = g.pos in ("POR", "DC", "TER")
                    voto = (6.0 + (0.9 if g.pos == "ATT" else 1.1) * g.gol + 0.6 * g.assist + 0.15 * g.occasioni
                            + 0.08 * g.in_porta + 0.04 * (g.dv - g.dp) + (0.12 * g.parate if g.pos == "POR" else 0)
                            - (0.25 if g.pos == "POR" else 0.12 if dif else 0.04) * g.subiti
                            + risultato + (0.3 if dif and O.gol == 0 and minuti >= 60 else 0.0)
                            - (1.5 if g.rosso else 0.0) + rnd.gauss(0, 0.25))
                    voto = round(max(3.0, min(10.0, voto)) * 2) / 2
                esito["giocatori"][g.s.id] = {"squadra": S.nome, "minuti": round(minuti), "voto": voto,
                                              "gol": g.gol, "assist": g.assist, "gialli": g.gialli,
                                              "rosso": g.rosso, "posto": g.pos, "compito": g.compito,
                                              "infortunio": g.infortunio, "entrato": round(g.entrato)}
        return esito


def gioca_partita(nome_casa, form_casa, all_casa, nome_ospite, form_ospite, all_ospite, seme, dati=None,
                  registro=False, salute=None, campo_neutro=False, rigori=False, intesa=None, supplementari=False,
                  staff=(None, None), tattica_=None, andata=None):
    """tattica_: (casa, ospite) piano partita e morale {bonus, spinta, morale} (LEG116, LEG118); None = senza.
    salute: {id: (energia che manca all'inizio, rischio)} per entrambe le squadre; None = senza infortuni.
    campo_neutro: nessun vantaggio di casa. supplementari: in parità dopo 90 minuti due tempi da 15 (coppa, LEG83),
    nell'esito "supplementari": True e "gol_90". rigori: in parità alla fine serie di rigori (coppa, LEG59),
    nell'esito come "rigori": (casa, ospite). intesa: intesa.StatoIntesa (LEG68-LEG72), None = senza.
    staff: (casa, ospite) staff medico dei due club (LEG84-LEG85); None = senza.
    andata: nel ritorno di una sfida dei playoff, (gol della squadra di casa, gol dell'ospite) all'andata: la parità
    per supplementari e rigori si conta sul totale delle due partite."""
    casa = InCampo(nome_casa, form_casa, all_casa, None if campo_neutro else True, salute, intesa, staff[0])
    ospite = InCampo(nome_ospite, form_ospite, all_ospite, None if campo_neutro else False, salute, intesa, staff[1])
    if tattica_ is not None:
        for S, x in zip((casa, ospite), tattica_):
            if x:
                S.bonus_tecnico += x.get("bonus", 0.0)
                S.spinta = x.get("spinta", 0.0)
                S.extra = K * x.get("morale", 0.0)
                S.approccio = x.get("approccio")
                S.calci, S.finali = x.get("calci") or {}, x.get("finali") or {}   # LEG174-LEG175
    if andata:
        casa.andata, ospite.andata = andata
    partita = Partita(casa, ospite, seme, registro)
    esito = partita.gioca(dati, supplementari)
    if rigori and esito["gol"][0] + casa.andata == esito["gol"][1] + ospite.andata:
        esito["rigori"] = partita.serie_rigori()
    return esito


# ------------------------------------------------------------------ salute e carichi (DEC09, LEG51-LEG58)
# Tre stati distinti, ogni causa una volta sola: l'energia in gara è la fatica di InCampo; la condizione tra le
# partite toglie energia all'inizio (PARTENZA) e alza il rischio; l'infortunio toglie il giocatore per giornate.
CONDIZIONE_PARTITA = 12.0     # condizione persa in 90 minuti, con pressing 50
RECUPERO = 0.6                # quota di ciò che manca a 100 recuperata in una settimana, con valori medi
PARTENZA = 0.08               # punti di energia che mancano all'inizio per ogni punto di condizione sotto 100
INFORTUNIO_CONTATTO = 0.0105  # probabilità per fallo subito, con rischio 1
INFORTUNIO_SFORZO = 0.0072    # senza contatto in 90 minuti, con rischio 1 ed energia piena
INFORTUNIO_SETTIMANA = 0.0119  # in allenamento, per settimana, con rischio 1
RISCHIO_ETA = (29, 0.06)      # dopo quest'età il rischio cresce di tanto per anno
RISCHIO_CONDIZIONE = 40.0     # il rischio raddoppia 40 punti sotto 100
RICADUTA = (8, 1.5)           # giornate dopo il rientro con il rischio moltiplicato
RIENTRO = 75.0                # prima della LEG108: condizione al rientro da un infortunio grave o gravissimo (non più usata)
GRAVITA = (                   # nome, quota, giornate minime e massime, ampiezza della stima vista dal club
    ("lieve", 0.45, 1, 1, 0), ("media", 0.35, 2, 4, 1), ("grave", 0.16, 5, 12, 3), ("gravissima", 0.04, 20, 40, 8))
SEGNO = (1.0, 2.0, 30)        # gravissimi: da 1 a 2 punti permanenti, uno in più dopo i 30 anni
# Staff medico (LEG85). Valori da 1 a 100; gli effetti sono centrati su CENTRO_STAFF, circa la media dello staff
# assunto e della preparazione combinata, così la lega resta in media com'era senza staff (LEG57).
# Tarati il 09/12/2026 (8 leghe x 10 stagioni): con 0,3/0,3/0,8 il quarto migliore perdeva l'11-12% di giornate in
# meno del peggiore; con 0,7/0,7/1,2 il 21%.
CENTRO_STAFF = 60.0
PESO_MIGLIORE = 0.7           # preparazione combinata: il migliore tra tecnico e preparatore, l'altro per il resto
PREVENZIONE = 0.7             # infortuni senza contatto con lo staff: x(1 + PREVENZIONE x (0,6 - preparazione/100))
RIABILITAZIONE = 0.7          # durata di medi, gravi e gravissimi: x0,72 con riabilitazione 100, x1,28 con 20
DIAGNOSI_STIMA = 1.0          # ampiezza della stima: x0,6 con diagnosi 100, x1,4 con 20
DIAGNOSI_RICADUTA = 1.2       # rischio di ricaduta: da 1,26 (diagnosi 100) a 1,74 volte (20); 1,5 con 60
RIPOSO = (90.0, 0.15)         # sotto questa condizione: punti di svantaggio nella scelta per punto (rotazione 50)
RIPOSO_CHIESTO = 30.0         # LEG140: svantaggio nella scelta di chi il tecnico ha potuto far riposare
SCELTA_INTESA = 0.5           # LEG102: peso nella scelta dell'undici dell'effetto dell'intesa con i titolari di prima
PAUSA_ESTIVA = 10             # settimane tra una stagione e l'altra
# Tipo e sede dell'infortunio (LEG105): per causa (contatto; sforzo = senza contatto, in partita o in allenamento) e
# gravità, i tipi possibili: (tipo, descrizioni per sede, peso, posizione della durata nell'intervallo della classe).
MUSCOLI = ("bicipite femorale", "quadricipite", "polpaccio", "adduttore")
_AL = {"bicipite femorale": "al bicipite femorale", "quadricipite": "al quadricipite", "polpaccio": "al polpaccio",
       "adduttore": "all'adduttore"}
TIPI = {
    ("contatto", "lieve"): [("contusione", ("contusione alla coscia", "contusione al piede", "contusione alla caviglia",
                                             "contusione al costato"), 1.0, 0.5)],
    ("contatto", "media"): [("contusione", ("contusione alla coscia", "contusione al ginocchio", "contusione al piede"),
                             0.5, 0.3),
                            ("distorsione", ("distorsione alla caviglia",), 0.4, 0.6),
                            ("distorsione", ("distorsione al ginocchio",), 0.1, 0.8)],
    ("contatto", "grave"): [("distorsione", ("distorsione al ginocchio",), 0.4, 0.5),
                            ("distorsione", ("distorsione alla caviglia",), 0.3, 0.4),
                            ("frattura", ("frattura al piede", "frattura di una costola", "frattura alla mano"), 0.3, 0.6)],
    ("contatto", "gravissima"): [("rottura", ("rottura del crociato",), 0.6, 0.5),
                                 ("frattura", ("frattura alla tibia", "frattura al perone"), 0.3, 0.5),
                                 ("lesione", ("lesione del menisco",), 0.1, 0.3)],
    ("sforzo", "lieve"): [("affaticamento", tuple(f"affaticamento muscolare {_AL[m]}" for m in MUSCOLI), 1.0, 0.5)],
    ("sforzo", "media"): [("muscolare", tuple(f"lesione muscolare {_AL[m]}" for m in MUSCOLI), 0.7, 0.5),
                          ("tendinite", ("tendinite achillea", "tendinite rotulea"), 0.15, 0.5),
                          ("lombalgia", ("lombalgia",), 0.15, 0.3)],
    ("sforzo", "grave"): [("muscolare", tuple(f"lesione muscolare {_AL[m]}" for m in MUSCOLI), 0.6, 0.5),
                          ("pubalgia", ("pubalgia",), 0.25, 0.6),
                          ("tendinite", ("tendinite achillea", "tendinite rotulea"), 0.15, 0.4)],
    ("sforzo", "gravissima"): [("rottura", ("rottura del crociato",), 0.5, 0.5),
                               ("rottura", ("rottura del tendine d'Achille",), 0.3, 0.6),
                               ("frattura", ("frattura da stress al piede", "frattura da stress alla tibia"), 0.2, 0.4)],
}
RECIDIVA = 0.3                # LEG106: rischio in più degli infortuni senza contatto dopo una lesione muscolare
STESSO_MUSCOLO = 0.6          # probabilità che una nuova lesione muscolare sia nello stesso muscolo
CONTUSIONE_RICADUTA = 0.5     # dopo una contusione il rischio in più della ricaduta si dimezza
# Intensità degli allenamenti (LEG107): pratica della settimana in rosa (intesa, familiarità, tendenze), piani
# individuali, recupero della condizione, infortuni in allenamento.
# Recupero: con RECUPERO 0,6 la condizione prima della partita sta circa 2 punti sopra (leggera) o sotto (intensa).
INTENSITA = {"leggera": {"pratica": 0.5, "piani": 0.9, "recupero": 1.10, "allenamento": 0.85},
             "normale": {"pratica": 1.0, "piani": 1.0, "recupero": 1.0, "allenamento": 1.0},
             "intensa": {"pratica": 1.5, "piani": 1.1, "recupero": 0.92, "allenamento": 1.2}}
# Ritmo partita (LEG108): sale giocando, scende senza giocare; sotto RITMO_SOGLIA toglie fino a RITMO_EFFETTO punti.
RITMO_SALITA = 0.35           # quota di ciò che manca a 100 guadagnata con 90 minuti in una settimana
RITMO_CALO = 6.0              # punti persi in una settimana senza giocare
RITMO_SOGLIA = 80.0
RITMO_EFFETTO = 1.5
RITMO_ESTATE = 70.0
RITMO_MINIMO = 20.0           # senza giocare non scende sotto: l'allenamento tiene un po' di prontezza
DETTAGLI_SALUTE = True        # False: prove senza LEG105-LEG108 (durate uniformi, niente ricadute per tipo,
                              # intensità normale per tutti, niente ritmo, rientro con la condizione a RIENTRO)
FORZA_INTENSITA = None        # prove: funzione(Squadra) -> intensità imposta al club


@dataclass
class Salute:
    """Stato di un giocatore tra le partite (STA001, STA015-STA016)."""
    condizione: float = 100.0
    fuori: int = 0            # giornate ancora da saltare per infortunio
    ricaduta: int = 0         # giornate con il rischio di ricaduta
    gravita: str = ""         # ultimo infortunio
    stima: tuple = ()         # intervallo di giornate visto dal club (LEG54)
    segno: float = 0.0        # punti permanenti persi (gravissimi), da togliere a fine stagione
    fattore_ricaduta: float = RICADUTA[1]   # rischio nelle giornate dopo il rientro, secondo la diagnosi (LEG85)
    tipo: str = ""            # tipo dell'ultimo infortunio (LEG105)
    descrizione: str = ""     # tipo e sede a parole, per esempio "lesione muscolare al polpaccio"
    muscolo: str = ""         # muscolo dell'ultima lesione muscolare della stagione (LEG106)
    recidiva: float = 1.0     # rischio degli infortuni senza contatto dopo una lesione muscolare (LEG106)
    ricaduta_muscolare: bool = False   # l'ultimo infortunio è una lesione nello stesso muscolo
    ritmo: float = RITMO_ESTATE        # ritmo partita (LEG108)

    def __setstate__(self, stato):   # salvataggi di prima della LEG105
        self.__dict__.update({"tipo": "", "descrizione": "", "muscolo": "", "recidiva": 1.0,
                              "ricaduta_muscolare": False, "ritmo": 85.0, **stato})


def malus_ritmo(stato):
    """Punti persi in partita per il ritmo partita (LEG108)."""
    if not DETTAGLI_SALUTE:
        return 0.0
    return RITMO_EFFETTO * max(0.0, RITMO_SOGLIA - stato.ritmo) / RITMO_SOGLIA


def intensita(sq, coppa=False):
    """Effetti dell'intensità degli allenamenti del club (LEG107); nelle settimane con due partite lo staff
    alleggerisce da solo."""
    k = sq.get("intensita", "normale") if DETTAGLI_SALUTE else "normale"
    if coppa and k == "intensa":
        k = "normale"
    return INTENSITA.get(k, INTENSITA["normale"])


def intensita_automatica(sq, salute=None, intesa=None):
    """LEG107: l'intensità che sceglie il tecnico di un club del computer: profilo del tecnico (pressing e
    preparazione fisica), squadra da costruire (intesa bassa) o rosa anziana e stanca."""
    a = sq["allenatore"]
    rosa = sorted(sq["rosa"], key=lambda x: -(x[0].livello + x[1]))[:11]
    ids = [s.id for s, _ in rosa]
    eta = sq.get("eta", {})
    # profilo centrato sulle medie dei tecnici del catalogo (pressing 62 ± 16, preparazione fisica 71 ± 9)
    punti = 0.5 * (a.fil["pressing"] - 62) / 16 + 0.5 * (a.comp["prep_fisica"] - 71) / 9
    punti -= (statistics.fmean(eta.get(i, 27) for i in ids) - 28.5) / 2.5   # 28,5: età media degli undici
    if intesa is not None and len(ids) > 1:
        coppie = [intesa.coppia(x, y) for k, x in enumerate(ids) for y in ids[k + 1:]]
        punti += max(-0.5, min(0.5, (60 - statistics.fmean(coppie)) / 30))
    if salute is not None:
        punti -= max(0.0, 95 - statistics.fmean(salute[i].condizione for i in ids if i in salute)) / 4
    return "intensa" if punti > INTENSITA_SOGLIA else "leggera" if punti < -INTENSITA_SOGLIA else "normale"


INTENSITA_SOGLIA = 0.6


def suscettibilita(id_):
    """SVI013: valore nascosto e fisso per ogni giocatore (media circa 1)."""
    return math.exp(random.Random(zlib.crc32(id_.encode())).gauss(0, 0.4) - 0.08)


def rischio(stato, id_, eta):
    r = suscettibilita(id_) * (1 + RISCHIO_ETA[1] * max(0, eta - RISCHIO_ETA[0]))
    r *= 1 + (100 - stato.condizione) / RISCHIO_CONDIZIONE
    return r * stato.fattore_ricaduta if stato.ricaduta > 0 else r


def senza_contatto(prep, staff=None):
    """Moltiplicatore degli infortuni senza contatto (LEG53). Senza staff come prima della LEG84; con lo staff
    centrato sulla preparazione combinata media (LEG85)."""
    if not staff or staff.get("prep") is None:
        return 1.15 - 0.3 * prep / 100
    return 1 + PREVENZIONE * (CENTRO_STAFF - prep) / 100


def preparazione(allenatore, staff=None):
    """Preparazione fisica della squadra (ALL018, LEG85): con il preparatore il migliore dei due conta PESO_MIGLIORE
    e l'altro il resto; senza staff quella del tecnico."""
    p = allenatore.comp["prep_fisica"]
    if not staff or staff.get("prep") is None:
        return p
    basso, alto = sorted((p, staff["prep"]))
    return PESO_MIGLIORE * alto + (1 - PESO_MIGLIORE) * basso


def recupera(stato, scheda, allenatore, eta, meta=False, prep=None, carico=1.0):
    """Una settimana: risale una quota di ciò che manca a 100 (CAL036, ALL018, età). meta: mezza settimana, nelle
    settimane con la coppa (LEG60): due metà valgono una settimana. prep: preparazione combinata con lo staff
    (preparazione); None = quella del tecnico. carico: secondo l'intensità degli allenamenti (LEG107)."""
    prep = allenatore.comp["prep_fisica"] if prep is None else prep
    r = min(1.0, RECUPERO * (0.7 + 0.6 * scheda.cap.get("CAL036", 50) / 100)
            * (0.85 + 0.3 * prep / 100) * max(0.5, 1 - 0.04 * max(0, eta - 30)) * carico)
    if meta:
        r = 1 - math.sqrt(1 - r)
    stato.condizione += r * (100 - stato.condizione)


def nuovo_infortunio(stato, eta, rnd, staff=None, causa="sforzo"):
    """Gravità, durata e stima del club (LEG54); segno permanente per i gravissimi (LEG56).
    staff: quello del club (LEG85): la riabilitazione accorcia o allunga medi, gravi e gravissimi, la diagnosi
    restringe la stima e abbassa il rischio di ricaduta. None = come un medico da 50.
    causa: "contatto", oppure senza contatto ("sforzo", "allenamento"): sceglie tipo e sede (LEG105), che decidono
    dove cade la durata nell'intervallo della classe, e le ricadute (LEG106)."""
    x, cumulata = rnd.random(), 0.0
    for nome, quota, minimo, massimo, ampiezza in GRAVITA:
        cumulata += quota
        if x < cumulata:
            break
    tipi = TIPI[("contatto" if causa == "contatto" else "sforzo", nome)]
    x, cumulata = rnd.random() * sum(t[2] for t in tipi), 0.0
    for tipo, descrizioni, peso, posizione in tipi:
        cumulata += peso
        if x < cumulata:
            break
    stato.ricaduta_muscolare = False
    if tipo == "muscolare" and stato.muscolo and rnd.random() < STESSO_MUSCOLO:   # LEG106: stesso muscolo
        descrizione = f"lesione muscolare {_AL[stato.muscolo]}"
        stato.ricaduta_muscolare = True
    else:
        descrizione = rnd.choice(descrizioni)
    stato.tipo, stato.descrizione = tipo, descrizione
    # posizione = mediana della durata nell'intervallo; 0,5 = uniforme come prima della LEG105
    k = math.log(posizione) / math.log(0.5) if DETTAGLI_SALUTE else 1.0
    durata = min(massimo, minimo + int(rnd.random() ** k * (massimo - minimo + 1)))
    riab = (staff or {}).get("riab")
    diag = (staff or {}).get("diag")
    if riab is not None and nome != "lieve":
        durata = max(1, round(durata * (1 + RIABILITAZIONE * (CENTRO_STAFF - riab) / 100)))
    f_diag = 1 + DIAGNOSI_RICADUTA * (CENTRO_STAFF - diag) / 100 if diag is not None else 1.0
    if diag is not None:
        ampiezza = round(ampiezza * (1 + DIAGNOSI_STIMA * (CENTRO_STAFF - diag) / 100))
    stato.fattore_ricaduta = 1 + (RICADUTA[1] - 1) * f_diag * (CONTUSIONE_RICADUTA if tipo == "contusione" else 1.0)
    if not DETTAGLI_SALUTE:   # prove senza LEG105-LEG108: ricadute come prima
        stato.fattore_ricaduta = 1 + (RICADUTA[1] - 1) * f_diag
    elif tipo == "muscolare":   # LEG106: rischio più alto fino a fine stagione, meno con una buona diagnosi
        stato.muscolo = next(m for m in MUSCOLI if _AL[m] in descrizione)
        stato.recidiva = 1 + RECIDIVA * f_diag
    basso = max(1, durata - rnd.randint(0, ampiezza))
    stato.fuori, stato.gravita, stato.stima = max(stato.fuori, durata), nome, (basso, basso + ampiezza)
    if nome == "gravissima":
        stato.segno += rnd.uniform(*SEGNO[:2]) + (1.0 if eta > SEGNO[2] else 0.0)
    return nome, durata


def pausa_estiva(salute):
    """Tra due stagioni: condizione piena, ricadute finite, infortuni lunghi che proseguono."""
    for stato in salute.values():
        stato.fuori = max(0, stato.fuori - PAUSA_ESTIVA)
        stato.condizione, stato.ricaduta = 100.0, 0
        stato.ritmo, stato.recidiva, stato.muscolo = RITMO_ESTATE, 1.0, ""   # LEG106, LEG108


# ------------------------------------------------------------------ campionato

def calendario(n, rnd):
    """Doppio girone con il metodo del cerchio: lista di giornate, ognuna con coppie (casa, ospite)."""
    squadre = list(range(n)) + ([None] if n % 2 else [])
    rnd.shuffle(squadre)
    m = len(squadre)
    giornate = []
    for g in range(m - 1):
        coppie = []
        for i in range(m // 2):
            a, b = squadre[i], squadre[m - 1 - i]
            if a is not None and b is not None:
                coppie.append((a, b) if (g + i) % 2 == 0 else (b, a))
        giornate.append(coppie)
        squadre = [squadre[0]] + [squadre[-1]] + squadre[1:-1]
    return giornate + [[(b, a) for a, b in giornata] for giornata in giornate]


# ------------------------------------------------------------------ competizioni (DEC12, LEG59-LEG66)
ROSSO_DIRETTO_GIORNATE = ((1, 0.60), (2, 0.30), (3, 0.10))   # LEG63: il doppio giallo vale sempre 1
GIALLI_PER_SQUALIFICA = {"campionato": 5, "coppa": 2}         # LEG64: conteggi separati
TURNI_COPPA = ("Turno preliminare", "Ottavi", "Quarti", "Semifinali", "Finale")
TURNI_PLAYOFF = ("Quarti", "Semifinali", "Finale")   # LEG129
SQUADRE_PLAYOFF = (0, 4, 8)                          # 0 = senza playoff: campione chi chiude primo
RIPOSO_COPPA = 95.0           # LEG60: in coppa il tecnico fa riposare sotto questa condizione (90 in campionato)


def sanziona(gid, st, gialli, squalificati, soglia, rnd):
    """Squalifiche dopo una partita (LEG63-LEG64). Restituisce le giornate inflitte (0 se nessuna)."""
    if st["rosso"]:
        n = 1
        if st["gialli"] < 2:  # rosso diretto: da 1 a 3 giornate secondo la gravità
            x, cumulata = rnd.random(), 0.0
            for giornate, quota in ROSSO_DIRETTO_GIORNATE:
                cumulata += quota
                if x < cumulata:
                    n = giornate
                    break
    elif st["gialli"]:
        gialli[gid] = gialli.get(gid, 0) + 1
        n = 1 if gialli[gid] % soglia == 0 else 0
    else:
        return 0
    if n:
        squalificati[gid] = squalificati.get(gid, 0) + n
    return n


def sconta(squalificati, ids=None):
    """Una giornata scontata da ogni squalificato (solo da quelli in ids, se dato)."""
    for k in list(squalificati):
        if ids is None or k in ids:
            squalificati[k] -= 1
            if squalificati[k] <= 0:
                del squalificati[k]


class Coppa:
    """Coppa della lega (LEG59-LEG61): eliminazione diretta in partita secca, turno preliminare fino a 16 squadre
    (fino a 8 nelle leghe con meno di 16 squadre: si parte dai quarti),
    in casa chi era più in basso nella stagione prima, finale in campo neutro, in parità supplementari e rigori
    (LEG83; SUPPLEMENTARI = False: rigori subito dopo i 90 minuti).
    ordine: indici dalla prima all'ultima della stagione prima (vuoto: sorteggio)."""

    def __init__(self, n, ordine, giornate, rnd):
        ordine = list(ordine) if ordine else rnd.sample(range(n), n)
        self.posto = {i: k for k, i in enumerate(ordine)}
        base = 16 if n >= 16 else 8   # squadre del primo turno vero: ottavi, o quarti nelle leghe piccole
        extra = max(0, n - base)
        self.vive = ordine[:n - 2 * extra]
        self.preliminare = ordine[n - 2 * extra:] if extra else []
        principali = TURNI_COPPA[1:] if base == 16 else TURNI_COPPA[2:]
        self.nomi = (TURNI_COPPA[0],) + principali if extra else principali
        passo = max(1, round(giornate / (len(self.nomi) + 0.75)))
        self.dopo = [passo * (k + 1) for k in range(len(self.nomi))]   # giornate dopo le quali si gioca
        self.turni = []                  # {"nome", "giornata", "partite": [{casa, ospite, gol, dts, rigori, passa}]}
        self.vincitore = self.finalista = None

    @property
    def finita(self):
        return self.vincitore is not None

    def partecipanti(self):
        return list(self.preliminare if not self.turni and self.preliminare else self.vive)

    def eliminata(self, i):
        return any(i in (p["casa"], p["ospite"]) and p["passa"] != i for t in self.turni for p in t["partite"])


class Playoff:
    """Playoff a fine stagione (LEG129): le prime 4 o 8 della classifica, tabellone fisso (1ª-8ª, 4ª-5ª, 2ª-7ª, 3ª-6ª;
    con 4 squadre 1ª-4ª e 2ª-3ª). Quarti e semifinali con andata e ritorno: l'andata in casa della peggio piazzata, il
    ritorno della meglio piazzata; in parità nel totale dei gol (niente regola dei gol in trasferta) supplementari e
    rigori nel ritorno. Finale secca in campo neutro, con supplementari e rigori. Chi vince è il campione."""

    def __init__(self, classifica, n):
        if n not in SQUADRE_PLAYOFF[1:]:
            raise ValueError("Playoff con 4 o 8 squadre")
        self.n = n
        self.posto = {i: k + 1 for k, i in enumerate(classifica)}
        s = list(classifica[:n])
        coppie = [(s[0], s[7]), (s[3], s[4]), (s[1], s[6]), (s[2], s[5])] if n == 8 else [(s[0], s[3]), (s[1], s[2])]
        self.nomi = TURNI_PLAYOFF[-(n.bit_length() - 1):]
        self.turni = [{"nome": self.nomi[0], "sfide": [self._sfida(a, b) for a, b in coppie]}]
        self.giocate = 0                  # giornate di playoff già giocate
        self.vincitore = self.finalista = None

    def _sfida(self, a, b):
        alta, bassa = (a, b) if self.posto[a] < self.posto[b] else (b, a)
        return {"alta": alta, "bassa": bassa, "partite": [], "passa": None}

    @property
    def finito(self):
        return self.vincitore is not None

    @property
    def giornate(self):
        """Giornate di playoff in tutto: due per turno, una per la finale."""
        return 2 * (len(self.nomi) - 1) + 1

    def prossima(self):
        """(nome del turno, gara): gara 0 = andata o finale, 1 = ritorno."""
        turno = self.turni[-1]
        return turno["nome"], len(turno["sfide"][0]["partite"])

    def squadre(self):
        return [i for t in self.turni[:1] for x in t["sfide"] for i in (x["alta"], x["bassa"])]

    def eliminata(self, i):
        return any(x["passa"] is not None and x["passa"] != i and i in (x["alta"], x["bassa"])
                   for t in self.turni for x in t["sfide"])

    def avanza(self):
        """Dopo una giornata: se il turno è chiuso, il turno dopo (vincitori in ordine di tabellone) o il campione."""
        turno = self.turni[-1]
        if any(x["passa"] is None for x in turno["sfide"]):
            return
        if turno["nome"] == "Finale":
            x = turno["sfide"][0]
            self.vincitore = x["passa"]
            self.finalista = x["bassa"] if x["passa"] == x["alta"] else x["alta"]
            return
        vincitori = [x["passa"] for x in turno["sfide"]]
        nome = self.nomi[len(self.turni)]
        self.turni.append({"nome": nome, "sfide": [self._sfida(a, b) for a, b in zip(vincitori[::2], vincitori[1::2])]})


class Campionato:
    """Doppio girone giocato una giornata alla volta (DEC16): gioca_campionato lo gioca tutto di seguito, il gioco
    (gioco.py) si ferma dopo ogni giornata e a metà stagione per le scelte dell'utente.

    squadre: lista di dict {nome, rosa: [(Scheda, delta)], allenatore}. salute: {id: Salute}, aggiornato sul posto
    (si conserva tra le stagioni); None = senza condizione e infortuni. Quando a_meta è vero (prima giornata del
    girone di ritorno) si può cambiare tecnico con cambia_allenatore (LEG33). esito() chiude il campionato: va
    chiamata una volta sola, alla fine.

    DEC12: coppa = indici in ordine di classifica della stagione prima ([] per sorteggiare), None = senza coppa;
    i turni si giocano in settimana dopo alcune giornate. squalifiche = {"campionato": {id: giornate},
    "coppa": {...}} della carriera, aggiornato sul posto: le squalifiche non scontate passano alla stagione dopo
    (LEG65); i gialli si contano per stagione e per competizione. A parità di punti: differenza reti, gol fatti,
    scontri diretti tra le squadre in parità, sorteggio (LEG03)."""

    def __init__(self, squadre, dati, rnd, raccogli_partite=False, salute=None, coppa=None, squalifiche=None,
                 intesa=None):
        self.squadre, self.dati, self.rnd = squadre, dati, rnd
        self.raccogli_partite, self.salute = raccogli_partite, salute
        self.intesa = intesa             # intesa.StatoIntesa della carriera (LEG68-LEG72); None = senza
        if intesa is not None:
            intesa.allinea(squadre)
        n = self.n = len(squadre)
        self.punti, self.diff, self.fatti = [0] * n, [0] * n, [0] * n
        self.vinte, self.pari, self.perse = [0] * n, [0] * n, [0] * n
        self.scontri = {}                # (a, b) -> punti di a contro b
        squalifiche = {} if squalifiche is None else squalifiche
        self.squalificati = squalifiche.setdefault("campionato", {})     # id -> giornate da scontare
        self.squalificati_coppa = squalifiche.setdefault("coppa", {})
        self.gialli, self.gialli_coppa = {}, {}
        self.sanzioni = {"squalifiche": 0, "giornate": 0, "rossi_diretti": 0, "per_gialli": 0}
        self.giocatori = {}
        self.squadra_del_giocatore = {g.id: i for i, sq in enumerate(squadre) for g, _ in sq["rosa"]}
        self.partite = []
        self.cache = {}
        self.titolari_prima = {}         # i -> [(id, posto)] dei titolari dell'ultima partita (LEG102)
        self.minuti_settimana = {}       # id -> minuti giocati nella settimana, per il ritmo partita (LEG108)
        self.minuti_ultimi = {}          # gli stessi della settimana appena chiusa, per l'umore (LEG137)
        self.calore = {}                 # (a, b) -> peso della partita sul morale tra rivali (LEG142)
        self.ex = {}                     # id -> (vecchio club, punti, punti in casa loro) (LEG143)
        self.giornate = list(calendario(n, rnd))
        self.numero_giornata = 0         # giornate già giocate
        self.ultima = []                 # partite dell'ultima giornata: {casa, ospite, gol, marcatori}
        self.ultima_coppa = None         # turno di coppa giocato nella settimana dell'ultima giornata
        self.infortuni, self.indisponibili = [], 0
        self.allenamento = {}            # (id, piano) -> settimane di piano pesate con l'insegnamento (LEG88)
        self.coppa = Coppa(n, coppa, len(self.giornate), rnd) if coppa is not None else None
        self.playoff = None              # Playoff a fine stagione (LEG129), con avvia_playoff
        self.classifica_finale = None    # classifica definitiva, fissata quando cominciano i playoff
        self.ultima_playoff = None       # l'ultima giornata dei playoff giocata
        self.tattica = tattica.StatoTattica(n) if tattica.ATTIVA else None   # LEG116-LEG119
        self.segui = set()               # squadre di cui conservare il dettaglio di ogni partita (il gioco: l'utente)
        self.dettagli = {}               # chiave -> dettaglio, per le partite delle squadre seguite
        self.dettagli_settimana = {}     # chiave -> dettaglio, per tutte le partite dell'ultima settimana
        if salute is not None:
            for sq in squadre:
                for s, _ in sq["rosa"]:
                    salute.setdefault(s.id, Salute())

    def __getstate__(self):
        """Per i salvataggi: senza i dati del catalogo (si ricollegano) e senza la cache delle formazioni."""
        stato = dict(self.__dict__)
        stato["dati"], stato["cache"] = None, {}
        return stato

    def __setstate__(self, stato):
        """Salvataggi di prima della DEC12: senza coppa, scontri diretti e conteggi di coppa."""
        stato.setdefault("scontri", {})
        stato.setdefault("squalificati_coppa", {})
        stato.setdefault("gialli_coppa", {})
        stato.setdefault("sanzioni", {"squalifiche": 0, "giornate": 0, "rossi_diretti": 0, "per_gialli": 0})
        stato.setdefault("coppa", None)
        stato.setdefault("ultima_coppa", None)
        stato.setdefault("titolari_prima", {})   # LEG102
        stato.setdefault("minuti_settimana", {})   # LEG108
        stato.setdefault("minuti_ultimi", {})      # LEG137-LEG143
        stato.setdefault("calore", {})
        stato.setdefault("ex", {})
        stato.setdefault("segui", set())
        stato.setdefault("dettagli", {})
        stato.setdefault("dettagli_settimana", {})
        stato.setdefault("intesa", None)
        stato.setdefault("allenamento", {})   # salvataggi di prima della LEG88
        stato.setdefault("tattica", None)     # salvataggi di prima della LEG116: senza morale per questa stagione
        stato.setdefault("playoff", None)     # LEG129
        stato.setdefault("classifica_finale", None)
        stato.setdefault("ultima_playoff", None)
        self.__dict__.update(stato)

    @property
    def finito(self):
        return self.numero_giornata >= len(self.giornate)

    @property
    def a_meta(self):
        """La prossima giornata è la prima del girone di ritorno."""
        return self.numero_giornata == len(self.giornate) // 2

    @property
    def diffidati(self):
        """Un giallo dalla squalifica in campionato (LEG64)."""
        soglia = GIALLI_PER_SQUALIFICA["campionato"]
        return {k for k, v in self.gialli.items() if v % soglia == soglia - 1}

    def ordina(self, spareggio=None):
        """Punti, differenza reti, gol fatti, scontri diretti tra le squadre in parità, sorteggio (LEG03)."""
        p, d, f = self.punti, self.diff, self.fatti
        chiave = lambda i: (-p[i], -d[i], -f[i])
        ordine, gruppo = [], []
        for i in sorted(range(self.n), key=chiave) + [None]:
            if gruppo and (i is None or chiave(i) != chiave(gruppo[0])):
                if len(gruppo) > 1:
                    gruppo.sort(key=lambda a: (-sum(self.scontri.get((a, b), 0) for b in gruppo if b != a),
                                               spareggio[a] if spareggio else a))
                ordine += gruppo
                gruppo = []
            if i is not None:
                gruppo.append(i)
        return ordine

    def classifica_parziale(self):
        return self.ordina()

    def cambia_allenatore(self, i, allenatore):
        self.squadre[i]["allenatore"] = allenatore
        for chiave in [k for k in self.cache if k[0] == i]:
            del self.cache[chiave]

    def aggiorna_rose(self, nuove):
        """Scambi, firme e tagli durante la stagione (LEG93, LEG168-LEG170): nuove = {i: rosa_per_motore della squadra i}. Cambiano rosa, giovani,
        età e piani; tecnico e staff restano. L'intesa si riallinea: chi arriva parte da zero o dalla memoria
        (LEG72); le statistiche della stagione seguono il giocatore nel club nuovo."""
        if not nuove:
            return
        for i, sq in nuove.items():
            if sq.get("intensita_auto"):   # LEG107: l'intensità già scelta dal tecnico resta
                sq = {k: v for k, v in sq.items() if k != "intensita"}
            self.squadre[i].update(sq)
            for chiave in [k for k in self.cache if k[0] == i]:
                del self.cache[chiave]
            for g, _ in sq["rosa"]:
                self.squadra_del_giocatore[g.id] = i
                if g.id in self.giocatori:
                    self.giocatori[g.id]["squadra"] = i
                if self.salute is not None:   # LEG169: uno svincolato che arriva adesso
                    self.salute.setdefault(g.id, Salute())
        if self.intesa is not None:
            self.intesa.allinea(self.squadre)

    def schiera(self, i, squalificati, soglia_riposo, priorita="normale"):
        """Formazione della squadra i senza squalificati e infortunati; riposo secondo condizione e rotazione.
        priorita: massima, normale o turnover (LEG117): cambia la soglia di riposo; il turnover favorisce i giovani."""
        sq, salute = self.squadre[i], self.salute
        soglia_riposo = tattica.soglia_riposo(priorita, soglia_riposo)
        assenti = frozenset(g.id for g, _ in sq["rosa"] if squalificati.get(g.id, 0) > 0
                            or (salute is not None and salute[g.id].fuori > 0))
        riposo, in_gara = None, {}
        if salute is not None:
            rot = 0.5 + sq["allenatore"].rotazione / 100
            # svantaggio nella scelta: condizione bassa (rotazione, LEG55) e ritmo partita basso (LEG108)
            riposo = {g.id: max(0, round((soglia_riposo - salute[g.id].condizione) * RIPOSO[1] * rot))
                      + round(2 * malus_ritmo(salute[g.id])) / 2
                      for g, _ in sq["rosa"] if g.id not in assenti}
            riposo = {k: v for k, v in riposo.items() if v > 0} or None
            if priorita == "turnover" and not sq["allenatore"].bonus_giovani:   # LEG117: più minuti ai giovani
                riposo = dict(riposo or {})
                for gid in sq.get("giovani", ()):
                    if gid not in assenti:
                        riposo[gid] = riposo.get(gid, 0) - tattica.GIOVANI_TURNOVER
                riposo = {k: v for k, v in riposo.items() if v} or None
            if sq.get("voluti") or sq.get("riposa"):   # LEG140-LEG141: minuti chiesti al tecnico e riposo concesso
                riposo = dict(riposo or {})
                for gid, p in list((sq.get("voluti") or {}).items()) + [(x, -RIPOSO_CHIESTO) for x in sq.get("riposa") or ()]:
                    if gid not in assenti:
                        riposo[gid] = riposo.get(gid, 0) - p
                riposo = {k: v for k, v in riposo.items() if v} or None
            eta = sq.get("eta", {})
            in_gara = {g.id: (PARTENZA * (100 - salute[g.id].condizione), rischio(salute[g.id], g.id, eta.get(g.id, 27)),
                              malus_ritmo(salute[g.id]), salute[g.id].recidiva)
                       for g, _ in sq["rosa"]}
        chiave = (i, assenti, frozenset(riposo.items()) if riposo else None)
        if chiave not in self.cache:
            umore = sq.get("umore") or {}   # LEG137: chi è scontento rende un po' meno
            rosa = [(g, d + umore.get(g.id, 0.0)) for g, d in sq["rosa"] if g.id not in assenti]
            if len(rosa) < 11:   # emergenza: rientrano gli assenti che mancano da meno (prima gli squalificati)
                self.emergenze = getattr(self, "emergenze", 0) + 1
                fuori = sorted((x for x in sq["rosa"] if x[0].id in assenti),
                               key=lambda x: (salute[x[0].id].fuori if salute is not None else 0,
                                              squalificati.get(x[0].id, 0)))
                rosa += fuori[:11 - len(rosa)]
            self.cache[chiave] = prepara_formazione(rosa, sq["allenatore"], self.dati,
                                                    giovani=sq.get("giovani", frozenset()), riposo=riposo,
                                                    **self.per_scelta(i, rosa))
        return self.cache[chiave], in_gara

    def ex_in_campo(self, formazioni, a, b, neutro=False):
        """LEG143: chi ritrova il vecchio club rende un po' di più, o un po' di meno tra i fischi."""
        voci = getattr(self, "ex", None)
        if not voci:
            return
        for i, altro, fuori in ((a, b, False), (b, a, not neutro)):
            f = formazioni[i]
            punti = {s.id: voci[s.id][2 if fuori else 1] for s, *_ in f.titolari + f.panchina
                     if s.id in voci and voci[s.id][0] == altro}
            if any(punti.values()):
                formazioni[i] = Formazione(f.modulo, [(s, d + punti.get(s.id, 0.0), *resto) for s, d, *resto in f.titolari],
                                           [(s, d + punti.get(s.id, 0.0)) for s, d in f.panchina])

    def marcature(self, formazioni, a, b):
        """LEG173: chi ha deciso di marcare a uomo il giocatore più pericoloso di questo avversario."""
        undici = lambda f: [(s.id, p, s.valore_in(p) + d) for s, d, p, *_ in f.titolari]
        punti = {}
        for i, altro in ((a, b), (b, a)):
            piano = (self.squadre[i].get("piani_avv") or {}).get(altro)
            m = tattica.marcatura(undici(formazioni[i]), undici(formazioni[altro])) if piano and piano.get("marca") else None
            if m:
                punti.setdefault(altro, {})[m["uomo"]] = -m["toglie"]
                punti.setdefault(i, {})[m["marcatore"]] = -m["costa"]
        for i, voci in punti.items():
            f = formazioni[i]
            formazioni[i] = Formazione(f.modulo, [(s, d + voci.get(s.id, 0.0), *resto) for s, d, *resto in f.titolari],
                                       f.panchina)

    def peso_partita(self, a, b):
        """LEG142: quanto conta la partita per il morale (1; di più tra rivali)."""
        return (getattr(self, "calore", None) or {}).get((min(a, b), max(a, b)), 1.0)

    def per_scelta(self, i, rosa):
        """Tendenze spostate (LEG101) e vantaggio dell'intesa con i titolari di prima (LEG102) per la scelta."""
        intesa = self.intesa
        if intesa is None:
            return {}
        prima = self.titolari_prima.get(i)
        affiatati = None
        if prima and SCELTA_INTESA and getattr(intesa, "scelta", True):
            affiatati = {s.id: SCELTA_INTESA * intesa.effetto(s.id, s.posizione, prima) for s, _ in rosa}
        return {"spostamenti": intesa.spostamenti, "affiatati": affiatati}

    def conserva(self, chiave, e, a, b):
        """Dettaglio di una partita per il gioco: statistiche, giocatori con minuti e voti, cronaca. Solo quando
        qualcuno lo segue (self.segui): il simulatore non conserva niente."""
        if not self.segui:
            return None
        nomi = (self.squadre[a]["nome"], self.squadre[b]["nome"])
        voci = ("possesso", "tiri", "in_porta", "xg", "falli", "gialli", "rossi", "corner", "rigori")
        d = {"casa": a, "ospite": b, "gol": tuple(e["gol"]), "rigori": e.get("rigori"),
             "dts": bool(e.get("supplementari")), "approcci": e.get("approcci"), "priorita": e.get("priorita"),
             "stat": [{k: s.get(k, 0) for k in voci} for s in e["stat"]],
             "giocatori": [(gid, 0 if st["squadra"] == nomi[0] else 1, st["posto"], st["minuti"], st["voto"], st["gol"],
                            st["assist"], st["gialli"], st["rosso"], st["infortunio"], st["entrato"])
                           for gid, st in e["giocatori"].items()],
             "eventi": [(m, 0 if nome == nomi[0] else 1, testo) for m, nome, testo in (e["cronaca"] or [])
                        if testo != "rigore"]}
        self.dettagli_settimana[chiave] = d
        if a in self.segui or b in self.segui:
            self.dettagli[chiave] = d
        return chiave

    def dopo_partita(self, e, gialli, squalificati, soglia, numero_giornata):
        """Condizione, infortuni e squalifiche dopo una partita (campionato o coppa)."""
        salute, rnd, squadra_del_giocatore = self.salute, self.rnd, self.squadra_del_giocatore
        for gid, st in e["giocatori"].items():
            if salute is not None and st["minuti"]:
                sq = self.squadre[squadra_del_giocatore[gid]]
                pressing = sq["allenatore"].fil["pressing"]
                salute[gid].condizione -= CONDIZIONE_PARTITA * st["minuti"] / 90 * (0.85 + 0.3 * pressing / 100)
                self.minuti_settimana[gid] = self.minuti_settimana.get(gid, 0) + st["minuti"]   # LEG108
                if st["infortunio"]:
                    eta = sq.get("eta", {}).get(gid, 27)
                    self.infortuni.append((gid, squadra_del_giocatore[gid],
                                           *nuovo_infortunio(salute[gid], eta, rnd, sq.get("staff"), st["infortunio"]),
                                           st["infortunio"], numero_giornata, salute[gid].descrizione,
                                           salute[gid].ricaduta_muscolare))
            n = sanziona(gid, st, gialli, squalificati, soglia, rnd)
            if n:
                self.sanzioni["squalifiche"] += 1
                self.sanzioni["giornate"] += n
                if st["rosso"] and st["gialli"] < 2:
                    self.sanzioni["rossi_diretti"] += 1
                elif not st["rosso"]:
                    self.sanzioni["per_gialli"] += 1

    # -------------------------------------------- tattica (LEG116-LEG119)
    @staticmethod
    def forza(formazione):
        """Forza dell'undici schierato: valore nel posto più adesione (come valore_formazione)."""
        return statistics.fmean(s.valore_in(p) + d + ad for s, d, p, _, _, ad in formazione.titolari)

    def priorita(self, i, avversario, posizioni, coppa=False):
        """LEG117: quella scelta dall'utente, oppure quella del direttore del computer."""
        sq, T = self.squadre[i], self.tattica
        if T is None:
            return "normale"
        if sq.get("utente"):
            return (sq.get("priorita_coppa") if coppa else sq.get("priorita")) or "normale"
        if sq["nome"] in tattica.FORZA_PRIORITA:
            return tattica.FORZA_PRIORITA[sq["nome"]]
        forze = getattr(self, "forze", {})
        diff = forze.get(i, 0.0) - forze.get(avversario, 0.0) if i in forze and avversario in forze else 0.0
        turno = len(self.coppa.turni) if coppa and self.coppa is not None else 0
        return tattica.priorita_computer(sq.get("competenza", 50.0), coppa, turno, posizioni.get(i, 0),
                                         posizioni.get(avversario, 0), self.punti[i], self.punti[avversario],
                                         self.numero_giornata >= len(self.giornate) // 2, diff, self.rnd)

    def piani(self, a, b, formazioni, neutro=False):
        """Piano partita dei due tecnici (LEG116) e morale (LEG118); differenza di forza vera per la casa."""
        T = self.tattica
        fa, fb = self.forza(formazioni[a]), self.forza(formazioni[b])
        self.forze = getattr(self, "forze", {})
        self.forze[a], self.forze[b] = fa, fb
        diff = fa - fb + (0.0 if neutro else tattica.CASA_PUNTI)
        if T is None:
            return None, diff
        piani = []
        for i, d in ((a, diff), (b, -diff)):
            scelto = (self.squadre[i].get("piani_avv") or {}).get(b if i == a else a)   # LEG173
            x = tattica.piano_partita(self.squadre[i]["allenatore"], d, self.rnd, scelto and scelto.get("approccio"))
            x["morale"] = tattica.effetto_morale(T.morale[i])
            for voce in ("calci", "finali"):   # LEG174-LEG175: solo il club dell'utente
                if self.squadre[i].get(voce):
                    x[voce] = self.squadre[i][voce]
            T.approcci[i] = x
            k = T.conteggi
            k["partite"] += 1
            k["giusti"] += x["giusto"]
            k["approcci"][x["approccio"]] += 1
            piani.append(x)
        return tuple(piani), diff

    def contesto_discorso(self, i, posizioni=None):
        """Girone, distanza dall'obiettivo, giornate che mancano, vicinanza al limite (LEG119)."""
        posizioni = posizioni or {j: k + 1 for k, j in enumerate(self.ordina())}
        ng = len(self.giornate)
        girone = 0 if self.numero_giornata < ng // 2 else 1
        ob = self.squadre[i].get("obiettivo")
        pos = posizioni[i]
        return girone, tattica.distanza_obiettivo(ob, pos), ng - self.numero_giornata, tattica.vicino_al_limite(ob, pos)

    def parla(self, i, tono):
        """Discorso alla squadra i (l'utente, LEG119). Restituisce (variazione del morale, racconto)."""
        if self.tattica is None:
            raise ValueError("In questa stagione i discorsi non ci sono")
        if self.finito:
            raise ValueError("La stagione è finita")
        if tono not in tattica.TONI:
            raise ValueError("Tono sconosciuto")
        girone, dist, mancano, vicino = self.contesto_discorso(i)
        return self.tattica.parla(i, girone, tono, self.squadre[i]["allenatore"], dist, mancano, vicino, self.rnd)

    def discorsi_computer(self, posizioni):
        T = self.tattica
        if T is None or not tattica.DISCORSI_COMPUTER:
            return
        ng, meta = len(self.giornate), len(self.giornate) // 2
        girone = 0 if self.numero_giornata < meta else 1
        if self.numero_giornata - (0 if girone == 0 else meta) < 3:   # a inizio girone non c'è ancora niente da dire
            return
        ultime = (meta if girone == 0 else ng) - self.numero_giornata <= 2
        for i, sq in enumerate(self.squadre):
            if sq.get("utente") or (i, girone) in T.discorsi:
                continue
            _, dist, mancano, vicino = self.contesto_discorso(i, posizioni)
            if tattica.vuole_parlare(T.morale[i], dist, mancano, vicino, ultime):
                tono = tattica.tono_computer(sq.get("competenza", 50.0), T.morale[i], dist, mancano, vicino, self.rnd)
                T.parla(i, girone, tono, sq["allenatore"], dist, mancano, vicino, self.rnd)

    def gioca_giornata(self):
        squadre, dati, rnd, salute = self.squadre, self.dati, self.rnd, self.salute
        giocatori, squadra_del_giocatore = self.giocatori, self.squadra_del_giocatore
        numero_giornata, giornata = self.numero_giornata, self.giornate[self.numero_giornata]
        formazioni, in_gara, infortunati = {}, {}, set()
        intesa = self.intesa
        if numero_giornata in (0, len(self.giornate) // 2):   # LEG107: i club del computer scelgono l'intensità
            for sq in squadre:
                if sq.get("intensita_auto"):
                    sq["intensita"] = intensita_automatica(sq, salute, intesa)
        if intesa is not None:
            intesa.allinea_tecnici(squadre)   # un tecnico nuovo: la familiarità riparte (LEG71)
            self.cache.clear()                # tendenze e intesa cambiano ogni settimana (LEG101, LEG102)
        T = self.tattica
        posizioni = {i: k + 1 for k, i in enumerate(self.ordina())} if T is not None else {}
        avversario = {x: y for a, b in giornata for x, y in ((a, b), (b, a))}
        priorita = {i: self.priorita(i, avversario[i], posizioni) if i in avversario else "normale"
                    for i in range(self.n)}
        if T is not None:
            for p in priorita.values():
                T.conteggi["priorita"][p] += 1
            self.discorsi_computer(posizioni)
        for i, sq in enumerate(squadre):
            formazioni[i], dati_gara = self.schiera(i, self.squalificati, RIPOSO[0], priorita[i])
            self.titolari_prima[i] = [(s.id, p) for s, _, p, _, _, _ in formazioni[i].titolari]
            in_gara.update(dati_gara)
            if salute is not None:
                infortunati.update(g.id for g, _ in sq["rosa"] if salute[g.id].fuori > 0)
        self.indisponibili += len(infortunati)
        sconta(self.squalificati)
        self.ultima = []
        self.dettagli_settimana = {}
        for a, b in giornata:
            self.ex_in_campo(formazioni, a, b)
            self.marcature(formazioni, a, b)
            piani, diff = self.piani(a, b, formazioni)
            e = gioca_partita(squadre[a]["nome"], formazioni[a], squadre[a]["allenatore"],
                              squadre[b]["nome"], formazioni[b], squadre[b]["allenatore"],
                              rnd.getrandbits(32), dati, registro=bool(self.segui),
                              salute=in_gara if salute is not None else None, intesa=intesa,
                              staff=(squadre[a].get("staff"), squadre[b].get("staff")), tattica_=piani)
            if piani is not None:
                e["approcci"] = (piani[0]["approccio"], piani[1]["approccio"])
                e["priorita"] = (priorita[a], priorita[b])
            if intesa is not None:
                intesa.registra(e["giocatori"])
            ga, gb = e["gol"]
            self.fatti[a] += ga
            self.fatti[b] += gb
            self.diff[a] += ga - gb
            self.diff[b] += gb - ga
            if ga > gb:
                self.punti[a] += 3
                self.vinte[a] += 1
                self.perse[b] += 1
                self.scontri[(a, b)] = self.scontri.get((a, b), 0) + 3
            elif gb > ga:
                self.punti[b] += 3
                self.vinte[b] += 1
                self.perse[a] += 1
                self.scontri[(b, a)] = self.scontri.get((b, a), 0) + 3
            else:
                self.punti[a] += 1
                self.punti[b] += 1
                self.pari[a] += 1
                self.pari[b] += 1
                self.scontri[(a, b)] = self.scontri.get((a, b), 0) + 1
                self.scontri[(b, a)] = self.scontri.get((b, a), 0) + 1
            if T is not None:   # LEG118: il morale segue il risultato rispetto all'atteso
                pa = 3 if ga > gb else 1 if ga == gb else 0
                pb = 3 if gb > ga else 1 if ga == gb else 0
                peso = self.peso_partita(a, b)
                T.dopo_partita(a, pa, diff, squadre[b]["nome"], peso)
                T.dopo_partita(b, pb, -diff, squadre[a]["nome"], peso)
            self.ultima.append({"casa": a, "ospite": b, "gol": (ga, gb), "stat": e["stat"],
                                "approcci": e.get("approcci"), "priorita": e.get("priorita"),
                                "marcatori": [(gid, st["gol"]) for gid, st in e["giocatori"].items() if st["gol"]],
                                "chiave": self.conserva(f"c{numero_giornata + 1}-{a}-{b}", e, a, b)})
            for gid, st in e["giocatori"].items():
                tot = giocatori.setdefault(gid, {"minuti": 0, "presenze": 0, "voti": [], "gol": 0, "assist": 0,
                                                 "squadra": squadra_del_giocatore.get(gid)})
                tot["minuti"] += st["minuti"]
                tot["presenze"] += st["minuti"] > 0
                if st["voto"] is not None:
                    tot["voti"].append(st["voto"])
                tot["gol"] += st["gol"]
                tot["assist"] += st["assist"]
            self.dopo_partita(e, self.gialli, self.squalificati, GIALLI_PER_SQUALIFICA["campionato"], numero_giornata)
            if self.raccogli_partite:
                self.partite.append({"casa": a, "ospite": b, "gol": e["gol"], "stat": e["stat"]})
        coppa = self.coppa
        settimana_di_coppa = (coppa is not None and not coppa.finita
                              and numero_giornata + 1 == coppa.dopo[len(coppa.turni)])
        self.ultima_coppa = None
        if settimana_di_coppa:  # LEG60: turno in settimana, il recupero si divide in due metà
            if salute is not None:
                for sq in squadre:
                    carico = intensita(sq, coppa=True)["recupero"]
                    for s, _ in sq["rosa"]:
                        recupera(salute[s.id], s, sq["allenatore"], sq.get("eta", {}).get(s.id, 27), meta=True,
                                 prep=preparazione(sq["allenatore"], sq.get("staff")), carico=carico)
            self.turno_coppa(numero_giornata)
        self._settimana(numero_giornata, infortunati, settimana_di_coppa)
        self.numero_giornata += 1

    def _settimana(self, numero_giornata, infortunati, settimana_di_coppa=False, attive=None):
        """Fine settimana: recupero, rientri, ricadute e infortuni in allenamento, intesa, piani di allenamento e
        morale. infortunati: chi era fuori a inizio settimana. attive: indici delle squadre che hanno giocato (nei
        playoff); None = tutte."""
        squadre, dati, rnd, salute, intesa, T = self.squadre, self.dati, self.rnd, self.salute, self.intesa, self.tattica
        if salute is not None:  # la settimana: recupero, rientri, ricadute, allenamento
            minuti = self.minuti_settimana
            for i, sq in enumerate(squadre):
                if attive is not None and i not in attive:
                    continue
                allenatore, eta = sq["allenatore"], sq.get("eta", {})
                prep = preparazione(allenatore, sq.get("staff"))
                fattore_contatto = senza_contatto(prep, sq.get("staff"))
                carico = intensita(sq, coppa=settimana_di_coppa)   # LEG107
                for s, _ in sq["rosa"]:
                    stato = salute[s.id]
                    e_ = eta.get(s.id, 27)
                    recupera(stato, s, allenatore, e_, meta=settimana_di_coppa, prep=prep, carico=carico["recupero"])
                    m = min(1.0, minuti.get(s.id, 0) / 90)   # LEG108: ritmo partita
                    stato.ritmo = min(100.0, stato.ritmo + (100 - stato.ritmo) * RITMO_SALITA * m
                                      - min(RITMO_CALO * (1 - m), max(0.0, stato.ritmo - RITMO_MINIMO)))
                    if stato.ricaduta > 0:
                        stato.ricaduta -= 1
                    if s.id in infortunati:
                        stato.fuori -= 1
                        if stato.fuori <= 0:   # il rientro si sente con il ritmo perso (LEG108), non più con RIENTRO
                            stato.fuori = 0
                            stato.ricaduta = RICADUTA[0]
                            if not DETTAGLI_SALUTE and stato.gravita in ("grave", "gravissima"):
                                stato.condizione = min(stato.condizione, RIENTRO)
                    elif stato.fuori == 0 and rnd.random() < (INFORTUNIO_SETTIMANA * rischio(stato, s.id, e_) * fattore_contatto
                                                             * carico["allenamento"] * stato.recidiva):
                        self.infortuni.append((s.id, i, *nuovo_infortunio(stato, e_, rnd, sq.get("staff"), "allenamento"),
                                               "allenamento", numero_giornata, stato.descrizione,
                                               stato.ricaduta_muscolare))
            self.minuti_ultimi, self.minuti_settimana = minuti, {}   # LEG137: per l'umore
        if intesa is not None:   # la settimana: intesa e familiarità crescono con la pratica condivisa (LEG69)
            intesa.settimana(squadre, lambda p, c, a: richieste_tendenze(p, c, a, dati),
                             [intensita(sq, coppa=settimana_di_coppa)["pratica"] if attive is None or i in attive else 0.0
                              for i, sq in enumerate(squadre)])   # LEG107; nei playoff solo chi gioca
        for i, sq in enumerate(squadre):   # la settimana: piani individuali di allenamento (LEG88)
            piani = sq.get("piani")
            if not piani or (attive is not None and i not in attive):
                continue
            peso = allenamento.insegnamento(sq["allenatore"]) * intensita(sq, coppa=settimana_di_coppa)["piani"]
            in_rosa = {s.id for s, _ in sq["rosa"]}
            for gid, k in piani.items():
                if gid in in_rosa and (salute is None or salute[gid].fuori == 0):
                    self.allenamento[(gid, k)] = self.allenamento.get((gid, k), 0.0) + peso
        if T is not None:
            T.settimana()
        for sq in squadre:   # LEG117: la priorità dell'utente vale per una partita
            sq.pop("priorita", None)
            sq.pop("riposa", None)   # LEG140: il riposo chiesto dal tecnico vale per una settimana
        if len(self.cache) > 400:
            self.cache.clear()

    def turno_coppa(self, numero_giornata):
        """Un turno della coppa (LEG59): sorteggio, partite secche, supplementari e rigori in parità (LEG83), finale
        in campo neutro."""
        c, squadre, rnd, salute = self.coppa, self.squadre, self.rnd, self.salute
        nome = c.nomi[len(c.turni)]
        lista = c.partecipanti()
        rnd.shuffle(lista)
        coppie = [(a, b) if c.posto[a] > c.posto[b] else (b, a) for a, b in zip(lista[::2], lista[1::2])]
        formazioni, in_gara = {}, {}
        posizioni = {i: k + 1 for k, i in enumerate(self.ordina())} if self.tattica is not None else {}
        avversario = {x: y for a, b in coppie for x, y in ((a, b), (b, a))}
        priorita = {i: self.priorita(i, avversario[i], posizioni, coppa=True) for i in lista}
        if self.tattica is not None:
            for p in priorita.values():
                self.tattica.conteggi["priorita"][p] += 1
        for i in lista:
            formazioni[i], dati_gara = self.schiera(i, self.squalificati_coppa, RIPOSO_COPPA, priorita[i])
            in_gara.update(dati_gara)
        sconta(self.squalificati_coppa, {g.id for i in lista for g, _ in squadre[i]["rosa"]})
        finale = nome == "Finale"
        turno = {"nome": nome, "giornata": numero_giornata + 1, "partite": []}
        for a, b in coppie:
            self.ex_in_campo(formazioni, a, b, finale)
            self.marcature(formazioni, a, b)
            piani, _ = self.piani(a, b, formazioni, neutro=finale)
            e = gioca_partita(squadre[a]["nome"], formazioni[a], squadre[a]["allenatore"],
                              squadre[b]["nome"], formazioni[b], squadre[b]["allenatore"],
                              rnd.getrandbits(32), self.dati, registro=bool(self.segui),
                              salute=in_gara if salute is not None else None, campo_neutro=finale, rigori=True,
                              intesa=self.intesa, supplementari=SUPPLEMENTARI,
                              staff=(squadre[a].get("staff"), squadre[b].get("staff")), tattica_=piani)
            if piani is not None:
                e["approcci"] = (piani[0]["approccio"], piani[1]["approccio"])
                e["priorita"] = (priorita[a], priorita[b])
            if self.intesa is not None:
                self.intesa.registra(e["giocatori"])
            ga, gb = e["gol"]
            rigori = e.get("rigori")
            passa = a if (ga, rigori[0] if rigori else 0) > (gb, rigori[1] if rigori else 0) else b
            turno["partite"].append({"casa": a, "ospite": b, "gol": (ga, gb), "dts": bool(e.get("supplementari")),
                                     "approcci": e.get("approcci"), "priorita": e.get("priorita"),
                                     "gol_90": e.get("gol_90"), "rigori": rigori, "passa": passa,
                                     "marcatori": [(gid, st["gol"]) for gid, st in e["giocatori"].items() if st["gol"]],
                                     "chiave": self.conserva(f"k{len(c.turni) + 1}-{a}-{b}", e, a, b)})
            self.dopo_partita(e, self.gialli_coppa, self.squalificati_coppa, GIALLI_PER_SQUALIFICA["coppa"],
                              numero_giornata)
        vincitori = [p["passa"] for p in turno["partite"]]
        c.vive = (c.vive + vincitori) if (not c.turni and c.preliminare) else vincitori
        c.turni.append(turno)
        if finale:
            p = turno["partite"][0]
            c.vincitore, c.finalista = p["passa"], p["ospite"] if p["passa"] == p["casa"] else p["casa"]
        self.ultima_coppa = turno

    def avvia_playoff(self, n):
        """Fine del campionato: classifica definitiva (con il sorteggio per le parità) e tabellone dei playoff."""
        if not self.finito:
            raise ValueError("Il campionato non è finito")
        spareggio = [self.rnd.random() for _ in range(self.n)]
        self.classifica_finale = self.ordina(spareggio)
        self.playoff = Playoff(self.classifica_finale, n)

    def gioca_playoff(self):
        """Una giornata dei playoff: l'andata o il ritorno di ogni sfida del turno, oppure la finale. Squalifiche e
        gialli sono quelli del campionato; il recupero della settimana vale solo per chi gioca."""
        P, squadre, rnd, salute = self.playoff, self.squadre, self.rnd, self.salute
        if P is None or P.finito:
            raise ValueError("Nessuna partita di playoff da giocare")
        nome, gara = P.prossima()
        turno = P.turni[-1]
        finale = nome == "Finale"
        coppie = [((x["bassa"], x["alta"]) if gara == 0 and not finale else (x["alta"], x["bassa"]), x)
                  for x in turno["sfide"]]
        in_gioco = [i for (a, b), _ in coppie for i in (a, b)]
        numero = len(self.giornate) + P.giocate   # per gli infortuni, dopo l'ultima giornata
        if self.intesa is not None:
            self.intesa.allinea_tecnici(squadre)
            self.cache.clear()
        T = self.tattica
        priorita = {}
        for i in in_gioco:   # i club del computer giocano al massimo; l'utente sceglie (di base anche lui al massimo)
            sq = squadre[i]
            priorita[i] = (sq.get("priorita") or "massima") if sq.get("utente") else "massima"
            if T is not None:
                T.conteggi["priorita"][priorita[i]] += 1
        formazioni, in_gara, infortunati = {}, {}, set()
        for i in in_gioco:
            formazioni[i], dati_gara = self.schiera(i, self.squalificati, RIPOSO[0], priorita[i])
            self.titolari_prima[i] = [(s.id, p) for s, _, p, _, _, _ in formazioni[i].titolari]
            in_gara.update(dati_gara)
            if salute is not None:
                infortunati.update(g.id for g, _ in squadre[i]["rosa"] if salute[g.id].fuori > 0)
        sconta(self.squalificati, {g.id for i in in_gioco for g, _ in squadre[i]["rosa"]})
        self.dettagli_settimana = {}
        giornata = {"nome": nome, "gara": gara, "partite": []}
        for (a, b), sfida in coppie:
            andata = None
            if gara == 1:
                g0 = sfida["partite"][0]["gol"]   # all'andata giocava in casa la peggio piazzata, cioè b
                andata = (g0[1], g0[0])
            decisiva = finale or gara == 1
            self.ex_in_campo(formazioni, a, b, finale)
            self.marcature(formazioni, a, b)
            piani, _ = self.piani(a, b, formazioni, neutro=finale)
            e = gioca_partita(squadre[a]["nome"], formazioni[a], squadre[a]["allenatore"],
                              squadre[b]["nome"], formazioni[b], squadre[b]["allenatore"],
                              rnd.getrandbits(32), self.dati, registro=bool(self.segui),
                              salute=in_gara if salute is not None else None, campo_neutro=finale, rigori=decisiva,
                              intesa=self.intesa, supplementari=decisiva and SUPPLEMENTARI,
                              staff=(squadre[a].get("staff"), squadre[b].get("staff")), tattica_=piani, andata=andata)
            if piani is not None:
                e["approcci"] = (piani[0]["approccio"], piani[1]["approccio"])
                e["priorita"] = (priorita[a], priorita[b])
            if self.intesa is not None:
                self.intesa.registra(e["giocatori"])
            ga, gb = e["gol"]
            rigori = e.get("rigori")
            m = {"casa": a, "ospite": b, "gol": (ga, gb), "dts": bool(e.get("supplementari")), "gol_90": e.get("gol_90"),
                 "rigori": rigori, "approcci": e.get("approcci"), "priorita": e.get("priorita"), "passa": None,
                 "totale": None, "marcatori": [(gid, st["gol"]) for gid, st in e["giocatori"].items() if st["gol"]],
                 "chiave": self.conserva(f"p{len(P.turni)}{'ar'[gara] if not finale else 'f'}-{a}-{b}", e, a, b)}
            if decisiva:
                ta, tb = (ga + andata[0], gb + andata[1]) if andata else (ga, gb)
                m["totale"] = (ta, tb) if andata else None
                m["passa"] = sfida["passa"] = a if (ta, rigori[0] if rigori else 0) > (tb, rigori[1] if rigori else 0) else b
            sfida["partite"].append(m)
            giornata["partite"].append(m)
            self.dopo_partita(e, self.gialli, self.squalificati, GIALLI_PER_SQUALIFICA["campionato"], numero)
        self.ultima_playoff = giornata
        self._settimana(numero, infortunati, attive=set(in_gioco))
        P.giocate += 1
        P.avanza()
        return giornata

    def esito(self):
        """Classifica finale (indici), punti, statistiche per giocatore (con l'indice della sua squadra) e partite."""
        if self.classifica_finale is not None:   # fissata all'inizio dei playoff
            classifica = self.classifica_finale
        else:
            spareggio = [self.rnd.random() for _ in range(self.n)]
            classifica = self.ordina(spareggio)
        P = self.playoff
        playoff = None
        if P is not None:
            playoff = {"n": P.n, "vincitore": P.vincitore, "finalista": P.finalista, "turni": P.turni}
        coppa = None
        if self.coppa is not None:
            coppa = {"vincitore": self.coppa.vincitore, "finalista": self.coppa.finalista, "turni": self.coppa.turni}
        return {"classifica": classifica, "punti": self.punti, "differenza": self.diff, "fatti": self.fatti,
                "vinte": self.vinte, "pari": self.pari, "perse": self.perse,
                "giocatori": self.giocatori, "partite": self.partite, "giornate": 2 * (self.n - 1),
                "infortuni": self.infortuni, "indisponibili": self.indisponibili / (self.n * len(self.giornate)), "emergenze": getattr(self, "emergenze", 0),
                "intensita": [sq.get("intensita", "normale") for sq in self.squadre],
                "coppa": coppa, "playoff": playoff, "sanzioni": dict(self.sanzioni), "allenamento": dict(self.allenamento),
                "allenatori": [sq["allenatore"] for sq in self.squadre],
                "staff": [sq.get("staff") for sq in self.squadre],
                "tattica": (None if self.tattica is None else
                            {"conteggi": self.tattica.conteggi, "morale": list(self.tattica.morale)})}


def gioca_campionato(squadre, dati, rnd, raccogli_partite=False, a_meta=None, salute=None, coppa=None,
                     squalifiche=None, intesa=None, rose_meta=None, playoff=0, dopo_giornata=None):
    """squadre: lista di dict {nome, rosa: [(Scheda, delta)], allenatore}. Restituisce classifica (indici), punti,
    statistiche per giocatore (con l'indice della sua squadra), partite, coppa e squalifiche.

    a_meta(classifica): chiamata dopo il girone d'andata con gli indici in ordine di classifica; restituisce
    {indice: nuovo allenatore} per i club che cambiano tecnico (LEG33).

    salute: {id: Salute}, aggiornato sul posto (si conserva tra le stagioni); None = senza condizione e infortuni.
    coppa: ordine della stagione prima ([] = sorteggio), None = senza coppa. squalifiche: quelle della carriera
    (vedi Campionato). intesa: intesa.StatoIntesa della carriera, aggiornata sul posto; None = senza.
    rose_meta(classifica): dopo il girone d'andata, scambi di metà stagione (LEG93); restituisce {indice: rosa
    nuova come da rosa_per_motore} per i club che hanno cambiato rosa. playoff: 4 o 8 squadre ai playoff dopo
    l'ultima giornata (LEG129), 0 = senza. dopo_giornata(giocate, totale): il mercato durante la stagione
    (LEG168-LEG170), dopo ogni giornata tranne l'ultima; restituisce le rose cambiate come rose_meta."""
    c = Campionato(squadre, dati, rnd, raccogli_partite, salute, coppa, squalifiche, intesa)
    while not c.finito:
        if a_meta is not None and c.a_meta:
            for i, allenatore in a_meta(c.classifica_parziale()).items():
                c.cambia_allenatore(i, allenatore)
        if rose_meta is not None and c.a_meta:
            c.aggiorna_rose(rose_meta(c.classifica_parziale()))
        c.gioca_giornata()
        if dopo_giornata is not None and not c.finito:
            c.aggiorna_rose(dopo_giornata(c.numero_giornata, len(c.giornate)))
    if playoff:
        c.avvia_playoff(playoff)
        while not c.playoff.finito:
            c.gioca_playoff()
    return c.esito()


# ------------------------------------------------------------------ prova

def lega_di_prova(seme, dati=None, squadre=24):
    """Una lega come all'inizio di una carriera: draft iniziale e tecnici di simula_draft."""
    import simula_draft as sd
    dati = dati or carica_dati()
    catalogo_tecnici = sd.carica_tecnici()
    regole = sd.Regole(nome="prova", squadre=squadre, soglie_fasce=sd.soglie_fasce_tecnici(catalogo_tecnici))
    rnd = random.Random(seme)
    giocatori = sd.crea_giocatori(sd.carica_catalogo(), rnd)
    bacino, riserva = sd.estrai_bacino(giocatori, regole, rnd)
    sq = [sd.Squadra(numero=i, peso_futuro=rnd.uniform(0.2, 0.8)) for i in range(regole.squadre)]
    if regole.direttori:
        for s in sq:
            s.direttore = sd.dr.nuovo(rnd, regole.livello_ia, orizzonte=s.peso_futuro)
    if regole.conoscenza:
        sd.cn.prepara(giocatori, sq, bacino, rnd)
    tecnici = sd.tecnici_iniziali(catalogo_tecnici, riserva, regole, rnd)
    ordine = list(sq)
    rnd.shuffle(ordine)
    sd.assumi(ordine[::-1], tecnici, regole, rnd)
    sd.draft_iniziale(sq, bacino, regole, rnd, ordine)
    squadre_motore = [squadra_per_motore(s, dati, rnd) for s in sq]
    for s, x in zip(sq, squadre_motore):
        x["allenatore"] = sd.dai_mandato(s, x, regole, dati, rnd)
    return squadre_motore, sq, dati


def allenatore_di(tecnico, dati, rnd):
    if tecnico is None:
        return Allenatore.generico("TRAGHETTATORE", "Traghettatore", 60, rnd)
    if tecnico.id in dati.allenatori:
        return dati.allenatori[tecnico.id]
    if getattr(tecnico, "stile", None) is None:
        tecnico.stile = Allenatore.generico(tecnico.id, tecnico.nome, tecnico.indice, rnd)
    return tecnico.stile


def scheda_di(g, dati):
    """Scheda del motore di un giocatore della lega: quella del catalogo, con le posizioni imparate con
    l'allenamento diventate secondarie (LEG88)."""
    scheda = dati.schede[g.id]
    apprese = getattr(g, "apprese", ())
    if not apprese:
        return scheda
    cache = dati.__dict__.setdefault("_apprese", {})
    k = (g.id, apprese)
    if k not in cache:
        scarti = dict(scheda.scarti)
        for p in apprese:
            scarti[p] = scarti.get(p, -6) + 4
        cache[k] = replace(scheda, secondarie=tuple(scheda.secondarie) + apprese, scarti=scarti)
    return cache[k]


def rosa_per_motore(s, dati):
    """Rosa con lo scarto tra valore attuale e valore al picco del catalogo, giovani, età e piani."""
    return {"rosa": [(scheda_di(g, dati), g.valore - dati.schede[g.id].livello) for g in s.rosa],
            "giovani": frozenset(g.id for g in s.rosa if g.eta <= ETA_GIOVANI), "eta": {g.id: g.eta for g in s.rosa},
            "piani": allenamento.per_motore(s),
            # LEG107: l'intensità scelta dall'utente; None = la sceglie il tecnico (club del computer)
            "intensita": (FORZA_INTENSITA(s) if FORZA_INTENSITA else getattr(s, "intensita", None)) or "normale",
            "intensita_auto": not FORZA_INTENSITA and getattr(s, "intensita", None) is None}


def squadra_per_motore(s, dati, rnd):
    """Da una Squadra di simula_draft: la rosa (rosa_per_motore) con il nome e il tecnico."""
    return {"nome": f"Squadra {s.numero + 1}", **rosa_per_motore(s, dati),
            "allenatore": allenatore_di(s.tecnico, dati, rnd)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seme", type=int, default=1)
    args = parser.parse_args()
    squadre, _, dati = lega_di_prova(args.seme)
    a, b = squadre[0], squadre[1]
    fa, fb = prepara_formazione(a["rosa"], a["allenatore"], dati), prepara_formazione(b["rosa"], b["allenatore"], dati)
    e = gioca_partita(a["nome"], fa, a["allenatore"], b["nome"], fb, b["allenatore"], args.seme, dati, registro=True)
    for nome, f, all_ in ((a["nome"], fa, a["allenatore"]), (b["nome"], fb, b["allenatore"])):
        print(f"\n{nome} ({f.modulo}, tecnico {all_.nome})")
        for s, d, p, l, c, ad in f.titolari:
            print(f"  {p:3} {l:2} {c:5} {s.nome:28} {s.livello + d:5.1f}  adesione {ad:+.1f}")
    print()
    for m, sq, testo in e["cronaca"]:
        print(f"{m:3}' {sq}: {testo}")
    print(f"\nRisultato {e['gol'][0]}-{e['gol'][1]}")
    for nome, st in zip((a["nome"], b["nome"]), e["stat"]):
        print(f"{nome}: tiri {st['tiri']} (in porta {st['in_porta']}), xG {st['xg']:.2f}, possesso "
              f"{st['possesso']:.0%}, falli {st['falli']}, gialli {st['gialli']}, corner {st['corner']}")


if __name__ == "__main__":
    main()
