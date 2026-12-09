import json, os, random, re, urllib.request, urllib.error, datetime

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS, MAX_MOTS = 200, 280
ESSAIS = 3
MAX_PHRASE = 30  # au-delà, impossible à dire à voix haute

# Inspirations de STRUCTURE (rythme, escalade, chiffres, boucle).
# Pour en ajouter sans toucher au code : une par ligne dans data/inspirations.txt.
INSPIRATIONS = [
    "Une ville entière suit une habitude absurde, sauf Mathéo ; la chute vient du fait que Mathéo, lui, n'a jamais fait cette chose.",
    "Une règle débile annoncée avec sérieux (une loi, un panneau, un jour férié inventé) que tout le monde applique à la lettre, jusqu'à ce qu'elle se retourne contre celui qui l'a créée.",
    "Un lieu qui revient à chaque scène, des chiffres exagérés qui montent, une escalade où chaque scène dépasse la précédente, et une dernière phrase qui reprend l'image du début avec un chiffre encore plus gros.",
    "La grand-mère de mathéo applique la règle avec un zèle absurde (toujours la première à obéir) ; un rival au prénom (Brice) triche de plus en plus ; la fin boucle sur un petit détail (le chat qui dort, une tasse de café).",
    "Une catastrophe finale (monstre, alien, volcan, invasion) qui met tout le monde dans la même situation ; la foule paralysée par la règle ; Mathéo, seul, agit avec un objet dérisoire.",
]
try:
    INSPIRATIONS += [l.strip() for l in open("data/inspirations.txt", encoding="utf-8") if len(l.strip()) > 20]
except OSError:
    pass

LIEUX = ["une gare", "une piscine municipale", "un supermarché", "une école", "un cinéma", "un aéroport", "une bibliothèque",
         "un stade", "un hôtel", "une pizzeria", "un zoo", "une mairie", "un parc d'attractions", "un garage", "un musée", "une plage"]
OBJETS = ["un panneau lumineux", "une horloge cassée", "un ascenseur", "une machine à café", "un mégaphone", "un chariot",
          "une porte tournante", "un distributeur de billets", "un ballon géant", "un tapis roulant", "une sirène", "un canapé"]

EXEMPLE_PLAN = """{"titre": "La ville qui danse", "accroche": "Dans cette ville, dès qu'une musique passe, tout le monde danse. Ce matin, Mamie Renée a renversé son café en twistant derrière son comptoir. Personne n'a trouvé ça bizarre.", "regle": "Dans cette ville, tout le monde danse dès qu'une musique passe, sauf moi, qui n'ai jamais su danser.", "evenements": ["Léa, 8 ans, était en pleine partie de son jeu vidéo préféré quand la musique du supermarché s'est déclenchée ; elle a lâché la manette pour twerker et perdu sa partie, 3 200 points envolés.", "Pour les 100 ans de la ville, le maire faisait son discours sur la place ; la sono a lancé la musique et il a dansé avec les 3 000 habitants présents, abandonnant son gâteau d'anniversaire.", "Un monstre géant à antenne musicale débarque et joue une musique assourdissante ; les 8 000 habitants se mettent à danser sur place, incapables de bouger, même les tanks de l'armée dansent."], "chute": "Moi, je ne danse pas. Je sors mon vieux lance-roquettes et je tire. Grosse explosion : le monstre explose, la ville est rasée, tout le monde est propulsé en l'air. Mais Mamie Renée est vivante.", "phrase_finale": "Le café de Mamie Renée est froid, mais au moins plus personne ne danse."}"""

EXEMPLE_HISTOIRE = """Dans cette ville, dès qu'une musique passe, tout le monde danse. Ce matin, Mamie Renée a renversé son café en twistant derrière son comptoir. Personne n'a trouvé ça bizarre. Dans cette ville, tout le monde danse dès qu'une musique passe, sauf moi, qui n'ai jamais su danser. Premier problème : Léa, 8 ans, était en pleine partie de son jeu vidéo préféré quand la musique du supermarché s'est déclenchée. Elle a lâché la manette pour twerker au milieu du salon. Elle a perdu. 3 200 points envolés. Personne ne l'a plainte. Deuxième problème : pour les 100 ans de la ville, le maire faisait son discours sur la place. La sono a lancé la musique. Le maire a arrêté son discours au milieu d'une phrase et il a dansé. Les 3 000 habitants présents ont dansé avec lui. Le gâteau d'anniversaire, tout le monde s'en fichait. Troisième problème : un monstre géant à antenne musicale a débarqué. Il joue une musique assourdissante. Les 8 000 habitants se mettent à danser sur place, incapables de bouger. Les tanks de l'armée dansent aussi. Moi, je ne danse pas. Alors je sors mon vieux lance-roquettes et je tire. Grosse explosion. Le monstre est mort, la ville est rasée, tout le monde est propulsé en l'air. Mais Mamie Renée est vivante. Le café de Mamie Renée est froid, mais au moins plus personne ne danse."""

