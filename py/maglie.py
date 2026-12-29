"""Numeri di maglia (LEG149): ogni giocatore ha i suoi numeri preferiti, secondo la posizione, e nel club tiene quello che
gli tocca finché resta. Due compagni non hanno mai lo stesso numero; il numero dipende solo dal seme della carriera."""
from spogliatoio import caso

PREFERITI = {"POR": (1, 12, 22), "DC": (4, 5, 6, 13, 15), "TER": (2, 3, 23, 27), "MED": (4, 8, 6, 16, 21),
             "CC": (8, 6, 16, 14, 20), "TRQ": (10, 20, 18, 21), "ALA": (7, 11, 17, 19), "ATT": (9, 10, 11, 18, 19)}
ALTI = tuple(range(24, 100))


def suoi(seme, gid, posizione):
    """I numeri che vorrebbe, in ordine: quelli del suo ruolo mescolati (i primi più spesso) e poi numeri alti."""
    rnd = caso(seme, "maglia", gid)
    voci = list(PREFERITI.get(posizione, (14, 15, 16)))
    ordine = sorted(voci, key=lambda n: voci.index(n) + rnd.uniform(0, 2.5))
    return ordine + rnd.sample(ALTI, 12)


def assegna(attuali, rosa, seme):
    """{id: numero} della rosa: chi l'ha già lo tiene; gli altri scelgono in ordine di valore."""
    ids = {g.id for g in rosa}
    fatti = {gid: n for gid, n in (attuali or {}).items() if gid in ids}
    presi = set(fatti.values())
    for g in sorted((g for g in rosa if g.id not in fatti), key=lambda g: (-g.valore, g.id)):
        n = next((n for n in suoi(seme, g.id, g.posizione) if n not in presi), None)
        if n is None:
            n = next(n for n in range(2, 100) if n not in presi)
        fatti[g.id] = n
        presi.add(n)
    return fatti
