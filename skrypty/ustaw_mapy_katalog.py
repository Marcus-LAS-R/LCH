from datetime import datetime
import os
from PyQt5.QtWidgets import QFileDialog, QInputDialog

from qgis.core import QgsProject, Qgis, QgsLayoutExporter

from .ustaw_mape import UstawMape, dopisz_ark_do_nazwy
from .ustaw_mape import ustaw_leg as ustaw_leg_poj
from .eksportuj_mapy_katalog import rodzaje_layoutow, folder_atlasow
from .baza_wrapper import zapytaj_stan_na
from .pomocnicze import domyslny_folder_gminy


from .komunikaty import komunikat, anulowano


def ustaw_mapy(iface):
    projects_folder = QFileDialog.getExistingDirectory(
        iface.mainWindow(), "Wybierz katalog gminy: ",
        domyslny_folder_gminy())
    if not projects_folder:
        return anulowano()

    # stworz folder plotowania oIle nie istnieje
    plot_folder = os.path.abspath(
        os.path.join(projects_folder, '..', '..', 'PLOTOWANIE'))
    if not os.path.exists(plot_folder):
        os.mkdir(plot_folder)

    # znajdz wszystkie projekty w podanym katalogu.
    projectPaths = []
    for root, dirs, files in os.walk(projects_folder):
        projectPaths += [
            os.path.join(root, f) for f in files
            if f[-3:] in ['qgs', 'qgz'] and 'MAPA' in f]

    wykonane = 0
    bledne = 0
    # wylacz rysowania mapy w trakcie ustawiania layoutow
    proj = QgsProject.instance()
    stan_na, ok = zapytaj_stan_na(None, kat=projects_folder)
    if not ok:
        return anulowano()

    iface.mapCanvas().setRenderFlag(False)
    for projectPath in sorted(projectPaths):
        proj.read(projectPath)
        u = UstawMape(iface)
        if u.sprawdz_warstwy():
            if u.znajdz_bazy():
                u.pobierz_meta()
                u.zmien_meta(stan_na)
                if not u.przesun_elem():
                    bledne += 1
                    continue

                zapisz_sciezka = projectPath
                if u.arkusze:
                    zapisz_sciezka = dopisz_ark_do_nazwy(projectPath)

                proj.write(zapisz_sciezka)
                if zapisz_sciezka != projectPath and os.path.isfile(projectPath):
                    os.remove(projectPath)
                wykonane += 1

                folder_nazwa = projectPath.split(os.sep)[-2]
                for lay in u.layouty_do_eksportu:
                    nazwa = folder_nazwa + '_' + lay.name()
                    exporter = QgsLayoutExporter(lay)
                    exporter.exportToImage(
                        os.path.join(plot_folder, nazwa+'.jpg'),
                        QgsLayoutExporter.ImageExportSettings())

            else:
                bledne += 1
        else:
            bledne += 1

    iface.mapCanvas().setRenderFlag(True)
    if wykonane > 0 and bledne == 0:
        komunikat(
            'OK', 'Ustawiono map: '+str(wykonane),
            Qgis.Success)
    else:
        komunikat(
            'PROBLEMY', 'Ustawiono map: '+str(wykonane) +
            ' błędów/problemów: ' + str(bledne),
            Qgis.Warning)


def ustaw_leg(iface):
    projects_folder = QFileDialog.getExistingDirectory(
        iface.mainWindow(), "Wybierz katalog: ")
    if not projects_folder:
        return anulowano()

    # PDF legend tam, gdzie "Eksportuj mapy (katalog)" kladzie atlasy:
    # PLOTOWANIE/<gmina>/Atlasy, gdy gmina ma tez mapy, inaczej wprost
    # PLOTOWANIE/<gmina> (gmina = nazwa wskazanego katalogu)
    wszystkie = []
    for root, dirs, files in os.walk(projects_folder):
        wszystkie += [os.path.join(root, f) for f in files
                      if f[-3:] in ['qgs', 'qgz']]
    projectPaths = [p for p in wszystkie
                    if os.path.basename(p)[:3] == 'LEG']

    gmina_folder = os.path.join(
        os.path.abspath(os.path.join(projects_folder, '..', '..',
                                     'PLOTOWANIE')),
        os.path.basename(os.path.normpath(projects_folder)))
    _, ma_mapy = rodzaje_layoutow(wszystkie)
    plot_folder = folder_atlasow(gmina_folder, ma_mapy)
    if not os.path.exists(plot_folder):
        os.makedirs(plot_folder)

    # wylacz rysowania mapy w trakcie ustawiania layoutow
    iface.mapCanvas().setRenderFlag(False)
    proj = QgsProject.instance()

    wykonane = 0
    bledne = 0
    for projectPath in sorted(projectPaths):
        proj.read(projectPath)
        mn = QgsProject.instance().layoutManager()
        lay = mn.layouts()[0]
        if lay.name()[:3] == 'LEG':
            ustaw_leg_poj(iface)
            wykonane += 1
            proj.write()
            nazwa = projectPath.split(os.sep)[-2] + '_' + lay.name()
            print(nazwa)
            pg_coll = lay.pageCollection()
            exporter = QgsLayoutExporter(lay)
            res = exporter.exportToPdf(
                os.path.join(plot_folder, nazwa + '.pdf'),
                QgsLayoutExporter.PdfExportSettings())
            if not res == QgsLayoutExporter.Success:
                bledne += 1


    iface.mapCanvas().setRenderFlag(True)
    if wykonane > 0:
        komunikat(
            'OK', f'Ustawiono legend: {wykonane}, babole: {bledne}',
            Qgis.Success)
    else:
        komunikat(
            'PROBLEMY', 'Ustawiono map: '+str(wykonane),
            Qgis.Warning)
