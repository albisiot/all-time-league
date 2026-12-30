"""Tattica partita per partita (LEG116-LEG120): piano partita del tecnico, priorità della partita, morale della
squadra e discorsi alla squadra.

- Piano partita (LEG116): prima di ogni partita il tecnico stima la differenza di forza (con un errore che scende con
  l'analisi dell'avversario, ALL020) e sceglie un approccio prudente, equilibrato o propositivo. L'approccio sposta
  attacco e difesa per tutta la partita; una parte del vantaggio di analisi e piano partita (ALL020, ALL021) dipende
  dall'aver scelto l'approccio giusto per la differenza vera.
- Priorità (LEG117): massima, normale o turnover; cambia la soglia di riposo e, con il turnover, i minuti ai giovani.
- Morale (LEG118): da 0 a 100, riparte da 60 a ogni stagione; si muove con il risultato rispetto all'atteso e torna
  piano verso 60. Vale per tutti i giocatori in campo da -0,4 a +0,3 punti.
- Discorsi (LEG119): uno per girone, tre toni; l'effetto dipende dal morale e dalla posizione rispetto all'obiettivo,
  si moltiplica per la comunicazione del tecnico (ALL025) e ha una parte di caso (ALL024).

Il motore (motore_partita.py) chiama questo modulo dal Campionato; i club del computer scelgono priorità e discorsi
secondo la competenza del loro direttore (LEG45), l'utente dal gioco (gioco.py).
"""
from __future__ import annotations

import math

ATTIVA = True                 # False: prove senza tattica (nessun approccio, priorità sempre normale, niente morale)
DISCORSI_COMPUTER = True      # False: prove con i club del computer che non parlano alla squadra
PRIORITA_COMPUTER = True      # False: prove con i club del computer sempre a priorità normale
FORZA_PRIORITA = {}           # prove: {nome della squadra: priorità imposta in campionato e in coppa}

# ------------------------------------------------------------------ piano partita (LEG116)
APPROCCI = ("prudente", "equilibrato", "propositivo")
SPINTA = 0.10                 # logit: prudente -attacco +difesa, propositivo il contrario
SOGLIA_APPROCCIO = 1.5        # punti di differenza oltre i quali conviene uscire dall'equilibrio
ERRORE_STIMA = 2.0            # deviazione dell'errore della stima: x(1,3 - analisi/100), da 0,8 (90) a 1,6 (50)
GUADAGNO = 0.075              # logit tra approccio giusto e sbagliato, con analisi e piano 70 (cresce con la media)
P_GIUSTO = 0.79               # quota media di approcci giusti nella lega (misurata): il guadagno è centrato qui
CASA_PUNTI = 0.08 / 0.07      # vantaggio del campo in punti di formazione (CASA / K del motore)

# ------------------------------------------------------------------ priorità (LEG117)
PRIORITA = ("massima", "normale", "turnover")
SOGLIA_MASSIMA = 80.0         # riposo solo sotto questa condizione
SOGLIA_TURNOVER = 97.0        # riposo già sotto questa condizione
GIOVANI_TURNOVER = 6.0        # punti di vantaggio nella scelta per i giovani (come il mandato accettato, LEG32)

# ------------------------------------------------------------------ morale (LEG118)
MORALE_INIZIO = 60.0
MORALE_LIMITI = (20.0, 90.0)
MORALE_PASSO = 6.0            # punti di morale per punto in classifica sopra o sotto l'atteso
MORALE_RITORNO = 0.10         # quota della distanza da 60 recuperata ogni settimana
MORALE_EFFETTO = (-0.4, 0.3)  # punti a tutti i giocatori in campo con il morale al minimo e al massimo
ATTESO = (1.36, 0.15)         # punti attesi a differenza zero e per punto di differenza (misurati)

