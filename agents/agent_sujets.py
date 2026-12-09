import datetime
import glob
import json
import os
import random
import re
import urllib.error
import urllib.request

CLE = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
MIN_MOTS, MAX_MOTS = 200, 280  # durée estimée à ~170 mots/min à voix haute
ESSAIS = 3
MAX_PHRASE = 26  # phrases courtes pour rester fluide à l'oral

# Règles absurdes de ville : tout le monde suit la règle, sauf Mathéo.
REGLES_VILLE = [
    "tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui reste immobile et ne danse jamais",
    "tout le monde crie « C'EST L'HEURE DU GOÛTER ! » dès qu'une cloche sonne, sauf Mathéo, qui ne réagit jamais à la cloche",
    "tout le monde fait la sieste sur place dès que le ciel devient gris, sauf Mathéo, qui ne s'endort jamais",
    "tout le monde applaudit pendant dix secondes dès qu'une porte grince, sauf Mathéo, qui n'applaudit jamais",
    "tout le monde échange son chapeau ou son sac avec son voisin dès qu'un klaxon retentit, sauf Mathéo, qui garde toujours ses affaires",
    "tout le monde recule de trois pas dès qu'un téléphone vibre, sauf Mathéo, qui ne recule jamais",
    "tout le monde salue comme un soldat dès qu'un pigeon décolle, sauf Mathéo, qui ne fait jamais le salut",
    "tout le monde s'accroupit dès qu'un éternuement résonne, sauf Mathéo, qui reste toujours debout",
]

# Personnages secondaires récurrents pour illustrer la règle dès le début.
PERSONNAGES = [
    "mamie qui prépare le café",
    "Léa concentrée sur son téléphone",
    "le maire en plein discours officiel",
    "le boulanger avec sa fournée de croissants",
    "l'arbitre au bord du terrain",
    "le facteur avec sa sacoche pleine",
]

# Escalades finales (menace, chaos ou retournement absurde) pour faire monter la tension avant la chute.
ESCALADES = [
    "un monstre géant débarque avec une énorme enceinte qui diffuse le déclencheur en boucle",
    "un camion-citerne fou fonce droit vers la place centrale en déclenchant la règle à chaque mètre",
    "une alarme géante s'emballe sur la mairie et met toute la ville en boucle",
    "un robot géant déréglé attaque le quartier en activant la règle encore et encore",
]

# Inspirations de rythme, d'escalade et de chute (jamais copiées mot pour mot).
INSPIRATIONS = [
    "Enchaîner 2 ou 3 scènes courtes où des personnages secondaires se font piéger par la règle au pire moment, puis faire monter la menace, et laisser Mathéo casser la règle avec un truc complètement disproportionné ou malin.",
    "Installer la règle dès l'accroche, montrer un gag concret avec un proche (mamie, Léa, le maire), ajouter un chiffre précis, faire péter la situation avec une menace absurde, puis conclure sur un détail rassurant ou drôle.",
    "Rythme rapide de format court : chaque scène relance le déclencheur de la règle, la situation devient incontrôlable pour tout le monde sauf Mathéo, et la chute boucle sur un personnage du début.",
]

LIEUX = [
    "la place du marché", "la gare centrale", "la boulangerie du coin", "le parc municipal",
    "le gymnase", "la rue principale", "le port", "la mairie",
]
OBJETS = [
    "une cafetière", "un mégaphone", "une enceinte portable", "un chariot",
    "une horloge", "un talkie-walkie", "un panneau d'affichage", "un lance-roquettes en mousse",
]

EXEMPLE_PLAN = """{"titre": "La musique de trop", "accroche": "Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui reste immobile et ne danse jamais.", "regle": "Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui reste immobile et ne danse jamais.", "evenements": ["Mamie prépare le café, la musique démarre d'un coup, elle se met à danser et renverse trois tasses brûlantes sur le comptoir.", "Léa joue tranquillement sur son téléphone, la musique repart, elle lâche tout en dansant et perd sa partie à la dernière seconde, pendant que le maire danse en plein discours.", "Un monstre géant arrive au milieu de la ville avec une enceinte énorme qui passe de la musique à fond, personne ne peut l'arrêter parce que tout le monde danse."], "chute": "Mathéo, lui, ne danse pas : il sort son supra lance-roquettes, tire une explosion monstrueuse qui détruit le monstre et abîme une bonne partie de la ville, tout le monde vole en l'air.", "phrase_finale": "Tout est cassé autour de la cafetière, mais au moins mamie est vivante."}"""

