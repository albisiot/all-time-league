"""Scambi tra club (regole LEG78-LEG82) per simula_draft.py e gioco.py.

- Finestra in estate, dopo il draft e prima del mercato degli svincolati. Solo giocatori sotto contratto, da 1 a
  MASSIMO_PER_PARTE per parte; il contratto passa com'è. Non si scambia chi ha firmato nella stessa estate
  (g.bloccato, rimesso a False all'inizio dell'estate da mercato.tetto) né chi è appena arrivato con uno scambio.
- Dopo lo scambio ogni club sta nel tetto ingaggi, oppure il suo monte non sale. Rosa massima.
- Il club del computer valuta lo scambio come cambiamento della propria squadra con le sue stime e il suo
  orizzonte (Squadra.stima): undici previsto, un poco la panchina e lo spazio liberato nel tetto. Accetta se ci
  guadagna almeno SOGLIA (più RIALZO per ogni rifiuto già dato a quel club nella finestra) e se, sempre secondo
  le sue stime, l'altro club non ci guadagna di più. Le stime restano le stesse per tutta la finestra: la stessa
  proposta riceve la stessa risposta. Al massimo PROPOSTE_MASSIME proposte per club in ogni finestra.
- avido(): l'utente automatico del simulatore che prova gli scambi migliori secondo i valori veri (LEG81).
Gli scambi tra club del computer sono rimandati (LEG82).
"""
import itertools
import math
from collections import Counter

import conoscenza as cn
import mercato

MASSIMO_PER_PARTE = 3
PROPOSTE_MASSIME = 3
SOGLIA = 0.2               # punti di undici previsto che il club del computer vuole guadagnare
RIALZO = 0.2               # in più per ogni rifiuto già dato a quel club nella finestra
PESO_PANCHINA = 0.1        # peso della panchina rispetto all'undici
PANCHINA = 7               # riserve che contano
RIMPIAZZO = 10.0           # una riserva vale per quanto supera la forza media della lega meno questi punti
PESO_SPAZIO = 0.03         # punti per credito liberato nel tetto (negativo se il monte sale)
MODULI = {}                # moduli del simulatore: li imposta simula_draft.py all'import
REPARTI = {"Portiere": "in porta", "Difensore": "in difesa", "Centrocampista": "a centrocampo",
           "Attaccante": "in attacco"}


def undici(rosa, valori):
    """Media del miglior undici tra i moduli con i valori dati (id -> valore), come Squadra.forza."""
    migliore, titolari = 0.0, ()
    for posti in MODULI.values():
        coppie = sorted(((valori[g.id] + g.scarti[p], i, j) for i, g in enumerate(rosa)
                         for j, p in enumerate(posti) if p in g.scarti), reverse=True)
        usati_g, usati_p, totale = set(), set(), 0.0
        for v, i, j in coppie:
            if i not in usati_g and j not in usati_p:
                usati_g.add(i)
                usati_p.add(j)
                totale += v
                if len(usati_p) == len(posti):
                    break
        media = totale / len(posti)
        if media > migliore:
            migliore, titolari = media, tuple(usati_g)
    return migliore, {rosa[i].id for i in titolari}


def bilancio(rosa, valori):
    """Undici, panchina e titolari di una rosa secondo i valori dati."""
    media, titolari = undici(rosa, valori)
    base = mercato.RIFERIMENTO["valore"] - RIMPIAZZO
    riserve = sorted((valori[g.id] for g in rosa if g.id not in titolari), reverse=True)[:PANCHINA]
    panchina = sum(max(0.0, v - base) for v in riserve) / PANCHINA
    return media, panchina, titolari


def dopo(rosa, cede, riceve):
    via = {g.id for g in cede}
    return [g for g in rosa if g.id not in via] + list(riceve)


def guadagno(rosa, cede, riceve, valori, tetto):
    """Quanto migliora la squadra secondo i valori dati: undici, panchina e spazio nel tetto."""
    u0, p0, t0 = bilancio(rosa, valori)
    nuova = dopo(rosa, cede, riceve)
    u1, p1, t1 = bilancio(nuova, valori)
    spazio = sum(g.stipendio for g in cede) - sum(g.stipendio for g in riceve)
    peso_spazio = PESO_SPAZIO if math.isfinite(tetto) else 0.0
    return u1 - u0 + PESO_PANCHINA * (p1 - p0) + peso_spazio * spazio, (rosa, t0, nuova, t1)


