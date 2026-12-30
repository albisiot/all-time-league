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
- mercato degli svincolati in GIORNATE giornate (LEG157): in ognuna ogni svincolato riceve le offerte dei club che lo
  vogliono e hanno spazio nel tetto, e firma o aspetta; chi aspetta si accontenta di meno, ma i club intanto finiscono
  spazio e posti (LEG158). Contano lo stipendio offerto (chi ha più spazio offre fino al 30% in più), il ruolo promesso
  (titolare, e quanto più forte dei titolari del suo ruolo), poi un poco il club di prima e la forza della squadra; senza tetto lo stipendio
  conta solo fino al premio massimo sopra la richiesta;
- firme per tornare ai minimi di ruolo: sempre possibili allo stipendio minimo, anche oltre il tetto.

I club decidono chi vale il posto da titolare secondo la propria stima (conoscenza.py), non il valore reale.
Taglio (LEG29): un club con direttore sportivo del computer (direttore.py) può tagliare una riserva per far
posto a uno svincolato che giocherebbe titolare; metà dello stipendio resta nel suo monte per la stagione.
Il direttore competente tiene anche spazio nel tetto per i rinnovi dell'anno dopo.
Chi taglia un giocatore non lo riprende tra gli svincolati fino all'estate dopo (LEG167): può farlo un altro club.
Durante la stagione (LEG169-LEG170) gli svincolati firmano finché non manca meno di un quarto del campionato.
"""
import math
import random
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
        s.tagliati, s.sostituiti = set(), set()   # LEG167, LEG170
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


def richiesta(g, anni, no=0, di_fuori=False, base=None):
    """Quello che chiede per restare: stipendio di mercato, durata, umore e i no già detti. di_fuori: uno svincolato che
    non viene da quel club (LEG169), dove l'umore non c'entra; base: lo stipendio stimato da chi tratta, se non è quello vero."""
    soglia, sconto = SERENO
    u = sp.umore(g)
    umore = 1.0 if di_fuori else sp.rincaro(g) * (1 - sconto * max(0.0, u - soglia) / (100 - soglia))
    base = stipendio_di_mercato(g) if base is None else base
    return max(MINIMO, round(base * fattore_durata(g, anni) * umore * OSTINAZIONE ** no, 2))


def gli_basta(g, anni, no, seme, stagione, di_fuori=False):
    """La cifra più bassa che accetta davvero: un po' meno di quella che chiede, secondo il carattere."""
    basso, alto = MARGINE.get(sp.carattere(seme, g.id), MARGINE_BASE)
    margine = sp.caso(seme, "contratto", g.id, stagione).uniform(basso, alto)
    return max(MINIMO, round(richiesta(g, anni, no, di_fuori) * (1 - margine), 2))


# ------------------------------------------------------------------ mercato degli svincolati a giornate (LEG157-LEG158)
GIORNATE = 6                  # l'ultima chiude il mercato: chi ha un'offerta firma comunque
SOGLIE_FIRMA = (0.4, 0.0, -0.4, -0.9, -1.5)   # quanto deve piacere un'offerta per firmare nelle prime cinque, rispetto
                              # a quello che il giocatore si aspetta: chi aspetta si accontenta sempre di più
ATTESA_PER_CLUB = 3           # l'attesa dell'estate si misura sui primi svincolati: 3 per club
SUPERA = 0.01                 # di quanto l'offerta dell'utente deve piacere più delle altre


class Mercato:
    """LEG157: il mercato degli svincolati di un'estate, giornata per giornata. Si salva con la partita; le offerte
    dell'utente stanno in gioco.py e quello che si ricava dalle rose lo rifà Sessione."""

    def __init__(self, seme):
        self.seme = seme                  # dei gusti e dell'ambizione di ogni svincolato (LEG158)
        self.giorno = 0                   # giornate finite
        self.attesa = None                # quanto piacciono di solito, quest'estate, le offerte migliori
        self.attese = {}                  # id -> quanto gli piaceva l'offerta migliore all'apertura, se più di così
        self.interesse = {}               # id -> quanti club del computer gli farebbero un'offerta adesso
        self.tagli = Counter()            # club -> riserve tagliate per far posto (LEG29)
        self.firme = []                   # (giornata, id, club, stipendio, stagioni)

    @property
    def finito(self):
        return self.giorno >= GIORNATE


