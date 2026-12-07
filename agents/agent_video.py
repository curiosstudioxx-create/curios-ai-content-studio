"""Agent video CURIOS : genere les clips Agnes (9:16) DANS L'ORDRE, patient et reprenable.
Le clip N n'est demande que quand le clip N-1 est fini ET telecharge ; il recoit ses 4 dernieres images.
Pour un clip avec images, 2 voies : "data" (images integrees dans la demande) puis "url" (images publiees sur
une branche du depot public) si Agnes refuse les images. Un clip sans images n'existe que pour le clip 1
(ou avec SECOURS_TEXTE=oui). "File pleine" n'arrete JAMAIS le script : il insiste, jusqu'a 18 requetes/minute.
La cle (AGNES_API_KEY) vient du secret GitHub et n'est jamais affichee."""
import base64, glob, json, math, os, pathlib, re, subprocess, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from agent_director import MATHEO, STYLE   # apparence fixe de Matheo (meme dossier agents/)

API = "https://apihub.agnes-ai.com"
MODEL = "agnes-video-2.5-flash"
KEY = os.environ.get("AGNES_API_KEY", "").strip()
WORK = pathlib.Path("work")          # sauvegarde entre deux lancements (cache GitHub)
OUT = pathlib.Path("output")
CLIP_S = 8
MIN_CLIPS, MAX_CLIPS = 8, 12         # 8 x 8 s = 64 s minimum (> 1min01)
DEADLINE = time.time() + float(os.environ.get("MAX_MINUTES", "335")) * 60
RETRY = (408, 429, 500, 502, 503, 504, 520, 522, 524, 599)
SECOURS_TEXTE = (os.environ.get("SECOURS_TEXTE") or "non").strip().lower() in ("oui", "1", "true")
ECART = 3.35         # secondes entre 2 requetes = 18/min maximum (limite gratuite Agnes : 20/min)
ECART_LENT = 4.0     # 15/min : rythme apres un rappel a l'ordre d'Agnes
LENT_JUSQUA = [0.0]  # on reste lent jusqu'a cette heure
PAUSE_SUIVI = 15     # secondes entre 2 verifications d'un meme clip
DERNIER = [0.0]      # heure de la derniere requete
FROID = [0.0]        # pas de requete avant cette heure (apres un "trop de requetes")
LIMITES = [0]        # nombre de "trop de requetes" d'affilee
REFDIR = pathlib.Path("assets/matheo_ref")   # images de reference de Matheo (depot)
REF_MODE = (os.environ.get("REF_MATHEO") or "non").strip().lower()   # "non" (defaut, prouve) ou "toujours"
REF = []             # [JPEG de Matheo] une fois charge ; [] s'il n'y a pas d'image
IMGS = {}            # images deja extraites : numero de clip -> 4 JPEG (en memoire)


class Fatal(Exception):
    pass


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


def appel_agnes(url, payload=None):
    """TOUTES les requetes Agnes passent ici : jamais plus de 18/min, pause si Agnes demande de ralentir."""
    attente = max(DERNIER[0] + ecart_pour(), FROID[0]) - time.time()
    if attente > 0:
        time.sleep(attente)
    DERNIER[0] = time.time()
    return http(url, payload)


def ecart_pour():
    """18/min en temps normal ; 15/min seulement apres un rappel a l'ordre d'Agnes."""
    return ECART_LENT if time.time() < LENT_JUSQUA[0] else ECART


def trop_de_requetes(ou):
    LIMITES[0] += 1
    if LIMITES[0] >= 6:
        raise Fatal("Agnes repond 'trop de requetes' 6 fois d'affilee : j'arrete pour proteger ta cle. "
                    "Relance dans quelques heures.")
    pause = min(300, 60 * LIMITES[0])                 # 1, 2, 3, 4, 5 min
    FROID[0] = time.time() + pause
    LENT_JUSQUA[0] = FROID[0] + 600                   # puis 10 min a 15/min avant de remonter a 18
    print(f"Agnes demande de ralentir ({ou}) : pause {pause // 60} min, puis 15 requetes/min pendant 10 min, "
          f"puis retour a 18 ({LIMITES[0]}/6).")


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
    """Histoire validee par le Relecteur la plus recente et pas encore utilisee (jamais une histoire non relue)."""
    for f in sorted(glob.glob("data/sujet_*.json"), reverse=True):
        if f in s["used"]:
            continue
        try:
            o = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
        except ValueError:
            continue
        if o.get("histoire") and o.get("statut") == "valide":
            return f
    return None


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
def simplifier(titre, scene):
    """Niveau 1+ : titre seul (sans la longue description du decor) et debut de la scene."""
    t = titre.split(". Character and style:")[0]
    sc = scene if len(scene) <= 260 else scene[:260].rsplit(" ", 1)[0] + "."
    return t, sc


