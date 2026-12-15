import os
from qgis.core import (
    QgsProject, Qgis, QgsVectorFileWriter, QgsVectorLayer,
    QgsCoordinateReferenceSystem, QgsFeatureRequest, QgsField,
)
from PyQt5.QtCore import QMetaType
from PyQt5.QtWidgets import QInputDialog
import processing


from .komunikaty import komunikat


def uzupelnij_municip_community(iface, warstwa):
    """Dodaje pola MUNICIP/COMMUNITY (jeśli brak) i uzupełnia je na
    podstawie pola adresowego (G5IDD -> IDENTYFIKA -> IDKONTURU -> pytanie
    dialogiem). Zwraca True po powodzeniu, False jeśli przerwano."""

    # 1. Dodaj MUNICIP i COMMUNITY jeśli brak
    pola_nazwy = [f.name() for f in warstwa.fields()]
    do_dodania = []
    if 'MUNICIP' not in pola_nazwy:
        do_dodania.append(QgsField('MUNICIP', QMetaType.Type.QString, len=3))
    if 'COMMUNITY' not in pola_nazwy:
        do_dodania.append(QgsField('COMMUNITY', QMetaType.Type.QString, len=4))

    if do_dodania:
        warstwa.startEditing()
        warstwa.dataProvider().addAttributes(do_dodania)
        warstwa.updateFields()
        warstwa.commitChanges()

    # 2. Uzupełnij MUNICIP i COMMUNITY z pola adresowego
    flds_map = {x.name().upper(): x.name()
                for x in warstwa.dataProvider().fields().toList()}
    znane = ['G5IDD', 'IDENTYFIKA', 'IDKONTURU', 'IDDZIALKI']
    pole = next((flds_map[k] for k in znane if k in flds_map), None)
    if pole is None:
        kols = sorted(warstwa.dataProvider().fieldNameMap().keys())
        dlg = QInputDialog(iface.mainWindow())
        dlg.setWindowTitle(
            f'Warstwa {warstwa.name()}: wybierz kolumnę z adresem '
            'administracyjnym')
        dlg.setLabelText(
            f'W warstwie {warstwa.name()} nie znaleziono kolumny '
            f'{" / ".join(znane)}.\n'
            'Wskaż kolumnę z identyfikatorem typu 120106_5.0001.123 - '
            'z niej zostaną uzupełnione\n'
            'pola MUNICIP (znaki 5-8) i COMMUNITY (znaki 10-13).')
        dlg.setComboBoxItems(kols)
        dlg.resize(500, dlg.height())
        if not dlg.exec_():
            return False
        pole = dlg.textValue()

    fnm = warstwa.dataProvider().fieldNameMap()
    sl = {}
    pominiete = 0
    for feat in warstwa.getFeatures(
            QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry)):
        adr = feat[pole]
        if adr and len(str(adr)) >= 14:
            sl[feat.id()] = {
                fnm['COMMUNITY']: str(adr)[9:13],
                fnm['MUNICIP']: str(adr)[4:8].replace('_', ''),
            }
        else:
            pominiete += 1

    warstwa.startEditing()
    warstwa.dataProvider().changeAttributeValues(sl)
    warstwa.commitChanges()

    komunikat(
        'OK',
        f'{warstwa.name()}: uzupełniono MUNICIP/COMMUNITY z kolumny '
        f'{pole} ({len(sl)} obiektów)',
        Qgis.Info)
    if pominiete:
        komunikat(
            'UWAGA',
            f'{warstwa.name()}: {pominiete} obiektów z pustą lub za krótką '
            f'wartością w kolumnie {pole} - MUNICIP/COMMUNITY nieuzupełnione',
            Qgis.Warning)
    return True


def przetworz_klu(klu, kat):
    """Z podanej warstwy KLU (z uzupełnionym MUNICIP/COMMUNITY) tworzy w
    katalogu kat pliki KLU_AFT.shp i KLU_LFT.shp. Zwraca parę warstw
    (klu_aft, klu_lft) wczytanych z dysku."""

    klu_aft_path = os.path.join(kat, 'KLU_AFT.shp')
    crs = QgsCoordinateReferenceSystem('epsg:2180')
    QgsVectorFileWriter.writeAsVectorFormat(
        klu, klu_aft_path, 'UTF-8', crs, 'ESRI Shapefile')
    klu_aft = QgsVectorLayer(klu_aft_path, 'KLU_AFT', 'ogr')

    klu_lft_path = os.path.join(kat, 'KLU_LFT.shp')
    processing.run('model:klu_aft2klu_lft', {
        'kluaft': klu_aft_path,
        'qgis:deleteduplicategeometries_1:KLU_LFT': klu_lft_path,
    })
    klu_lft = QgsVectorLayer(klu_lft_path, 'KLU_LFT', 'ogr')

    return klu_aft, klu_lft


def przygotuj_klu_lft(iface):
    # 1. Znajdź warstwę KLU* w TOC
    klu = None
    for lyr in QgsProject.instance().mapLayers().values():
        if lyr.name().upper().startswith('KLU'):
            klu = lyr
            break

    if not klu:
        komunikat(
            'BŁĄD', 'Nie znaleziono warstwy KLU w TOC', Qgis.Critical)
        return

    kat = os.path.dirname(klu.dataProvider().dataSourceUri().split("|")[0])

    if not uzupelnij_municip_community(iface, klu):
        return

    klu_aft, klu_lft = przetworz_klu(klu, kat)
    QgsProject.instance().addMapLayer(klu_aft)
    QgsProject.instance().addMapLayer(klu_lft)

    komunikat(
        'OK', 'KLU_AFT i KLU_LFT przygotowane', Qgis.Success)
