"""Agent video RAPIDE (version test). Les clips sont faits DANS L'ORDRE :
le clip N n'est demande que quand le clip N-1 est fini ET telecharge, avec ses 4 dernieres images.
Pour le clip en cours, on re-essaie le plus vite possible, mais jamais plus de 17 requetes/minute.
CHAINES=1 (defaut) = continuite complete. CHAINES=4 ou 8 = plusieurs clips en parallele (test).
Utilise agent_video.py (inchange) et un dossier separe : la production n'est pas touchee."""
import json, math, os, pathlib, sys, time, urllib.parse
import agent_video as av

CHAINES = max(1, int(os.environ.get("CHAINES") or "1"))
TEST_CLIPS = int(os.environ.get("TEST_CLIPS") or "0")
av.WORK = pathlib.Path(os.environ.get("WORK_DIR") or "work-test")
av.OUT = pathlib.Path(os.environ.get("OUT_DIR") or "output-test")
ECART = 3.4          # secondes entre 2 requetes = 17/min (limite gratuite Agnes : 20/min)
PAUSE_SUIVI = 15     # secondes entre 2 verifications d'un meme clip
DERNIER = [0.0]      # heure de la derniere requete
FROID = [0.0]        # pas de requete avant cette heure (apres un "trop de requetes")
LIMITES = [0]        # nombre de "trop de requetes" d'affilee


class Fatal(Exception):
    pass


def http(url, payload=None):
    """TOUTES les requetes Agnes passent ici : jamais plus de 17/min, pause longue si Agnes dit stop."""
    attente = max(DERNIER[0] + ECART, FROID[0]) - time.time()
    if attente > 0:
        time.sleep(attente)
    DERNIER[0] = time.time()
    return av.http(url, payload)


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


def envoyer(s, j, n, titre, scene):
    jobs = s["jobs"]
    prec, p = None, precedent(jobs, j)
    if p:
        if not p["ok"]:
            return                                    # on attend que le clip d'avant soit fini
        if j["mode"] != "text":
            prec = av.images_finales(chemin(p))       # ses 4 dernieres images reelles
    mode = "reference" if prec else "text"
    payload = {"model": av.MODEL, "prompt": av.prompt(j["i"], n, titre, scene, mode), "mode": mode,
               "seconds": str(av.CLIP_S), "size": "720P", "aspect_ratio": "9:16", "n": 1}
    if prec:
        payload["images"] = prec
    code, r = http(av.API + "/v1/videos", payload)
    vid = r.get("video_id") or r.get("id") or r.get("task_id")
    now = time.time()
    if code < 300 and vid:
        LIMITES[0] = 0
        j.update(vid=str(vid), mode=mode, poll=now, err=0)
        j.setdefault("t_envoi", int(now - s["t0"]))
        av.sauver(s)                                  # on retient tout de suite : pas de doublon possible
        print(f"Clip {j['i']}/{n} ({mode}) ACCEPTE par Agnes a +{int(now - s['t0'])}s.")
        return
    texte = av.clean(json.dumps(r, ensure_ascii=False)).lower()
    j["pleine"] = j.get("pleine", 0) + 1
    if "queue_full" in texte or "queue is full" in texte:
        LIMITES[0] = 0                                # file pleine = normal, on re-essaie vite
    elif code == 429:
        trop_de_requetes("envoi")
    elif code in av.RETRY:
        j["err"] = j.get("err", 0) + 1
        if j["err"] > 8:
            raise Fatal(f"Erreur Agnes repetee (HTTP {code}) sur le clip {j['i']}")
        j["next"] = now + min(300, 30 * j["err"])
    elif code in (400, 422) and mode == "reference":
        print(f"Clip {j['i']} : images refusees (HTTP {code}) : {texte[:150]} -> je passe en texte seul.")
        j["mode"] = "text"
    elif code in (401, 403):
        raise Fatal(f"Agnes refuse la cle (HTTP {code}) : j'arrete tout. {texte[:200]}")
    else:
        raise Fatal(f"Agnes refuse le clip {j['i']} (HTTP {code}) : {texte[:300]}")


def suivre(s, j, pause):
    now = time.time()
    if now - j.get("poll", 0) < pause:
        return
    j["poll"] = now
    code, r = http(av.API + "/agnesapi?" + urllib.parse.urlencode({"video_id": j["vid"], "model_name": av.MODEL}))
    if code == 429:
        trop_de_requetes("suivi")
        return
    if code in av.RETRY:
        return
    LIMITES[0] = 0                                    # reponse normale : on remet le compteur a zero
    st = str(r.get("status", "")).lower()
    if st == "completed":
        u = r.get("url") or r.get("video_url")
        try:
            if not u:
                raise RuntimeError("pas d'url")
            av.telecharger(u, chemin(j))
        except Exception as e:
            print(f"Clip {j['i']} : telechargement rate ({str(e)[:80]}), je reessaie.")
            return
        j.update(ok=True, vid="", t_fini=int(now - s["t0"]))
        av.sauver(s)
        print(f"Clip {j['i']} PRET a +{j['t_fini']}s.")
    elif st == "failed" or code == 404:
        j["essais"] = j.get("essais", 0) + 1
        j.update(vid="", next=now + 30)
        print(f"Clip {j['i']} echoue cote Agnes (essai {j['essais']}/3).")
        if j["essais"] >= 3:
            j["mort"] = True
        av.sauver(s)


