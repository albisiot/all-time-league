"""Mercato e contratti dei giocatori (DEC11, regole LEG24–LEG30) per simula_draft.py.

Lega chiusa con le stesse risorse per tutti:
- tetto ingaggi uguale per tutti i club, rigido, pari a MARGINE_TETTO volte il monte ingaggi medio della lega
  a inizio estate, prima delle scadenze; il margine si sceglie a inizio partita (TETTI, LEG67), anche senza tetto;
- stipendio fissato alla firma dal valore atteso nel contratto, rispetto alla forza media degli undici della lega
  in quel momento (1 credito): raddoppia ogni RADDOPPIO punti, con un minimo;
- contratti da 1 a 5 stagioni: nel draft iniziale scadenze sfalsate da 1 a 4; dal draft annuale contratto da
  esordiente di 3 stagioni, stipendio basso secondo la posizione della scelta, opzione del club per altre 2;
- alla scadenza l'esordiente fino a ETA_PRELAZIONE anni resta al club se il club lo vuole e lo stipendio di
  mercato entra nel tetto (prelazione); con il rinnovo alla scadenza (Regole.rinnovi_scadenza) il club può tenere
  allo stesso modo anche tutti gli altri, allo stipendio di mercato e per la durata secondo l'età, se entra nel
  tetto: l'utente chi vuole, il computer solo i titolari e con probabilità pari alla competenza del direttore
  (come i rinnovi anticipati); chi non resta diventa svincolato;
- mercato degli svincolati: ogni svincolato sceglie tra i club che lo vogliono e hanno spazio nel tetto. Conta lo
  stipendio offerto (chi ha più spazio offre fino al 30% in più), il ruolo promesso (titolare, e quanto più forte
  dei titolari del suo ruolo), poi un poco il club di prima e la forza della squadra; senza tetto lo stipendio
  conta solo fino al premio massimo sopra la richiesta;
- firme per tornare ai minimi di ruolo: sempre possibili allo stipendio minimo, anche oltre il tetto.

I club decidono chi vale il posto da titolare secondo la propria stima (conoscenza.py), non il valore reale.
Taglio (LEG29): un club con direttore sportivo del computer (direttore.py) può tagliare una riserva per far
posto a uno svincolato che giocherebbe titolare; metà dello stipendio resta nel suo monte per la stagione.
Il direttore competente tiene anche spazio nel tetto per i rinnovi dell'anno dopo.
"""
import math
import statistics
from collections import Counter

import direttore as dr
import spogliatoio as sp

# Valore che vale 1 credito: la forza media degli undici della lega, aggiornata a ogni estate. Gli stipendi sono
# relativi alla lega, così la scala non cambia se la lega nel suo insieme si rafforza o si indebolisce.
RIFERIMENTO = {"valore": 70.0}
RADDOPPIO = 6.0             # punti di valore per raddoppiare lo stipendio
MINIMO = 0.3                # stipendio minimo in crediti
MARGINE_TETTO = 1.03        # tetto = margine × monte ingaggi medio della lega
TETTI = {"Stretto": 1.00, "Normale": MARGINE_TETTO, "Largo": 1.15, "Nessuno": math.inf}  # scelta a inizio partita
# Tetto scelto dall'utente come cifra fissa (gioco.py, "Personalizzato"): limiti e monte ingaggi medio tipico della lega
# dopo il draft iniziale (20,0-21,1 con 20-30 squadre), che dà il margine equivalente per la cassa del club
TETTO_LIBERO = (15.0, 60.0)
MONTE_MEDIO_TIPICO = 20.5
DURATA_INIZIALE = (1, 4)    # contratti del draft iniziale: scadenze sfalsate
DURATA_ESORDIENTE = 3
OPZIONE_ESORDIENTE = 2      # stagioni in più a scelta del club
AUMENTO_OPZIONE = 2.0       # stipendio dell'opzione = stipendio da esordiente × aumento
ESORDIENTE_MASSIMO = 1.5    # stipendio della prima scelta del draft annuale
ETA_PRELAZIONE = 24
ROSA_MASSIMA_IA = 30        # comportamento dei club del computer, non regola
CONSIDERATI = 250           # svincolati più forti esaminati dai club in ogni sessione
# Scelta dello svincolato tra le offerte (comportamento, da tarare)
PREMIO_MASSIMO = 0.3        # un club con molto spazio offre fino al 30% sopra lo stipendio di mercato
PESO_SOLDI = 3.0            # utilità per ogni unità di logaritmo dello stipendio offerto
PESO_TITOLARE = 1.0         # sarebbe titolare
PESO_RUOLO = 0.1            # per punto di valore sopra il titolare più debole del suo ruolo (fino a 10)
PESO_LEALTA = 0.5           # il club di prima
PESO_FORZA = 0.05           # per punto di forza del club sopra la media
RUMORE_SCELTA = 0.3


