"""Agent Director CURIOS : transforme l'histoire en storyboard (une description visuelle par clip).
Le decoupage de l'histoire est fait par le code (fiable) ; Gemini ne fait qu'ecrire les descriptions
visuelles. En cas d'echec, renvoie None : l'agent video garde alors son decoupage simple."""
import json, os, pathlib, re, time, urllib.error, urllib.request

CLE = os.environ.get("GEMINI_API_KEY", "").strip()
MODELES = [m for m in (os.environ.get("GEMINI_MODEL", ""), "gemini-2.5-flash", "gemini-2.0-flash") if m]

PROMPT = """Tu es le Director d'une chaine de videos courtes humoristiques (univers 3D bloc style Roblox, colore, absurde).
Histoire "{titre}" decoupee en {n} scenes de 8 secondes. Pour chaque scene tu recois la narration.

Ecris en ANGLAIS :
- "bible" : 40 a 70 mots decrivant l'apparence FIXE du heros Matheo (jeune aventurier bloc, tenue precise avec couleurs), le style visuel et la palette, pour que tous les clips se ressemblent.
- "visuels" : une liste de {n} descriptions, une par scene, de 25 a 60 mots : ce qu'on VOIT (action, decor, mouvement de camera, ambiance). Chaque scene continue la precedente.
Regles : pas de texte a l'ecran, pas de dialogue, pas de sous-titres. Ne montre JAMAIS de personnage, creature, logo ou marque protege : remplace-les par des equivalents generiques inventes (ex. des boules de capture generiques, des membres d'equipage en combinaison spatiale sans visage connu).

Scenes :
{scenes}

Reponds UNIQUEMENT en JSON : {{"bible": "...", "visuels": ["...", ...]}}"""


def decouper(histoire, n):
    """n groupes de phrases consecutives, equilibres en nombre de mots. None si pas assez de phrases."""
    ph = [p for p in re.split(r"(?<=[.!?])\s+", histoire.strip()) if p]
    if len(ph) < n:
        return None
    total = sum(len(p.split()) for p in ph)
    groupes, cur, mots = [], [], 0
    for i, p in enumerate(ph):
        cur.append(p)
        mots += len(p.split())
        restantes = len(ph) - i - 1
        a_faire = n - len(groupes) - 1
        if a_faire and (mots >= total * (len(groupes) + 1) / n or restantes == a_faire):
            groupes.append(" ".join(cur))
            cur = []
    if cur:
        groupes.append(" ".join(cur))
    return groupes if len(groupes) == n else None


def appeler(prompt):
    for m in MODELES:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        req = urllib.request.Request(
            url, data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                                  "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"}}).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": CLE})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
        except urllib.error.HTTPError as e:
            if e.code not in (404, 429, 500, 503):
                raise RuntimeError(f"Gemini HTTP {e.code}")
        time.sleep(5)
    raise RuntimeError("Gemini indisponible")


def valider(rep, n):
    try:
        d = json.loads(rep, strict=False)
        bible, vis = d["bible"].strip(), [v.strip() for v in d["visuels"]]
    except (ValueError, KeyError, AttributeError, TypeError):
        return None
    if len(vis) != n or not 15 <= len(bible.split()) <= 120:
        return None
    if any(not 12 <= len(v.split()) <= 90 for v in vis):
        return None
    return bible, vis


def storyboard(scenario, histoire, titre, n, cache, appel=None):
    """Renvoie {"scenario","n","bible","scenes":[{"narration","visuel"}]} ou None. Le resultat est garde
    dans `cache` pour qu'une reprise de production reutilise exactement le meme storyboard."""
    appel = appel or appeler
    cache = pathlib.Path(cache)
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("scenario") == scenario and c.get("n") == n:
            return c
    if not CLE and appel is appeler:
        print("Director : GEMINI_API_KEY absente, decoupage simple.")
        return None
    narr = decouper(histoire, n)
    if not narr:
        return None
    liste = "\n".join(f"{i}. {t}" for i, t in enumerate(narr, 1))
    for essai in range(3):
        res = valider(appel(PROMPT.format(titre=titre, n=n, scenes=liste)), n)
        if res:
            sb = {"scenario": scenario, "n": n, "bible": res[0],
                  "scenes": [{"narration": t, "visuel": v} for t, v in zip(narr, res[1])]}
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
            return sb
        print(f"Director : reponse invalide, nouvel essai ({essai + 1}/3).")
    return None
