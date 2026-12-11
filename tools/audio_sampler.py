#!/usr/bin/env python3
"""Render the firmware's AY cues (asm/spectrum/audio.asm) to WAV files.

The table is read from the assembler source, so the WAVs are the register
sequence the Spectrum plays: channel A tone, volume from the one-shot decay
envelope (shape 0), a note every `gap` frames; on a 48K, audio_beep's
square burst on the speaker. Each version gets its own folder (its clock
sets the pitch) and `muestrario.html` plays them all:

    python tools/audio_sampler.py [--out build/audio] [--clock 128k|next|48k]
"""

from __future__ import annotations

import argparse
import array
import base64
import io
import re
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "asm/spectrum/audio.asm"
CLOCKS = {"128k": 1_773_400, "next": 1_750_000}
BEEP_CPU = 3_500_000  # the 48K's Z80
BEEP_UNITS = 87_500 // 32  # audio.asm AUDIO_BEEP_UNITS: 25 ms in 32 T steps
VERSIONS = {
    "128k": "Classic 128K, +2, +2A y +3 (AY a 1,7734 MHz)",
    "next": "Next (AY a 1,75 MHz)",
    "48k": "Classic 48K (altavoz, sin AY)",
}
CUE_LABELS = {
    "move": "Jugada del rival",
    "check": "Jaque al jugador",
    "mate": "Jaque mate",
    "end": "Fin de partida (tablas, ahogado o abandono)",
    "offer": "Oferta S/N: tablas, deshacer o restaurar",
    "chat": "Mensaje de chat recibido",
    "connect": "Conexión lista o rival conectado",
    "lost": "Conexión perdida o rival desconectado",
    "error": "Error: jugada rechazada (NACK)",
}
FRAME_S = 1 / 50
RATE = 44_100
# AY-3-8912 output level per volume step (logarithmic DAC), full scale 1.
LEVELS = (
    0.0,
    0.0106,
    0.0150,
    0.0222,
    0.0320,
    0.0466,
    0.0665,
    0.1039,
    0.1237,
    0.1986,
    0.2803,
    0.3548,
    0.4702,
    0.6030,
    0.7530,
    1.0,
)


def parse_cues(
    source: str | None = None,
) -> list[tuple[str, int, list[tuple[int, int]]]]:
    """(name, envelope coarse period, [(tone period, gap frames)]) per cue,
    in AUDIO_CUE_* order."""
    text = source if source is not None else SOURCE.read_text(encoding="ascii")
    notes = {
        name: int(value)
        for name, value in re.findall(r"^(AUDIO_\w+) EQU (\d+)$", text, re.MULTILINE)
    }
    order = re.findall(r"^\s+DEFB audio_cue_(\w+) - audio_cues$", text, re.MULTILINE)
    cues = []
    for name in order:
        body = re.search(
            rf"^audio_cue_{name}:[^\n]*\n\s+DEFB (\d+)\n\s+DEFW ([^\n;]+)",
            text,
            re.MULTILINE,
        )
        assert body, f"missing cue {name}"
        words = []
        for item in body[2].split(","):
            note = re.fullmatch(r"\s*(AUDIO_\w+)(?:\s*\|\s*\((\d+) << 12\))?\s*", item)
            assert note, f"cue {name}: unexpected note {item!r}"
            words.append((notes[note[1]], int(note[2] or 0)))
        cues.append((name, int(body[1]), words))
    return cues


def cue_seconds(envelope: int, words: list[tuple[int, int]], clock: int) -> float:
    """From the first strike to the last note's silence."""
    starts = sum(gap for _, gap in words[:-1]) * FRAME_S
    return starts + 256 * 256 * envelope / clock


def render(
    envelope: int,
    words: list[tuple[int, int]],
    clock: int,
    rate: int = RATE,
    gain: float = 0.5,
) -> array.array:
    step_s = 16 * 256 * envelope / clock  # one of 16 envelope steps
    total = cue_seconds(envelope, words, clock) + 0.05
    samples = array.array("h", bytes(2 * int(total * rate)))
    start = 0.0
    for period, gap in words:
        half = 8 * period / clock  # tone flips each half period
        end = start + gap * FRAME_S if gap else total
        for index in range(int(start * rate), min(int(end * rate), len(samples))):
            t = index / rate - start
            step = int(t / step_s)
            level = LEVELS[15 - step] if step < 16 else 0.0
            sign = 1 if int(t / half) % 2 == 0 else -1
            samples[index] = int(32767 * gain * level * sign)
        start = end
    return samples


