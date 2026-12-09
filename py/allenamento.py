"""Allenamento (LEG87-LEG90): il tecnico nella crescita e nel declino, piano individuale per 3 giocatori a club.

Piani di un club: Squadra.piani = {id giocatore: {"tipo": "crescita" | "mantenimento" | "posizione",
"pos": posizione o None, "fatto": quota già imparata della nuova posizione}}. Durante la stagione il motore
(Campionato) conta le settimane di ogni piano in cui il giocatore è nel club e non è infortunato, pesate con
l'insegnamento tecnico del tecnico; a fine stagione fine_stagione() trasforma le settimane in effetti.
"""

POSTI = 3                     # giocatori con un piano per club
TIPI = ("crescita", "mantenimento", "posizione")
NOMI_TIPI = {"crescita": "Crescita", "mantenimento": "Mantenimento", "posizione": "Nuova posizione"}
PIANO_CRESCITA = 0.30         # crescita in più con il piano per tutta la stagione (insegnamento 50)
PIANO_MANTENIMENTO = 0.25     # declino in meno
INSEGNA = (0.7, 0.6)          # peso di una settimana di piano: 0,7 + 0,6 x insegnamento tecnico / 100
SOGLIA_POSIZIONE = 0.85       # stagioni (pesate) di piano per imparare una posizione
SVILUPPO = 0.5                # crescita x (1 + SVILUPPO x (sviluppo dei giovani - CENTRO_SVILUPPO) / 100)
CENTRO_SVILUPPO = 65.0        # media dei tecnici assunti
MANTENIMENTO_TECNICO = 0.5    # declino x (1 - MANTENIMENTO_TECNICO x (preparazione - CENTRO_PREPARAZIONE) / 100)
CENTRO_PREPARAZIONE = 70.0    # media della preparazione combinata di tecnico e preparatore (LEG85)
ERRORE_SCELTA = 0.6           # rumore nella scelta dei piani del computer (punti), con competenza zero
MINIMO_GUADAGNO = 0.15        # sotto questo guadagno atteso il computer lascia il posto vuoto


def chiave(piano):
    """Chiave del piano nel motore: 'crescita', 'mantenimento' o 'posizione:TER'."""
    return piano["tipo"] + (":" + piano["pos"] if piano["tipo"] == "posizione" else "")


def per_motore(s):
    """{id: chiave} dei piani del club, per squadra_per_motore."""
    return {gid: chiave(p) for gid, p in getattr(s, "piani", {}).items()}


def insegnamento(allenatore):
    return INSEGNA[0] + INSEGNA[1] * allenatore.comp["ins_tecnico"] / 100


def posizioni_nuove(g):
    import simula_draft as sd
    if g.posizione == "POR":
        return []
    return [p for p in sd.POSIZIONI_CAMPO if p != g.posizione and p not in g.secondarie]


def ammessi(g):
    """Piani possibili per il giocatore: crescita solo se gli manca ancora del valore e cresce ancora,
    mantenimento solo se nella prossima stagione perde valore con l'età, nuova posizione per i giocatori
    di movimento."""
    import simula_draft as sd
    tipi = []
    if g.deficit > 0 and g.eta + 1 <= sd.ULTIMA_ETA_CRESCITA:
        tipi.append("crescita")
    if sd.declino_annuo(g.eta + 1 - g.scarto_eta) > 0:
        tipi.append("mantenimento")
    if posizioni_nuove(g):
        tipi.append("posizione")
    return tipi


def valido(g, piano, s):
    return (g.squadra == s.numero and not g.ritirato and piano["tipo"] in ammessi(g)
            and (piano["tipo"] != "posizione" or piano["pos"] in posizioni_nuove(g)))


def assegna(s, g, tipo, pos=None):
    """Dà un piano al giocatore (ne prende il posto se ne aveva un altro). Errore come ValueError."""
    if g.squadra != s.numero:
        raise ValueError("Il giocatore non è nella tua rosa")
    if tipo not in ammessi(g):
        raise ValueError({"crescita": "Ha già raggiunto il suo picco o non cresce più",
                          "mantenimento": "Non perde ancora valore con l'età",
                          "posizione": "Non può imparare altre posizioni"}.get(tipo, "Piano sconosciuto"))
    if tipo == "posizione" and pos not in posizioni_nuove(g):
        raise ValueError("Posizione non valida")
    if g.id not in s.piani and len(s.piani) >= POSTI:
        raise ValueError(f"Hai già {POSTI} piani: togline uno")
    vecchio = s.piani.get(g.id)
    fatto = vecchio["fatto"] if vecchio and vecchio["tipo"] == "posizione" and vecchio.get("pos") == pos else 0.0
    s.piani[g.id] = {"tipo": tipo, "pos": pos if tipo == "posizione" else None, "fatto": fatto}


def togli(s, gid):
    s.piani.pop(gid, None)


def pulisci(s, per_id):
    """Toglie i piani che non valgono più (giocatore partito o ritirato, picco raggiunto...).
    Restituisce [(giocatore, piano)] tolti."""
    tolti = []
    for gid, p in list(s.piani.items()):
        g = per_id.get(gid)
        if g is None or not valido(g, p, s):
            tolti.append((g, s.piani.pop(gid)))
    return tolti