def ostacoli(a, b, cede_a, cede_b, tetto, rosa_massima_a, rosa_massima_b, nome=None):
    """Perché lo scambio non si può fare (lista vuota se si può): LEG78-LEG79. nome(s): come chiamare un club."""
    nome = nome or (lambda s: f"il club {s.numero}")
    problemi = []
    if not (1 <= len(cede_a) <= MASSIMO_PER_PARTE and 1 <= len(cede_b) <= MASSIMO_PER_PARTE):
        problemi.append(f"da 1 a {MASSIMO_PER_PARTE} giocatori per parte")
    for s, cede in ((a, cede_a), (b, cede_b)):
        for g in cede:
            if g.squadra != s.numero or g not in s.rosa:
                problemi.append(f"{g.nome} non è nella rosa giusta")
            elif g.anni <= 0:
                problemi.append(f"{g.nome} non è sotto contratto")
            elif g.bloccato:
                problemi.append(f"{g.nome} ha firmato quest'estate: non si può scambiare")
    if len({g.id for g in cede_a} | {g.id for g in cede_b}) != len(cede_a) + len(cede_b):
        problemi.append("giocatori ripetuti")
    for s, cede, riceve, massima in ((a, cede_a, cede_b, rosa_massima_a), (b, cede_b, cede_a, rosa_massima_b)):
        prima = mercato.monte(s)
        nuovo = prima - sum(g.stipendio for g in cede) + sum(g.stipendio for g in riceve)
        if nuovo > tetto + 1e-9 and nuovo > prima + 1e-9:
            problemi.append(f"{nome(s)} sfora il tetto ingaggi")
        if len(s.rosa) - len(cede) + len(riceve) > massima:
            problemi.append(f"{nome(s)} supera la rosa massima di {massima}")
    return problemi


def esegui(a, b, cede_a, cede_b):
    """Il contratto passa com'è; chi arriva con uno scambio non si scambia fino alla finestra dopo."""
    for da, verso, cede in ((a, b, cede_a), (b, a, cede_b)):
        for g in cede:
            da.rosa.remove(g)
            verso.rosa.append(g)
            g.squadra = verso.numero
            g.bloccato = True
    a.forza()
    b.forza()


def _calo_reparto(rosa, t0, nuova, t1, valori):
    """Il reparto dell'undici che perde di più (nome, punti persi)."""
    prima = Counter()
    dopo_ = Counter()
    for g in rosa:
        if g.id in t0:
            prima[g.ruolo] += valori[g.id]
    for g in nuova:
        if g.id in t1:
            dopo_[g.ruolo] += valori[g.id]
    cali = {r: prima[r] - dopo_[r] for r in REPARTI}
    peggiore = max(cali, key=cali.get)
    return peggiore, cali[peggiore]


class Finestra:
    """Stato di una finestra di scambi: proposte e rifiuti per club, esiti."""

    def __init__(self):
        self.proposte = Counter()
        self.rifiuti = Counter()
        self.esiti = []

    def rimaste(self, numero):
        return PROPOSTE_MASSIME - self.proposte[numero]


def valuta(s, altro, cede, riceve, tetto, rnd, rifiuti=0):
    """Risposta del club del computer s allo scambio in cui cede `cede` e riceve `riceve` da `altro`.
    Restituisce (accetta, motivo, guadagno_proprio, guadagno_altro) secondo le stime di s (LEG80)."""
    coinvolti = list(s.rosa) + list(altro.rosa)
    valori = {g.id: s.stima(g, rnd) for g in coinvolti}
    mio, (rosa, t0, nuova, t1) = guadagno(s.rosa, cede, riceve, valori, tetto)
    suo, _ = guadagno(altro.rosa, riceve, cede, valori, tetto)
    richiesta = SOGLIA + RIALZO * rifiuti
    if mio < richiesta:
        reparto, calo = _calo_reparto(rosa, t0, nuova, t1, valori)
        if calo > 0.5:
            return False, f"Ci indebolisce {REPARTI[reparto]}.", mio, suo
        return False, "Non ci migliora abbastanza.", mio, suo
    if suo > mio:
        return False, "Vi rafforza più di quanto rafforza noi.", mio, suo
    return True, "Affare fatto.", mio, suo


def proponi(u, s, cede_u, cede_s, tetto, rnd, finestra, rosa_massima_u, rosa_massima_s, nome=None):
    """Proposta dell'utente u al club del computer s. Solleva ValueError se non si può fare; altrimenti conta la
    proposta, la esegue se accettata e restituisce (accettata, motivo)."""
    if finestra.rimaste(s.numero) <= 0:
        raise ValueError("Proposte finite con questo club per quest'estate")
    problemi = ostacoli(u, s, cede_u, cede_s, tetto, rosa_massima_u, rosa_massima_s, nome)
    if problemi:
        raise ValueError("; ".join(problemi))
    finestra.proposte[s.numero] += 1
    accetta, motivo, mio, suo = valuta(s, u, cede_s, cede_u, tetto, rnd, finestra.rifiuti[s.numero])
    if accetta:
        esegui(u, s, cede_u, cede_s)
    else:
        finestra.rifiuti[s.numero] += 1
    finestra.esiti.append({"club": s.numero, "cede": [g.id for g in cede_u], "riceve": [g.id for g in cede_s],
                           "accettato": accetta, "motivo": motivo, "guadagno_club": mio, "guadagno_utente": suo})
    return accetta, motivo