def valore_atteso(g):
    """Valore che il mercato si aspetta nei prossimi anni: crescita possibile e declino atteso a metà."""
    return g.valore + 0.5 * (g.margine - g.declino_atteso())


def stipendio_di_mercato(g):
    return max(MINIMO, 2 ** ((valore_atteso(g) - RIFERIMENTO["valore"]) / RADDOPPIO))


def durata(g):
    eta = g.eta - g.scarto_eta
    return 4 if eta <= 26 else 3 if eta <= 29 else 2 if eta <= 31 else 1


def monte(s):
    """Stipendi della rosa più la metà degli stipendi dei tagliati nella stagione (LEG29)."""
    return sum(g.stipendio for g in s.rosa) + s.morto


def firma(g, s, stipendio, anni, esordiente=False):
    g.squadra, g.stipendio, g.anni, g.esordiente = s.numero, stipendio, anni, esordiente
    g.durata = anni   # LEG126: durata firmata, per il rinnovo anticipato
    g.opzione = esordiente
    g.ex_squadra = None
    g.bloccato = True  # firmato quest'estate: niente scambi fino alla prossima (LEG78)
    if g not in s.rosa:
        s.rosa.append(g)


def contratti_iniziali(squadre, rnd):
    """Dopo il draft iniziale: contratti a scadenze sfalsate."""
    RIFERIMENTO["valore"] = statistics.fmean(s.forza() for s in squadre)
    for s in squadre:
        for g in s.rosa:
            firma(g, s, stipendio_di_mercato(g), rnd.randint(*DURATA_INIZIALE))


def tetto(squadre, margine=None):
    """Inizio estate, prima delle scadenze: margine × monte ingaggi medio della lega (predefinito MARGINE_TETTO;
    math.inf = senza tetto). Aggiorna anche il valore di riferimento degli stipendi."""
    RIFERIMENTO["valore"] = statistics.fmean(s.forza() for s in squadre)
    for s in squadre:
        s.morto = 0.0  # i tagli pesano solo sulla stagione in cui avvengono
        for g in s.rosa:
            g.bloccato = False  # inizio dell'estate: si possono di nuovo scambiare (LEG78)
    margine = MARGINE_TETTO if margine is None else margine
    return math.inf if math.isinf(margine) else margine * statistics.fmean(monte(s) for s in squadre)


def contratto_esordiente(g, s, numero_scelta, scelte_totali):
    quota = (numero_scelta - 1) / max(1, scelte_totali - 1)
    firma(g, s, ESORDIENTE_MASSIMO - quota * (ESORDIENTE_MASSIMO - MINIMO), DURATA_ESORDIENTE, esordiente=True)


def nei_piani(g, s, regole):
    """Il club lo vuole tenere: è tra i migliori del suo macro-ruolo fino alla profondità desiderata."""
    stessi = sorted((x for x in s.rosa if x.ruolo == g.ruolo), key=lambda x: -valore_atteso(x))
    return g in stessi[:regole.obiettivo[g.ruolo]]


