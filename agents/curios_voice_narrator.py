#!/usr/bin/env python3
"""CURIOS Voice Narrator : narration francaise expressive avec Edge TTS (en ligne, gratuit, sans cle).

Deux usages :
  1. Importe par agents/agent_montage.py : `phrase_vers_wav()` genere UNE phrase (wav mono 22,05 kHz) avec une
     prosodie legere ; le monteur garde ainsi la synchronisation phrase par phrase avec la video.
  2. En ligne de commande : `python3 agents/curios_voice_narrator.py --text histoire.txt` -> narration.wav / .mp3.

Aucun modele a installer. Requis : `pip install edge-tts`, ffmpeg/ffprobe. Si Edge TTS est indisponible, le monteur
retombe sur Piper : la voix ne bloque jamais la production. Le texte n'est JAMAIS reecrit.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path

# Voix tentees dans l'ordre (la premiere qui repond est gardee). Surchargeable : CURIOS_TTS_VOICES="voix1,voix2".
VOIX_DEFAUT = ["fr-FR-HenriNeural", "fr-FR-RemyMultilingualNeural"]
RATE_WAV = 22050
SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÖØ-Þ0-9«\"'])")
CUES_REVELATION = re.compile(r"\b(et là|sauf que|mais|le problème|résultat|évidemment|au final|en fait|alors)\b", re.I)


def voix_configurees() -> list[str]:
    env = os.getenv("CURIOS_TTS_VOICES") or os.getenv("CURIOS_TTS_VOICE") or ""
    liste = [v.strip() for v in env.split(",") if v.strip()]
    return liste or list(VOIX_DEFAUT)


def decouper(texte: str) -> list[str]:
    texte = re.sub(r"\s+", " ", texte).strip()
    return [p.strip() for p in SENTENCE_SPLIT.split(texte) if p.strip()]


def prosodie(phrase: str, index: int, total: int) -> tuple[int, int]:
    """(vitesse en %, hauteur en Hz). Variations discretes : jamais de ralentissement general de la narration."""
    n = len(phrase)
    rate, pitch = 0, 0
    if n > 145:
        rate = -3                               # information longue : un peu d'air
    elif n < 55:
        rate = +4                               # phrase courte qui claque
    if "?" in phrase:
        pitch = 3
    elif "!" in phrase:
        pitch, rate = 2, rate + 3               # elan
    elif "…" in phrase:
        pitch = 1
    if CUES_REVELATION.search(phrase):
        rate = min(rate, 0) - 3                 # on ralentit juste avant / pendant la revelation
    if index == total - 1 and n < 115:
        rate, pitch = -6, 1                     # chute finale : posee
    return max(-12, min(15, rate)), pitch


def _signe(v: int, unite: str) -> str:
    return f"{v:+d}{unite}"


async def _edge(texte: str, voix: str, rate: int, pitch: int, mp3: Path) -> None:
    import edge_tts                               # import tardif : le monteur marche sans cette bibliotheque
    com = edge_tts.Communicate(text=texte, voice=voix, rate=_signe(rate, "%"), pitch=_signe(pitch, "Hz"), volume="+0%")
    await asyncio.wait_for(com.save(str(mp3)), timeout=60)


def _ffmpeg(*args: str) -> None:
    p = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("ffmpeg : " + (p.stderr or "")[-200:])


def _duree(f: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                       capture_output=True, text=True)
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


# Coupe le silence de tete et de queue (Edge en ajoute) sans toucher aux mots : seuil bas, puis fondus de 6 ms.
FILTRE_PROPRE = ("silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB,areverse,"
                 "silenceremove=start_periods=1:start_duration=0:start_threshold=-50dB,areverse,"
                 "afade=t=in:d=0.006,areverse,afade=t=in:d=0.006,areverse")
# ATTENTION : ne jamais utiliser afade=t=out sans st= : il rend TOUT le son muet apres sa duree (bug qui a supprime la voix off).
# Ici le fondu de fin est un fondu d'entree applique sur le son retourne.


def audible(wav: Path) -> bool:
    """Vrai si le wav contient vraiment de la parole : crete > -30 dBFS et assez de fenetres de 50 ms au-dessus du bruit."""
    import array
    with wave.open(str(wav), "rb") as r:
        a = array.array("h")
        a.frombytes(r.readframes(r.getnframes()))
        fen = max(1, r.getframerate() // 20)
    if not len(a) or max(abs(x) for x in a) < 1000:
        return False
    vives = sum(1 for i in range(0, len(a) - fen, fen) if (sum(x * x for x in a[i:i + fen]) / fen) ** 0.5 > 200)
    return vives >= 3


def phrase_vers_wav(texte: str, wav: Path, index: int = 0, total: int = 1, rate_extra: int = 0,
                    voix: list[str] | None = None, essais: int = 2) -> str:
    """Genere une phrase en wav mono 22,05 kHz. Renvoie le nom de la voix utilisee ; leve RuntimeError si TOUT echoue."""
    if not texte.strip():
        raise ValueError("phrase vide")
    rate, pitch = prosodie(texte, index, total)
    rate = max(-20, min(25, rate + rate_extra))
    erreur = "?"
    with tempfile.TemporaryDirectory(prefix="curios-tts-") as d:
        mp3 = Path(d) / "p.mp3"
        for v in voix or voix_configurees():
            for tentative in range(essais):
                try:
                    mp3.unlink(missing_ok=True)
                    asyncio.run(_edge(texte, v, rate, pitch, mp3))
                    if not mp3.exists() or mp3.stat().st_size < 800:
                        raise RuntimeError("audio vide ou corrompu")
                    _ffmpeg("-i", str(mp3), "-af", FILTRE_PROPRE, "-ar", str(RATE_WAV), "-ac", "1", "-c:a", "pcm_s16le", str(wav))
                    if _duree(Path(wav)) < 0.15:
                        raise RuntimeError("audio trop court apres nettoyage")
                    if not audible(Path(wav)):
                        raise RuntimeError("audio muet ou inaudible apres nettoyage")
                    return v
                except Exception as e:             # reseau, voix inconnue, NoAudioReceived, ffmpeg...
                    erreur = f"{v}: {str(e)[:100]}"
                    if tentative + 1 < essais:
                        import time
                        time.sleep(1.5 * (tentative + 1))
    raise RuntimeError("Edge TTS indisponible (" + erreur + ")")


def disponible() -> bool:
    """Essai rapide (une courte phrase) : Edge TTS marche-t-il depuis ce serveur ?"""
    try:
        import edge_tts  # noqa: F401
    except ImportError:
        return False
    with tempfile.TemporaryDirectory(prefix="curios-probe-") as d:
        try:
            phrase_vers_wav("Test de la voix.", Path(d) / "t.wav", essais=2)
            return True
        except Exception:
            return False


# ---------- ligne de commande (narration complete, hors montage) ----------
def narration_complete(texte: str, wav: Path, mp3: Path, pause_ms: int = 170) -> None:
    import wave
    phrases = decouper(texte)
    if not phrases:
        raise ValueError("Le texte a narrer est vide.")
    pcm = bytearray()
    silence = b"\x00" * int(RATE_WAV * pause_ms / 1000) * 2
    with tempfile.TemporaryDirectory(prefix="curios-narr-") as d:
        for i, p in enumerate(phrases):
            w = Path(d) / f"{i:04d}.wav"
            phrase_vers_wav(p, w, i, len(phrases))
            with wave.open(str(w), "rb") as r:
                pcm.extend(r.readframes(r.getnframes()))
            if i < len(phrases) - 1:
                pcm.extend(silence)
    wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav), "wb") as o:
        o.setnchannels(1), o.setsampwidth(2), o.setframerate(RATE_WAV)
        o.writeframes(bytes(pcm))
    _ffmpeg("-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "3", str(mp3))


def main() -> None:
    ap = argparse.ArgumentParser(description="Narration CURIOS (Edge TTS)")
    ap.add_argument("--text", required=True, help="fichier texte UTF-8")
    ap.add_argument("--wav", default="output/narration.wav")
    ap.add_argument("--mp3", default="output/narration.mp3")
    ap.add_argument("--pause-ms", type=int, default=170)
    a = ap.parse_args()
    narration_complete(Path(a.text).read_text(encoding="utf-8"), Path(a.wav), Path(a.mp3), a.pause_ms)
    print(f"Narration creee : {a.wav} et {a.mp3} ({', '.join(voix_configurees())})")


if __name__ == "__main__":
    main()
