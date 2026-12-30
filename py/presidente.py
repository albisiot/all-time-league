"""Richieste del presidente e del tecnico (LEG139-LEG141): il direttore sportivo sta in mezzo.

- Presidente (LEG139): ogni club ha un presidente con il suo carattere, fisso dal seme. Fa poche richieste a stagione:
  una all'inizio, una dopo la metà, una prima di un derby, una in estate. A ogni richiesta si può dire di sì, chiedere un
  traguardo più leggero o rifiutare. Riuscire porta fiducia, mancarla la toglie; da sole le richieste non danno più di
  5 punti a stagione, non ne tolgono più di 8 e non portano mai all'esonero.
- Tecnico (LEG140): chiede un rinforzo quando il mercato è aperto e il riposo per un titolare stanco. Il rapporto con
  lui (0-100, parte da 50) decide se ascolta le richieste di minuti.
- Minuti (LEG141): si può chiedere al tecnico di far giocare di più un giocatore; accetta secondo il rapporto e la
  distanza dai titolari.
- Formazione (LEG172): si può chiedere al tecnico di far partire titolare un giocatore, che ascolta come per i minuti, o
  di lasciarlo a riposo nella prossima giornata.

Le richieste sono dizionari semplici; tutto dal seme della carriera, senza usare il generatore della partita.
"""
from spogliatoio import caso

# carattere: nome, descrizione, pesi dei tipi di richiesta
CARATTERI = {
    "ambizioso": ("Ambizioso", "Guarda la classifica prima di tutto",
                  {"posizione": 4, "coppa": 3, "punti": 2, "stella": 2}),
    "risparmiatore": ("Risparmiatore", "Vuole i conti in ordine", {"monte": 6, "giovane": 2, "vivaio": 2}),
    "stelle": ("Amante delle stelle", "Vuole nomi che riempiano lo stadio", {"stella": 6, "coppa": 2, "punti": 1}),
    "giovani": ("Tifoso dei giovani", "Vuole vedere in campo i ragazzi", {"giovane": 6, "vivaio": 5}),
    "impaziente": ("Impaziente", "Vuole risultati subito", {"punti": 6, "posizione": 3}),
}
IN_CAMPO, IN_ESTATE = ("posizione", "punti", "giovane", "coppa"), ("stella", "monte", "vivaio")
PESO_BASE = 1                   # peso dei tipi che non sono i suoi
NOMI = {"posizione": "La classifica a metà stagione", "punti": "Una striscia di risultati", "giovane": "Un giovane in campo",
        "coppa": "La coppa", "derby": "Il derby", "stella": "Un giocatore di nome", "monte": "Un monte ingaggi più basso",
        "vivaio": "Una rosa più giovane", "rinforzo": "Un rinforzo", "riposo": "Riposo per un titolare"}

FIDUCIA = {"riuscita": 3.0, "fallita": -4.0, "rifiutata": -1.5}
LEGGERA = (0.5, 0.75)           # richiesta più leggera: metà del premio, tre quarti della penalità
SENZA_RISPOSTA = 0.5            # quota del premio e della penalità se non si è risposto
GUADAGNO_MASSIMO = 5.0          # fiducia che le richieste possono dare in una stagione
PERDITA_MASSIMA = 8.0           # e togliere
MINIMO_FIDUCIA = 1.0            # da sole non portano mai all'esonero
P_DERBY = 0.6                   # quanto spesso chiede di vincere il derby

GARE = 6                        # partite su cui si contano i punti
GARE_GIOVANE, QUOTA_GIOVANE = 8, (0.5, 0.3)   # partite e quota dei minuti chiesta, piena e leggera
ETA_GIOVANE = 21
SCARTO_STELLA = 3               # punti in meno nella richiesta più leggera
QUOTA_MONTE = (0.90, 0.95)      # del monte ingaggi medio della lega (o del tetto, se più basso)
ETA_VIVAIO = 21

# ------------------------------------------------------------------ tecnico (LEG140)
RAPPORTO_INIZIO = 50.0
RAPPORTO = {("rinforzo", "riuscita"): 12.0, ("rinforzo", "fallita"): -10.0, ("rinforzo", "rifiutata"): -4.0,
            ("riposo", "riuscita"): 6.0, ("riposo", "rifiutata"): -4.0}
STAGIONE = 0.25                 # d'estate il rapporto torna di un quarto verso 50
SCARTO_RUOLO = 1.0              # reparto sotto la media della lega: chiede un rinforzo
CONDIZIONE_RIPOSO, RIPOSI = 76.0, 2   # sotto questa condizione chiede riposo per uno dei migliori; volte a stagione

# ------------------------------------------------------------------ minuti (LEG141)
SPINTA_MINUTI = 5.0             # punti di vantaggio nella scelta dell'undici
COSTO_MINUTI = -4.0             # rapporto, quando accetta
RAPPORTO_MINIMO = 30.0          # sotto non ascolta
DISTANZA = (6.0, 0.08)          # punti sotto il titolare che accetta con rapporto 50; in più per punto di rapporto
MASSIMO_SPINTE = 2
# Indicazioni per la formazione (LEG172)
SPINTA_TITOLARE = 12.0          # punti di vantaggio nella scelta dell'undici di chi deve partire titolare
COSTO_TITOLARE = -2.0           # rapporto, quando il tecnico accetta
MASSIMO_INDICAZIONI = 3         # titolari chiesti insieme, e altrettanti giocatori a riposo


def carattere(seme, numero):
    return caso(seme, "presidente", numero).choice(sorted(CARATTERI))


def scegli(seme, stagione, quando, quale, possibili):
    """Un tipo di richiesta tra quelli possibili, secondo il carattere del presidente."""
    if not possibili:
        return None
    pesi = CARATTERI[quale][2]
    return caso(seme, "richiesta", stagione, quando).choices(possibili, [pesi.get(t, PESO_BASE) for t in possibili])[0]


def fiducia(richiesta, esito):
    """Punti di fiducia di una richiesta del presidente con quell'esito."""
    p = FIDUCIA[esito]
    if richiesta["stato"] == "leggera":
        return p * LEGGERA[p < 0]
    return p * SENZA_RISPOSTA if richiesta["stato"] == "attesa" and esito != "rifiutata" else p


def livello_rapporto(x):
    return ("ottimo" if x >= 75 else "buono" if x >= 58 else "normale" if x >= 42 else "teso" if x >= RAPPORTO_MINIMO
            else "pessimo")


def ascolta(rapporto, distanza):
    """Il tecnico accetta di far giocare di più chi vale `distanza` punti meno del titolare più debole del ruolo."""
    base, passo = DISTANZA
    return rapporto >= RAPPORTO_MINIMO and distanza <= base + passo * (rapporto - RAPPORTO_INIZIO)