def scadenze(squadre, liberi, valore_tetto, regole, contatori, rnd=None, competenza=None):
    """Fine dei contratti: opzione e prelazione sugli esordienti; con il rinnovo alla scadenza (e rnd) il club tiene
    i titolari allo stipendio di mercato, se entra nel tetto, con probabilità pari alla competenza del direttore
    (competenza(s) da 0 a 100, predefinito 50). Gli altri diventano svincolati."""
    rinnovo = rnd is not None and getattr(regole, "rinnovi_scadenza", True)
    for s in squadre:
        for g in list(s.rosa):
            g.anni -= 1
        p = (competenza(s) if competenza else 50.0) / 100
        s.forza()
        in_scadenza = sorted((g for g in s.rosa if g.anni <= 0), key=lambda g: -valore_atteso(g))
        pendenti = sum(g.stipendio for g in in_scadenza)   # stipendi di chi scade e non è ancora deciso
        for g in in_scadenza:
            pendenti -= g.stipendio
            if g.esordiente and g.opzione and nei_piani(g, s, regole):
                g.anni, g.stipendio, g.opzione = OPZIONE_ESORDIENTE, g.stipendio * AUMENTO_OPZIONE, False
                g.durata = OPZIONE_ESORDIENTE
                g.bloccato = True
                contatori["opzioni"] += 1
                continue
            if g.esordiente and g.eta <= ETA_PRELAZIONE and nei_piani(g, s, regole):
                nuovo = stipendio_di_mercato(g)
                if monte(s) - g.stipendio + nuovo <= valore_tetto:
                    firma(g, s, nuovo, durata(g))
                    contatori["prelazioni"] += 1
                    continue
            if rinnovo and g.id in s.titolari and rnd.random() < p:
                nuovo = stipendio_di_mercato(g)
                nuovo *= sp.rincaro(g)   # LEG137: scontento, chiede di più o non rinnova
                if not sp.rifiuta(g) and monte(s) - pendenti - g.stipendio + nuovo <= valore_tetto + 1e-9:
                    firma(g, s, nuovo, durata(g))
                    contatori["rinnovi_scadenza"] += 1
                    continue
            s.rosa.remove(g)
            g.squadra, g.stipendio, g.anni, g.esordiente, g.opzione = None, 0.0, 0, False, False
            g.ex_squadra = s.numero
            liberi.append(g)
            contatori["scaduti"] += 1


# ------------------------------------------------------------------ rinnovi anticipati (LEG126-LEG127)
ETA_ANTICIPATO_IA = 29        # il computer rinnova in anticipo fino a questa età


def rinnovabile_in_anticipo(g, restano):
    """LEG126: contratto firmato per almeno 2 stagioni (contratti di prima senza durata: almeno 2 stagioni rimaste) e
    almeno `restano` stagioni ancora da giocare (1 in estate dopo le scadenze, 2 durante la stagione)."""
    durata_firmata = getattr(g, "durata", 0)
    return g.anni >= restano and (durata_firmata >= 2 or (durata_firmata == 0 and g.anni >= 2))


def condizioni_anticipato(g):
    """Stipendio di mercato del momento, mai meno di quello attuale; durata secondo l'età (LEG26)."""
    return max(stipendio_di_mercato(g), g.stipendio), durata(g)


def rinnova_anticipato(g, stipendio, anni):
    """Il nuovo contratto sostituisce il vecchio da subito; l'esordiente perde opzione e prelazione (LEG27)."""
    g.stipendio, g.anni, g.durata = stipendio, anni, anni
    g.esordiente = g.opzione = False


