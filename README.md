# BernEMU

Installe les émulateurs, range tes ROMs et lance tes jeux, sur MX Linux 25 (base Debian 13).

## Installer

    sudo apt install ./bernemu_0.1.12_all.deb

BernEMU apparaît ensuite dans le menu, section Jeux.

## Développer

| Commande | Effet |
| --- | --- |
| `python3 -m bernemu` | Lancer depuis les sources (PySide6 requis) |
| `python3 -m pytest` | Lancer les tests |
| `packaging/build-deb.sh` | Fabriquer le paquet .deb |
| `demo/build.sh` | Reconstruire le jeu de démonstration (cc65 requis) |

## Organisation

- `bernemu/systems.py` : catalogue des consoles et de leurs émulateurs
- `bernemu/scanner.py` : reconnaissance des ROMs, sans jamais les modifier
- `bernemu/library.py` : bibliothèque SQLite
- `bernemu/engines.py` : installation (APT, Flathub, AppImage officielle) et lancement
- `bernemu/fetch.py` : téléchargement d'une AppImage, vérifiée par taille et SHA-256
- `bernemu/gamepads.py` : réglage automatique des manettes (mednafen, mupen64plus, pcsxr, RPCS3)
- `bernemu/awake.py` : pas de mise en veille pendant un jeu
- `bernemu/app.py`, `bernemu/qml/` : interface
- `demo/` : petit jeu NES original, écrit pour BernEMU

Aucune ROM commerciale ni aucun BIOS n'est fourni. La licence du projet reste à choisir.
