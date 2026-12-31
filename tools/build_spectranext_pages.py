#!/usr/bin/env python3
"""Assemble the Spectranext GitHub Pages site; publishes nothing.

Layout, as SpecTalkZX publishes it:
  /          direct-launch resource (build/spectranext-direct) whose index.html
             is the landing page from packaging/spectranext/site/
  /install/  guided installer (build/spectranext-resource)
  /img/      landing-page images, derived from the repository artwork
  /engine/   the CX1.0 engine report, docs/cx1-report.html
Writes build/spectranext-pages/.
"""

import argparse
import html
import json
import re
import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
SITE = ROOT / "packaging/spectranext/site"

SHOTS_DIR = ROOT / "docs/screenshots"
LANGS = ("en", "es", "fr", "de", "zh-CN", "ja")

# Landing gallery: screenshot, then one caption per LANGS entry. "wide" images
# take a full row; the others share one.
SHOTS = (
    ("shatranj-1.6.2-update.png", (
        "Automatic updates in 1.6.2: Next Setup showing V1.6.2 AVAILABLE beside Classic 128K downloading with progress bar and ETA",
        "Actualizaciones automáticas en 1.6.2: Setup de Next con V1.6.2 AVAILABLE junto a Classic 128K descargando con barra de progreso y ETA",
        "Mises à jour automatiques en 1.6.2 : Setup Next affichant V1.6.2 AVAILABLE à côté de Classic 128K téléchargeant avec barre et ETA",
        "Automatische Updates in 1.6.2: Next-Setup mit V1.6.2 AVAILABLE neben Classic 128K beim Download mit Fortschrittsbalken und ETA",
        "1.6.2 自动更新：左侧 Next Setup 显示 V1.6.2 AVAILABLE，右侧 Classic 128K 带进度条与 ETA 下载",
        "1.6.2 自動アップデート：V1.6.2 AVAILABLE を表示する Next の Setup と、プログレスバー・ETA 付きでダウンロード中の Classic 128K")),
    ("shatranj-1.6-cpu-setup.png", (
        "Setup for GAME → CPU: CORE CX1.0, LEVEL 0–9 and THINK on by default",
        "Setup para GAME → CPU: CORE CX1.0, LEVEL 0–9 y THINK activado por defecto",
        "Setup pour GAME → CPU : CORE CX1.0, LEVEL 0–9 et THINK activé par défaut",
        "Setup für GAME → CPU: CORE CX1.0, LEVEL 0–9 und THINK standardmäßig aktiv",
        "GAME → CPU 的 Setup 界面：CORE CX1.0、LEVEL 0–9 及默认开启的 THINK",
        "GAME → CPU の Setup：CORE CX1.0、LEVEL 0–9、初期設定オンの THINK")),
    ("shatranj-1.6-cpu-2d.png", (
        "Playing CX1.0 offline on the Spectrum with live ANALYSIS and move list",
        "Partida sin conexión contra CX1.0 en el Spectrum con ANALYSIS en vivo y lista de jugadas",
        "Partie hors ligne contre CX1.0 sur Spectrum avec ANALYSIS en direct et liste des coups",
        "Offline-Partie gegen CX1.0 auf dem Spectrum mit Live-ANALYSIS und Zugliste",
        "在 Spectrum 上离线对弈 CX1.0，实时显示 ANALYSIS 与着法列表",
        "Spectrum での CX1.0 オフライン対局。ANALYSIS と棋譜をリアルタイム表示")),
    ("shatranj-1.6-classic-3d.png", (
        "ZX Spectrum Classic in 3D: CLASSIC, ISOMET and SCULPT",
        "ZX Spectrum Classic en 3D: CLASSIC, ISOMET y SCULPT",
        "ZX Spectrum Classic en 3D : CLASSIC, ISOMET et SCULPT",
        "ZX Spectrum Classic in 3D: CLASSIC, ISOMET und SCULPT",
        "ZX Spectrum Classic 的 3D 模式：CLASSIC、ISOMET 和 SCULPT",
        "ZX Spectrum Classic の 3D：CLASSIC、ISOMET、SCULPT")),
    ("shatranj-1.5-next-3d.png", (
        "Spectrum Next in 3D: CALIF, MPCHESS and TOTOY, legal moves in red",
        "Spectrum Next en 3D: CALIF, MPCHESS y TOTOY, jugadas legales en rojo",
        "Spectrum Next en 3D : CALIF, MPCHESS et TOTOY, coups légaux en rouge",
        "Spectrum Next in 3D: CALIF, MPCHESS und TOTOY, mögliche Zielfelder in Rot",
        "Spectrum Next 的 3D 模式：CALIF、MPCHESS 和 TOTOY，红色标出合法落点",
        "Spectrum Next の 3D：CALIF、MPCHESS、TOTOY。移動先は赤で表示")),
    ("shatranj-1.5-desktop.png", (
        "The desktop client in 3D against a Spectrum Next",
        "El cliente de escritorio en 3D contra un Spectrum Next",
        "Le client de bureau en 3D contre un Spectrum Next",
        "Der Desktop-Client in 3D gegen einen Spectrum Next",
        "桌面客户端以 3D 模式与 Spectrum Next 对弈",
        "3D 表示のデスクトップ版で Spectrum Next と対局")),
    ("shatranj-1.5-review.png", (
        "GAME → REVIEW: the Opera Game replayed offline with its PGN comment",
        "GAME → REVIEW: la Partida de la Ópera repasada sin conexión con su comentario PGN",
        "GAME → REVIEW : la partie de l’Opéra rejouée hors ligne avec son commentaire PGN",
        "GAME → REVIEW: die Opernpartie offline nachgespielt, mit ihrem PGN-Kommentar",
        "GAME → REVIEW：离线复盘歌剧院对局，并显示 PGN 注释",
        "GAME → REVIEW：オペラ座の一局をオフラインで再現し、PGN コメントを表示")),
)


