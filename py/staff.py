"""Staff dei club: medico e preparatore atletico (LEG84-LEG86), capo osservatore e analista (LEG96-LEG99).

Medico: riabilitazione (durata degli infortuni) e diagnosi (stima della durata e rischio di ricaduta).
Preparatore: carichi e prevenzione, combinato con la preparazione fisica del tecnico (il migliore conta il 70%).
Capo osservatore: valutazione attuale (punti di conoscenza per incarico), valutazione dello sviluppo (incertezza dei
giovani) e un reparto di specialità. Analista: analisi dei dati (conoscenza dalle partite, rapporto nel gioco).
Gli effetti medici sono nel motore (motore_partita.preparazione, nuovo_infortunio), quelli di osservatore e analista
in conoscenza.py; qui ci sono le persone e il mercato.

Medici e preparatori sono generati: niente stipendi né contratti, come per i tecnici (LEG22, LEG30). Il mercato
ha circa una volta e mezza i club per ruolo; ogni estate si ritira chi ha raggiunto la sua età di ritiro e ne
entrano di nuovi. I club del computer cambiano solo se tra i liberi c'è qualcuno chiaramente migliore, valutato
con l'errore di giudizio del direttore (LEG42).

Le scelte usano un generatore a parte (caso), così lo staff non sposta il resto della carriera.
"""
from dataclasses import dataclass, field

import cassa as cassa_

RUOLI = ("medico", "preparatore", "osservatore", "analista")
MEDICI = ("medico", "preparatore")
CONOSCENZA = ("osservatore", "analista")
COMPETENZE = {"medico": ("riab", "diag"), "preparatore": ("prev",), "osservatore": ("attuale", "sviluppo"),
              "analista": ("analisi",)}
NOMI_COMPETENZE = {"riab": "Riabilitazione", "diag": "Diagnosi", "prev": "Carichi e prevenzione",
                   "attuale": "Valutazione attuale", "sviluppo": "Valutazione dello sviluppo",
                   "analisi": "Analisi dei dati"}
NOMI_RUOLI = {"medico": "Medico", "preparatore": "Preparatore atletico", "osservatore": "Capo osservatore",
              "analista": "Analista"}
REPARTI = ("Portiere", "Difensore", "Centrocampista", "Attaccante")   # specialità dell'osservatore (LEG96)
NOMI_REPARTI = {"Portiere": "portieri", "Difensore": "difesa", "Centrocampista": "centrocampo",
                "Attaccante": "attacco"}
PER_CLUB = 1.5             # persone nel mercato per club e per ruolo (occupate più libere)
VALORE = (55.0, 13.0, 8.0)  # media, scarto tra persone, scarto tra le competenze della stessa persona
LIMITI = (15, 95)
ETA_INIZIALE = (32, 65)
ETA_INGRESSO = (30, 50, 38)  # nuovi ingressi: età triangolare (minimo, massimo, moda)
RITIRO = (65, 72)
ERRORE = (12.0, 6.0)       # errore di giudizio: direttore con competenza zero; club senza direttore
CAMBIO = 10.0              # i club del computer cambiano solo per almeno tanti punti stimati in più

NOMI = ("Adrián", "Alberto", "Aleksandr", "Alessandro", "Anders", "András", "Andrea", "António", "Bruno", "Carlos",
        "Christian", "Claudio", "Dario", "Daniel", "David", "Diego", "Dmitri", "Emil", "Enrico", "Erik", "Fabio",
        "Felipe", "Filippo", "Francesco", "Frank", "Gábor", "Georg", "Gianluca", "Giorgio", "Guillaume", "Hans",
        "Henrik", "Hugo", "Ivan", "Jakub", "Jan", "Javier", "Jean", "Jens", "João", "Jorge", "José", "Julien", "Karel",
        "Klaus", "Lars", "Laurent", "Leonardo", "Lorenzo", "Luca", "Luis", "Marco", "Marek", "Mario", "Martin",
        "Massimo", "Matteo", "Michael", "Miguel", "Mikkel", "Nicola", "Niklas", "Olivier", "Paolo", "Patrick", "Paul",
        "Pedro", "Peter", "Philippe", "Pierre", "Piotr", "Rafael", "Raúl", "Ricardo", "Roberto", "Rui", "Sergio",
        "Simone", "Stefan", "Stefano", "Sven", "Thomas", "Tomás", "Vincenzo", "Walter", "Yannick")
