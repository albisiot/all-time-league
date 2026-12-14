"""Direttore sportivo dei club gestiti dal computer (DEC14, regole LEG44-LEG50) per simula_draft.py.

Stesse informazioni e regole dell'utente: la difficoltà viene solo dalla qualità delle decisioni.
Tre tratti:
- orizzonte (0,2-0,8, cioè da 1 a 5 stagioni): il club valuta un giocatore con la media dei valori previsti in
  quelle stagioni (crescita media fino a 30 anni, declino per età); uno stile, non un livello di bravura;
- competenza (0-100): quanto bene usa ciò che sa. Sbaglia meno il giudizio sui giocatori e sui tecnici, bada alle
  posizioni scoperte, manda gli osservatori dove servono. Diffidenza verso le stime incerte e spazio tenuto per i
  rinnovi sono stati provati e spenti: peggioravano i club competenti;
- pazienza (1-3): stagioni di fila sotto l'obiettivo prima di cambiare tecnico; chi ha pazienza 1 lo cambia anche
  a metà stagione se è molto sotto.
Mandato al tecnico (LEG32): chi ha l'orizzonte lungo chiede minuti per i giovani; modulo e dimensione di gioco si
chiedono se secondo il direttore l'undici renderebbe di più (la stima sbaglia meno con la competenza).
La proprietà fissa un obiettivo di classifica e aggiorna la fiducia (LEG34-LEG35, LEG47): a zero il direttore è
esonerato e ne arriva uno nuovo. Tutti i valori sono da tarare (LEG50).
"""
from dataclasses import dataclass, field

LIVELLI = {"Facile": 35, "Normale": 50, "Difficile": 65, "Esperto": 80}
DISPERSIONE_COMPETENZA = 15
ORIZZONTE = (0.2, 0.8)
PAZIENZA = (1, 2, 3)
GIUDIZIO_MASSIMO = 10.0    # deviazione standard dell'errore di giudizio con competenza zero
DIFFIDENZA = 0.0           # stima ridotta di tante deviazioni standard di incertezza, con competenza 100
                           # (provato 0,5 il 07/12/2026: i competenti finivano più in basso, spento)
POSIZIONI_MINIMA = 0.5     # peso dei bonus per ruoli e posizioni scoperte con competenza zero (1 con 100)
OBIETTIVO_AMPIEZZA = 2     # obiettivo = posizione prevista ± 2
FIDUCIA_INIZIALE = 50
FIDUCIA_DENTRO = 5         # obiettivo centrato
FIDUCIA_SOPRA = (10, 3)    # sopra l'obiettivo: base + per posizione, fino a FIDUCIA_MASSIMA_PASSO
FIDUCIA_SOTTO = (10, 5)    # sotto: base + per posizione
FIDUCIA_MASSIMA_PASSO = 25
PREMIO_COPPA = (5, 2)       # LEG61: fiducia per la vittoria della coppa e per la finale persa
PREMIO_PLAYOFF = (5, 2)     # LEG129: fiducia per la vittoria dei playoff e per la finale persa
META_STAGIONE = 3          # posizioni sotto l'obiettivo a metà stagione per cambiare tecnico (pazienza 1)
SCARTO_TAGLIO = 5.0        # lo svincolato deve valere almeno tanto più del tagliato, secondo il club
TAGLI_MASSIMI = 1          # per club e sessione
RISERVA = 0.0              # quota degli aumenti dei rinnovi tenuta nel tetto, con competenza 100
                           # (provato 1 il 07/12/2026: spazio non usato, i competenti peggioravano; spento)
TECNICI_MASSIMO = 8.0      # errore nel valutare i tecnici con competenza zero (None = quello fisso delle regole)
PROIEZIONE = True          # l'orizzonte è in stagioni: il club stima la media dei valori previsti in quelle
                           # stagioni (False: peso fisso sulla crescita, che penalizzava chi costruisce)
ORIZZONTE_STAGIONI = (1, 5)  # da orizzonte 0,2 a 0,8
MANDATO_GIOVANI = 4        # stagioni di orizzonte da cui il direttore chiede più minuti ai giovani
MANDATO_ERRORE = 0.8       # errore (punti di valore dell'undici) nel prevedere l'effetto di una richiesta, competenza 0
MANDATO_SOGLIA = 0.1       # guadagno previsto minimo per chiedere un modulo o una dimensione...
MANDATO_MARGINE = 1.0      # ...più tante volte il proprio errore: chi sa di poter sbagliare chiede meno


@dataclass
class Direttore:
    orizzonte: float
    competenza: float
    pazienza: int
    fiducia: float = FIDUCIA_INIZIALE
    stagioni_sotto: int = 0
    stagioni: int = 0
    obiettivo: tuple = (1, 99)
    giudizi: dict = field(default_factory=dict)

    @property
    def quota(self):
        return self.competenza / 100

    def errore_giudizio(self, g, rnd):
        z = self.giudizi.get(g.id)
        if z is None:
            z = self.giudizi[g.id] = rnd.gauss(0, 1)
        return z * GIUDIZIO_MASSIMO * (1 - self.quota)

    def diffidenza(self, incertezza):
        return DIFFIDENZA * self.quota * incertezza

    @property
    def stagioni_orizzonte(self):
        basso, alto = ORIZZONTE_STAGIONI
        quota = (self.orizzonte - ORIZZONTE[0]) / (ORIZZONTE[1] - ORIZZONTE[0])
        return basso + round(quota * (alto - basso))

    def peso_bisogni(self):
        return POSIZIONI_MINIMA + (1 - POSIZIONI_MINIMA) * self.quota


