# -*- coding: utf-8 -*-
"""Wspólne komunikaty wtyczki LCH.

komunikat()  - pasek nad mapą + wpis w logu (zakładka LCH)
anulowano()  - oznacza bieżącą akcję jako przerwaną przez użytkownika
uruchom()    - opakowanie akcji z menu/toolbara: start, zakończenie,
               przechwycenie wyjątku
"""
import traceback

from qgis.core import Qgis, QgsMessageLog

ZAKLADKA = 'LCH'

# stan bieżącej akcji (akcje QGIS wykonują się sekwencyjnie w wątku GUI)
_stan = {'akcja': None, 'blad': False, 'sukces': False,
         'ostrzezenie': False, 'anulowano': False}


def _iface():
    from qgis.utils import iface
    return iface


def _poziom_z_argumentow(args, kwargs):
    """Wyciąga (tytul, tekst, poziom) z argumentów w stylu pushMessage:
    (tytul, tekst, poziom=Info, czas) albo (tekst, poziom, czas)."""
    poziom = kwargs.get('level')
    if len(args) >= 2 and isinstance(args[1], str):
        tytul, tekst = args[0], args[1]
        if poziom is None and len(args) >= 3:
            poziom = args[2]
    else:
        tytul, tekst = '', args[0] if args else kwargs.get('text', '')
        if poziom is None and len(args) >= 2:
            poziom = args[1]
    if poziom is None:
        poziom = Qgis.Info
    return tytul, tekst, poziom


def loguj(tekst, poziom=Qgis.Info):
    """Sam wpis w logu LCH, bez paska."""
    akcja = _stan['akcja']
    if akcja:
        tekst = f'[{akcja}] {tekst}'
    QgsMessageLog.logMessage(tekst, ZAKLADKA, poziom)


def komunikat(*args, **kwargs):
    """Zamiennik iface.messageBar().pushMessage(...) - te same argumenty.
    Pokazuje pasek nad mapą i zapisuje komunikat w logu LCH."""
    tytul, tekst, poziom = _poziom_z_argumentow(args, kwargs)

    if poziom == Qgis.Critical:
        _stan['blad'] = True
    elif poziom == Qgis.Success:
        _stan['sukces'] = True
    elif poziom == Qgis.Warning:
        _stan['ostrzezenie'] = True

    loguj(f'{tytul}: {tekst}' if tytul else str(tekst), poziom)

    iface = _iface()
    if iface is not None:
        iface.messageBar().pushMessage(*args, **kwargs)


def anulowano(powod='anulowano przez użytkownika'):
    """Akcja przerwana przez użytkownika (zamknięte okno, brak wyboru)."""
    _stan['anulowano'] = True
    loguj(powod)
    return False


def uruchom(nazwa, funkcja):
    """Wykonuje akcję wtyczki z obsługą komunikatów start/koniec/błąd."""
    _stan.update(akcja=nazwa, blad=False, sukces=False,
                 ostrzezenie=False, anulowano=False)
    QgsMessageLog.logMessage(f'▶ {nazwa} – start', ZAKLADKA, Qgis.Info)
    iface = _iface()
    try:
        wynik = funkcja()
    except Exception as e:
        QgsMessageLog.logMessage(
            f'✖ {nazwa} – błąd: {e}\n{traceback.format_exc()}',
            ZAKLADKA, Qgis.Critical)
        iface.messageBar().pushMessage(
            nazwa, f'błąd: {e} (szczegóły w logu, zakładka LCH)',
            Qgis.Critical)
        _stan['akcja'] = None
        return

    if _stan['blad']:
        QgsMessageLog.logMessage(
            f'■ {nazwa} – przerwano z błędem', ZAKLADKA, Qgis.Critical)
    elif _stan['anulowano'] or wynik is False:
        QgsMessageLog.logMessage(
            f'■ {nazwa} – przerwano', ZAKLADKA, Qgis.Info)
    else:
        dopisek = ' z ostrzeżeniami' if _stan['ostrzezenie'] else ''
        QgsMessageLog.logMessage(
            f'✔ {nazwa} – zakończono{dopisek}', ZAKLADKA, Qgis.Success)
        if not _stan['sukces']:
            tekst = 'zakończono'
            if dopisek:
                tekst += dopisek + ' (szczegóły w logu, zakładka LCH)'
            iface.messageBar().pushMessage(nazwa, tekst, Qgis.Success)
    _stan['akcja'] = None
