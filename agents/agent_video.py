"""Agent video CURIOS : genere les clips Agnes (9:16) DANS L'ORDRE, patient et reprenable.
Le clip N recoit les 4 dernieres images du clip N-1 ; avec PARALLELE=2 le clip suivant part en avance avec l'image de Matheo seule.
Les images de reference ne sont JAMAIS abandonnees (un clip sans images n'existe que pour le clip 1, ou avec SECOURS_TEXTE=oui).
Un clip n'est "PRET" qu'une fois telecharge ET verifie (ffprobe). Aucun clip n'est jamais declare mort : on relance sans fin
(prompt simplifie, moins d'images, autre voie, pauses croissantes) jusqu'a la fin du temps imparti, puis le workflow reprend.
Pour un clip avec images, 2 voies : "data" (images integrees dans la demande) puis "url" (images publiees sur
une branche du depot public) si Agnes refuse les images. Un clip sans images n'existe que pour le clip 1
(ou avec SECOURS_TEXTE=oui). "File pleine" n'arrete JAMAIS le script : il insiste, jusqu'a 18 requetes/minute.
La cle (AGNES_API_KEY) vient du secret GitHub et n'est jamais affichee."""
import base64, glob, json, math, os, pathlib, re, subprocess, sys, tempfile, time
import unicodedata
import urllib.error, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from agent_director import MATHEO, STYLE   # apparence fixe de Matheo (meme dossier agents/)

API = "https://apihub.agnes-ai.com"
MODEL = "agnes-video-2.5-flash"
KEY = os.environ.get("AGNES_API_KEY", "").strip()
WORK = pathlib.Path("work")          # sauvegarde entre deux lancements (cache GitHub)
OUT = pathlib.Path("output")
CLIP_S = max(4, min(12, int(os.environ.get("CLIP_SECONDES") or 8)))   # duree d'un clip : 8 s (prouve) ; Agnes annonce 4 a 12 s (a verifier)
MIN_CLIPS, MAX_CLIPS = math.ceil(64 / CLIP_S), 12 if CLIP_S <= 8 else math.ceil(130 / CLIP_S)   # au moins 64 s (> 1min01)
DEADLINE = time.time() + float(os.environ.get("MAX_MINUTES", "335")) * 60
RETRY = (408, 429, 500, 502, 503, 504, 520, 522, 524, 599)
VOIE_IMAGES = (os.environ.get("VOIE_IMAGES") or "data").strip().lower()   # "data" (prouve) ou "url" en premier
SECOURS_TEXTE = (os.environ.get("SECOURS_TEXTE") or "non").strip().lower() in ("oui", "1", "true")
PALIERS = (3.35, 4.0, 4.6)   # secondes entre 2 requetes : 18/min, puis 15/min, puis 13/min (limite gratuite Agnes : 20/min)
RYTHME = [0]                 # palier actuel
DERNIER_429 = [0.0]          # heure du dernier "trop de requetes"
RETOUR_18 = 1800             # 30 min sans "trop de requetes" : retour a 18/min
PLEINE_JUSQUA = [0.0]
PAUSE_SUIVI = 15     # secondes entre 2 verifications d'un meme clip
DERNIER = [0.0]      # heure de la derniere requete
FROID = [0.0]        # pas de requete avant cette heure (apres un "trop de requetes")
LIMITES = [0]        # nombre de "trop de requetes" d'affilee
PARALLELE = max(1, int(os.environ.get("PARALLELE") or 1))   # 1 = un seul clip a la fois, dans l ordre, chaque clip recoit les 4 dernieres images du precedent (defaut) ; 2 = mode rapide non recommande (continuite perdue)
REFDIR = pathlib.Path("assets/matheo_ref")   # images de reference de Matheo (depot)
REF_MODE = (os.environ.get("REF_MATHEO") or "toujours").strip().lower()   # "toujours" (defaut : image de Matheo dans chaque clip) ou "non"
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
    """18/min ; chaque rappel a l'ordre d'Agnes descend d'un palier (15 puis 13/min) ; 30 min de calme : retour a 18/min."""
    if RYTHME[0] and time.time() - DERNIER_429[0] >= RETOUR_18:
        RYTHME[0] = 0
        print("Agnes ne dit plus rien depuis 30 min : retour a 18 requetes/min.")
    return PALIERS[RYTHME[0]]


