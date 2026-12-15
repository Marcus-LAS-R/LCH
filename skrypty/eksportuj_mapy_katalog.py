from qgis.core import QgsProject, Qgis, QgsLayoutExporter, QgsMessageLog
import os
from PyQt5.QtWidgets import (QFileDialog, QDialog, QDialogButtonBox,
                              QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                              QPushButton, QCheckBox)

PROG_PASA_MM = 420


from .komunikaty import komunikat, anulowano
from .pomocnicze import domyslny_folder_gminy


def _miesci_sie_w_A3(szer_mm, wys_mm):
    # 1 mm tolerancji na zaokrąglenia — ten sam próg co w drukuj_mapy_katalog
    return min(szer_mm, wys_mm) <= 298 and max(szer_mm, wys_mm) <= 421


def jest_legenda(lay):
    """Layout legendy atlasu (LEG*) - eksportowany razem z atlasami, nie
    jako mapa."""
    nazwa = lay.name().upper()
    return nazwa.startswith('LEG') or nazwa.endswith('LEG')


def rodzaje_layoutow(projectPaths):
    """(ma_atlas, ma_mapy) dla projektow gminy - atlas albo legenda atlasu
    to atlas, kazdy inny layout to mapa. Gdy sa oba rodzaje, PDF-y ida do
    podfolderow Mapy/Atlasy folderu gminy, inaczej wprost do folderu gminy.
    Wczytuje projekty do QgsProject.instance()."""
    ma_atlas = False
    ma_mapy = False
    proj = QgsProject.instance()
    for projectPath in sorted(projectPaths):
        proj.read(projectPath)
        for lay in proj.layoutManager().layouts():
            if lay.atlas().enabled() or jest_legenda(lay):
                ma_atlas = True
            else:
                ma_mapy = True
    return ma_atlas, ma_mapy


def folder_atlasow(gmina_folder, ma_mapy):
    """Folder PDF-ow atlasow i legend gminy (Atlasy, gdy sa tez mapy)."""
    if ma_mapy:
        return os.path.join(gmina_folder, 'Atlasy')
    return gmina_folder


def _usun_aux(pdf_path):
    """Usuwa sidecar .aux.xml, ktory GDAL dopisuje przy eksporcie PDF."""
    aux_path = pdf_path + '.aux.xml'
    if os.path.isfile(aux_path):
        os.remove(aux_path)


class _EksportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Eksportuj mapy (katalog)')
        self.setMinimumWidth(400)

        layout = QVBoxLayout()

        folder_layout = QHBoxLayout()
        folder_layout.addWidget(QLabel('Katalog projektów:'))
        self.folder_edit = QLineEdit(domyslny_folder_gminy())
        folder_layout.addWidget(self.folder_edit)
        btn = QPushButton('...')
        btn.setFixedWidth(30)
        btn.clicked.connect(self._wybierz_folder)
        folder_layout.addWidget(btn)
        layout.addLayout(folder_layout)

        self.chk_tiff = QCheckBox('Wyeksportuj TIFF')
        self.chk_tiff.setChecked(False)
        layout.addWidget(self.chk_tiff)

        self.chk_paruj = QCheckBox('Paruj pasy (2 mapy na arkuszu)')
        self.chk_paruj.setChecked(True)
        layout.addWidget(self.chk_paruj)

        przyciski = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        przyciski.accepted.connect(self.accept)
        przyciski.rejected.connect(self.reject)
        layout.addWidget(przyciski)

        self.setLayout(layout)

    def _wybierz_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, 'Wybierz katalog projektów:', self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    @property
    def folder(self):
        return self.folder_edit.text()

    @property
    def eksportuj_tiff(self):
        return self.chk_tiff.isChecked()

    @property
    def paruj_pasy(self):
        return self.chk_paruj.isChecked()


