"""Umore dei singoli, promesse, capitano e rapporti tra compagni (LEG137-LEG138, LEG163-LEG164).

- Umore (LEG137): ogni giocatore di un club ha un umore da 0 a 100, che parte da 60. Ogni giornata si sposta di una quota
  verso un bersaglio: 60 più sei cause in punti (minuti, risultati, contratto, tecnico, spogliatoio, promesse), pesate
  dal carattere. Sotto 40 rende un po' meno in campo; sotto 35 per 3 giornate di fila chiede la cessione e la ritira
  quando torna a 45; sotto 40 per rinnovare chiede di più e sotto 25 non rinnova. Chi cambia club riparte da 60.
- Promesse (LEG138): solo nel club dell'utente. Al giocatore scontento si può promettere quello che gli interessa: più
  minuti, la cessione, un rinforzo, l'obiettivo. Mantenerla lo rasserena, mancarla lo delude e pesa sui compagni.
- Capitano (LEG163): in ogni club ha la fascia il compagno con più autorità (carisma, età, stagioni nel club, valore);
  nel suo club la può dare l'utente. Se sta bene tira su gli altri, se è scontento li tira giù; quando se ne va pesa su
  tutti.
- Rapporti (LEG164): certe coppie si trovano bene e, quando l'intesa in campo è cresciuta, diventano amiche; poche non si
  sopportano. Chi perde un amico ci resta male subito.

L'umore sta sul giocatore (umore, triste, chiede, cause, quota_minuti, club_umore); chi non l'ha mai avuto vale 60. Il
modulo lavora su numeri e non usa il generatore della partita: i dati li raccoglie gioco.py.
"""
import functools
import random
import zlib

INIZIO = 60.0
PASSO = 0.15                    # quota della distanza dal bersaglio recuperata ogni giornata
ESTATE = 0.6                    # quota della distanza da 60 che resta dopo l'estate

# ------------------------------------------------------------------ cause (LEG137)
CAUSE = ("minuti", "risultati", "contratto", "tecnico", "spogliatoio", "promesse")
POSTI = {"Portiere": 1, "Difensore": 4, "Centrocampista": 3, "Attaccante": 3}   # titolari per macro-ruolo
ATTESI_LEGA = (0.6, 16.0, 0.05, 0.95)  # quota a pari del titolare medio della lega; punti per la quota intera
ATTESI_ROSA = (0.90, 0.55, 0.30)       # primo gruppo del suo ruolo nel club, secondo, gli altri
PESO_ROSA = 0.5                 # quanto si misura sui compagni, il resto sulla lega
MEMORIA_MINUTI = 0.15           # peso dell'ultima giornata nella media dei minuti
TOLLERANZA = 0.08               # differenza di minuti che non conta
PESO_MINUTI = 95.0              # punti per la differenza tra i minuti giocati e attesi (0-1)
LIMITI_MINUTI = (-45.0, 4.0)
ETA_GIOVANE, ETA_ANZIANO, PESO_ETA = 21, 34, 0.5   # a queste età i minuti pesano la metà
PESO_POSIZIONE = (1.2, 8.0)     # punti per posto sopra o sotto l'obiettivo, massimo
GIORNATE_CLASSIFICA = 5         # prima la classifica non conta
QUOTA_GIUSTA, PESO_CONTRATTO, MINIMO_CONTRATTO = 0.7, 40.0, -14.0
PESO_TECNICO = (7.0, 3.0, -10.0, 3.0)   # punti per punto di intesa sotto e sopra zero, minimo e massimo
PESO_MORALE, PESO_CLIMA = 0.12, 0.15    # morale della squadra e umore medio dei compagni

