"""Scambi tra club (regole LEG78-LEG82) per simula_draft.py e gioco.py.

- Finestra in estate, dopo il draft e prima del mercato degli svincolati. Solo giocatori sotto contratto, da 1 a
  MASSIMO_PER_PARTE per parte; il contratto passa com'è. Non si scambia chi ha firmato nella stessa estate
  (g.bloccato, rimesso a False all'inizio dell'estate da mercato.tetto) né chi è appena arrivato con uno scambio.
- Dopo lo scambio ogni club sta nel tetto ingaggi, oppure il suo monte non sale. Rosa massima.
- Il club del computer valuta lo scambio come cambiamento della propria squadra con le sue stime e il suo
  orizzonte (Squadra.stima): undici previsto, un poco la panchina e lo spazio liberato nel tetto. Accetta se ci
  guadagna almeno SOGLIA (più RIALZO per ogni rifiuto già dato a quel club nella finestra) e se, sempre secondo
  le sue stime, l'altro club non ci guadagna di più. Le stime restano le stesse per tutta la finestra: la stessa
  proposta riceve la stessa risposta. Al massimo PROPOSTE_MASSIME proposte per club in ogni finestra.
- avido(): l'utente automatico del simulatore che prova gli scambi migliori secondo i valori veri (LEG81).
- Scambi completi (LEG91-LEG95): scambi tra club del computer (tra_computer), proposte del computer all'utente
  (proposte_all_utente), controproposte dopo un rifiuto, finestra di metà stagione (Finestra con massimo 2 proposte),
  scelte dei prossimi draft annuali come elementi di scambio (Scelta).
- Progetti (LEG159): in ogni finestra i club del computer più forti puntano al titolo e guardano poco avanti, i più
  deboli ricostruiscono e guardano lontano; ogni club può concludere più scambi (LEG160).
- Scelte dei prossimi ANNI_SCELTE draft (LEG161), valutate a parte dalla rosa con quello che rendono davvero in media
  (LEG162).
- Crediti della cassa (LEG111-LEG114): un elemento Crediti per parte, da una parte sola, fino a quanto il club ha
  disponibile (cassa.disponibile); il club del computer li misura in punti di undici con valore_credito, più alto
  se la sua cassa è bassa. Offerte in crediti nelle proposte del computer, nelle controproposte e per l'avido.
- Finestra dell'andata (LEG168): dall'inizio del campionato alla fine del girone d'andata si scambia chi non ha firmato
  in estate; dopo ogni giornata qualche club del computer prova uno scambio, con un altro club o con l'utente
  (giornata_in_stagione). A metà stagione si apre la finestra di sempre (LEG93), poi basta fino all'estate.
- Durante il draft annuale (LEG171) scambia solo l'utente: le scelte di quel draft hanno il loro numero vero.
- Inserimento dei nuovi (LEG103): ogni nuovo arrivo che entra nell'undici costa al club il tempo per costruire intesa
  e familiarità, più caro quanto più il club è affiatato (prepara_inserimento prima di ogni finestra).
"""
import itertools
import math
from collections import Counter

import cassa as cassa_
import conoscenza as cn
import mercato
import spogliatoio as sp

MASSIMO_PER_PARTE = 3
MASSIMO_SCELTE = 3         # scelte del draft per parte (LEG94, LEG161)
PROPOSTE_MASSIME = 3
SCAMBI_PER_CLUB = 3        # LEG160: scambi che un club del computer può concludere con gli altri in una finestra
PROPOSTE_META = 2          # nella finestra di metà stagione (LEG93)
MARGINE_CONTRO = 0.5       # la controproposta deve rendere al club anche questo in più (taratura LEG95)
RICEVUTE_MASSIME = 3       # proposte del computer all'utente aperte in una finestra (LEG92)
# Finestra dell'andata (LEG168)
P_COMPUTER = (0.02, 0.12)  # dopo ogni giornata: probabilità che un club del computer provi uno scambio; la seconda se
                           # ha un titolare fuori a lungo o un giocatore che chiede la cessione
ASSENZA_LUNGA = 0.2        # parte del resto della stagione che il titolare salterà
ALTRI_ANDATA = 8           # club, presi a caso, con cui prova
SCAMBI_ANDATA = 1          # scambi con altri club del computer che un club può concludere in tutta l'andata
PROPOSTE_ANDATA = 3.0      # volte, in media, in cui durante l'andata i club cercano uno scambio con l'utente
DURATA_RICEVUTA = 3        # giornate in cui una proposta ricevuta resta aperta
SOGLIA = 0.2               # punti di undici previsto che il club del computer vuole guadagnare
RIALZO = 0.2               # in più per ogni rifiuto già dato a quel club nella finestra
QUOTA_SENZA_GIOCATORI = 0.1  # LEG162: parte della soglia chiesta se si scambiano solo scelte e crediti
PESO_PANCHINA = 0.1        # peso della panchina rispetto all'undici
PANCHINA = 7               # riserve che contano
RIMPIAZZO = 10.0           # una riserva vale per quanto supera la forza media della lega meno questi punti
PESO_SPAZIO = 0.03         # punti per credito liberato nel tetto (negativo se il monte sale)
MODULI = {}                # moduli del simulatore: li imposta simula_draft.py all'import
INSERIMENTO = 0.06         # LEG103: punti per titolare arrivato per punto di affiatamento del club sopra il riferimento
AFFIATAMENTO_RIF = 55.0    # intesa media che un nuovo titolare ha in media nella prima stagione
VALORE_CREDITO = 0.3       # LEG112: punti di undici previsto per credito, con la cassa a metà del massimo
PREMIO_CAPITANO = 1.0      # LEG163: un club valuta il suo capitano tanti punti in più quando gli chiedono di cederlo
PASSO_CREDITI = 0.5        # le offerte del computer in crediti si arrotondano a questo passo
PASSO_SCELTE = 0.1         # e a questo se si scambiano solo scelte e crediti
REPARTI = {"Portiere": "in porta", "Difensore": "in difesa", "Centrocampista": "a centrocampo",
           "Attaccante": "in attacco"}


# ---------------------------------------------------------------- scelte del draft (LEG94)

GIRI = 2                   # giri del draft annuale (LEG09)
ANNI_SCELTE = 3            # LEG161: quanti draft avanti si possono scambiare le scelte
# LEG162: punti di undici per stagione che il giocatore preso con la scelta k porta in media nelle prime cinque stagioni,
# in una lega di n squadre: a * n * e^(-b * (k - 1) / n). Misurati su 22 carriere del simulatore con 12, 24 e 30 squadre
# (dicembre 2026): con 24 la prima 0,45, la terza 0,25, la sesta 0,10, la decima 0,03, dalla ventesima in poi quasi niente
SCELTA_PUNTI = (0.019, 7.4)
SCONTO_ANNO = 0.85         # per ogni draft in più da aspettare
# Quanto conta il posto di oggi nel prevedere il numero della scelta (il resto è la media del giro): si sa di più a metà
# stagione, e per ogni draft in più la metà
SICUREZZA_ESTATE, SICUREZZA_META = 0.4, 0.7


class Scelta:
    """La scelta del club `origine` nel giro `giro` del draft annuale di fine stagione `anno` (LEG94, LEG161). Non entra
    nella rosa: nelle valutazioni conta a parte, con valore_scelta. numero_previsto è il numero di scelta se la
    classifica fosse quella di adesso (lo imposta prevedi)."""
    ruolo = "Scelta"
    scarti = {}
    anni, bloccato, stipendio, assenza, margine = 1, False, 0.0, 0.0, 0.0
    numero_previsto, sicurezza, squadre, tra = None, 0.0, 24, 0   # tra: draft da aspettare prima di quello
    certo = False   # LEG171: durante il draft numero_previsto è il numero vero

    def __init__(self, origine, giro, anno):
        self.origine, self.giro = origine, giro
        self.fissa_anno(anno)

    def fissa_anno(self, anno):
        self.anno = anno
        self.id = f"S{self.origine}-{self.giro}-{anno}"


class Crediti:
    """Crediti della cassa come elemento di uno scambio (LEG111). Nelle valutazioni non entra nella rosa: conta con
    valore_credito del club che li dà o li riceve."""
    ruolo = "Crediti"
    scarti = {}
    anni, bloccato, stipendio, assenza, margine = 1, False, 0.0, 0.0, 0.0

    def __init__(self, importo):
        self.importo = round(float(importo), 2)
        self.id = f"CR{self.importo:g}"
        self.nome = f"{self.importo:g} crediti".replace(".", ",")


def crediti(cede):
    return sum(x.importo for x in cede if isinstance(x, Crediti))