def rinnovi_anticipati(squadre, valore_tetto, rnd, contatori, competenza=None):
    """LEG127: in estate, dopo le scadenze, i club del computer rinnovano in anticipo i titolari fino a 29 anni con una
    sola stagione rimasta, se il nuovo stipendio entra nel tetto; con probabilità pari alla competenza del direttore.
    competenza(s): da 0 a 100 (predefinito 50)."""
    for s in squadre:
        p = (competenza(s) if competenza else 50.0) / 100
        s.forza()
        for g in sorted(s.rosa, key=lambda g: -valore_atteso(g)):
            if (g.anni != 1 or g.esordiente or g.eta > ETA_ANTICIPATO_IA or g.id not in s.titolari
                    or not rinnovabile_in_anticipo(g, 1)):
                continue
            stipendio, anni = condizioni_anticipato(g)
            if sp.rifiuta(g):   # LEG137
                continue
            stipendio *= sp.rincaro(g)
            aumento = stipendio > g.stipendio + 1e-9
            if anni < 2 or (aumento and monte(s) - g.stipendio + stipendio > valore_tetto + 1e-9) or rnd.random() >= p:
                continue
            rinnova_anticipato(g, stipendio, anni)
            contatori["anticipati"] = contatori.get("anticipati", 0) + 1


# ------------------------------------------------------------------ trattative dell'utente (LEG145)
DURATA_MASSIMA = 5
NO_MASSIMI = 3                # dopo tre no non tratta più fino alla stagione dopo
OSTINAZIONE = 1.05            # a ogni no chiede il 5% in più
ETA_SICUREZZA = 30            # da questa età un contratto lungo vale più dei soldi
PASSO_LUNGO = {"giovane": 1.05, "maturo": 1.02, "anziano": 0.97}   # per ogni stagione oltre la durata naturale
PASSO_CORTO = {"giovane": 1.02, "maturo": 1.03, "anziano": 1.05}   # per ogni stagione in meno
SERENO = (70.0, 0.06)         # con l'umore da 70 a 100 si accontenta fino al 6% in meno
MARGINE = {"esigente": (0.01, 0.04), "tranquillo": (0.05, 0.11), "uomo_squadra": (0.05, 0.11)}
MARGINE_BASE = (0.03, 0.08)   # quanto meno di quello che chiede gli basta davvero


def durate(g):
    """Le durate che si possono firmare: fino a una stagione oltre quella naturale per l'età."""
    return list(range(1, min(DURATA_MASSIMA, durata(g) + 1) + 1))


def fattore_durata(g, anni):
    """Quanto cambia lo stipendio che chiede con una durata diversa da quella naturale."""
    k = anni - durata(g)
    tipo = "anziano" if g.eta - g.scarto_eta >= ETA_SICUREZZA else "giovane" if g.margine > 2 else "maturo"
    return PASSO_LUNGO[tipo] ** k if k >= 0 else PASSO_CORTO[tipo] ** -k


def richiesta(g, anni, no=0):
    """Quello che chiede per restare: stipendio di mercato, durata, umore e i no già detti."""
    soglia, sconto = SERENO
    u = sp.umore(g)
    sereno = 1 - sconto * max(0.0, u - soglia) / (100 - soglia)
    return max(MINIMO, round(stipendio_di_mercato(g) * fattore_durata(g, anni) * sp.rincaro(g) * sereno
                             * OSTINAZIONE ** no, 2))


def gli_basta(g, anni, no, seme, stagione):
    """La cifra più bassa che accetta davvero: un po' meno di quella che chiede, secondo il carattere."""
    basso, alto = MARGINE.get(sp.carattere(seme, g.id), MARGINE_BASE)
    margine = sp.caso(seme, "contratto", g.id, stagione).uniform(basso, alto)
    return max(MINIMO, round(richiesta(g, anni, no) * (1 - margine), 2))


def _soglie(s):
    """Valore del titolare più debole per macro-ruolo: chi lo supera gioca."""
    s.forza()
    soglia = {}
    for g in s.rosa:
        if g.id in s.titolari:
            soglia[g.ruolo] = min(soglia.get(g.ruolo, 999.0), g.valore)
    return soglia


