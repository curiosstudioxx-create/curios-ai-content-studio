# Agent Conformite : (1) `python3 agents/agent_conformite.py scenario` relit, corrige et VALIDE les histoires avant la video ;
# (2) sans argument, regarde la video finie et signale les risques (plagiat, droits, contenu interdit).
# Il REDUIT le risque, il ne garantit PAS la legalite. La decision finale est celle de l'humain.
import base64, glob, json, os, pathlib, re, subprocess, sys, time, urllib.error, urllib.request

CLE = os.environ.get("GEMINI_API_KEY", "")
MODELES = [os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"), "gemini-2.0-flash"]
OUT = "output"
PROMPT = """Tu es un verificateur de conformite pour une video TikTok humoristique generee par IA.
Regarde ces images (extraites de la video) et le texte. Signale UNIQUEMENT ce que tu vois vraiment :
- personnage protege reconnaissable (Pikachu, Mario, etc.), logo ou marque reconnaissable
- vraie personne ou celebrite reconnaissable, ou personne qui semble mineure realiste
- texte lisible copie, filigrane d'un autre service
- contenu violent, haineux, sexuel ou dangereux
Reponds en JSON strict : {"verdict":"ok"|"a_verifier"|"bloquer","problemes":["..."]}
bloquer = personnage/marque/personne reelle clairement reconnaissable ou contenu interdit.
a_verifier = doute. ok = rien vu. Ne devine pas."""


def images(video, n=8):
    for f in glob.glob(OUT + "/_cf_*.jpg"):
        os.remove(f)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", video], capture_output=True, text=True).stdout or 0)
    res = []
    for i in range(n):
        p = f"{OUT}/_cf_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * (i + .5) / n:.2f}", "-i", video,
            "-frames:v", "1", "-vf", "scale=360:-2", p])
        if os.path.exists(p):
            res.append(base64.b64encode(open(p, "rb").read()).decode())
            os.remove(p)
    return res