# ------------------------------------------------------------------ effetti
SCONTENTO = 40.0                # sotto: rende meno e per rinnovare chiede di più
CALO = 1.0                      # punti in meno a umore zero
SOGLIA_CESSIONE, GIORNATE_CESSIONE, RITIRA = 35.0, 3, 45.0
SCONTO_CESSIONE = 3.0           # il suo club del computer lo valuta tanto meno negli scambi
RIFIUTO, RINCARO = 25.0, 0.5    # sotto 25 non rinnova; appena sopra chiede fino al 50% in più

# ------------------------------------------------------------------ caratteri: quanto pesa ogni causa
CARATTERI = {
    "tranquillo": ("Tranquillo", "Accetta la panchina più degli altri", {"minuti": 0.6}),
    "ambizioso": ("Ambizioso", "Vuole una squadra che vince", {"risultati": 1.8}),
    "orgoglioso": ("Orgoglioso", "Vuole giocare sempre", {"minuti": 1.3}),
    "esigente": ("Esigente", "Bada molto allo stipendio", {"contratto": 1.6}),
    "professionista": ("Professionista", "Si lascia trascinare poco dagli umori", {k: 0.75 for k in CAUSE}),
    "uomo_squadra": ("Uomo squadra", "Sta bene dove c'è un buon clima", {"spogliatoio": 2.0, "minuti": 0.85}),
}
PESI_CARATTERI = (22, 18, 16, 14, 16, 14)

# ------------------------------------------------------------------ promesse (LEG138)
PROMESSE = {"minuti": "Più minuti", "cessione": "Cederlo", "rinforzo": "Un rinforzo", "obiettivo": "Centrare l'obiettivo"}
MASSIMO_APERTE = 3
GARE_MINUTI, GARE_MINIME, QUOTA_PROMESSA = 8, 4, 0.5   # partite giudicate, minime, quota dei minuti promessa
PUNTI_PROMESSA = {"aperta": 6.0, "mantenuta": 4.0, "mancata": -10.0}   # nella causa, per la stagione
SUBITO = {"fatta": 8.0, "mantenuta": 6.0, "mancata": -15.0}            # sull'umore, quando succede
COMPAGNI = -2.0                 # umore di tutti gli altri per una promessa mancata


# ------------------------------------------------------------------ capitano (LEG163)
PESO_CARISMA = 50.0             # sui circa 110 punti di autorità
ETA_CAPITANO = (22, 2.5, 25.0)  # punti per ogni anno sopra i 22, fino a 25
STAGIONI_CAPITANO = (4.0, 16.0) # punti per ogni stagione nel club, fino a 16
VALORE_CAPITANO = (20.0, 1.5)   # al più forte della rosa, e quanto scende a ogni posto
LEADER, RISPETTATO = 82.0, 60.0 # autorità da cui trascina il gruppo; da cui è rispettato
RESTA_CAPITANO = 8.0            # la fascia cambia da sola solo se un altro lo supera di tanto
SERENO_CAPITANO = 55.0          # umore da cui aiuta i compagni
PUNTI_CAPITANO = (2.0, -3.0)    # per i compagni: capitano sereno e capitano scontento; la metà se non è un leader
FASCIA = (3.0, -8.0)            # umore di chi riceve la fascia dall'utente e di chi la perde
ADDIO_CAPITANO = -2.0           # umore di tutti quando se ne va

# ------------------------------------------------------------------ rapporti (LEG164)
AFFINITA_AMICI, INTESA_AMICI = 0.90, 50.0
AFFINITA_ATTRITO = 0.006
PUNTI_AMICO, MASSIMO_AMICI = 0.7, 2.0
PUNTI_ATTRITO, MINIMO_ATTRITI = -2.0, -4.0
ADDIO_AMICO = -3.0              # umore, subito, per ogni amico che se ne va


def caso(*parti):
    return random.Random(zlib.crc32(":".join(map(str, parti)).encode()))


@functools.lru_cache(maxsize=20000)
def carattere(seme, gid):
    return caso(seme, "carattere", gid).choices(list(CARATTERI), PESI_CARATTERI)[0]


def limita(u):
    return max(0.0, min(100.0, u))


