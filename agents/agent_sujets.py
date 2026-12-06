import json, os, random, re, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS, MAX_MOTS = 200, 280  # shortcut: durée estimée à 170 mots/min, à mesurer avec la vraie voix
ESSAIS = 3
MAX_PHRASE = 30  # mots par phrase : au-delà, impossible à dire à voix haute
DECOUVERTE_JEUX = True  # False pour économiser le quota gratuit (2 appels en moins par lancement)

# Vraies mécaniques de jeux : l'IA n'a pas le droit d'en inventer d'autres.
JEUX = {
    "Fortnite": "le bus de combat qui largue les joueurs ; la tempête qui rétrécit la zone sûre ; construire des murs et des rampes en quelques secondes ; les danses de victoire ; être le dernier en vie pour gagner la Victoire Royale",
    "Agar.io": "grossir en mangeant des petites boules ou des joueurs plus petits ; se faire manger par plus gros que soi ; plus on est gros, plus on est lent ; se diviser en deux pour attaquer ; un virus vert fait éclater en plusieurs morceaux la grosse boule qui le touche, alors que les petites peuvent se cacher derrière",
    "Among Us": "l'imposteur qui élimine les autres en secret ; les tâches à faire ; la réunion d'urgence ; le vote qui éjecte quelqu'un dans l'espace ; les conduits de ventilation que seul l'imposteur utilise",
    "Minecraft": "casser des blocs et en poser ; le creeper qui explose ; crafter des outils ; dormir dans un lit pour passer la nuit ; les zombies qui arrivent la nuit ; le Nether",
    "Mario Kart": "la peau de banane ; la carapace rouge qui poursuit le joueur devant, la bleue qui vise le premier ; le champignon turbo ; l'éclair qui rétrécit tout le monde ; le dernier de la course reçoit les meilleurs objets",
    "Subway Surfers": "courir sans jamais s'arrêter sur des rails ; esquiver les trains ; le contrôleur et son chien qui poursuivent le joueur ; ramasser des pièces ; le hoverboard qui protège d'un seul choc",
    "Pac-Man": "manger des pastilles dans un labyrinthe ; les fantômes qui poursuivent ; la super pastille qui permet de manger les fantômes ; le tunnel qui ramène de l'autre côté",
    "Tetris": "des blocs de formes différentes tombent du haut ; on les empile ; une ligne complète disparaît ; quand la pile touche le haut, c'est perdu ; la longue barre peut faire disparaître jusqu'à quatre lignes d'un coup",
}

EXEMPLE_PLAN = """{"titre": "Le seul qui ne danse pas", "accroche": "Lundi, 8 heures du matin : quatre mille habitants dansent devant la boulangerie. Elle est fermée depuis trois ans.", "regle": "Dans cette ville, tout le monde fait une danse de victoire au moindre succès, sauf Mathéo, qui n'a jamais dansé de sa vie.", "evenements": ["Les habitants dansent pour tout et n'importe quoi ; le maire danse douze minutes après avoir ouvert une boîte aux lettres.", "Comme dans Fortnite, une tempête fait rétrécir la zone sûre vers la mairie ; les habitants s'arrêtent pour danser à chaque étape et sont éliminés.", "Comme dans Subway Surfers, le contrôleur et son chien poursuivent tout le monde sur les rails ; ceux qui esquivent un train dansent et se font rattraper."], "chute": "Mathéo gagne la Victoire Royale parce qu'il ne s'est jamais arrêté pour danser.", "phrase_finale": "Mathéo file vers la boulangerie. Elle est toujours fermée."}"""

EXEMPLE_HISTOIRE = """Lundi, 8 heures du matin : quatre mille habitants dansent devant la boulangerie. Elle est fermée depuis trois ans. Dans cette ville, tout le monde fait une danse de victoire au moindre succès, sauf Mathéo, qui n'a jamais dansé de sa vie. Les gens dansent quand ils retrouvent leurs clés. Le maire, lui, a dansé douze minutes après avoir ouvert une simple boîte aux lettres. Mathéo, pendant ce temps, fait ses courses. Personne ne comprend. Un jour, le maire annonce un grand jeu. Comme dans Fortnite, une tempête s'abat sur la ville. Toutes les cinq minutes, la zone sûre rétrécit, et tout le monde doit courir vers la mairie. Seulement, à chaque étape franchie, les habitants s'arrêtent pour danser. Résultat : la tempête les rattrape et les élimine. Mathéo, lui, avance sans jamais ralentir. À la dernière zone, un nouveau danger surgit. Comme dans Subway Surfers, le contrôleur et son chien sont lâchés sur les rails du tramway. Tous ceux qui esquivent un train célèbrent avec une danse. Le chien adore ça. Il les rattrape un par un. Il ne reste que Mathéo. Il saute par-dessus un wagon, glisse sous un autre, et franchit la porte de la mairie sans le moindre déhanchement. Victoire Royale. La foule hurle : « Danse ! Danse ! Danse ! » Mathéo les regarde, hausse les épaules, et met les mains dans ses poches. Alors, pour la première fois de l'histoire, c'est toute la ville qui danse pour lui. Mathéo file vers la boulangerie. Elle est toujours fermée."""

