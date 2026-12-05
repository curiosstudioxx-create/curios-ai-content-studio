"""TEST CURIOS (isole) : clips video via Hugging Face (LTX), en chaine :
clip 1 = texte -> video ; clip suivant = derniere image du clip precedent -> video.
Ne modifie rien : ni data/, ni work/, ni tes agents. Tout va dans test_hf/ (Artifact)."""
import glob, json, math, os, pathlib, shutil, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def entier(nom, defaut):
    try:
        return max(1, int(os.environ.get(nom) or defaut))
    except ValueError:
        return defaut


TOKEN = os.environ.get("HF_TOKEN", "").strip()
DEFAUT = "Lightricks/ltx-video-distilled,victor/ltx-video-distilled,DeepRat/LTX-Video-ZeroGPU-Optimized"
SPACES = [s.strip() for s in (os.environ.get("HF_SPACES") or DEFAUT).split(",") if s.strip()]
NB = entier("NB_CLIPS", 3)
SEC = float(os.environ.get("CLIP_SECONDS") or 5)
W, H = entier("WIDTH", 480), entier("HEIGHT", 832)   # 9:16, multiples de 32
OUT = pathlib.Path("test_hf")
STYLE = ("Vertical 9:16 chunky blocky 3D toy-like game-world animation, bright saturated colors, "
         "funny cartoon mood, smooth camera. No text, no subtitles, no watermark.")
HEROS = ("Main character Matheo: a friendly blocky character with a yellow head, "
         "a blue hoodie and grey pants, always identical.")
NEG = "worst quality, blurry, jittery, inconsistent motion, deformed, text, subtitles, watermark"
rapport = {"espace": None, "clips": [], "erreurs": [], "quota_atteint": False}


def log(*a):
    print(*a, flush=True)


def resume(txt):
    p = os.environ.get("GITHUB_STEP_SUMMARY")
    if p:
        with open(p, "a", encoding="utf-8") as f:
            f.write(txt + "\n")


def sauver_rapport():
    (OUT / "rapport.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------- scenario ----------
def choisir_scenario():
    choisi = os.environ.get("SCENARIO_FILE", "").strip()
    if choisi:
        if not choisi.startswith("data/") or not pathlib.Path(choisi).is_file():
            sys.exit("Fichier scenario invalide (il doit etre dans data/).")
        return choisi
    for f in sorted(glob.glob("data/sujet_*.json"), reverse=True):
        try:
            if json.loads(pathlib.Path(f).read_text(encoding="utf-8")).get("histoire"):
                return f
        except ValueError:
            pass
    sys.exit("Aucun scenario avec une histoire dans data/.")


def decoupe_simple(histoire, n):
    mots = histoire.split()
    t = math.ceil(len(mots) / n)
    sc = [" ".join(mots[i:i + t]) for i in range(0, len(mots), t)]
    while len(sc) > n:
        sc[-2] += " " + sc.pop()
    return sc


def preparer(f):
    o = json.loads(pathlib.Path(f).read_text(encoding="utf-8"))
    histoire, titre = o["histoire"].strip(), o.get("titre", "Histoire CURIOS")
    est = int(o.get("duree_estimee_sec") or round(len(histoire.split()) * 0.38))
    n = max(8, min(12, math.ceil(est / 8)))
    try:   # on reutilise ton Director (cache a part : test_hf/storyboard.json)
        import agent_director
        sb = agent_director.storyboard(f, histoire, titre, n, OUT / "storyboard.json")
        if sb:
            log("Storyboard du Director utilise :", len(sb["scenes"]), "scenes")
            return titre, sb["bible"], [x["visuel"] for x in sb["scenes"]], [x["narration"] for x in sb["scenes"]]
    except Exception as e:
        log("Director indisponible, decoupage simple :", str(e)[:150])
    narr = decoupe_simple(histoire, n)
    return titre, HEROS, narr, narr


# ---------- ffmpeg ----------
def duree(p):
    return float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
         "default=noprint_wrappers=1:nokey=1", str(p)],
        capture_output=True, text=True, check=True).stdout.strip())


def normaliser(src, dest):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-an", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(dest)], check=True)


def derniere_image(clip, i):
    png = OUT / "frames" / f"clip_{i:02d}_derniere.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(max(0, duree(clip) - 0.1)),
                    "-i", str(clip), "-frames:v", "1", str(png)], check=True)
    if not png.exists() or png.stat().st_size < 500:
        raise RuntimeError("Derniere image introuvable.")
    return str(png)


def apercu(clips):
    (OUT / "tmp").mkdir(exist_ok=True)
    liste = []
    for c in clips:
        t = OUT / "tmp" / pathlib.Path(c).name
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(c), "-vf",
                        "scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280:(ow-iw)/2:(oh-ih)/2,setsar=1",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-an", str(t)],
                       check=True)
        liste.append(t.resolve())
    cf = OUT / "concat.txt"
    cf.write_text("".join(f"file '{p}'\n" for p in liste), encoding="utf-8")
    final = OUT / "apercu.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(cf),
                    "-c", "copy", str(final)], check=True)
    shutil.rmtree(OUT / "tmp", ignore_errors=True)
    return duree(final)


# ---------- Hugging Face ----------
def ouvrir(space):
    from gradio_client import Client
    try:
        return Client(space, token=TOKEN or None, verbose=False)
    except TypeError:
        return Client(space, hf_token=TOKEN or None, verbose=False)


