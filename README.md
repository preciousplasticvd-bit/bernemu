# BernEMU

Installe les émulateurs, range tes ROMs et lance tes jeux, sur MX Linux 25 (base Debian 13).

![La fenêtre de BernEMU](docs/apercu.png)

BernEMU n'est pas un émulateur. Il installe les émulateurs libres qui existent déjà, les règle, reconnaît tes jeux et les lance en plein écran. L'interface est en français.

> Version de développement : elle n'a été essayée que sur un seul PC (MX Linux 25.4 Xfce, 64 bits, carte NVIDIA).

## Installer

    sudo apt install ./bernemu_0.1.12_all.deb

BernEMU apparaît ensuite dans le menu, section Jeux. Clique sur « Importer un dossier », choisis tes ROMs, puis « Installer » pour chaque console voulue. Les commandes en jeu sont dans « Comment ça marche ».

## Consoles

| Consoles | Émulateurs | Source |
| --- | --- | --- |
| NES, SNES, Genesis, Game Boy, Color et Advance | RetroArch | Debian |
| TurboGrafx-16 | Mednafen | Debian |
| Nintendo 64 | Mupen64Plus | Debian |
| PlayStation 1 | PCSXR | Debian |
| Neo Geo, arcade | MAME | Debian |
| PSP | PPSSPP | Flathub |
| Dreamcast | Flycast | AppImage officielle |
| PlayStation 3 | RPCS3 | AppImage officielle |
| Xbox 360 | Xenia Canary | AppImage officielle |

## Limites connues

- Xbox 360 est expérimental : certains jeux plantent, dont le premier Gears of War.
- PS1 sur plusieurs disques : le changement de disque a été essayé avec un jeu maison seulement.
- La PS3 demande le logiciel système officiel de Sony, à télécharger soi-même.
- Une session X11 est nécessaire pour changer de disque et empêcher la mise en veille.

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
- `bernemu/discs.py` : changement de disque en pleine partie sur PS1
- `bernemu/awake.py` : pas de mise en veille pendant un jeu
- `bernemu/app.py`, `bernemu/qml/` : interface
- `demo/` : petit jeu NES original, écrit pour BernEMU

## Licence

BernEMU est un logiciel libre, distribué sous licence [GNU GPL version 3](LICENSE) ou toute version ultérieure, sans aucune garantie. La liste des manettes vient de [SDL_GameControllerDB](https://github.com/mdqinc/SDL_GameControllerDB) (licence zlib). Les émulateurs sont téléchargés depuis leurs sources officielles et gardent leurs propres licences.

Aucune ROM commerciale ni aucun BIOS n'est fourni, et le projet n'aide pas à en trouver. N'utilise que des jeux que tu as le droit d'utiliser.

BernEMU n'est ni affilié à Nintendo, Sony, Sega, Microsoft, SNK ou NEC, ni approuvé par eux. Les noms des consoles servent seulement à indiquer la compatibilité et appartiennent à leurs propriétaires.
