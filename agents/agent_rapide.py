"""Agent video RAPIDE. Les clips sont faits DANS L'ORDRE :
le clip N n'est demande que quand le clip N-1 est fini ET telecharge, avec ses 4 dernieres images.
Pour chaque clip, on essaie plusieurs "voies" d'envoi des images, chacune pendant PALIER_MIN minutes max :
  1. data : images JPEG legeres integrees dans la demande
  2. url  : images publiees sur une branche du depot (URL publique), comme Agnes le documente
  3. texte: (seulement si SECOURS_TEXTE=oui) clip sans images, la continuite est perdue pour ce clip
Si tout est refuse trop longtemps : arret propre avec la raison. Jamais plus de 17 requetes/minute,
et le rythme ralentit si Agnes refuse longtemps. CHAINES=1 (defaut) = continuite complete.
Utilise agent_video.py (inchange) et un dossier separe : la production n'est pas touchee."""
import base64, json, math, os, pathlib, subprocess, sys, tempfile, time, urllib.parse
import agent_video as av

CHAINES = max(1, int(os.environ.get("CHAINES") or "1"))
TEST_CLIPS = int(os.environ.get("TEST_CLIPS") or "0")
SECOURS_TEXTE = (os.environ.get("SECOURS_TEXTE") or "non").strip().lower() in ("oui", "1", "true")
PALIER_MIN = float(os.environ.get("PALIER_MIN") or "15")   # minutes max par voie pour les clips avec images
TEXTE_MIN = float(os.environ.get("TEXTE_MIN") or "45")     # minutes max pour un clip sans images
av.WORK = pathlib.Path(os.environ.get("WORK_DIR") or "work-test")
av.OUT = pathlib.Path(os.environ.get("OUT_DIR") or "output-test")
ECART = 3.4          # secondes entre 2 requetes = 17/min (limite gratuite Agnes : 20/min)
PAUSE_SUIVI = 15     # secondes entre 2 verifications d'un meme clip
ECART_COURANT = [ECART]
DERNIER = [0.0]      # heure de la derniere requete
FROID = [0.0]        # pas de requete avant cette heure (apres un "trop de requetes")
LIMITES = [0]        # nombre de "trop de requetes" d'affilee
IMGS = {}            # images deja extraites : numero de clip -> 4 JPEG (en memoire)


class Fatal(Exception):
    pass


def http(url, payload=None):
    """TOUTES les requetes Agnes passent ici : jamais plus de 17/min, pause longue si Agnes dit stop."""
    attente = max(DERNIER[0] + ECART_COURANT[0], FROID[0]) - time.time()
    if attente > 0:
        time.sleep(attente)
    DERNIER[0] = time.time()
    return av.http(url, payload)


def ecart_pour(duree):
    """Plus Agnes refuse longtemps, plus on ralentit : 17/min, puis 10/min, puis 6/min."""
    return ECART if duree < 300 else 6.0 if duree < 600 else 10.0


def trop_de_requetes(ou):
    LIMITES[0] += 1
    if LIMITES[0] >= 6:
        raise Fatal("Agnes repond 'trop de requetes' 6 fois d'affilee : j'arrete pour proteger ta cle. "
                    "Relance dans quelques heures.")
    pause = min(900, 60 * 2 ** LIMITES[0])
    FROID[0] = time.time() + pause
    print(f"Agnes dit 'trop de requetes' ({ou}) : pause de {pause // 60} min ({LIMITES[0]}/6).")


def chemin(j):
    return av.WORK / "clips" / f"clip_{j['i']:02d}.mp4"


def precedent(jobs, j):
    """Le clip d'avant dans la meme chaine, ou None."""
    if j["i"] > 1 and jobs[j["i"] - 2]["c"] == j["c"]:
        return jobs[j["i"] - 2]
    return None


def voies(p):
    if not p:
        return ["texte"]
    return ["data", "url"] + (["texte"] if SECOURS_TEXTE else [])


def extraire_images(clip):
    """Les 4 dernieres images reelles du clip, en JPEG leger (la derniere = la plus recente)."""
    d = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1",
         str(clip)], capture_output=True, text=True, check=True).stdout.strip())
    out = []
    for off in (0.90, 0.65, 0.40, 0.15):
        b = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(max(0.02, d - off)), "-i", str(clip), "-frames:v", "1",
             "-vf", "scale=288:-2", "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "pipe:1"],
            capture_output=True, check=True).stdout
        if not b:
            raise RuntimeError("Image de reference introuvable.")
        out.append(b)
    return out


