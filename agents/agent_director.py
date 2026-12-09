"""Agent Director CURIOS : transforme l'histoire en storyboard (une description visuelle par clip).
Le decoupage de l'histoire est fait par le code (fiable) ; Gemini ne fait qu'ecrire les descriptions
visuelles. En cas d'echec, renvoie None : l'agent video garde alors son decoupage simple."""
import json, os, pathlib, re, time, urllib.error, urllib.request

CLE = os.environ.get("GEMINI_API_KEY", "").strip()
MODELES = [m for m in (os.environ.get("GEMINI_MODEL", ""), "gemini-2.5-flash", "gemini-2.0-flash") if m]

# Apparence FIXE de Matheo (d'apres assets/matheo_ref) : reprise telle quelle dans chaque clip.
MATHEO = ("Matheo: a young Minecraft-style blocky hero (cube head, box limbs, pixel textures) with messy spiky brown hair and brown eyes, "
          "a black zip-up hoodie with red trim and a red hood lining over a white t-shirt with a red-and-black "
          "lightning bolt, black cargo pants with red details and pockets, black-red-white sneakers.")
STYLE = ("Pure Minecraft look, exactly like the main character's reference: every character (hero, neighbors, animals, crowd) "
         "is a Minecraft-style blocky figure with a cube head, rectangular box arms and legs, pixelated textures, "
         "and the world is made of cubic voxel blocks with crisp pixel textures and a polished 3D render. "
         "Never smooth toy-like figures, never realistic humans. Warm saturated colors, soft cinematic light, funny and absurd tone.")

PROMPT = """Tu es le Director d'une chaine de videos courtes humoristiques (monde 3D en blocs style Minecraft, colore, absurde).
Histoire "{titre}" decoupee en {n} scenes de {sec} secondes. Pour chaque scene tu recois la narration.
Le heros Matheo (deja decrit, ne le redecris pas) apparait dans presque tous les plans. La narration est racontee a la premiere personne : le "je" de la narration est Matheo, montre a l'ecran ; ses voisins, sa grand-mere ou son chat sont des personnages secondaires recurrents.

Ecris en ANGLAIS (sauf "etiquette") :
- "decor" : 60 a 100 mots tres concrets : le lieu principal (architecture en blocs, materiaux, couleurs), l'heure et la lumiere, 3 ou 4 accessoires recurrents (objet de l'accroche inclus) et les personnages secondaires recurrents, chacun avec une apparence precise et FIXE (couleurs, formes en blocs). Ces details servent a garder le meme univers dans tous les clips.
- "scenes" : une liste de {n} objets, un par scene :
  - "plans" : EXACTEMENT 3 plans tres courts (8 a 30 mots chacun) qui illustrent la narration de la scene. Les 3 plans sont 3 moments successifs d'UNE SEULE prise continue (la camera glisse, tourne ou suit l'action sans aucune coupure). Chaque plan montre une ACTION qui bouge des la premiere image (jamais une pose figee).
  - "sons" : 0 a 2 evenements sonores, UNIQUEMENT pour une action visible qui produit un bruit : {{"plan": numero du plan 1 a 3, "son": "impact" (chute, choc, objet qui tombe ou claque) | "apparition" (objet ou personnage qui surgit) | "transition" (mouvement tres rapide, course, glissade) | "surprise" (decouverte, reaction etonnee) | "blague" (la chute drole)}}. Liste vide si rien de special : ne force jamais un bruit.
  - "etiquette" : toujours "" (aucun texte ni compteur affiche a l'ecran).
Regles : pas de texte ecrit dans les plans, pas de dialogue, pas de sous-titres. Ne montre JAMAIS de personnage, creature, logo ou marque protege : remplace-les par des equivalents generiques inventes. Garde les memes lieux et personnages d'une scene a l'autre. Les personnages secondaires ont des vetements de couleurs vives differentes de Matheo (jamais noir et rouge, jamais t-shirt turquoise avec pantalon bleu) pour qu'on le reconnaisse toujours.

Scenes :
{scenes}

Reponds UNIQUEMENT en JSON : {{"decor": "...", "scenes": [{{"plans": ["...", "...", "..."], "sons": [{{"plan": 2, "son": "impact"}}], "etiquette": ""}}]}}"""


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


try:
    import llm_router as LLM
except Exception:
    LLM = None
TIER = ["normal"]          # monte a "fort" quand une reponse est invalide
N_ATTENDU = [0]