def render_beep(
    words: list[tuple[int, int]], rate: int = RATE, gain: float = 0.3
) -> array.array:
    """The 48K speaker: audio_beep's half periods until 25 ms run out."""
    total = sum(gap for _, gap in words) * FRAME_S + 0.08
    samples = array.array("h", bytes(2 * int(total * rate)))
    start = 0.0
    for period, gap in words:
        steps = period // 2
        half = (32 * (steps - 1) + 48) / BEEP_CPU
        end = start + (BEEP_UNITS // steps + 1) * half
        for index in range(int(start * rate), int(end * rate)):
            sign = 1 if int((index / rate - start) / half) % 2 == 0 else -1
            samples[index] = int(32767 * gain * sign)
        start += gap * FRAME_S
    return samples


def beep_hz(period: int) -> float:
    return BEEP_CPU / (2 * (32 * (period // 2 - 1) + 48))


def wav_bytes(samples: array.array, rate: int = RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())
    return buffer.getvalue()


def audio_tag(data: bytes) -> str:
    source = base64.b64encode(data).decode("ascii")
    return (
        f'<audio controls preload="none" src="data:audio/wav;base64,{source}"></audio>'
    )


def write_page(path: Path, rows: list[str], versions: list[str]) -> None:
    heads = "".join(f"<th>{VERSIONS[key]}</th>" for key in versions)
    path.write_text(
        f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>Shatranj: muestrario de avisos AY</title>
<style>
body {{ font: 15px/1.45 system-ui, sans-serif; margin: 2em; color: #222; }}
table {{ border-collapse: collapse; }}
th, td {{ border-bottom: 1px solid #ccc; padding: .5em .8em; text-align: left;
  vertical-align: middle; }}
td.n {{ color: #666; font-size: 13px; }}
audio {{ height: 32px; }}
</style></head><body>
<h1>Avisos sonoros AY de Shatranj</h1>
<p>Generado por <code>tools/audio_sampler.py</code> desde
<code>asm/spectrum/audio.asm</code>: canal A, tono cuadrado y volumen de la
envolvente de caída de un disparo (forma 0), una nota cada pocos cuadros. Es un
modelo del AY, no una grabación del emulador. El reloj del AY cambia el tono
entre versiones (1,3&nbsp;%). El 48K no tiene AY: cada nota es un pitido de
unos 25&nbsp;ms del altavoz (onda cuadrada sin envolvente), con el mismo ritmo.
SpectraNext suena por el AY si el Spectrum lo tiene y, si no, por el altavoz.</p>
<table><tr><th>#</th><th>Aviso</th><th>Duración y notas (AY 128K)</th>{heads}</tr>
{"".join(rows)}</table>
</body></html>
""",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "build/audio")
    parser.add_argument(
        "--clock", choices=VERSIONS, action="append", help="default: every version"
    )
    args = parser.parse_args()
    versions = args.clock or list(VERSIONS)
    cues = parse_cues()
    cells = {name: [] for name, _, _ in cues}
    cells["all"] = []
    gap = array.array("h", bytes(RATE))  # half a second between cues
    for key in versions:
        clock = CLOCKS.get(key)
        out = args.out / key
        out.mkdir(parents=True, exist_ok=True)
        everything = array.array("h")
        print(VERSIONS[key])
        for index, (name, envelope, words) in enumerate(cues):
            if clock:
                samples = render(envelope, words, clock)
                hz = [clock / (16 * period) for period, _ in words]
            else:
                samples = render_beep(words)
                hz = [beep_hz(period) for period, _ in words]
            data = wav_bytes(samples)
            (out / f"{index}_{name}.wav").write_bytes(data)
            cells[name].append(audio_tag(data))
            everything += samples + gap
            ms = len(samples) / RATE * 1000
            print(f"  {index} {name:8} {ms:4.0f} ms  Hz {', '.join(f'{f:.0f}' for f in hz)}")
        data = wav_bytes(everything)
        (out / "all_cues.wav").write_bytes(data)
        cells["all"].append(audio_tag(data))
    clock = CLOCKS.get(versions[0], CLOCKS["128k"])
    rows = []
    for index, (name, envelope, words) in enumerate(cues):
        hz = ", ".join(f"{clock / (16 * period):.0f}" for period, _ in words)
        ms = cue_seconds(envelope, words, clock) * 1000
        rows.append(
            f"<tr><td>{index}</td><td>{CUE_LABELS.get(name, name)}</td>"
            f'<td class="n">{ms:.0f} ms; Hz {hz}</td>'
            + "".join(f"<td>{cell}</td>" for cell in cells[name])
            + "</tr>\n"
        )
    rows.append(
        '<tr><td></td><td>Todos seguidos</td><td class="n">medio segundo entre avisos</td>'
        + "".join(f"<td>{cell}</td>" for cell in cells["all"])
        + "</tr>\n"
    )
    write_page(args.out / "muestrario.html", rows, versions)
    print(f"WAV files and muestrario.html in {args.out}")


if __name__ == "__main__":
    main()
