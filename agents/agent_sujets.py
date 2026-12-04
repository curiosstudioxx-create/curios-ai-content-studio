import json, os, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS, MAX_MOTS = 250, 300  # shortcut: durée estimée à 170 mots/min, à mesurer avec la vraie voix

PROMPT = """Tu es l'agent Histoires de CURIOS, une chaîne de vidéos courtes françaises, drôles et absurdes.
Écris une histoire loufoque racontée à voix haute, qui dure environ 80 secondes.

Structure obligatoire :
1. Accroche : une première phrase choc et précise, qui donne envie de rester. Interdit : « accrochez-vous », « vous n'allez pas y croire » et toute phrase générique.
2. Règle de la ville : la phrase suivante reprend ce modèle mot pour mot : « Dans cette ville, tout le monde [action], sauf Mathéo, qui n'a jamais [action]. » L'action de Mathéo est un geste concret et précis, qui s'oppose à l'action des autres.
3. Escalade : trois situations de plus en plus absurdes, où les habitants font leur action avec les vraies mécaniques de 2 ou 3 jeux vidéo, pendant que Mathéo ne la fait toujours pas.
4. Chute : le fait que Mathéo n'a jamais fait cette action le sauve ou résout tout, et la dernière phrase reprend l'accroche ou l'action de Mathéo.

Règles :
- Utilise seulement de vraies mécaniques de jeux, sans rien inventer. Exemples : Mario Kart (banane, carapace rouge ou bleue, champignon turbo, éclair), Fortnite (bus de combat, tempête qui rétrécit, construire des murs, danses), Agar.io (grossir en mangeant des petites boules, se faire manger par plus gros, se diviser), Among Us (imposteur, tâches, réunion d'urgence, vote), Minecraft (creeper, miner, crafter, Nether, lit), Subway Surfers (courir sur les rails, contrôleur et son chien, pièces, hoverboard).
- Chaque élément introduit doit resservir plus loin. Aucun détail sans rapport avec l'histoire.
- Longueur : entre 250 et 300 mots, jamais plus de 350, jamais moins de 250.
- Français correct et naturel, phrases courtes faciles à dire à voix haute, sans mot inventé ni anglicisme inutile.
- Mathéo est un personnage inventé et sympathique : pas de moquerie méchante, pas de harcèlement ni de discrimination.
- Écris l'histoire en un seul paragraphe, sans retour à la ligne, avec des guillemets « » pour les dialogues, jamais de guillemets droits.
Réponds uniquement avec un objet JSON de ce format, sans aucun autre texte :
{"titre": "...", "action_des_autres": "...", "action_de_matheo": "...", "jeux": ["...", "..."], "histoire": "..."}"""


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
        if not MIN_MOTS <= mots <= MAX_MOTS:
            raise ValueError(f"longueur hors limites : {mots} mots")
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