COGNOMI = ("Almeida", "Andersen", "Bauer", "Benedetti", "Bernard", "Bianchi", "Brandt", "Carvalho", "Castro",
           "Conti", "Costa", "De Luca", "Dubois", "Dvořák", "Eriksson", "Esposito", "Fabbri", "Fernández", "Ferrari",
           "Fischer", "Fontana", "Galli", "García", "Gomes", "Greco", "Hansen", "Hartmann", "Horváth", "Jansen",
           "Jensen", "Keller", "Kovács", "Kowalski", "Krause", "Lambert", "Larsen", "Leclerc", "Lombardi", "López",
           "Lorenz", "Mancini", "Marchetti", "Marino", "Martín", "Martini", "Meyer", "Molina", "Moreau", "Moretti",
           "Navarro", "Neumann", "Nielsen", "Nowak", "Novák", "Olsen", "Pellegrini", "Pereira", "Petrov", "Raimondi",
           "Ramos", "Ricci", "Rinaldi", "Rizzo", "Romano", "Rossi", "Russo", "Santos", "Schmidt", "Schneider",
           "Serra", "Silva", "Sousa", "Svoboda", "Testa", "Vidal", "Villa", "Vitale", "Vogel", "Wagner", "Weber",
           "Wiśniewski", "Zanetti", "Zimmermann")


@dataclass
class Persona:
    id: str
    nome: str
    ruolo: str             # "medico" o "preparatore"
    eta: int
    valori: dict           # {"riab", "diag"} per il medico, {"prev"} per il preparatore
    ritiro: int            # età in cui lascia
    stato: str = "libero"  # libero, squadra, ritirato
    squadra: int = None
    specialita: str = None  # osservatore: reparto che conosce meglio (LEG96)

    @property
    def indice(self):
        return sum(self.valori.values()) / len(self.valori)


@dataclass
class Mercato:
    persone: list = field(default_factory=list)
    contatore: int = 0

    def liberi(self, ruolo):
        return [p for p in self.persone if p.stato == "libero" and p.ruolo == ruolo]

    def per_id(self, id_):
        return next((p for p in self.persone if p.id == id_), None)


def _limita(x):
    return round(max(LIMITI[0], min(LIMITI[1], x)))


def nuova(mercato, ruolo, eta, caso):
    mercato.contatore += 1
    base = caso.gauss(VALORE[0], VALORE[1])
    valori = {k: _limita(base + (caso.gauss(0, VALORE[2]) if len(COMPETENZE[ruolo]) > 1 else 0.0))
              for k in COMPETENZE[ruolo]}
    p = Persona(id=f"ST{mercato.contatore:04d}", nome=f"{caso.choice(NOMI)} {caso.choice(COGNOMI)}", ruolo=ruolo,
                eta=eta, valori=valori, ritiro=caso.randint(*RITIRO))
    if ruolo == "osservatore":
        p.specialita = caso.choice(REPARTI)
    mercato.persone.append(p)
    return p


def crea(n_club, caso, ruoli=RUOLI, m=None):
    """Mercato iniziale: PER_CLUB persone per club e per ruolo, con età uniformi (i ritiri si distribuiscono).
    m: mercato esistente a cui aggiungere i ruoli (salvataggi di prima di osservatore e analista)."""
    m = m or Mercato()
    for ruolo in ruoli:
        for _ in range(round(PER_CLUB * n_club)):
            nuova(m, ruolo, caso.randint(*ETA_INIZIALE), caso)
    return m


def errore(s):
    d = getattr(s, "direttore", None)
    return ERRORE[1] if d is None else ERRORE[0] * (1 - d.quota)


def stimato(s, p, caso):
    """Valore di una persona come lo vede il club: indice più l'errore di giudizio del direttore."""
    return p.indice + caso.gauss(0, errore(s))


def attuale(s, ruolo):
    return getattr(s, ruolo, None)


def prendi(s, p, anni=None):
    """La persona p entra nel club s con un contratto (LEG113); chi c'era torna libero e, se il suo contratto non è
    scaduto, il club paga metà degli stipendi che restano."""
    vecchio = attuale(s, p.ruolo)
    if vecchio is not None:
        if getattr(vecchio, "anni", 0) > 0:
            cassa_.esci(s, vecchio, f"Uscita anticipata di {vecchio.nome}")
        vecchio.stato, vecchio.squadra = "libero", None
        setattr(s, p.ruolo, None)
    p.stato, p.squadra = "squadra", s.numero
    setattr(s, p.ruolo, p)
    cassa_.firma(s, p, cassa_.DURATA_IA if anni is None else anni)
    return vecchio


def lascia(s, ruolo):
    """Il contratto è scaduto e il club non rinnova: la persona torna libera senza costi."""
    p = attuale(s, ruolo)
    if p is not None:
        p.stato, p.squadra = "libero", None
        setattr(s, ruolo, None)


