"""Date della stagione (LEG146): il campionato nel weekend, la coppa di mercoledì, i playoff a giugno.

Il motore conta giornate e settimane; qui ogni giornata prende una data per l'app e per i premi del mese. Il campionato va
da agosto a fine maggio; con tante squadre alcune giornate diventano turni infrasettimanali, mai nelle settimane di coppa.
"""
import datetime as dt

ANNO = 2026     # la prima stagione comincia nell'agosto di quest'anno (solo per i giorni della settimana)
MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
        "novembre", "dicembre")


def _domenica(giorno):
    """La prima domenica da quel giorno in poi."""
    return giorno + dt.timedelta(days=(6 - giorno.weekday()) % 7)


def _infrasettimanali(giornate, vietate, quante):
    """Le giornate (da 1) da giocare di mercoledì: distribuite, mai due di fila, mai accanto alla coppa."""
    libere = [k for k in range(3, giornate) if k not in vietate and k - 1 not in vietate]
    scelte = set()
    for i in range(quante):
        meta = 2 + (i + 0.5) * (giornate - 2) / quante
        for k in sorted(libere, key=lambda k: abs(k - meta)):
            if not scelte & {k - 1, k, k + 1}:
                scelte.add(k)
                break
    return scelte


def date(stagione, giornate, coppa=(), playoff=0):
    """{"giornate": [data], "coppa": [data], "playoff": [data]} in formato ISO. coppa: giornate dopo le quali si gioca
    ogni turno (in settimana); playoff: quante giornate di playoff."""
    anno = ANNO + stagione - 1
    inizio, fine = _domenica(dt.date(anno, 8, 20)), dt.date(anno + 1, 5, 31)
    settimane = (fine - inizio).days // 7 + 1
    if giornate > settimane:
        inizio = _domenica(dt.date(anno, 8, 6))
        settimane = (fine - inizio).days // 7 + 1
    mercoledi = _infrasettimanali(giornate, set(coppa), max(0, giornate - settimane))
    domeniche = giornate - len(mercoledi)
    passo = settimane / domeniche if domeniche < settimane else 1.0
    uscite, k = [], -1
    for n in range(1, giornate + 1):
        if n in mercoledi:
            uscite.append(uscite[-1] + dt.timedelta(days=3))
            continue
        k += 1
        uscite.append(inizio + dt.timedelta(weeks=int(k * passo)))
    turni = [uscite[n - 1] + dt.timedelta(days=3) for n in coppa if n <= giornate]
    finali, giorno = [], uscite[-1] if uscite else fine
    for i in range(playoff):
        giorno += dt.timedelta(days=(3 if i % 2 == 0 else 4) if i < playoff - 1 else 7)
        finali.append(giorno)
    return {"giornate": [d.isoformat() for d in uscite], "coppa": [d.isoformat() for d in turni],
            "playoff": [d.isoformat() for d in finali]}


def mese(data):
    return MESI[int(data[5:7]) - 1]
