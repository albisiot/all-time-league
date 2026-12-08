"""Conoscenza dei giocatori (DEC08, regole LEG38-LEG43) per simula_draft.py.

Ogni club ha una conoscenza da 0 a 100 di ogni giocatore. La stima del club è il valore reale più un errore
personale e costante nel tempo (il club sbaglia sempre nella stessa direzione su quel giocatore), con ampiezza che
si riduce quando la conoscenza cresce. I giovani hanno un margine in più: il loro futuro non è mai sicuro.

- partenza dalla notorietà (fascia storica): le leggende sono note, resta incerta solo la carriera nella lega;
- propri giocatori: quasi esatti dopo una stagione in rosa;
- giocatori della lega che hanno giocato: un poco a ogni stagione di partite contro;
- osservatori: tutta la classe del draft e un numero uguale di incarichi per ogni club;
- oblio: chi non si vede perde conoscenza ogni stagione, fino alla notorietà.

Il mercato conosce solo la stima pubblica (dalla notorietà): ordina candidati e svincolati, non sceglie al
posto dei club. Tutti i valori sono da tarare.
"""

CONOSCENZA_INIZIALE = {"S": 70, "A": 55, "B": 35, "C": 20, "D": 10}
ERRORE_MASSIMO = 5.0     # deviazione standard dell'errore con conoscenza zero
ERRORE_GIOVANI = 0.3     # in più per ogni anno sotto ETA_PICCO
ETA_PICCO = 25
ROSA = 95                # conoscenza dei propri giocatori dopo una stagione
PARTITE = 8              # per stagione, per chi ha giocato nella lega
CLASSE = 25              # osservazione della classe del draft
INCARICHI = 30           # giocatori osservati a stagione da ogni club, oltre alla classe
OSSERVATI = 30           # conoscenza in più per ogni incarico
OBLIO = 10               # conoscenza persa a stagione da chi non si vede


def iniziale(g):
    return CONOSCENZA_INIZIALE.get(g.fascia, 10)


def deviazione(livello, g):
    return ERRORE_MASSIMO * (1 - livello / 100) + ERRORE_GIOVANI * max(0, ETA_PICCO - g.eta)


def pubblico(g):
    """Stima pubblica: valore reale più l'errore di chi conosce il giocatore solo per notorietà."""
    return g.valore + g.z_pubblico * deviazione(iniziale(g), g)


def chiave_pubblica(g):
    """Ordine dei candidati per il mercato: stima pubblica più metà della crescita possibile."""
    return -(pubblico(g) + 0.5 * g.margine)


class Conoscenza:
    """Conoscenza di un club: livello per giocatore e scarto personale costante."""

    def __init__(self):
        self.livelli = {}
        self.scarti = {}

    def livello(self, g):
        return self.livelli.get(g.id, iniziale(g))

    def errore(self, g, rnd):
        z = self.scarti.get(g.id)
        if z is None:
            z = self.scarti[g.id] = rnd.gauss(0, 1)
        return z * deviazione(self.livello(g), g)

    def stima(self, g, rnd):
        return g.valore + self.errore(g, rnd)

    def osserva(self, g, punti, minimo=0):
        self.livelli[g.id] = min(100, max(self.livello(g), minimo) + punti)


def fine_stagione(squadre, hanno_giocato, per_id):
    """Oblio per chi non è in rosa, poi partite e rosa. hanno_giocato: giocatori in campo nella stagione."""
    for s in squadre:
        propri = {g.id for g in s.rosa}
        c = s.conoscenza
        for gid in list(c.livelli):
            if gid in propri:
                continue
            c.livelli[gid] -= OBLIO
            if c.livelli[gid] <= iniziale(per_id[gid]):  # mai sotto la notorietà
                del c.livelli[gid]
        for g in hanno_giocato:
            if g.id not in propri:
                c.osserva(g, PARTITE)
        for g in s.rosa:
            c.osserva(g, 0, minimo=ROSA)


def prepara(giocatori, squadre, bacino, rnd):
    """Inizio carriera: errore della stima pubblica di ogni giocatore e osservatori sul bacino del draft iniziale."""
    for g in giocatori:
        g.z_pubblico = rnd.gauss(0, 1)
    osservatori_iniziali(squadre, bacino)


def osservatori(squadre, classe, liberi, priorita=None):
    """Prima del draft: ogni club osserva la classe e i più interessanti tra gli svincolati che conosce meno.
    priorita(s, g): interesse del club per lo svincolato (predefinito: stima pubblica)."""
    for s in squadre:
        c = s.conoscenza
        for g in classe:
            c.osserva(g, CLASSE)
        interesse = (lambda g: priorita(s, g)) if priorita else pubblico
        scelti = sorted((g for g in liberi if c.livello(g) < 80), key=lambda g: -interesse(g))[:INCARICHI]
        for g in scelti:
            c.osserva(g, OSSERVATI)


def osservatori_iniziali(squadre, bacino):
    """Prima del draft iniziale: ogni club osserva i giocatori del bacino che ritiene più interessanti."""
    for s in squadre:
        c = s.conoscenza
        for g in sorted(bacino, key=lambda g: -pubblico(g))[:INCARICHI]:
            c.osserva(g, OSSERVATI)