PROMPT_PLAN = """Tu es le scénariste de CURIOS, une chaîne TikTok française d'histoires loufoques.
Tu prépares le PLAN d'une histoire. Tu n'écris pas l'histoire.

Principe : dans une ville, tout le monde pratique une habitude absurde inspirée d'un jeu vidéo, sauf Mathéo, qui n'a jamais fait cette chose. Et c'est justement parce que Mathéo ne l'a jamais faite qu'il s'en sort mieux que tout le monde à la fin. La chute doit donc découler logiquement de l'habitude.

Jeux imposés pour cette histoire, avec leurs vraies mécaniques (n'en invente aucune autre) :
{{JEUX}}

Règles du plan :
- « regle » : une seule phrase, exactement de la forme : Dans cette ville, tout le monde [action], sauf Mathéo, qui n'a jamais [action]. Les deux actions sont concrètes, précises et opposées. Pas de verbe vague comme « comprendre ».
- « accroche » : 1 ou 2 phrases courtes, drôles et précises, qui montrent la vie absurde de la ville SANS révéler la chute. Elle contient un objet ou un lieu précis (par exemple un canapé, une boulangerie) qui reviendra à la fin.
- « evenements » : exactement 3 événements qui s'enchaînent (chacun est la conséquence du précédent), de plus en plus absurdes. Le premier montre l'habitude de la ville, le deuxième utilise une mécanique du premier jeu, le troisième une mécanique du second jeu.
- « chute » : comment ce que Mathéo n'a jamais fait le sauve ou lui fait tout gagner.
- « phrase_finale » : une dernière phrase courte et drôle qui reprend le même objet ou le même lieu que l'accroche, pour boucler l'histoire.
- Les mécaniques des jeux sont utilisées telles qu'elles sont décrites dans la liste, sans les déformer.
- Rien d'inutile : chaque élément du plan doit servir la chute.
- Chaque événement est UNE scène qu'on peut filmer : un lieu précis, une action visible, un chiffre exagéré (ex. « 173 habitants », « 4 minutes »). Un événement n'utilise qu'un seul jeu, jamais deux à la fois. Chaque événement va plus loin que le précédent.
- Mathéo est un personnage inventé et sympathique : pas de moquerie méchante, pas de harcèlement ni de discrimination.

Exemple de plan (ne réutilise ni ses idées ni ses blagues) :
{{EXEMPLE_PLAN}}

Réponds uniquement avec un objet JSON de ce format :
{"titre": "...", "accroche": "...", "regle": "...", "evenements": ["...", "...", "..."], "chute": "...", "phrase_finale": "..."}"""

PROMPT_ECRIRE = """Tu es l'auteur de CURIOS, une chaîne TikTok française d'histoires loufoques racontées à voix haute.
Écris l'histoire complète à partir du PLAN ci-dessous. Respecte-le strictement.

PLAN :
{{PLAN}}

Règles :
- Ordre : l'accroche du plan, puis la phrase « regle » mot pour mot, puis les 3 événements dans l'ordre, puis la chute, puis la phrase finale.
- N'ajoute aucun personnage, lieu ou événement absent du plan, sauf de petits détails qui resservent plus loin.
- Aucune contradiction : un lieu, un objet ou une personne ne change pas en cours de route, et ce qui est détruit reste détruit.
- Utilise seulement les vraies mécaniques de ces jeux : {{JEUX}}.
- Raconte au présent, comme un conteur drôle à voix haute : rythme, chiffres précis et exagérés, une petite chute comique à la fin de chaque événement.
- Chaque événement : 2 à 3 phrases courtes, avec un chiffre précis et une image drôle qu'on peut filmer (pas de liste de mécaniques).
- Phrases courtes : 25 mots au maximum par phrase, jamais de phrase à rallonge avec des virgules en cascade.
- Si des problèmes sont indiqués plus bas, ils ont priorité sur le plan : corrige l'erreur même si elle vient du plan.
- Nomme clairement les jeux (par exemple « comme dans Fortnite ») pour que le public reconnaisse la référence.
- Longueur : entre 200 et 250 mots, jamais plus de 280, jamais moins de 200.
- Français correct et naturel, sans mot inventé.
- Un seul paragraphe, sans retour à la ligne, guillemets « » pour les dialogues, jamais de guillemets droits.

Exemple de style (ne réutilise ni ses idées ni ses blagues) :
{{EXEMPLE_HISTOIRE}}
{{CORRECTIONS}}
Réponds uniquement avec l'histoire, sans titre ni commentaire."""