def trop_de_requetes(ou):
    LIMITES[0] += 1
    if LIMITES[0] >= 6:
        raise Fatal("Agnes repond 'trop de requetes' 6 fois d'affilee : j'arrete pour proteger ta cle. "
                    "Relance dans quelques heures.")
    FROID[0] = time.time() + 60                       # on attend 1 min
    DERNIER_429[0] = time.time()
    RYTHME[0] = min(len(PALIERS) - 1, RYTHME[0] + 1)  # 18 -> 15 -> 13 par minute
    print(f"Agnes demande de ralentir ({ou}) : pause 1 min, puis {round(60 / PALIERS[RYTHME[0]])} requetes/min "
          f"(retour a 18 apres 30 min de calme) ({LIMITES[0]}/6).")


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


def prompt(i, n, titre, scene, mode, k_images=4):
    base = (f"Vertical 9:16 animation in a Minecraft-like voxel 3D world, colorful and funny. {STYLE} "
            f"Main character {MATHEO} He must look EXACTLY the same in every shot and be easy to spot: all other characters wear clearly different colors, never black and red, never a teal t-shirt with blue trousers. "
            "Visual storytelling only: no talking avatar, no lip sync, no dialogue, no readable text, "
            "no captions, no subtitles, no watermark. Dynamic camera, lively environment. "
            "Never hold a still image: everything moves from the first frame to the last. ")
    if mode == "reference":
        if REF and i > 1 and k_images > 0:
            tete = ("<Picture 1> is the character reference sheet of Matheo, the MAIN character only: use it solely to keep his face, hair and clothes identical. Ignore its white background, its T-pose and its layout, and never give his look to any other character. "
                    "<Picture 2>, <Picture 3> and <Picture 4> are consecutive frames from the end of the previous "
                    "clip; <Picture 4> is the latest. ")
        elif REF:
            tete = "<Picture 1> is the character reference sheet of Matheo, the MAIN character only: use it solely to keep his face, hair and clothes identical. Ignore its white background, its T-pose and its layout, and never give his look to any other character. "
        else:
            k = max(1, min(4, k_images))
            noms = ", ".join(f"<Picture {x}>" for x in range(1, k + 1))
            tete = (f"{noms} {'are consecutive frames' if k > 1 else 'is the last frame'} from the end of the "
                    f"previous clip; <Picture {k}> is the latest. ")
        if i > 1 and k_images <= 0:
            tete += ("This clip follows the previous scene of the same story: same place, same time, same props. "
                     "The action and the camera are already moving from the first frame, never a still frame. ")
        elif i > 1:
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


NIVEAUX = {0: "prompt complet, 4 images", 1: "prompt simplifie, 4 images", 2: "prompt simplifie, 2 images",
           3: "prompt simplifie, 1 image (la derniere)"}
NB_IMAGES = {0: 4, 1: 4, 2: 2, 3: 1}


def durcir(j, raison):
    """Un clip bloque ? On ne s'arrete JAMAIS et on garde TOUJOURS les images du clip d'avant : on change de strategie
    (prompt simplifie, moins d'images), en alternant les voies, avec une pause croissante (10 min au plus), en boucle."""
    j["cycles"] = j.get("cycles", 0) + 1
    j["niveau"] = (j.get("niveau", 0) + 1) % 4
    pause = min(600, 60 * j["cycles"])
    j.update(essais=0, err=0, vid="", n_voie=0, voie=None, urls=None, next=time.time() + pause, st="", inconnus=0)
    print(f"Clip {j['i']} : {raison[:200]} -> nouvelle strategie : {NIVEAUX[j['niveau']]}, relance dans {pause // 60} min "
          f"(tentative {j['cycles']}).")


def voies(p, niveau=0, par=False):
    if not p and not par:
        return ["data", "texte"] if REF else ["texte"]
    ordre = ["url", "data"] if VOIE_IMAGES == "url" else ["data", "url"]
    return ordre + (["texte"] if SECOURS_TEXTE else [])


def extraire_images(clip, n=4):
    """Les n dernieres images reelles du clip, en JPEG leger (la derniere = la plus recente)."""
    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(clip)], capture_output=True, text=True, check=True).stdout.strip())
    out = []
    for off in ((0.90, 0.65, 0.40, 0.15) if n == 4 else (0.80, 0.45, 0.15)):
        b = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(max(0.02, d - off)), "-i", str(clip), "-frames:v", "1",
             "-vf", "scale=512:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "pipe:1"],
            capture_output=True, check=True).stdout
        if not b:
            raise RuntimeError("Image de reference introuvable.")
        out.append(b)
    return out


