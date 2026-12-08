import json, os, random, re, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS, MAX_MOTS = 200, 280  # shortcut: durée estimée à 170 mots/min, à mesurer avec la vraie voix
ESSAIS = 3
MAX_PHRASE = 30  # mots par phrase : au-delà, impossible à dire à voix haute
DECOUVERTE_JEUX = False  # False pour économiser le quota gratuit (2 appels en moins par lancement)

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

EXEMPLE_PLAN = """{"titre": "300 wagons avant minuit", "accroche": "Gare centrale, 6 heures du matin : un panneau géant affiche « 0 / 300 ». Personne ne sait ce qu'il compte. Le chef de gare, lui, a déjà bu sept cafés.", "regle": "On m'a engagé comme aiguilleur avec une seule mission : garer 300 wagons avant minuit, sinon la gare ferme pour toujours.", "evenements": ["Comme dans Tetris, les wagons tombent du ciel par blocs de formes bizarres ; je les empile, mais chaque rangée complète disparaît avec les valises et le compteur recule.", "Comme dans Minecraft, à la tombée de la nuit, 212 zombies marchent vers les quais ; je pose des blocs de pierre pour boucher les tunnels.", "À dix minutes de minuit, je laisse volontairement un trou dans chaque rangée : plus rien ne disparaît et le compteur grimpe."], "chute": "En laissant un trou dans chaque rangée, j'empêche les wagons de disparaître et j'atteins 300 avant minuit.", "phrase_finale": "Le panneau clignote, et le chef de gare en est à son huitième café."}"""

EXEMPLE_HISTOIRE = """Gare centrale, 6 heures du matin : un panneau géant affiche « 0 / 300 ». Personne ne sait ce qu'il compte. Le chef de gare, lui, a déjà bu sept cafés. On m'a engagé comme aiguilleur avec une seule mission : garer 300 wagons avant minuit, sinon la gare ferme pour toujours. Premier problème : les wagons tombent du ciel, comme dans Tetris, par blocs de formes bizarres. Un wagon en L, un wagon en T, un wagon qui ressemble à un point d'interrogation. Je les empile comme je peux. À 9 heures, le panneau affiche « 61 / 300 ». Mais dès qu'une rangée est complète, elle disparaît avec toutes les valises dedans, et le compteur recule : « 48 / 300 ». Le chef de gare pleure dans sa tasse. Deuxième problème : à la tombée de la nuit, comme dans Minecraft, deux cent douze zombies sortent des tunnels et marchent droit vers les quais. Je ne m'énerve pas. Je pose des blocs de pierre, un par un, jusqu'à boucher les tunnels. Les zombies cognent contre le mur toute la soirée. Troisième problème : il reste dix minutes. Alors je fais ce qu'aucun joueur n'ose faire : je laisse un trou dans chaque rangée. Rien ne disparaît, plus rien ne recule, et le compteur grimpe. À minuit pile, le panneau affiche « 300 / 300 ». Les zombies applaudissent sans comprendre. Le panneau clignote, et le chef de gare en est à son huitième café."""

