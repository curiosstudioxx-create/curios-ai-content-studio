"""Pipeline unique (manuel et auto) : histoire -> plans -> voix -> rendu Blender -> MP4."""
import argparse, json, math, pathlib, subprocess, sys, wave
from director3d import RACINE, diriger

FPS, HZ = 30, 22050
SORTIE = RACINE / "output" / "curios3d"


def voix(plans):
    """Une phrase = un wav. La durée du plan suit la voix (synchro exacte par phrase)."""
    from curios_voice_narrator import phrase_vers_wav
    audio = bytearray()
    for i, p in enumerate(plans):
        w = SORTIE / f"phrase_{i:03d}.wav"
        phrase_vers_wav(p["texte"], w, i, len(plans))
        with wave.open(str(w), "rb") as r:
            pcm = r.readframes(r.getnframes())
        p["images"] = math.ceil((len(pcm) / 2 / HZ + 0.15) * FPS)
        audio += pcm + bytes(p["images"] * HZ // FPS * 2 - len(pcm))
    with wave.open(str(SORTIE / "voix.wav"), "wb") as o:
        o.setnchannels(1), o.setsampwidth(2), o.setframerate(HZ), o.writeframes(bytes(audio))


def temps(s):
    c = round(s * 100)
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def sous_titres(plans):
    lignes = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "", "[V4+ Styles]",
              "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, BorderStyle, Outline, Alignment, MarginL, MarginR, MarginV",
              "Style: S,DejaVu Sans,72,&H00FFFFFF,&H00000000,-1,1,5,2,80,80,420", "", "[Events]",
              "Format: Layer, Start, End, Style, Text"]
    debut = 0.0
    for p in plans:
        duree, mots = p["images"] / FPS, p["texte"].split()
        blocs = [" ".join(mots[i:i + 4]) for i in range(0, len(mots), 4)]
        total, t = sum(map(len, blocs)), debut
        for b in blocs:  # réparti selon la longueur du texte : approximatif à l'intérieur d'une phrase
            fin = t + duree * len(b) / total
            lignes.append(f"Dialogue: 0,{temps(t)},{temps(fin)},S,{b.replace('{', '(').replace('}', ')')}")
            t = fin
        debut += duree
    (SORTIE / "sous_titres.ass").write_text("\n".join(lignes), encoding="utf-8")


def monter():
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", "images/%05d.png",
                    "-i", "voix.wav", "-vf", "scale=1080:1920,ass=sous_titres.ass", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "video.mp4"], cwd=SORTIE, check=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("histoire", help="JSON : histoire, lieu, personnages")
    a.add_argument("--qualite", choices=["apercu", "final", "eevee"], default="apercu")
    a = a.parse_args()
    s = json.loads(pathlib.Path(a.histoire).read_text(encoding="utf-8"))
    SORTIE.mkdir(parents=True, exist_ok=True)
    board = diriger(s["histoire"], s.get("lieu") or "place_mairie", s.get("personnages") or ["matheo"])
    print("\n".join(board["alertes"]))
    if a.qualite != "apercu":
        voix(board["plans"])
    fichier = SORTIE / "storyboard.json"
    fichier.write_text(json.dumps(board, ensure_ascii=False, indent=1), encoding="utf-8")
    subprocess.run(["blender", "-b", "--python-exit-code", "1", "-P", str(RACINE / "engine" / "render.py"),
                    "--", str(fichier), a.qualite], check=True)
    if a.qualite != "apercu":
        sous_titres(board["plans"])
        monter()


if __name__ == "__main__":
    main()