def dossier_matheo():
    """Images de Matheo, ou qu'elles soient rangees sous assets/ (nom de dossier sans accents ni majuscules contenant 'matheo')."""
    norm = lambda t: unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    trouves = []
    for d in [REFDIR] + [x for x in pathlib.Path("assets").rglob("*") if x.is_dir() and "matheo" in norm(x.name)]:
        trouves += sorted(d.glob("*.png")) + sorted(d.glob("*.jpg")) + sorted(d.glob("*.jpeg"))
    return list(dict.fromkeys(trouves))


def charger_ref():
    """Image de reference de Matheo (JPEG 512 px). Vide si le dossier assets/matheo_ref n'a pas d'image."""
    if REF_MODE != "toujours":
        print("Image de Matheo non utilisee (REF_MATHEO=non) : description texte + 4 dernieres images du clip.")
        return
    fichiers = dossier_matheo()
    if not fichiers:
        print("Pas d'image de Matheo (dossier assets/matheo_ref ou assets/Personnages/matheo) : clips sans reference de personnage.")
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


def compter(j, cle):
    j[cle] = j.get(cle, 0) + 1


def envoyer(s, j, n, titre, scene):
    jobs, now = s["jobs"], time.time()
    p = jobs[j["i"] - 2] if j["i"] > 1 else None
    par = False
    if p and not p["ok"]:
        premier = next(x["i"] for x in jobs if not x["ok"])
        if not REF or j["i"] - premier >= PARALLELE:
            return                                        # on attend que le clip d'avant soit fini
        par, p = True, None                               # envoi en avance : image de Matheo seule, sans images du clip precedent
    ordre = voies(p, j.get("niveau", 0), par)
    if j.get("voie") not in ordre:                        # premiere tentative pour ce clip
        dep = s.get("voie_depart")
        j.update(voie=dep if (p and dep in ordre) else ordre[0], n_voie=0, urls=None)
    if j.pop("saut", False):                              # images refusees (erreur, pas file pleine) : voie suivante
        k = ordre.index(j["voie"]) + 1
        if k >= len(ordre):
            durcir(j, f"Agnes refuse les images (voies {', '.join(ordre)}) : {j.get('dernier', '?')}")
            sauver(s)
            return
        print(f"Clip {j['i']} : voie '{j['voie']}' refusee -> voie '{ordre[k]}'.")
        j.update(voie=ordre[k], n_voie=0, urls=None)
        sauver(s)
    if j.get("par") != par:
        j.update(par=par, urls=None)                      # images differentes (avec ou sans le clip d'avant) : on republie
    voie = j["voie"]
    images = None
    if voie != "texte":
        try:
            imgs = (IMGS.get(j["i"]) or IMGS.setdefault(j["i"], extraire_images(chemin(p), 3 if REF else 4))) if p else []
            imgs = REF + imgs[-NB_IMAGES[j.get("niveau", 0)]:] if p else REF
        except Exception as e:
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
    payload = {"model": MODEL, "prompt": prompt(j["i"], n, *(simplifier(titre, scene) if j.get("niveau") else (titre, scene)), mode, len(images or []) - len(REF)), "mode": mode,
               "seconds": str(CLIP_S), "size": "720P", "aspect_ratio": "9:16", "n": 1}
    if images:
        payload["images"] = images
    code, r = appel_agnes(API + "/v1/videos", payload)
    vid = r.get("video_id") or r.get("id") or r.get("task_id")
    now = time.time()
    if code < 300 and vid:
        LIMITES[0] = 0
        j.update(vid=str(vid), mode=mode, poll=now, err=0, voie_ok=voie, st="", st_t=now, t_acc=now, inconnus=0, dl=0, n404=0)
        j.setdefault("t_envoi", int(now - s["t0"]))
        if voie != "texte":
            s["voie_depart"] = voie                       # les clips suivants commencent par la voie qui marche
        sauver(s)                                         # on retient tout de suite : pas de doublon possible
        print(f"Clip {j['i']}/{n} : Agnes a pris la tache a +{int(now - s['t0']) // 60} min "
              f"({len(images or [])} images par '{voie}'" + (f", niveau {j['niveau']}" if j.get("niveau") else "")
              + ") ; la video n'est pas encore faite, je surveille.")
        return
    texte = clean(json.dumps(r, ensure_ascii=False))
    bas = texte.lower()
    j["n_voie"] = j.get("n_voie", 0) + 1
    j["dernier"] = f"HTTP {code} {texte[:200]}"
    if j["n_voie"] == 1 or j["n_voie"] % 100 == 0:
        if "queue" in bas:
            print(f"Clip {j['i']} : la file d'Agnes est pleine, le clip attend une place (essai {j['n_voie']}).")
        else:
            print(f"Clip {j['i']} refuse (voie {voie}, essai {j['n_voie']}) : HTTP {code} {texte[:300]}")
    if "queue" in bas or "feedplane" in bas or "capacity" in bas:
        compter(j, "pleine")
        PLEINE_JUSQUA[0] = now + 90
        LIMITES[0] = 0                                    # Agnes sature : normal, on re-essaie
    elif code == 429:
        compter(j, "limite")
        trop_de_requetes("envoi")
    elif code in RETRY or code < 300:                     # 5xx, reseau coupe, ou HTTP 200 sans identifiant : temporaire
        compter(j, "temporaires")
        j["err"] = j.get("err", 0) + 1
        if j["err"] > 8:
            durcir(j, f"erreur Agnes repetee (HTTP {code}) : {texte[:100]}")
            return
        j["next"] = now + min(300, 30 * j["err"])
    elif code in (400, 422) and images:
        compter(j, "img_refusees")
        print(f"Clip {j['i']} : images refusees en voie '{voie}' (HTTP {code}) : {texte[:200]}")
        j["saut"] = True                                  # inutile d'insister : voie suivante
    elif code in (401, 403):
        raise Fatal(f"Agnes refuse la cle (HTTP {code}) : j'arrete tout. {texte[:200]}")
    else:
        compter(j, "refus")
        durcir(j, f"Agnes refuse le clip (HTTP {code}) : {texte[:150]}")