# Formats d'histoire : on en tire un au hasard à chaque fois (la structure change, jamais la recette copiée).
FORMATS = {
    "ville_regle": "Dans une ville, tout le monde pratique une habitude absurde inspirée d'une des références imposées, sauf moi, qui n'ai jamais fait cette chose. C'est justement parce qu'il ne l'a jamais faite qu'il s'en sort mieux que tout le monde à la fin. La chute découle logiquement de l'habitude. « regle » : une seule phrase, exactement de la forme : Dans cette ville, tout le monde [action], sauf moi, qui n'ai jamais [action].",
    "mission_compteur": "Le narrateur (« je ») accepte une mission absurde avec un objectif chiffré (par exemple « 0 / 300 ») affiché sur un panneau ou un écran. Chaque événement est un palier plus dur, avec un nouveau chiffre précis (le compteur monte, recule ou s'emballe). Le narrateur gagne en retournant une règle des références imposées à son avantage. « regle » : une phrase qui annonce la mission et ce qu'on risque.",
    "loi_absurde": "Une autorité (maire, directeur, arbitre) annonce une loi absurde du jour. Chaque événement montre une conséquence de plus en plus énorme, avec des chiffres. Le narrateur applique la loi au pied de la lettre en utilisant une mécanique des références imposées, et la loi se retourne contre l'autorité. « regle » : la phrase qui annonce la loi.",
    "metier_cadence": "Le narrateur (« je ») prend un petit métier absurde avec un geste répétitif qui fait un bruitage (un « HUSS ! », un « CLAC ! ») et une cadence chiffrée (« 176 / 200 » commandes, un chrono de 4 secondes). Une ville entière célèbre quelque chose d'idiot, un client fait une demande de plus en plus bizarre, et le geste répété finit par résoudre le problème. Le bruitage revient dans chaque événement. La chute reboucle sur la fête du début. « regle » : une phrase qui annonce le métier, la cadence à tenir et ce qu'on risque.",
    "trois_essais": "Le narrateur (« je ») tente trois fois la même action du quotidien, avec un compteur par essai (essai 1, 2, 3) : chaque tentative dérape plus que la précédente en utilisant une mécanique différente des références imposées. Au troisième essai, il change de méthode et réussit. « regle » : une phrase qui dit ce que le narrateur veut réussir et pourquoi.",
}
# Univers du quotidien (hors jeux vidéo) : mécaniques réelles et connues de tous, utilisées comme les jeux.
UNIVERS = {
    "un vrai restaurant en plein coup de feu": "les commandes qui s'accumulent sur le rail ; le chef qui crie « chaud devant » ; la plonge qui déborde ; le client qui renvoie son plat ; le dessert qui doit sortir à l'heure",
    "un vrai déménagement": "les cartons qui s'empilent ; le canapé qui ne passe pas dans l'escalier ; le camion qui doit être rendu à l'heure ; les voisins qui regardent ; le carton marqué « divers »",
    "un vrai embouteillage": "les voitures qui avancent d'un mètre ; les klaxons ; le GPS qui change d'itinéraire ; la bande d'arrêt d'urgence ; le péage qui ralentit tout",
    "un vrai concours de talents": "le jury qui note sur dix ; le buzzer rouge qui arrête le candidat ; la finale en direct ; le public qui vote ; la répétition générale ratée",
    "une vraie semaine de rentrée scolaire": "la sonnerie qui rythme tout ; la liste de fournitures ; la cantine ; l'emploi du temps affiché ; l'interrogation surprise",
    "un vrai vol en avion": "l'embarquement par rangées ; le plateau repas ; la ceinture attachée ; les turbulences ; les bagages en cabine qui ne rentrent pas",
    "une vraie fête d'anniversaire": "les bougies qu'on souffle ; le gâteau à partager en parts égales ; les cadeaux empilés ; les invités qui arrivent en retard ; la chanson qu'on chante tous ensemble",
    "un vrai match de foot de quartier": "le penalty ; le carton jaune ; la mi-temps et les oranges ; le ballon qui passe par-dessus le mur ; le sifflet de l'arbitre",
}
# Inspirations de STRUCTURE (rythme, escalade, chiffres, boucle), tirées de vraies vidéos tendance. Jamais d'idées ni de blagues copiées.
# Pour en ajouter sans toucher au code : écris une inspiration par ligne dans data/inspirations.txt.
INSPIRATIONS = [
    "Dans cette ville, la règle absurde (le premier réveillé devient roi) ; le narrateur est nul à ça, mais il gagne grâce à sa seule vraie compétence (dormir en quelques secondes) ; un rival au prénom (Brice) triche de façon de plus en plus extrême ; la fin boucle sur un petit détail (un chat qui ronronne sur la couronne).",
    "Dans cette ville, tout coûte de l'argent (chaque pas coûte un euro) ; le narrateur compte ses dépenses (douze fois en allant au petit-déjeuner), la grand-mère traverse la rue en caddie sur une tyrolienne ; il découvre le secret de la mairie (une tirelire géante) et la ville est libérée ; la fin ramène une nouvelle taxe.",
    "Le narrateur s'entraîne pour un entretien d'embauche avec une compétence débile (emballer des burgers en 4 secondes) ; il emballe tout, même la cravate du patron ; on lui demande s'il sait cuire un burger et il n'en a jamais cuit ; il est embauché et sert 400 personnes en une minute.",
    "Une ville entière suit une habitude absurde, sauf le héros ; un compteur à l'écran grimpe à chaque scène ; la chute vient du fait que le héros, lui, n'a jamais fait cette chose.",
    "Un petit métier avec une cadence chiffrée (176 / 200, chrono de 4 secondes) et un geste répété qui fait toujours le même bruitage ; des clients de plus en plus bizarres ; fin qui reboucle sur la fête du début.",
    "Un lieu qui revient à chaque scène, des chiffres exagérés qui montent, une escalade où chaque scène dépasse la précédente, et une dernière phrase qui reprend l'image du début avec un chiffre encore plus gros.",
    "Une règle débile annoncée avec sérieux (une loi, un panneau, un jour férié inventé) que tout le monde applique à la lettre, jusqu'à ce que la règle se retourne contre celui qui l'a créée.",
]
try:
    INSPIRATIONS += [l.strip() for l in open("data/inspirations.txt", encoding="utf-8") if len(l.strip()) > 20]