def appeler(prompt):
    if LLM:
        try:
            return LLM.ask(prompt, TIER[0], 0.7, json_mode=True,
                           check=lambda t: None if valider(t, N_ATTENDU[0]) else "storyboard invalide")
        except LLM.LLMError as e:
            print("Director : routeur IA :", str(e)[:160], "-> Gemini direct")
    for tour in range(2):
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
                print(f"Director : Gemini {m} -> HTTP {e.code}")
                if e.code not in (404, 429, 500, 503):
                    raise RuntimeError(f"Gemini HTTP {e.code}")
            except Exception as e:  # reseau coupe, reponse vide...
                print(f"Director : Gemini {m} -> {str(e)[:100]}")
            time.sleep(5)
        time.sleep(20)
    raise RuntimeError("Gemini indisponible")


SONS_OK = ("impact", "apparition", "transition", "surprise", "blague")


def nettoyer_sons(brut, n_plans):
    """Evenements sonores optionnels : [{"plan": k, "son": type}], 2 au plus, types connus seulement (jamais bloquant)."""
    out = []
    for e in (brut if isinstance(brut, list) else [])[:2]:
        try:
            k, son = int(e["plan"]), str(e["son"]).strip().lower()
            if 1 <= k <= n_plans and son in SONS_OK:
                out.append({"plan": k, "son": son})
        except (KeyError, ValueError, TypeError):
            pass
    return out


def valider(rep, n):
    try:
        d = json.loads(rep, strict=False)
        decor, sc = d["decor"].strip(), d["scenes"]
        sc = [{"plans": [str(x).strip() for x in s["plans"]], "etiquette": str(s.get("etiquette") or "").strip().upper(),
               "sons": nettoyer_sons(s.get("sons"), len(s["plans"]))} for s in sc]
    except (ValueError, KeyError, AttributeError, TypeError):
        return None
    if len(sc) != n or not 10 <= len(decor.split()) <= 120:
        return None
    for s in sc:
        if not 2 <= len(s["plans"]) <= 4 or any(not 5 <= len(x.split()) <= 45 for x in s["plans"]):
            return None
        s["etiquette"] = ""                                    # aucun texte a l'ecran (decision : pas de compteurs ni de texte anime)
    return decor, sc


def formater(plans):
    """Texte envoye a la video : montage rapide, plans courts, mouvement des la 1re image."""
    if os.environ.get("PLANS_RAPIDES", "non").strip().lower() != "oui":   # defaut : une seule prise continue (plus stable)
        return "One continuous shot with a smooth moving camera, motion from the very first frame. " + " Then ".join(p.rstrip(".") + "." for p in plans)
    duree = 8 / len(plans)
    liste = " Hard cut. ".join(f"Shot {k} (about {duree:.1f} s): {p.rstrip('.')}." for k, p in enumerate(plans, 1))
    return f"Fast-paced edit with {len(plans)} quick shots, motion from the very first frame. {liste}"


def storyboard(scenario, histoire, titre, n, cache, appel=None):
    """Renvoie {"v","scenario","n","bible","scenes":[{"narration","visuel","etiquette"}]} ou None. Le resultat est
    garde dans `cache` pour qu'une reprise de production reutilise exactement le meme storyboard."""
    appel = appel or appeler
    cache = pathlib.Path(cache)
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("v") == 4 and c.get("scenario") == scenario and c.get("n") == n:
            return c
    if not CLE and not (LLM and any(LLM.CLE.values())) and appel is appeler:
        print("Director : GEMINI_API_KEY absente, decoupage simple.")
        return None
    narr = decouper(histoire, n)
    if not narr:
        return None
    liste = "\n".join(f"{i}. {t}" for i, t in enumerate(narr, 1))
    N_ATTENDU[0] = n
    for essai in range(3):
        TIER[0] = "normal" if essai == 0 else "fort"      # reponse insuffisante : modele plus puissant
        res = valider(appel(PROMPT.format(titre=titre, n=n, sec=os.environ.get("CLIP_SECONDES") or 8, scenes=liste)), n)
        if res:
            sb = {"v": 4, "scenario": scenario, "n": n, "bible": f"{MATHEO} Setting: {res[0]} {STYLE}",
                  "scenes": [{"narration": t, "visuel": formater(s["plans"]), "etiquette": s["etiquette"],
                             "sons": s["sons"], "nb_plans": len(s["plans"])}
                             for t, s in zip(narr, res[1])]}
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
            return sb
        print(f"Director : reponse invalide, nouvel essai ({essai + 1}/3).")
    return None

          
