"""Il resoconto di fine stagione e i consigli del tecnico per l'estate (regole LEG150-LEG153) per gioco.py.

- Pagelle (LEG150): a fine campionato tecnico e analista danno un voto da 4 a 10 a chi ha giocato almeno un quarto dei
  minuti. L'analista guarda le cifre, rispetto ai giocatori dello stesso reparto nella lega: voto medio e, per
  centrocampisti e attaccanti, gol e assist. Il tecnico conta anche quanto ci si aspettava da ognuno (la stima del club) e
  quanto ci ha potuto contare (i minuti giocati).
- Incedibili (LEG151): al massimo tre a testa, anche nessuno. Per l'analista chi ha reso molto, non è a fine carriera e
  non costa più di quello che chiederebbe oggi; per il tecnico chi, se mancasse, toglierebbe di più all'undici, e i giovani
  che tra tre stagioni saranno meglio di un titolare della lega (di più se gli piace lavorare con i giovani).
- Che cosa serve (LEG152): i posti del modulo del tecnico dove un buon titolare farebbe crescere di più l'undici, uno dopo
  l'altro, e che tipo di giocatore: il compito che il tecnico darebbe in quel posto e le sue doti che oggi mancano di più.
- I nomi (LEG153): chi rinnovare, dal draft, dagli altri club e dagli svincolati, secondo la fase; solo quelli che il club
  può davvero prendere.

Sono solo consigli: non cambiano niente nella lega. Il modulo non conosce la lega: riceve numeri e giocatori come li vede il
club dell'utente; i dati li raccoglie gioco.py.
"""
import statistics

# ---------------------------------------------------------------- pagelle (LEG150)
QUOTA_GIUDIZIO = 0.25          # minuti di campionato che servono per avere un voto
VOTO_MEDIO, VOTO_SCARTO = 6.5, 1.0   # voto = 6,5 + lo scarto dal reparto
VOTI = (4.0, 10.0)
PESO_ASSIST = 0.6              # un assist rispetto a un gol, nelle cifre
CON_LE_CIFRE = ("Centrocampista", "Attaccante")   # reparti in cui contano anche gol e assist
PESI_ANALISTA = {"resa": 0.75, "cifre": 0.35}
PESI_TECNICO = {"resa": 0.5, "sorpresa": 0.35, "presenza": 0.2}
ERRORE_VOTO = 0.4              # errore di chi giudica: × (1 − analisi/100)
SORPRESA = 0.9                 # scarto da cui una cosa si nota
PROTAGONISTA = 1.0             # … e quello da cui il rendimento è da protagonista
SEMPRE_IN_CAMPO = 0.85         # quota dei minuti da cui il tecnico lo dice
MIGLIORI = 3                   # quanti si mettono in evidenza
MINIMO_REPARTO = 5             # con meno giocatori giudicabili nel reparto non ci sono voti

# ---------------------------------------------------------------- incedibili (LEG151)
INCEDIBILI = 3
RESA_INCEDIBILE = 0.6          # l'analista: scarto dal reparto da cui un giocatore può essere incedibile
ETA_INCEDIBILE, ETA_TENUTO = 31, 33   # … fino a questa età; il tecnico guarda un po' più in là
ANNI_IN_PIU_PORTIERI = 2
COSTO_INCEDIBILE = 1.25        # … e se non guadagna più di tanto rispetto a quello che chiederebbe
AFFARE = 0.8                   # guadagna al massimo questa parte di quello che chiederebbe: un affare
PERDITA_INCEDIBILE = 12.0      # il tecnico: punti che l'undici perderebbe nei suoi posti
CRESCE_ANCORA = 3.0            # un giovane che crescerà almeno di tanto in 3 stagioni…
PESO_FUTURO = 1.5              # … conta tanto per ogni punto sopra un titolare medio della lega, × (0,5 + giovani/100)


def limita(x, minimo, massimo):
    return max(minimo, min(massimo, x))


def scarti(valori):
    """{id: scarto quadratico dalla media} di {id: valore}."""
    media = statistics.fmean(valori.values())
    sd = statistics.pstdev(valori.values())
    return {i: (v - media) / sd if sd > 1e-9 else 0.0 for i, v in valori.items()}


