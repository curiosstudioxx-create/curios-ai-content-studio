"""Agent video CURIOS : genere ~1 min de clips Agnes en 9:16, patient et reprenable.
La cle (AGNES_API_KEY) vient du secret GitHub et n'est jamais affichee."""
import base64, glob, json, math, os, pathlib, re, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

API = "https://apihub.agnes-ai.com"
MODEL = "agnes-video-2.5-flash"
KEY = os.environ.get("AGNES_API_KEY", "").strip()
WORK = pathlib.Path("work")          # sauvegarde entre deux lancements (cache GitHub)
OUT = pathlib.Path("output")
CLIP_S = 8
MIN_CLIPS, MAX_CLIPS = 8, 12         # 8 x 8 s = 64 s minimum (> 1min01)
DEADLINE = time.time() + float(os.environ.get("MAX_MINUTES", "335")) * 60
RETRY = (408, 429, 500, 502, 503, 504, 520, 522, 524, 599)


def clean(txt):
    return txt.replace(KEY, "***") if KEY else txt


def http(url, payload=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            code, raw = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # reseau coupe
        return 599, {"raw": clean(str(e))[:200]}
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, {"raw": raw[:300]}


# ---------- etat ----------
def charger():
    p = WORK / "state.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"used": [], "jour": "", "scenario": "", "fini": False, "en_cours": {}}


def sauver(s):
    WORK.mkdir(exist_ok=True)
    (WORK / "state.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")


def choisir_scenario(s):
    """Sujet le plus recent non utilise ; on prefere le statut 'propose'."""
    meilleur = None
    for f in sorted(glob.glob("data/sujet_*.json"), reverse=True):
        if f in s["used"]:
            continue
        try:
            o = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        except ValueError:
            continue
        if not o.get("histoire"):
            continue
        if o.get("statut") == "propose":
            return f
        meilleur = meilleur or f
    return meilleur


def decouper(histoire, n):
    """n scenes, en coupant aux fins de phrases si possible."""
    phrases = [p for p in re.split(r"(?<=[.!?])\s+", histoire.strip()) if p]
    if len(phrases) >= n:
        k = len(phrases)
        return [" ".join(phrases[round(i * k / n):round((i + 1) * k / n)]) for i in range(n)]
    mots = histoire.split()
    taille = math.ceil(len(mots) / n)
    sc = [" ".join(mots[i:i + taille]) for i in range(0, len(mots), taille)]
    while len(sc) > n:
        sc[-2] += " " + sc.pop()
    return sc


# ---------- clips ----------
def prompt(i, n, titre, scene, mode):
    base = ("Vertical 9:16 cinematic 3D blocky game-world animation, colorful and funny. "
            "Main character Matheo, always the same young adventurer with the same outfit. "
            "Visual storytelling only: no talking avatar, no lip sync, no dialogue, "
            "no captions, no subtitles, no watermark. Expressive camera and environment. ")
    if mode == "reference":
        base = ("Continue the exact visual story from the previous clip. "
                "<Picture 1>, <Picture 2>, <Picture 3> and <Picture 4> are consecutive "
                "frames from the end of the previous clip; <Picture 4> is the latest. "
                "Keep the same character, outfit, environment, lighting and style. "
                "Do not restart the scene or redesign the character. ") + base
    return base + f"Story: {titre}. Scene {i}/{n}: {scene}"


def attendre(vid, i, n):
    """(url, None) si fini, (None, 'FAILED') si echec Agnes, (None, 'TIMEOUT') si on manque de temps."""
    url = API + "/agnesapi?" + urllib.parse.urlencode({"video_id": vid, "model_name": MODEL})
    limite = min(time.time() + 40 * 60, DEADLINE + 8 * 60)
    dernier = ""
    while time.time() < limite:
        code, r = http(url)
        if code in RETRY:
            time.sleep(20)
            continue
        st = str(r.get("status", "")).lower()
        if st != dernier:
            print(f"Clip {i}/{n} : {st or 'statut inconnu'}")
            dernier = st
        if st == "completed":
            u = r.get("url") or r.get("video_url")
            return (u, None) if u else (None, "FAILED")
        if st == "failed":
            return None, "FAILED"
        time.sleep(15)
    return None, "TIMEOUT"


def telecharger(url, dest):
    # pas d'en-tete Authorization ici : on n'envoie jamais la cle a un autre serveur
    req = urllib.request.Request(url, headers={"User-Agent": "CURIOS-video"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if len(data) < 1000:
        raise RuntimeError("Video telechargee invalide.")
    pathlib.Path(dest).write_bytes(data)


def images_finales(clip):
    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(clip)],
        capture_output=True, text=True, check=True).stdout.strip())
    out = []
    for off in (0.90, 0.65, 0.40, 0.15):
        png = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(max(0.02, d - off)), "-i", str(clip),
             "-frames:v", "1", "-vf", "scale=512:-1", "-f", "image2pipe", "-vcodec", "png", "pipe:1"],
            capture_output=True, check=True).stdout
        if not png:
            raise RuntimeError("Image de reference introuvable.")
        out.append("data:image/png;base64," + base64.b64encode(png).decode("ascii"))
    return out