except OSError:
    pass

LIEUX = ["une gare", "une piscine municipale", "un supermarché", "une école", "un cinéma", "un aéroport", "une bibliothèque",
         "un stade", "un hôtel", "une pizzeria", "un zoo", "une mairie", "un parc d'attractions", "un garage", "un musée", "une plage"]
OBJETS = ["un panneau lumineux", "une horloge cassée", "un ascenseur", "une machine à café", "un mégaphone", "un chariot",
          "une porte tournante", "un distributeur de billets", "un ballon géant", "un tapis roulant", "une sirène", "un canapé"]

PROMPT_PLAN = """Tu es le scénariste de CURIOS, une chaîne TikTok française d'histoires loufoques.
Tu prépares le PLAN d'une histoire. Tu n'écris pas l'histoire.

Narration : l'histoire est racontée À LA PREMIÈRE PERSONNE par le héros (« je », « moi », « mon voisin », « ma grand-mère »), comme un ami qui raconte sa journée absurde. Le héros est Mathéo ; son prénom n'est dit qu'une fois au plus, jamais dans « regle ». Des personnages secondaires drôles (un voisin, une grand-mère, un chat, un rival avec un prénom) reviennent dans l'histoire, avec un détail du début repris à la fin.

Format de l'histoire du jour : {{FORMAT}}
Imposé pour varier : le lieu principal est {{LIEU}} et un objet récurrent est {{OBJET}} (sans vérité imposée : invente le reste). Chaque histoire doit surprendre : pas de schéma déjà utilisé.
Inspirations de structure (rythme, escalade, chiffres, boucle) : inspire-toi de l'ESPRIT de celle-ci, jamais de ses idées ni de ses blagues :
- {{INSPIRATION}}

Histoires déjà faites (n'en reprends ni le lieu, ni le gag, ni la chute) :
{{DEJA}}

Références imposées pour cette histoire (situations réelles du quotidien, jamais de jeu vidéo), avec leurs vraies mécaniques (n'en invente aucune autre) :
{{JEUX}}

Règles du plan :
- « regle » : voir le format ci-dessus. Concrète et précise, sans verbe vague comme « comprendre ».
- « accroche » : 1 ou 2 phrases courtes, drôles et précises, qui montrent la situation absurde SANS révéler la chute. Elle contient un objet ou un lieu précis (par exemple un canapé, une boulangerie) qui reviendra à la fin.
- « evenements » : exactement 3 événements qui s'enchaînent (chacun est la conséquence du précédent), de plus en plus absurdes. Le premier installe la situation, le deuxième utilise une mécanique de la première référence, le troisième une mécanique de la seconde.
- « chute » : comment le narrateur (Mathéo) s'en sort ou gagne, de façon logique et surprenante.
- « phrase_finale » : une dernière phrase courte et drôle qui reprend le même objet ou le même lieu que l'accroche, pour boucler l'histoire.
- Les mécaniques des jeux sont utilisées telles qu'elles sont décrites dans la liste, sans les déformer.
- Rien d'inutile : chaque élément du plan doit servir la chute.
- Chaque événement est UNE scène qu'on peut filmer : un lieu précis, une action visible, un chiffre exagéré (ex. « 173 habitants », « 4 minutes »). Un événement n'utilise qu'une seule référence, jamais deux à la fois. Chaque événement va plus loin que le précédent.
- Le héros (Mathéo, qui dit « je ») est un personnage inventé et sympathique : pas de moquerie méchante, pas de harcèlement ni de discrimination.

Exemple de plan, seulement pour la qualité attendue (précision, chiffres, logique, boucle finale) : ne réutilise ni ses idées, ni ses blagues, ni son format :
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
- Raconte au présent, À LA PREMIÈRE PERSONNE (« je »), comme un ami drôle qui raconte à voix haute : rythme, chiffres précis et exagérés, une petite chute comique à la fin de chaque événement.
- Chaque événement : 2 à 3 phrases courtes, avec un chiffre précis et une image drôle qu'on peut filmer (pas de liste de mécaniques).
- Phrases courtes : 25 mots au maximum par phrase, jamais de phrase à rallonge avec des virgules en cascade.
- Si des problèmes sont indiqués plus bas, ils ont priorité sur le plan : corrige l'erreur même si elle vient du plan.
- Nomme clairement chaque référence (« comme dans Fortnite » ou « comme dans un vrai restaurant ») pour que le public la reconnaisse.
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
4. La chute découle logiquement de la situation.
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
_SRC = JEUX
if random.random() < float(os.environ.get("PART_QUOTIDIEN", "1")):    # 1 = jamais de jeu vidéo (la liste JEUX n'est plus utilisée par défaut)
    _SRC = UNIVERS
jeux = random.sample(list(_SRC), 2)
jeux_txt = "\n".join(f"- {j} : {_SRC[j]}" for j in jeux)
print("Jeux du jour :", jeux)

import glob as _glob
deja = []
for _f in sorted(_glob.glob("data/sujet_*.json"))[-12:]:
    try:
        _o = json.load(open(_f, encoding="utf-8"))
        deja.append(f"- {_o.get('titre', '')} : {str(_o.get('plan', {}).get('accroche', ''))[:110]}")
    except Exception:
        pass
nom_format = "ville_regle" if random.random() < 0.6 else random.choice(list(FORMATS))   # « Dans cette ville, tout le monde…, sauf moi » : format préféré
lieu, objet = random.choice(LIEUX), random.choice(OBJETS)
print("Format :", nom_format, "| lieu :", lieu, "| objet :", objet)

plan = None
for tentative in range(ESSAIS):
    try:
        p = extraire_json(generer(remplir(PROMPT_PLAN, JEUX=jeux_txt, EXEMPLE_PLAN=EXEMPLE_PLAN, FORMAT=FORMATS[nom_format],
                                          LIEU=lieu, OBJET=objet, INSPIRATION=random.choice(INSPIRATIONS), DEJA="\n".join(deja) or "(aucune)"), 1.0))
        regle = norm(p["regle"])
        if nom_format == "ville_regle":
            if not regle.startswith("Dans cette ville, tout le monde ") or ", sauf moi, qui n'ai jamais " not in regle:
                raise ValueError("la règle n'a pas la bonne forme : " + regle[:120])
        elif len(regle.split()) < 8:    # une loi ou une mission : pas forcément le mot « Mathéo » (c'est l'histoire qui le met en scène)
            raise ValueError("la règle est trop courte : " + regle[:120])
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
    "format": nom_format,
}
chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin, "| statut :", sujet["statut"])


