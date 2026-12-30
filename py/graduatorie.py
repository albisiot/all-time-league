"""La classifica di forza e la corsa al giocatore dell'anno (regole LEG154-LEG155) per gioco.py.

Escono prima del campionato e si rifanno alla fine di ogni mese, insieme ai premi (LEG147):
- classifica di forza: i club dal più forte. Prima del campionato conta solo la rosa; poi sempre di più quello che si vede
  in campo, con un peso in più per l'ultimo mese;
- corsa al giocatore dell'anno: i primi 10 con lo stesso conto del premio (LEG131), dai voti fin lì.

Si guardano e basta: non cambiano niente nella lega. Ogni uscita della stagione resta, così si vede chi sale e chi scende.
"""
import statistics

GOL_PER_PUNTO = 0.22        # differenza reti a partita per ogni punto di forza sopra la media della lega (misurata: 0,25)
GARE_CONVINCONO = 25        # dopo 25 partite la rosa e i risultati pesano uguale (misurata: 40; con 12 cambiava troppo)
PESO_MESE = 0.2             # nei risultati, quanto conta l'ultimo mese (da 2 a 5 partite: poche, dicono poco)
CORSA = 10                  # i posti della corsa


def punti_forza(rose, differenza, giocate, prima=None):
    """LEG154: [differenza reti a partita che ci si aspetta contro una squadra media] per ogni club. rose: la forza della
    rosa di oggi; differenza, giocate: del campionato fin qui; prima: (differenza, giocate) all'uscita precedente."""
    media = statistics.fmean(rose)
    esito = []
    for k, forza in enumerate(rose):
        attesa, n = GOL_PER_PUNTO * (forza - media), giocate[k]
        if not n:
            esito.append(attesa)
            continue
        tutte = mese = differenza[k] / n
        if prima and n > prima[1][k]:
            mese = (differenza[k] - prima[0][k]) / (n - prima[1][k])
        campo = (1 - PESO_MESE) * tutte + PESO_MESE * mese
        peso = n / (n + GARE_CONVINCONO)
        esito.append((1 - peso) * attesa + peso * campo)
    return esito


def ordine(punti):
    return sorted(range(len(punti)), key=lambda k: (-punti[k], k))


def mosse(oggi, prima):
    """{voce: posti guadagnati dall'uscita precedente} (None per chi non c'era)."""
    if prima is None:
        return {}
    dove = {x: i for i, x in enumerate(prima)}
    return {x: dove[x] - i if x in dove else None for i, x in enumerate(oggi)}
