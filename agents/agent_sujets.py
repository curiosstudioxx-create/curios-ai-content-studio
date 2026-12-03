import json, os, urllib.request, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"


def choisir_modele():
    req = urllib.request.Request(
        BASE + "/models?pageSize=200", headers={"x-goog-api-key": CLE}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        modeles = json.load(r)["models"]
    noms = [
        m["name"].split("/")[-1]
        for m in modeles
        if "generateContent" in m.get("supportedGenerationMethods", [])
    ]
    print("Modèles disponibles :", noms)
    interdits = ("lite", "preview", "exp", "image", "tts", "live", "audio")
    candidats = [n for n in noms if "flash" in n and not any(x in n for x in interdits)]
    modele = sorted(candidats)[-1]
    print("Modèle choisi :", modele)
    return modele


PROMPT = """Tu es l'agent Sujets de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Propose UN sujet de vidéo basé sur une anecdote étonnante et VRAIE.
Réponds uniquement avec un JSON de ce format :
{"titre": "...", "angle_humour": "...", "faits": ["...", "..."], "duree_cible_sec": 45}
Pas de harcèlement ni de discrimination. Si tu n'es pas sûr d'un fait, choisis un autre sujet."""

corps = {
    "contents": [{"parts": [{"text": PROMPT}]}],
    "generationConfig": {"responseMimeType": "application/json"},
}
req = urllib.request.Request(
    f"{BASE}/models/{choisir_modele()}:generateContent",
    data=json.dumps(corps).encode(),
    headers={"Content-Type": "application/json", "x-goog-api-key": CLE},
)
with urllib.request.urlopen(req, timeout=60) as r:
    rep = json.load(r)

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