EXEMPLE_HISTOIRE = """Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui reste immobile et ne danse jamais. Dès que le premier son sort, personne ne contrôle plus rien. Mamie prépare le café, la musique démarre d'un coup, elle se met à danser et renverse tout le café sur la table. Deux minutes plus tard, Léa est à fond sur sa partie, la musique se relance, elle bouge dans tous les sens et perd bêtement. Juste à côté, le maire fait un discours sérieux devant quarante habitants, la musique repart et tout le monde danse au milieu de la place. Moi, Mathéo, je regarde ça sans bouger d'un millimètre. Puis un monstre géant débarque avec une enceinte colossale qui crache de la musique non-stop. Personne ne peut le vaincre parce que la ville entière danse. Sauf moi. Je sors mon supra lance-roquettes et je tire un coup énorme. L'explosion fait trembler le sol, propulse tout le monde en l'air et pulvérise le monstre, même si la ville en prend un sacré coup. La poussière retombe près de la cafetière, et au moins mamie est vivante."""

PROMPT_PLAN = """Tu es le scénariste d'une chaîne TikTok française d'histoires courtes, absurdes et drôles.
Tu prépares uniquement le PLAN d'une histoire. Tu n'écris pas encore l'histoire complète.

Règles de narration :
- L'histoire commence toujours par « Dans cette ville, ... » et met en scène le héros Mathéo (« je », « moi »), qui ne suit PAS la règle absurde de la ville.
- Utilise des personnages secondaires concrets (par exemple mamie, Léa, le maire) pour montrer dès le début comment la règle fait rater des actions simples ou ridicules.
- Aucune référence aux jeux vidéo : uniquement des situations du quotidien, des personnages, des gags visuels et une escalade absurde.

Données du jour :
- Règle imposée : {{REGLE_VILLE}}
- Lieu : {{LIEU}} | Objet : {{OBJET}}
- Personnages suggérés : {{PERSOS}}
- Idée d'escalade : {{ESCALADE}}
- Inspiration de rythme : {{INSPIRATION}}
- Déjà faits (à éviter) : {{DEJA}}

Contraintes du plan :
- « accroche » : commence exactement par « Dans cette ville, » et pose la règle absurde + le fait que Mathéo ne la suit pas.
- « regle » : reprend exactement la même phrase que l'accroche.
- « evenements » : exactement 3 événements qui s'enchaînent en montant en intensité (1 : gag avec un premier personnage ; 2 : autre personnage ou situation ridiculisée par la règle ; 3 : escalade / menace / chaos total).
- « chute » : Mathéo agit parce qu'il n'est pas bloqué par la règle, avec un geste absurde ou démesuré qui règle la menace mais crée un gros chaos.
- « phrase_finale » : une chute courte et drôle qui reboucle ou rassure sur un détail concret.

Exemple de plan (ne copie pas ses gags, garde le niveau d'absurde et de rythme) :
{{EXEMPLE_PLAN}}

Réponds uniquement avec un objet JSON valide :
{"titre": "...", "accroche": "...", "regle": "...", "evenements": ["...", "...", "..."], "chute": "...", "phrase_finale": "..."}"""

PROMPT_ECRIRE = """Tu es l'auteur d'une chaîne TikTok française d'histoires courtes racontées à voix haute.
Écris l'histoire complète à partir du PLAN ci-dessous, en respectant le style rapide, vivant et absurde.

PLAN :
{{PLAN}}

Règles strictes :
- L'histoire commence par « Dans cette ville, » et reprend la phrase « regle » mot pour mot au début.
- Suit l'ordre du plan : accroche / règle, les 3 événements, la chute, puis la phrase finale.
- Raconte au présent, à la première personne (« je » = Mathéo), comme un pote qui raconte un truc fou à voix haute.
- Phrases courtes et percutantes (26 mots maximum par phrase), chiffres précis quand ça aide le gag.
- Aucune référence aux jeux vidéo.
- Longueur impérative : entre 200 et 280 mots (vise idéalement 225-255 mots).
- Un seul paragraphe, sans retour à la ligne.
- Utilise uniquement les guillemets « » (jamais de guillemets droits ").

Exemple de style (ne réutilise pas les mêmes gags) :
{{EXEMPLE_HISTOIRE}}
{{CORRECTIONS}}
Réponds uniquement avec l'histoire, sans titre ni commentaire."""

PROMPT_CONTROLE = """Tu es un relecteur strict. Vérifie si cette histoire respecte le plan et le format demandé.

PLAN :
{{PLAN}}

HISTOIRE :
{{HISTOIRE}}

Vérifie :
1. L'histoire commence par « Dans cette ville, » et la règle absurde est claire.
2. Les 3 événements du plan sont bien racontés dans l'ordre avec une vraie escalade.
3. Mathéo ne subit pas la règle comme les autres et déclenche la chute.
4. Aucune référence aux jeux vidéo, français naturel, pas de contradiction grossière.

Réponds uniquement avec ce JSON : {"ok": true ou false, "problemes": ["..."]}"""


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