STATUTS_OK = ("completed", "complete", "succeeded", "success", "successful", "done", "finished")
STATUTS_KO = ("failed", "failure", "error", "errored", "cancelled", "canceled", "rejected", "expired", "timeout", "timed_out")
STATUTS_ATTENTE = ("queued", "queue", "pending", "waiting", "submitted", "created", "processing", "running",
                   "in_progress", "in-progress", "generating", "started", "starting")
STALL_MIN = 40       # minutes sans AUCUN changement de statut : la tache est consideree perdue et on la relance


def lire_statut(r):
    """(statut en minuscules, url ou None, raison d'echec) a partir de la reponse brute d'Agnes."""
    d = r.get("data") if isinstance(r.get("data"), dict) else r
    st = str(d.get("status") or d.get("state") or d.get("task_status") or r.get("status") or "").strip().lower()
    url = d.get("url") or d.get("video_url") or r.get("url") or r.get("video_url")
    if not url and isinstance(d.get("output"), dict):
        url = d["output"].get("url") or d["output"].get("video_url")
    raison = d.get("error") or d.get("message") or d.get("fail_reason") or d.get("failure_reason") or r.get("error") or ""
    return st, (url.strip() if isinstance(url, str) and url.strip() else None), str(raison)[:200]


def verifier_clip(chemin_clip):
    """Un clip n'est PRET que s'il se lit : flux video, au moins 3 s."""
    try:
        d = duree_fichier(chemin_clip)
        v = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", str(chemin_clip)], capture_output=True, text=True).stdout.strip()
    except Exception as e:
        return False, f"illisible ({str(e)[:60]})"
    if not v:
        return False, "pas de flux video"
    if d < 3:
        return False, f"trop court ({d:.1f}s)"
    return True, f"{d:.1f}s"


def abandonner(j, raison, relancer_meme=True):
    """La tache Agnes en cours est perdue : on oublie son identifiant et on renvoie le clip (meme strategie)."""
    print(f"Clip {j['i']} : tache Agnes {j.get('vid', '')[:12]} perdue ({raison}) -> j'envoie une nouvelle tache.")
    compter(j, "perdues")
    j.update(vid="", n_voie=0, st="", inconnus=0, dl=0, next=time.time() + 30)


