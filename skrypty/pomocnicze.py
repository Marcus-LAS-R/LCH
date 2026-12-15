import processing  # noqa
import os
import platform
import glob
from qgis.core import QgsProject, Qgis, QgsCoordinateReferenceSystem, \
    QgsCoordinateTransform, QgsGeometry, QgsPointXY, QgsFeature, \
    QgsVectorLayer, QgsVectorFileWriter, QgsFeatureRequest, QgsWkbTypes, \
    QgsField
from PyQt5.QtWidgets import QFileDialog
from PyQt5.QtCore import QMetaType


from .komunikaty import komunikat, loguj


def folder_gminy(warstwa):
    '''Folder gminy (ten z podfolderem OGOLNE) ustalony z lokalizacji
    warstwy:
    1) warstwa w _MAPY/<gmina>/<obreb>/SHP -> _MAPY/<gmina>
    2) warstwa w _MAPY/SHP -> _MAPY/* z OGOLNE (jedna gmina albo ta,
       której kod = MUNICIP z warstwy)
    Zwraca ścieżkę albo None.'''
    if warstwa is None:
        return None
    kat = os.path.dirname(os.path.abspath(
        warstwa.dataProvider().dataSourceUri().split('|')[0]))

    # 1) folder obrebu: .../<gmina>/<obreb>/SHP
    gmina = os.path.dirname(os.path.dirname(kat))
    if os.path.isdir(os.path.join(gmina, 'OGOLNE')):
        return gmina

    # 2) wspolny SHP w _MAPY: rodzenstwo z podfolderem OGOLNE
    gminy = [os.path.dirname(x) for x in
             sorted(glob.glob(os.path.join(os.path.dirname(kat), '*',
                                           'OGOLNE')))
             if os.path.isdir(x)]
    if len(gminy) == 1:
        return gminy[0]
    if len(gminy) > 1:
        try:
            municip = str(next(warstwa.getFeatures())['MUNICIP'])
        except Exception:
            municip = ''
        pasujace = [g for g in gminy
                    if municip and os.path.basename(g).split('_')[0] ==
                    municip]
        if len(pasujace) == 1:
            return pasujace[0]

    loguj(f'Nie ustalono folderu gminy (z OGOLNE) dla warstwy '
          f'{warstwa.name()} w {kat}', Qgis.Warning)
    return None


def domyslny_folder_gminy():
    '''Folder gminy ustalony z warstwy w TOC (ODDZ, potem WYDZ_POL, potem
    pierwsza wektorowa) - do podpowiadania w oknach wyboru katalogu.
    Zwraca ścieżkę albo '' gdy nie da się ustalić.'''
    proj = QgsProject.instance()
    odniesienie = (proj.mapLayersByName('ODDZ')
                   or proj.mapLayersByName('WYDZ_POL')
                   or [x for x in proj.mapLayers().values()
                       if isinstance(x, QgsVectorLayer)]
                   or [None])[0]
    return folder_gminy(odniesienie) or ''


class SciezkaKonfiguracyjna:
    """Odczytuje/zapisuje pojedynczą ścieżkę pod danym kluczem we wspólnym
    pliku sciezki_konfiguracyjne.txt (jedna linia na klucz: KLUCZ=ścieżka).
    Jeśli zapisana ścieżka nie istnieje albo brakuje w niej któregoś z
    wymaganych_podfolderow, traktuje to jak brak i pyta ponownie."""

    PLIK = os.path.join(os.path.dirname(__file__),
                         'sciezki_konfiguracyjne.txt')

    def __init__(self, klucz, pytanie, wymagane_podfoldery=None):
        self.klucz = klucz
        self.pytanie = pytanie
        self.wymagane_podfoldery = wymagane_podfoldery or []
        self.sciezka = ''
        self.wczytaj()

    def _odczytaj_wszystkie(self):
        wpisy = {}
        if os.path.isfile(self.PLIK):
            for linia in open(self.PLIK, encoding='utf-8'):
                linia = linia.rstrip('\r\n')
                if '=' in linia:
                    k, _, v = linia.partition('=')
                    wpisy[k] = v
        return wpisy

    def _zapisz_wszystkie(self, wpisy):
        with open(self.PLIK, 'w', encoding='utf-8') as f:
            for k, v in wpisy.items():
                f.write(f'{k}={v}\n')

    def _poprawna(self, sciezka):
        if not sciezka or not os.path.isdir(sciezka):
            return False
        for pod in self.wymagane_podfoldery:
            if not os.path.isdir(os.path.join(sciezka, pod)):
                return False
        return True

    def wczytaj(self):
        wpisy = self._odczytaj_wszystkie()
        sciezka = wpisy.get(self.klucz, '')
        if not self._poprawna(sciezka):
            sciezka = QFileDialog.getExistingDirectory(
                None, self.pytanie, "c:\\")
            wpisy[self.klucz] = sciezka
            self._zapisz_wszystkie(wpisy)
        self.sciezka = sciezka