def norm(t):
    return " ".join(str(t).replace("’", "'").split())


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
    raise SystemExit("Aucun modèle n'a fonctionné.")


deja = []
for _f in sorted(glob.glob("data/sujet_*.json"))[-12:]:
    try:
        _o = json.load(open(_f, encoding="utf-8"))
        deja.append(f"- {_o.get('titre', '')} : {str(_o.get('plan', {}).get('accroche', ''))[:110]}")
    except Exception:
        pass

regle_ville = random.choice(REGLES_VILLE)
lieu = random.choice(LIEUX)
objet = random.choice(OBJETS)
persos = ", ".join(random.sample(PERSONNAGES, 3))
escalade = random.choice(ESCALADES)
inspiration = random.choice(INSPIRATIONS)

plan = None
for tentative in range(ESSAIS):
    try:
        p = extraire_json(
            generer(
                remplir(
                    PROMPT_PLAN,
                    REGLE_VILLE=regle_ville,
                    LIEU=lieu,
                    OBJET=objet,
                    PERSOS=persos,
                    ESCALADE=escalade,
                    INSPIRATION=inspiration,
                    DEJA="\n".join(deja) or "(aucune)",
                    EXEMPLE_PLAN=EXEMPLE_PLAN,
                ),
                1.0,
            )
        )
        if not norm(p.get("accroche", "")).startswith("Dans cette ville,"):
            raise ValueError("l'accroche doit commencer par « Dans cette ville, »")
        if len(p.get("evenements", [])) != 3:
            raise ValueError("il faut exactement 3 événements")
        for cle in ("titre", "accroche", "regle", "chute", "phrase_finale"):
            if not str(p.get(cle, "")).strip():
                raise ValueError("champ vide : " + cle)
        plan = p
        break
    except Exception as e:
        print("PLAN refusé :", repr(e)[:300])

if plan is None:
    raise SystemExit("Aucun plan valable après plusieurs essais.")

plan_txt = json.dumps(plan, ensure_ascii=False)

corrections, histoire, mots, problemes = "", "", 0, []
for essai in range(1, ESSAIS + 1):
    histoire = " ".join(
        generer(
            remplir(
                PROMPT_ECRIRE,
                PLAN=plan_txt,
                EXEMPLE_HISTOIRE=EXEMPLE_HISTOIRE,
                CORRECTIONS=corrections,
            ),
            0.8,
        ).split()
    )
    mots = len(histoire.split())
    problemes = []
    if not norm(histoire).startswith("Dans cette ville,"):
        problemes.append("l'histoire doit commencer par « Dans cette ville, »")
    if not (MIN_MOTS <= mots <= MAX_MOTS):
        problemes.append(f"longueur : {mots} mots, il en faut entre {MIN_MOTS} et {MAX_MOTS}")
    if norm(plan["regle"]) not in norm(histoire):
        problemes.append("la phrase « regle » du plan n'est pas reprise mot pour mot")
    if '"' in histoire:
        problemes.append("guillemets droits interdits, utilise « »")
    longues = [x for x in re.split(r"(?<=[.!?])\s+", histoire) if len(x.split()) > MAX_PHRASE]
    if longues:
        problemes.append(f"{len(longues)} phrase(s) de plus de {MAX_PHRASE} mots à raccourcir")

    if not problemes and os.environ.get("CONTROLE_IA", "oui") != "non":
        try:
            verdict = extraire_json(
                generer(remplir(PROMPT_CONTROLE, PLAN=plan_txt, HISTOIRE=histoire), 0.2)
            )
            if verdict.get("ok") is not True:
                problemes = [str(x) for x in verdict.get("problemes") or ["défaut non précisé"]]
        except SystemExit:
            raise
        except Exception as e:
            print("CONTROLE IA ignoré :", repr(e)[:200])

    print(f"Essai {essai} : {mots} mots, problèmes : {problemes or 'aucun'}")
    if not problemes:
        break
    corrections = "\nProblèmes à corriger absolument :\n- " + "\n- ".join(problemes) + "\n"

date = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
sujet = {
    "id": date + "-001",
    "statut": "propose" if not problemes else "a_relire",
    "titre": plan["titre"],
    "regle_ville": regle_ville,
    "lieu": lieu,
    "objet": objet,
    "histoire": histoire,
    "mots": mots,
    "duree_estimee_sec": round(mots / 170 * 60),
    "problemes": problemes,
    "plan": plan,
}
os.makedirs("data", exist_ok=True)
chemin = f"data/sujet_{date}.json"
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(sujet, f, ensure_ascii=False, indent=2)
print("Sujet écrit :", chemin, "| statut :", sujet["statut"])