def mercato_svincolati(squadre, liberi, valore_tetto, regole, rnd, contatori, bisogno_posizione,
                       valuta=None, chiave=None, utente=None, offerte_utente=None, durate_utente=None):
    """Sessione degli svincolati, dal più forte: ogni club offre se c'è spazio nel tetto e il giocatore
    sarebbe titolare o copre un ruolo scoperto; il giocatore sceglie l'offerta migliore.

    valuta(s, g): valore del giocatore secondo il club s (predefinito: il valore reale). Il ruolo promesso è
    quello che il club crede; chiave: ordine in cui il mercato esamina gli svincolati (predefinito: valore reale).
    utente, offerte_utente: numero del club dell'utente e le sue offerte {id: stipendio} (gioco.py). Quel club non
    offre da solo: offre solo per i giocatori scelti, se lo stipendio entra ancora nel tetto quando tocca a loro.
    Il giocatore giudica la sua offerta come le altre. durate_utente: {id: stagioni} offerte (LEG145): una durata
    diversa da quella naturale vale come uno stipendio più alto o più basso.
    """
    durate_utente = durate_utente or {}
    valuta = valuta or (lambda s, g: g.valore)
    offerte_utente = offerte_utente or {}
    # Spazio utilizzabile: il tetto meno quanto il direttore tiene per i rinnovi dell'anno dopo (LEG46)
    limiti = {s.numero: valore_tetto - dr.riserva_rinnovi(s, stipendio_di_mercato, lambda g, s: nei_piani(g, s, regole))
              for s in squadre}
    tagli = Counter()
    tagliati = []
    soglie = {s.numero: _soglie(s) for s in squadre}
    forze = {s.numero: s.forza() for s in squadre}
    media = statistics.fmean(forze.values())
    ordine = chiave or (lambda g: -g.valore)
    candidati = sorted(liberi, key=ordine)[:CONSIDERATI]
    if offerte_utente:  # anche gli svincolati scelti dall'utente fuori dai più forti
        visti = {g.id for g in candidati}
        candidati = sorted(candidati + [g for g in liberi if g.id in offerte_utente and g.id not in visti], key=ordine)
    firmati = set()

    senza_tetto = math.isinf(valore_tetto)

    def utilita(s, g, offerta, richiesta, titolare, margine):
        if senza_tetto:  # LEG67: senza tetto i soldi non costano; oltre il premio massimo non convincono di più
            offerta = min(offerta, richiesta * (1 + PREMIO_MASSIMO))
        lealta = 0.0
        if g.ex_squadra == s.numero:   # LEG137: chi se n'è andato scontento non torna volentieri
            lealta = PESO_LEALTA if sp.umore(g) >= sp.SCONTENTO else -2 * PESO_LEALTA
        return (PESO_SOLDI * math.log(offerta / richiesta) + PESO_TITOLARE * titolare
                + PESO_RUOLO * max(0.0, min(10.0, margine)) + lealta
                + PESO_FORZA * (forze[s.numero] - media) + rnd.gauss(0, RUMORE_SCELTA))

    for g in candidati:
        richiesta = stipendio_di_mercato(g)
        offerte = []
        for s in squadre:
            if g.ex_squadra == s.numero and sp.rifiuta(g):   # LEG137
                continue
            if s.numero == utente:
                offerta = offerte_utente.get(g.id)
                if offerta is None or monte(s) + offerta > valore_tetto + 1e-9:
                    continue
                stimato = valuta(s, g)
                titolare = stimato > soglie[s.numero].get(g.ruolo, -1.0)
                margine = stimato - soglie[s.numero].get(g.ruolo, stimato)
                equivale = offerta / fattore_durata(g, durate_utente[g.id]) if durate_utente.get(g.id) else offerta
                offerte.append((utilita(s, g, equivale, richiesta, titolare, margine), s, offerta, None))
                continue
            if len(s.rosa) >= ROSA_MASSIMA_IA:
                continue
            stimato = valuta(s, g)
            # LEG103: un nuovo titolare costa il tempo per costruire intesa e familiarità (chi torna no)
            inserimento = getattr(s, "inserimento", 0.0) if g.ex_squadra != s.numero else 0.0
            titolare = stimato - inserimento > soglie[s.numero].get(g.ruolo, -1.0)
            limite = limiti[s.numero]
            taglio = None
            if monte(s) + richiesta > limite:
                if not titolare:
                    continue
                taglio = _da_tagliare(s, g, stimato, richiesta, limite, valuta, regole, tagli)
                if taglio is None:
                    continue
            serve = (s.conta(g.ruolo) < regole.obiettivo[g.ruolo]
                     or bisogno_posizione(g, s.copertura(), regole) > 0)
            if not (titolare or serve):
                continue
            spazio = limite - monte(s) + (taglio.stipendio / 2 if taglio else 0.0)
            offerta = richiesta * (1 + min(PREMIO_MASSIMO, PREMIO_MASSIMO * (spazio / richiesta - 1) / 2))
            offerta = min(offerta, spazio)
            margine = stimato - soglie[s.numero].get(g.ruolo, stimato)
            offerte.append((utilita(s, g, offerta, richiesta, titolare, margine), s, offerta, taglio))
        if not offerte:
            continue
        _, s, richiesta, taglio = max(offerte, key=lambda x: x[0])
        if taglio is not None:
            taglia(taglio, s)
            tagli[s.numero] += 1
            tagliati.append(taglio)
            contatori["tagli"] += 1
        if g.ex_squadra == s.numero:
            contatori["rinnovi"] += 1
        elif g.ex_squadra is not None and g.valore >= 75:
            contatori["cambi_forti"] += 1
        contatori["firme_mercato"] += 1
        firma(g, s, richiesta, (durate_utente.get(g.id) if s.numero == utente else None) or durata(g))
        firmati.add(g.id)
        soglie[s.numero] = _soglie(s)
        forze[s.numero] = s.forza()
    return [g for g in liberi if g.id not in firmati] + tagliati