# ------------------------------------------------------------------ discorsi (LEG119)
TONI = ("incoraggia", "pretendi", "togli_pressione")
NOMI_TONI = {"incoraggia": "Incoraggia", "pretendi": "Pretendi di più", "togli_pressione": "Togli pressione"}
CASO_DISCORSO = 3.0           # deviazione della parte di caso, in punti di morale
VOLATA = 8                    # ultime giornate in cui togliere pressione aiuta chi è vicino al limite dell'obiettivo


def classe(diff):
    """Approccio giusto per una differenza di forza (positiva: la propria squadra è più forte)."""
    if diff <= -SOGLIA_APPROCCIO:
        return "prudente"
    if diff >= SOGLIA_APPROCCIO:
        return "propositivo"
    return "equilibrato"


# ------------------------------------------------------------------ marcatura a uomo (LEG173)
# L'utente può far marcare a uomo il giocatore più pericoloso di un avversario: perde una parte di quanto vale più dei
# compagni, il marcatore gioca per lui e perde un po'. Conviene contro chi dipende da un giocatore solo: provata il
# 30/12/2026, sotto 11 punti di scarto ci si rimette un po', sopra ci si guadagna, in media zero.
MARCATI = ("MED", "CC", "TRQ", "ALA", "ATT")   # posti di chi si può marcare
MARCATORI = ("MED", "DC", "TER", "CC")         # posti di chi marca
MARCA_QUOTA, MARCA_MASSIMO, MARCA_COSTO = 0.35, 6.0, 5.0


def marcatura(noi, loro):
    """noi, loro: [(id, posto, valore)] dei due undici. Restituisce {uomo, scarto, toglie, marcatore, costa}, o None."""
    di_movimento = [v for _, p, v in loro if p != "POR"]
    pericolosi = [(v, i) for i, p, v in loro if p in MARCATI]
    marcatori = [(v, i) for i, p, v in noi if p in MARCATORI]
    if not pericolosi or not marcatori:
        return None
    v, uomo = max(pericolosi)
    scarto = v - (sum(di_movimento) - v) / (len(di_movimento) - 1)
    return {"uomo": uomo, "scarto": scarto, "toglie": min(MARCA_MASSIMO, MARCA_QUOTA * max(0.0, scarto)),
            "marcatore": max(marcatori)[1], "costa": MARCA_COSTO}


# ------------------------------------------------------------------ chi calcia (LEG174) e finali di gara (LEG175)
# Li sceglie solo l'utente, per il suo club: per gli altri, e per chi non dice niente, decide il tecnico.
CALCI = {"rigori": "CAL050", "punizioni": "CAL049"}   # chi calcia: la capacità che conta
# Finali: logit in più in attacco e in difesa. In parità si moltiplicano per la prudenza del motore (PAREGGIO, meno nei
# supplementari). None = come fa il tecnico. Tarati il 30/12/2026: tra squadre pari valgono quanto il tecnico (entro
# 0,03 punti a partita); chi è più forte guadagna qualcosa a giocarsela, chi è più debole a difendersi, e cambia la differenza reti.
FINALI = {"sotto": {None: (0.12, -0.08), "avanti": (0.35, -0.45), "ordine": (0.0, 0.10)},       # dal 60' se si perde
          "sopra": {None: (-0.12, 0.15), "gioca": (0.20, 0.13), "chiudi": (-0.50, 0.24)},       # dal 70' se si vince
          "pari": {None: (-1.0, 1.0), "vinci": (0.0, 0.0), "tieni": (-5 / 3, 5 / 3)}}            # dal 72' in parità


def finale(scelte, quando):
    voci = FINALI[quando]
    return voci.get(scelte.get(quando), voci[None])


def errore_stima(allenatore):
    return ERRORE_STIMA * (1.3 - allenatore.comp["analisi"] / 100)


