import json, os, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"

PROMPT = """Tu es l'agent Sujets de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Propose UN sujet de vidéo basé sur une anecdote étonnante et VRAIE.
Réponds uniquement avec un JSON de ce format :
{"titre": "...", "angle_humour": "...", "faits": ["...", "..."], "duree_cible_sec": 45}
Pas de harcèlement ni de discrimination. Si tu n'es pas sûr d'un fait, choisis un autre sujet."""


def appeler(url, corps=None):
    data = json.dumps(corps).encode() if corps else None
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", "x-goog-api-key": CLE}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


modeles = appeler(BASE + "/models?pageSize=200")["models"]
noms = [
    m["name"].split("/")[-1]
    for m in modeles
    if "generateContent" in m.get("supportedGenerationMethods", [])
]
interdits = ("preview", "exp", "image", "tts", "live", "audio", "robotics", "computer")
candidats = sorted(
    [n for n in noms if ("flash" in n or "gemma" in n) and not any(x in n for x in interdits)],
    reverse=True,
)
print("Modèles à essayer :", candidats)

corps = {
    "contents": [{"parts": [{"text": PROMPT}]}],
    "generationConfig": {"responseMimeType": "application/json"},
}
rep = None
for modele in candidats[:8]:
    try:
        rep = appeler(f"{BASE}/models/{modele}:generateContent", corps)
        print("OK avec :", modele)
        break
    except urllib.error.HTTPError as e:
        print("ECHEC", modele, e.code, e.read().decode()[:300])

if rep is None:
    raise SystemExit("Aucun modèle n'a répondu (voir les messages ci-dessus).")

sujet = json.loads(rep["candidates"][0]["content"]["parts"][0]["text"])
if isinstance(sujet, list):
    sujet = sujet[0]

date = datetime.date.today().isoformat()
sujet["id"] = date + "-001"
sujet["statut"] = "propose"
sujet["sources"] = []

chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin)
