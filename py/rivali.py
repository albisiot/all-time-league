"""Derby, rivalità ed ex (LEG142-LEG143).

- Rivalità (LEG142): ogni club ha un rivale di sempre, fisso dal seme della carriera (35 punti); le altre rivalità
  nascono sul campo (sfide a eliminazione, titoli contesi fino all'ultimo) e si raffreddano del 20% ogni estate. Da 30
  punti due club sono rivali, da 60 la rivalità è accesa: la partita pesa di più sul morale e sull'umore.
- Ex (LEG143): chi ha giocato almeno 2 stagioni in un club, per 2 stagioni dopo l'addio: contro chi l'ha lasciato andare
  rende un punto in più; se è stato lui ad andarsene, nello stadio del vecchio club rende mezzo punto in meno (fischi).

Lo stato è fatto di dizionari semplici: caldo = {(a, b): punti} con a < b; ex = {id: [club, come, stagione]}.
"""
from spogliatoio import caso

STORICA = 35.0
MASSIMO = 100.0
SOGLIE = (30.0, 60.0)
NOMI = ("", "Derby", "Derby acceso")
MORALE = (1.0, 1.5, 2.0)        # quanto pesa la partita sul morale, per livello
UMORE = (0.0, 2.0, 3.0)         # umore di tutta la rosa dopo un derby vinto (perso: il contrario)
ELIMINAZIONE = {"Turno preliminare": 5.0, "Ottavi": 6.0, "Quarti": 10.0, "Semifinali": 14.0, "Finale": 22.0}
PLAYOFF = 1.4                   # i playoff scaldano di più della coppa
VOLATA = (3, 14.0)              # primo e secondo posto divisi da al massimo 3 punti
STELLA = 10.0                   # un giocatore di fascia alta passato da un club all'altro
ESTATE = 0.8
SPARISCE = 4.0

STAGIONI_EX, DURATA_EX = 2, 2
CEDUTO, ANDATO = "ceduto", "andato"
RIVINCITA, FISCHI = 1.0, -0.5


def coppia(a, b):
    return (a, b) if a < b else (b, a)


def di_sempre(seme, numeri):
    """{club: rivale di sempre}: a coppie; con un numero dispari l'ultimo guarda a un club già accoppiato."""
    ordine = sorted(numeri)
    caso(seme, "rivali").shuffle(ordine)
    r = {}
    for a, b in zip(ordine[::2], ordine[1::2]):
        r[a], r[b] = b, a
    if len(ordine) % 2:
        r[ordine[-1]] = ordine[-2]
    return r


def punti(sempre, caldo, a, b):
    base = STORICA if sempre.get(a) == b or sempre.get(b) == a else 0.0
    return min(MASSIMO, base + caldo.get(coppia(a, b), 0.0))


def livello(p):
    return 2 if p >= SOGLIE[1] else 1 if p >= SOGLIE[0] else 0


def scalda(caldo, a, b, quanto):
    k = coppia(a, b)
    caldo[k] = min(MASSIMO, caldo.get(k, 0.0) + quanto)


def estate(caldo):
    for k in list(caldo):
        caldo[k] *= ESTATE
        if caldo[k] < SPARISCE:
            del caldo[k]


def bonus_ex(voce, avversario, in_casa_loro, stagione):
    """Punti in campo di un ex contro il vecchio club, 0 se non conta."""
    if not voce or voce[0] != avversario or stagione - voce[2] >= DURATA_EX:
        return 0.0
    return RIVINCITA if voce[1] == CEDUTO else FISCHI if in_casa_loro else 0.0