def _da_tagliare(s, g, stimato, richiesta, limite, valuta, regole, tagli):
    """LEG29 per i club del computer: una riserva da tagliare per far posto a uno svincolato che giocherebbe
    titolare e vale almeno SCARTO_TAGLIO di più secondo il club. None se non conviene o non basta."""
    if s.direttore is None or tagli[s.numero] >= dr.TAGLI_MASSIMI:
        return None
    s.forza()
    possibili = [x for x in s.rosa if x.id not in s.titolari and x.stipendio > MINIMO
                 and s.conta(x.ruolo) > regole.minimi[x.ruolo]
                 and stimato - valuta(s, x) >= dr.SCARTO_TAGLIO
                 and monte(s) - x.stipendio / 2 + richiesta <= limite]
    return min(possibili, key=lambda x: valuta(s, x), default=None)


def taglia(g, s):
    """Il giocatore diventa svincolato; metà dello stipendio resta nel monte del club per la stagione."""
    s.rosa.remove(g)
    s.morto += g.stipendio / 2
    g.squadra, g.stipendio, g.anni, g.esordiente, g.opzione, g.ex_squadra = None, 0.0, 0, False, False, None


def completa_contratti(squadre):
    """Chi è entrato in rosa per i minimi o per completare la rosa: contratto di un anno, stipendio minimo."""
    for s in squadre:
        for g in s.rosa:
            if g.anni <= 0:
                firma(g, s, MINIMO, 1)


def libera(g):
    """Svincolato da più di una stagione: nessun contratto e nessun legame con il club di prima."""
    g.stipendio, g.anni, g.esordiente, g.opzione, g.ex_squadra = 0.0, 0, False, False, None


def riepilogo(squadre, valore_tetto):
    monti = [monte(s) for s in squadre]
    return {"tetto": valore_tetto if math.isfinite(valore_tetto) else None, "monte_medio": statistics.fmean(monti), "monte_max": max(monti),
            "monte_min": min(monti), "sopra_tetto": sum(m > valore_tetto + 1e-9 for m in monti)}