def prompt(i, n, titre, scene, mode):
    base = (f"Vertical 9:16 animation in a Minecraft-like voxel 3D world, colorful and funny. {STYLE} "
            f"Main character {MATHEO} He must look EXACTLY the same in every shot and be easy to spot: all other characters wear clearly different colors, never black and red, never a teal t-shirt with blue trousers. "
            "Visual storytelling only: no talking avatar, no lip sync, no dialogue, no readable text, "
            "no captions, no subtitles, no watermark. Dynamic camera, lively environment. "
            "Never hold a still image: everything moves from the first frame to the last. ")
    if mode == "reference":
        if REF and i > 1:
            tete = ("<Picture 1> is the character reference of Matheo: keep his exact look. "
                    "<Picture 2>, <Picture 3> and <Picture 4> are consecutive frames from the end of the previous "
                    "clip; <Picture 4> is the latest. ")
        elif REF:
            tete = "<Picture 1> is the character reference of Matheo: keep his exact look. "
        else:
            tete = ("<Picture 1>, <Picture 2>, <Picture 3> and <Picture 4> are consecutive frames from the end of the "
                    "previous clip; <Picture 4> is the latest. ")
        if i > 1:
            tete += ("Continue the story from there: the first shot starts where the previous clip ended, "
                     "but the action and the camera are already moving, never a still frame. "
                     "Keep the same environment, lighting and style. ")
        base = tete + base
    return base + f"Story: {titre}. Scene {i}/{n}: {scene}"


def telecharger(url, dest):
    # pas d'en-tete Authorization ici : on n'envoie jamais la cle a un autre serveur
    req = urllib.request.Request(url, headers={"User-Agent": "CURIOS-video"})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    if len(data) < 1000:
        raise RuntimeError("Video telechargee invalide.")
    pathlib.Path(dest).write_bytes(data)


def chemin(j):
    return WORK / "clips" / f"clip_{j['i']:02d}.mp4"


def durcir(j, raison):
    """Un clip bloque ? On ne s'arrete jamais : prompt plus simple (niveau 1), puis sans images (niveau 2),
    avec une pause de plus en plus longue (10 min maximum), jusqu'a la fin du temps imparti."""
    j["niveau"] = min(3, j.get("niveau", 0) + 1)
    j.update(essais=0, err=0, vid="", n_voie=0, voie=None, urls=None, next=time.time() + min(600, 120 * j["niveau"]))
    print(f"Clip {j['i']} : {raison[:200]} -> je corrige (niveau {j['niveau']} : "
          f"{'prompt simplifie' if j['niveau'] == 1 else 'prompt simplifie sans images'}) et je relance dans "
          f"{min(600, 120 * j['niveau']) // 60} min.")


def voies(p, niveau=0):
    if niveau >= 2:
        return ["texte"]
    if not p:
        return ["data", "texte"] if REF else ["texte"]
    return ["data", "url"] + (["texte"] if SECOURS_TEXTE else [])


def extraire_images(clip, n=4):
    """Les n dernieres images reelles du clip, en JPEG leger (la derniere = la plus recente)."""
    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(clip)], capture_output=True, text=True, check=True).stdout.strip())
    out = []
    for off in ((0.90, 0.65, 0.40, 0.15) if n == 4 else (0.80, 0.45, 0.15)):
        b = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(max(0.02, d - off)), "-i", str(clip), "-frames:v", "1",
             "-vf", "scale=288:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "pipe:1"],
            capture_output=True, check=True).stdout
        if not b:
            raise RuntimeError("Image de reference introuvable.")
        out.append(b)
    return out


def charger_ref():
    """Image de reference de Matheo (JPEG 512 px). Vide si le dossier assets/matheo_ref n'a pas d'image."""
    if REF_MODE != "toujours":
        print("Image de Matheo non utilisee (REF_MATHEO=non) : description texte + 4 dernieres images du clip.")
        return
    fichiers = sorted(REFDIR.glob("*.png")) + sorted(REFDIR.glob("*.jpg"))
    if not fichiers:
        print("Pas d'image de Matheo dans assets/matheo_ref : clips sans reference de personnage.")
        return
    f = min(fichiers, key=lambda x: x.stat().st_size)    # la planche de reference (fond blanc) est la plus legere
    b = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(f), "-vf", "scale=512:-2", "-frames:v", "1",
                        "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "pipe:1"],
                       capture_output=True).stdout
    if b:
        REF.append(b)
        print(f"Image de Matheo : {f.name} ({len(b) // 1024} Ko).")


