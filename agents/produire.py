"""Pipeline unique (manuel et auto) : histoire -> plans -> voix -> ville three.js -> MP4."""
import argparse, array, json, math, pathlib, random, subprocess, sys, wave
from director3d import RACINE, diriger
sys.path.insert(0, str(RACINE / "engine"))
from capture import filmer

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


def bruitages(plans):
    """Sons fabriqués par le code (aucun fichier) : souffle à chaque changement de plan, choc sur la chute."""
    with wave.open(str(SORTIE / "voix.wav"), "rb") as r:
        son = array.array("h", r.readframes(r.getnframes()))
    alea = random.Random(7)

    def ajouter(debut, duree, forme):
        i0, n = max(0, int(debut * HZ)), int(duree * HZ)
        for i in range(min(n, len(son) - i0)):
            son[i0 + i] = max(-32768, min(32767, son[i0 + i] + int(forme(i / HZ, i / n))))

    t = 0.0
    for i, p in enumerate(plans):
        if i:
            doux = [0.0]
            def souffle(_, k):
                doux[0] += 0.25 * (alea.uniform(-1, 1) - doux[0])
                return 7000 * doux[0] * math.sin(math.pi * k) ** 2
            ajouter(t - 0.12, 0.3, souffle)
        if i and i == len(plans) - 1:
            ajouter(t, 0.6, lambda s, k: 9000 * math.sin(2 * math.pi * (85 - 30 * k) * s) * math.exp(-5 * k))
        t += p["images"] / FPS
    with wave.open(str(SORTIE / "voix.wav"), "wb") as o:
        o.setnchannels(1), o.setsampwidth(2), o.setframerate(HZ), o.writeframes(son.tobytes())


def temps(s):
    c = round(s * 100)
    return f"{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}"


def sous_titres(plans):
    """Gros sous-titres en capitales, le mot prononcé en jaune qui « saute » (calage estimé dans la phrase)."""
    lignes = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "", "[V4+ Styles]",
              "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, BorderStyle, Outline, Alignment, MarginL, MarginR, MarginV",
              "Style: S,DejaVu Sans,100,&H00FFFFFF,&H00000000,-1,1,11,2,60,60,560", "", "[Events]",
              "Format: Layer, Start, End, Style, Text"]
    saut = "{\\c&H00D7FF&\\fscx90\\fscy90\\t(0,80,\\fscx116\\fscy116)\\t(80,160,\\fscx108\\fscy108)}"
    debut = 0.0
    for p in plans:
        duree = p["images"] / FPS
        mots = p["texte"].replace("{", "(").replace("}", ")").upper().split()
        total, t = sum(len(m) + 1 for m in mots), debut
        for i, m in enumerate(mots):
            fin = t + duree * (len(m) + 1) / total
            bloc = mots[i - i % 3:i - i % 3 + 3]
            txt = " ".join(saut + x + "{\\r}" if j == i % 3 else x for j, x in enumerate(bloc))
            lignes.append(f"Dialogue: 0,{temps(t)},{temps(fin)},S,{txt}")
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
        bruitages(board["plans"])
    fichier = SORTIE / "storyboard.json"
    fichier.write_text(json.dumps(board, ensure_ascii=False, indent=1), encoding="utf-8")
    filmer(board["plans"], a.qualite)
    if a.qualite != "apercu":
        sous_titres(board["plans"])
        monter()


if __name__ == "__main__":
    main()