PROMPT_PLAN = """Tu es le scénariste de CURIOS, une chaîne TikTok française d'histoires loufoques.

Tu prépares le PLAN d'une histoire courte (200 à 280 mots). Tu n'écris pas l'histoire.

FORMAT UNIQUE : la ville à règle absurde.
Une ville entière suit une habitude absurde et quotidienne. Tout le monde la respecte, sauf Mathéo (le narrateur, qui dit « je » et qui n'a jamais fait cette chose). En pleine crise (monstre, alien, catastrophe, envahisseur), cette habitude paralyse tout le monde… sauf Mathéo, qui sauve la ville justement parce qu'il ne fait pas ce que les autres font.

Structure imposée :
1. « accroche » (2 à 3 phrases) : commence idéalement par « Dans cette ville, tout le monde [règle absurde] ». Montre ensuite la règle à l'œuvre dans une scène concrète avec un personnage secondaire nommé (Mamie Renée, Léa, le maire, un voisin…). Contient un objet ou un détail précis qui reviendra dans la phrase finale.
2. « regle » (1 phrase, exactement) : « Dans cette ville, tout le monde [action absurde], sauf moi, qui n'ai jamais [même action]. »
3. « evenements » : exactement 3 événements, en escalade.
   - Événement 1 : un autre personnage secondaire applique la règle dans une scène du quotidien, drôle, avec un chiffre exagéré.
   - Événement 2 : un troisième personnage applique la règle dans un moment crucial (discours, mariage, examen, repas de famille…), encore plus absurde.
   - Événement 3 : une menace arrive (monstre géant, alien, catastrophe, envahisseur). Tout le monde se met à appliquer la règle et se retrouve paralysé, sauf Mathéo.
4. « chute » : Mathéo agit et sauve la ville avec un moyen simple mais épique (objet du décor, arme rouillée, compétence lambda). Résultat excessif (ville rasée, explosion, tout le monde propulsé en l'air) + un petit détail comique (Mamie Renée est vivante, un chat s'en fiche, etc.).
5. « phrase_finale » (1 phrase) : courte, drôle, reprend l'objet ou le détail de l'accroche pour boucler.

Contraintes :
- Narration : à la première personne (« je »). Mathéo n'est nommé qu'une fois au maximum, et jamais dans « regle ».
- La règle de la ville est appliquée par TOUS les autres personnages, JAMAIS par Mathéo (c'est ce qui le sauve).
- Chaque scène est UNE scène qu'on peut filmer : un lieu précis, une action visible, un chiffre exagéré (ex. « 3 000 habitants », « 4 minutes », « 8 000 personnes »).
- Chaque scène va plus loin que la précédente (escalade).
- Pas de méchanceté gratuite, pas de moquerie, pas de discrimination. Mathéo est sympathique.
- Aucun personnage, lieu ou objet ne change de rôle en cours de route.
- Un seul nom de ville, une seule règle, un seul objet récurrent.
- Chaque détail (personnage, objet, chiffre) doit servir la chute ou la phrase finale.

Inspiration de structure du jour (rythme, escalade, chiffres, boucle) — à suivre dans l'ESPRIT, jamais dans les idées ni les blagues :
- {{INSPIRATION}}

Contexte du jour (à réutiliser librement, pas une obligation) :
- lieu : {{LIEU}}
- objet récurrent : {{OBJET}}

Histoires déjà faites (n'en reprends ni le lieu, ni le gag, ni la chute) :
{{DEJA}}

Exemple de plan, pour la qualité attendue (ne réutilise ni ses idées, ni ses blagues, ni ses personnages) :
{{EXEMPLE_PLAN}}

Réponds uniquement avec un objet JSON de ce format :
{"titre": "...", "accroche": "...", "regle": "...", "evenements": ["...", "...", "..."], "chute": "...", "phrase_finale": "..."}"""

PROMPT_ECRIRE = """Tu es l'auteur de CURIOS, une chaîne TikTok française d'histoires loufoques racontées à voix haute.

Écris l'histoire complète à partir du PLAN ci-dessous. Respecte-le strictement.

PLAN :
{{PLAN}}

Règles :
- Ordre : l'accroche, puis la phrase « regle » mot pour mot, puis les 3 événements dans l'ordre, puis la chute, puis la phrase finale.
- N'ajoute aucun personnage, lieu ou événement absent du plan, sauf de petits détails qui resservent plus loin.
- Aucune contradiction : un lieu, un objet, un personnage ne change pas en cours de route ; ce qui est détruit reste détruit.
- Raconte au présent, à la PREMIÈRE PERSONNE (« je », Mathéo), comme un ami drôle qui raconte à voix haute : rythme, chiffres précis et exagérés, une petite pointe comique à la fin de chaque scène.
- Chaque événement : 2 à 3 phrases courtes, avec un chiffre précis et une image drôle qu'on peut filmer.
- Phrases courtes : 25 mots maximum par phrase, jamais de phrase à rallonge avec des virgules en cascade.
- Nomme clairement les personnages secondaires (Mamie Renée, Léa, le maire…) et donne-leur un petit détail comique.
- Mathéo ne fait JAMAIS la chose de la règle (c'est ce qui le sauve).
- Longueur : entre 200 et 270 mots, jamais plus de 280, jamais moins de 200.
- Français correct et naturel, sans mot inventé.
- Un seul paragraphe, sans retour à la ligne, guillemets « » pour les dialogues, jamais de guillemets droits.
- Si des problèmes sont indiqués plus bas, ils ont priorité sur le plan : corrige-les même si ça vient du plan.

Exemple de style (ne réutilise ni ses idées, ni ses blagues) :
{{EXEMPLE_HISTOIRE}}
{{CORRECTIONS}}
Réponds uniquement avec l'histoire, sans titre ni commentaire."""