def giudizi(righe):
    """LEG150: {id: {resa, cifre, presenza, sorpresa, posto, su}} di chi si può giudicare. righe: {id: (reparto, voto medio,
    gol, assist, minuti, stima)}. Ogni voce è di quanti scarti quadratici si stacca dal suo reparto."""
    reparti = {}
    for i, r in righe.items():
        reparti.setdefault(r[0], []).append(i)
    esito = {}
    for reparto, ids in reparti.items():
        if len(ids) < MINIMO_REPARTO:
            continue
        resa = scarti({i: righe[i][1] for i in ids})
        presenza = scarti({i: righe[i][4] for i in ids})
        stima = scarti({i: righe[i][5] for i in ids})
        cifre = (scarti({i: (righe[i][2] + PESO_ASSIST * righe[i][3]) / righe[i][4] for i in ids})
                 if reparto in CON_LE_CIFRE else resa)
        ordine = sorted(ids, key=lambda i: (-righe[i][1], -righe[i][4], i))
        for i in ids:
            esito[i] = {"resa": resa[i], "cifre": cifre[i], "presenza": presenza[i], "sorpresa": resa[i] - stima[i],
                        "posto": ordine.index(i) + 1, "su": len(ids)}
    return esito


def giudizio(pesi, voci, errore=0.0):
    """Lo scarto complessivo di un giocatore per chi giudica."""
    return sum(p * voci[k] for k, p in pesi.items()) + errore


def voto(z):
    """Il voto, a mezzi punti."""
    return round(2 * limita(VOTO_MEDIO + VOTO_SCARTO * z, *VOTI)) / 2


def motivo(voci, quota):
    """Perché il tecnico gli ha dato quel voto: la cosa che si nota di più. quota: parte dei minuti di campionato."""
    if voci["resa"] >= PROTAGONISTA and voci["sorpresa"] < 2 * SORPRESA:   # da chi è forte ce lo si aspettava
        return "protagonista"
    if voci["sorpresa"] >= SORPRESA:
        return "sorpresa"
    if voci["sorpresa"] <= -SORPRESA:
        return "delusione"
    return "sempre" if quota >= SEMPRE_IN_CAMPO else "atteso"


def _eta(eta, portiere):
    return eta - (ANNI_IN_PIU_PORTIERI if portiere else 0)


def dell_analista(z, eta, portiere, stipendio, mercato):
    """LEG151: per l'analista può essere incedibile: 'affare', 'resa' o None."""
    if z < RESA_INCEDIBILE or _eta(eta, portiere) > ETA_INCEDIBILE or stipendio > COSTO_INCEDIBILE * mercato:
        return None
    return "affare" if stipendio <= AFFARE * mercato else "resa"


def del_tecnico(perdita, crescita, oltre, giovani, eta, portiere):
    """LEG151: (quanto il tecnico tiene a un giocatore, perché: 'forza' o 'futuro') o None. perdita: punti che l'undici
    perderebbe nei suoi posti; crescita: punti in più attesi tra 3 stagioni; oltre: quanto sarà allora sopra un titolare
    medio della lega nella sua posizione."""
    if _eta(eta, portiere) > ETA_TENUTO:
        return None
    futuro = PESO_FUTURO * max(0.0, oltre) * (0.5 + giovani / 100.0) if crescita >= CRESCE_ANCORA else 0.0
    if perdita + futuro < PERDITA_INCEDIBILE:
        return None
    return perdita + futuro, "futuro" if futuro > perdita else "forza"


# ---------------------------------------------------------------- che cosa serve (LEG152)
BISOGNI = 3
PIU_DI_UN_TITOLARE = 2.0       # il giocatore che si immagina: il titolare medio della lega in quel posto, e questo
BISOGNO_MINIMO = 4.0           # punti che deve dare nel suo posto
SCOPERTO = 40.0                # quanto vale un posto che nessuno può coprire


def undici(valori, posti):
    """(somma dei valori del miglior undici in quel modulo, {posto: indice}): abbinamento goloso, come schiera() nel motore.
    valori: per ogni giocatore {posizione: valore}; un posto scoperto vale SCOPERTO."""
    coppie = sorted(((v[p], -i, -j) for i, v in enumerate(valori) for j, p in enumerate(posti) if p in v), reverse=True)
    usati, scelta, totale = set(), {}, 0.0
    for v, i, j in coppie:
        if i not in usati and j not in scelta:
            usati.add(i)
            scelta[j] = -i
            totale += v
            if len(scelta) == len(posti):
                break
    return totale + SCOPERTO * (len(posti) - len(scelta)), {-j: i for j, i in scelta.items()}


def bisogni(valori, posti, livelli, quanti=BISOGNI):
    """LEG152: [(posizione, punti in più)], dal più urgente. livelli: {posizione: valore del giocatore che si immagina}.
    Trovato il primo si fa come se ci fosse già, e si cerca il secondo in un'altra posizione."""
    valori, esito = list(valori), []
    for _ in range(quanti):
        base = undici(valori, posti)[0]
        prove = []
        for p in dict.fromkeys(posti):
            if p in livelli and p not in [x for x, _ in esito]:
                prove.append((undici([*valori, {p: livelli[p]}], posti)[0] - base, p))
        if not prove:
            break
        guadagno, p = max(prove, key=lambda x: x[0])
        if guadagno < BISOGNO_MINIMO:
            break
        esito.append((p, guadagno))
        valori.append({p: livelli[p]})
    return esito