def scegli(s, mercato, caso, ruoli=RUOLI):
    """Il club prende il migliore libero per ogni ruolo secondo la sua valutazione (scelta iniziale o posto vuoto);
    con la cassa tra quelli che può pagare, confrontando valore stimato e stipendio (LEG113)."""
    for ruolo in ruoli:
        liberi = [p for p in mercato.liberi(ruolo) if cassa_.accessibile(s, p)]
        if liberi:
            prendi(s, max(liberi, key=lambda p: cassa_.utilita_staff(s, p, stimato(s, p, caso))))


def iniziali(squadre_in_ordine, mercato, caso, ruoli=RUOLI):
    for s in squadre_in_ordine:
        scegli(s, mercato, caso, ruoli)


def ruoli_presenti(mercato):
    """I ruoli che esistono in questo mercato (in ordine)."""
    presenti = {p.ruolo for p in mercato.persone}
    return tuple(r for r in RUOLI if r in presenti)


def fine_stagione(squadre, classifica, mercato, caso, utente=None, ruoli=None):
    """LEG86: età, ritiri, nuovi ingressi, cambi dei club del computer. Restituisce gli eventi per le notizie:
    [(tipo, numero del club, ruolo, uscito, entrato)] con tipo "ritiro" o "cambio"."""
    ruoli = ruoli or ruoli_presenti(mercato)
    eventi = []
    for p in mercato.persone:
        if p.stato == "ritirato":
            continue
        p.eta += 1
        if p.eta >= p.ritiro:
            if p.squadra is not None:
                s = next(x for x in squadre if x.numero == p.squadra)
                setattr(s, p.ruolo, None)
                eventi.append(("ritiro", s.numero, p.ruolo, p, None))
            p.stato, p.squadra = "ritirato", None
    mercato.persone = [p for p in mercato.persone if p.stato != "ritirato" or p.squadra is not None]
    for ruolo in ruoli:
        attivi = sum(1 for p in mercato.persone if p.ruolo == ruolo and p.stato != "ritirato")
        for _ in range(max(0, round(PER_CLUB * len(squadre)) - attivi)):
            nuova(mercato, ruolo, round(caso.triangular(*ETA_INGRESSO)), caso)
    for s in classifica[::-1]:   # chi è andato peggio sceglie prima, come per i tecnici
        if s.numero == utente:
            continue
        for ruolo in ruoli:
            vecchio = attuale(s, ruolo)
            if vecchio is not None and getattr(vecchio, "anni", 1) <= 0:   # LEG113: scaduto, rinnovo o libero
                if cassa_.accessibile(s, vecchio):
                    stima_vecchio = cassa_.utilita_staff(s, vecchio, stimato(s, vecchio, caso))
                    liberi = [p for p in mercato.liberi(ruolo) if cassa_.accessibile(s, p)]
                    migliore = max(liberi, key=lambda p: cassa_.utilita_staff(s, p, stimato(s, p, caso)), default=None)
                    if migliore is None or cassa_.utilita_staff(s, migliore, stimato(s, migliore, caso))                             <= stima_vecchio + CAMBIO:
                        cassa_.rinnova(s, vecchio)
                        continue
                lascia(s, ruolo)
                vecchio = None
            liberi = [p for p in mercato.liberi(ruolo) if cassa_.accessibile(s, p)]
            if not liberi:
                continue
            migliore = max(liberi, key=lambda p: cassa_.utilita_staff(s, p, stimato(s, p, caso)))
            if vecchio is None:
                prendi(s, migliore)
                for i, e in enumerate(eventi):
                    if e[0] == "ritiro" and e[1] == s.numero and e[2] == ruolo:
                        eventi[i] = ("ritiro", s.numero, ruolo, e[3], migliore)
            elif (cassa_.utilita_staff(s, migliore, stimato(s, migliore, caso))
                  > cassa_.utilita_staff(s, vecchio, stimato(s, vecchio, caso)) + CAMBIO
                  + cassa_.PREZZO_STAFF * cassa_.costo_uscita(s, vecchio) / cassa_.SCALA) and cassa_.puo_uscire(s, vecchio):
                prendi(s, migliore)
                eventi.append(("cambio", s.numero, ruolo, vecchio, migliore))
    return eventi


def profilo(s):
    """Valori per il motore: {"prep", "riab", "diag"}; None senza staff (motore come prima della LEG84)."""
    m, p = attuale(s, "medico"), attuale(s, "preparatore")
    if m is None and p is None:
        return None
    return {"prep": p.valori["prev"] if p else None,
            "riab": m.valori["riab"] if m else None, "diag": m.valori["diag"] if m else None}


def indice_club(s):
    """Media dei tre valori dello staff del club (per le statistiche)."""
    pr = profilo(s)
    valori = [v for v in (pr or {}).values() if v is not None]
    return sum(valori) / len(valori) if valori else None
