"""Cassa dei club e contratti di tecnici e staff (regole LEG110-LEG115) per simula_draft.py e gioco.py.

- Ogni estate tutti i club ricevono la stessa ENTRATA; quello che non si spende resta fino a MASSIMO (LEG110). La
  cassa non va sotto zero, è separata dal tetto ingaggi e paga cartellini (scambi.Crediti) e stipendi di tecnico e
  staff.
- Tecnici e staff hanno un contratto: x.stipendio (crediti a stagione) e x.anni (stagioni ancora da giocare, compresa
  quella in corso o in arrivo). Gli stipendi della stagione si pagano tutti insieme a inizio stagione (paga); chi
  arriva a stagione iniziata paga metà stipendio. A fine stagione (estate) gli anni scendono di uno: a zero il
  contratto è scaduto e si rinnova allo stipendio del momento oppure la persona torna libera (LEG113).
- Uscita prima della scadenza (esonero o cambio): metà degli stipendi non ancora pagati, subito dalla cassa.
- disponibile(s): quello che il club può spendere senza mancare gli stipendi della stagione in arrivo.
- ATTIVA False: niente cassa né stipendi (prove senza, come prima della LEG110).
- La cassa cresce con il tetto ingaggi (imposta_scala): con Largo o senza tetto entrata e massimo sono VOLTE volte
  più grandi, così l'entrata di una stagione paga qualunque tecnico più il migliore di ogni ruolo dello staff.
- Gli stipendi di tecnici e staff non dipendono dalla cassa; i prezzi in crediti sì. I prezzi dei cartellini sono
  tarati su un'entrata di ENTRATA_PREZZI: con un'entrata più grande ogni credito vale SCALA = ENTRATA / ENTRATA_PREZZI
  volte meno (scambi.valore_credito, prezzo_riferimento, peso_credito), così gli scambi restano in proporzione e la
  cassa più grande serve a pagare tecnici e staff.
"""
import math

ATTIVA = True
# Entrata con tetto Stretto o Normale: 7,5 perché si possa prendere anche il tecnico più caro (6,55) tenendo da parte
# lo stipendio minimo dei quattro ruoli dello staff ancora da scegliere (0,5-0,65)
ENTRATA_BASE = 7.5            # crediti a ogni club ogni estate (con 24 squadre)
MASSIMO_BASE = 15.0           # la cassa non supera questo valore all'arrivo dell'entrata
ENTRATA_PREZZI = 6.5          # entrata su cui sono tarati i prezzi in crediti (LEG110-LEG112)
# volte della cassa secondo il margine del tetto ingaggi (mercato.TETTI e il tetto scelto come cifra): crescono in
# linea retta tra questi punti, senza salti. Stretto e Normale 1; Largo 3 (entrata 22,5: il tecnico più caro, 6,55,
# più quattro figure dello staff al massimo, 3,2 l'una); da 1,50 in su 4, come senza tetto
VOLTE_TETTO = ((1.03, 1.0), (1.15, 3.0), (1.50, 4.0))
VOLTE_SENZA_TETTO = 4.0
VOLTE = 1.0
ENTRATA = ENTRATA_BASE
MASSIMO = MASSIMO_BASE
SCALA = ENTRATA / ENTRATA_PREZZI
TECNICO = (2.0, 8.0)          # stipendio di un tecnico all'indice medio e punti di indice per raddoppiarlo
STAFF = (0.5, 15.0)           # lo stesso per una figura dello staff
RIFERIMENTO = {"tecnici": 70.0, "staff": 55.0}   # indice medio (i tecnici dal catalogo: lo imposta simula_draft)
DURATA_IA = 2                 # stagioni dei contratti firmati dai club del computer
PREZZO_INDICE = 2.0           # club del computer: punti di indice del tecnico che vuole per ogni credito di stipendio
PREZZO_STAFF = 6.0            # lo stesso per lo staff
RUOLI_STAFF = ("medico", "preparatore", "osservatore", "analista")