def eksportuj_mapy(iface):
    dlg = _EksportDialog(iface.mainWindow())
    if dlg.exec_() != QDialog.Accepted:
        return anulowano()

    projects_folder = dlg.folder
    if not projects_folder:
        return
    eksportuj_tiff = dlg.eksportuj_tiff
    paruj_pasy = dlg.paruj_pasy

    # PLOTOWANIE/<gmina> - folder gminy jest juz przygotowany przez
    # "Generuj strukture map" (struktura.py), gmina = nazwa katalogu
    # wskazanego w dialogu jako "Katalog projektow"
    plot_root = os.path.abspath(
        os.path.join(projects_folder, '..', '..', 'PLOTOWANIE'))
    gmina = os.path.basename(os.path.normpath(projects_folder))
    gmina_folder = os.path.join(plot_root, gmina)
    if not os.path.exists(gmina_folder):
        os.makedirs(gmina_folder)

    projectPaths = []
    for root, dirs, files in os.walk(projects_folder):
        projectPaths += [
            os.path.join(root, f) for f in files if f[-3:] in ['qgs', 'qgz']]

    proj = QgsProject.instance()

    # najpierw sprawdz, czy wsrod projektow wystepuja oba typy layoutow
    # (mapa pogladowa i atlas) - jesli tak, eksport rozbijamy na podfoldery
    # Mapy/Atlasy w folderze gminy, w przeciwnym razie piszemy wprost do
    # folderu gminy. Legenda atlasu (LEG*) liczy sie jak atlas.
    ma_atlas, ma_mapy = rodzaje_layoutow(projectPaths)

    if ma_atlas and ma_mapy:
        folder_mapy = os.path.join(gmina_folder, 'Mapy')
        folder_atlasy = os.path.join(gmina_folder, 'Atlasy')
        if not os.path.exists(folder_mapy):
            os.makedirs(folder_mapy)
        if not os.path.exists(folder_atlasy):
            os.makedirs(folder_atlasy)
    else:
        folder_mapy = gmina_folder
        folder_atlasy = gmina_folder

    wykonane = 0
    bledne = 0
    pomiete = []
    pasy = []  # (nazwa, pdf_path, width_mm, height_mm) — single-page, nie-atlas

    iface.mapCanvas().setRenderFlag(False)
    wymiary = [['nazwa', 'wys', 'szer']]
    for projectPath in sorted(projectPaths):
        proj.read(projectPath)
        layouts = QgsProject.instance().layoutManager().layouts()
        if not layouts:
            pomiete.append(os.path.basename(projectPath))
            continue

        for lay in layouts:
            lay.renderContext().setDpi(500)
            nazwa = projectPath.split(os.sep)[-2] + '_' + lay.name()
            QgsMessageLog.logMessage(nazwa, 'LCH', Qgis.Info)
            pg_coll = lay.pageCollection()
            wys_mm = pg_coll.maximumPageSize().height()
            szer_mm = pg_coll.maximumPageWidth()
            wymiary.append([nazwa, str(wys_mm), str(szer_mm)])

            exporter = QgsLayoutExporter(lay)
            if lay.atlas().enabled():
                pdf_path = os.path.join(folder_atlasy, nazwa + '.pdf')
                pdf_sett = QgsLayoutExporter(
                    lay.atlas().layout()).PdfExportSettings()
                res = exporter.exportToPdf(
                    lay.atlas(),
                    pdf_path,
                    settings=pdf_sett)
                if res != QgsLayoutExporter.Success:
                    bledne += 1
                else:
                    wykonane += 1
                    _usun_aux(pdf_path)

            elif jest_legenda(lay):
                # legenda atlasu - razem z atlasami, bez _A3 i par _x2
                pdf_path = os.path.join(folder_atlasy, nazwa + '.pdf')
                res = exporter.exportToPdf(
                    pdf_path,
                    QgsLayoutExporter.PdfExportSettings())
                if res != QgsLayoutExporter.Success:
                    bledne += 1
                else:
                    wykonane += 1
                    _usun_aux(pdf_path)

            else:
                # Mapy mieszczące się na A3 dostają przyrostek _A3 w nazwie pliku
                nazwa_pliku = nazwa + ('_A3' if _miesci_sie_w_A3(szer_mm, wys_mm) else '')
                pdf_path = os.path.join(folder_mapy, nazwa_pliku + '.pdf')
                res = exporter.exportToPdf(
                    pdf_path,
                    QgsLayoutExporter.PdfExportSettings())
                if res != QgsLayoutExporter.Success:
                    bledne += 1
                else:
                    wykonane += 1
                    _usun_aux(pdf_path)
                    # pary _x2 tylko dla wielkiego formatu - A3/A4 ida na
                    # osobne drukarki jako oryginal
                    if min(szer_mm, wys_mm) < PROG_PASA_MM and \
                            not _miesci_sie_w_A3(szer_mm, wys_mm):
                        pasy.append((nazwa_pliku, pdf_path, szer_mm, wys_mm))

                if eksportuj_tiff:
                    res = exporter.exportToImage(
                        os.path.join(folder_mapy, nazwa_pliku + '.tif'),
                        QgsLayoutExporter.ImageExportSettings())
                    if res != QgsLayoutExporter.Success:
                        bledne += 1
                    else:
                        wykonane += 1

    fwys = open(os.path.join(gmina_folder, 'wymiary.txt'), 'w')
    fwys.write('\n'.join(['\t'.join(x) for x in wymiary]))
    fwys.close()

    # pary _x2 zawsze obok folderu gminy: PLOTOWANIE/<gmina>_x2
    if paruj_pasy and pasy:
        _polacz_pasy(pasy, gmina_folder + '_x2')

    iface.mapCanvas().setRenderFlag(True)
    if pomiete:
        QgsMessageLog.logMessage(
            'Pominięte (brak layoutu): ' + ', '.join(pomiete), 'LCH', Qgis.Warning)
    if wykonane > 0 and bledne == 0 and not pomiete:
        komunikat(
            'OK', 'Wyeksportowano map: ' + str(wykonane), Qgis.Success)
    else:
        msg = 'Wyeksportowano: ' + str(wykonane)
        if bledne:
            msg += ', błędów: ' + str(bledne)
        if pomiete:
            msg += ', pominięto (brak layoutu): ' + str(len(pomiete))
        komunikat('PROBLEMY', msg, Qgis.Warning)