def piano_partita(allenatore, diff_vera, rnd, scelto=None):
    """Approccio scelto, se è quello giusto, variazione del vantaggio del tecnico (logit) e spinta (logit). scelto:
    l'approccio deciso dall'utente per questo avversario (LEG173), al posto di quello del tecnico."""
    stima = diff_vera + rnd.gauss(0.0, errore_stima(allenatore))
    approccio = scelto if scelto in APPROCCI else classe(stima)
    giusto = approccio == classe(diff_vera)
    c = allenatore.comp
    guadagno = GUADAGNO * (c["analisi"] + c["piano"]) / 140
    bonus = guadagno * ((1.0 if giusto else 0.0) - P_GIUSTO)
    spinta = {"prudente": -SPINTA, "equilibrato": 0.0, "propositivo": SPINTA}[approccio]
    return {"approccio": approccio, "giusto": giusto, "bonus": bonus, "spinta": spinta, "stima": stima}


# ------------------------------------------------------------------ morale
def effetto_morale(morale):
    """Punti a tutti i giocatori in campo: zero a 60, -0,4 a 20, +0,3 a 90."""
    basso, alto = MORALE_LIMITI
    if morale < MORALE_INIZIO:
        return MORALE_EFFETTO[0] * (MORALE_INIZIO - morale) / (MORALE_INIZIO - basso)
    return MORALE_EFFETTO[1] * (morale - MORALE_INIZIO) / (alto - MORALE_INIZIO)


def punti_attesi(diff):
    """Punti attesi in una partita con questa differenza di forza (campo compreso)."""
    return max(0.15, min(2.75, ATTESO[0] + ATTESO[1] * diff))


def limita(m):
    return max(MORALE_LIMITI[0], min(MORALE_LIMITI[1], m))


# ------------------------------------------------------------------ discorsi
def effetto_tono(tono, morale, distanza, mancano, vicino):
    """Effetto di base sul morale. distanza: posizioni sotto l'obiettivo (positiva), sopra (negativa), zero dentro.
    mancano: giornate di campionato che restano. vicino: la squadra è a una posizione o meno dal limite."""
    if tono == "incoraggia":
        return 8.0 if morale < 50 else 3.0
    if tono == "pretendi":
        if morale < 35 or distanza <= 0:
            return -8.0
        return 10.0 if 40 <= morale <= 70 else 0.0
    if tono == "togli_pressione":
        return 6.0 if (morale < 40 or (mancano <= VOLATA and vicino)) else -3.0
    raise ValueError("Tono sconosciuto")


def moltiplicatore(allenatore):
    """Comunicazione del tecnico (ALL025): da 0,7 a 1,3 volte."""
    return 0.7 + 0.6 * allenatore.comp["comunicazione"] / 100


def tono_migliore(morale, distanza, mancano, vicino):
    return max(TONI, key=lambda t: effetto_tono(t, morale, distanza, mancano, vicino))


def racconto(tono, delta):
    nome = NOMI_TONI[tono]
    if delta >= 7:
        esito = "la squadra ha risposto con entusiasmo"
    elif delta >= 2:
        esito = "la squadra ha recepito il messaggio"
    elif delta > -2:
        esito = "il discorso è scivolato via senza grandi effetti"
    elif delta > -6:
        esito = "lo spogliatoio non ha gradito"
    else:
        esito = "il discorso ha creato malumore nello spogliatoio"
    return f"Discorso alla squadra ({nome.lower()}): {esito}"