def compito_voluto(posto, allenatore, compiti, medie, gia=()):
    """LEG152: il compito che il tecnico darebbe a chi arriva in quel posto: uno dei suoi preferiti, o quello più vicino al
    suo gioco. compiti: {id: Compito}; medie: {dimensione: tendenza media della posizione}."""
    adatti = [c for c in compiti.values() if posto in c.posizioni]
    if posto == "POR":
        corta = allenatore.fil["costruzione"] >= 55
        adatti = [c for c in adatti if (c.por015 == "corta") == corta] or adatti
    suoi = [c for c in adatti if c.id in allenatore.compiti and c.id not in gia]
    if suoi:
        return min(suoi, key=lambda c: allenatore.compiti.index(c.id))
    if not adatti:
        return None

    def lontano(c):
        return statistics.fmean(abs((a + b) / 2 - (medie.get(d, 50.0) + 0.6 * (allenatore.dim[d] - 50)))
                                for d, (a, b) in c.richieste.items()) if c.richieste else 0.0
    return min(adatti, key=lambda c: (c.id in gia, lontano(c), c.id))


def doti(capacita, mie, lega, quante=2, gia=()):
    """LEG152: le doti di quel compito che oggi mancano di più. mie: {dote: media di chi gioca lì, o None}; lega: {dote:
    (media, scarto) dei titolari della lega in quel posto}; gia: quelle già chieste in un altro posto contano meno."""
    def manca(k):
        media, sd = lega.get(k, (0.0, 1.0))
        d = 0.0 if mie.get(k) is None else limita((media - mie[k]) / (sd or 1.0), -1.5, 1.5)
        return (2.0 + d) * (0.7 if k in gia else 1.0) - 0.15 * capacita.index(k)   # quasi alla pari, la più importante
    return sorted(capacita, key=manca, reverse=True)[:quante]


# ---------------------------------------------------------------- i nomi (LEG153)
RINNOVO, DRAFT, SCAMBIO, SVINCOLATO = "rinnovo", "draft", "scambio", "svincolato"
# quanti nomi per ogni bisogno, secondo la fase
PRIMA_DEL_DRAFT = {RINNOVO: 1, DRAFT: 1, SCAMBIO: 1, SVINCOLATO: 1}
CANALI = {"tecnico": PRIMA_DEL_DRAFT, "rinnovi": PRIMA_DEL_DRAFT, "draft": {DRAFT: 1, SCAMBIO: 1, SVINCOLATO: 1},
          "scambi": {SCAMBIO: 2, SVINCOLATO: 1}, "svincolati": {SVINCOLATO: 3}, "completamento": {SVINCOLATO: 3}}
PESO_DOTI, MASSIMO_DOTI = 0.12, 10.0   # punti per ogni punto delle doti cercate sopra quelle di un titolare del suo livello
PESO_ETA = 1.5                 # quanto conta l'età per un tecnico che vuole solo giovani, o solo esperti
ERRORE_NOMI = 2.0              # punti di errore del tecnico nel giudicare un giocatore: × (1,3 − analisi/100)
NOME_MINIMO = 0.5              # punti che un nome deve dare nel suo posto, tolto chi viene dal draft
STELLE_VIETATE = 2             # i migliori di un altro club non si chiedono, se non vogliono andarsene
DA_VAGLIARE = 20               # quanti, per strada, prova nell'undici: i migliori in quel posto
DA_CHIEDERE = 5                # … e per quanti, al massimo, sente se il loro club ha un prezzo
DOTE_BUONA = 3.0               # punti sopra la media da cui dice che quella dote ce l'ha
VUOLE_GIOVANI, VUOLE_ESPERTI = 65.0, 35.0
ANTICIPO_DRAFT, RITARDO_DRAFT = 2, 14   # un giovane previsto fino a 2 posti prima della tua scelta può arrivarci…
STAGIONI_DRAFT = 3             # chi viene dal draft si guarda tra 3 stagioni


def eta_gradita(eta, giovani):
    """Quanto l'età di un giocatore piace al tecnico, in punti."""
    return PESO_ETA * (giovani - 50.0) / 50.0 * limita((27.0 - eta) / 8.0, -1.0, 1.0)


def interesse(guadagno, sopra, eta, giovani):
    """LEG153: quanto il tecnico vuole un giocatore: i punti che dà nel suo posto, le doti che cerca (sopra: rispetto a un
    titolare del suo livello; 0 se non si conoscono) e l'età."""
    return guadagno + PESO_DOTI * limita(sopra, -MASSIMO_DOTI, MASSIMO_DOTI) + eta_gradita(eta, giovani)