def errore_tecnici(d, fisso):
    """Errore del direttore nel valutare un tecnico: da TECNICI_MASSIMO (competenza zero) a zero."""
    return fisso if TECNICI_MASSIMO is None else TECNICI_MASSIMO * (1 - d.quota)


def nuovo(rnd, livello, orizzonte=None):
    competenza = max(0.0, min(100.0, rnd.gauss(livello, DISPERSIONE_COMPETENZA)))
    return Direttore(orizzonte=rnd.uniform(*ORIZZONTE) if orizzonte is None else orizzonte,
                     competenza=competenza, pazienza=rnd.choice(PAZIENZA))


def fissa_obiettivi(squadre, forza_prevista):
    """LEG34: inizio stagione, intervallo di posizioni intorno alla posizione prevista."""
    ordinate = sorted(squadre, key=lambda s: -forza_prevista(s))
    n = len(squadre)
    for posto, s in enumerate(ordinate, start=1):
        s.direttore.obiettivo = (max(1, posto - OBIETTIVO_AMPIEZZA), min(n, posto + OBIETTIVO_AMPIEZZA))


def distanza(s, posizione):
    """Positiva se sotto l'obiettivo (posizioni in più), negativa se sopra, zero se dentro."""
    alto, basso = s.direttore.obiettivo
    return posizione - basso if posizione > basso else posizione - alto if posizione < alto else 0


def giudizio_proprieta(s, posizione, premio=0):
    """LEG35: aggiorna la fiducia; restituisce True se il direttore è esonerato. premio: fiducia dalla coppa
    (LEG61) e dai playoff (LEG129), aggiunta solo se il direttore resta: coppa e playoff non salvano dall'esonero."""
    d = s.direttore
    scarto = distanza(s, posizione)
    if scarto == 0:
        passo = FIDUCIA_DENTRO
    elif scarto < 0:
        passo = min(FIDUCIA_MASSIMA_PASSO, FIDUCIA_SOPRA[0] + FIDUCIA_SOPRA[1] * (-scarto))
    else:
        passo = -min(FIDUCIA_MASSIMA_PASSO, FIDUCIA_SOTTO[0] + FIDUCIA_SOTTO[1] * scarto)
    d.fiducia = max(0.0, min(100.0, d.fiducia + passo))
    if d.fiducia > 0:
        d.fiducia = min(100.0, d.fiducia + premio)
    d.stagioni += 1
    d.stagioni_sotto = d.stagioni_sotto + 1 if scarto > 0 else 0
    return d.fiducia <= 0


def cambia_tecnico_fine(s):
    """Fine stagione: tante stagioni di fila sotto l'obiettivo quanta è la pazienza."""
    return s.direttore.stagioni_sotto >= s.direttore.pazienza


def cambia_tecnico_meta(s, posizione):
    """Metà stagione (LEG33): solo i direttori impazienti, se molto sotto l'obiettivo."""
    return s.direttore.pazienza == 1 and distanza(s, posizione) >= META_STAGIONE


def riserva_rinnovi(s, stipendio_di_mercato, nei_piani):
    """Spazio nel tetto tenuto per i rinnovi dei giocatori in scadenza l'anno dopo che il club vuole tenere."""
    if s.direttore is None:
        return 0.0
    aumento = sum(max(0.0, stipendio_di_mercato(g) - g.stipendio) for g in s.rosa if g.anni == 1 and nei_piani(g, s))
    return RISERVA * s.direttore.quota * aumento


def proponi_mandato(s, squadra_motore, dati, rnd):
    """LEG32: richieste del direttore al tecnico a inizio stagione o al cambio di tecnico.
    squadra_motore: {rosa, allenatore, giovani} come la vede il motore partita."""
    import motore_partita as mp
    d = s.direttore
    rosa, allenatore, giovani = squadra_motore["rosa"], squadra_motore["allenatore"], squadra_motore["giovani"]

    def valore(m):
        return mp.valore_formazione(rosa, mp.applica_mandato(allenatore, m)[0], dati, giovani)

    errore = MANDATO_ERRORE * (1 - d.quota)
    soglia = MANDATO_SOGLIA + MANDATO_MARGINE * errore

    def previsto(m, base):
        return valore(m) - base + rnd.gauss(0, errore)

    m = mp.Mandato(giovani=d.stagioni_orizzonte >= MANDATO_GIOVANI and bool(giovani))
    base = valore(m)
    moduli = [(previsto(mp.Mandato(mod, None, m.giovani), base), mod) for mod in mp.MODULI_COMUNI
              if mod != allenatore.modulo]
    guadagno, modulo = max(moduli)
    if guadagno > soglia:
        m.modulo = modulo
        base = valore(m)
    dimensioni = [(previsto(mp.Mandato(m.modulo, (dim, verso), m.giovani), base), (dim, verso))
                  for dim in mp.DIM_FILOSOFIA for verso in (1, -1)]
    guadagno, dimensione = max(dimensioni)
    if guadagno > soglia:
        m.dimensione = dimensione
    return m
