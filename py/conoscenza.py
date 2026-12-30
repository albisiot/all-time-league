"""Conoscenza dei giocatori (DEC08, regole LEG38-LEG43) per simula_draft.py.

Ogni club ha una conoscenza da 0 a 100 di ogni giocatore. La stima del club è il valore reale più un errore
personale e costante nel tempo (il club sbaglia sempre nella stessa direzione su quel giocatore), con ampiezza che
si riduce quando la conoscenza cresce. I giovani hanno un margine in più: il loro futuro non è mai sicuro.

- partenza dalla notorietà (fascia storica): le leggende sono note, resta incerta solo la carriera nella lega;
- propri giocatori: quasi esatti dopo una stagione in rosa;
- giocatori della lega che hanno giocato: un poco a ogni stagione di partite contro;
- osservatori: tutta la classe del draft e un numero uguale di incarichi per ogni club;
- oblio: chi non si vede perde conoscenza ogni stagione, fino alla notorietà.

Capo osservatore e analista (LEG96-LEG99, persone di staff.py): l'osservatore decide quanta conoscenza dà un incarico
(valutazione attuale, più SPECIALITA nel suo reparto) e quanto si riduce l'incertezza dei giovani che osserva
(valutazione dello sviluppo); l'analista decide quanta conoscenza danno le partite. Il numero di incarichi resta uguale
per tutti (LEG97). Senza staff, o con valori pari a MEDIO, tutto resta come prima.

Provini (LEG177): prima del draft ogni club vede da vicino fino a INVITI giovani della classe. Un giovane che si aspetta
di essere scelto molto prima della prima scelta del club non viene. Niente caso: conta solo la fama nella classe.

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
MEDIO = 55               # competenza di staff che lascia tutto come senza staff
PENDENZA = 1.0           # resa per punto di competenza sopra MEDIO, in centesimi (taratura LEG100)
SPECIALITA = 1.3         # incarichi nel reparto di specialità dell'osservatore
MINIMO_GIOVANI = 0.2     # l'incertezza dei giovani non scende sotto questa quota
INVITI = 6               # provini per club prima del draft (LEG177)
PROVINO = 40             # conoscenza che dà un provino, per la resa dell'osservatore (la specialità non conta: viene lui)
ANTICIPO = 3             # viene chi è previsto al massimo un terzo dei club prima della prima scelta del club


def iniziale(g):
    return CONOSCENZA_INIZIALE.get(g.fascia, 10)


def deviazione(livello, g, giovani=1.0):
    return ERRORE_MASSIMO * (1 - livello / 100) + giovani * ERRORE_GIOVANI * max(0, ETA_PICCO - g.eta)


def resa(competenza):
    """Resa di un incarico (valutazione attuale) o delle partite (analisi dei dati): 1 con MEDIO."""
    return max(0.1, 1 + PENDENZA * (competenza - MEDIO) / 100)


def fattore_giovani(sviluppo):
    """Quota dell'incertezza in più dei giovani dopo il rapporto dell'osservatore (valutazione dello sviluppo)."""
    return max(MINIMO_GIOVANI, 1 - PENDENZA * (sviluppo - MEDIO) / 100)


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

    @property
    def giovani(self):
        """Fattore sull'incertezza dei giovani dal miglior rapporto ricevuto (LEG96); salvataggi di prima: vuoto."""
        return self.__dict__.setdefault("_giovani", {})

    def deviazione(self, g):
        return deviazione(self.livello(g), g, self.giovani.get(g.id, 1.0))

    def errore(self, g, rnd):
        z = self.scarti.get(g.id)
        if z is None:
            z = self.scarti[g.id] = rnd.gauss(0, 1)
        return z * self.deviazione(g)

    def stima(self, g, rnd):
        return g.valore + self.errore(g, rnd)

    def osserva(self, g, punti, minimo=0, sviluppo=None):
        self.livelli[g.id] = min(100, max(self.livello(g), minimo) + punti)
        if sviluppo is not None:
            f = fattore_giovani(sviluppo)
            self.giovani[g.id] = min(f, self.giovani.get(g.id, f))


def punti_incarico(s, g, base):
    """Conoscenza che dà un incarico del club s su g: base per la resa del capo osservatore (LEG96)."""
    o = getattr(s, "osservatore", None)
    if o is None:
        return base
    punti = base * resa(o.valori["attuale"])
    return punti * SPECIALITA if o.specialita == g.ruolo else punti