def impara(g, pos):
    """La posizione diventa secondaria: penalità da fuori ruolo a secondaria (SVI005)."""
    import simula_draft as sd
    g.scarti = dict(g.scarti)
    g.scarti[pos] = g.scarti.get(pos, -sd.PENALITA_FUORI_RUOLO) + sd.PENALITA_FUORI_RUOLO - sd.PENALITA_SECONDARIA
    g.secondarie = tuple(g.secondarie) + (pos,)
    g.apprese = tuple(getattr(g, "apprese", ())) + (pos,)


def fine_stagione(squadre, esito, per_id):
    """Effetti della stagione. Restituisce ({id: [moltiplicatore crescita, moltiplicatore declino]}, eventi);
    eventi: (numero del club, giocatore, posizione imparata). Le posizioni imparate si applicano subito."""
    import motore_partita as mp
    giornate = esito["giornate"]
    fattori, eventi = {}, []
    for i, s in enumerate(squadre):
        allenatore, staff_ = esito["allenatori"][i], esito["staff"][i]
        crescita = 1 + SVILUPPO * (allenatore.comp["sviluppo"] - CENTRO_SVILUPPO) / 100
        declino = 1 - MANTENIMENTO_TECNICO * (mp.preparazione(allenatore, staff_) - CENTRO_PREPARAZIONE) / 100
        for g in s.rosa:
            fattori[g.id] = [crescita, declino]
    for (gid, k), peso in esito.get("allenamento", {}).items():
        if gid not in fattori:
            continue
        quota = peso / giornate
        if k == "crescita":
            fattori[gid][0] *= 1 + PIANO_CRESCITA * quota
        elif k == "mantenimento":
            fattori[gid][1] *= 1 - PIANO_MANTENIMENTO * quota
    for s in squadre:
        for gid, p in list(s.piani.items()):
            if p["tipo"] != "posizione":
                continue
            p["fatto"] += esito.get("allenamento", {}).get((gid, chiave(p)), 0.0) / giornate
            g = per_id.get(gid)
            if g is not None and p["fatto"] >= SOGLIA_POSIZIONE and g.squadra == s.numero:
                impara(g, p["pos"])
                del s.piani[gid]
                eventi.append((s.numero, g, p["pos"]))
    return fattori, eventi


# ------------------------------------------------------------ club del computer (LEG89)

def guadagni(s, g, copertura):
    """Guadagno atteso in punti di ogni piano possibile per il giocatore: [(guadagno, tipo, pos)]."""
    import simula_draft as sd
    peso = 1.0 if g.id in s.titolari else 0.6
    esito = []
    tipi = ammessi(g)
    if "crescita" in tipi:
        minuti = sd.MINUTAGGIO_CRESCITA["titolare" if g.id in s.titolari else "riserva"]
        esito.append((peso * PIANO_CRESCITA * min(g.deficit, sd.CRESCITA_ANNUA * minuti), "crescita", None))
    if "mantenimento" in tipi:
        minuti = sd.MINUTAGGIO_DECLINO["titolare" if g.id in s.titolari else "riserva"]
        esito.append((peso * PIANO_MANTENIMENTO * sd.declino_annuo(g.eta + 1 - g.scarto_eta) * minuti,
                      "mantenimento", None))
    if "posizione" in tipi:
        for p in posizioni_nuove(g):
            # adatto: senza la penalità di fuori ruolo varrebbe al massimo 3 punti meno che nella sua posizione
            if g.scarti.get(p, -99) + sd.PENALITA_FUORI_RUOLO >= -3 and copertura[p] < 2:
                esito.append((0.6 * (2 - copertura[p]), "posizione", p))
    return esito


def scegli(s, caso, competenza=None):
    """Piani di un club del computer a inizio stagione: tiene le nuove posizioni già avviate, poi riempie i posti
    con i guadagni attesi più alti, visti con l'errore di giudizio del direttore."""
    s.forza()   # aggiorna i titolari
    per_id = {g.id: g for g in s.rosa}
    pulisci(s, per_id)
    for gid, p in list(s.piani.items()):
        if not (p["tipo"] == "posizione" and p["fatto"] > 0):
            del s.piani[gid]
    if competenza is None:
        d = getattr(s, "direttore", None)
        competenza = d.quota if d is not None else 0.5
    rumore = ERRORE_SCELTA * (1 - competenza)
    copertura = s.copertura()
    opzioni = []
    for g in s.rosa:
        if g.id in s.piani:
            continue
        for guadagno, tipo, pos in guadagni(s, g, copertura):
            opzioni.append((guadagno + caso.gauss(0, rumore), g, tipo, pos))
    opzioni.sort(key=lambda x: -x[0])
    for valore, g, tipo, pos in opzioni:
        if len(s.piani) >= POSTI:
            break
        if valore < MINIMO_GUADAGNO or g.id in s.piani:
            continue
        if tipo == "posizione" and any(p["pos"] == pos for p in s.piani.values()):
            continue
        assegna(s, g, tipo, pos)
