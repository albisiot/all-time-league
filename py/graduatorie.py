"""La classifica di forza e la corsa al giocatore dell'anno (regole LEG154-LEG155) per gioco.py.

Escono prima del campionato e si rifanno alla fine di ogni mese, insieme ai premi (LEG147):
- classifica di forza: i club dal più forte. Prima del campionato conta solo la rosa; poi sempre di più quello che si vede
  in campo, con un peso in più per l'ultimo mese;
- corsa al giocatore dell'anno: i primi 10 con lo stesso conto del premio (LEG131), dai voti fin lì.

Draft previsto (LEG178): con le stesse uscite, e quando si conosce l'ordine vero, il primo giro del prossimo draft secondo gli
esperti. Metà conta la stima pubblica, con i loro errori, metà quello che si dice pensi il club, più i ruoli che gli mancano.

Si guardano e basta: non cambiano niente nella lega. Ogni uscita della stagione resta, così si vede chi sale e chi scende.
"""
import statistics

GOL_PER_PUNTO = 0.22        # differenza reti a partita per ogni punto di forza sopra la media della lega (misurata: 0,25)
GARE_CONVINCONO = 25        # dopo 25 partite la rosa e i risultati pesano uguale (misurata: 40; con 12 cambiava troppo)
PESO_MESE = 0.2             # nei risultati, quanto conta l'ultimo mese (da 2 a 5 partite: poche, dicono poco)
CORSA = 10                  # i posti della corsa
VOCI = 0.5                  # draft previsto: quanto contano le voci sul club; il resto è la stima pubblica
ERRORE_ANNO = 1.0           # errore degli esperti su un giovane, lo stesso per tutta la stagione
ERRORE_USCITA = 0.5         # e quello che cambia a ogni uscita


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


def draft_previsto(turni, classe, voti, voce, mancanza):
    """LEG178: per ogni turno (il club che sceglie) il giovane più probabile tra quelli rimasti: [id]. voti: {id: stima degli
    esperti}; voce(club, g): che cosa pensa il club, o None se non si sa; mancanza(club, g, presi): quanto gli serve."""
    rimasti, presi, esito = list(classe), {}, []
    for club in turni:
        if not rimasti:
            break
        def punti(g):
            v = voce(club, g)
            return (voti[g.id] if v is None else (1 - VOCI) * voti[g.id] + VOCI * v) + mancanza(club, g, presi.get(club, ()))
        g = max(rimasti, key=lambda g: (punti(g), g.id))
        rimasti.remove(g)
        presi.setdefault(club, []).append(g)
        esito.append(g.id)
    return esito


def ordine(punti):
    return sorted(range(len(punti)), key=lambda k: (-punti[k], k))


def mosse(oggi, prima):
    """{voce: posti guadagnati dall'uscita precedente} (None per chi non c'era)."""
    if prima is None:
        return {}
    dove = {x: i for i, x in enumerate(prima)}
    return {x: dove[x] - i if x in dove else None for i, x in enumerate(oggi)}