class _Club:
    """Quello che serve sapere di un club mentre firma, rifatto solo quando la sua rosa cambia."""

    def __init__(self, s, limite):
        self.s, self.limite = s, limite
        self.tenuto, self.posti = 0.0, 0   # crediti e posti messi da parte per chi sta ancora pensando
        self.aggiorna()

    def aggiorna(self):
        s = self.s
        self.forza = s.forza()             # calcola anche i titolari
        self.soglie = {}                   # valore del titolare più debole per macro-ruolo: chi lo supera gioca
        for g in s.rosa:
            if g.id in s.titolari:
                self.soglie[g.ruolo] = min(self.soglie.get(g.ruolo, 999.0), g.valore)
        self.monte, self.quanti = monte(s), len(s.rosa)
        self.copertura, self.ruoli = s.copertura(), Counter(g.ruolo for g in s.rosa)


class Offerta:
    """L'offerta di un club a uno svincolato, con quanto gli piace."""
    __slots__ = ("utilita", "club", "stipendio", "taglio", "titolare")

    def __init__(self, utilita, club, stipendio, taglio, titolare):
        self.utilita, self.club, self.stipendio, self.taglio, self.titolare = utilita, club, stipendio, taglio, titolare


class Sessione:
    """Il mercato `m` con le rose, il monte ingaggi e le offerte di adesso: gioca una giornata o risponde alle domande.

    valuta(s, g): valore del giocatore secondo il club s (predefinito: il valore reale). Il ruolo promesso è quello che
    il club crede; chiave: ordine in cui il mercato esamina gli svincolati (predefinito: valore reale).
    utente, offerte, durate: numero del club dell'utente, le sue offerte {id: stipendio} e le stagioni offerte (LEG145).
    Quel club non offre da solo: offre solo ai giocatori scelti, se lo stipendio entra ancora nel tetto quando tocca a
    loro. Il giocatore giudica la sua offerta come le altre; una durata diversa da quella naturale vale come uno
    stipendio più alto o più basso."""

    def __init__(self, m, squadre, valore_tetto, regole, bisogno_posizione, valuta=None, chiave=None, utente=None,
                 offerte=None, durate=None, contatori=None):
        self.m, self.squadre, self.tetto, self.regole = m, squadre, valore_tetto, regole
        self.bisogno, self.valuta = bisogno_posizione, valuta or (lambda s, g: g.valore)
        self.chiave = chiave or (lambda g: -g.valore)
        self.utente, self.offerte, self.durate = utente, offerte or {}, durate or {}
        self.contatori = Counter() if contatori is None else contatori
        # Spazio utilizzabile: il tetto meno quanto il direttore tiene per i rinnovi dell'anno dopo (LEG46)
        self.club = {s.numero: _Club(s, valore_tetto - dr.riserva_rinnovi(s, stipendio_di_mercato,
                                                                         lambda g, s: nei_piani(g, s, regole)))
                     for s in squadre}
        self.media = statistics.fmean(c.forza for c in self.club.values())
        self._stime, self._gusti = {}, {}

    def stima(self, s, g):
        k = (s.numero, g.id)
        v = self._stime.get(k)
        if v is None:
            v = self._stime[k] = self.valuta(s, g)
        return v

    def carattere(self, g):
        """LEG158: l'ambizione dello svincolato (quanto alza o abbassa quello che vuole per firmare subito) e quanto gli
        piace ogni club: restano gli stessi per tutto il mercato."""
        v = self._gusti.get(g.id)
        if v is None:
            caso = random.Random(f"{self.m.seme}|{g.id}")
            v = self._gusti[g.id] = (caso.gauss(0, RUMORE_SCELTA),
                                     {s.numero: caso.gauss(0, RUMORE_SCELTA) for s in self.squadre})
        return v

    def candidati(self, liberi):
        """I più forti secondo il mercato, più quelli a cui l'utente ha fatto un'offerta."""
        ordine = sorted(liberi, key=self.chiave)
        return ordine[:CONSIDERATI] + [g for g in ordine[CONSIDERATI:] if g.id in self.offerte]

    def utilita(self, c, g, offerta, richiesta, titolare, margine, gusto):
        if math.isinf(self.tetto):  # LEG67: senza tetto i soldi non costano; oltre il premio massimo non convincono di più
            offerta = min(offerta, richiesta * (1 + PREMIO_MASSIMO))
        lealta = 0.0
        if g.ex_squadra == c.s.numero:   # LEG137: chi se n'è andato scontento non torna volentieri
            lealta = PESO_LEALTA if sp.umore(g) >= sp.SCONTENTO else -2 * PESO_LEALTA
        return (PESO_SOLDI * math.log(offerta / richiesta) + PESO_TITOLARE * titolare
                + PESO_RUOLO * max(0.0, min(10.0, margine)) + lealta + PESO_FORZA * (c.forza - self.media) + gusto)

    def promesso(self, c, g):
        """(sarebbe titolare, punti sopra il titolare più debole del suo ruolo) secondo il club."""
        stimato = self.stima(c.s, g)
        return stimato > c.soglie.get(g.ruolo, -1.0), stimato - c.soglie.get(g.ruolo, stimato)

    def offerta_utente(self, c, g, richiesta, gusto):
        offerta = self.offerte.get(g.id)
        if offerta is None or c.monte + offerta > self.tetto + 1e-9:
            return None
        titolare, margine = self.promesso(c, g)
        equivale = offerta / fattore_durata(g, self.durate[g.id]) if self.durate.get(g.id) else offerta
        return Offerta(self.utilita(c, g, equivale, richiesta, titolare, margine, gusto), c, offerta, None, titolare)

    def offerta_computer(self, c, g, richiesta, gusto):
        """Il club offre se c'è spazio nel tetto e il giocatore sarebbe titolare o copre un ruolo scoperto."""
        s = c.s
        if c.quanti + c.posti >= ROSA_MASSIMA_IA:
            return None
        stimato = self.stima(s, g)
        # LEG103: un nuovo titolare costa il tempo per costruire intesa e familiarità (chi torna no)
        inserimento = getattr(s, "inserimento", 0.0) if g.ex_squadra != s.numero else 0.0
        titolare = stimato - inserimento > c.soglie.get(g.ruolo, -1.0)
        impegnati, taglio = c.monte + c.tenuto, None
        if impegnati + richiesta > c.limite:
            if titolare:
                taglio = self._da_tagliare(c, g, stimato, richiesta)
            if taglio is None:
                return None
        elif not (titolare or c.ruoli[g.ruolo] < self.regole.obiettivo[g.ruolo]
                  or self.bisogno(g, c.copertura, self.regole) > 0):
            return None
        spazio = c.limite - impegnati + (taglio.stipendio / 2 if taglio else 0.0)
        offerta = richiesta * (1 + min(PREMIO_MASSIMO, PREMIO_MASSIMO * (spazio / richiesta - 1) / 2))
        offerta = min(offerta, spazio)
        margine = stimato - c.soglie.get(g.ruolo, stimato)
        return Offerta(self.utilita(c, g, offerta, richiesta, titolare, margine, gusto), c, offerta, taglio, titolare)

    def raccogli(self, g, richiesta, gusti, solo_computer=False):
        """Le offerte che lo svincolato avrebbe adesso, una per club che gliela fa."""
        offerte = []
        for s in self.squadre:
            if g.id in s.tagliati or (g.ex_squadra == s.numero and sp.rifiuta(g)):   # LEG167, LEG137
                continue
            if s.numero == self.utente:
                o = None if solo_computer else self.offerta_utente(self.club[s.numero], g, richiesta, gusti[s.numero])
            else:
                o = self.offerta_computer(self.club[s.numero], g, richiesta, gusti[s.numero])
            if o is not None:
                offerte.append(o)
        return offerte

    def soglia(self, giorno, g):
        """LEG158: l'utilità con cui il giocatore firma nella giornata `giorno`; nell'ultima firma comunque. Si aspetta
        quello che i club offrono di solito quest'estate o, se è meglio, quello che offrivano a lui all'apertura: così i
        più cercati non firmano tutti il primo giorno, se nessuno rilancia."""
        if giorno >= GIORNATE:
            return -math.inf
        return self.m.attese.get(g.id, self.m.attesa) + SOGLIE_FIRMA[giorno - 1] + self.carattere(g)[0]

    def sondaggio(self, liberi):
        """All'apertura e dopo ogni giornata: quanti club del computer farebbero un'offerta a ogni svincolato, con lo
        spazio e i posti di adesso. All'apertura anche l'attesa: la mediana dell'offerta migliore per i primi."""
        m = self.m
        for c in self.club.values():
            c.tenuto, c.posti = 0.0, 0
        m.interesse, migliori, prima_volta = {}, {}, m.attesa is None
        for i, g in enumerate(self.candidati(liberi)):
            offerte = self.raccogli(g, stipendio_di_mercato(g), self.carattere(g)[1], solo_computer=True)
            if offerte:
                m.interesse[g.id] = len(offerte)
                if prima_volta:
                    migliori[g.id] = max(o.utilita for o in offerte), i < ATTESA_PER_CLUB * len(self.squadre)
        if prima_volta:
            primi = [u for u, tra_i_primi in migliori.values() if tra_i_primi]
            m.attesa = statistics.median(primi) if primi else 0.0
            m.attese = {k: u for k, (u, _) in migliori.items() if u > m.attesa}

    def giornata(self, liberi):
        """LEG157: dal più forte, ogni svincolato riceve le offerte dei club, con lo spazio e i posti di adesso, e firma
        la preferita se arriva a quello che vuole oggi. Altrimenti aspetta, e per oggi il club del computer che
        preferisce gli tiene da parte crediti e posto davanti ai più deboli di lui. Fino alla penultima giornata i club
        non guardano chi non interessa a nessuno. Restituisce chi è ancora svincolato, con i tagliati."""
        m = self.m
        if m.attesa is None:
            self.sondaggio(liberi)
        giorno, contatori = m.giorno + 1, self.contatori
        for c in self.club.values():
            c.tenuto, c.posti = 0.0, 0
        firmati, tagliati = set(), []
        for g in self.candidati(liberi):
            if giorno < GIORNATE and g.id not in self.offerte and not m.interesse.get(g.id):
                continue
            richiesta = stipendio_di_mercato(g)
            offerte = self.raccogli(g, richiesta, self.carattere(g)[1])
            if not offerte:
                continue
            scelta = max(offerte, key=lambda o: o.utilita)
            if scelta.utilita < self.soglia(giorno, g):
                sue = [o for o in offerte if o.club.s.numero != self.utente]
                if sue:
                    o = max(sue, key=lambda o: o.utilita)
                    o.club.tenuto += o.stipendio - (o.taglio.stipendio / 2 if o.taglio else 0.0)
                    o.club.posti += 0 if o.taglio else 1
                continue
            c, s = scelta.club, scelta.club.s
            if scelta.taglio is not None:
                taglia(scelta.taglio, s)
                m.tagli[s.numero] += 1
                tagliati.append(scelta.taglio)
                contatori["tagli"] += 1
            if g.ex_squadra == s.numero:
                contatori["rinnovi"] += 1
            elif g.ex_squadra is not None and g.valore >= 75:
                contatori["cambi_forti"] += 1
            contatori["firme_mercato"] += 1
            contatori[f"firme_giornata_{giorno}"] += 1
            firma(g, s, scelta.stipendio, (self.durate.get(g.id) if s.numero == self.utente else None) or durata(g))
            m.firme.append((giorno, g.id, s.numero, g.stipendio, g.anni))
            firmati.add(g.id)
            c.aggiorna()
        m.giorno = giorno
        liberi = [g for g in liberi if g.id not in firmati] + tagliati
        if not m.finito:
            self.sondaggio(liberi)
        return liberi

    # ------------------------------------------------------------ domande dell'utente: non cambiano niente
    def offerte_di_oggi(self, g):
        """LEG158: le offerte dei club del computer a uno svincolato, come se toccasse a lui adesso, dalla preferita."""
        return sorted(self.raccogli(g, stipendio_di_mercato(g), self.carattere(g)[1], solo_computer=True),
                      key=lambda o: -o.utilita)

    def per_firmare(self, g, altre):
        """LEG158: lo stipendio con cui l'offerta dell'utente, per la durata naturale, arriverebbe alla soglia della
        prossima giornata e supererebbe quelle degli altri club (cifra() lo dice per un'altra durata). None se i soldi non
        bastano (senza tetto). altre: offerte_di_oggi."""
        c, richiesta = self.club[self.utente], stipendio_di_mercato(g)
        titolare, margine = self.promesso(c, g)
        resto = self.utilita(c, g, richiesta, richiesta, titolare, margine, self.carattere(g)[1][self.utente])
        serve = max([self.soglia(self.m.giorno + 1, g)] + [o.utilita + SUPERA for o in altre[:1]])
        if serve == -math.inf:
            return 0.0
        chiede = richiesta * math.exp((serve - resto) / PESO_SOLDI)
        return None if math.isinf(self.tetto) and chiede > richiesta * (1 + PREMIO_MASSIMO) + 1e-9 else chiede

    def risposta(self, g):
        """LEG158: che cosa risponde a fine giornata chi ha un'offerta dell'utente e non ha firmato: quanto chiede per
        firmare domani e il club con cui sta per firmare, se l'offerta dell'utente non basta."""
        altre = self.offerte_di_oggi(g)
        soglia = self.soglia(self.m.giorno + 1, g)
        return {"giorno": self.m.giorno, "chiede": self.per_firmare(g, altre),
                "vicino": altre[0].club.s.numero if altre and altre[0].utilita >= soglia else None}

    def _da_tagliare(self, c, g, stimato, richiesta):
        """LEG29 per i club del computer: una riserva da tagliare per far posto a uno svincolato che giocherebbe
        titolare e vale almeno SCARTO_TAGLIO di più secondo il club. None se non conviene o non basta."""
        s = c.s
        if s.direttore is None or self.m.tagli[s.numero] >= dr.TAGLI_MASSIMI:
            return None
        possibili = [x for x in s.rosa if x.id not in s.titolari and x.stipendio > MINIMO
                     and c.ruoli[x.ruolo] > self.regole.minimi[x.ruolo]
                     and stimato - self.stima(s, x) >= dr.SCARTO_TAGLIO
                     and c.monte + c.tenuto - x.stipendio / 2 + richiesta <= c.limite]
        return min(possibili, key=lambda x: self.stima(s, x), default=None)