PROMPT_CONTROLE = """Tu es un relecteur très exigeant. Cherche activement les défauts de cette histoire. Au moindre doute, réponds ok=false.

PLAN :
{{PLAN}}

HISTOIRE :
{{HISTOIRE}}

Vérifie :
1. Les 3 événements du plan sont tous racontés, dans l'ordre.
2. Aucune contradiction (lieu, objet, temps, personnage ; ce qui est détruit reste détruit).
3. Aucun élément ajouté qui ne sert à rien ou ne resservira pas.
4. La chute découle logiquement de ce que Mathéo n'a jamais fait.
5. Les mécaniques de jeu citées sont réelles et bien utilisées : {{JEUX}}.
6. Le français est correct, sans mot inventé ni phrase absurde sans raison.
Réponds uniquement avec ce JSON : {"ok": true ou false, "problemes": ["problème précis 1", "..."]}"""

PROMPT_NOUVEAUX_JEUX = """Tu es un spécialiste des jeux vidéo populaires.
Propose 10 jeux vidéo EXISTANTS, très connus du grand public, tous publics (PEGI 12 maximum, sans violence graphique), qui ne sont pas dans cette liste :
{{JEUX_EXISTANTS}}

Choisis des jeux variés : anciens, récents, mobile, PC et console. Pas de jeu obscur.
Pour chaque jeu : son nom officiel, puis 3 à 5 mécaniques de gameplay précises, reconnaissables et réellement présentes.
N'invente rien : si tu n'es pas certain d'une mécanique, ne la mets pas.

Réponds uniquement en JSON :
{"jeux": [{"nom": "Nom du jeu", "mecaniques": "mécanique 1 ; mécanique 2 ; mécanique 3"}]}"""

PROMPT_VERIF_JEUX = """Tu es un vérificateur très strict de jeux vidéo.
Voici une liste de jeux avec leurs mécaniques, proposée par une autre IA qui a pu se tromper :
{{LISTE}}

Pour chaque jeu : vérifie qu'il existe vraiment, puis garde UNIQUEMENT les mécaniques dont tu es absolument certain.
Supprime toute mécanique douteuse, approximative ou inventée, et corrige celles qui sont déformées.
Supprime entièrement le jeu s'il n'existe pas ou s'il te reste moins de 3 mécaniques.

Réponds uniquement en JSON, avec le même format :
{"jeux": [{"nom": "Nom du jeu", "mecaniques": "mécanique 1 ; mécanique 2 ; mécanique 3"}]}"""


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


def mots_cles(t):
    return set(re.findall(r"[a-zàâçéèêëîïôûùüÿœ]{5,}", str(t).lower()))


def norm(t):
    return " ".join(t.replace("’", "'").split())


def remplir(prompt, **valeurs):
    for cle, val in valeurs.items():
        prompt = prompt.replace("{{" + cle + "}}", val)
    return prompt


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
_pref = os.environ.get("GEMINI_MODEL", "").strip()   # le modele choisi dans le workflow passe en premier (quota plus large)
candidats = ([_pref] if _pref else []) + [m for m in (gemini + autres)[:10] if m != _pref]
print("Modèles à essayer :", candidats)


def generer(prompt, temperature):
    """Essaie les modèles dans l'ordre et garde en premier celui qui répond."""
    global candidats
    corps = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    for modele in list(candidats):
        try:
            rep = appeler(f"{BASE}/models/{modele}:generateContent", corps)
            parties = rep["candidates"][0]["content"]["parts"]
            texte = "".join(p.get("text", "") for p in parties if not p.get("thought")).strip()
            if not texte:
                raise ValueError("réponse vide")
            candidats = [modele] + [m for m in candidats if m != modele]
            return texte
        except urllib.error.HTTPError as e:
            print("ECHEC", modele, e.code, e.read().decode()[:200])
        except Exception as e:
            print("ECHEC", modele, repr(e)[:300])
    raise SystemExit("Aucun modèle n'a fonctionné (voir les messages ci-dessus).")