def suivre(s, j):
    now = time.time()
    if now - j.get("poll", 0) < (6 if (j.get("prog") or 0) >= 60 else PAUSE_SUIVI):   # clip presque fini : on verifie plus souvent pour enchainer sans attendre
        return
    j["poll"] = now
    code, r = appel_agnes(API + "/agnesapi?" + urllib.parse.urlencode({"video_id": j["vid"], "model_name": MODEL}))
    if code == 429:
        trop_de_requetes("suivi")
        return
    if code in RETRY:
        return
    LIMITES[0] = 0                                        # reponse normale : on remet le compteur a zero
    brut = clean(json.dumps(r, ensure_ascii=False))[:400]
    st, u, raison = lire_statut(r)
    if code == 404:                                       # tache pas (encore) connue : on tolere ~1 min puis on la renvoie
        j["n404"] = j.get("n404", 0) + 1
        print(f"Clip {j['i']} : Agnes ne connait pas la tache (404, {j['n404']}/5) : {brut[:160]}")
        if j["n404"] >= 5:
            j["n404"] = 0
            abandonner(j, "404 repete")
            sauver(s)
        return
    j["n404"] = 0
    p_ = r.get("progress") if isinstance(r.get("progress"), (int, float)) else None
    j["prog"] = p_ or 0
    if st != j.get("st"):                                 # on ecrit chaque changement de statut, avec la reponse brute
        avance = r.get("progress") if isinstance(r.get("progress"), (int, float)) else None
        txt = {"pending": "en attente chez Agnes", "in_progress": "generation en cours"}.get(st, f"statut '{st or 'inconnu'}'")
        print(f"Clip {j['i']} : {txt}" + (f" ({avance:.0f} %)" if avance is not None else "")
              + ("" if st in ("pending", "in_progress", "completed") else f" | reponse brute : {brut}"))
        j.update(st=st, st_t=now)
    if (st in STATUTS_OK or (u and st not in STATUTS_KO and st not in STATUTS_ATTENTE)) and u:
        try:
            telecharger(u, chemin(j))
            bon, detail = verifier_clip(chemin(j))
        except Exception as e:
            bon, detail = False, f"telechargement rate ({str(e)[:80]})"
        if not bon:
            chemin(j).unlink(missing_ok=True)
            j["dl"] = j.get("dl", 0) + 1
            print(f"Clip {j['i']} : fichier refuse ({detail}), essai {j['dl']}/3.")
            if j["dl"] >= 3:
                abandonner(j, "fichier invalide 3 fois")
                sauver(s)
            return
        j.update(ok=True, vid="", t_fini=int(now - s["t0"]), dl=0)
        sauver(s)
        print(f"Clip {j['i']} PRET (telecharge et verifie : {detail}) a +{j['t_fini'] // 60} min.")
    elif st in STATUTS_OK:                                # "termine" mais sans lien video : anormal
        j["inconnus"] = j.get("inconnus", 0) + 1
        print(f"Clip {j['i']} : termine sans lien video ({j['inconnus']}/5) : {brut[:200]}")
        if j["inconnus"] >= 5:
            abandonner(j, "termine sans url")
            sauver(s)
    elif st in STATUTS_KO:
        j["essais"] = j.get("essais", 0) + 1
        j.update(vid="", next=now + 30, n_voie=0, st="")
        compter(j, "echecs_agnes")
        print(f"Clip {j['i']} echoue cote Agnes (essai {j['essais']}/3) : {raison or brut[:200]}")
        if j["essais"] >= 3:
            durcir(j, "3 echecs chez Agnes")
        sauver(s)
    elif st in STATUTS_ATTENTE:
        j["inconnus"] = 0
    else:                                                 # statut inconnu ou vide : on le dit, sans jamais l'ignorer
        j["inconnus"] = j.get("inconnus", 0) + 1
        if j["inconnus"] in (1, 5, 20):
            print(f"Clip {j['i']} : statut non reconnu '{st}' ({j['inconnus']} fois) : {brut}")
    if j.get("vid") and now - j.get("st_t", j.get("t_acc", now)) > STALL_MIN * 60:
        abandonner(j, f"aucun changement depuis {STALL_MIN} min")
        sauver(s)


def moteur(s, n, titre, scenes):
    jobs = s["jobs"]
    dernier_log = 0
    while time.time() < DEADLINE:
        for j in jobs:
            if not j["ok"] and chemin(j).exists() and verifier_clip(chemin(j))[0]:
                j["ok"] = True
        if all(j["ok"] for j in jobs):
            return "ok"
        for j in jobs:
            if j["ok"]:
                continue
            if j["vid"]:
                suivre(s, j)
            elif time.time() >= j.get("next", 0):
                envoyer(s, j, n, titre, scenes[j["i"] - 1])
        sauver(s)
        if time.time() - dernier_log > 300:
            dernier_log = time.time()
            att = [j["i"] for j in jobs if not j["ok"] and not j["vid"]][:1]
            etat = [f"clip {j['i']} {j.get('st') or 'envoye'}" for j in jobs if j["vid"]]
            print(f"[+{int(dernier_log - s['t0']) // 60} min] {sum(j['ok'] for j in jobs)}/{n} clips prets | "
                  + (" ; ".join(etat) if etat else (f"clip {att[0]} attend une place dans la file d'Agnes" if att else "rien en cours"))
                  + f" | refus 'file pleine' {sum(j.get('pleine', 0) for j in jobs)} (normal), vraies erreurs : "
                    f"{sum(j.get('temporaires', 0) + j.get('echecs_agnes', 0) + j.get('img_refusees', 0) for j in jobs)}")
        time.sleep(1)
    return "temps"


