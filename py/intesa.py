"""Intesa tra compagni e familiarità con il sistema del tecnico (STA011, DEC07, DEC25; regole LEG68-LEG74).

Stato della carriera che vive tra le stagioni, come la salute. Il motore partita lo riceve (Campionato, gioca_partita):
- intesa di ogni coppia di compagni dello stesso club, da 0 a 100 (LEG68): parte da BASE, da BASE_NAZIONE con la
  stessa nazionalità; cresce ogni settimana con la pratica condivisa, cioè la settimana in rosa insieme più i minuti
  giocati insieme, pieni se vicini in campo (LEG69);
- effetto in partita (LEG70): per ogni giocatore l'intesa media con i compagni vicini in campo, (media − 50) × EFFETTO,
  solo nelle fasi di squadra (motore_partita.FASI_INTESA); tiro, dribbling, duelli aerei e parate non cambiano;
- familiarità con il sistema del tecnico, da 0 a 100 (LEG71): riduce la penalità di stile dell'adesione (MOT023);
- memoria (LEG72): chi si ritrova riparte da MEMORIA volte il valore di prima;
- adattamento delle tendenze (LEG101): ogni settimana le tendenze si spostano verso le richieste del tecnico nel
  posto e nel compito in cui il giocatore gioca, fino a ESCURSIONE punti dalle tendenze di partenza.
Nessun numero casuale: a parità di partite l'esito è identico a quello senza intesa salvo l'effetto voluto.
"""
import statistics

BASE = 20.0                 # intesa di una coppia appena formata
BASE_NAZIONE = 30.0         # stessa nazionalità
TASSO = 0.030               # crescita settimanale a pratica piena: (100 − intesa) × tasso (46 giornate)
TASSO_FAMILIARITA = 0.021
PRATICA_ROSA = 0.3          # la settimana in rosa insieme (allenamento)
PRATICA_CAMPO = 0.7         # per 90 minuti giocati insieme
LONTANI = 0.5               # minuti insieme da lontani in campo valgono la metà
EFFETTO = 0.03              # punti per punto di intesa sopra o sotto 50
MASSIMO = 1.5
RIDUZIONE = 0.6             # quota della penalità di stile tolta a familiarità 100
MEMORIA = 0.7
SOGLIA_MEMORIA = 40.0       # in memoria solo le coppie che valgono qualcosa
ADATTA = True               # LEG101: le tendenze si adattano al tecnico (False per le prove senza)
ESCURSIONE = 15.0           # punti massimi di spostamento per dimensione dalle tendenze di partenza
TASSO_TENDENZE = 0.015      # spostamento settimanale a pratica piena: (richiesta − tendenza) × tasso × fattori
ETA_TENDENZE = (21, 33, 1.3, 0.7)   # fino a 21 anni ×1,3, poi in linea fino a ×0,7 a 33
REPARTO = {"POR": 0, "DC": 1, "TER": 1, "MED": 2, "CC": 2, "TRQ": 3, "ALA": 3, "ATT": 4}
# Le fasi in cui conta sono motore_partita.FASI_INTESA.


def chiave(a, b):
    return (a, b) if a < b else (b, a)


def vicini(p, q):
    return abs(REPARTO.get(p, 2) - REPARTO.get(q, 2)) <= 1