def publier_images(i, imgs):
    """Met les images sur une branche du depot public (curios-frames-clipNN) : URL publique raw.githubusercontent."""
    repo, tok = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_TOKEN", "")
    if not repo or not tok:
        raise RuntimeError("GITHUB_REPOSITORY ou GITHUB_TOKEN absent")
    branche = f"curios-frames-clip{i:02d}"
    noms = [f"clip{i:02d}_{int(time.time())}_{k}.jpg" for k in range(4)]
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
    p = precedent(jobs, j)
    if p and not p["ok"]:
        return                                            # on attend que le clip d'avant soit fini
    ordre = voies(p)
    if j.get("voie") not in ordre:                        # premiere tentative pour ce clip
        dep = s.get("voie_depart")
        j.update(voie=dep if (p and dep in ordre) else ordre[0], debut=now, n_voie=0, urls=None)
    j.setdefault("depuis", now)
    limite = (TEXTE_MIN if j["voie"] == "texte" else PALIER_MIN) * 60
    if j.pop("saut", False) or now - j["debut"] > limite:
        k = ordre.index(j["voie"]) + 1
        if k >= len(ordre):
            raise Fatal(f"Agnes refuse le clip {j['i']} depuis {int((now - j['depuis']) / 60)} min "
                        f"(voies essayees : {', '.join(ordre)}). Dernier message d'Agnes : {j.get('dernier', '?')}. "
                        f"J'arrete pour ne pas spammer. Relance plus tard : le clip {j['i'] - 1} est conserve.")
        print(f"Clip {j['i']} : voie '{j['voie']}' sans succes -> voie '{ordre[k]}'.")
        j.update(voie=ordre[k], debut=now, n_voie=0, urls=None)
        av.sauver(s)
    voie = j["voie"]
    ECART_COURANT[0] = ecart_pour(now - j["debut"])
    images = None
    if voie != "texte":
        try:
            imgs = IMGS.get(j["i"]) or IMGS.setdefault(j["i"], extraire_images(chemin(p)))
        except Exception as e:
            raise Fatal(f"Impossible d'extraire les images du clip {p['i']} : {str(e)[:150]}")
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
    payload = {"model": av.MODEL, "prompt": av.prompt(j["i"], n, titre, scene, mode), "mode": mode,
               "seconds": str(av.CLIP_S), "size": "720P", "aspect_ratio": "9:16", "n": 1}
    if images:
        payload["images"] = images
    code, r = http(av.API + "/v1/videos", payload)
    vid = r.get("video_id") or r.get("id") or r.get("task_id")
    now = time.time()
    if code < 300 and vid:
        LIMITES[0] = 0
        j.update(vid=str(vid), mode=mode, poll=now, err=0, voie_ok=voie)
        j.pop("depuis", None)
        j.setdefault("t_envoi", int(now - s["t0"]))
        if voie != "texte":
            s["voie_depart"] = voie                       # les clips suivants commencent par la voie qui marche
        av.sauver(s)                                      # on retient tout de suite : pas de doublon possible
        print(f"Clip {j['i']}/{n} ACCEPTE par Agnes (voie {voie}) a +{int(now - s['t0'])}s.")
        return
    texte = av.clean(json.dumps(r, ensure_ascii=False))
    bas = texte.lower()
    j["pleine"] = j.get("pleine", 0) + 1
    j["n_voie"] = j.get("n_voie", 0) + 1
    j["dernier"] = f"HTTP {code} {texte[:200]}"
    if j["n_voie"] == 1 or j["n_voie"] % 100 == 0:
        print(f"Clip {j['i']} refuse (voie {voie}, essai {j['n_voie']}, rythme 1/{ECART_COURANT[0]:.0f}s) : "
              f"HTTP {code} {texte[:300]}")
    if "queue" in bas or "feedplane" in bas or "capacity" in bas:
        LIMITES[0] = 0                                    # Agnes sature : normal, on re-essaie
    elif code == 429:
        trop_de_requetes("envoi")
    elif code in av.RETRY:
        j["err"] = j.get("err", 0) + 1
        if j["err"] > 8:
            raise Fatal
