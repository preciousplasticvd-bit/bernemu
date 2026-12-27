"""Télécharge un émulateur publié en AppImage par ses propres développeurs.

Lancé à part par BernEMU : python3 fetch.py <dépôt GitHub> <motif du nom> <destination>
Le fichier n'est rendu utilisable que si sa taille et son empreinte SHA-256
correspondent à celles que GitHub annonce pour ce dépôt.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from fnmatch import fnmatchcase
from pathlib import Path

HEADERS = {"User-Agent": "BernEMU", "Accept": "application/vnd.github+json"}


class FetchError(Exception):
    """Problème à montrer tel quel à l'utilisateur."""


def pick(release: dict, repo: str, pattern: str) -> tuple[str, int, str]:
    """Adresse, taille et empreinte du fichier à prendre dans une publication."""
    for asset in release.get("assets", []):
        if not fnmatchcase(asset.get("name", ""), pattern):
            continue
        url, digest = asset.get("browser_download_url", ""), asset.get("digest") or ""
        if not url.startswith(f"https://github.com/{repo}/releases/download/"):
            raise FetchError("L'adresse de téléchargement n'est pas celle du dépôt officiel.")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise FetchError("L'empreinte du fichier est absente : impossible de le vérifier.")
        return url, int(asset["size"]), digest[7:]
    raise FetchError("Aucun fichier pour ce type de PC dans la dernière version publiée.")


def download(url: str, size: int, sha256: str, target: Path, opener=urllib.request.urlopen) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < size + 200_000_000:
        raise FetchError(f"Pas assez de place : il faut {size // 1_000_000 + 200} Mo libres.")
    part = target.with_name(target.name + ".part")
    seen, digest = 0, hashlib.sha256()
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "BernEMU"}),
                    timeout=60) as src, open(part, "wb") as dst:
            while chunk := src.read(1 << 20):
                seen += len(chunk)
                if seen > size:
                    break
                digest.update(chunk)
                dst.write(chunk)
        if seen != size or digest.hexdigest() != sha256:
            raise FetchError("Le fichier reçu ne correspond pas à celui publié par les "
                             "développeurs. Il a été supprimé.")
        part.chmod(0o755)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def main(repo: str, pattern: str, target: str) -> int:
    try:
        api = f"https://api.github.com/repos/{repo}/releases/latest"
        with urllib.request.urlopen(urllib.request.Request(api, headers=HEADERS), timeout=30) as r:
            release = json.load(r)
        download(*pick(release, repo, pattern), Path(target))
    except (FetchError, OSError, ValueError, KeyError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
