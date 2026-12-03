import json, os, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"

PROMPT = """Tu es l'agent Sujets de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Propose UN sujet de vidéo basé sur une anecdote étonnante, célèbre et facile à vérifier.
Règles strictes :
- N'invente AUCUN détail, nom, chiffre ou date. En cas de doute, choisis un autre sujet.
- Écris en français correct, sans mot inventé ni mot étranger.
- Donne 3 faits courts, précis et vérifiables, avec les dates exactes.
- Si l'anecdote est controversée ou peut être une légende, dis-le dans le champ "avertissement".
- Le titre doit correspondre exactement aux faits.
- Pas de harcèlement ni de discrimination.
Réponds uniquement avec un objet JSON de ce format, sans aucun autre texte :
{"titre": "...", "angle_humour": "...", "faits": ["...", "...", "..."], "avertissement": "... ou vide", "duree_cible_sec": 45}"""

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
    return json.loads(texte[debut : fin + 1])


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
        sujet = extraire_json(texte)
        print("OK avec :", modele)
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
sujet["sources"] = []

chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin)