def _polacz_pasy(pasy, plot_folder):
    try:
        from pypdf import PdfReader, PdfWriter, Transformation
    except ImportError:
        QgsMessageLog.logMessage(
            'Brak biblioteki pypdf — pomijam dublowanie pasów.', 'LCH', Qgis.Warning)
        return

    os.makedirs(plot_folder, exist_ok=True)
    for m in pasy:
        _dubluj(m, plot_folder)


def _dubluj(m, plot_folder):
    from pypdf import PdfReader, PdfWriter, Transformation

    nazwa, path, szer_mm, wys_mm = m
    page = PdfReader(path).pages[0]
    w = float(page.mediabox.width)
    h = float(page.mediabox.height)

    writer = PdfWriter()

    if szer_mm <= wys_mm:  # pionowy pas → dwie kopie obok siebie
        new_page = writer.add_blank_page(w * 2, h)
        new_page.merge_transformed_page(page, Transformation())
        new_page.merge_transformed_page(page, Transformation().translate(w, 0))
    else:  # poziomy pas → dwie kopie jedna pod drugą
        new_page = writer.add_blank_page(w, h * 2)
        new_page.merge_transformed_page(page, Transformation().translate(0, h))
        new_page.merge_transformed_page(page, Transformation())

    # Para musi nazywać się NAZWA_x2.pdf — tak szuka jej drukuj_mapy_katalog
    out_name = nazwa + '_x2.pdf'
    with open(os.path.join(plot_folder, out_name), 'wb') as f:
        writer.write(f)
    QgsMessageLog.logMessage('Zdublowano: ' + out_name, 'LCH', Qgis.Info)