# ---------------------------------------------------------------- utente avido del simulatore (LEG81)

RICEVIBILI = 8      # giocatori più forti dell'altro club che l'avido prende in considerazione
CEDIBILI_COPPIE = 9  # riserve dell'avido tra cui sceglie le coppie da cedere
MINIMO_AVIDO = 0.3  # guadagno vero minimo dell'undici per proporre
AVIDO_STAGIONI = 1  # stagioni su cui l'avido misura il valore vero (1 = solo il valore di oggi)


def avido(u, squadre, tetto, regole, rnd, rosa_massima=mercato.ROSA_MASSIMA_IA):
    """Ogni estate l'utente avido prova, con ogni club, gli scambi che secondo i valori veri migliorano di più il
    suo undici e che secondo la stima pubblica il club potrebbe accettare. Restituisce le statistiche."""
    import simula_draft as sd
    if AVIDO_STAGIONI > 1:
        veri = lambda rosa: {g.id: sd.proiezione(g, AVIDO_STAGIONI) for g in rosa}
    else:
        veri = lambda rosa: {g.id: g.valore for g in rosa}
    finestra = Finestra()
    stat = Counter()
    inizio, _ = undici(u.rosa, veri(u.rosa))
    guadagni_club = []
    altri = [s for s in squadre if s is not u]
    rnd.shuffle(altri)
    for s in altri:
        tentate = set()
        while finestra.rimaste(s.numero) > 0:
            candidati = _candidati_avido(u, s, tetto, rosa_massima, veri, tentate)
            if not candidati:
                break
            _, cede_u, cede_s = candidati[0]
            tentate.add((frozenset(g.id for g in cede_u), frozenset(g.id for g in cede_s)))
            forza_s = undici(s.rosa, veri(s.rosa))[0]
            forza_u = undici(u.rosa, veri(u.rosa))[0]
            accetta, _ = proponi(u, s, cede_u, cede_s, tetto, rnd, finestra, rosa_massima, rosa_massima)
            stat["proposte"] += 1
            if accetta:
                stat["accettati"] += 1
                stat[f"accettati_{len(cede_u)}x{len(cede_s)}"] += 1
                guadagni_club.append((s.direttore.competenza if s.direttore else 50.0,
                                      undici(s.rosa, veri(s.rosa))[0] - forza_s,
                                      undici(u.rosa, veri(u.rosa))[0] - forza_u))
    fine, _ = undici(u.rosa, veri(u.rosa))
    return {"proposte": stat["proposte"], "accettati": stat["accettati"],
            "tipi": {k: v for k, v in stat.items() if k.startswith("accettati_")},
            "guadagno": fine - inizio, "club": guadagni_club}


def _candidati_avido(u, s, tetto, rosa_massima, veri, tentate):
    valori_u = veri(u.rosa + s.rosa)
    base_u, titolari_u = undici(u.rosa, valori_u)
    ricevibili = sorted((g for g in s.rosa if not g.bloccato and g.anni > 0), key=lambda g: -g.valore)[:RICEVIBILI]
    cedibili = [g for g in u.rosa if not g.bloccato and g.anni > 0]
    riserve = sorted((g for g in cedibili if g.id not in titolari_u), key=lambda g: -g.valore)[:CEDIBILI_COPPIE]
    offerte = [([c], [r]) for r in ricevibili for c in cedibili]
    offerte += [(list(c), [r]) for r in ricevibili[:5] for c in itertools.combinations(riserve, 2)]
    offerte += [([c], list(r)) for r in itertools.combinations(ricevibili[:5], 2) for c in cedibili]
    pubblici = {g.id: cn.pubblico(g) + 0.5 * g.margine for g in u.rosa + s.rosa}
    esito = []
    for cede_u, cede_s in offerte:
        chiave = (frozenset(g.id for g in cede_u), frozenset(g.id for g in cede_s))
        if chiave in tentate:
            continue
        # prima un taglio veloce: chi arriva deve valere più di chi parte, o portare due giocatori
        if len(cede_s) == 1 and len(cede_u) == 1 and valori_u[cede_s[0].id] <= valori_u[cede_u[0].id]:
            continue
        guadagno_vero = undici(dopo(u.rosa, cede_u, cede_s), valori_u)[0] - base_u
        if guadagno_vero < MINIMO_AVIDO:
            continue
        esito.append((guadagno_vero, cede_u, cede_s))
    esito.sort(key=lambda x: -x[0])
    validi = []
    for guadagno_vero, cede_u, cede_s in esito:
        if ostacoli(u, s, cede_u, cede_s, tetto, rosa_massima, rosa_massima):
            continue
        # secondo la stima pubblica il club ci guadagnerebbe almeno la soglia
        if guadagno(s.rosa, cede_s, cede_u, pubblici, tetto)[0] < SOGLIA:
            continue
        validi.append((guadagno_vero, cede_u, cede_s))
        if len(validi) >= 1:
            break
    return validi
