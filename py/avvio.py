"""Avvio nel browser (Pyodide): moduli sostituiti che il gioco importa ma non usa.

simula_draft e motore_partita importano openpyxl e calcola_fasce per leggere gli Excel e scrivere i rapporti; nel
gioco i dati arrivano già pronti da dati/pacchetto.bin (strumenti/crea_pwa.py). multiprocessing serve solo
al simulatore da riga di comando.
"""
import sys
import types


def _modulo(nome, **attributi):
    m = types.ModuleType(nome)
    m.__dict__.update(attributi)
    sys.modules[nome] = m
    return m


def prepara(forza=False):
    """forza: sostituisce i moduli anche se esistono (per provare in locale come nel browser)."""
    try:
        if forza:
            raise ImportError
        import openpyxl  # noqa: F401
    except ImportError:
        class _Vuoto:
            def __init__(self, *a, **k):
                pass
        openpyxl = _modulo("openpyxl", load_workbook=None)
        openpyxl.styles = _modulo("openpyxl.styles", Alignment=_Vuoto, Font=_Vuoto, PatternFill=_Vuoto)
        openpyxl.utils = _modulo("openpyxl.utils", get_column_letter=lambda n: str(n))
    try:
        if forza:
            raise ImportError
        import calcola_fasce  # noqa: F401
    except ImportError:
        _modulo("calcola_fasce")
    try:
        from multiprocessing import Pool  # noqa: F401
    except ImportError:
        _modulo("multiprocessing", Pool=None)