def endpoint(client, nom):
    eps = client.view_api(return_format="dict").get("named_endpoints", {})
    if "/" + nom not in eps:
        raise RuntimeError(f"endpoint /{nom} absent ; disponibles : {list(eps)}")
    return "/" + nom, eps["/" + nom]["parameters"]


def construire(params, prompt, image):
    from gradio_client import handle_file
    kw = {}
    for p in params:
        nom, n = p["parameter_name"], p["parameter_name"].lower()
        if "negative" in n:
            kw[nom] = NEG
        elif "prompt" in n:
            kw[nom] = prompt
        elif "duration" in n:
            kw[nom] = SEC
        elif "height" in n:
            kw[nom] = H
        elif "width" in n:
            kw[nom] = W
        elif n == "mode":
            kw[nom] = "image-to-video" if image else "text-to-video"
        elif "seed" in n and "random" in n:
            kw[nom] = True
        elif "image" in n and image:
            kw[nom] = handle_file(image)
        elif p.get("parameter_has_default"):
            continue
        else:
            raise RuntimeError(f"parametre obligatoire inconnu : {nom} ({p.get('type')})")
    return kw


def trouver_video(o):
    if isinstance(o, str) and o.lower().endswith((".mp4", ".webm", ".mov")):
        return o
    vals = o.values() if isinstance(o, dict) else (o if isinstance(o, (list, tuple)) else [])
    for v in vals:
        r = trouver_video(v)
        if r:
            return r
    return None


def generer(client, nom_endpoint, prompt, image, dest):
    nom, params = endpoint(client, nom_endpoint)
    res = client.predict(api_name=nom, **construire(params, prompt, image))
    src = trouver_video(res)
    if not src:
        raise RuntimeError("Pas de video dans la reponse : " + str(res)[:200])
    normaliser(src, dest)


def est_quota(e):
    s = str(e).lower()
    return any(k in s for k in ("quota", "exceeded", "zerogpu", "gpu limit", "too many requests", "rate limit"))


def main():
    (OUT / "clips").mkdir(parents=True, exist_ok=True)
    (OUT / "frames").mkdir(exist_ok=True)
    if not TOKEN:
        log("ATTENTION : HF_TOKEN absent -> quota anonyme (2 min/jour), plus lent et plus limite.")
    f = choisir_scenario()
    titre, bible, visuels, narrations = preparer(f)
    N = min(NB, len(visuels))
    log(f"Scenario : {f} | {titre} | test de {N} clips sur {len(visuels)} prevus")
    rapport.update(scenario=f, titre=titre, clips_prevus_total=len(visuels), clips_demandes=N)

    client = None
    for sp in SPACES:
        try:
            c = ouvrir(sp)
            _, params = endpoint(c, "text_to_video")
            log("Space utilisable :", sp, "| parametres :", [p["parameter_name"] for p in params])
            client, rapport["espace"] = c, sp
            break
        except Exception as e:
            log("Space inutilisable :", sp, "->", repr(e)[:300])
            rapport["erreurs"].append(f"{sp}: {repr(e)[:300]}")
    if not client:
        sauver_rapport()
        resume("### Echec : aucun Space Hugging Face utilisable. Voir rapport.json.")
        sys.exit(1)

    clips, prec = [], None
    for i in range(1, N + 1):
        mode = "text_to_video" if prec is None else "image_to_video"
        prompt = f"{STYLE} {bible} Scene {i}: {visuels[i - 1]}"
        dest = OUT / "clips" / f"clip_{i:02d}.mp4"
        ok, continuite, t0 = False, prec is not None, time.time()
        for essai in (1, 2):
            try:
                generer(client, mode, prompt, prec, dest)
                ok = True
                break
            except Exception as e:
                log(f"Clip {i} ({mode}) essai {essai} : {repr(e)[:400]}")
                rapport["erreurs"].append(f"clip {i} {mode}: {repr(e)[:400]}")
                if est_quota(e):
                    rapport["quota_atteint"] = True
                    break
                if mode == "image_to_video":
                    mode, continuite = "text_to_video", False   # continuite perdue, on le note
                time.sleep(30)
        if not ok:
            break
        clips.append(dest)
        prec = derniere_image(dest, i)
        rapport["clips"].append({"numero": i, "mode": mode, "continuite_par_image": continuite,
                                 "duree_s": round(duree(dest), 2), "temps_calcul_s": round(time.time() - t0),
                                 "narration": narrations[i - 1], "prompt": prompt})
        log(f"Clip {i} OK ({round(time.time() - t0)} s de calcul)")
        sauver_rapport()

    if clips:
        total = apercu(clips)
        rapport["apercu_duree_s"] = round(total, 1)
    sauver_rapport()
    resume(f"### Test Hugging Face\n- Space : `{rapport['espace']}`\n- Clips reussis : {len(clips)}/{N}\n"
           f"- Quota atteint : {'oui' if rapport['quota_atteint'] else 'non'}\n"
           f"- Apercu : `apercu.mp4` (Artifact `test-hf-ltx`)")
    log(f"Termine : {len(clips)}/{N} clips. Voir l'Artifact test-hf-ltx.")
    if not clips:
        sys.exit(1)


main()
