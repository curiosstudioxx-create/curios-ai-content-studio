import json, os, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS = 200  # shortcut: durée estimée à 170 mots/min, à mesurer avec la vraie voix

PROMPT = """Tu es l'agent Histoires de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Écris une histoire loufoque, racontée à voix haute, qui suit ce modèle :
« Dans cette ville, tout le monde [verbe], sauf Mathéo, qui n'a jamais [verbe]. »
Règles :
- Invente un verbe ou une habitude différent à chaque fois (surprenant, drôle, concret).
- Mélange 2 ou 3 jeux vidéo connus (Fortnite, Agar.io, Among Us, Minecraft, Mario Kart, Roblox, Subway Surfers, etc.) en les transformant en éléments de la ville et de l'histoire : par exemple la ville devient une map, les habitants suivent les règles d'un jeu, Mathéo est le seul à ne pas les connaître.
- Première phrase = accroche qui donne envie de regarder jusqu'à la fin.
- L'histoire monte en absurdité, avec des rebondissements et une chute finale drôle.
- Longueur : entre 230 et 280 mots, jamais moins de 200 (la vidéo doit durer plus d'une minute).
- Français correct et naturel, phrases courtes faciles à dire à voix haute, sans mot inventé.
- Mathéo est un personnage inventé et sympathique : pas de moquerie méchante, pas de harcèlement ni de discrimination.
- Écris l'histoire en un seul paragraphe, sans retour à la ligne, avec des guillemets « » pour les dialogues, jamais de guillemets droits.
Réponds uniquement avec un objet JSON de ce format, sans aucun autre texte :
{"titre": "...", "verbe": "...", "jeux": ["...", "..."], "histoire": "..."}"""


def appeler(url, corps=None):
    data = json.dumps(corps).encode() if corps else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "x-goog-api-key": CLE}
    )
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def extraire_json(texte):
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut == -1 or fin == -1:
        raise ValueError("pas de JSON dans la réponse : " + texte[:200])
    return json.loads(texte[debut : fin + 1], strict=False)


modeles = appeler(BASE + "/models?pageSize=200")["models"]
noms = [
    m["name"].split("/")[-1]
    for m in modeles
    if "generateContent" in m.get("supportedGenerationMethods", [])
]
interdits = ("preview", "exp", "image", "tts", "live", "audio", "robotics", "computer")
valides = [
    n for n in noms
    if ("flash" in n or "gemma" in n) and not any(x in n for x in interdits)
]
gemini = sorted([n for n in valides if n.startswith("gemini")], reverse=True)
autres = sorted([n for n in valides if not n.startswith("gemini")], reverse=True)
candidats = gemini + autres
print("Modèles à essayer :", candidats)

corps = {"contents": [{"parts": [{"text": PROMPT}]}]}
sujet = None
for modele in candidats[:10]:
    try:
        rep = appeler(f"{BASE}/models/{modele}:generateContent", corps)
        parties = rep["candidates"][0]["content"]["parts"]
        texte = "".join(p.get("text", "") for p in parties if not p.get("thought"))
        s = extraire_json(texte)
        mots = len(s["histoire"].split())
        if mots < MIN_MOTS:
            raise ValueError(f"histoire trop courte : {mots} mots")
        sujet = s
        print("OK avec :", modele, "-", mots, "mots")
        break
    except urllib.error.HTTPError as e:
        print("ECHEC", modele, e.code, e.read().decode()[:200])
    except Exception as e:
        print("ECHEC", modele, repr(e)[:300])

if sujet is None:
    raise SystemExit("Aucun modèle n'a fonctionné (voir les messages ci-dessus).")

date = datetime.date.today().isoformat()
sujet["id"] = date + "-001"
sujet["statut"] = "propose"
sujet["mots"] = mots
sujet["duree_estimee_sec"] = round(mots / 170 * 60)

chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin)
