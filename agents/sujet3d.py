"""Mode automatique : histoire originale via le routeur IA gratuit du dépôt."""
import json, random, re
import llm_router as LLM
from director3d import RACINE, lire, plat

INTERDITS = re.compile(r"\b(fortnite|minecraft|roblox|among us|jeux? videos?|gameplay|respawn|manettes?|avatars?|donjons?|creepers?)\b")
THEMES = ["un métier", "un objet perdu", "une fête de quartier", "un malentendu", "une livraison", "une panne",
          "un animal", "un concours de cuisine", "une lettre ancienne", "la météo"]


def controle(rep):
    try:
        d = json.loads(rep)
        h = d["histoire"]
        assert isinstance(d["titre"], str) and isinstance(h, str)
    except Exception:
        return "JSON invalide"
    if INTERDITS.search(plat(rep)):
        return "thème jeu vidéo"
    if not 80 <= len(h.split()) <= 200:
        return "longueur"
    return None


ville, persos = lire("city.json"), lire("characters.json")
prompt = f"""Écris une histoire originale du quotidien, drôle, en français, sur le thème : {random.choice(THEMES)}.
100 à 160 mots, 8 à 14 phrases courtes, avec une vraie chute. Jamais de jeux vidéo.
Seuls personnages : {", ".join(n for n in persos if not n.startswith("habitant"))}. Seuls lieux : {", ".join(a for l in ville["lieux"].values() for a in l["alias"][:2])}.
Chaque phrase décrit une action visible et nomme qui agit.
Réponds en JSON : {{"titre": "...", "histoire": "..."}}"""
d = json.loads(LLM.ask(prompt, "fort", 1.0, check=controle, json_mode=True))
(RACINE / "data" / "histoire3d.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
print(d["titre"])