# Découverte de jeux : proposés par l'IA, puis revérifiés par une seconde passe stricte.
DECOUVERTS = []
if DECOUVERTE_JEUX:
    try:
        connus = {n.lower() for n in JEUX}
        propose = extraire_json(generer(remplir(PROMPT_NOUVEAUX_JEUX, JEUX_EXISTANTS="\n".join(JEUX)), 0.7))["jeux"]
        propose = [j for j in propose if str(j.get("nom", "")).strip().lower() not in connus]
        verifie = extraire_json(generer(remplir(PROMPT_VERIF_JEUX, LISTE=json.dumps(propose, ensure_ascii=False)), 0.1))["jeux"]
        for j in verifie:
            nom, meca = str(j.get("nom", "")).strip(), str(j.get("mecaniques", "")).strip()
            if nom and nom.lower() not in connus and len(meca.split(";")) >= 3:
                JEUX[nom] = meca
                DECOUVERTS.append(nom)
                connus.add(nom.lower())
        print(f"{len(DECOUVERTS)} jeux ajoutés après vérification :", DECOUVERTS)
    except SystemExit:
        raise
    except Exception as e:
        print("Découverte de jeux impossible :", repr(e)[:200])

# Étape 1 : deux jeux tirés au hasard, puis un PLAN vérifié par le script.
jeux = random.sample(list(JEUX), 2)
jeux_txt = "\n".join(f"- {j} : {JEUX[j]}" for j in jeux)
print("Jeux du jour :", jeux)

plan = None
for tentative in range(ESSAIS):
    try:
        p = extraire_json(generer(remplir(PROMPT_PLAN, JEUX=jeux_txt, EXEMPLE_PLAN=EXEMPLE_PLAN), 1.0))
        regle = norm(p["regle"])
        if not regle.startswith("Dans cette ville, tout le monde ") or ", sauf Mathéo, qui n'a jamais " not in regle:
            raise ValueError("la règle n'a pas la bonne forme : " + regle[:120])
        if len(p["evenements"]) != 3:
            raise ValueError("il faut exactement 3 événements")
        for cle in ("titre", "accroche", "chute", "phrase_finale"):
            if not str(p[cle]).strip():
                raise ValueError("champ vide : " + cle)
        if tentative < ESSAIS - 1 and not mots_cles(p["accroche"]) & mots_cles(p["phrase_finale"]):
            raise ValueError("la phrase finale ne reprend aucun mot de l'accroche")
        plan = p
        break
    except Exception as e:
        print("PLAN refusé :", repr(e)[:300])
if plan is None:
    raise SystemExit("Aucun plan valable après plusieurs essais.")
plan_txt = json.dumps(plan, ensure_ascii=False)

# Étape 2 et 3 : écriture, puis contrôle (script + relecteur IA), jusqu'à 3 essais.
corrections, histoire, mots, problemes = "", "", 0, []
for essai in range(1, ESSAIS + 1):
    histoire = " ".join(
        generer(remplir(PROMPT_ECRIRE, PLAN=plan_txt, JEUX=jeux_txt,
                        EXEMPLE_HISTOIRE=EXEMPLE_HISTOIRE, CORRECTIONS=corrections), 0.8).split()
    )
    mots = len(histoire.split())
    problemes = []
    if not MIN_MOTS <= mots <= MAX_MOTS:
        problemes.append(f"longueur : {mots} mots, il en faut entre 200 et 250")
    if norm(plan["regle"]) not in norm(histoire):
        problemes.append("la phrase « regle » du plan n'est pas reprise mot pour mot")
    if '"' in histoire:
        problemes.append("guillemets droits interdits, utilise « »")
    longues = [x for x in re.split(r"(?<=[.!?])\s+", histoire) if len(x.split()) > MAX_PHRASE]
    if longues:
        problemes.append(f"{len(longues)} phrase(s) de plus de {MAX_PHRASE} mots, à couper (ex. « {longues[0][:70]}… »)")
    if not problemes and os.environ.get("CONTROLE_IA", "oui") != "non":
        try:
            verdict = extraire_json(generer(remplir(PROMPT_CONTROLE, PLAN=plan_txt, HISTOIRE=histoire, JEUX=jeux_txt), 0.2))
            if verdict.get("ok") is not True:
                problemes = [str(x) for x in verdict.get("problemes") or ["défaut non précisé"]]
        except SystemExit:
            raise
        except Exception as e:
            print("CONTROLE IA ignoré :", repr(e)[:200])
    print(f"Essai {essai} : {mots} mots, problèmes : {problemes or 'aucun'}")
    if not problemes:
        break
    corrections = "\nProblèmes de ta version précédente, à corriger absolument :\n- " + "\n- ".join(problemes) + "\n"

date = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")  # un fichier par lancement (heure UTC)
sujet = {
    "id": date + "-001",
    "statut": "propose" if not problemes else "a_relire",
    "titre": plan["titre"],
    "jeux": jeux,
    "jeux_a_verifier": [j for j in jeux if j in DECOUVERTS],  # mécaniques proposées par l'IA, jamais relues par un humain
    "histoire": histoire,
    "mots": mots,
    "duree_estimee_sec": round(mots / 170 * 60),
    "problemes": problemes,
    "plan": plan,
}
chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin, "| statut :", sujet["statut"])

    