def umore(g):
    return getattr(g, "umore", INIZIO)


def chiede(g):
    return bool(getattr(g, "chiede", False))


def riparti(g, quota=None):
    """Chi arriva in un club riparte da 60, senza richieste."""
    g.umore, g.triste, g.chiede, g.cause, g.quota_minuti = INIZIO, 0, False, (), quota
    g.club_umore = g.squadra


def estate(g):
    """Tra una stagione e l'altra l'umore torna in parte verso 60 e i minuti si contano da capo."""
    g.umore = INIZIO + ESTATE * (umore(g) - INIZIO)
    g.triste, g.quota_minuti = 0, None
    if chiede(g) and g.umore >= RITIRA:
        g.chiede = False


def minuti_attesi(valore, riferimento, posto, ruolo):
    """Quota dei minuti (0-1) che un giocatore si aspetta: per quanto vale rispetto ai titolari della lega nel suo ruolo
    e per il posto che ha tra i compagni di ruolo (0 = il migliore)."""
    meta, punti, basso, alto = ATTESI_LEGA
    lega = max(basso, min(alto, meta + (valore - riferimento) / punti))
    n = POSTI[ruolo]
    rosa = ATTESI_ROSA[0 if posto < n else 1 if posto < 2 * n else 2]
    return PESO_ROSA * rosa + (1 - PESO_ROSA) * lega


def per_minuti(giocati, attesi, eta):
    d = giocati - attesi
    d = d + TOLLERANZA if d < -TOLLERANZA else d - TOLLERANZA if d > TOLLERANZA else 0.0
    punti = max(LIMITI_MINUTI[0], min(LIMITI_MINUTI[1], PESO_MINUTI * d))
    return punti * (PESO_ETA if eta <= ETA_GIOVANE or eta >= ETA_ANZIANO else 1.0)


def per_risultati(distanza, giornata):
    """distanza: posti sotto l'obiettivo (positiva) o sopra (negativa)."""
    if giornata < GIORNATE_CLASSIFICA:
        return 0.0
    passo, massimo = PESO_POSIZIONE
    return max(-massimo, min(massimo, -passo * distanza + (2.0 if distanza <= 0 else 0.0)))


def per_contratto(stipendio, mercato, esordiente):
    if esordiente or mercato <= 0:
        return 0.0
    quota = stipendio / mercato
    return max(MINIMO_CONTRATTO, -PESO_CONTRATTO * (QUOTA_GIUSTA - quota)) if quota < QUOTA_GIUSTA else 0.0


def per_tecnico(intesa):
    if intesa is None:
        return 0.0
    sotto, sopra, minimo, massimo = PESO_TECNICO
    return max(minimo, sotto * (intesa + 0.5)) if intesa < -0.5 else min(massimo, sopra * (intesa + 0.5))


def per_spogliatoio(morale, media):
    return PESO_MORALE * (morale - 60.0) + PESO_CLIMA * (media - INIZIO)


def impronta(*parti):
    """Un numero fisso tra 0 e 1 per queste parole: più svelto di un generatore."""
    return zlib.crc32(":".join(map(str, parti)).encode()) / 2 ** 32


def autorita(seme, g, posto, stagioni):
    """LEG163: quanto il gruppo ascolta un giocatore. posto: nella rosa per valore (da 0); stagioni: già passate nel club."""
    eta0, per_anno, massimo = ETA_CAPITANO
    return (PESO_CARISMA * impronta(seme, "carisma", g.id) + min(massimo, max(0.0, per_anno * (g.eta - eta0)))
            + min(STAGIONI_CAPITANO[1], STAGIONI_CAPITANO[0] * stagioni)
            + max(0.0, VALORE_CAPITANO[0] - VALORE_CAPITANO[1] * posto))


def livello_autorita(a):
    return "trascina il gruppo" if a >= LEADER else "rispettato" if a >= RISPETTATO else "poco ascoltato"