def con_crediti(cede, importo):
    """cede con i crediti portati a `importo` (0: senza crediti)."""
    resto = [x for x in cede if not isinstance(x, Crediti)]
    return resto + [Crediti(importo)] if importo > 1e-9 else resto


def arrotonda_su(x, passo=PASSO_CREDITI):
    return math.ceil(x / passo - 1e-9) * passo


def valore_credito(s):
    """LEG112: punti di undici previsto per credito secondo il club s: 1,5 volte VALORE_CREDITO con la cassa vuota,
    VALORE_CREDITO a metà del massimo, metà con la cassa piena. Senza cassa: zero. Con la cassa più grande per il
    tetto ingaggi (cassa_.SCALA) ogni credito vale altrettanto meno: i cartellini restano in proporzione alla cassa."""
    if not cassa_.ATTIVA:
        return 0.0
    libera = cassa_.disponibile(s) if s is not None else cassa_.MASSIMO / 2
    return VALORE_CREDITO * (1.5 - min(1.0, libera / cassa_.MASSIMO)) / cassa_.SCALA


def tetto_corrente(squadre, margine=None):
    """Il tetto come lo calcola mercato.tetto, senza toccare altro (prima stagione, prima di un'estate)."""
    import statistics
    margine = mercato.MARGINE_TETTO if margine is None else margine
    return math.inf if math.isinf(margine) else margine * statistics.fmean(mercato.monte(s) for s in squadre)


def nuove_scelte(numero, giri, anno):
    """Le scelte di un club nei prossimi ANNI_SCELTE draft, da quello di fine stagione `anno`."""
    return [Scelta(numero, k, a) for a in range(anno, anno + ANNI_SCELTE) for k in range(1, giri + 1)]


def prossimo_draft(squadre):
    return min((x.anno for s in squadre for x in s.scelte), default=None)


def rinnova_scelte(squadre, giri, fatto):
    """Dopo il draft di fine stagione `fatto`: le sue scelte non ci sono più, ogni club riceve quelle di un draft nuovo."""
    for s in squadre:
        s.scelte = [x for x in s.scelte if x.anno > fatto] + [Scelta(s.numero, k, fatto + ANNI_SCELTE)
                                                              for k in range(1, giri + 1)]