def publier_images(i, imgs):
    """Met les images sur une branche du depot public (curios-frames-clipNN) : URL publique raw.githubusercontent."""
    repo, tok = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_TOKEN", "")
    if not repo or not tok:
        raise RuntimeError("GITHUB_REPOSITORY ou GITHUB_TOKEN absent")
    branche = f"curios-frames-clip{i:02d}"
    noms = [f"clip{i:02d}_{int(time.time())}_{k}.jpg" for k in range(len(imgs))]
    d = tempfile.mkdtemp()
    for nom, b in zip(noms, imgs):
        (pathlib.Path(d) / nom).write_bytes(b)

    def git(*a):
        r = subprocess.run(["git", *a], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(("git " + a[0] + " : " + (r.stderr or r.stdout)).replace(tok, "***")[:300])

    git("init", "-q")
    git("checkout", "-q", "-b", branche)
    git("config", "user.email", "curios-bot@users.noreply.github.com")
    git("config", "user.name", "curios-bot")
    git("add", ".")
    git("commit", "-q", "-m", f"images de reference clip {i}")
    git("push", "-q", "--force", f"https://x-access-token:{tok}@github.com/{repo}.git", branche)
    return [f"https://raw.githubusercontent.com/{repo}/{branche}/{nom}" for nom in noms]


def envoyer(s, j, n, titre, scene):
    jobs, now = s["jobs"], time.time()
    p = jobs[j["i"] - 2] if j["i"] > 1 else None
    if p and not p["ok"]:
        return                                            # on attend que le clip d'avant soit fini
    ordre = voies(p, j.get("niveau", 0))
    if j.get("voie") not in ordre:                        # premiere tentative pour ce clip
        dep = s.get("voie_depart")
        j.update(voie=dep if (p and dep in ordre) else ordre[0], n_voie=0, urls=None)
    if j.pop("saut", False):                              # images refusees (erreur, pas file pleine) : voie suivante
        k = ordre.index(j["voie"]) + 1
        if k >= len(ordre):
            j["niveau"] = 1                                   # durcir() passera au niveau 2 : clip sans images
            durcir(j, f"Agnes refuse les images (voies {', '.join(ordre)}) : {j.get('dernier', '?')}")
            sauver(s)
            return
        print(f"Clip {j['i']} : voie '{j['voie']}' refusee -> voie '{ordre[k]}'.")
        j.update(voie=ordre[k], n_voie=0, urls=None)
        sauver(s)
    voie = j["voie"]
    images = None
    if voie != "texte":
        try:
            imgs = IMGS.get(j["i"]) or IMGS.setdefault(j["i"], REF + (extraire_images(chemin(p), 3 if REF else 4) if p else []))
        except Exception as e:
            j["niveau"] = 1
            durcir(j, f"images impossibles a preparer ({str(e)[:100]})")
            sauver(s)
            return
        if voie == "data":
            images = ["data:image/jpeg;base64," + base64.b64encode(b).decode("ascii") for b in imgs]
        else:
            if not j.get("urls"):
                try:
                    j["urls"] = publier_images(j["i"], imgs)
                    print(f"Clip {j['i']} : images publiees ({j['urls'][-1]}).")
                except Exception as e:
                    print(f"Clip {j['i']} : publication des images impossible ({str(e)[:200]}).")
                    j["saut"] = True
                    return
            images = j["urls"]
    mode = "reference" if images else "text"
    payload = {"model": MODEL, "prompt": prompt(j["i"], n, *(simplifier(titre, scene) if j.get("niveau") else (titre, scene)), mode), "mode": mode,
               "seconds": str(CLIP_S), "size": "720P", "aspect_ratio": "9:16", "n": 1}
    if images:
        payload["images"] = images
    code, r = appel_agnes(API + "/v1/videos", payload)
    vid = r.get("video_id") or r.get("id") or r.get("task_id")
    now = time.time()
    if code < 300 and vid:
        LIMITES[0] = 0
        j.update(vid=str(vid), mode=mode, poll=now, err=0, voie_ok=voie)
        j.setdefault("t_envoi", int(now - s["t0"]))
        if voie != "texte":
            s["voie_depart"] = voie                       # les clips suivants commencent par la voie qui marche
        sauver(s)                                         # on retient tout de suite : pas de doublon possible
        print(f"Clip {j['i']}/{n} ACCEPTE par Agnes (voie {voie}) a +{int(now - s['t0'])}s.")
        return
    texte = clean(json.dumps(r, ensure_ascii=False))
    bas = texte.lower()
    j["pleine"] = j.get("pleine", 0) + 1
    j["n_voie"] = j.get("n_voie", 0) + 1
    j["dernier"] = f"HTTP {code} {texte[:200]}"
    if j["n_voie"] == 1 or j["n_voie"] % 100 == 0:
        if "queue" in bas:
            print(f"Clip {j['i']} : la file d'Agnes est pleine, je re-essaie (essai {j['n_voie']}).")
        else:
            print(f"Clip {j['i']} refuse (voie {voie}, essai {j['n_voie']}) : HTTP {code} {texte[:300]}")
    if "queue" in bas or "feedplane" in bas or "capacity" in bas:
        LIMITES[0] = 0                                    # Agnes sature : normal, on re-essaie
    elif code == 429:
        trop_de_requetes("envoi")
    elif code in RETRY:
        j["err"] = j.get("err", 0) + 1
        if j["err"] > 8:
            durcir(j, f"erreur Agnes repetee (HTTP {code}) : {texte[:100]}")
            return
        j["next"] = now + min(300, 30 * j["err"])
    elif code in (400, 422) and images:
        print(f"Clip {j['i']} : images refusees en voie '{voie}' (HTTP {code}) : {texte[:200]}")
        j["saut"] = True                                  # inutile d'insister : voie suivante
    elif code in (401, 403):
        raise Fatal(f"Agnes refuse la cle (HTTP {code}) : j'arrete tout. {texte[:200]}")
    else:
        durcir(j, f"Agnes refuse le clip (HTTP {code}) : {texte[:150]}")


def suivre(s, j):
    now = time.time()
    if now - j.get("poll", 0) < PAUSE_SUIVI:
        return
    j["poll"] = now
    code, r = appel_agnes(API + "/agnesapi?" + urllib.parse.urlencode({"video_id": j["vid"], "model_name": MODEL}))
    if code == 429:
        trop_de_requetes("suivi")
        return
    if code in RETRY:
        return
    LIMITES[0] = 0                                        # reponse normale : on remet le compteur a zero
    st = str(r.get("status", "")).lower()
    if st == "completed":
        u = r.get("url") or r.get("video_url")
        try:
            if not u:
                raise RuntimeError("pas d'url")
            telecharger(u, chemin(j))
        except Exception as e:
            print(f"Clip {j['i']} : telechargement rate ({str(e)[:80]}), je reessaie.")
            return
        j.update(ok=True, vid="", t_fini=int(now - s["t0"]))
        sauver(s)
        print(f"Clip {j['i']} PRET a +{j['t_fini']}s.")
    elif st == "failed" or code == 404:
        j["essais"] = j.get("essais", 0) + 1
        j.update(vid="", next=now + 30, n_voie=0)
        print(f"Clip {j['i']} echoue cote Agnes (essai {j['essais']}/3) : {clean(json.dumps(r, ensure_ascii=False))[:200]}")
        if j["essais"] >= 3:
            durcir(j, "3 echecs chez Agnes")
        sauver(s)


def moteur(s, n, titre, scenes):
    jobs = s["jobs"]
    dernier_log = 0
    while time.time() < DEADLINE:
        for j in jobs:
            if not j["ok"] and chemin(j).exists():
                j["ok"] = True
            if j["i"] > 1 and jobs[j["i"] - 2].get("mort") and not j["ok"]:
                j["mort"] = True                          # sans le clip d'avant, impossible de continuer
        if all(j["ok"] for j in jobs):
            return "ok"
        if all(j["ok"] or j.get("mort") for j in jobs):
            return "bloque"
        for j in jobs:
            if j["ok"] or j.get("mort"):
                continue
            if j["vid"]:
                suivre(s, j)
            elif time.time() >= j.get("next", 0):
                envoyer(s, j, n, titre, scenes[j["i"] - 1])
        sauver(s)
        if time.time() - dernier_log > 300:
            dernier_log = time.time()
            print(f"[+{int(dernier_log - s['t0'])}s] prets {sum(j['ok'] for j in jobs)}/{n}, "
                  f"en cours chez Agnes {sum(bool(j['vid']) for j in jobs)}, "
                  f"refus 'file pleine' (total) {sum(j.get('pleine', 0) for j in jobs)}")
        time.sleep(1)
    return "temps"


def rapport(s, n, verdict):
    lignes = [f"RAPPORT : {verdict} | {n} clips (temps en s depuis le lancement)",
              "clip voie   accepte  fini refus(total)"]
    for j in s["jobs"]:
        lignes.append(f"{j['i']:>4} {j.get('voie_ok', '-'):>6} {j.get('t_envoi', '-'):>7} {j.get('t_fini', '-'):>5} "
                      f"{j.get('pleine', 0):>6}")
    print("\n".join(lignes))
    OUT.mkdir(exist_ok=True)
    (OUT / "rapport-file.txt").write_text("\n".join(lignes), encoding="utf-8")


def duree_fichier(f):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(f)], capture_output=True, text=True, check=True).stdout.strip())


