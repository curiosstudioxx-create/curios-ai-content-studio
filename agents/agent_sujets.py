import json, os, urllib.request, datetime

CLE = os.environ["GEMINI_API_KEY"]
MODELE = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")

PROMPT = """Tu es l'agent Sujets de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Propose UN sujet de vidéo basé sur une anecdote étonnante et VRAIE.
Réponds uniquement avec un JSON de ce format :
{"titre": "...", "angle_humour": "...", "faits": ["...", "..."], "duree_cible_sec": 45}
Pas de harcèlement ni de discrimination. Si tu n'es pas sûr d'un fait, choisis un autre sujet."""

url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODELE}:generateContent"
corps = {
    "contents": [{"parts": [{"text": PROMPT}]}],
    "generationConfig": {"responseMimeType": "application/json"},
}
req = urllib.request.Request(
    url,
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