def nel_draft(squadre, origini, indice, anno):
    """LEG171: durante il draft di fine stagione `anno` (origini: club di origine di ogni scelta, in ordine) le scelte non
    ancora fatte hanno il loro numero vero e quelle già fatte non ci sono più."""
    n = len(squadre)
    numero = {(o, k // n + 1): k + 1 for k, o in enumerate(origini)}
    for s in squadre:
        s.scelte = [x for x in s.scelte if x.anno != anno or numero.get((x.origine, x.giro), 0) > indice]
        for x in s.scelte:
            if x.anno == anno:
                x.numero_previsto, x.sicurezza, x.certo = numero[x.origine, x.giro], 1.0, True


def proprietari(squadre, anno):
    """{(club di origine, giro): club che possiede la scelta} per il draft di fine stagione `anno`."""
    return {(x.origine, x.giro): s for s in squadre for x in s.scelte if x.anno == anno}


TITOLO, EQUILIBRIO, RICOSTRUISCE = "titolo", "equilibrio", "ricostruisce"
QUOTA_PROGETTI = 0.25      # LEG159: parte dei club che punta al titolo, e altrettanti che ricostruiscono
# Le stagioni che contano negli scambi: chi punta al titolo guarda al massimo le prossime due, chi ricostruisce salta la
# prossima e guarda le quattro dopo
STAGIONI_TITOLO, STAGIONI_RICOSTRUISCE = 2, (1, 5)
PESO_SCELTE = {TITOLO: 0.6, RICOSTRUISCE: 1.4}  # quanto contano le scelte future rispetto agli altri club
SCELTA_MINIMA = 0.02       # chi ricostruisce non chiede scelte che valgono meno
VETERANO = 30              # chi ricostruisce mette sul mercato anche i titolari da questa età


def prevedi(squadre, classifica=None, senza=()):
    """Numero di scelta atteso di ogni scelta: in estate dalla forza delle rose (la più debole sceglie prima), a
    metà stagione dalla classifica parziale (squadre dalla prima all'ultima). Dallo stesso ordine i progetti dei club
    (LEG159); senza: club che decidono da soli (l'utente)."""
    n = len(squadre)
    ordine = sorted(squadre, key=lambda s: s.forza()) if classifica is None else list(classifica)[::-1]
    posizione = {s.numero: i + 1 for i, s in enumerate(ordine)}
    prossimo = prossimo_draft(squadre)
    quanti = max(1, round(QUOTA_PROGETTI * n))
    for s in squadre:
        posto = posizione[s.numero]
        s.progetto = (None if s.numero in senza else RICOSTRUISCE if posto <= quanti
                      else TITOLO if posto > n - quanti else EQUILIBRIO)
        for x in s.scelte:
            x.numero_previsto, x.squadre, x.tra = (x.giro - 1) * n + posizione[x.origine], n, x.anno - prossimo
            x.bloccato = x.certo = False
            x.sicurezza = (SICUREZZA_ESTATE if classifica is None else SICUREZZA_META) * 0.5 ** x.tra


def stagioni_direttore(s):
    """Stagioni su cui il club misura il valore: l'orizzonte del direttore (LEG45)."""
    d = getattr(s, "direttore", None)
    return d.stagioni_orizzonte if d is not None else 1 + round(4 * s.peso_futuro)


def stagioni_di(s):
    """L'orizzonte del club negli scambi: quello del direttore, corretto dal progetto (LEG159)."""
    n, progetto = stagioni_direttore(s), getattr(s, "progetto", None)
    return min(n, STAGIONI_TITOLO) if progetto == TITOLO else STAGIONI_RICOSTRUISCE[1] if progetto == RICOSTRUISCE else n


def cambio_progetto(s, g):
    """LEG159: quanto cambia la stima di un giocatore, rispetto all'orizzonte del direttore, con il progetto del club."""
    progetto = getattr(s, "progetto", None)
    if progetto not in PESO_SCELTE:
        return 0.0
    import simula_draft as sd
    if progetto == TITOLO:
        valore = sd.proiezione(g, stagioni_di(s))
    else:
        salta, fino = STAGIONI_RICOSTRUISCE
        valore = (sd.proiezione(g, fino) * fino - sd.proiezione(g, salta) * salta) / (fino - salta)
    return valore - sd.proiezione(g, stagioni_direttore(s))


def punti_scelta(k, n):
    """LEG162: punti di undici per stagione attesi dalla scelta numero k in una lega di n squadre."""
    a, b = SCELTA_PUNTI
    return a * n * math.exp(-b * (k - 1) / n)


def valore_scelta(s, x):
    """LEG162: quanto vale la scelta x per il club s, in punti di undici: tra quello che rende il numero previsto e la
    media del suo giro, meno se il draft è lontano, secondo il progetto del club."""
    n = x.squadre
    primo = (x.giro - 1) * n + 1
    media = sum(punti_scelta(k, n) for k in range(primo, primo + n)) / n
    previsto = punti_scelta(x.numero_previsto, n) if x.numero_previsto is not None else media
    return ((x.sicurezza * previsto + (1 - x.sicurezza) * media) * SCONTO_ANNO ** x.tra
            * PESO_SCELTE.get(getattr(s, "progetto", None), 1.0))


def scelte_nette(riceve, cede, valori):
    """Punti delle scelte che arrivano meno quelle che partono."""
    return (sum(valori[x.id] for x in riceve if isinstance(x, Scelta))
            - sum(valori[x.id] for x in cede if isinstance(x, Scelta)))


def valore_di(s, x, rnd):
    """Valore per il club s di un giocatore (di una scelta: valore_scelta). A metà stagione un infortunato vale meno per
    la parte di stagione che salterà (assenza: frazione stimata con la diagnosi del suo club, LEG93), su tutto l'orizzonte."""
    if isinstance(x, Scelta):
        return valore_scelta(s, x)
    v = s.stima(x, rnd) + cambio_progetto(s, x)
    if x.squadra == s.numero and sp.chiede(x):   # LEG137: chi ha chiesto la cessione vale meno per il suo club
        v -= sp.SCONTO_CESSIONE
    if x.id == getattr(s, "capitano", None) and x.squadra == s.numero:   # LEG163
        v += PREMIO_CAPITANO
    if x.assenza:
        v -= x.assenza * max(0.0, v - (mercato.RIFERIMENTO["valore"] - RIMPIAZZO)) / stagioni_di(s)
    return v


def segna_assenze(squadre, salute, giornate_rimaste):
    """Finestre a campionato in corso: frazione del resto della stagione che ogni infortunato salterà, secondo la stima
    del club in cui è (la diagnosi, LEG54, LEG85). Chi è sano torna a zero."""
    azzera_assenze(squadre)
    for s in squadre:
        for g in s.rosa:
            stato = salute.get(g.id) if salute else None
            if stato is not None and stato.fuori > 0:
                stima = sum(stato.stima) / 2 if stato.stima else stato.fuori
                g.assenza = min(1.0, stima / max(1, giornate_rimaste))


def azzera_assenze(squadre):
    for s in squadre:
        for g in s.rosa:
            g.assenza = 0.0


def valutata(s):
    """Rosa del club più le sue scelte: quello che il club ha da valutare (bilancio guarda solo i giocatori)."""
    return list(s.rosa) + list(s.scelte)


def scelte_libere(s):
    """Le scelte che il club può cedere in questa finestra."""
    return [x for x in s.scelte if not x.bloccato]


def giocatori(cede):
    return [x for x in cede if not isinstance(x, (Scelta, Crediti))]


def soglia_di(cede, riceve, rifiuti=0, margine=0.0):
    """Quanto vuole guadagnare il club del computer. Senza giocatori in mezzo (solo scelte e crediti) si accontenta di
    molto meno: non ci sono stime da sbagliare (LEG162)."""
    return (SOGLIA + RIALZO * rifiuti + margine) * (1.0 if giocatori(cede) or giocatori(riceve) else QUOTA_SENZA_GIOCATORI)


def scelte_in(cede):
    return [x for x in cede if isinstance(x, Scelta)]


_CONTEGGI = {}


def _posti_moduli():
    """Per ogni modulo: posti per posizione e numero di posti (si ricalcola se MODULI cambia)."""
    chiave = id(MODULI)
    if chiave not in _CONTEGGI:
        _CONTEGGI.clear()
        _CONTEGGI[chiave] = [(Counter(posti), len(posti)) for posti in MODULI.values()]
    return _CONTEGGI[chiave]


def undici(rosa, valori):
    """Media del miglior undici tra i moduli con i valori dati (id -> valore), come Squadra.forza: abbinamento
    goloso giocatore-posizione, con le coppie ordinate una volta sola per tutti i moduli."""
    coppie = sorted([(valori[g.id] + s, i, p) for i, g in enumerate(rosa) for p, s in g.scarti.items()], reverse=True)
    migliore, titolari = 0.0, ()
    for conta, n in _posti_moduli():
        resto = dict(conta)
        usati, totale = set(), 0.0
        for v, i, p in coppie:
            if resto.get(p) and i not in usati:
                usati.add(i)
                resto[p] -= 1
                totale += v
                if len(usati) == n:
                    break
        media = totale / n
        if media > migliore:
            migliore, titolari = media, tuple(usati)
    return migliore, {rosa[i].id for i in titolari}


def bilancio(rosa, valori):
    """Undici, panchina e titolari di una rosa secondo i valori dati."""
    media, titolari = undici(rosa, valori)
    base = mercato.RIFERIMENTO["valore"] - RIMPIAZZO
    riserve = sorted((valori[g.id] for g in rosa if g.id not in titolari and not isinstance(g, Scelta)),
                     reverse=True)[:PANCHINA]
    panchina = sum(max(0.0, v - base) for v in riserve) / PANCHINA
    return media, panchina, titolari


def dopo(rosa, cede, riceve):
    via = {g.id for g in cede}
    return [g for g in rosa if g.id not in via] + [g for g in riceve if not isinstance(g, Crediti)]


def affiatamento(s, stato):
    """Intesa media tra le coppie dei titolari del club (LEG68)."""
    s.forza()
    ids = sorted(s.titolari)
    valori = [stato.coppia(a, b) for i, a in enumerate(ids) for b in ids[i + 1:]]
    return sum(valori) / len(valori) if valori else 0.0


def prepara_inserimento(squadre, stato, frazione=1.0):
    """LEG103: prima di una finestra, il costo dell'inserimento per ogni nuovo titolare del club, in punti di
    giocatore: perdita prevista in partita per intesa e familiarità che ripartono, per la parte di stagione in cui
    conta (frazione), divisa per le stagioni dell'orizzonte del direttore. stato None: nessun costo."""
    for s in squadre:
        if stato is None or not INSERIMENTO:
            s.inserimento = 0.0
            continue
        m = affiatamento(s, stato)
        s.inserimento = INSERIMENTO * max(0.0, m - AFFIATAMENTO_RIF) * frazione / stagioni_direttore(s)


def costo_inserimento(club, riceve, titolari):
    """Costo per l'undici dei nuovi arrivi che vi entrano (LEG103)."""
    c = getattr(club, "inserimento", 0.0) if club is not None else 0.0
    if not c or not titolari:
        return 0.0
    return c * sum(1 for g in riceve if not isinstance(g, Scelta) and g.id in titolari) / len(titolari)


def guadagno(rosa, cede, riceve, valori, tetto, club=None):
    """Quanto migliora la squadra secondo i valori dati: undici, panchina e spazio nel tetto; con club anche il
    costo dell'inserimento dei nuovi titolari (LEG103)."""
    u0, p0, t0 = bilancio(rosa, valori)
    nuova = dopo(rosa, cede, riceve)
    u1, p1, t1 = bilancio(nuova, valori)
    spazio = sum(g.stipendio for g in cede) - sum(g.stipendio for g in riceve)
    peso_spazio = PESO_SPAZIO if math.isfinite(tetto) else 0.0
    soldi = (crediti(riceve) - crediti(cede)) * valore_credito(club) if (cede or riceve) else 0.0
    return (u1 - u0 + PESO_PANCHINA * (p1 - p0) + peso_spazio * spazio - costo_inserimento(club, riceve, t1) + soldi
            + scelte_nette(riceve, cede, valori), (rosa, t0, nuova, t1))


def ostacoli(a, b, cede_a, cede_b, tetto, rosa_massima_a, rosa_massima_b, nome=None):
    """Perché lo scambio non si può fare (lista vuota se si può): LEG78-LEG79. nome(s): come chiamare un club."""
    nome = nome or (lambda s: f"il club {s.numero}")
    problemi = []
    for cede in (cede_a, cede_b):
        n = len(giocatori(cede))
        if not cede or n > MASSIMO_PER_PARTE or len(scelte_in(cede)) > MASSIMO_SCELTE \
                or sum(isinstance(x, Crediti) for x in cede) > 1:
            problemi.append(f"almeno un elemento per parte, fino a {MASSIMO_PER_PARTE} giocatori e {MASSIMO_SCELTE} scelte")
            break
    if crediti(cede_a) and crediti(cede_b):
        problemi.append("i crediti si danno da una parte sola")
    for s, cede in ((a, cede_a), (b, cede_b)):
        c = crediti(cede)
        if c and not cassa_.ATTIVA:
            problemi.append("in questa lega non ci sono crediti")
        elif c < 0 or c > cassa_.disponibile(s) + 1e-9:
            problemi.append(f"{nome(s)} non ha {c:g} crediti disponibili".replace(".", ","))
        for g in cede:
            if isinstance(g, Crediti):
                continue
            if isinstance(g, Scelta):
                if g not in s.scelte:
                    problemi.append(f"la scelta non è di {nome(s)}")
                elif g.bloccato:
                    problemi.append("una scelta appena scambiata si può cedere dalla prossima finestra")
                continue
            if g.squadra != s.numero or g not in s.rosa:
                problemi.append(f"{g.nome} non è nella rosa giusta")
            elif g.anni <= 0:
                problemi.append(f"{g.nome} non è sotto contratto")
            elif g.bloccato:
                problemi.append(f"{g.nome} ha firmato o cambiato club da poco: per ora non si può scambiare")
    if len({g.id for g in cede_a} | {g.id for g in cede_b}) != len(cede_a) + len(cede_b):
        problemi.append("giocatori ripetuti")
    for s, cede, riceve, massima in ((a, cede_a, cede_b, rosa_massima_a), (b, cede_b, cede_a, rosa_massima_b)):
        prima = mercato.monte(s)
        nuovo = prima - sum(g.stipendio for g in cede) + sum(g.stipendio for g in riceve)
        if nuovo > tetto + 1e-9 and nuovo > prima + 1e-9:
            problemi.append(f"{nome(s)} sfora il tetto ingaggi")
        if len(s.rosa) - len(giocatori(cede)) + len(giocatori(riceve)) > massima:
            problemi.append(f"{nome(s)} supera la rosa massima di {massima}")
    return problemi


AL_ESEGUI = None   # funzione(a, b, cede_a, cede_b) chiamata dopo ogni scambio (gioco.py, LEG128)


def esegui(a, b, cede_a, cede_b):
    """Il contratto passa com'è; chi arriva con uno scambio non si scambia fino alla finestra dopo."""
    for da, verso, cede in ((a, b, cede_a), (b, a, cede_b)):
        c = crediti(cede)
        if c:   # LEG111: i crediti passano da una cassa all'altra
            altri = ", ".join(g.nome for g in giocatori(cede_b if cede is cede_a else cede_a)) or "scelte"
            cassa_.muovi(da, -c, f"Cartellini: {altri}")
            cassa_.muovi(verso, c, f"Cartellini: {altri}")
        for g in cede:
            if isinstance(g, Crediti):
                continue
            if isinstance(g, Scelta):   # LEG94: la scelta cambia proprietario
                da.scelte.remove(g)
                verso.scelte.append(g)
                g.bloccato = True   # LEG161: come i giocatori, fino alla prossima finestra (prevedi)
                continue
            getattr(da, "piani", {}).pop(g.id, None)   # il piano di allenamento resta al club (LEG93)
            da.rosa.remove(g)
            verso.rosa.append(g)
            g.squadra = verso.numero
            g.bloccato = True
    a.forza()
    b.forza()
    if AL_ESEGUI is not None:   # LEG128: il gioco registra i movimenti della lega
        AL_ESEGUI(a, b, cede_a, cede_b)


def _calo_reparto(rosa, t0, nuova, t1, valori):
    """Il reparto dell'undici che perde di più (nome, punti persi)."""
    prima = Counter()
    dopo_ = Counter()
    for g in rosa:
        if g.id in t0:
            prima[g.ruolo] += valori[g.id]
    for g in nuova:
        if g.id in t1:
            dopo_[g.ruolo] += valori[g.id]
    cali = {r: prima[r] - dopo_[r] for r in REPARTI}
    peggiore = max(cali, key=cali.get)
    return peggiore, cali[peggiore]


class Finestra:
    """Stato di una finestra di scambi: proposte e rifiuti per club, esiti."""

    def __init__(self, massimo=PROPOSTE_MASSIME, meta=False, andata=False):
        self.andata = andata   # LEG168: aperta durante il girone d'andata
        self.giornata = 0      # giornate passate da quando è aperta
        self.conclusi = Counter()   # club del computer -> scambi fatti con altri club del computer nell'andata
        self.chiesti = set()   # id dei giocatori già chiesti all'utente nell'andata: non li si chiede due volte
        self.proposte = Counter()
        self.rifiuti = Counter()
        self.esiti = []
        self.massimo, self.meta = massimo, meta
        self.ricevute = []     # proposte del computer all'utente: {club, cede_u, cede_s} (LEG92)
        self.contro = {}       # club -> (cede_u, cede_s): controproposta aperta (LEG92)
        self.computer = []     # scambi tra club del computer conclusi (LEG91)

    def __setstate__(self, stato):   # finestre salvate prima della LEG91
        stato.setdefault("massimo", PROPOSTE_MASSIME)
        stato.setdefault("meta", False)
        stato.setdefault("ricevute", [])
        stato.setdefault("contro", {})
        stato.setdefault("computer", [])
        stato.setdefault("andata", False)   # finestre salvate prima della LEG168
        stato.setdefault("giornata", 0)
        stato.setdefault("conclusi", Counter())
        stato.setdefault("chiesti", set())
        self.__dict__.update(stato)

    def rimaste(self, numero):
        return self.massimo - self.proposte[numero]


def valuta(s, altro, cede, riceve, tetto, rnd, rifiuti=0):
    """Risposta del club del computer s allo scambio in cui cede `cede` e riceve `riceve` da `altro`.
    Restituisce (accetta, motivo, guadagno_proprio, guadagno_altro) secondo le stime di s (LEG80)."""
    coinvolti = valutata(s) + valutata(altro)
    valori = {g.id: valore_di(s, g, rnd) for g in coinvolti}
    mio, (rosa, t0, nuova, t1) = guadagno(valutata(s), cede, riceve, valori, tetto, s)
    suo, _ = guadagno(valutata(altro), riceve, cede, valori, tetto, altro)
    if mio < soglia_di(cede, riceve, rifiuti):
        reparto, calo = _calo_reparto(rosa, t0, nuova, t1, valori)
        if calo > 0.5:
            return False, f"Ci indebolisce {REPARTI[reparto]}.", mio, suo
        return False, "Non ci migliora abbastanza.", mio, suo
    if suo > mio:
        return False, "Vi rafforza più di quanto rafforza noi.", mio, suo
    return True, "Affare fatto.", mio, suo


def proponi(u, s, cede_u, cede_s, tetto, rnd, finestra, rosa_massima_u, rosa_massima_s, nome=None):
    """Proposta dell'utente u al club del computer s. Solleva ValueError se non si può fare; altrimenti conta la
    proposta, la esegue se accettata e restituisce (accettata, motivo, controproposta o None) (LEG92)."""
    if finestra.rimaste(s.numero) <= 0:
        raise ValueError("Proposte finite con questo club: se ne riparla alla prossima finestra")
    problemi = ostacoli(u, s, cede_u, cede_s, tetto, rosa_massima_u, rosa_massima_s, nome)
    if problemi:
        raise ValueError("; ".join(problemi))
    finestra.proposte[s.numero] += 1
    accetta, motivo, mio, suo = valuta(s, u, cede_s, cede_u, tetto, rnd, finestra.rifiuti[s.numero])
    contro = None
    finestra.contro.pop(s.numero, None)
    if accetta:
        esegui(u, s, cede_u, cede_s)
    else:
        # la controproposta chiede già il margine più alto di dopo il rifiuto (LEG80-LEG81)
        contro = controproposta(s, u, cede_u, cede_s, tetto, rnd, finestra.rifiuti[s.numero] + 1, rosa_massima_u,
                                rosa_massima_s)
        finestra.rifiuti[s.numero] += 1
        if contro is not None:
            finestra.contro[s.numero] = contro
    finestra.esiti.append({"club": s.numero, "cede": [g.id for g in cede_u], "riceve": [g.id for g in cede_s],
                           "accettato": accetta, "motivo": motivo, "guadagno_club": mio, "guadagno_utente": suo})
    return accetta, motivo, contro


def controproposta(s, u, cede_u, cede_s, tetto, rnd, rifiuti, rosa_massima_u, rosa_massima_s):
    """LEG92: dopo un rifiuto il club chiede in più un giocatore o una scelta dell'utente, oppure toglie uno dei suoi;
    tra le varianti che accetterebbe sceglie quella che gli rende meno, la più vicina alla proposta.
    Restituisce (cede_u, cede_s) o None."""
    varianti = []
    if len(giocatori(cede_u)) < MASSIMO_PER_PARTE:
        varianti += [(cede_u + [g], cede_s) for g in u.rosa if g not in cede_u and not g.bloccato and g.anni > 0]
    if len(scelte_in(cede_u)) < MASSIMO_SCELTE:
        varianti += [(cede_u + [x], cede_s) for x in scelte_libere(u) if x not in cede_u]
    if len(cede_s) > 1:
        varianti += [(cede_u, [y for y in cede_s if y is not x]) for x in cede_s]
    if cassa_.ATTIVA:   # LEG112: i crediti che mancano (in più dall'utente, o in meno dal club)
        _, _, mio0, _ = valuta(s, u, cede_s, cede_u, tetto, rnd, rifiuti)
        manca = soglia_di(cede_s, cede_u, rifiuti, MARGINE_CONTRO) - mio0
        vc = valore_credito(s) or VALORE_CREDITO
        passo = PASSO_CREDITI if giocatori(cede_u) or giocatori(cede_s) else PASSO_SCELTE
        if manca > 0:
            if crediti(cede_s):
                varianti.append((cede_u, con_crediti(cede_s, max(0.0, crediti(cede_s) - arrotonda_su(manca / vc, passo)))))
            else:
                varianti.append((con_crediti(cede_u, crediti(cede_u) + arrotonda_su(manca / vc, passo)), cede_s))
    migliore = None
    for cu, cs in varianti:
        if ostacoli(u, s, cu, cs, tetto, rosa_massima_u, rosa_massima_s):
            continue
        accetta, _, mio, _ = valuta(s, u, cs, cu, tetto, rnd, rifiuti)
        if accetta and mio >= soglia_di(cs, cu, rifiuti, MARGINE_CONTRO) and (migliore is None or mio < migliore[0]):
            migliore = (mio, cu, cs)
    return (migliore[1], migliore[2]) if migliore else None


def accetta_controproposta(u, s, finestra, tetto, rosa_massima_u, rosa_massima_s, nome=None):
    """L'utente accetta la controproposta aperta del club s: non consuma un'altra proposta (LEG92)."""
    contro = finestra.contro.pop(s.numero, None)
    if contro is None:
        raise ValueError("Nessuna controproposta aperta con questo club")
    cede_u, cede_s = contro
    problemi = ostacoli(u, s, cede_u, cede_s, tetto, rosa_massima_u, rosa_massima_s, nome)
    if problemi:
        raise ValueError("La controproposta non è più valida: " + "; ".join(problemi))
    esegui(u, s, cede_u, cede_s)
    finestra.esiti.append({"club": s.numero, "cede": [g.id for g in cede_u], "riceve": [g.id for g in cede_s],
                           "accettato": True, "motivo": "Controproposta accettata.", "controproposta": True})
    return cede_u, cede_s


def accetta_ricevuta(u, s, finestra, indice, tetto, rosa_massima_u, rosa_massima_s, nome=None):
    """L'utente accetta la proposta numero `indice` ricevuta dal computer (LEG92)."""
    p = finestra.ricevute.pop(indice)
    problemi = ostacoli(u, s, p["cede_u"], p["cede_s"], tetto, rosa_massima_u, rosa_massima_s, nome)
    if problemi:
        raise ValueError("La proposta non è più valida: " + "; ".join(problemi))
    esegui(u, s, p["cede_u"], p["cede_s"])
    finestra.esiti.append({"club": s.numero, "cede": [g.id for g in p["cede_u"]], "riceve": [g.id for g in p["cede_s"]],
                           "accettato": True, "motivo": "Proposta del club accettata.", "ricevuta": True})
    return p


# ---------------------------------------------------------------- proposte del computer (LEG91-LEG92)

BERSAGLI = 12          # giocatori degli altri club che il proponente considera
BERSAGLI_RISERVE = 2   # per club: riserve dell'altro (secondo il proponente) tra i bersagli
BERSAGLI_TITOLARI = 1  # per club: titolari dell'altro tra i bersagli
SOGLIA_UTENTE = 0.0    # proposte all'utente: quanto ci guadagna secondo la stima pubblica (LEG92)
AGGIUNTE = 2           # offerte che il proponente prova a migliorare aggiungendo un elemento
CEDIBILI_IA = 6        # riserve del proponente tra cui sceglie che cosa offrire
MARGINE_BERSAGLIO = 1.0  # un bersaglio deve valere almeno tanto più del titolare peggiore del suo reparto


def _guadagno_rapido(rosa, base, cede, riceve, valori, tetto, club=None, memoria=None):
    """memoria: bilanci già fatti con la stessa rosa e gli stessi valori (un dizionario per ogni rosa e per chi la
    valuta): crediti e scelte non cambiano l'undici, quindi molte offerte hanno lo stesso."""
    chiave = frozenset(g.id for g in giocatori(cede)), frozenset(g.id for g in giocatori(riceve))
    esito = base if not chiave[0] and not chiave[1] else memoria.get(chiave) if memoria is not None else None
    if esito is None:
        esito = bilancio(dopo(rosa, cede, riceve), valori)
        if memoria is not None:
            memoria[chiave] = esito
    u1, p1, t1 = esito
    spazio = sum(g.stipendio for g in cede) - sum(g.stipendio for g in riceve)
    peso_spazio = PESO_SPAZIO if math.isfinite(tetto) else 0.0
    return (u1 - base[0] + PESO_PANCHINA * (p1 - base[1]) + peso_spazio * spazio
            - costo_inserimento(club, riceve, t1) + (crediti(riceve) - crediti(cede)) * valore_credito(club)
            + scelte_nette(riceve, cede, valori))


def proposta_del_computer(s, altri, tetto, rnd, rosa_massima_s, rosa_massima, esclusi=(), stima_altro=None,
                          soglia_altro=None):
    """Lo scambio migliore per il club s con uno degli altri club, secondo le stime di s: ci guadagna almeno
    SOGLIA, secondo lui anche l'altro club ci guadagna almeno SOGLIA (così potrebbe accettare) ma non più di lui
    (LEG49). Bersagli: i giocatori degli altri che migliorerebbero di più i suoi reparti.
    stima_altro(o, g): come s immagina che l'altro valuti g. Tra club del computer (LEG91) è la stima dell'altro,
    come in una trattativa; con l'utente (LEG92) la stima pubblica (stima_pubblica), perché s non conosce le
    stime dell'utente: così propone scambi che l'utente potrebbe accettare. soglia_altro: con l'utente, quanto
    deve guadagnare secondo stima_altro (None: tra club del computer, SOGLIA secondo s e secondo l'altro).
    rosa_massima(o): rosa massima del club o. Restituisce (altro, cede_s, cede_altro, mio, suo) o None."""
    rosa_s = valutata(s)
    valori = {g.id: valore_di(s, g, rnd) for g in rosa_s}
    base_s = bilancio(rosa_s, valori)
    titolari = base_s[2]
    peggiore = {}
    for g in s.rosa:
        if g.id in titolari:
            peggiore[g.ruolo] = min(peggiore.get(g.ruolo, math.inf), valori[g.id])
    # Bersagli: per ogni club i giocatori che entrerebbero nell'undici di s; dei titolari dell'altro (secondo s)
    # solo il migliore, perché l'altro li cede di rado; poi i migliori di tutta la lega
    bersagli, basi = [], {}
    for o in altri:
        for g in o.scelte:
            valori[g.id] = valore_scelta(s, g)
        for g in o.rosa:
            valori[g.id] = valore_di(s, g, rnd)
        basi[o.numero] = bilancio(valutata(o), valori)
        suoi_titolari = basi[o.numero][2]
        validi = sorted(((valori[g.id] - peggiore[g.ruolo], g) for g in o.rosa
                         if not (g.bloccato or g.anni <= 0 or g.id in esclusi or g.ruolo not in peggiore)
                         and valori[g.id] - peggiore[g.ruolo] >= MARGINE_BERSAGLIO), key=lambda x: -x[0])
        riserve_o = [x for x in validi if x[1].id not in suoi_titolari][:BERSAGLI_RISERVE]
        titolari_o = [x for x in validi if x[1].id in suoi_titolari][:BERSAGLI_TITOLARI]
        bersagli += [(d, g, o) for d, g in riserve_o + titolari_o]
    bersagli.sort(key=lambda x: -x[0])
    rose = {o.numero: valutata(o) for o in altri}
    mem_s, mem_o = {}, {o.numero: {} for o in altri}         # bilanci secondo le stime di s
    mem_s_o, mem_o_o = {o.numero: {} for o in altri}, {o.numero: {} for o in altri}   # e secondo quelle dell'altro
    ricostruisce = getattr(s, "progetto", None) == RICOSTRUISCE
    cedibili = [g for g in s.rosa if not g.bloccato and g.anni > 0]
    riserve = sorted((g for g in cedibili if g.id not in titolari), key=lambda g: -valori[g.id])[:CEDIBILI_IA]
    # LEG159: chi ricostruisce mette sul mercato anche i titolari non più giovani, dal più caro
    veterani = sorted((g for g in cedibili if ricostruisce and g.id in titolari and g.eta >= VETERANO),
                      key=lambda g: -g.valore if stima_altro is None else -cn.pubblico(g))[:2]
    migliore = None
    lettura = {}   # o -> (valori di o, bilancio di o, bilancio di s) secondo le stime di o
    for _, t, o in bersagli[:BERSAGLI]:
        if stima_altro is not None and o.numero not in lettura:
            valori_o = {g.id: stima_altro(o, g) for g in rose[o.numero] + rosa_s}
            lettura[o.numero] = valori_o, bilancio(rose[o.numero], valori_o), bilancio(rosa_s, valori_o)
        rosa_o, mem, mem_oo, mem_so = rose[o.numero], mem_o[o.numero], mem_o_o[o.numero], mem_s_o[o.numero]
        stesso = [g for g in cedibili if g.id in titolari and g.ruolo == t.ruolo]
        sostituito = [min(stesso, key=lambda g: valori[g.id])] if stesso else []
        # Come in una trattativa: prima un elemento solo; se a s conviene ma all'altro no, s aggiunge una riserva
        # o una scelta (LEG94) per convincerlo, partendo dalle offerte più vicine all'accordo
        aggiunte = riserve[:3] + scelte_libere(s)
        da_migliorare = []
        soglia_o = SOGLIA if soglia_altro is None else soglia_altro
        vc_o = valore_credito(o) or VALORE_CREDITO
        cassa_s = cassa_.disponibile(s) if cassa_.ATTIVA else 0.0
        solo_crediti = []
        if cassa_.ATTIVA:   # LEG111-LEG112: un'offerta in soli crediti, quanto basta all'altro club secondo s
            perdita = _guadagno_rapido(rosa_o, basi[o.numero], [t], [], valori, tetto, o, mem)
            if stima_altro is not None:
                valori_o, base_o, _ = lettura[o.numero]
                perdita = min(perdita, _guadagno_rapido(rosa_o, base_o, [t], [], valori_o, tetto, o, mem_oo))
            c = arrotonda_su((soglia_o - perdita) / vc_o)
            if 0 < c <= cassa_s:
                solo_crediti = [[Crediti(c)]]
        for giro in (0, 1):
            if giro == 0:
                offerte = [[c] for c in riserve + sostituito + [v for v in veterani if v not in sostituito]
                           + scelte_libere(s)] + solo_crediti
            else:
                vicine = sorted(da_migliorare, key=lambda z: -z[0])[:AGGIUNTE]
                offerte = [cede + [x] for _, cede in vicine for x in aggiunte if x is not cede[0]]
                if cassa_.ATTIVA:   # oppure aggiunge i crediti che mancano all'altro
                    for vicino, cede in vicine:
                        c = arrotonda_su((soglia_o - vicino) / vc_o) + crediti(cede)
                        if 0 < c <= cassa_s:
                            offerte.append(con_crediti(cede, c))
            for cede in offerte:
                mio = _guadagno_rapido(rosa_s, base_s, cede, [t], valori, tetto, s, mem_s)
                if mio < SOGLIA or (migliore is not None and mio <= migliore[3]):
                    continue
                suo = _guadagno_rapido(rosa_o, basi[o.numero], [t], cede, valori, tetto, o, mem)
                if suo > mio and not ricostruisce:
                    continue
                chiede, valori_o = [t], None
                suo_o, mio_o = suo, -math.inf   # secondo l'altro: quanto ci guadagna lui e quanto s
                if stima_altro is not None and (soglia_altro is not None or suo >= SOGLIA):
                    valori_o, base_o, base_s_o = lettura[o.numero]
                    suo_o = _guadagno_rapido(rosa_o, base_o, [t], cede, valori_o, tetto, o, mem_oo)
                    if soglia_altro is None and suo_o >= SOGLIA:
                        mio_o = _guadagno_rapido(rosa_s, base_s_o, cede, [t], valori_o, tetto, s, mem_so)
                        if mio_o > suo_o:
                            continue
                if ricostruisce and valori_o is not None:
                    # LEG159: se all'altro resta un vantaggio, chi ricostruisce chiede anche una sua scelta futura
                    for x in sorted(scelte_libere(o), key=lambda x: -valori[x.id]):
                        vale, costa = valori[x.id], valori_o[x.id]
                        if vale < SCELTA_MINIMA:
                            break
                        if (suo_o - costa >= soglia_o and (soglia_altro is not None or (
                                suo - vale >= SOGLIA and mio_o + costa <= suo_o - costa))):
                            chiede = [t, x]
                            mio, suo, suo_o = mio + vale, suo - vale, suo_o - costa
                            break
                if suo > mio:
                    continue
                vicino = min(suo, suo_o) if soglia_altro is None else suo_o
                if vicino < (SOGLIA if soglia_altro is None else soglia_altro):
                    da_migliorare.append((vicino, cede))
                    continue
                if ostacoli(s, o, cede, chiede, tetto, rosa_massima_s, rosa_massima(o)):
                    continue
                migliore = (o, cede, chiede, mio, suo)
    return migliore


def _prova(s, altri, tetto, rnd, rosa_massima, provati=()):
    """Il club del computer s propone il suo scambio migliore a uno degli altri club del computer. Restituisce (proposta
    trovata o None, scambio fatto o None)."""
    p = proposta_del_computer(s, altri, tetto, rnd, rosa_massima, lambda o: rosa_massima, provati,
                              lambda o, g: valore_di(o, g, rnd))
    if p is None:
        return None, None
    o, cede_s, cede_o, mio, _ = p
    accetta, _, mio_o, _ = valuta(o, s, cede_o, cede_s, tetto, rnd)
    if not accetta:
        return p, None
    veri = {g.id: g.valore for g in s.rosa + o.rosa}
    prima = undici(s.rosa, veri)[0], undici(o.rosa, veri)[0]
    esegui(s, o, cede_s, cede_o)
    return p, {"da": s.numero, "a": o.numero, "cede_da": list(cede_s), "cede_a": list(cede_o),
               "crediti": crediti(cede_s) + crediti(cede_o), "stima_da": mio, "stima_a": mio_o,
               "progetti": (getattr(s, "progetto", None), getattr(o, "progetto", None)),
               "vero_da": undici(s.rosa, veri)[0] - prima[0], "vero_a": undici(o.rosa, veri)[0] - prima[1]}


def tra_computer(squadre, tetto, rnd, massimo=PROPOSTE_MASSIME, esclusi=(), rosa_massima=mercato.ROSA_MASSIMA_IA):
    """LEG91: ogni club del computer, in ordine casuale, propone fino a `massimo` scambi agli altri club del computer;
    al massimo SCAMBI_PER_CLUB (e `massimo`) conclusi per club (LEG160). Restituisce l'elenco degli scambi fatti."""
    club = [s for s in squadre if s.numero not in esclusi]
    ordine = list(club)
    rnd.shuffle(ordine)
    conclusi, fatti = Counter(), []
    limite = min(massimo, SCAMBI_PER_CLUB)
    for s in ordine:
        provati = set()
        for _ in range(massimo):
            if conclusi[s.numero] >= limite:
                break
            altri = [o for o in club if o is not s and conclusi[o.numero] < limite]
            p, fatto = _prova(s, altri, tetto, rnd, rosa_massima, provati)
            if p is None:
                break
            provati.update(g.id for g in p[2])
            if fatto:
                conclusi.update((fatto["da"], fatto["a"]))
                fatti.append(fatto)
    return fatti


def stima_pubblica(o, x):
    """Valore di un giocatore secondo la stima pubblica (LEG40), con metà del margine di crescita, come per
    l'utente avido; le scelte secondo l'orizzonte di o."""
    if isinstance(x, Scelta):
        return valore_scelta(o, x)
    return cn.pubblico(x) + 0.5 * x.margine


def proposte_all_utente(u, squadre, tetto, rnd, finestra, rosa_massima_u, rosa_massima=mercato.ROSA_MASSIMA_IA,
                        quante=RICEVUTE_MASSIME):
    """LEG92: club del computer in ordine casuale propongono all'utente scambi buoni per loro che secondo loro
    l'utente potrebbe accettare, fino a `quante` proposte aperte (una per club)."""
    club = [s for s in squadre if s is not u]
    rnd.shuffle(club)
    chiesti = finestra.chiesti | {g.id for p in finestra.ricevute for g in p["cede_u"]}   # ogni proposta chiede un altro
    for s in club:
        if len(finestra.ricevute) >= quante:
            break
        if any(p["club"] == s.numero for p in finestra.ricevute):
            continue
        p = proposta_del_computer(s, [u], tetto, rnd, rosa_massima, lambda o: rosa_massima_u, chiesti,
                                  stima_pubblica, SOGLIA_UTENTE)
        if p is not None:
            _, cede_s, cede_u, mio, suo = p
            chiesti.update(g.id for g in cede_u)
            finestra.ricevute.append({"club": s.numero, "cede_u": cede_u, "cede_s": cede_s})


# ---------------------------------------------------------------- durante l'andata (LEG168)

def apri_andata(squadre, intesa, salute, giornate, prima_stagione=False, senza=()):
    """All'inizio del campionato: progetti dei club e numeri attesi delle scelte dalla forza delle rose, che valgono per
    tutta l'andata. Chi ha firmato in estate resta bloccato fino a metà stagione; nella prima stagione no, perché tutti
    hanno appena firmato. intesa: come in prepara_inserimento; giornate: quante ne restano. Non usa il caso."""
    if prima_stagione:
        for s in squadre:
            for g in s.rosa:
                g.bloccato = False
    prevedi(squadre, senza=senza)
    prepara_inserimento(squadre, intesa)
    segna_assenze(squadre, salute, giornate)
    return Finestra(PROPOSTE_MASSIME, andata=True)


def giornata_in_stagione(squadre, tetto, rnd, finestra, salute, restano, esclusi=(), rosa_massima=mercato.ROSA_MASSIMA_IA):
    """LEG168: dopo una giornata dell'andata. Le controproposte scadono, le proposte ricevute dall'utente restano per
    DURATA_RICEVUTA giornate, gli infortunati valgono secondo la diagnosi; ogni club del computer prova uno scambio con
    un altro con probabilità P_COMPUTER (di più se ne ha bisogno), al massimo SCAMBI_ANDATA conclusi per club. Restituisce gli scambi fatti."""
    finestra.giornata += 1
    finestra.contro.clear()
    finestra.ricevute = [p for p in finestra.ricevute if finestra.giornata - p.get("g", 0) < DURATA_RICEVUTA]
    segna_assenze(squadre, salute, restano)
    liberi = [s for s in squadre if s.numero not in esclusi and finestra.conclusi[s.numero] < SCAMBI_ANDATA]
    fatti = []
    cerca = lambda s: any(sp.chiede(g) or (g.assenza >= ASSENZA_LUNGA and g.id in s.titolari) for g in s.rosa)
    for s in [s for s in liberi if rnd.random() < P_COMPUTER[cerca(s)]]:
        altri = [o for o in liberi if o is not s and finestra.conclusi[o.numero] < SCAMBI_ANDATA]
        if finestra.conclusi[s.numero] >= SCAMBI_ANDATA or not altri:
            continue
        _, fatto = _prova(s, rnd.sample(altri, min(ALTRI_ANDATA, len(altri))), tetto, rnd, rosa_massima)
        if fatto:
            finestra.conclusi.update((fatto["da"], fatto["a"]))
            fatti.append(fatto)
    return fatti


def proposta_in_stagione(u, squadre, tetto, rnd, finestra, rosa_massima_u):
    """LEG168: dopo una giornata, PROPOSTE_ANDATA volte in media in tutta l'andata, i club cercano uno scambio con l'utente:
    il primo che lo trova lo propone. Restituisce la proposta, o None."""
    if rnd.random() >= PROPOSTE_ANDATA / len(squadre):
        return None
    prima = len(finestra.ricevute)
    proposte_all_utente(u, squadre, tetto, rnd, finestra, rosa_massima_u, quante=prima + 1)
    if len(finestra.ricevute) == prima:
        return None
    p = finestra.ricevute[-1]
    p["g"] = finestra.giornata
    finestra.chiesti.update(g.id for g in p["cede_u"])
    return p


# ---------------------------------------------------------------- domande dell'utente (LEG144)
# «Cerca offerte» e «Che cosa volete per lui?»: i club dicono che cosa accetterebbero, con le stesse regole di valuta().
# Domandare non conta come proposta, non fa rifiuti e non cambia niente.
OFFERTE_MASSIME = 10
PREZZI_MASSIMI = 3
PROVE_CLUB = 7                # giocatori di ogni club provati come contropartita, dai più utili all'utente
PERDITA_MASSIMA = 0.6         # offerte che indeboliscono troppo l'undici dell'utente (stima pubblica) non si mostrano


class Tavolo:
    """Le valutazioni del club s in una trattativa con l'utente u, preparate una volta sola per provare molti scambi."""

    def __init__(self, s, u, tetto, rnd, rifiuti, rosa_massima_u, rosa_massima_s, nome=None):
        self.s, self.u, self.tetto, self.nome = s, u, tetto, nome
        self.massime = rosa_massima_u, rosa_massima_s
        self.rosa_s, self.rosa_u = valutata(s), valutata(u)
        self.valori = {g.id: valore_di(s, g, rnd) for g in self.rosa_s + self.rosa_u}
        self.base_s, self.base_u = bilancio(self.rosa_s, self.valori), bilancio(self.rosa_u, self.valori)
        self.rifiuti = rifiuti
        self.credito = valore_credito(s) or VALORE_CREDITO
        self.pubblici = {g.id: stima_pubblica(u, g) for g in self.rosa_s + self.rosa_u}
        self.base_pubblica = bilancio(self.rosa_u, self.pubblici)
        self.mem_s, self.mem_u, self.mem_p = {}, {}, {}   # bilanci già fatti

    def soglia(self, cede_u, cede_s):
        return soglia_di(cede_s, cede_u, self.rifiuti)

    def prova(self, cede_u, cede_s):
        """(accetterebbe, quanto ci guadagna secondo lui) come in valuta()."""
        mio = _guadagno_rapido(self.rosa_s, self.base_s, cede_s, cede_u, self.valori, self.tetto, self.s, self.mem_s)
        if mio < self.soglia(cede_u, cede_s):
            return False, mio
        return _guadagno_rapido(self.rosa_u, self.base_u, cede_u, cede_s, self.valori, self.tetto, self.u,
                                self.mem_u) <= mio, mio

    def possibile(self, cede_u, cede_s):
        return ostacoli(self.u, self.s, cede_u, cede_s, self.tetto, *self.massime, self.nome)

    def per_utente(self, cede_u, cede_s):
        """Quanto ci guadagna l'utente secondo la stima pubblica."""
        return _guadagno_rapido(self.rosa_u, self.base_pubblica, cede_u, cede_s, self.pubblici, self.tetto, self.u,
                                self.mem_p)


def offerta_migliore(t, cede_u):
    """La cosa migliore per l'utente che il club darebbe in cambio di cede_u: un giocatore, una scelta o crediti, con i
    crediti che può ancora aggiungere. Restituisce (guadagno pubblico dell'utente, cede_s) o None."""
    s = t.s
    dati = max((t.valori[x.id] for x in giocatori(cede_u)), default=0.0)
    papabili = [g for g in s.rosa if not g.bloccato and g.anni > 0 and t.valori[g.id] <= dati + 5]
    papabili.sort(key=lambda g: -t.pubblici[g.id])
    libere = sorted(scelte_libere(s), key=lambda x: -t.pubblici[x.id])
    basi = [[g] for g in papabili[:PROVE_CLUB]] + [[x] for x in libere] + [libere[:2]] * (len(libere) > 1) + [[]]
    cassa_s = cassa_.disponibile(s) if cassa_.ATTIVA else 0.0
    migliore = None
    for base in basi:
        si, mio = t.prova(cede_u, base) if base else (False, _guadagno_rapido(t.rosa_s, t.base_s, [], cede_u, t.valori,
                                                                              t.tetto, s))
        soglia = t.soglia(cede_u, base)
        if mio < soglia:
            continue
        passo = PASSO_CREDITI if giocatori(cede_u) or giocatori(base) else PASSO_SCELTE
        crediti_s = round(math.floor(min(cassa_s, (mio - soglia) / t.credito) / passo + 1e-9) * passo, 2)
        for c in ((crediti_s, 0.0) if crediti_s > 0 else (0.0,)):
            cede_s = con_crediti(base, c)
            if not cede_s or (c and not t.prova(cede_u, cede_s)[0]) or (not c and not si) or t.possibile(cede_u, cede_s):
                continue
            punti = t.per_utente(cede_u, cede_s)
            if migliore is None or punti > migliore[0]:
                migliore = (punti, cede_s)
            break
    return migliore


def prezzi_di(t, x):
    """Che cosa vuole il club per x: fino a 3 richieste con pezzi principali diversi, dalla meno cara per l'utente.
    Restituisce ([cede_u], motivo): senza richieste il motivo è «regole: ...» o «valore»."""
    u = t.u
    if x.bloccato or getattr(x, "anni", 1) <= 0:
        return [], "regole"
    miei = [g for g in u.rosa if not g.bloccato and g.anni > 0]
    libere = scelte_libere(u)
    pezzi = sorted(miei, key=lambda g: -t.valori[g.id]) + libere
    cassa_u = cassa_.disponibile(u) if cassa_.ATTIVA else 0.0
    buone, impediti = [], None

    def prova(cede_u):
        nonlocal impediti
        si, mio = t.prova(cede_u, [x])
        if not si and mio < SOGLIA + RIALZO * t.rifiuti and cassa_u:   # i crediti che mancano
            c = arrotonda_su((SOGLIA + RIALZO * t.rifiuti - mio) / t.credito) + crediti(cede_u)
            if c > cassa_u:
                return mio
            cede_u = con_crediti(cede_u, c)
            si = t.prova(cede_u, [x])[0]
        if si:
            problemi = t.possibile(cede_u, [x])
            if problemi:
                impediti = impediti or problemi[0]
            else:
                buone.append((t.per_utente(cede_u, [x]), cede_u))
        return mio

    vicini = sorted(((prova([p]), k, p) for k, p in enumerate(pezzi)), key=lambda y: -y[0])
    if cassa_u:   # soli crediti
        perdita = _guadagno_rapido(t.rosa_s, t.base_s, [x], [], t.valori, t.tetto, t.s)
        c = arrotonda_su((SOGLIA + RIALZO * t.rifiuti - perdita) / t.credito)
        if 0 < c <= cassa_u:
            cede_u = [Crediti(c)]
            if t.prova(cede_u, [x])[0]:
                problemi = t.possibile(cede_u, [x])
                if problemi:
                    impediti = impediti or problemi[0]
                else:
                    buone.append((t.per_utente(cede_u, [x]), cede_u))
    if len(buone) < PREZZI_MASSIMI:   # due pezzi insieme, a partire dai più vicini all'accordo
        for _, _, p in vicini[:3]:
            for altro in [y for _, _, y in vicini[:10]] + libere:
                if altro is not p and len(buone) < 12:
                    prova([p, altro])
    buone.sort(key=lambda y: -y[0])
    scelte, usati = [], set()
    for _, cede_u in buone:
        chiave = next((y.id for y in cede_u if not isinstance(y, Crediti)), "crediti")
        if chiave not in usati:
            usati.add(chiave)
            scelte.append(cede_u)
            if len(scelte) == PREZZI_MASSIMI:
                break
    return scelte, None if scelte else f"regole: {impediti}" if impediti else "valore"


# ---------------------------------------------------------------- utente avido del simulatore (LEG81)

RICEVIBILI = 8      # giocatori più forti dell'altro club che l'avido prende in considerazione
CEDIBILI_COPPIE = 9  # riserve dell'avido tra cui sceglie le coppie da cedere
MINIMO_AVIDO = 0.3  # guadagno vero minimo dell'undici per proporre
AVIDO_STAGIONI = 1  # stagioni su cui l'avido misura il valore vero (1 = solo il valore di oggi)


def avido(u, squadre, tetto, regole, rnd, rosa_massima=mercato.ROSA_MASSIMA_IA, massimo=PROPOSTE_MASSIME):
    """In ogni finestra l'utente avido accetta le proposte dei club che gli convengono davvero (LEG92), poi prova,
    con ogni club, gli scambi che secondo i valori veri migliorano di più il suo undici e che secondo la stima
    pubblica il club potrebbe accettare. Restituisce le statistiche."""
    import simula_draft as sd
    if AVIDO_STAGIONI > 1:
        veri = lambda rosa: {g.id: sd.proiezione(g, AVIDO_STAGIONI) for g in rosa}
    else:
        veri = lambda rosa: {g.id: g.valore for g in rosa}
    finestra = Finestra(massimo)
    stat = Counter()
    inizio, _ = undici(u.rosa, veri(u.rosa))
    guadagni_club = []
    proposte_all_utente(u, squadre, tetto, rnd, finestra, rosa_massima, rosa_massima)
    stat["ricevute"] = len(finestra.ricevute)
    for p in list(finestra.ricevute):
        s = squadre[p["club"]] if squadre[p["club"]].numero == p["club"] else next(x for x in squadre if x.numero == p["club"])
        valori_u = veri(u.rosa + s.rosa)
        if undici(dopo(u.rosa, p["cede_u"], p["cede_s"]), valori_u)[0] - undici(u.rosa, valori_u)[0] < MINIMO_AVIDO:
            continue
        if ostacoli(u, s, p["cede_u"], p["cede_s"], tetto, rosa_massima, rosa_massima):
            continue
        forza_s, forza_u = undici(s.rosa, veri(s.rosa))[0], undici(u.rosa, veri(u.rosa))[0]
        accetta_ricevuta(u, s, finestra, finestra.ricevute.index(p), tetto, rosa_massima, rosa_massima)
        stat["ricevute_accettate"] += 1
        guadagni_club.append((s.direttore.competenza if s.direttore else 50.0,
                              undici(s.rosa, veri(s.rosa))[0] - forza_s, undici(u.rosa, veri(u.rosa))[0] - forza_u))
    altri = [s for s in squadre if s is not u]
    rnd.shuffle(altri)
    for s in altri:
        tentate = set()
        while finestra.rimaste(s.numero) > 0:
            candidati = _candidati_avido(u, s, tetto, rosa_massima, veri, tentate)
            if not candidati:
                break
            _, cede_u, cede_s = candidati[0]
            tentate.add((frozenset(g.id for g in cede_u), frozenset(g.id for g in cede_s)))
            forza_s = undici(s.rosa, veri(s.rosa))[0]
            forza_u = undici(u.rosa, veri(u.rosa))[0]
            accetta, _, contro = proponi(u, s, cede_u, cede_s, tetto, rnd, finestra, rosa_massima, rosa_massima)
            stat["proposte"] += 1
            if not accetta and contro is not None:   # LEG92: l'avido accetta la controproposta se gli conviene davvero
                valori_u = veri(u.rosa + s.rosa)
                prima_u, _ = undici(u.rosa, valori_u)
                if undici(dopo(u.rosa, *contro), valori_u)[0] - prima_u >= MINIMO_AVIDO:
                    accetta_controproposta(u, s, finestra, tetto, rosa_massima, rosa_massima)
                    accetta = True
                    stat["controproposte"] += 1
                    cede_u, cede_s = contro
            if accetta:
                stat["accettati"] += 1
                stat[f"accettati_{len(cede_u)}x{len(cede_s)}"] += 1
                guadagni_club.append((s.direttore.competenza if s.direttore else 50.0,
                                      undici(s.rosa, veri(s.rosa))[0] - forza_s,
                                      undici(u.rosa, veri(u.rosa))[0] - forza_u))
    fine, _ = undici(u.rosa, veri(u.rosa))
    return {"proposte": stat["proposte"], "accettati": stat["accettati"], "controproposte": stat["controproposte"],
            "ricevute": stat["ricevute"], "ricevute_accettate": stat["ricevute_accettate"],
            "tipi": {k: v for k, v in stat.items() if k.startswith("accettati_")},
            "guadagno": fine - inizio, "club": guadagni_club}


def _candidati_avido(u, s, tetto, rosa_massima, veri, tentate):
    valori_u = veri(u.rosa + s.rosa)
    base_u, titolari_u = undici(u.rosa, valori_u)
    ricevibili = sorted((g for g in s.rosa if not g.bloccato and g.anni > 0), key=lambda g: -g.valore)[:RICEVIBILI]
    cedibili = [g for g in u.rosa if not g.bloccato and g.anni > 0]
    riserve = sorted((g for g in cedibili if g.id not in titolari_u), key=lambda g: -g.valore)[:CEDIBILI_COPPIE]
    offerte = [([c], [r]) for r in ricevibili for c in cedibili]
    offerte += [(list(c), [r]) for r in ricevibili[:5] for c in itertools.combinations(riserve, 2)]
    offerte += [([c], list(r)) for r in itertools.combinations(ricevibili[:5], 2) for c in cedibili]
    libere = scelte_libere(u)            # LEG94: anche le scelte, e LEG161 tutte insieme fino al massimo
    pacchi = [[x] for x in libere] + [libere[k:k + MASSIMO_SCELTE] for k in range(0, len(libere), MASSIMO_SCELTE)]
    offerte += [(p, [r]) for r in ricevibili for p in pacchi]
    offerte += [([c] + p, [r]) for r in ricevibili[:5] for c in riserve[:4] for p in pacchi]
    pubblici = {g.id: stima_pubblica(s, g) for g in valutata(u) + valutata(s)}
    if cassa_.ATTIVA:   # LEG111: acquisti in crediti, quanto basta al club secondo la stima pubblica
        vc = valore_credito(s) or VALORE_CREDITO
        for r in ricevibili:
            perdita = guadagno(valutata(s), [r], [], pubblici, tetto, s)[0]
            c = arrotonda_su((SOGLIA - perdita) / vc)
            if 0 < c <= cassa_.disponibile(u):
                offerte.append(([Crediti(c)], [r]))
    esito = []
    for cede_u, cede_s in offerte:
        chiave = (frozenset(g.id for g in cede_u), frozenset(g.id for g in cede_s))
        if chiave in tentate:
            continue
        # prima un taglio veloce: chi arriva deve valere più di chi parte, o portare due giocatori
        if len(cede_s) == 1 and giocatori(cede_u) == cede_u and len(cede_u) == 1 \
                and valori_u[cede_s[0].id] <= valori_u[cede_u[0].id]:
            continue
        guadagno_vero = undici(dopo(u.rosa, cede_u, cede_s), valori_u)[0] - base_u
        if guadagno_vero < MINIMO_AVIDO:
            continue
        esito.append((guadagno_vero, cede_u, cede_s))
    esito.sort(key=lambda x: -x[0])
    validi = []
    for guadagno_vero, cede_u, cede_s in esito:
        if ostacoli(u, s, cede_u, cede_s, tetto, rosa_massima, rosa_massima):
            continue
        # secondo la stima pubblica il club ci guadagnerebbe almeno la soglia
        if guadagno(valutata(s), cede_s, cede_u, pubblici, tetto, s)[0] < SOGLIA:
            continue
        validi.append((guadagno_vero, cede_u, cede_s))
        if len(validi) >= 1:
            break
    return validi