def scegli_capitano(voti, attuale=None):
    """voti: id -> autorità. Il capitano di adesso resta finché un altro non lo supera di RESTA_CAPITANO."""
    if not voti:
        return None
    primo = max(voti, key=lambda i: (voti[i], i))
    return attuale if attuale in voti and voti[primo] < voti[attuale] + RESTA_CAPITANO else primo


def punti_capitano(u, a):
    """Punti per i compagni, dall'umore e dall'autorità del capitano."""
    p = PUNTI_CAPITANO[0] if u >= SERENO_CAPITANO else PUNTI_CAPITANO[1] if u < SCONTENTO else 0.0
    return p if a >= LEADER else p / 2


def affini(seme, ids):
    """LEG164: le coppie che possono diventare amiche e quelle che non si sopportano: [(a, b)], [(a, b)]."""
    amiche, nemiche = [], []
    ids = sorted(ids)
    for x, a in enumerate(ids):
        for b in ids[x + 1:]:
            v = impronta(seme, "affinita", a, b)
            if v >= AFFINITA_AMICI:
                amiche.append((a, b))
            elif v < AFFINITA_ATTRITO:
                nemiche.append((a, b))
    return amiche, nemiche


def per_rapporti(amici, attriti):
    return min(MASSIMO_AMICI, PUNTI_AMICO * amici) + max(MINIMO_ATTRITI, PUNTI_ATTRITO * attriti)


def pesate(quale, cause):
    pesi = CARATTERI[quale][2]
    return tuple(round(c * pesi.get(k, 1.0), 1) + 0.0 for k, c in zip(CAUSE, cause))


def giornata(g, cause):
    """L'umore si sposta verso il bersaglio. Restituisce "chiede", "ritira" o None."""
    g.cause = cause
    u = g.umore = limita(umore(g) + PASSO * (limita(INIZIO + sum(cause)) - umore(g)))
    g.triste = getattr(g, "triste", 0) + 1 if u < SOGLIA_CESSIONE else 0
    if not chiede(g) and g.triste >= GIORNATE_CESSIONE:
        g.chiede = True
        return "chiede"
    if chiede(g) and u >= RITIRA:
        g.chiede = False
        return "ritira"
    return None


def effetto(u):
    """Punti in campo: zero da 40 in su, -1 a zero."""
    return -CALO * (SCONTENTO - u) / SCONTENTO if u < SCONTENTO else 0.0


def rifiuta(g):
    return umore(g) < RIFIUTO


def rincaro(g):
    """Moltiplicatore dello stipendio chiesto per restare: 1 da 40 in su, 1,5 a 25."""
    u = umore(g)
    return 1.0 if u >= SCONTENTO else 1.0 + RINCARO * min(1.0, (SCONTENTO - u) / (SCONTENTO - RIFIUTO))


def livello(u):
    return ("felice" if u >= 75 else "sereno" if u >= 55 else "tranquillo" if u >= SCONTENTO
            else "scontento" if u >= SOGLIA_CESSIONE else "molto scontento")


def causa(g):
    """La causa che pesa di più in negativo, o None."""
    c = getattr(g, "cause", ()) or ()
    if not c:
        return None
    k, v = min(zip(CAUSE, c), key=lambda x: x[1])
    return k if v < -1 else None


def interessa(g, restano):
    """Le promesse che possono interessare a un giocatore scontento, secondo quello che gli pesa."""
    c = dict(zip(CAUSE, getattr(g, "cause", ()) or ()))
    voci = []
    if c.get("minuti", 0) <= -3 and restano >= GARE_MINIME:
        voci.append("minuti")
    if c.get("risultati", 0) <= -2 or c.get("spogliatoio", 0) <= -2:
        voci += ["rinforzo", "obiettivo"]
    if chiede(g) or c.get("tecnico", 0) <= -4 or c.get("contratto", 0) <= -6 or c.get("minuti", 0) <= -12:
        voci.append("cessione")
    return voci