def generer_clip(s, i, n, titre, scene, images, dest):
    """True = clip pret ; False = plus de temps, on reprendra au prochain lancement."""
    mode = "reference" if images else "text"
    echecs = attente = 0
    en_cours = s.get("en_cours") or {}
    vid = en_cours.get("vid") if en_cours.get("clip") == i else None
    while time.time() < DEADLINE or vid:
        if not vid:
            payload = {"model": MODEL, "prompt": prompt(i, n, titre, scene, mode), "mode": mode,
                       "seconds": str(CLIP_S), "size": "720P", "aspect_ratio": "9:16", "n": 1}
            if mode == "reference":
                payload["images"] = images
            code, r = http(API + "/v1/videos", payload)
            texte = clean(json.dumps(r, ensure_ascii=False))
            vid = r.get("video_id") or r.get("id") or r.get("task_id")
            if code < 300 and vid:
                s["en_cours"] = {"clip": i, "vid": str(vid)}
                sauver(s)
            else:
                vid = None
                low = texte.lower()
                if "queue_full" in low or "queue is full" in low:
                    attente += 1
                    if attente % 10 == 1:
                        print(f"Clip {i}/{n} : file Agnes pleine, j'attends (essai {attente}).")
                    time.sleep(90)
                elif code in RETRY:
                    echecs += 1
                    if echecs > 8:
                        raise RuntimeError(f"Erreur Agnes repetee (HTTP {code}) : {texte[:300]}")
                    time.sleep(min(300, 30 * echecs))
                elif code in (400, 422) and mode == "reference":
                    print(f"Images de reference refusees (HTTP {code}) : {texte[:200]}")
                    print("Je passe en mode texte pour ce clip.")
                    mode = "text"
                else:
                    raise RuntimeError(f"Agnes refuse le clip {i} (HTTP {code}) : {texte[:500]}")
                continue
        url, etat = attendre(s["en_cours"]["vid"], i, n)
        if url:
            telecharger(url, dest)
            s["en_cours"] = {}
            sauver(s)
            return True
        if etat == "TIMEOUT":
            return False          # on garde en_cours pour reprendre
        s["en_cours"] = {}
        sauver(s)
        vid = None
        echecs += 1
        if echecs >= 3:
            raise RuntimeError(f"Agnes a echoue 3 fois sur le clip {i}.")
        print(f"Clip {i} echoue cote Agnes, nouvel essai ({echecs}/3).")
    return False


def assembler(clips):
    OUT.mkdir(exist_ok=True)
    liste = OUT / "concat.txt"
    liste.write_text("".join(f"file '{pathlib.Path(c).resolve()}'\n" for c in clips), encoding="utf-8")
    final = OUT / "curios.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
         "-vf", "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-an", str(final)],
        check=True)
    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(final)],
        capture_output=True, text=True, check=True).stdout.strip())
    if d < 61:
        raise RuntimeError(f"Video trop courte : {d:.1f}s (minimum 61 s).")
    return d


def main():
    if not KEY:
        sys.exit("Secret AGNES_API_KEY absent (Settings > Secrets and variables > Actions).")
    (WORK / "clips").mkdir(parents=True, exist_ok=True)
    s = charger()
    jour = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    manuel = os.environ.get("SCENARIO_FILE", "").strip()
    if s["fini"] and s["jour"] == jour and not manuel:
        print("Video du jour deja faite.")
        return
    if s["fini"] or not s["scenario"] or manuel:
        f = manuel or choisir_scenario(s)
        if not f:
            print("Aucun nouveau sujet disponible : j'attends le prochain.")
            return
        if not f.startswith("data/") or not pathlib.Path(f).is_file():
            sys.exit("Fichier scenario invalide.")
        for p in (WORK / "clips").glob("*.mp4"):
            p.unlink()
        s.update(scenario=f, fini=False, en_cours={})
        s["used"].append(f)
        sauver(s)
    sc = json.loads(pathlib.Path(s["scenario"]).read_text(encoding="utf-8"))
    histoire, titre = sc["histoire"].strip(), sc.get("titre", "Histoire CURIOS")
    est = int(sc.get("duree_estimee_sec") or round(len(histoire.split()) * 0.38))
    n = max(MIN_CLIPS, min(MAX_CLIPS, math.ceil(est / CLIP_S)))
    scenes = decouper(histoire, n)
    n = len(scenes)
    titre_clip = titre
    try:  # Director : storyboard visuel ; si indisponible, on garde le decoupage simple
        import agent_director
        sb = agent_director.storyboard(s["scenario"], histoire, titre, n, WORK / "storyboard.json")
        if sb:
            scenes, n = [x["visuel"] for x in sb["scenes"]], len(sb["scenes"])
            titre_clip = f"{titre}. Character and style: {sb['bible']}"
    except Exception as e:
        print("Director indisponible, decoupage simple :", str(e)[:150])
    print(f"Scenario : {s['scenario']} | {titre} | {n} clips de {CLIP_S}s")
    clips = []
    for i, scene in enumerate(scenes, 1):
        clip = WORK / "clips" / f"clip_{i:02d}.mp4"
        if not clip.exists():
            prec = images_finales(WORK / "clips" / f"clip_{i - 1:02d}.mp4") if i > 1 else None
            if not generer_clip(s, i, n, titre_clip, scene, prec, clip):
                print(f"::warning::Video NON terminee : {i - 1}/{n} clips prets, reprise au prochain lancement.")
                return
            print(f"Clip {i}/{n} pret.")
        clips.append(clip)
    d = assembler(clips)
    s.update(fini=True, jour=jour)
    sauver(s)
    print(f"VIDEO FINALE : {d:.1f}s -> output/curios.mp4")


if __name__ == "__main__":
    main()