def assembler(clips):
    """Colle les clips. Le clip N recommence sur la derniere image du clip N-1 : on coupe 0,2 s au debut des
    clips 2.. (plus de micro-pause), seulement si la video reste d'au moins 61,5 s."""
    OUT.mkdir(exist_ok=True)
    total = sum(duree_fichier(c) for c in clips)
    coupe = 0.2 if total - 0.2 * (len(clips) - 1) >= 61.5 else 0.0
    liste = OUT / "concat.txt"
    liste.write_text("".join(f"file '{pathlib.Path(c).resolve()}'\n" + (f"inpoint {coupe}\n" if coupe and k else "")
                             for k, c in enumerate(clips)), encoding="utf-8")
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
    charger_ref()
    s = charger()
    jour = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
    manuel = os.environ.get("SCENARIO_FILE", "").strip()
    if s["fini"] or not s["scenario"] or manuel:
        f = manuel or choisir_scenario(s)
        if not f:
            print("Aucun nouveau sujet disponible : j'attends le prochain.")
            return
        if not f.startswith("data/") or not pathlib.Path(f).is_file():
            sys.exit("Fichier scenario invalide.")
        for p in (WORK / "clips").glob("*.mp4"):          # nouveau sujet seulement : anciens clips inutiles
            p.unlink()
        s.update(scenario=f, fini=False, jobs=[], en_cours={})
        s["used"].append(f)
        sauver(s)
    s["t0"] = time.time()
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
    ancien = {j["i"]: j for j in s.get("jobs", [])}
    # on garde tout ce qui existe deja (clips, identifiants Agnes en cours)
    s["jobs"] = [{**{"i": i, "vid": "", "ok": False, "mode": "", "next": 0}, **ancien.get(i, {})}
                 for i in range(1, n + 1)]
    for j in s["jobs"]:                                   # clips declares "morts" par l'ancienne version : on les relance
        if j.pop("mort", None):
            j.update(essais=0, err=0, vid="", n_voie=0, voie=None, urls=None, next=0, niveau=max(1, j.get("niveau", 0)))
            print(f"Clip {j['i']} : ancien echec repris, je relance avec un prompt simplifie.")
    sauver(s)
    print(f"Scenario : {s['scenario']} | {titre} | {n} clips de {CLIP_S}s dans l'ordre"
          + (" | secours texte ACTIF" if SECOURS_TEXTE else ""))
    try:
        res = moteur(s, n, titre_clip, scenes)
    except Fatal as e:
        sauver(s)
        rapport(s, n, "ARRET")
        print(f"::error::{e}")
        sys.exit(1)
    sauver(s)
    if res == "temps":
        faits = sum(j["ok"] for j in s["jobs"])
        rapport(s, n, f"NON TERMINEE ({faits}/{n})")
        print(f"::warning::Video NON terminee : {faits}/{n} clips prets, reprise au prochain lancement.")
        return
    if res == "bloque":
        rapport(s, n, "ECHEC (un clip a echoue 3 fois)")
        print("::error::Un clip a echoue 3 fois : la video n'est pas terminee. Relance le workflow pour reessayer.")
        sys.exit(1)
    d = assembler([chemin(j) for j in s["jobs"]])
    s.update(fini=True, jour=jour)
    sauver(s)
    print(f"VIDEO FINALE : {d:.1f}s -> output/curios.mp4")


if __name__ == "__main__":
    main()


    