def cifra(chiede, g, anni):
    """Lo stipendio da offrire per `anni` stagioni a chi ne chiede `chiede` per la sua durata naturale."""
    return max(MINIMO, math.ceil(chiede * fattore_durata(g, anni) * 100 - 1e-6) / 100)


def mercato_svincolati(squadre, liberi, valore_tetto, regole, rnd, contatori, bisogno_posizione, valuta=None, chiave=None):
    """Tutte le giornate del mercato, una dopo l'altra (carriera() senza utente). Restituisce chi resta svincolato."""
    m = Mercato(rnd.random())
    while not m.finito:
        liberi = Sessione(m, squadre, valore_tetto, regole, bisogno_posizione, valuta, chiave,
                          contatori=contatori).giornata(liberi)
    return liberi


NON_SI_RIPRENDE = "L'hai lasciato andare: potrai riprenderlo dalla prossima estate"


def taglia(g, s):
    """Il giocatore diventa svincolato; metà dello stipendio resta nel monte del club per la stagione. Il club non può
    riprenderlo tra gli svincolati fino all'estate dopo (LEG167): altrimenti basterebbe tagliare chi costa molto e
    rifirmarlo al minimo."""
    s.tagliati.add(g.id)
    s.rosa.remove(g)
    s.morto += g.stipendio / 2
    g.squadra, g.stipendio, g.anni, g.esordiente, g.opzione, g.ex_squadra = None, 0.0, 0, False, False, None