def imposta_scala(margine):
    """Cassa per il tetto ingaggi della lega: margine come in mercato.TETTI (None = il predefinito, math.inf = senza
    tetto). Imposta VOLTE, ENTRATA, MASSIMO e SCALA (valore dei crediti). Da chiamare prima di inizia e a ogni
    ripresa di una partita salvata. Restituisce VOLTE."""
    global VOLTE, ENTRATA, MASSIMO, SCALA
    if margine is not None and math.isinf(margine):
        VOLTE = VOLTE_SENZA_TETTO
    else:
        m = 1.03 if margine is None else margine
        VOLTE = VOLTE_TETTO[-1][1]
        for (m0, v0), (m1, v1) in zip(((0.0, VOLTE_TETTO[0][1]),) + VOLTE_TETTO, VOLTE_TETTO):
            if m <= m1:
                VOLTE = round(v0 + (v1 - v0) * (m - m0) / (m1 - m0), 2)
                break
    ENTRATA, MASSIMO = ENTRATA_BASE * VOLTE, MASSIMO_BASE * VOLTE
    SCALA = ENTRATA / ENTRATA_PREZZI
    return VOLTE


def stipendio_tecnico(t):
    return round(TECNICO[0] * 2 ** ((t.indice - RIFERIMENTO["tecnici"]) / TECNICO[1]), 2)


def stipendio_staff(p):
    return round(STAFF[0] * 2 ** ((p.indice - RIFERIMENTO["staff"]) / STAFF[1]), 2)


def stipendio(x):
    """Stipendio di mercato di un tecnico o di una persona dello staff."""
    return stipendio_staff(x) if hasattr(x, "ruolo") and hasattr(x, "valori") else stipendio_tecnico(x)


def persone(s):
    """Tecnico e staff sotto contratto con il club."""
    elenco = [s.tecnico] if getattr(s, "tecnico", None) is not None else []
    return elenco + [p for p in (getattr(s, r, None) for r in RUOLI_STAFF) if p is not None]


def cassa(s):
    return getattr(s, "cassa", 0.0)


def impegni(s):
    """Stipendi della stagione in arrivo non ancora pagati."""
    if not ATTIVA or getattr(s, "pagata", False):
        return 0.0
    return sum(getattr(x, "stipendio", 0.0) for x in persone(s) if getattr(x, "anni", 1) > 0)


def disponibile(s):
    """Quanto il club può spendere ora (cartellini, nuove firme, uscite) senza mancare gli stipendi."""
    if not ATTIVA:
        return math.inf
    return max(0.0, cassa(s) - impegni(s))


def muovi(s, importo, voce, movimenti=True):
    """importo positivo: entra; negativo: esce. voce: descrizione per i movimenti della stagione (app)."""
    s.cassa = round(cassa(s) + importo, 2)
    if movimenti:
        s.__dict__.setdefault("movimenti", []).append((voce, round(importo, 2)))


def inizia(squadre):
    """A inizio carriera: un'entrata a ogni club, stagione ancora da pagare."""
    for s in squadre:
        s.cassa, s.pagata, s.movimenti = (ENTRATA if ATTIVA else 0.0), False, []
        if ATTIVA:
            s.movimenti.append(("Entrata", ENTRATA))


def firma(s, x, anni):
    """Contratto per la persona x con il club s. A stagione già pagata (metà stagione) paga subito metà stipendio."""
    x.stipendio = stipendio(x) if ATTIVA else 0.0
    x.anni = anni
    if ATTIVA and getattr(s, "pagata", False):
        muovi(s, -0.5 * x.stipendio, f"Metà stipendio di {x.nome}")


def costo_uscita(s, x):
    """Metà degli stipendi non ancora pagati di x."""
    if not ATTIVA:
        return 0.0
    da_pagare = max(0, getattr(x, "anni", 0) - (1 if getattr(s, "pagata", False) else 0))
    return round(0.5 * da_pagare * getattr(x, "stipendio", 0.0), 2)


def puo_uscire(s, x):
    return costo_uscita(s, x) <= disponibile(s) + getattr(x, "stipendio", 0.0) * (not getattr(s, "pagata", False)) + 1e-9


def esci(s, x, voce=None):
    """x lascia il club prima della scadenza: paga la metà degli stipendi che restano."""
    c = costo_uscita(s, x)
    if c > 0:
        muovi(s, -c, voce or f"Uscita anticipata di {x.nome}")
    x.anni = 0


