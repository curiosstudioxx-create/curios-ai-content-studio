"""Agent Montage CURIOS v2 : voix (Piper, gratuit) + sous-titres + effets, synchronises sur les ACTIONS de la video.
Entrees : output/curios.mp4 (muette), work/state.json, work/storyboard.json (optionnel), work/clips/*.mp4.
Sorties : output/curios-final.mp4 (comme avant), voix.wav, sous-titres.srt, etiquettes.srt, rapport-montage.json.
Etapes : 1) la narration est decoupee en phrases ; 2) les actions visibles sont reperees (Gemini regarde des images
datees de la video, jamais d'invention : sinon repartition proportionnelle) ; 3) chaque phrase est placee sur son action ;
4) controle qualite automatique, jusqu'a 2 cycles de correction, on garde le meilleur montage."""
import array, base64, difflib, hashlib, json, math, os, pathlib, random, re, subprocess, sys, time
import urllib.error, urllib.request, wave

try:
    import curios_voice_narrator as NARR      # voix Edge TTS (agents/curios_voice_narrator.py) ; absente = Piper seul
except Exception:
    NARR = None
import shutil

OUT = pathlib.Path("output")
VOIX = pathlib.Path("voix")
_V = (os.environ.get("VOIX_NOM") or "tom").strip().lower()          # voix d'homme par defaut ; "siwis" = ancienne voix de femme
NOM = f"fr_FR-{_V}-medium"
BASE = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/{_V}/medium/"
RATE = 22050
MOTEUR = (os.environ.get("CURIOS_TTS") or "edge").strip().lower()    # "edge" (defaut) ou "piper"
STATS_VOIX = {"edge": 0, "piper": 0, "voix": set(), "secours": []}
CTX = [0, 1]                                                          # (numero de la phrase, nombre de phrases)
_MODELE_PIPER = []
EARSHOT = (os.environ.get("EARSHOT") or "oui").strip().lower() != "non"
SFX_DIR = pathlib.Path("work/sfx_earshot")
MEMES = pathlib.Path("assets/sound_effects/memes")      # sons du depot : "whoosh" = huss-huss-huss, "tchiki" = tchikibrr (une fois, sur la chute)
MEMES_ROLES = {"whoosh": "huss", "tchiki": "tchiki"}     # mot cherche dans le nom du fichier
SFX_REQUETES = {"ding": "a bright short notification chime", "whoosh": "a quick whoosh of air",
                "boum": "a deep soft thud impact", "pop": "a short bubble pop"}
G_VOIX, G_LIBRE = 0.22, 0.55                  # bruitages : ~ -13 dB sous la voix quand elle parle, ~ -5 dB sinon
MIN_FINAL = 61.0
GRAVE = float(os.environ.get("VOIX_GRAVE") or (1.0 if _V == "tom" else 0.92))   # 1.0 = voix inchangee
ZOOM = 0.06           # zoom lent, un clip sur deux dans chaque sens (continu aux raccords) ; 0 = pas de zoom
PAUSES = {".": 0.40, "!": 0.32, "?": 0.45, "…": 0.55, ":": 0.22, ";": 0.20, ",": 0.12}
CLE = os.environ.get("GEMINI_API_KEY", "").strip()
MODELES = [m for m in (os.environ.get("GEMINI_MODEL", ""), "gemini-2.5-flash", "gemini-2.0-flash") if m]
REGLAGE0 = {"lead": 0.2, "gapmax": 3.0, "tempo_max": 1.10, "pause": 1.0, "lenteur": 1.0, "dec": {}}
POIDS = {"debordement": 5, "duree": 5, "intelligibilite": 5, "trop_tard": 3, "trop_tot": 2, "niveau": 2,
         "pause_longue": 1, "pause_courte": 1, "tempo": 1}


def lancer(*cmd, **kw):
    return subprocess.run(list(map(str, cmd)), capture_output=True, text=True, **kw)


