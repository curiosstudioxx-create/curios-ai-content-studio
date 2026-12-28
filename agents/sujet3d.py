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
    if not h.startswith("Dans cette ville"):
        return "doit commencer par la règle"
    if not 80 <= len(h.split()) <= 200:
        return "longueur"
    return None


ville, persos = lire("city.json"), lire("characters.json")
prompt = f"""Tu écris une vidéo TikTok « Dans cette ville », drôle et absurde, en français. Thème : {random.choice(THEMES)}.
Structure :
1. La toute première phrase est la règle : « Dans cette ville, tout le monde ... sauf Mathéo. »
2. Trois situations de plus en plus grosses, chacune avec un chiffre précis.
3. Le fait que Mathéo ne suive pas la règle résout la dernière.
4. Une chute courte qui renvoie à la première phrase.
110 à 160 mots, 9 à 14 phrases courtes. Jamais de jeux vidéo.
Seuls personnages : {", ".join(n for n in persos if not n.startswith("habitant"))}. Seuls lieux : {", ".join(l["alias"][0] for l in ville["lieux"].values())}.
Chaque phrase nomme qui agit et montre un geste : court, marche, saute, danse, lève les bras, montre, prend, pose, s'assoit.
Réponds en JSON : {{"titre": "...", "histoire": "..."}}"""
d = json.loads(LLM.ask(prompt, "fort", 1.0, check=controle, json_mode=True))
(RACINE / "data" / "histoire3d.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
print(d["titre"])
