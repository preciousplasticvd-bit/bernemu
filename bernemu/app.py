"""Interface BernEMU : relie la logique (Python) à l'affichage (QML)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import (Property, QObject, QProcess, QThread, QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine

from . import __version__, engines, gamepads
from .awake import INTERVAL_MS, Awake
from .library import Library
from .scanner import scan
from .systems import BY_ID, SYSTEMS

HERE = Path(__file__).resolve().parent
DEMO = HERE / "data" / "bernemu-demo.nes"


class ScanThread(QThread):
    done = Signal(object)

    def __init__(self, folder: str, parent=None):
        super().__init__(parent)
        self.folder = folder

    def run(self):
        result = scan(self.folder)
        result.games = engines.arcade_titles(result.games)
        self.done.emit(result)


class LaunchThread(QThread):
    """Prépare le jeu sans figer la fenêtre : un disque PS1 prend quelques secondes."""
    done = Signal(object)               # commande, ou texte d'erreur

    def __init__(self, system, path: str, disc: int, resume: bool, parent=None):
        super().__init__(parent)
        self.system, self.path, self.disc, self.resume = system, path, disc, resume

    def run(self):
        try:
            self.done.emit(engines.launch_command(self.system, self.path,
                                                  self.disc, self.resume))
        except (engines.LaunchError, OSError) as e:
            self.done.emit(str(e))


class Backend(QObject):
    changed = Signal()
    busyChanged = Signal()
    padsChanged = Signal()
    message = Signal(str, str)          # titre, texte

    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self._busy = ""
        self._system = ""
        self._search = ""
        self._pads: list[str] = []
        self._available = engines.available_packages()
        self._game: QProcess | None = None
        self._install: QProcess | None = None
        self._scan: ScanThread | None = None
        self._launch: LaunchThread | None = None
        self._log = ""
        if DEMO.exists():
            library.add([(str(DEMO), "Démo BernEMU", "nes")])
        self._timer = QTimer(self, interval=2000)
        self._timer.timeout.connect(self._poll_pads)
        self._timer.start()
        self._poll_pads()
        self._awake = Awake()
        self._awake_timer = QTimer(self, interval=INTERVAL_MS)
        self._awake_timer.timeout.connect(self._awake.poke)

    # --- données affichées -------------------------------------------------
    @Property("QVariantList", notify=changed)
    def systems(self):
        counts, out = self.library.counts(), []
        for s in SYSTEMS:
            engine = engines.ready_engine(s)
            if engine and engines.missing_bios(s, engine):
                state = "bios"
            elif engine:
                state = "ready"
            elif engines.packages_for(s, self._available) or engines.flatpak_for(s) or engines.appimage_for(s):
                state = "install"
            else:
                state = "none"
            note = s.bios.note if state == "bios" else s.note
            out.append({"id": s.id, "name": s.name, "state": state, "note": note,
                        "source": self._source(s), "url": s.bios.url if s.bios else "",
                        "count": counts.get(s.id, 0)})
        return out

    def _source(self, system) -> str:
        if engines.packages_for(system, self._available):
            return "les dépôts de MX Linux"
        if engines.flatpak_for(system):
            return "Flathub, un catalogue d'applications Linux (300 Mo ou plus)"
        image = engines.appimage_for(system)
        size = f" (environ {image.megabytes} Mo)" if image else ""
        return "la page officielle de ses développeurs" + size

    @Property("QVariantList", notify=changed)
    def games(self):
        ready, out = {}, []
        for g in self.library.games(self._system, self._search):
            system = BY_ID.get(g["system"])
            if not system:
                continue
            if system.id not in ready:
                ready[system.id] = engines.ready_engine(system)
            count = engines.disc_count(system, ready[system.id], g["path"])
            disc = min(engines.sessions().last_disc(g["path"]), count - 1) if count > 1 else 0
            out.append(dict(g, systemName=system.name, discs=count, disc=disc))
        return out

    @Property(str, notify=changed)
    def system(self):
        return self._system

    @Property(str, notify=busyChanged)
    def busy(self):
        return self._busy

    @Property("QStringList", notify=padsChanged)
    def pads(self):
        return self._pads

    @Property(str, constant=True)
    def version(self):
        return __version__

    @Property(str, constant=True)
    def biosDir(self):
        return str(engines.BIOS_DIR)

    # --- actions ------------------------------------------------------------
    def _set_busy(self, text: str):
        self._busy = text
        self.busyChanged.emit()

    def _poll_pads(self):
        pads = [p.name for p in gamepads.connected()]
        if pads != self._pads:
            self._pads = pads
            self.padsChanged.emit()

    @Slot(str)
    def showSystem(self, system_id: str):
        self._system = system_id
        self.changed.emit()

    @Slot(str)
    def search(self, text: str):
        self._search = text
        self.changed.emit()

    @Slot(int)
    def toggleFavorite(self, game_id: int):
        self.library.toggle_favorite(game_id)
        self.changed.emit()

    @Slot(int)
    def removeGame(self, game_id: int):
        self.library.remove(game_id)
        self.changed.emit()

    @Slot(QUrl)
    def importFolder(self, url: QUrl):
        if self._busy:
            return
        self._set_busy("Recherche des jeux…")
        self._scan = ScanThread(url.toLocalFile(), self)
        self._scan.done.connect(self._scanned)
        self._scan.start()

    def _scanned(self, result):
        self.library.forget(result.unknown)
        added = self.library.add(result.games)
        self._set_busy("")
        self.changed.emit()
        text = f"{added} nouveau(x) jeu(x), {len(result.games) - added} déjà présent(s)."
        if result.unknown:
            text += (f"\n\n{len(result.unknown)} fichier(s) non reconnu(s). Range-les dans un dossier "
                     "au nom de la console, par exemple « psx » ou « mame », puis réimporte. "
                     "Un .rar, ou une archive qui contient d'autres archives, doit d'abord être extrait.\n")
            text += "\n".join("• " + Path(p).name for p in result.unknown[:5])
        self.message.emit("Import terminé", text)

    @Slot(str)
    def install(self, system_id: str):
        if self._busy:
            return
        system = BY_ID[system_id]
        try:
            command = engines.install_command(system, self._available)
        except engines.LaunchError as e:
            self.message.emit("Installation impossible", str(e))
            return
        self._set_busy(f"Installation pour {system.name}…")
        p = self._install = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        p.finished.connect(lambda code, _s: self._installed(system, code))
        p.errorOccurred.connect(lambda err: err == QProcess.FailedToStart
                                and self._installed(system, -1))
        p.start(command[0], command[1:])

    def _installed(self, system, code):
        output = bytes(self._install.readAll()).decode("utf-8", "replace").strip()
        self._set_busy("")
        self.changed.emit()
        if engines.ready_engine(system):
            if engines.missing_bios(system, engines.ready_engine(system)):
                self.message.emit("L'émulateur est installé", system.bios.note)
            else:
                self.message.emit("C'est prêt", f"Tu peux maintenant jouer sur {system.name}.")
        elif code in (126, 127):
            self.message.emit("Installation annulée", "Le mot de passe n'a pas été confirmé.")
        elif engines.appimage_for(system):
            self.message.emit("L'installation a échoué",
                              "Vérifie ta connexion Internet, puis réessaie.\n\n" + output[-600:])
        else:
            self.message.emit("L'installation a échoué",
                              "Vérifie ta connexion Internet et ouvre MX Updater pour mettre à jour "
                              "la liste des paquets, puis réessaie.\n\n" + output[-600:])

    @Slot(int, result=bool)
    def canResume(self, game_id: int) -> bool:
        """Vrai si la dernière partie a été quittée avec Échap."""
        game = self.library.get(game_id)
        return bool(game and engines.sessions().saved_state(game["path"]))

    @Slot(int)
    def play(self, game_id: int):
        """Démarre le jeu, sur le dernier disque utilisé s'il en a plusieurs."""
        game = next((g for g in self.games if g["id"] == game_id), None)
        self.playDisc(game_id, game["disc"] if game else 0, False)

    @Slot(int, int, bool)
    def playDisc(self, game_id: int, disc: int, resume: bool):
        if self._busy:
            return
        game = self.library.get(game_id)
        if not game:
            return
        saved = engines.sessions().saved_state(game["path"])
        swap = bool(saved and saved[1] != disc)
        self._set_busy(f"Préparation de {game['title']}…")
        self._launch = LaunchThread(BY_ID[game["system"]], game["path"], disc, resume, self)
        self._launch.done.connect(lambda command: self._start(game, command, resume, swap))
        self._launch.start()

    def _start(self, game, command, resume=False, swap=False):
        if isinstance(command, str):
            self._set_busy("")
            self.message.emit(game["title"], command)
            return
        p = self._game = QProcess(self)
        p.setProcessChannelMode(QProcess.MergedChannels)
        self._log = ""
        p.readyRead.connect(self._read_log)
        p.finished.connect(lambda code, status: self._game_over(code, status))
        p.errorOccurred.connect(lambda err: err == QProcess.FailedToStart
                                and self._game_over(-1, QProcess.CrashExit))
        self.library.played(game["id"])
        self._set_busy(f"{game['title']} est en cours…")
        self._awake.poke()
        self._awake_timer.start()
        p.start(command[0], command[1:])
        if resume:
            helper = QProcess(p)            # s'arrête avec le jeu
            helper.start(sys.executable, [str(HERE / "discs.py"), *(["--swap"] if swap else [])])

    def _read_log(self):
        text = bytes(self._game.readAll()).decode("utf-8", "replace")
        self._log = (self._log + text)[-4000:]

    def _game_over(self, code, status):
        if not self._game:
            return
        self._awake_timer.stop()
        self._game.deleteLater()
        self._game = None
        self._set_busy("")
        self.changed.emit()
        if "ErrorDeviceLost" in self._log:
            self.message.emit("L'émulateur a perdu l'image",
                              "L'émulateur a planté pendant le rendu de ce jeu. Ton pilote graphique "
                              "n'est pas forcément en cause : essaie un autre jeu pour comparer.\n\n"
                              + self._log[-600:])
        elif code != 0 or status == QProcess.CrashExit or "Flycast has stopped:" in self._log:
            self.message.emit("Le jeu s'est arrêté avec une erreur",
                              self._log[-600:] or "L'émulateur n'a pas pu démarrer.")

    @Slot()
    def openBiosFolder(self):
        engines.BIOS_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(engines.BIOS_DIR)))

    @Slot()
    def refresh(self):
        self._available = engines.available_packages()
        self.changed.emit()


def main() -> int:
    # Transmis aux émulateurs : la disposition des boutons de centaines de manettes,
    # dont beaucoup sont inconnues de la version de SDL2 fournie par Debian.
    os.environ.setdefault("SDL_GAMECONTROLLERCONFIG_FILE",
                          str(HERE / "data" / "gamecontrollerdb.txt"))
    app = QGuiApplication(sys.argv)
    app.setApplicationName("BernEMU")
    app.setDesktopFileName("bernemu")
    app.setWindowIcon(QIcon(str(HERE / "data" / "bernemu.png")))
    backend = Backend(Library(engines.DATA / "library.db"))
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("backend", backend)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        return 1
    code = app.exec()
    del engine
    return code


if __name__ == "__main__":
    sys.exit(main())