def duree(fichier):
    return float(lancer("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                        "default=noprint_wrappers=1:nokey=1", fichier, check=True).stdout.strip())


# ---------- voix ----------
def telecharger_voix():
    VOIX.mkdir(exist_ok=True)
    for ext in (".onnx", ".onnx.json"):
        f = VOIX / (NOM + ext)
        if not f.exists():
            req = urllib.request.Request(BASE + NOM + ext + "?download=true", headers={"User-Agent": "CURIOS-voix"})
            with urllib.request.urlopen(req, timeout=300) as r:
                f.write_bytes(r.read())
    return VOIX / (NOM + ".onnx")


_PIPER = []   # (module, numero d'options) qui marche : evite de retester a chaque phrase


def synth(texte, wav, modele, opts=None):
    """Piper en ligne de commande. `opts` = (longueur, bruit) ; selon la version de Piper les options s'ecrivent
    avec - ou _ ; si aucune n'est acceptee, on parle sans options."""
    ls, ns = opts or (1.0, 0.75)
    jeux = [["--length-scale", ls, "--noise-scale", ns, "--noise-w-scale", 0.9],
            ["--length_scale", ls, "--noise_scale", ns, "--noise_w", 0.9], []]
    essais = [_PIPER[0]] if _PIPER else [(m, i) for i in range(3) for m in ("piper_tts", "piper")]
    erreur = ""
    for module, i in essais:
        p = lancer(sys.executable, "-m", module, "-m", modele, "-f", wav, *jeux[i], "--", texte)
        if p.returncode == 0 and pathlib.Path(wav).exists():
            _PIPER[:] = [(module, i)]
            return
        erreur = (p.stderr or p.stdout)[-300:]
    raise RuntimeError("Piper a echoue : " + erreur)


def modele_piper():
    if not _MODELE_PIPER:
        _MODELE_PIPER.append(telecharger_voix())
    return _MODELE_PIPER[0]


def synth_edge(texte, wav, modele, opts=None):
    """Edge TTS (voix d'homme naturelle) ; si ca echoue pour CETTE phrase, Piper la dit (la production ne s'arrete jamais)."""
    ls = (opts or (1.0, 0.75))[0]
    extra = round((1 / ls - 1) * 100)                       # reglage de vitesse du monteur -> % Edge
    try:
        v = NARR.phrase_vers_wav(texte, pathlib.Path(wav), CTX[0], CTX[1], extra)
        STATS_VOIX["edge"] += 1
        STATS_VOIX["voix"].add(v)
    except Exception as e:
        print(f"Voix : Edge TTS echoue pour la phrase {CTX[0] + 1} ({str(e)[:120]}) -> Piper pour cette phrase.")
        STATS_VOIX["secours"].append(CTX[0])
        synth(texte, wav, modele or modele_piper(), opts)
        STATS_VOIX["piper"] += 1


def choisir_moteur(synthese):
    if synthese is not synth:
        return synthese
    if MOTEUR != "edge" or NARR is None:
        print("Voix : Piper (CURIOS_TTS=piper ou module de voix absent).")
        return synthese
    if NARR.disponible():
        print("Voix : Edge TTS (" + ", ".join(NARR.voix_configurees()) + "), Piper en secours.")
        return synth_edge
    print("Voix : Edge TTS indisponible depuis ce serveur -> Piper.")
    return synthese


def lire_wav(chemin):
    with wave.open(str(chemin), "rb") as r:
        p = r.getparams()
        brut = r.readframes(r.getnframes())
    if p.nchannels != 1 or p.sampwidth != 2 or p.framerate != RATE:     # on uniformise
        tmp = str(chemin) + ".n.wav"
        lancer("ffmpeg", "-y", "-loglevel", "error", "-i", chemin, "-ar", RATE, "-ac", 1, "-c:a", "pcm_s16le", tmp,
               check=True)
        pathlib.Path(tmp).replace(chemin)
        return lire_wav(chemin)
    a = array.array("h")
    a.frombytes(brut)
    return a


def ecrire_wav(chemin, samples):
    with wave.open(str(chemin), "wb") as o:
        o.setnchannels(1)
        o.setsampwidth(2)
        o.setframerate(RATE)
        o.writeframes(samples.tobytes())


def grave(wav):
    """Baisse la hauteur de la voix sans changer sa vitesse."""
    if GRAVE >= 1.0:
        return
    with wave.open(str(wav), "rb") as r:
        taux = r.getframerate()
    tmp = str(wav) + ".g.wav"
    lancer("ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-filter:a",
           f"asetrate={int(taux * GRAVE)},aresample={taux},atempo={1 / GRAVE:.4f}", "-ar", taux, "-ac", 1,
           "-c:a", "pcm_s16le", tmp, check=True)
    pathlib.Path(tmp).replace(wav)


def unites(texte):
    """Phrases (coupees aussi apres : ; …) avec leur ponctuation de fin et un indice d'insistance (chiffre, citation)."""
    out = []
    for p in re.split(r"(?<=[.!?…:;])\s+", texte.strip()):
        if not p:
            continue
        fin = p[-1] if p[-1] in PAUSES else "."
        out.append({"texte": p, "fin": fin, "accent": bool(re.search(r"\d|«", p))})
    return out


def parole(texte):
    """Texte lu par la voix : sans guillemets, « 0 / 300 » devient « 0 sur 300 »."""
    t = re.sub(r"«\s*|\s*»", "", texte).replace(" / ", " sur ")
    return " ".join(t.split())


def reglages_voix(u, lenteur):
    ls = 0.93 if u["fin"] == "!" else 1.05 if u["fin"] == "?" else 1.07 if u["accent"] else 1.0
    return round(ls * lenteur, 2), 0.9 if u["fin"] == "!" else 0.75


VOIX_MESURE = {}


def wav_audible(w):
    """Une phrase de voix doit avoir une vraie crete et plusieurs fenetres de 50 ms audibles (sinon : muette)."""
    try:
        a = lire_wav(w)
        fen = RATE // 20
        return len(a) > 0 and max(abs(x) for x in a) >= 1000 and \
            sum(1 for i in range(0, len(a) - fen, fen) if (sum(x * x for x in a[i:i + fen]) / fen) ** 0.5 > 200) >= 3
    except Exception:
        return False


def mesurer_voix(canvas, res):
    """Mesure la VOIX SEULE (avant bruitages) : niveau moyen, crete et part de la ligne de temps vraiment parlee."""
    fen = RATE // 20
    n_f = max(1, len(canvas) // fen)
    vives = sum(1 for i in range(n_f) if (sum(x * x for x in canvas[i * fen:(i + 1) * fen]) / fen) ** 0.5 > 300)
    attendu = sum(r["duree"] for r in res) / max(1.0, len(canvas) / RATE)
    crete = max((abs(x) for x in canvas), default=0)
    rms = (sum(x * x for x in canvas) / max(1, len(canvas))) ** 0.5
    db = lambda v: round(20 * math.log10(max(v, 1) / 32768), 1)
    return {"niveau_moyen_db": db(rms), "crete_db": db(crete), "couverture": round(vives / n_f, 3), "couverture_attendue": round(attendu, 3)}


def fabriquer_voix(liste, modele, synthese, tmp, lenteur):
    """Un fichier wav par phrase (reutilise s'il existe deja avec les memes reglages). Renvoie {k: chemin}."""
    out = {}
    for k, u in enumerate(liste):
        opts = reglages_voix(u, lenteur)
        cle = hashlib.md5(f"{parole(u['texte'])}|{opts}|{GRAVE}|{getattr(synthese, '__name__', '')}|{k}/{len(liste)}".encode()).hexdigest()[:12]
        w = tmp / f"u_{cle}.wav"
        if not w.exists():
            CTX[:] = [k, len(liste)]
            synthese(parole(u["texte"]), w, modele, opts)
            if synthese is synth:
                grave(w)
            lire_wav(w)
        if not wav_audible(w):                              # phrase muette : on la refait avec Piper, sinon on s'arrete (jamais de video muette)
            print(f"Voix : la phrase {k + 1} est muette ou inaudible -> Piper.")
            w.unlink(missing_ok=True)
            if synthese is not synth:
                synth(parole(u["texte"]), w, modele or modele_piper(), opts)
                grave(w)
            if not wav_audible(w):
                raise RuntimeError(f"phrase {k + 1} : voix muette ou inaudible (Edge et Piper)")
            STATS_VOIX["secours"].append(k)
        out[k] = w
    return out


def accelerer(src, dst, tempo):
    lancer("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-filter:a", f"atempo={tempo:.4f}", "-ar", RATE, "-ac", 1,
           "-c:a", "pcm_s16le", dst, check=True)


# ---------- analyse de la video ----------
def bornes_clips(etat, dv, n_scenes):
    """(debut, fin) de chaque clip dans curios.mp4 (en tenant compte des 0,2 s coupes par l'assemblage).
    Si on ne peut pas les connaitre : parts egales."""
    try:
        fichiers = [pathlib.Path("work/clips") / f"clip_{j['i']:02d}.mp4" for j in etat["jobs"]]
        d = [duree(f) for f in fichiers]
        if len(d) == n_scenes and n_scenes > 1:
            coupe = max(0.0, (sum(d) - dv) / (n_scenes - 1))
            b, t = [], 0.0
            for i, x in enumerate(d):
                x = x - (coupe if i else 0.0)
                b.append((t, t + x))
                t += x
            if abs(t - dv) < 0.5:
                return b
    except Exception:
        pass
    return [(i * dv / n_scenes, (i + 1) * dv / n_scenes) for i in range(n_scenes)]


def coupes_detectees(video):
    """Instants des changements de plan (mesures, pas devines)."""
    p = lancer("ffmpeg", "-i", video, "-vf", "scale=160:-2,select='gt(scene,0.35)',showinfo", "-f", "null", "-")
    return [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]


def extraire_images(video, tmp, pas=1.5):
    d = tmp / "img"
    d.mkdir(exist_ok=True)
    lancer("ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", f"fps=1/{pas},scale=256:-2", "-q:v", "6",
           d / "f%03d.jpg", check=True)
    return [((k) * pas, f.read_bytes()) for k, f in enumerate(sorted(d.glob("f*.jpg")))]


def gemini(parts, json_mode=True):
    """Appel Gemini (gratuit). Renvoie le texte, ou None si indisponible (le montage continue sans)."""
    if not CLE:
        return None
    for m in MODELES:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        cfg = {"temperature": 0.1}
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        req = urllib.request.Request(url, data=json.dumps({"contents": [{"parts": parts}], "generationConfig": cfg}).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": CLE})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
        except urllib.error.HTTPError as e:
            print(f"Montage : Gemini {m} -> HTTP {e.code}")
        except Exception as e:
            print(f"Montage : Gemini {m} -> {str(e)[:100]}")
        time.sleep(3)
    return None


def ancres_ia(liste, images, dv, appel):
    """Pour chaque phrase, l'instant ou son action devient visible, lu sur des images DATEES. {k: seconde}."""
    parts = [{"text": "Voici des images d'une video verticale, chacune precedee de son instant en secondes. "
                      "Puis la narration, phrase par phrase. Pour chaque phrase, donne l'instant t (parmi ceux des images) "
                      "ou l'action qu'elle decrit devient VISIBLE pour la premiere fois. Regles : n'invente rien ; si "
                      "l'action n'est visible sur aucune image, ou si la phrase ne decrit pas une action, mets null ; "
                      "les phrases suivent l'ordre de l'histoire donc t ne decroit jamais."}]
    for t, b in images:
        parts += [{"text": f"[t={t:.1f}s]"}, {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(b).decode()}}]
    parts.append({"text": "Phrases :\n" + "\n".join(f"{k}. {parole(u['texte'])}" for k, u in enumerate(liste)) +
                  '\nReponds en JSON : {"ancrages": [{"i": 0, "t": 3.0}, {"i": 1, "t": null}]}'})
    rep = appel(parts, True)
    if not rep:
        return {}
    try:
        items = json.loads(rep, strict=False)["ancrages"]
    except (ValueError, KeyError, TypeError):
        return {}
    temps = [t for t, _ in images]
    out, dernier = {}, 0.0
    for it in items:
        try:
            k, t = int(it["i"]), it["t"]
            if t is None or not 0 <= k < len(liste):
                continue
            t = min(temps, key=lambda x: abs(x - float(t)))        # on ne garde que des instants reellement observes
        except (KeyError, TypeError, ValueError):
            continue
        if t >= dernier and k not in out:
            out[k], dernier = t, t
    return out


def transcrire(wav, appel):
    """Gemini ecoute la voix et ecrit ce qu'il entend (controle d'intelligibilite). None si indisponible."""
    mini = OUT / "voix_controle.wav"
    lancer("ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", 16000, "-ac", 1, mini, check=True)
    rep = appel([{"text": "Transcris exactement ce que dit cette voix francaise, sans corriger ni resumer. "
                          'JSON : {"texte": "..."}'},
                 {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(mini.read_bytes()).decode()}}], True)
    try:
        return json.loads(rep, strict=False)["texte"] if rep else None
    except (ValueError, KeyError, TypeError):
        return None


def mots(t):
    return re.findall(r"[\wàâçéèêëîïôûùüÿœ]+", t.lower())


# ---------- effets sonores (synthetises ici, aucun fichier a telecharger) ----------
def sfx_earshot(nom):
    """Son Earshot du cache (work/sfx_earshot/<nom>.wav), normalise ; None s'il n'existe pas ou s'il est inutilisable."""
    f = SFX_DIR / f"{nom}.wav"
    try:
        if not f.exists():
            return None
        a = lire_wav(f)
        n = min(len(a), int(RATE * 0.9))
        if n < RATE * 0.05:
            return None
        a = a[:n]
        pic = max(abs(x) for x in a) or 1
        g = 11000 / pic
        return [int(x * g * min(1.0, (n - i) / (RATE * 0.03))) for i, x in enumerate(a)]    # fondu final de 30 ms
    except Exception:
        return None


def fichier_meme(nom):
    """Fichier du depot pour ce role (huss -> whoosh, tchiki -> tchiki), converti en WAV mono dans le cache ; None s'il manque."""
    try:
        mot = MEMES_ROLES.get(nom)
        src = next((f for f in sorted(MEMES.glob("*")) if mot and mot in f.name.lower() and f.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a")), None)
        if not src:
            return None
        wav = SFX_DIR / f"meme_{nom}.wav"
        if not wav.exists():
            SFX_DIR.mkdir(parents=True, exist_ok=True)
            lancer("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-ar", RATE, "-ac", 1, "-c:a", "pcm_s16le", wav)
        a = lire_wav(wav)
        n = min(len(a), int(RATE * 0.9))
        pic = max((abs(x) for x in a[:n]), default=0)
        if n < RATE * 0.05 or not pic:
            return None
        g = 9000 / pic                                   # un peu sous la voix
        return [int(x * g * min(1.0, (n - i) / (RATE * 0.03))) for i, x in enumerate(a[:n])]
    except Exception:
        return None


def sfx(nom):
    e = fichier_meme(nom) if nom in MEMES_ROLES else None
    if e:
        return e
    if nom == "tchiki":
        nom = "pop"                                      # fichier absent : un son discret a la place
    e = sfx_earshot(nom)
    if e:
        return e
    if nom == "ding":
        n = int(RATE * 0.5)
        return [int(5500 * math.exp(-6 * i / RATE) * (math.sin(2 * math.pi * 1320 * i / RATE) +
                                                      0.5 * math.sin(2 * math.pi * 1980 * i / RATE))) for i in range(n)]
    if nom == "boum":                                    # impact grave
        n = int(RATE * 0.3)
        return [int(12000 * math.exp(-14 * i / RATE) * math.sin(2 * math.pi * (95 - 40 * i / n) * i / RATE)) for i in range(n)]
    if nom == "pop":                                     # petite bulle courte
        n = int(RATE * 0.12)
        return [int(9000 * math.exp(-30 * i / RATE) * math.sin(2 * math.pi * (500 + 1500 * i / n) * i / RATE)) for i in range(n)]
    n, lp, out = int(RATE * 0.35), 0.0, []              # whoosh : bruit filtre qui monte
    rnd = random.Random(7)
    for i in range(n):
        lp += (0.05 + 0.5 * i / n) * (rnd.uniform(-1, 1) - lp)
        out.append(int(lp * math.sin(math.pi * i / n) ** 2 * 11000))
    return out


def mixer_effets(canvas, evenements):
    """Ajoute les bruitages. Ducking : sous la voix (RMS > ~ -27 dB) un bruitage est joue ~ 13 dB plus bas."""
    base = array.array("h", canvas)                      # voix seule, avant les effets
    for t, nom in evenements:
        d = int(t * RATE)
        son = sfx(nom)
        fen = base[max(0, d):max(0, d) + len(son)]
        rms = (sum(x * x for x in fen) / len(fen)) ** 0.5 if fen else 0.0
        g = G_VOIX if rms > 1500 else G_LIBRE
        for i, x in enumerate(son):
            if 0 <= d + i < len(canvas):
                canvas[d + i] = max(-32768, min(32767, canvas[d + i] + int(x * g)))


# ---------- planification ----------
def planifier(liste, durees, ancres, defauts, dv, P):
    """Place chaque phrase : au plus tot apres la precedente (+ pause), au plus tard a son action ; jamais plus de
    `gapmax` s de silence. Si ca depasse la video, on reduit les pauses puis on accelere un peu (tempo_max)."""
    pause = P["pause"]
    for _ in range(3):
        tempo, res = 1.0, []
        for passe in range(2):
            res, fin_prec = [], 0.2
            for k, u in enumerate(liste):
                a = ancres.get(k, defauts[k])
                plus_tot = fin_prec
                voulu = a - P["lead"] + P["dec"].get(k, 0.0)
                s = max(plus_tot, voulu)
                s = min(s, plus_tot + P["gapmax"]) if k else max(0.15, min(s, 3.0))
                d = durees[k] / tempo
                res.append({"k": k, "debut": s, "duree": d, "tempo": tempo, "ancre": a,
                            "source": "ia" if k in ancres else "proportionnel"})
                fin_prec = s + d + PAUSES.get(u["fin"], 0.3) * pause + (0.3 * pause if k == len(liste) - 2 else 0.0)   # souffle avant la chute
            exces = res[-1]["debut"] + res[-1]["duree"] - (dv + 2.0)
            if exces <= 0 or passe:
                break
            total = sum(durees.values())
            tempo = min(P["tempo_max"], total / max(total - exces, total * 0.5))
        if res[-1]["debut"] + res[-1]["duree"] <= dv + 2.0 or pause < 0.3:
            return res
        pause *= 0.6
    return res


def ecrire_srt(res, liste, chemin):
    lignes, n = [], 1
    for r in res:
        m = morceaux(re.sub(r"«\s*|\s*»", "", liste[r["k"]]["texte"]))
        total = sum(len(x) for x in m) or 1
        t = r["debut"]
        for x in m:
            fin = t + r["duree"] * len(x) / total
            lignes += [str(n), f"{temps_srt(t)} --> {temps_srt(fin)}", x, ""]
            n += 1
            t = fin
    pathlib.Path(chemin).write_text("\n".join(lignes), encoding="utf-8")


def morceaux(phrase):
    """Un mot a la fois ; les tout petits mots s'attachent au suivant."""
    out, tampon = [], ""
    for m in phrase.split():
        tampon = (tampon + " " + m).strip()
        if len(re.sub(r"\W", "", tampon)) > 2:
            out.append(tampon)
            tampon = ""
    if tampon:
        if out:
            out[-1] += " " + tampon
        else:
            out.append(tampon)
    return out


def temps_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def zoom_expr(b):
    def z(i, u):
        return f"1+{ZOOM}*{u}" if i % 2 == 0 else f"1+{ZOOM}*(1-{u})"
    e = f"1+{ZOOM}" if (len(b) - 1) % 2 == 0 else "1"
    for i in reversed(range(len(b))):
        s, f = b[i]
        e = f"if(lt(t,{f:.3f}),{z(i, f'(t-{s:.3f})/{max(f - s, 0.1):.3f}')},{e})"
    return e


# ---------- rendu ----------
def rendre(video, srt, etiq, voix, extra, final_dur, bornes, sortie, zoom=True, deja_norm=False):
    style = "FontName=DejaVu Sans,FontSize=20,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=3,Alignment=2,MarginV=70"
    style_et = "FontName=DejaVu Sans,FontSize=20,Bold=1,PrimaryColour=&H0000E6FF,OutlineColour=&H00000000,Outline=3,Alignment=6,MarginV=90"
    zf = f"scale=w='2*trunc(720*({zoom_expr(bornes)})/2)':h=-2:eval=frame,crop=720:1280,setsar=1," if zoom and ZOOM > 0 else ""
    fc = f"[0:v]{zf}tpad=stop_mode=clone:stop_duration={extra:.2f},subtitles={srt}:force_style='{style}'"
    if etiq:
        fc += f",subtitles={etiq}:force_style='{style_et}'"
    fc += "[v];[1:a]" + ("" if deja_norm else "loudnorm=I=-15:TP=-2:LRA=11,") + "alimiter=limit=0.79:level=disabled,apad[a]"
    p = lancer("ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", voix, "-filter_complex", fc, "-map", "[v]",
               "-map", "[a]", "-t", f"{final_dur:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", sortie)
    if p.returncode and zoom and ZOOM > 0:
        print("Montage : zoom impossible, rendu sans zoom.", p.stderr[-150:])
        return rendre(video, srt, etiq, voix, extra, final_dur, bornes, sortie, zoom=False, deja_norm=deja_norm)
    if p.returncode:
        raise RuntimeError("ffmpeg : " + p.stderr[-300:])


def normaliser_voix(src):
    """Loudnorm en 2 passes (mesure puis correction lineaire) : voix a ~ -15 LUFS, crete <= -1,5 dBTP.
    En cas de probleme, on garde le fichier d'origine (le rendu applique alors un loudnorm simple)."""
    try:
        p = lancer("ffmpeg", "-nostats", "-i", src, "-af", "loudnorm=I=-15:TP=-2:LRA=11:print_format=json", "-f", "null", "-")
        m = json.loads(p.stderr[p.stderr.rindex("{"):p.stderr.rindex("}") + 1])
        if float(m["input_i"]) < -60:
            return src, False
        dst = pathlib.Path(str(src).replace(".wav", "_norm.wav"))
        lancer("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-af",
               f"loudnorm=I=-15:TP=-2:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
               f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
               "-ar", RATE, "-ac", 1, "-c:a", "pcm_s16le", dst, check=True)
        return dst, True
    except Exception as e:
        print("Montage : normalisation 2 passes impossible, loudnorm simple :", str(e)[:100])
        return src, False


def construire(res, liste, wavs, final_dur, effets, tmp):
    """Piste voix + effets (voix.wav). Les phrases acceleratees sont recalculees (une seule fois chacune)."""
    canvas = array.array("h", [0]) * int(RATE * final_dur)
    for r in res:
        w = wavs[r["k"]]
        if r["tempo"] > 1.001:
            acc = tmp / f"{w.stem}_x{int(r['tempo'] * 100)}.wav"
            if not acc.exists():
                accelerer(w, acc, r["tempo"])
            w = acc
        data, d = lire_wav(w), int(r["debut"] * RATE)
        n = max(0, min(len(data), len(canvas) - d))
        canvas[d:d + n] = data[:n]
    VOIX_MESURE.clear()
    VOIX_MESURE.update(mesurer_voix(canvas, res))
    print("Voix seule (avant bruitages) :", VOIX_MESURE)
    if VOIX_MESURE["couverture"] < 0.2 or VOIX_MESURE["crete_db"] < -30:
        raise RuntimeError(f"voix seule inaudible : {VOIX_MESURE} (les bruitages ne comptent pas)")
    mixer_effets(canvas, effets)
    ecrire_wav(OUT / "voix.wav", canvas)


# ---------- controle qualite ----------
def niveaux(fichier):
    p = lancer("ffmpeg", "-i", fichier, "-vn", "-af", "volumedetect", "-f", "null", "-")
    m = re.search(r"mean_volume: (-?[\d.]+)", p.stderr)
    x = re.search(r"max_volume: (-?[\d.]+)", p.stderr)
    return (float(m.group(1)) if m else None), (float(x.group(1)) if x else None)


def controler(res, final, dv, final_dur, texte, appel):
    pb = []
    for r in res:
        tol = 1.0 if r["source"] == "ia" else 2.5
        ecart = r["debut"] - r["ancre"]
        if ecart > tol:
            pb.append({"type": "trop_tard", "k": r["k"], "ecart": round(ecart, 2)})
        elif ecart < -tol and r["source"] == "ia":
            pb.append({"type": "trop_tot", "k": r["k"], "ecart": round(ecart, 2)})
        if r["tempo"] > 1.15:
            pb.append({"type": "tempo", "k": r["k"], "tempo": round(r["tempo"], 2)})
    for a, b in zip(res, res[1:]):
        trou = b["debut"] - (a["debut"] + a["duree"])
        if trou > 3.2:
            pb.append({"type": "pause_longue", "k": b["k"], "s": round(trou, 2)})
        elif trou < 0.08:
            pb.append({"type": "pause_courte", "k": b["k"], "s": round(trou, 2)})
    fin_voix = res[-1]["debut"] + res[-1]["duree"]
    if fin_voix > dv + 3.0:
        pb.append({"type": "debordement", "s": round(fin_voix - dv, 2)})
    d = duree(final)
    if abs(d - final_dur) > 0.4 or d < MIN_FINAL:
        pb.append({"type": "duree", "mesuree": round(d, 2), "prevue": round(final_dur, 2)})
    moy, mx = niveaux(final)
    if moy is None or moy < -30 or (mx is not None and mx > -0.3):
        pb.append({"type": "niveau", "moyenne_db": moy, "max_db": mx})
    sim = None
    try:
        ecoute = transcrire(OUT / "voix.wav", appel)
        if ecoute:
            sim = round(difflib.SequenceMatcher(None, mots(texte), mots(ecoute)).ratio(), 3)
            if sim < 0.78:
                pb.append({"type": "intelligibilite", "similitude": sim})
    except Exception as e:
        print("Montage : controle de la voix impossible :", str(e)[:100])
    return pb, sim, round(sum(POIDS[x["type"]] for x in pb), 1)


def corriger(P, pb, res):
    """Reglages du cycle suivant, d'apres les problemes trouves."""
    Q = {**P, "dec": dict(P["dec"])}
    types = {x["type"] for x in pb}
    for x in pb:
        if x["type"] == "trop_tard":
            Q["dec"][x["k"]] = Q["dec"].get(x["k"], 0.0) - min(x["ecart"], 2.0)
        elif x["type"] == "trop_tot":
            Q["dec"][x["k"]] = Q["dec"].get(x["k"], 0.0) - x["ecart"]
    if "trop_tard" in types or "debordement" in types:
        Q["pause"], Q["tempo_max"] = P["pause"] * 0.7, 1.15
    if "trop_tot" in types:
        Q["gapmax"] = P["gapmax"] + 1.5
    if "pause_longue" in types and "trop_tot" not in types:
        Q["gapmax"] = max(1.5, P["gapmax"] - 1.0)
    if "intelligibilite" in types:
        Q["lenteur"] = 1.08
    return Q


def _compte(pb):
    c = {}
    for x in pb:
        c[x["type"]] = c.get(x["type"], 0) + 1
    return c


CATALOGUE_SFX = {
    "ding": ("accent", "carillon clair", "etiquette ou compteur qui apparait"),
    "whoosh": ("transition", "souffle rapide", "changement de plan, mouvement de camera"),
    "boum": ("impact", "choc grave et doux", "arrivee, chute, revelation"),
    "pop": ("accent", "bulle courte", "petit evenement, apparition d'un objet"),
    "tchiki": ("blague", "son meme du depot (tchikibrr)", "derniere coupure, la chute"),
}


def preparer_earshot():
    """Bruitages Earshot (gratuit, CPU, MIT) mis en cache dans work/sfx_earshot. Tout est optionnel : si Earshot est
    absent, trop lent ou rate, le monteur garde ses bruitages synthetises. Renvoie le catalogue des sons utilises."""
    cat = []
    exe = shutil.which("earshot") if EARSHOT else None
    for nom, (cate, desc, usage) in CATALOGUE_SFX.items():
        entree = {"nom": nom, "categorie": cate, "description": desc, "usage": usage, "source": "synthese interne (aucune licence)"}
        f = SFX_DIR / f"{nom}.wav"
        if exe and nom in SFX_REQUETES and not f.exists() and not getattr(preparer_earshot, "abandon", False):
            SFX_DIR.mkdir(parents=True, exist_ok=True)
            try:
                p = lancer(exe, "make", SFX_REQUETES[nom], "-o", f, timeout=60)
                if p.returncode or not f.exists() or not (0.05 <= duree(f) <= 4.0):
                    raise RuntimeError((p.stderr or p.stdout or "son invalide")[-150:])
            except Exception as e:                       # lent, absent ou rate : on abandonne Earshot pour cette execution
                print(f"Earshot : {nom} impossible ({str(e)[:120]}) -> bruitages synthetises.")
                f.unlink(missing_ok=True)
                preparer_earshot.abandon = True
        if nom in MEMES_ROLES and fichier_meme(nom):
            entree.update(source="fichier du depot (assets/sound_effects/memes)", duree_s=round(duree(SFX_DIR / f"meme_{nom}.wav"), 2))
        elif f.exists() and sfx_earshot(nom):
            entree.update(source="Earshot (MIT, sons libres de droits)", duree_s=round(duree(f), 2))
        cat.append(entree)
    print("Bruitages :", ", ".join(f"{e['nom']}={'Earshot' if e['source'].startswith('Earshot') else ('depot' if e['source'].startswith('fichier') else 'synthese')}" for e in cat))
    return cat


def mesure_audio(fichier):
    """Mesures du mix final : loudness integree, true peak, saturation, silences longs. Jamais bloquant."""
    try:
        p = lancer("ffmpeg", "-nostats", "-i", fichier, "-vn", "-af", "ebur128=peak=true,silencedetect=n=-45dB:d=1.2",
                   "-f", "null", "-")
        fin = p.stderr.split("Summary:")[-1]
        lufs = re.search(r"I:\s+(-?[\d.]+) LUFS", fin)
        pic = re.search(r"Peak:\s+(-?[\d.]+) dBFS", fin)
        silences = len(re.findall(r"silence_start", p.stderr))
        moy, mx = niveaux(fichier)
        m = {"lufs_integre": float(lufs.group(1)) if lufs else None, "true_peak_dbtp": float(pic.group(1)) if pic else None,
             "volume_max_db": mx, "silences_longs_1_2s": silences, "cible": "-16 a -14 LUFS, true peak <= -1 dBTP"}
        m["conforme"] = bool(m["lufs_integre"] is not None and -17.5 <= m["lufs_integre"] <= -13
                             and (m["true_peak_dbtp"] is None or m["true_peak_dbtp"] <= -0.9)
                             and (mx is None or mx < -0.1))
        return m
    except Exception as e:
        return {"erreur": str(e)[:100]}


def corriger_crete(final, audio):
    """L'encodage AAC peut depasser la crete visee : si le true peak final > -1 dBTP, on baisse le son de l'exces
    (la video n'est pas re-encodee), au plus 2 fois. Jamais bloquant."""
    for _ in range(2):
        tp = audio.get("true_peak_dbtp")
        if tp is None or tp <= -1.0:
            break
        x = round(tp + 1.5, 1)
        tmp = pathlib.Path(final).with_name("curios-final-gain.mp4")
        p = lancer("ffmpeg", "-y", "-loglevel", "error", "-i", final, "-af", f"volume=-{x}dB", "-c:v", "copy", "-c:a", "aac",
                   "-b:a", "160k", "-movflags", "+faststart", tmp)
        if p.returncode or not tmp.exists():
            break
        avant = pathlib.Path(final).with_name("curios-final-avant-gain.mp4")
        shutil.copy(final, avant)
        tmp.replace(final)
        nouveau = mesure_audio(final)
        if (nouveau.get("true_peak_dbtp") or 99) >= tp:          # pas d'amelioration : on garde l'original
            avant.replace(final)
            print(f"Audio : baisse de {x} dB sans effet sur la crete ({tp} -> {nouveau.get('true_peak_dbtp')}) : version d'origine gardee.")
            break
        avant.unlink(missing_ok=True)
        audio = nouveau
        audio["volume_baisse_de_db"] = audio.get("volume_baisse_de_db", 0) + x
        print(f"Audio : crete trop haute apres encodage, volume baisse de {x} dB -> {audio.get('true_peak_dbtp')} dBTP.")
    return audio


def main(synthese=synth, appel=gemini):
    video = OUT / "curios.mp4"
    if not video.exists():
        print("Pas de video muette a finaliser.")
        return
    etat = json.loads(pathlib.Path("work/state.json").read_text(encoding="utf-8"))
    histoire = json.loads(pathlib.Path(etat["scenario"]).read_text(encoding="utf-8"))["histoire"]
    scenes, etiq, sons_scene = [histoire], [], []
    sbp = pathlib.Path("work/storyboard.json")
    if sbp.exists():
        sb = json.loads(sbp.read_text(encoding="utf-8"))
        if sb.get("scenario") == etat["scenario"] and sb.get("scenes"):
            scenes = [x["narration"] for x in sb["scenes"]]
            etiq = ["" for x in sb["scenes"]]   # aucun texte a l'ecran (pas de compteurs ni de texte anime)
            sons_scene = [(x.get("sons") or [], int(x.get("nb_plans") or 3)) for x in sb["scenes"]]
    synthese = choisir_moteur(synthese)
    modele = telecharger_voix() if synthese is synth else None
    sons_earshot = preparer_earshot()
    tmp = OUT / "voix_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    dv = duree(video)
    bornes = bornes_clips(etat, dv, len(scenes))
    liste, scene_de = [], []
    for s, t in enumerate(scenes):
        for u in unites(t):
            liste.append(u)
            scene_de.append(s)
    # repere par defaut : la phrase tombe proportionnellement dans le clip de sa scene
    defauts = {}
    for s, (a, b) in enumerate(bornes):
        idx = [k for k in range(len(liste)) if scene_de[k] == s]
        tot = sum(len(liste[k]["texte"]) for k in idx) or 1
        cum = 0
        for k in idx:
            defauts[k] = a + (b - a) * cum / tot
            cum += len(liste[k]["texte"])
    # actions reperees sur la video (si Gemini est disponible), sinon repartition proportionnelle
    ancres, coupes = {}, []
    try:
        ancres = ancres_ia(liste, extraire_images(video, tmp), dv, appel)
    except Exception as e:
        print("Montage : analyse des images impossible :", str(e)[:120])
    try:
        coupes = coupes_detectees(video)
    except Exception as e:
        print("Montage : detection des coupes impossible :", str(e)[:100])
    print(f"Montage : {len(liste)} phrases, {len(ancres)} reperees sur la video, {len(coupes)} changements de plan.")
    texte_total = " ".join(scenes)
    P, essais, meilleur, sim_ok = dict(REGLAGE0), [], None, None
    wavs, len_voix = None, None
    for cycle in range(3):                                   # cycle 0 = montage initial, puis 2 corrections au maximum
        if wavs is None or P["lenteur"] != len_voix:
            wavs, len_voix = fabriquer_voix(liste, modele, synthese, tmp, P["lenteur"]), P["lenteur"]
        durees = {k: len(lire_wav(w)) / RATE for k, w in wavs.items()}
        res = planifier(liste, durees, ancres, defauts, dv, P)
        fin_voix = res[-1]["debut"] + res[-1]["duree"]
        final_dur = max(dv, fin_voix + 0.8, MIN_FINAL)
        # effets : "ding" quand une etiquette apparait, "whoosh" sur de vrais changements de plan (espaces de 2,5 s)
        effets = [(bornes[s][0] + 0.2, "ding") for s, e in enumerate(etiq) if e]
        # evenements decides par le Director (action visible -> bruit) : au moment du plan concerne, pas au hasard
        CORRESP = {"impact": "boum", "apparition": "pop", "transition": "whoosh", "surprise": "ding", "blague": "tchiki"}
        for sidx, (evs, npl) in enumerate(sons_scene):
            if sidx >= len(bornes):
                break
            a_, b_ = bornes[sidx]
            for ev in evs:
                t_ev = a_ + (ev["plan"] - 1 + 0.3) / max(1, npl) * (b_ - a_)
                effets.append((round(t_ev, 2), CORRESP.get(ev["son"], "pop")))
        dernier = -9.0
        for c in ([] if sum(len(e) for e, _ in sons_scene) >= 3 else coupes):
            if c - dernier >= 2.0 and len(effets) < 30:        # un bruitage environ toutes les 3 a 4 s, comme les videos de reference
                effets.append((max(0.0, c - 0.08), ("whoosh", "pop", "boum")[len(effets) % 3]))
                dernier = c
        if not sum(len(e) for e, _ in sons_scene) and len(effets) > 3 and effets[-1][1] != "ding" and fichier_meme("tchiki"):
            effets[-1] = (effets[-1][0], "tchiki")                # petit son de blague sur la derniere coupure
        construire(res, liste, wavs, final_dur, effets, tmp)
        ecrire_srt(res, liste, OUT / "sous-titres.srt")
        et = [(e, bornes[s][0] + 0.2, bornes[s][0] + min(3.2, bornes[s][1] - bornes[s][0] - 0.2)) for s, e in enumerate(etiq) if e]
        et_path = None
        if et:
            et_path = OUT / "etiquettes.srt"
            et_path.write_text("\n".join(f"{n}\n{temps_srt(a)} --> {temps_srt(b)}\n{t}\n" for n, (t, a, b) in enumerate(et, 1)),
                               encoding="utf-8")
        cand = OUT / f"candidat_{cycle}.mp4"
        voix_n, ok_n = normaliser_voix(OUT / "voix.wav")
        rendre(video, OUT / "sous-titres.srt", et_path, voix_n, max(0.0, final_dur - dv), final_dur, bornes, cand, deja_norm=ok_n)
        pb, sim, score = controler(res, cand, dv, final_dur, texte_total, appel)
        sim_ok = sim if sim is not None else sim_ok
        essais.append({"cycle": cycle, "score": score, "problemes": pb, "similitude_voix": sim})
        print(f"Montage cycle {cycle} : score {score}, problemes {_compte(pb) or 'aucun'}")
        if meilleur is None or score < meilleur[0]:
            meilleur = (score, cand, res, final_dur, pb, effets)
        if not pb or cycle == 2:
            break
        P = corriger(P, pb, res)
    score, cand, res, final_dur, pb, effets = meilleur
    final = OUT / "curios-final.mp4"
    pathlib.Path(cand).replace(final)
    for f in OUT.glob("candidat_*.mp4"):
        f.unlink()
    d = duree(final)
    if d < MIN_FINAL:
        raise RuntimeError(f"Video finale trop courte : {d:.1f}s")
    audio = corriger_crete(final, mesure_audio(final))
    print("Audio :", audio)
    if audio.get("conforme") is False:
        print("::warning::Audio hors cible (voir rapport-montage.json) : a ecouter avant publication.")
    rapport = {"version": 3, "voix": {"moteur": "edge" if STATS_VOIX["edge"] else "piper", "phrases_edge": STATS_VOIX["edge"],
                                      "phrases_piper": STATS_VOIX["piper"], "voix_edge": sorted(STATS_VOIX["voix"]),
                                      "phrases_en_secours": STATS_VOIX["secours"]},
               "audio": audio, "voix_seule": dict(VOIX_MESURE), "catalogue_bruitages": sons_earshot, "duree_video": round(dv, 2), "duree_finale": round(d, 2), "phrases": len(liste),
               "phrases_reperees_sur_la_video": len(ancres), "changements_de_plan": len(coupes),
               "effets": {"ding": sum(1 for _, n in effets if n == "ding"), "whoosh": sum(1 for _, n in effets if n == "whoosh"), "pop": sum(1 for _, n in effets if n == "pop"), "boum": sum(1 for _, n in effets if n == "boum"),
                          "zoom": ZOOM}, "cycles": essais, "retenu": essais.index(min(essais, key=lambda e: e["score"])),
               "problemes_restants": pb, "similitude_voix": sim_ok,
               "timeline": [{"k": r["k"], "texte": liste[r["k"]]["texte"], "debut": round(r["debut"], 2),
                             "fin": round(r["debut"] + r["duree"], 2), "ancre": round(r["ancre"], 2), "source": r["source"],
                             "tempo": round(r["tempo"], 2)} for r in res],
               "limites": ["Les actions sont reperees par une IA sur des images prises toutes les 1,5 s : precision ~1,5 s.",
                           "Sans cle Gemini ou si elle est limitee, les phrases sont reparties proportionnellement dans chaque clip."]}
    (OUT / "rapport-montage.json").write_text(json.dumps(rapport, ensure_ascii=False, indent=1), encoding="utf-8")
    if pb:
        print(f"::warning::Montage : problemes restants (details dans rapport-montage.json) : {_compte(pb)}")
    print(f"VIDEO FINALE AVEC VOIX : {d:.1f}s, score qualite {score} ({len(liste)} phrases) -> {final}")


def voix_presente(fichier):
    """True si le MP4 a une piste audio qui contient vraiment du son (voix) : pas de piste, ou silence = False."""
    try:
        if not pathlib.Path(fichier).exists():
            return False
        st = lancer("ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", fichier).stdout.strip()
        if not st:
            return False
        v = lancer("ffmpeg", "-nostats", "-i", fichier, "-vn", "-af", "volumedetect", "-f", "null", "-").stderr
        moy = re.search(r"mean_volume:\s+(-?[\d.]+) dB", v)
        mx = re.search(r"max_volume:\s+(-?[\d.]+) dB", v)
        if not (moy and mx and float(moy.group(1)) > -50 and float(mx.group(1)) > -30):
            return False
        rap = OUT / "rapport-montage.json"                     # la voix SEULE (sans bruitages) doit avoir ete mesuree audible
        if rap.exists() and pathlib.Path(fichier).name == "curios-final.mp4":
            vs = json.loads(rap.read_text(encoding="utf-8")).get("voix_seule")
            if vs is not None and (vs.get("couverture", 0) < 0.2 or vs.get("crete_db", -99) < -30):
                return False
        return True
    except Exception:
        return False


def montage_simple(synthese=synth):
    """Secours : voix off + video, sans effets ni sous-titres. Produit output/curios-final.mp4 avec la narration."""
    video = OUT / "curios.mp4"
    etat = json.loads(pathlib.Path("work/state.json").read_text(encoding="utf-8"))
    histoire = json.loads(pathlib.Path(etat["scenario"]).read_text(encoding="utf-8"))["histoire"]
    liste = unites(histoire)
    synthese = choisir_moteur(synthese)
    modele = telecharger_voix() if synthese is synth else None
    tmp = OUT / "voix_secours"
    tmp.mkdir(parents=True, exist_ok=True)
    wavs = fabriquer_voix(liste, modele, synthese, tmp, 1.0)
    pcm, pause = array.array("h"), array.array("h", [0] * int(RATE * 0.17))
    for k in sorted(wavs):
        pcm.extend(lire_wav(wavs[k]))
        pcm.extend(pause)
    if not pcm:
        raise RuntimeError("aucune phrase de voix generee")
    voix = OUT / "voix_secours.wav"
    with wave.open(str(voix), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    dv, dvoix = duree(video), len(pcm) / RATE
    final = OUT / "curios-final.mp4"
    extra = max(0.0, dvoix + 0.8 - dv)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", voix, "-map", "0:v", "-map", "1:a"]
    if extra:
        cmd += ["-vf", f"tpad=stop_mode=clone:stop_duration={extra:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-c:v", "copy"]
    cmd += ["-af", "loudnorm=I=-15:TP=-1.5:LRA=9,apad", "-c:a", "aac", "-b:a", "160k", "-t", f"{max(dv, dvoix + 0.8):.2f}", final]
    r = lancer(*cmd)
    if r.returncode:
        raise RuntimeError("assemblage voix + video impossible : " + r.stderr[-200:])
    return final


def lancer_montage():
    """Montage complet ; si il echoue ou si la video finale n'a pas de voix : montage simple ; sinon erreur bien visible."""
    final = OUT / "curios-final.mp4"
    if not (OUT / "curios.mp4").exists():
        print("Pas de video muette a finaliser.")
        return 0
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"::warning::Montage complet en echec ({str(e)[:150]}) : j'essaie le montage simple avec voix.")
        final.unlink(missing_ok=True)
    if voix_presente(final):
        print("CONTROLE : la video finale contient bien la voix off.")
        return 0
    if final.exists():
        print("::warning::La video finale n'a pas de voix audible : montage simple avec voix.")
        final.unlink(missing_ok=True)
    try:
        montage_simple()
    except Exception as e:
        print(f"Montage simple en echec : {str(e)[:200]}")
    if voix_presente(final):
        print("CONTROLE : video finale faite avec le montage simple, la voix off est presente.")
        return 0
    print("::error::VIDEO SANS VOIX OFF : prends output/curios.mp4 (muette) et regarde les messages du montage ci-dessus.")
    return 1


if __name__ == "__main__":
    sys.exit(lancer_montage())
    
