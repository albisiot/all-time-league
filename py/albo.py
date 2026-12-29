"""Premi del mese e Hall of Fame (LEG147-LEG148).

- Premi del mese (LEG147): giocatore del mese (voto medio più alto tra chi ha giocato quasi sempre) e tecnico del mese (chi
  ha fatto più punti di quelli che ci si aspettava dal suo posto previsto).
- Hall of Fame (LEG148): entra chi si ritira con almeno 4 stagioni e abbastanza punti, contati da premi, titoli, coppe e
  rendimento di ogni stagione.
"""
import statistics

GIORNATE_MESE = 2             # sotto, il mese si unisce al successivo
QUOTA_MESE = 0.7              # partite del mese da giocare per il premio

STAGIONI_MINIME = 4
SOGLIA = 30.0
PUNTI_PREMI = {"Giocatore dell'anno": 8.0, "Capocannoniere": 4.0, "Miglior portiere": 4.0, "Miglior difensore": 4.0,
               "Miglior assistman": 3.0, "Squadra della stagione": 2.5, "Rivelazione dell'anno": 1.5,
               "Miglior giovane": 1.5, "Giocatore del mese": 0.5}
PUNTI_TITOLO, PUNTI_COPPA = 3.0, 1.5
VOTO_BASE, PUNTI_VOTO = 6.4, 6.0     # punti per ogni voto medio sopra la base, a stagione intera
PRESENZE_PIENE = 30.0


def giocatore_del_mese(prima, giocatori, giornate):
    """prima: {id: [voti contati, gol, assist]} a inizio mese. Restituisce (id, voto, presenze, gol, assist) o None."""
    minimo, scelti = max(2, round(QUOTA_MESE * giornate)), []
    for gid, p in giocatori.items():
        n, gol, assist = prima.get(gid, (0, 0, 0))
        voti = p["voti"][n:]
        if len(voti) >= minimo and p.get("squadra") is not None:
            scelti.append((round(statistics.fmean(voti), 2), p["gol"] - gol, p["assist"] - assist, len(voti), gid))
    if not scelti:
        return None
    voto, gol, assist, presenze, gid = max(scelti)
    return gid, voto, presenze, gol, assist


def tecnico_del_mese(punti, giocate, previsti):
    """punti e partite del mese per club, posto previsto a inizio stagione. Restituisce il club o None."""
    n = max(2, len(previsti))
    voci = [(punti[i] / giocate[i] - (2.0 - 1.3 * (previsti[i] - 1) / (n - 1)), punti[i], i)
            for i in previsti if giocate.get(i)]
    return max(voci)[2] if voci else None


def punti(righe, premi, titoli, coppe):
    """righe: [stagione, squadra, presenze, minuti, gol, assist, voto]; premi: nomi dei premi vinti."""
    totale = sum(PUNTI_PREMI.get(x, 0.0) for x in premi) + PUNTI_TITOLO * titoli + PUNTI_COPPA * coppe
    for _, _, presenze, _, _, _, voto in righe:
        if voto is not None:
            totale += PUNTI_VOTO * max(0.0, voto - VOTO_BASE) * min(1.0, presenze / PRESENZE_PIENE)
    return round(totale, 1)