class WarstwyPomocnicze():
    def __init__(self, iface):
        self.iface = iface
        self._WARSTWY = {
            'ODDZIALY': 'LASY_INNE_AFT',
            'DROGI_LFT': 'DROGI_LFT',
            'F_OCHRONY': 'F_OCHRONY',
            'miejscowosci': 'MIEJSCOWOSCI_PFT',
            'NADLESNICTWA': 'NADLESNICTWA',
            'WODA_AFT': 'WODA_AFT',
            'RZEKI_LFT': 'RZEKI_LFT',
            'OSP_PFT': 'OSP_PFT',
        }
        self.maska = False
        self.oddz_kat = ''

        if platform.system()[:3] == 'Win':
            sc = SciezkaKonfiguracyjna(
                'PODRECZNIK',
                'Wskaż folder Mapy wewnątrz Podręcznika (ten, który '
                'zawiera podfoldery Szablony_map, pomocnicze itd.), '
                'NIE sam folder Podręcznik',
                wymagane_podfoldery=[
                    'Szablony_map', 'logotypy_do_wgrywania', 'pomocnicze'])
            if sc.sciezka is False:
                komunikat(
                    'BŁĄD',
                    'Niepoprawna ścieżka do folderu z danymi pomocniczymi',
                    Qgis.Critical)
                return
            self.kat_dane = os.path.join(sc.sciezka, 'pomocnicze')
        else:
            self.kat_dane = '/home/pawel/upul/_dane'

    def znajdz_oddz(self):
        self.oddz = QgsProject.instance().mapLayersByName('ODDZ')
        if len(self.oddz) != 1:
            komunikat(
                'BŁĄD', 'Nie znalazłem warstwy ODDZ w TOC!', Qgis.Critical)
            return False
        self.oddz = self.oddz[0]
        if not self.oddz.isValid():
            komunikat(
                'BŁĄD', 'Niepoprawna wartwa ODDZ!', Qgis.Critical)
            return False
        self.oddz_kat = os.path.dirname(
            self.oddz.dataProvider().dataSourceUri().split("|")[0])
        return True

    def sprawdz_maske(metoda):
        def wrap(*args):
            self = args[0]
            if len(self.maska) is not False:
                metoda(args[1])
            else:
                print('Najpierw musisz wygenerować maskę na podstawie oddz')
        return wrap

    def _zapisz_shp(self, warstwa, sciezka, crs):
        if not warstwa.isValid():
            return False
        transform_context = QgsProject.instance().transformContext()
        opcje = QgsVectorFileWriter.SaveVectorOptions()
        opcje.driverName = "ESRI Shapefile"
        opcje.fileEncoding = "UTF-8"
        if warstwa.crs() != crs:
            opcje.ct = QgsCoordinateTransform(
                warstwa.crs(), crs, QgsProject.instance())
        blad, opis_bledu, _, _ = QgsVectorFileWriter.writeAsVectorFormatV3(
            warstwa, sciezka, transform_context, opcje)
        if blad != QgsVectorFileWriter.NoError:
            komunikat(
                'BŁĄD', f'Nie udało się zapisać {sciezka}: {opis_bledu}',
                Qgis.Critical)
            return False
        return True

    def _dopisz_wydz_pol_do_lasy(self):
        lasy_path = os.path.join(self.kat, "LASY_INNE_AFT.shp")
        if not os.path.isfile(lasy_path):
            return

        wydz_lista = QgsProject.instance().mapLayersByName("WYDZ_POL")
        if not wydz_lista:
            return
        wydz = wydz_lista[0]

        lasy = QgsVectorLayer(lasy_path, "LASY_INNE_AFT", "ogr")
        if not lasy.isValid():
            return

        lasy.startEditing()
        pr = lasy.dataProvider()

        if 'TYP' not in [f.name() for f in lasy.fields()]:
            pr.addAttributes([QgsField('TYP', QMetaType.Type.QString, len=10)])
            lasy.updateFields()

        typ_idx = lasy.fields().indexOf('TYP')

        for feat in wydz.getFeatures():
            nowy = QgsFeature(lasy.fields())
            nowy.setGeometry(feat.geometry())
            nowy.setAttribute(typ_idx, 'PRYW')
            pr.addFeatures([nowy])

        lasy.commitChanges()

    def przygotuj_upul(self):
        self.pobierz_katalog()
        if not self.kat:
            return
        self.przygotuj_maske()
        for war in ['DROGI_LFT', 'ODDZIALY', 'F_OCHRONY', ]:
            self.przetnij_warstwe(war)

        self._dopisz_wydz_pol_do_lasy()

        obr_pliki = glob.glob(os.path.join(self.oddz_kat, 'OBR*.shp'))
        obr_lyr = QgsVectorLayer(obr_pliki[0], 'OBR', 'ogr') if obr_pliki \
            else None

        crs = QgsCoordinateReferenceSystem("epsg:2180")
        if obr_lyr is not None and obr_lyr.isValid():
            self._zapisz_shp(
                obr_lyr, os.path.join(self.kat, "OBREBY_AFT.shp"), crs)
        else:
            komunikat(
                'BŁĄD', 'Nie znalazłem pliku OBR w folderze SHP!',
                Qgis.Critical)

        gmin_pliki = glob.glob(os.path.join(self.oddz_kat, 'GMIN*.shp'))
        if gmin_pliki:
            gmin_lyr = QgsVectorLayer(gmin_pliki[0], 'gmin', 'ogr')
            if gmin_lyr.isValid():
                self._zapisz_shp(
                    gmin_lyr, os.path.join(self.kat, "GMINY_AFT.shp"), crs)

    def przygotuj_fochr(self):
        self.kat = self.oddz_kat
        self.przygotuj_maske()
        for war in ['F_OCHRONY', 'miejscowosci', 'WODA_AFT', 'RZEKI_LFT', ]:
            self.przetnij_warstwe(war)

    def przygotuj_ppoz(self):
        self.kat = self.oddz_kat
        self.przygotuj_maske()
        for war in ['OSP_PFT', 'miejscowosci', 'WODA_AFT', 'RZEKI_LFT', ]:
            self.przetnij_warstwe(war)

    def _folder_ogolne(self):
        '''Folder OGOLNE gminy jako domyślny katalog zapisu, a gdy nie da
        się go ustalić - folder ODDZ.'''
        gmina = folder_gminy(self.oddz)
        if gmina:
            return os.path.join(gmina, 'OGOLNE')
        return self.oddz_kat

    def pobierz_katalog(self):
        self.kat = QFileDialog.getExistingDirectory(
            self.iface.mainWindow(),
            "Katalog do zapisania danych:",
            self._folder_ogolne())

    def przygotuj_maske(self):
        maska_path = os.path.join(self.kat, "MASKA_AFT.shp")

        if os.path.isfile(maska_path):
            self.maska = QgsVectorLayer(maska_path, "MASKA_AFT", "ogr")
            return

        ext = self.oddz.extent()
        xmin = ext.xMinimum() - 2000
        xmax = ext.xMaximum() + 2000
        ymin = ext.yMinimum() - 2000
        ymax = ext.yMaximum() + 2000

        # warstwa maska z wagami
        self.maska = QgsVectorLayer(
            "Polygon?crs=epsg:2180&index=yes", "maska", "memory")
        self.maskaPr = self.maska.dataProvider()
        self.maska.startEditing()

        feat = QgsFeature()
        maskaPoly = [
            QgsPointXY(xmin, ymin),
            QgsPointXY(xmin, ymax),
            QgsPointXY(xmax, ymax),
            QgsPointXY(xmax, ymin),
        ]
        geom = QgsGeometry.fromPolygonXY([maskaPoly])
        feat.setGeometry(geom)
        self.maskaPr.addFeatures([feat])
        self.maska.commitChanges()

        # zapisz maske na dysku, moze bedzie potrzebna
        crs = QgsCoordinateReferenceSystem("epsg:2180")
        self._zapisz_shp(self.maska, maska_path, crs)
        self.maska = QgsVectorLayer(maska_path, "MASKA_AFT", "ogr")

    # @sprawdz_maske
    def przetnij_warstwe(self, war):
        if war not in self._WARSTWY:
            komunikat(
                'BŁĄD', 'Nierozpoznana warstwa', Qgis.Critical)
            return

        sc = glob.glob(os.path.join(self.kat_dane, war+'.shp'))
        if len(sc) > 0:
            warstwa = QgsVectorLayer(sc[0], 'ciecie', 'ogr')
            if warstwa.isValid():
                ext = self.maska.extent()
                req = QgsFeatureRequest().setFilterRect(ext)
                feats = [f for f in warstwa.getFeatures(req)]

                geom_type = QgsWkbTypes.geometryType(warstwa.wkbType())
                if geom_type == QgsWkbTypes.PointGeometry:
                    t = 'Point'
                elif geom_type == QgsWkbTypes.LineGeometry:
                    t = 'LineString'
                else:
                    t = 'Polygon'
                lyr = QgsVectorLayer(
                    t+"?crs=epsg:2180&index=yes", war, 'memory')
                lyr.startEditing()
                lyrPr = lyr.dataProvider()
                lyrPr.addAttributes(warstwa.dataProvider().fields().toList())
                lyr.updateFields()
                lyrPr.addFeatures(feats)
                lyr.commitChanges()
                crs = QgsCoordinateReferenceSystem("epsg:2180")
                self._zapisz_shp(
                    lyr, os.path.join(self.kat, self._WARSTWY[war]+'.shp'),
                    crs)

        else:
            komunikat(
                'BŁĄD', 'Nieodnalzłem warstwy '+war+' w kat. roboczym',
                Qgis.Critical)
            return

    def wytnij_maske(self):
        processing.run("native:difference", {
                            'INPUT': self.maska,
                            'OVERLAY': self.oddz,
                            'OUTPUT': os.path.join(
                                self.kat, 'MASKA_DIFF_AFT.shp'
                            )
            })