def release_name(preview_codename=None):
    """Use a dated release, or an explicit local preview before publication."""
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if preview_codename is not None:
        if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", version) or not preview_codename.strip():
            raise SystemExit("preview needs a numeric VERSION and a non-empty codename")
        return version, preview_codename.strip()
    for line in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"## \[([0-9.]+)\] - [0-9-]+ - (.+)", line)
        if match:
            if match[1] != version:
                raise SystemExit(f"CHANGELOG release {match[1]} != VERSION {version}")
            return match[1], match[2]
    raise SystemExit("CHANGELOG.md has no release heading")


def save_resized(source, target, width, **options):
    with Image.open(source) as image:
        if image.width > width:
            image = image.resize((width, round(image.height * width / image.width)),
                                 Image.LANCZOS)
        if target.suffix == ".jpg":
            image = image.convert("RGB")
        image.save(target, optimize=True, **options)


def landing(version, codename):
    figures = []
    for name, captions in SHOTS:
        with Image.open(SHOTS_DIR / name) as image:
            width, height = image.size  # copied unresized, so these are the served sizes
        spans = "".join(f'<span lang="{lang}">{html.escape(text)}</span>'
                        for lang, text in zip(LANGS, captions, strict=True))
        wide = ' class="wide"' if width > 3 * height else ""
        figures.append(
            f'<figure{wide}>'
            f'<img class="shot" src="img/{name}" width="{width}" height="{height}" '
            f'loading="lazy" alt="{html.escape(captions[0])}">'
            f'<figcaption>{spans}</figcaption></figure>'
        )
    page = (SITE / "index.html").read_text(encoding="utf-8")
    page = page.replace("@SHOTS@", "\n      ".join(figures))
    page = page.replace("@VERSION@", version).replace("@CODENAME@", html.escape(codename))
    if re.search(r"@[A-Z]+@", page):
        raise SystemExit("unresolved placeholder in the landing page")
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-codename",
                        help="stage an unpublished version without dating the changelog")
    args = parser.parse_args()
    version, codename = release_name(args.preview_codename)
    direct = BUILD / "spectranext-direct"
    installer = BUILD / "spectranext-resource"
    for folder, target in ((direct, "make spectranext-direct"),
                           (installer, "make spectranext-port-build")):
        if not (folder / "package.json").is_file():
            raise SystemExit(f"missing {folder}; run {target} first")
    for folder in (direct, installer):
        built = json.loads((folder / "package.json").read_text())["version"]
        if built != version:
            raise SystemExit(f"{folder.name} is version {built}, expected {version}")

    output = BUILD / "spectranext-pages"
    staging = BUILD / "spectranext-pages.stage"
    previous = BUILD / "spectranext-pages.previous"
    shutil.rmtree(staging, ignore_errors=True)
    shutil.copytree(direct, staging)
    shutil.copytree(installer, staging / "install")
    (staging / "index.html").write_text(landing(version, codename), encoding="utf-8")
    images = staging / "img"
    images.mkdir()
    save_resized(ROOT / "docs/assets/shatranj-logo-dark.png", images / "logo.png", 1040)
    save_resized(ROOT / "assets/pc-client/about/banner-board.png", images / "hero.jpg",
                 1196, quality=84, progressive=True)
    save_resized(ROOT / "assets/pc-client/about/app-icon.png", images / "icon.png", 64)
    for name, _ in SHOTS:
        shutil.copyfile(SHOTS_DIR / name, images / name)
    (staging / "engine").mkdir()
    shutil.copyfile(ROOT / "docs/cx1-report.html", staging / "engine/index.html")

    shutil.rmtree(previous, ignore_errors=True)
    if output.exists():
        output.rename(previous)
    try:
        staging.rename(output)
    except OSError:
        if previous.exists():
            previous.rename(output)
        raise
    shutil.rmtree(previous, ignore_errors=True)
    print(f"Spectranext Pages site {version} {codename}: {output}")


if __name__ == "__main__":
    main()