def incarico(s, g, base=OSSERVATI):
    """Un incarico degli osservatori del club s su g (anche l'osservazione della classe del draft, base CLASSE)."""
    o = getattr(s, "osservatore", None)
    s.conoscenza.osserva(g, punti_incarico(s, g, base), sviluppo=o.valori["sviluppo"] if o is not None else None)


# ------------------------------------------------------------------ provini prima del draft (LEG177)
def posti_nella_classe(classe):
    """{id: posto}: l'ordine in cui ci si aspetta che i giovani vengano scelti, dalla stima pubblica."""
    return {g.id: k for k, g in enumerate(sorted(classe, key=lambda g: (chiave_pubblica(g), g.id)), start=1)}


def primo_che_viene(turni, numero, squadre):
    """Il posto nella classe da cui un giovane accetta l'invito del club. turni: il club di ogni scelta, in ordine. Chi non
    ha scelte invita come se scegliesse dopo tutti."""
    prima = turni.index(numero) + 1 if numero in turni else len(turni) + 1
    return max(1, prima - squadre // ANTICIPO)


def inviti_dello_staff(s, classe, posti, dal, interesse, gia=()):
    """Gli inviti che restano, dopo quelli già fatti (gia: id): i più interessanti tra chi viene e si conosce poco."""
    vengono = [g for g in classe if posti[g.id] >= dal and g.id not in gia and s.conoscenza.livello(g) < 80]
    return sorted(vengono, key=lambda g: (-interesse(g), g.id))[:max(0, INVITI - len(gia))]


def provino(s, g):
    """Il club vede g da vicino: conoscenza e rapporto sullo sviluppo, come un incarico."""
    o = getattr(s, "osservatore", None)
    s.conoscenza.osserva(g, PROVINO * (resa(o.valori["attuale"]) if o is not None else 1),
                         sviluppo=o.valori["sviluppo"] if o is not None else None)


def provini(squadre, classe, turni, quanti_club, priorita, gia=None):
    """I provini dei club, o quelli che restano a chi ne ha già fatti (gia: {numero: id}). priorita(s, g): interesse del
    club, senza la crescita possibile. Restituisce {numero: [giovani]}."""
    posti, esito = posti_nella_classe(classe), {}
    for s in squadre:
        esito[s.numero] = inviti_dello_staff(s, classe, posti, primo_che_viene(turni, s.numero, quanti_club),
                                             lambda g: priorita(s, g) + 0.5 * g.margine, (gia or {}).get(s.numero, ()))
        for g in esito[s.numero]:
            provino(s, g)
    return esito


def punti_partite(s):
    """Conoscenza a stagione su chi ha giocato nella lega, secondo l'analista del club (LEG99)."""
    a = getattr(s, "analista", None)
    return PARTITE if a is None else PARTITE * resa(a.valori["analisi"])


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
                c.giovani.pop(gid, None)
        partite = punti_partite(s)
        for g in hanno_giocato:
            if g.id not in propri:
                c.osserva(g, partite)
        for g in s.rosa:
            c.osserva(g, 0, minimo=ROSA)


def prepara(giocatori, squadre, bacino, rnd, osserva=True):
    """Inizio carriera: errore della stima pubblica di ogni giocatore e osservatori sul bacino del draft iniziale.
    osserva=False: gli osservatori lavorano dopo, quando lo staff è stato scelto (osservatori_iniziali)."""
    for g in giocatori:
        g.z_pubblico = rnd.gauss(0, 1)
    if osserva:
        osservatori_iniziali(squadre, bacino)


def osservatori(squadre, classe, liberi, priorita=None):
    """Prima del draft: ogni club osserva la classe e i più interessanti tra gli svincolati che conosce meno.
    priorita(s, g): interesse del club per lo svincolato (predefinito: stima pubblica)."""
    for s in squadre:
        c = s.conoscenza
        for g in classe:
            incarico(s, g, CLASSE)
        interesse = (lambda g: priorita(s, g)) if priorita else pubblico
        scelti = sorted((g for g in liberi if c.livello(g) < 80), key=lambda g: -interesse(g))[:INCARICHI]
        for g in scelti:
            incarico(s, g)


def osservatori_iniziali(squadre, bacino, priorita=None):
    """Prima del draft iniziale: ogni club osserva i giocatori del bacino che ritiene più interessanti."""
    interesse = priorita or (lambda s, g: pubblico(g))
    for s in squadre:
        for g in sorted(bacino, key=lambda g: -interesse(s, g))[:INCARICHI]:
            incarico(s, g)