def moteur(s, n, titre, scenes):
    jobs = s["jobs"]
    dernier_log = 0
    while time.time() < av.DEADLINE:
        for j in jobs:
            if not j["ok"] and chemin(j).exists():
                j["ok"] = True
            p = precedent(jobs, j)
            if p and p.get("mort") and not j["ok"]:
                j["mort"] = True                      # sans le clip d'avant, impossible de continuer
        if all(j["ok"] for j in jobs):
            return "ok"
        if all(j["ok"] or j.get("mort") for j in jobs):
            return "bloque"
        pause = max(PAUSE_SUIVI, 8 * sum(bool(j["vid"]) for j in jobs))
        for j in jobs:
            if j["ok"] or j.get("mort"):
                continue
            if j["vid"]:
                suivre(s, j, pause)
            elif time.time() >= j.get("next", 0):
                envoyer(s, j, n, titre, scenes[j["i"] - 1])
        av.sauver(s)
        if time.time() - dernier_log > 300:
            dernier_log = time.time()
            print(f"[+{int(dernier_log - s['t0'])}s] prets {sum(j['ok'] for j in jobs)}/{n}, "
                  f"en cours chez Agnes {sum(bool(j['vid']) for j in jobs)}, "
                  f"refus 'file pleine' {sum(j.get('pleine', 0) for j in jobs)}")
        time.sleep(1)
    return "temps"


def rapport(s, n, verdict):
    lignes = [f"RAPPORT : {verdict} | {CHAINES} chaine(s) | {n} clips (temps en s depuis le lancement)",
              "clip chaine accepte  fini refus"]
    for j in s["jobs"]:
        lignes.append(f"{j['i']:>4} {j['c']:>6} {j.get('t_envoi', '-'):>7} {j.get('t_fini', '-'):>5} {j.get('pleine', 0):>5}")
    print("\n".join(lignes))
    av.OUT.mkdir(exist_ok=True)
    (av.OUT / "rapport-file.txt").write_text("\n".join(lignes), encoding="utf-8")


def main():
    if not av.KEY:
        sys.exit("Secret AGNES_API_KEY absent.")
    (av.WORK / "clips").mkdir(parents=True, exist_ok=True)
    s = av.charger()
    manuel = os.environ.get("SCENARIO_FILE", "").strip()
    if s["fini"] or not s["scenario"] or manuel:
        f = manuel or av.choisir_scenario(s)
        if not f:
            print("Aucun nouveau sujet disponible.")
            return
        if not f.startswith("data/") or not pathlib.Path(f).is_file():
            sys.exit("Fichier scenario invalide.")
        s.update(scenario=f, fini=False, jobs=[], sig=None)
        s["used"].append(f)
        av.sauver(s)
    s["t0"] = time.time()
    sc = json.loads(pathlib.Path(s["scenario"]).read_text(encoding="utf-8"))
    histoire, titre = sc["histoire"].strip(), sc.get("titre", "Histoire CURIOS")
    est = int(sc.get("duree_estimee_sec") or round(len(histoire.split()) * 0.38))
    n = max(av.MIN_CLIPS, min(av.MAX_CLIPS, math.ceil(est / av.CLIP_S)))
    scenes = av.decouper(histoire, n)
    titre_clip = titre
    try:
        import agent_director
        sb = agent_director.storyboard(s["scenario"], histoire, titre, n, av.WORK / "storyboard.json")
        if sb:
            scenes = [x["visuel"] for x in sb["scenes"]]
            titre_clip = f"{titre}. Character and style: {sb['bible']}"
    except Exception as e:
        print("Director indisponible, decoupage simple :", str(e)[:150])
    n = len(scenes)
    if TEST_CLIPS:
        scenes, n = scenes[:TEST_CLIPS], min(n, TEST_CLIPS)
    sig = [CHAINES, n, s["scenario"]]
    if s.get("sig") != sig or len(s.get("jobs", [])) != n:
        # reglage change : on repart de zero (sinon d'anciens clips fausseraient le test)
        for p in (av.WORK / "clips").glob("*.mp4"):
            p.unlink()
        k = min(CHAINES, n)
        s["jobs"] = [{"i": i, "c": (i - 1) * k // n, "vid": "", "ok": False, "mode": "", "next": 0}
                     for i in range(1, n + 1)]
        s["sig"] = sig
    av.sauver(s)
    print(f"Scenario : {s['scenario']} | {titre} | {n} clips | {CHAINES} chaine(s)" + (" | TEST" if TEST_CLIPS else ""))
    try:
        res = moteur(s, n, titre_clip, scenes)
    except Fatal as e:
        av.sauver(s)
        rapport(s, n, "ARRET")
        print(f"::error::{e}")
        sys.exit(1)
    av.sauver(s)
    if res == "temps":
        rapport(s, n, f"NON TERMINEE ({sum(j['ok'] for j in s['jobs'])}/{n})")
        print("::warning::Video NON terminee, reprise au prochain lancement.")
        return
    if res == "bloque":
        rapport(s, n, "ECHEC (clip abandonne apres 3 essais)")
        print("::error::Un clip a echoue 3 fois. Relance pour reessayer.")
        sys.exit(1)
    rapport(s, n, "TERMINEE")
    if TEST_CLIPS:
        return
    d = av.assembler([chemin(j) for j in s["jobs"]])
    s["fini"] = True
    av.sauver(s)
    print(f"VIDEO FINALE : {d:.1f}s -> {av.OUT}/curios.mp4")


if __name__ == "__main__":
    main()