def appeler(texte, imgs):
    parts = [{"text": texte}] + [{"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in imgs]
    corps = json.dumps({"contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}).encode()
    for m in MODELES:
        try:
            u = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            r = urllib.request.Request(u, corps, {"x-goog-api-key": CLE, "Content-Type": "application/json"})
            rep = json.load(urllib.request.urlopen(r, timeout=120))
            return json.loads(rep["candidates"][0]["content"]["parts"][0]["text"])
        except Exception as e:
            print("Conformite:", m, "echec", e)
    return None


def main(appel=appeler):
    videos = [v for v in (OUT + "/curios-final.mp4", OUT + "/curios.mp4") if os.path.exists(v)]
    if not videos:
        print("Conformite: pas de video."); return None
    texte = PROMPT
    try:
        sb = json.load(open("work/storyboard.json"))
        texte += "\n\nTexte de la video :\n" + " ".join(s["narration"] for s in sb["scenes"]) + \
                 "\n\nPersonnage/style : " + sb.get("bible", "")
    except Exception:
        pass
    rep = None
    if CLE or appel is not appeler:
        rep = appel(texte, images(videos[0]))
    if rep is None:
        rep = {"verdict": "a_verifier", "problemes": ["Analyse automatique impossible : verifie toi-meme."]}
    if rep.get("verdict") not in ("ok", "a_verifier", "bloquer"):
        rep["verdict"] = "a_verifier"
    rep["checklist"] = [
        "Activer l'etiquette 'Contenu genere par IA' sur TikTok (obligatoire, contenu realiste).",
        "Mettre dans la description : Voix : synthese vocale Microsoft Edge TTS (voix neuronale fr-FR) ; si repli, Piper TTS (voir rapport-montage.json, champ voix).",
        "Aucune musique utilisee (pas de risque de droits musicaux).",
        "Ne pas montrer de mineur realiste ni de vraie personne.",
    ]
    rep["avertissement"] = "Controle automatique = aide, pas garantie legale. Decision finale : l'humain."
    json.dump(rep, open(OUT + "/rapport-conformite.json", "w"), ensure_ascii=False, indent=1)
    print("Conformite:", rep["verdict"], rep["problemes"])
    if rep["verdict"] == "bloquer":
        print("::warning::Conformite : BLOQUER - ne poste pas cette video (voir rapport-conformite.json).")
    return rep


# ---------- partie 1 : scenario (avant la video) ----------
MODELES_S = [m for m in (os.environ.get("GEMINI_MODEL", ""), "gemini-2.5-flash", "gemini-2.0-flash") if m]
MIN_MOTS, MAX_MOTS, MAX_PHRASE, TOURS = 200, 280, 30, 4
# Noms de personnages proteges sans ambiguite (les titres de jeux, eux, restent autorises).
PROTEGES = ["pikachu", "dracaufeu", "salamèche", "carapuce", "bulbizarre", "luigi", "bowser", "yoshi", "kirby",
            "tom nook", "isabelle", "donkey kong", "mickey", "shrek", "naruto", "goku", "spider-man", "batman",
            "peach", "toad", "ganondorf", "samus", "mewtwo", "ronflex"]

PROMPT_S = """Tu es le verificateur de conformite (legale ET editoriale) d'une chaine TikTok francaise d'histoires loufoques (jeux video ou situations du quotidien, heros Mathéo). L'histoire est racontee a la premiere personne par Mathéo (« je ») : c'est voulu, n'impose ni la troisieme personne ni le prenom.
Voici une histoire racontee a voix haute. Corrige-la en gardant son sens, son humour, ses chiffres et sa structure.

HISTOIRE :
{histoire}
{retours}
Travail :
1. Corrige TOUTES les fautes : orthographe, grammaire, accords, participes (ex. « récoltants » -> « récoltant »), mots inventes, phrases bancales.
2. Corrige les VRAIES incoherences : un objet, un lieu ou un personnage ne change pas en cours de route ; ce qui est detruit reste detruit ; la chute doit decouler de ce que Mathéo n'a jamais fait. L'humour absurde (voitures sur un toit, ballon geant, ville qui danse) est VOULU : ce n'est jamais une incoherence. Ne chipote pas.
3. Protection des droits : les TITRES de jeux (« comme dans Fortnite ») sont autorises, mais remplace tout NOM de personnage, mascotte, marque ou personne reelle (ex. Tom Nook, Mario, Pikachu) par un equivalent generique invente (« le banquier raton », « un plombier moustachu »). N'imite aucune oeuvre, replique ou blague connue.
4. Conformite aux attentes : Mathéo est un heros sympathique, jamais ridiculise mechamment ; aucun contenu haineux, violent, sexuel ni dangereux ; structure respectee : accroche, phrase de situation ou de regle, 3 evenements de plus en plus absurdes avec des chiffres, chute logique qui decoule de la situation, phrase finale qui boucle sur l'accroche (le format varie d'une histoire a l'autre : ne l'impose pas) ; uniquement de vraies mecaniques (de jeux video ou de situations reelles du quotidien, selon la reference de l'histoire).
5. Phrases de {maxp} mots maximum, entre {minm} et {maxm} mots au total, un seul paragraphe, guillemets « » pour les dialogues (jamais de guillemets droits).
Reponds UNIQUEMENT en JSON :
{{"histoire": "texte corrige", "fautes_corrigees": 0, "elements_proteges_remplaces": ["..."], "incoherences_restantes": [{{"phrase_a": "citation exacte", "phrase_b": "citation exacte", "pourquoi": "..."}}]}}
Si tu ne peux pas citer mot pour mot les DEUX phrases qui se contredisent dans ton texte corrige, laisse la liste vide."""


try:
    import llm_router as LLM
except Exception:
    LLM = None


def appeler_texte(prompt):
    if LLM:
        try:
            return LLM.ask(prompt, "fort", 0.3, json_mode=True)   # controle legal/plagiat : rare et important -> modele fort
        except LLM.LLMError as e:
            print("Conformite : routeur IA :", str(e)[:160], "-> Gemini direct")
    for tour in range(2):
        for m in MODELES_S:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            req = urllib.request.Request(
                url, data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                                      "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": CLE})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                print(f"Conformite : Gemini {m} -> HTTP {e.code}")
                if e.code not in (404, 429, 500, 503):
                    raise RuntimeError(f"Gemini HTTP {e.code}")
            except Exception as e:
                print(f"Conformite : Gemini {m} -> {str(e)[:100]}")
            time.sleep(5)
        time.sleep(20)
    raise RuntimeError("Gemini indisponible")


def mots(t):
    return re.findall(r"[\wàâçéèêëîïôûùüÿœ'-]+", t.lower().replace("’", "'"))


def sans_regle(t):
    """Retire la phrase modele « Dans cette ville, tout le monde ... » (commune a toutes les histoires)."""
    return " ".join(p for p in re.split(r"(?<=[.!?])\s+", t) if not p.startswith("Dans cette ville, tout le monde"))


def morceaux(t, k=6):
    m = mots(sans_regle(t))
    return {" ".join(m[i:i + k]) for i in range(len(m) - k + 1)}


def controles(h, autres):
    """Liste des problemes trouves par le script (vide = ok). `autres` : textes deja connus (autres histoires, exemple)."""
    pb, n = [], len(h.split())
    if not MIN_MOTS <= n <= MAX_MOTS:
        pb.append(f"longueur : {n} mots, il en faut entre {MIN_MOTS} et {MAX_MOTS}")
    if '"' in h:
        pb.append("guillemets droits interdits, utilise « »")
    longues = [x for x in re.split(r"(?<=[.!?])\s+", h) if len(x.split()) > MAX_PHRASE]
    if longues:
        pb.append(f"{len(longues)} phrase(s) de plus de {MAX_PHRASE} mots : coupe-les en deux phrases (point, pas virgule) : "
                  + " / ".join("« " + x[:170] + " »" for x in longues[:4]))
    bas = " " + " ".join(mots(h)) + " "
    trouves = [p for p in PROTEGES if f" {p} " in bas]
    if trouves:
        pb.append("personnage protege a remplacer : " + ", ".join(trouves))
    mien = morceaux(h)
    for nom, t in autres:
        commun = mien & morceaux(t)
        if len(commun) >= (3 if nom == "exemple" else 8):   # les titres de jeux communs font 4-5 passages
            pb.append(f"recopie de « {nom} » ({len(commun)} passages identiques, ex. « {sorted(commun)[0]} »)")
    return pb


def contradictions(h, liste):
    """Garde seulement les contradictions dont les deux citations existent VRAIMENT dans l'histoire (sinon : invention de l'IA)."""
    norm = lambda s: " ".join(mots(str(s)))
    texte, ok = norm(h), []
    for c in liste or []:
        if isinstance(c, dict) and norm(c.get("phrase_a")) and norm(c.get("phrase_b")) \
                and norm(c["phrase_a"]) in texte and norm(c["phrase_b"]) in texte:
            ok.append(f"contradiction : « {c['phrase_a']} » / « {c['phrase_b']} » ({c.get('pourquoi', '')})")
    return ok


def relire(histoire, autres, appel=None):
    """Renvoie (statut, histoire_finale, problemes, details)."""
    appel, retours, details = appel or appeler_texte, "", {}
    h, pb = histoire, controles(histoire, autres)
    for tour in range(TOURS):
        if tour == 0 or pb:
            rep = json.loads(appel(PROMPT_S.format(histoire=h, retours=retours, maxp=MAX_PHRASE, minm=MIN_MOTS,
                                                 maxm=MAX_MOTS)), strict=False)
            h = " ".join(str(rep["histoire"]).split())
            details = {"fautes_corrigees": rep.get("fautes_corrigees", 0),
                       "remplaces": rep.get("elements_proteges_remplaces", [])}
            pb = controles(h, autres) + contradictions(h, rep.get("incoherences_restantes"))
        if not pb:
            return "valide", h, [], details
        retours = "\nProblemes de ta version precedente, a corriger absolument :\n- " + "\n- ".join(pb) + "\n"
    return "rejete", h, pb, details


def exemple():
    t = pathlib.Path(__file__).with_name("agent_sujets.py")
    if t.exists():
        m = re.search(r'EXEMPLE_HISTOIRE = """(.*?)"""', t.read_text(encoding="utf-8"), re.S)
        if m:
            return m.group(1)
    return ""



def main_scenario():
    if not CLE:
        sys.exit("GEMINI_API_KEY absente.")
    fichiers = sorted(glob.glob("data/sujet_*.json"))
    donnees = {f: json.loads(pathlib.Path(f).read_text(encoding="utf-8")) for f in fichiers}
    ex, valides, panne = exemple(), 0, False
    for f, d in donnees.items():
        if d.get("statut") in ("valide", "rejete") or not d.get("histoire"):
            continue
        autres = [("exemple", ex)] + [(g[-21:-5], e["histoire"]) for g, e in donnees.items() if g != f and e.get("histoire")]
        try:
            statut, h, pb, det = relire(d["histoire"], autres)
        except Exception as e:  # Gemini en panne : on ne decide rien, le fichier sera relu au prochain lancement
            print(f"{f} : verification impossible ({str(e)[:100]}), on garde l'etat.")
            panne = True
            continue
        d.setdefault("histoire_originale", d["histoire"])
        d.update(statut=statut, histoire=h, mots=len(h.split()), duree_estimee_sec=round(len(h.split()) / 170 * 60),
                 problemes=pb, relecture=det)
        pathlib.Path(f).write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{f} : {statut.upper()} | {len(h.split())} mots | corrections {det.get('fautes_corrigees', 0)} | "
              f"remplaces {det.get('remplaces') or '-'} | problemes {pb or 'aucun'}")
        valides += statut == "valide"
    print(f"Conformite scenario : {valides} histoire(s) validee(s).")
    sys.exit(0 if valides else (2 if panne else 1))    # 2 = Gemini indisponible : regenerer ne sert a rien


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "scenario":
        main_scenario()
    else:
        main()

