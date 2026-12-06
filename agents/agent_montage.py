"""Agent Montage CURIOS : voix francaise (Piper, gratuit) + sous-titres + montage final.
Entrees : output/curios.mp4 (video muette), work/state.json, work/storyboard.json (optionnel).
Sortie : output/curios-final.mp4. La voix de chaque scene demarre avec son clip (sinon voix continue)."""
import json, pathlib, re, subprocess, sys, urllib.request, wave

OUT = pathlib.Path("output")
VOIX = pathlib.Path("voix")
NOM = "fr_FR-siwis-medium"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium/"
PAUSE = 0.25      # silence entre deux phrases
CAP = 1.25        # accélération maximale de la voix
MIN_FINAL = 61.0
GRAVE = 0.92      # voix plus grave : 1.0 = inchangee, 0.90 = plus grave encore
VIE = ["--noise-scale", "0.75", "--noise-w-scale", "0.9"]   # plus de variation d'intonation


def duree(fichier):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(fichier)],
        capture_output=True, text=True, check=True).stdout.strip())


def telecharger_voix():
    VOIX.mkdir(exist_ok=True)
    for ext in (".onnx", ".onnx.json"):
        f = VOIX / (NOM + ext)
        if not f.exists():
            req = urllib.request.Request(BASE + NOM + ext + "?download=true", headers={"User-Agent": "CURIOS-voix"})
            with urllib.request.urlopen(req, timeout=300) as r:
                f.write_bytes(r.read())
    return VOIX / (NOM + ".onnx")


def synth(texte, wav, modele):
    """Piper en ligne de commande ; selon la version le module s'appelle piper_tts ou piper.
    Si les options d'intonation ne sont pas acceptees, on retente sans."""
    erreur = ""
    for options in (VIE, []):
        for module in ("piper_tts", "piper"):
            p = subprocess.run([sys.executable, "-m", module, "-m", str(modele), "-f", str(wav), *options, "--", texte],
                               capture_output=True, text=True)
            if p.returncode == 0 and pathlib.Path(wav).exists():
                return
            erreur = (p.stderr or p.stdout)[-300:]
    raise RuntimeError("Piper a echoue : " + erreur)


def grave(wav):
    """Baisse la hauteur de la voix sans changer sa vitesse."""
    if GRAVE >= 1.0:
        return
    with wave.open(str(wav), "rb") as r:
        taux = r.getframerate()
    tmp = str(wav) + ".g.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-filter:a",
                    f"asetrate={int(taux * GRAVE)},aresample={taux},atempo={1 / GRAVE:.4f}",
                    "-ar", str(taux), "-ac", "1", "-c:a", "pcm_s16le", tmp], check=True)
    pathlib.Path(tmp).replace(wav)


def phrases(texte):
    return [p for p in re.split(r"(?<=[.!?])\s+", texte.strip()) if p]


def morceaux(phrase):
    """Un mot a la fois (style des videos de reference) ; les tout petits mots s'attachent au suivant."""
    out, tampon = [], ""
    for m in phrase.split():
        tampon = (tampon + " " + m).strip()
        if len(re.sub(r"\W", "", tampon)) > 2:
            out.append(tampon)
            tampon = ""
    if tampon:
        out.append(tampon) if not out else out.__setitem__(-1, out[-1] + " " + tampon)
    return out


def temps_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def lire_wav(chemin):
    with wave.open(str(chemin), "rb") as r:
        return r.getparams(), r.readframes(r.getnframes())


def voix_scene(liste, idx, modele, synthese, tmp):
    """Voix d'une scene : phrases collees avec une pause. Renvoie (wav, bornes, duree)."""
    morceaux_wav, bornes, t = [], [], 0.0
    params = None
    for j, p in enumerate(liste):
        w = tmp / f"s{idx:02d}_{j:02d}.wav"
        synthese(p, w, modele)
        grave(w)
        params, data = lire_wav(w)
        d = len(data) / (params.sampwidth * params.nchannels * params.framerate)
        sil = b"\x00" * (int(params.framerate * PAUSE) * params.sampwidth * params.nchannels)
        morceaux_wav.append(data + sil)
        bornes.append((t, t + d))
        t += d + PAUSE
    sortie = tmp / f"s{idx:02d}.wav"
    with wave.open(str(sortie), "wb") as o:
        o.setparams(params)
        o.writeframes(b"".join(morceaux_wav))
    return sortie, bornes, t


def accelerer(src, dst, tempo):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter:a", f"atempo={tempo:.4f}",
                    "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le", str(dst)], check=True)


def ecrire_srt(sous, chemin):
    lignes, n = [], 1
    for ph, a, b in sous:
        ms = morceaux(ph)
        total = sum(len(m) for m in ms)
        t = a
        for m in ms:
            fin = t + (b - a) * len(m) / total
            lignes += [str(n), f"{temps_srt(t)} --> {temps_srt(fin)}", m, ""]
            n += 1
            t = fin
    pathlib.Path(chemin).write_text("\n".join(lignes), encoding="utf-8")