def rapport(s, n, verdict):
    lignes = [f"RAPPORT : {verdict} | {n} clips (temps en s depuis le lancement)",
              "clip voie   accepte  fini  file_pleine temporaires img_refusees echecs_agnes perdues niveau"]
    for j in s["jobs"]:
        lignes.append(f"{j['i']:>4} {j.get('voie_ok', '-'):>6} {j.get('t_envoi', '-'):>7} {j.get('t_fini', '-'):>5} "
                      f"{j.get('pleine', 0):>10} {j.get('temporaires', 0):>11} {j.get('img_refusees', 0):>12} "
                      f"{j.get('echecs_agnes', 0):>12} {j.get('perdues', 0):>7} {j.get('niveau', 0):>6}")
    print("\n".join(lignes))
    OUT.mkdir(exist_ok=True)
    (OUT / "rapport-file.txt").write_text("\n".join(lignes), encoding="utf-8")


def duree_fichier(f):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(f)], capture_output=True, text=True, check=True).stdout.strip())


def assembler(clips):
    """Colle les clips. Le clip N recommence sur la derniere image du clip N-1 : fondu enchaine de 0,2 s entre deux clips
    (plus de micro-pause), seulement si la video reste d'au moins 61,5 s. Si le fondu echoue : collage simple (coupe 0,2 s)."""
    OUT.mkdir(exist_ok=True)
    durees = [duree_fichier(c) for c in clips]
    fond = 0.2 if len(clips) > 1 and sum(durees) - 0.2 * (len(clips) - 1) >= 61.5 else 0.0
    final = OUT / "curios.mp4"
    cadre = "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1"
    sortie = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-an", str(final)]
    fait = False
    if fond:
        try:
            filtres = [f"[{k}:v]{cadre},fps=24,format=yuv420p[v{k}]" for k in range(len(clips))]
            cumul, prec = 0.0, "v0"
            for k in range(1, len(clips)):
                cumul += durees[k - 1]
                filtres.append(f"[{prec}][v{k}]xfade=transition=fade:duration={fond}:offset={cumul - fond * k:.3f}[x{k}]")
                prec = f"x{k}"
            cmd = ["ffmpeg", "-y", "-loglevel", "error"] + [x for c in clips for x in ("-i", str(c))] \
                + ["-filter_complex", ";".join(filtres), "-map", f"[{prec}]"] + sortie
            fait = subprocess.run(cmd).returncode == 0 and final.exists() and abs(duree_fichier(final) - (sum(durees) - fond * (len(clips) - 1))) < 1.0
        except Exception as e:
            print(f"Fondu enchaine impossible ({str(e)[:100]}) : collage simple.")
        if not fait:
            print("Fondu enchaine non reussi : collage simple.")
    if not fait:
        coupe = fond
        liste = OUT / "concat.txt"
        liste.write_text("".join(f"file '{pathlib.Path(c).resolve()}'\n" + (f"inpoint {coupe}\n" if coupe and k else "")
                                 for k, c in enumerate(clips)), encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(liste),
                        "-vf", cadre] + sortie, check=True)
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
    for j in s["jobs"]:                                   # anciens etats : plus aucun clip "mort", on repart proprement
        if j.pop("mort", None):
            j.update(essais=0, err=0, vid="", n_voie=0, voie=None, urls=None, next=0)
            print(f"Clip {j['i']} : ancien echec repris.")
        if j.get("vid") and "t_acc" not in j:             # tache d'une ancienne version : le delai de blocage repart de maintenant
            j.update(t_acc=time.time(), st_t=time.time())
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
    d = assembler([chemin(j) for j in s["jobs"]])
    s.update(fini=True, jour=jour)
    sauver(s)
    print(f"VIDEO FINALE : {d:.1f}s -> output/curios.mp4")


if __name__ == "__main__":
    main()


    