def rinuncia(g, s):
    """LEG176: il giovane appena scelto al draft non firma. Diventa svincolato e nel monte non resta niente, ma come chi è
    tagliato non si riprende fino all'estate dopo: altrimenti chi costa molto si rifirmerebbe a meno."""
    s.tagliati.add(g.id)
    s.rosa.remove(g)
    g.squadra, g.stipendio, g.anni, g.esordiente, g.opzione, g.ex_squadra = None, 0.0, 0, False, False, None


# ------------------------------------------------------------------ svincolati durante la stagione (LEG169-LEG170)
CHIUSURA = 0.25               # quando manca meno di questa parte del campionato gli svincolati non firmano più
FUORI_A_LUNGO = 5.0           # giornate che mancano al rientro di un titolare perché il club cerchi un sostituto
SOSTITUTI_VISTI = 40          # gli svincolati migliori tra cui sceglie
SCARTO_SOSTITUTO = 1.0        # di quanto deve valere più della riserva che giocherebbe al suo posto


def aperto(giocate, totale):
    """LEG169: dopo `giocate` giornate su `totale` gli svincolati si possono ancora firmare (e i giocatori tagliare)."""
    return giocate < totale and totale - giocate >= CHIUSURA * totale


def sostituti(squadre, liberi, valore_tetto, salute, rnd, valuta, chiave, esclusi=()):
    """LEG170: i club del computer con un titolare fuori a lungo cercano una volta sola un sostituto tra gli svincolati
    migliori: chi vale più della riserva per quel posto firma per una stagione allo stipendio di mercato, se entra nel
    tetto (al minimo sempre). Il direttore ci pensa con probabilità pari alla competenza. valuta(s, g): valore secondo
    il club. Toglie da liberi chi firma e restituisce [(club, chi firma, l'infortunato)]."""
    fatti, migliori = [], None

    def fuori(g):
        stato = salute.get(g.id)
        return 0.0 if stato is None or stato.fuori <= 0 else sum(stato.stima) / 2 if stato.stima else stato.fuori

    for s in squadre:
        if s.numero in esclusi:
            continue
        lesi = [g for g in s.rosa if g.id not in s.sostituiti and fuori(g) >= FUORI_A_LUNGO]
        if not lesi:
            continue
        s.forza()   # i titolari con tutti sani
        for x in [g for g in lesi if g.id in s.titolari]:
            s.sostituiti.add(x.id)
            competenza = s.direttore.competenza if s.direttore else 50.0
            if rnd.random() >= competenza / 100 or len(s.rosa) >= ROSA_MASSIMA_IA:
                continue
            if migliori is None:
                migliori = sorted(liberi, key=chiave)[:SOSTITUTI_VISTI]
            posto, spazio = x.posizione, valore_tetto - monte(s)
            nel_posto = lambda g: valuta(s, g) + g.scarti[posto]
            riserva = max((nel_posto(g) for g in s.rosa if g.id not in s.titolari and posto in g.scarti
                           and fuori(g) <= 0), default=-math.inf)
            buoni = [g for g in migliori if posto in g.scarti and g.id not in s.tagliati and fuori(g) <= 0
                     and not (g.ex_squadra == s.numero and sp.rifiuta(g))
                     and (stipendio_di_mercato(g) <= max(spazio, MINIMO) + 1e-9)
                     and nel_posto(g) >= riserva + SCARTO_SOSTITUTO]
            if not buoni:
                continue
            g = max(buoni, key=nel_posto)
            migliori.remove(g)
            liberi.remove(g)
            firma(g, s, stipendio_di_mercato(g), 1)
            fatti.append((s, g, x))
    return fatti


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