def etiquettes(etat, n, slot):
    """Petits textes de l'ecran (compteurs, lieux) ecrits par le Director : un par scene, affiches ~3 s."""
    p = pathlib.Path("work/storyboard.json")
    if not p.exists():
        return []
    sb = json.loads(p.read_text(encoding="utf-8"))
    if sb.get("scenario") != etat["scenario"] or len(sb.get("scenes", [])) != n:
        return []
    return [(x["etiquette"], k * slot + 0.2, k * slot + min(3.2, slot - 0.2))
            for k, x in enumerate(sb["scenes"]) if x.get("etiquette")]


def ecrire_etiquettes(liste, chemin):
    lignes = []
    for n, (txt, a, b) in enumerate(liste, 1):
        lignes += [str(n), f"{temps_srt(a)} --> {temps_srt(b)}", txt, ""]
    pathlib.Path(chemin).write_text("\n".join(lignes), encoding="utf-8")


def narrations(etat, histoire):
    """Une narration par scene si le storyboard correspond a cette histoire, sinon un seul bloc."""
    p = pathlib.Path("work/storyboard.json")
    if p.exists():
        sb = json.loads(p.read_text(encoding="utf-8"))
        if sb.get("scenario") == etat["scenario"] and sb.get("scenes"):
            return [x["narration"] for x in sb["scenes"]]
    return [histoire]


def main(synthese=synth):
    video = OUT / "curios.mp4"
    if not video.exists():
        print("Pas de video muette a finaliser.")
        return
    etat = json.loads(pathlib.Path("work/state.json").read_text(encoding="utf-8"))
    histoire = json.loads(pathlib.Path(etat["scenario"]).read_text(encoding="utf-8"))["histoire"]
    blocs = narrations(etat, histoire)
    modele = telecharger_voix() if synthese is synth else None
    tmp = OUT / "voix_tmp"
    tmp.mkdir(exist_ok=True)
    dv = duree(video)
    slot = dv / len(blocs)
    curseur, sous, params, morceaux_final = 0.0, [], None, []
    for idx, bloc in enumerate(blocs):
        ph = phrases(bloc)
        wav, bornes, total = voix_scene(ph, idx, modele, synthese, tmp)
        dispo = slot - 0.3
        tempo = min(CAP, total / dispo) if total > dispo else 1.0
        if tempo > 1.0:
            rapide = tmp / f"s{idx:02d}_x.wav"
            accelerer(wav, rapide, tempo)
            wav = rapide
        params, data = lire_wav(wav)
        d = len(data) / (params.sampwidth * params.nchannels * params.framerate)
        debut = max(curseur, idx * slot)          # la voix demarre avec son clip (sauf debordement)
        octets = params.sampwidth * params.nchannels
        morceaux_final.append(b"\x00" * (int(round((debut - curseur) * params.framerate)) * octets) + data)
        curseur = debut + d
        sous += [(p, debut + a / tempo, debut + b / tempo) for p, (a, b) in zip(ph, bornes)]
    with wave.open(str(OUT / "voix.wav"), "wb") as o:
        o.setparams(params)
        o.writeframes(b"".join(morceaux_final))
    final_dur = max(dv, curseur + 0.7, MIN_FINAL)
    extra = max(0.0, final_dur - dv)               # si la voix deborde, on fige la derniere image
    ecrire_srt(sous, OUT / "sous-titres.srt")
    # mots : gros, blancs, contour noir, au centre (un peu sous le milieu) ; etiquettes : jaune, en haut
    style = "FontName=DejaVu Sans,FontSize=20,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=3,Alignment=2,MarginV=70"
    style_et = "FontName=DejaVu Sans,FontSize=20,Bold=1,PrimaryColour=&H0000E6FF,OutlineColour=&H00000000,Outline=3,Alignment=6,MarginV=90"
    fc = f"[0:v]tpad=stop_mode=clone:stop_duration={extra:.2f},subtitles={OUT}/sous-titres.srt:force_style='{style}'"
    et = etiquettes(etat, len(blocs), slot)
    if et:
        ecrire_etiquettes(et, OUT / "etiquettes.srt")
        fc += f",subtitles={OUT}/etiquettes.srt:force_style='{style_et}'"
    fc += "[v];[1:a]apad[a]"
    final = OUT / "curios-final.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-i", str(OUT / "voix.wav"),
         "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{final_dur:.2f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(final)], check=True)
    d = duree(final)
    if d < MIN_FINAL:
        raise RuntimeError(f"Video finale trop courte : {d:.1f}s")
    print(f"VIDEO FINALE AVEC VOIX : {d:.1f}s ({len(blocs)} bloc(s) de voix) -> {final}")


if __name__ == "__main__":
    main()
    