class StatoTattica:
    """Stato della stagione: morale di ogni squadra, discorsi fatti per girone, ultimi approcci e conteggi."""

    def __init__(self, n):
        self.morale = [MORALE_INIZIO] * n
        self.motivo = [""] * n            # ultimo cambiamento del morale, per l'app
        self.discorsi = {}                # (i, girone) -> (tono, delta)
        self.approcci = {}                # i -> ultimo piano partita
        self.conteggi = {"partite": 0, "giusti": 0, "approcci": dict.fromkeys(APPROCCI, 0),
                         "priorita": dict.fromkeys(PRIORITA, 0), "discorsi": 0, "discorsi_delta": 0.0,
                         "discorsi_toni": dict.fromkeys(TONI, 0)}

    def dopo_partita(self, i, punti, diff, nome_avversario="", peso=1.0):
        """peso: quanto conta la partita (LEG142: più di 1 nei derby)."""
        scarto = punti - punti_attesi(diff)
        delta = MORALE_PASSO * scarto * peso
        self.morale[i] = limita(self.morale[i] + delta)
        if abs(delta) >= 3:
            esito = {3: "vittoria", 1: "pareggio", 0: "sconfitta"}[punti]
            verso = "sale" if delta > 0 else "scende"
            atteso = "oltre le attese" if delta > 0 else "sotto le attese"
            self.motivo[i] = f"{esito.capitalize()} {atteso}{' con ' + nome_avversario if nome_avversario else ''}: il morale {verso}."

    def settimana(self):
        self.morale = [m + MORALE_RITORNO * (MORALE_INIZIO - m) for m in self.morale]

    def parla(self, i, girone, tono, allenatore, distanza, mancano, vicino, rnd):
        """Discorso alla squadra i. Restituisce (variazione del morale, racconto)."""
        if (i, girone) in self.discorsi:
            raise ValueError("In questo girone hai già parlato alla squadra")
        base = effetto_tono(tono, self.morale[i], distanza, mancano, vicino)
        delta = base * moltiplicatore(allenatore) + rnd.gauss(0.0, CASO_DISCORSO)
        self.morale[i] = limita(self.morale[i] + delta)
        self.discorsi[(i, girone)] = (tono, delta)
        testo = racconto(tono, delta)
        self.motivo[i] = testo + "."
        k = self.conteggi
        k["discorsi"] += 1
        k["discorsi_delta"] += delta
        k["discorsi_toni"][tono] += 1
        return delta, testo


def tono_computer(competenza, morale, distanza, mancano, vicino, rnd):
    """Il direttore del computer sceglie il tono giusto con probabilità pari alla competenza, altrimenti a caso."""
    if rnd.random() < competenza / 100:
        return tono_migliore(morale, distanza, mancano, vicino)
    return rnd.choice(TONI)


def vuole_parlare(morale, distanza, mancano, vicino, ultime_del_girone):
    """Il computer parla quando un tono promette molto, o comunque nelle ultime giornate del girone."""
    migliore = max(effetto_tono(t, morale, distanza, mancano, vicino) for t in TONI)
    return migliore >= 6 or ultime_del_girone


def priorita_computer(competenza, coppa, turno, pos, pos_avv, punti, punti_avv, meta_passata, diff, rnd):
    """LEG117 per i club del computer: massima negli scontri diretti del girone di ritorno e nei turni avanzati di
    coppa, turnover nei primi turni di coppa contro squadre molto più deboli. Con poca competenza resta normale."""
    if not PRIORITA_COMPUTER or rnd.random() >= competenza / 100:
        return "normale"
    if coppa:
        if turno >= 3:
            return "massima"
        if turno <= 1 and diff >= 2.0:
            return "turnover"
        return "normale"
    if meta_passata and abs(pos - pos_avv) <= 2 and abs(punti - punti_avv) <= 4:
        return "massima"
    return "normale"


def soglia_riposo(priorita, base):
    if priorita == "massima":
        return SOGLIA_MASSIMA
    if priorita == "turnover":
        return max(base, SOGLIA_TURNOVER)
    return base


def distanza_obiettivo(obiettivo, posizione):
    """Positiva se sotto l'obiettivo, negativa se sopra, zero se dentro (come direttore.distanza)."""
    if not obiettivo:
        return 0
    alto, basso = obiettivo
    if posizione > basso:
        return posizione - basso
    if posizione < alto:
        return posizione - alto
    return 0


def vicino_al_limite(obiettivo, posizione):
    if not obiettivo:
        return False
    alto, basso = obiettivo
    return min(abs(posizione - basso), abs(posizione - alto)) <= 1