def estate(squadre):
    """Fine stagione: entrata (fino a MASSIMO), una stagione in meno nei contratti, stagione nuova da pagare."""
    if not ATTIVA:
        return
    for s in squadre:
        s.movimenti = []
        nuova = min(MASSIMO, cassa(s) + ENTRATA)
        muovi(s, nuova - cassa(s), "Entrata" if nuova - cassa(s) >= ENTRATA - 1e-9 else "Entrata (fino al massimo)")
        s.pagata = False
        for x in persone(s):
            x.anni = getattr(x, "anni", 1) - 1


def scaduti(s):
    return [x for x in persone(s) if getattr(x, "anni", 1) <= 0]


def rinnova(s, x, anni=DURATA_IA):
    """Rinnovo allo stipendio del momento."""
    firma(s, x, anni)


def paga(squadre):
    """Inizio stagione: ogni club paga gli stipendi della stagione di tecnico e staff."""
    if not ATTIVA:
        return
    for s in squadre:
        if getattr(s, "pagata", False):
            continue
        totale = impegni(s)
        if totale:
            muovi(s, -min(totale, cassa(s)), "Stipendi di tecnico e staff")
        s.pagata = True


def peso_credito(s):
    """Quanto pesa un credito per il club rispetto a un club con la cassa a metà del massimo: 1,5 con la cassa vuota,
    0,5 con la cassa piena (come scambi.valore_credito). Con la cassa più grande (SCALA) ogni credito pesa meno."""
    return (1.5 - min(1.0, disponibile(s) / MASSIMO)) / SCALA


def utilita_tecnico(s, t, stima):
    """Come il club del computer confronta i tecnici: indice stimato meno il costo (LEG113), che pesa di più con
    poca cassa."""
    return stima - (PREZZO_INDICE * peso_credito(s) * stipendio_tecnico(t) if ATTIVA else 0.0)


def utilita_staff(s, p, stima):
    return stima - (PREZZO_STAFF * peso_credito(s) * stipendio_staff(p) if ATTIVA else 0.0)


def puo_sostituire(s, vecchio, nuovo, riserva=0.0):
    """Il club può prendere `nuovo` al posto di `vecchio` (o di nessuno): uscita anticipata più stipendio del nuovo
    entro la cassa disponibile, contando che lo stipendio del vecchio non è più da pagare."""
    if not ATTIVA:
        return True
    libera = disponibile(s)
    costo = stipendio(nuovo) * (0.5 if getattr(s, "pagata", False) else 1.0)
    if vecchio is not None:
        costo += costo_uscita(s, vecchio)
        if not getattr(s, "pagata", False) and getattr(vecchio, "anni", 0) > 0:
            libera += getattr(vecchio, "stipendio", 0.0)
    return costo + riserva <= libera + 1e-9


PREZZO_ECCEDENZA = 0.5   # LEG112: crediti per ogni punto di stipendio di mercato sopra il contratto, per stagione
PREZZO_QUOTA = 2.0       # crediti per ogni punto di stipendio di mercato (cresce con il valore atteso)


def prezzo_riferimento(stipendio_mercato, stipendio_contratto, anni):
    """LEG112: prezzo indicativo in crediti di un giocatore, dalle stime di chi guarda (SCALA volte di più con la
    cassa più grande)."""
    eccedenza = max(0.0, stipendio_mercato - stipendio_contratto) * max(1, anni)
    return round(SCALA * (PREZZO_ECCEDENZA * eccedenza + PREZZO_QUOTA * stipendio_mercato), 1)


def adegua(squadre, pagata):
    """Salvataggi di prima della LEG110: un'entrata a ogni club e contratti di 2 stagioni per tecnici e staff."""
    for s in squadre:
        if hasattr(s, "cassa"):
            continue
        s.cassa, s.pagata, s.movimenti = ENTRATA, pagata, [("Entrata", ENTRATA)]
        for x in persone(s):
            x.stipendio, x.anni = stipendio(x), DURATA_IA


def accessibile(s, x, gia=0.0):
    """Il club può firmare x: la cassa copre il suo stipendio della stagione (gia: stipendio di chi lascia il posto,
    già contato negli impegni)."""
    if not ATTIVA:
        return True
    costo = stipendio(x) * (0.5 if getattr(s, "pagata", False) else 1.0)
    return costo <= disponibile(s) + gia + 1e-9