class StatoIntesa:
    def __init__(self, nazioni=None):
        self.coppie = {}        # (a, b) -> intesa, per i compagni dello stesso club
        self.memoria = {}       # (a, b) -> intesa quando si sono separati
        self.familiarita = {}   # id -> familiarità con il sistema del tecnico che ha ora
        self.tecnico = {}       # id -> tecnico della familiarità
        self.memoria_tecnici = {}   # (id, tecnico) -> familiarità quando l'ha lasciato
        self.club = {}          # id -> indice del club nel campionato in corso
        self.cooperazione = {}  # id -> CAL048
        self.nazioni = nazioni or {}
        self.minuti, self.insieme = {}, {}
        self.spostamenti = {}   # id -> {tendenza: punti} rispetto alle tendenze di partenza (LEG101)
        self.ruolo = {}         # id -> (posto, compito) dell'ultima partita giocata

    def __setstate__(self, stato):   # salvataggi di prima della LEG101: tendenze ancora di partenza
        self.__dict__.update(stato)
        self.__dict__.setdefault("spostamenti", {})
        self.__dict__.setdefault("ruolo", {})

    def __getstate__(self):
        stato = dict(self.__dict__)
        stato["nazioni"] = {}   # dato fisso del catalogo: chi carica la partita lo rimette (gioco.py)
        return stato

    # -------------------------------------------- rose e tecnici
    def partenza(self, a, b):
        na = self.nazioni.get(a)
        return BASE_NAZIONE if na and na == self.nazioni.get(b) else BASE

    def allinea(self, squadre):
        """Inizio di un campionato: coppie dei club come sono ora, memoria per chi si è separato (LEG72).
        squadre: [{rosa: [(Scheda, delta)], allenatore}] come per il motore."""
        nuove = {}
        self.club = {}
        for i, sq in enumerate(squadre):
            ids = [s.id for s, _ in sq["rosa"]]
            for s, _ in sq["rosa"]:
                self.club[s.id] = i
                self.cooperazione[s.id] = s.cap.get("CAL048", 50.0)
            for x in range(len(ids)):
                for y in range(x + 1, len(ids)):
                    k = chiave(ids[x], ids[y])
                    if k in self.coppie:
                        nuove[k] = self.coppie[k]
                    else:
                        nuove[k] = max(self.partenza(*k), MEMORIA * self.memoria.pop(k, 0.0))
        for k, v in self.coppie.items():
            if k not in nuove and v >= SOGLIA_MEMORIA:
                self.memoria[k] = v
        self.coppie = nuove
        for gid in [g for g in self.familiarita if g not in self.club]:   # fuori rosa: resta solo la memoria
            self._lascia(gid)
        self.allinea_tecnici(squadre)

    def _lascia(self, gid):
        t = self.tecnico.pop(gid, None)
        f = self.familiarita.pop(gid, None)
        if t is not None and f is not None and f >= SOGLIA_MEMORIA:
            self.memoria_tecnici[(gid, t)] = f

    def allinea_tecnici(self, squadre):
        """Ogni settimana: chi ha un tecnico nuovo riparte con la familiarità (LEG71, LEG72)."""
        for sq in squadre:
            tid = sq["allenatore"].id
            for s, _ in sq["rosa"]:
                if self.tecnico.get(s.id) != tid:
                    self._lascia(s.id)
                    self.tecnico[s.id] = tid
                    self.familiarita[s.id] = max(BASE, MEMORIA * self.memoria_tecnici.pop((s.id, tid), 0.0))

    def dimentica(self, ids):
        """Ritirati: fuori dalla memoria."""
        ids = set(ids)
        self.memoria = {k: v for k, v in self.memoria.items() if k[0] not in ids and k[1] not in ids}
        self.memoria_tecnici = {k: v for k, v in self.memoria_tecnici.items() if k[0] not in ids}
        for gid in ids:
            self.spostamenti.pop(gid, None)
            self.ruolo.pop(gid, None)

    # -------------------------------------------- in partita
    def coppia(self, a, b):
        """Intesa della coppia; per chi non è ancora stato allineato (nuovi arrivi prima del campionato) quella da
        cui partirà: nazionalità o memoria (LEG68, LEG72)."""
        k = chiave(a, b)
        v = self.coppie.get(k)
        return v if v is not None else max(self.partenza(*k), MEMORIA * self.memoria.get(k, 0.0))

    def familiarita_con(self, gid, tecnico):
        """Familiarità con il sistema di questo tecnico; con uno nuovo quella da cui ripartirebbe (LEG71, LEG72)."""
        if self.tecnico.get(gid) == tecnico and gid in self.familiarita:
            return self.familiarita[gid]
        return max(BASE, MEMORIA * self.memoria_tecnici.get((gid, tecnico), 0.0))

    def media(self, gid, pos, compagni):
        """Intesa media con i compagni vicini in campo; compagni: [(id, posto)]. None se non ha vicini."""
        valori = [self.coppia(gid, c) for c, q in compagni if c != gid and vicini(pos, q)]
        return statistics.fmean(valori) if valori else None

    def effetto(self, gid, pos, compagni):
        m = self.media(gid, pos, compagni)
        return 0.0 if m is None else max(-MASSIMO, min(MASSIMO, (m - 50) * EFFETTO))

    def adesione(self, ad, dissonanza, gid, familiarita=None):
        """Adesione con la familiarità: la penalità di stile cala fino a RIDUZIONE (LEG71)."""
        stile = ad + dissonanza
        if stile < 0:
            f = self.familiarita.get(gid, BASE) if familiarita is None else familiarita
            stile *= 1 - RIDUZIONE * f / 100
        return stile - dissonanza

    # -------------------------------------------- crescita
    def registra(self, giocatori):
        """Dopo una partita: minuti di ognuno e minuti insieme dei compagni ({id: statistiche del motore})."""
        per_squadra = {}
        for gid, st in giocatori.items():
            if st["minuti"] > 0:
                self.minuti[gid] = self.minuti.get(gid, 0) + st["minuti"]
                if st.get("compito") is not None:
                    self.ruolo[gid] = (st["posto"], st["compito"])
                per_squadra.setdefault(st["squadra"], []).append(
                    (gid, st["posto"], st["entrato"], st["entrato"] + st["minuti"]))
        for lista in per_squadra.values():
            for x in range(len(lista)):
                a, pa, ia, fa = lista[x]
                for y in range(x + 1, len(lista)):
                    b, pb, ib, fb = lista[y]
                    m = min(fa, fb) - max(ia, ib)
                    if m > 0:
                        k = chiave(a, b)
                        self.insieme[k] = self.insieme.get(k, 0.0) + m * (1.0 if vicini(pa, pb) else LONTANI)

    def settimana(self, squadre, richieste=None, pratica=None):
        """Fine settimana: crescita di intesa e familiarità con la pratica condivisa (LEG69, LEG71); con
        richieste(posto, compito, allenatore) -> {dimensione: richiesta} anche l'adattamento delle tendenze (LEG101).
        pratica: per club, quanto vale la settimana in rosa secondo l'intensità degli allenamenti (LEG107)."""
        rosa = [PRATICA_ROSA * f for f in pratica] if pratica else [PRATICA_ROSA] * len(squadre)
        if richieste is not None and ADATTA and getattr(self, "adatta", True):
            self.adatta(squadre, richieste, rosa)
        comunica = [0.7 + 0.6 * sq["allenatore"].comp.get("comunicazione", 50) / 100 for sq in squadre]
        insegna = [0.7 + 0.6 * sq["allenatore"].comp.get("ins_tattico", 50) / 100 for sq in squadre]
        coop, club, insieme = self.cooperazione, self.club, self.insieme
        for k, v in self.coppie.items():
            pratica = rosa[club[k[0]]] + PRATICA_CAMPO * min(1.0, insieme.get(k, 0.0) / 90)
            fattore = comunica[club[k[0]]] * (0.85 + 0.3 * (coop.get(k[0], 50) + coop.get(k[1], 50)) / 200)
            self.coppie[k] = min(100.0, v + (100 - v) * TASSO * pratica * fattore)
        for gid, f in self.familiarita.items():
            i = club.get(gid)
            if i is None:
                continue
            pratica = rosa[i] + PRATICA_CAMPO * min(1.0, self.minuti.get(gid, 0) / 90)
            self.familiarita[gid] = min(100.0, f + (100 - f) * TASSO_FAMILIARITA * pratica * insegna[i])
        self.minuti, self.insieme = {}, {}

    def adatta(self, squadre, richieste, rosa=None):
        """LEG101: le tendenze si spostano verso quello che il tecnico chiede nel posto e nel compito dell'ultima
        partita (chi non ha ancora giocato: posizione principale, richieste del tecnico). Pratica come per la
        familiarità; fattori: insegnamento tattico del tecnico (ALL017) ed età. I portieri non cambiano."""
        import motore_partita as mp
        e0, e1, f0, f1 = ETA_TENDENZE
        rosa = rosa or [PRATICA_ROSA] * len(squadre)
        for i, sq in enumerate(squadre):
            a = sq["allenatore"]
            insegna = 0.7 + 0.6 * a.comp.get("ins_tattico", 50) / 100
            eta = sq.get("eta", {})
            cache = {}
            for s, _ in sq["rosa"]:
                if s.posizione == "POR":
                    continue
                ruolo = self.ruolo.get(s.id, (s.posizione, None))
                if ruolo not in cache:
                    cache[ruolo] = richieste(ruolo[0], ruolo[1], a)
                req = cache[ruolo]
                e = eta.get(s.id, 27)
                f_eta = f0 if e <= e0 else f1 if e >= e1 else f0 + (f1 - f0) * (e - e0) / (e1 - e0)
                pratica = rosa[i] + PRATICA_CAMPO * min(1.0, self.minuti.get(s.id, 0) / 90)
                k = TASSO_TENDENZE * pratica * insegna * f_eta
                sp = self.spostamenti.setdefault(s.id, {})
                for d, tat in mp.DIM_TAT.items():
                    if d not in req:
                        continue
                    base = s.tat.get(tat, 50.0)
                    ora = sp.get(tat, 0.0)
                    obiettivo = max(-ESCURSIONE, min(ESCURSIONE, req[d] - base))
                    sp[tat] = ora + (obiettivo - ora) * k

    def tendenze(self, gid):
        """Spostamenti delle tendenze del giocatore ({tendenza: punti}) o None (LEG101)."""
        return self.spostamenti.get(gid)

    # -------------------------------------------- per il gioco e le statistiche
    def squadra(self, titolari):
        """Intesa media dei titolari con i vicini; titolari: [(id, posto)]."""
        valori = [m for gid, p in titolari if (m := self.media(gid, p, titolari)) is not None]
        return statistics.fmean(valori) if valori else BASE

    def compagni(self, gid, rosa):
        """Intesa con ogni compagno di rosa, dal migliore: [(id, valore)]."""
        return sorted(((c, self.coppia(gid, c)) for c in rosa if c != gid), key=lambda x: -x[1])