PROMPT_CONTROLE = """Tu es un relecteur très exigeant. Cherche activement les défauts de cette histoire. Au moindre doute, réponds ok=false.

PLAN :
{{PLAN}}

HISTOIRE :
{{HISTOIRE}}

Vérifie :
1. L'accroche, la règle, les 3 événements, la chute et la phrase finale du plan sont tous racontés, dans l'ordre.
2. La phrase « regle » est reprise mot pour mot.
3. Aucune contradiction (lieu, objet, temps, personnage ; ce qui est détruit reste détruit).
4. Les 3 événements vont bien en escalade (de plus en plus absurde).
5. Mathéo ne fait JAMAIS la chose de la règle : c'est ce qui le sauve.
6. La chute découle logiquement de la situation.
7. Le français est correct, sans mot inventé ni phrase absurde sans raison.
Réponds uniquement avec ce JSON : {"ok": true ou false, "problemes": ["problème précis 1", "..."]}"""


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
_pref = os.environ.get("GEMINI_MODEL", "").strip()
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


# Historique : on évite de refaire le même lieu, le même gag, la même chute.
import glob as _glob
deja = []
for _f in sorted(_glob.glob("data/sujet_*.json"))[-12:]:
    try:
        _o = json.load(open(_f, encoding="utf-8"))
        deja.append(f"- {_o.get('titre', '')} : {str(_o.get('plan', {}).get('accroche', ''))[:110]}")
    except Exception:
        pass

inspi = random.choice(INSPIRATIONS)
lieu, objet = random.choice(LIEUX), random.choice(OBJETS)
print("Lieu :", lieu, "| objet :", objet)
print("Inspiration :", inspi[:90], "…")

# Étape 1 : PLAN vérifié par le script.
plan = None
for tentative in range(ESSAIS):
    try:
        p = extraire_json(generer(remplir(
            PROMPT_PLAN,
            EXEMPLE_PLAN=EXEMPLE_PLAN,
            LIEU=lieu,
            OBJET=objet,
            INSPIRATION=inspi,
            DEJA="\n".join(deja) or "(aucune)",
        ), 1.0))
        regle = norm(p["regle"])
        if not regle.startswith("Dans cette ville, tout le monde ") or ", sauf moi, qui n'ai jamais " not in regle:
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
        generer(remplir(
            PROMPT_ECRIRE,
            PLAN=plan_txt,
            EXEMPLE_HISTOIRE=EXEMPLE_HISTOIRE,
            CORRECTIONS=corrections,
        ), 0.8).split()
    )
    mots = len(histoire.split())
    problemes = []
    if not MIN_MOTS <= mots <= MAX_MOTS:
        problemes.append(f"longueur : {mots} mots, il en faut entre 200 et 280")
    if norm(plan["regle"]) not in norm(histoire):
        problemes.append("la phrase « regle » du plan n'est pas reprise mot pour mot")
    if '"' in histoire:
        problemes.append("guillemets droits interdits, utilise « »")
    longues = [x for x in re.split(r"(?<=[.!?])\s+", histoire) if len(x.split()) > MAX_PHRASE]
    if longues:
        problemes.append(f"{len(longues)} phrase(s) de plus de {MAX_PHRASE} mots, à couper (ex. « {longues[0][:70]}… »)")
    if not problemes and os.environ.get("CONTROLE_IA", "oui") != "non":
        try:
            verdict = extraire_json(generer(remplir(
                PROMPT_CONTROLE, PLAN=plan_txt, HISTOIRE=histoire
            ), 0.2))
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
    "format": "ville_regle",
    "histoire": histoire,
    "mots": mots,
    "duree_estimee_sec": round(mots / 170 * 60),
    "problemes": problemes,
    "plan": plan,
    "inspiration": inspi,
    "lieu": lieu,
    "objet": objet,
}
chemin = f"data/sujet_{date}.json"
os.makedirs("data", exist_ok=True)
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin, "| statut :", sujet["statut"])
