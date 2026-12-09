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
MAX_PHRASE = 30  # mots par phrase : au-delà, difficile à dire à voix haute d'une traite

# Exemples de l'esprit et du format (l'IA s'en inspire pour inventer ses propres scénarios, jamais de copie).
EXEMPLES_ESPRIT = [
    "Dans cette ville, tout le monde danse dès qu'une musique passe, sauf Mathéo qui ne danse jamais : mamie renverse son café en voulant se servir, Léa perd sa partie à cause d'un twerk au mauvais moment, le maire se met à danser en plein discours avec tout le public, puis un monstre géant arrive avec une enceinte énorme qui diffuse de la musique en boucle ; personne ne peut le battre parce que tout le monde danse sauf Mathéo, qui sort son supra lance-roquettes qui baise des mère, déclenche une explosion gigantesque qui détruit le monstre et la ville... en propulsant tout le monde en l'air,la ville n'existe plus mais au moins mamie est vivante.",
    "Dans cette ville, tout le monde s'arrête net dès qu'un klaxon retentit, sauf Mathéo : la boulangère reste figée avec une pelle à pain en l'air, un livreur bloque tout un carrefour en plein virage, un arbitre siffle puis se fige comme une statue, et quand un camion fou arrive en klaxonnant sans arrêt, pret a ecrase les habitant imobile, Mathéo agit sans être bloqué et retourne la situation avec un geste absurde qui fait un boucan pas possible avant de boucler sur le détail du début.",
    "Dans cette ville, tout le monde crie « C'EST L'HEURE ! » dès qu'une horloge sonne, sauf Mathéo : le voisin pendaant qu'il tend le linge « C'EST L'HEURE ! ». la grand-mère fait tomber ses lunettes dans la soupe « C'EST L'HEURE ! », le maire qui se regarde dans le miroire « C'EST L'HEURE ! », et quand une sirène géante s'emballe sur la place en déclenchant la règle à répétition, Mathéo casse le truc avec une idée disproportionnée et drôle.",
]

EXEMPLE_PLAN = """{"titre": "La musique de trop", "accroche": "Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui ne danse jamais.", "regle": "Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui ne danse jamais.", "evenements": ["Mamie prépare le café, la musique passe d'un coup, elle se met à danser et renverse tout son café sur le comptoir.", "Léa joue tranquillement sur son téléphone, la musique repart, elle perd sa partie parce qu'elle danse au pire moment, et le maire se met à danser en plein discours avec tout le monde.", "Un monstre géant arrive en ville avec une enceinte géante qui passe de la musique non-stop, et personne ne peut le vaincre parce que tout le monde danse."], "chute": "Mathéo, qui ne danse pas, sort son supra lance-roquettes qui baise des mère et tire une explosion monstrueuse qui détruit le monstre et casse une bonne partie de la ville en propulsant tout le monde en l'air.", "phrase_finale": "Tout est en vrac autour du comptoir, mais au moins mamie est vivante."}"""

EXEMPLE_HISTOIRE = """Dans cette ville, tout le monde danse dès qu'une musique démarre, sauf Mathéo, qui ne danse jamais. Dès qu'un son se lance, personne ne peut résister. Mamie prépare le café, la musique passe d'un coup, elle se met à danser et renverse tout le café par terre. Juste après, Léa est à fond sur son jeu préféré, la musique repart, elle twerk en pleine action et perd bêtement la partie. Au même moment, le maire fait un discours devant toute la place, la musique se relance et tout le monde danse avec lui. Moi, Mathéo, je regarde ça sans bouger. Puis un monstre géant débarque avec une enceinte géante qui crache de la musique sans s'arrêter. Personne ne peut le vaincre parce que la ville entière danse. Sauf moi. Je sors mon supra lance-roquettes qui baise des mère et je tire un coup énorme. La grosse explosion casse tout, propulse tout le monde en l'air et met le monstre hors d'état de nuire, même si la ville est bien abîmée. La poussière retombe près du comptoir, et au moins mamie est vivante."""

LIEUX = [
    "une gare", "une piscine municipale", "un supermarché", "une école", "un cinéma", "un aéroport",
    "une bibliothèque", "un stade", "un hôtel", "une pizzeria", "un zoo", "une mairie",
    "un parc d'attractions", "un garage", "un musée", "une plage",
]
OBJETS = [
    "un panneau lumineux", "une horloge cassée", "un ascenseur", "une machine à café",
    "un mégaphone", "un chariot", "une porte tournante", "un distributeur de billets",
    "un ballon géant", "un tapis roulant", "une sirène", "un canapé", "un supra lance-roquettes qui baise des mère"
]

PROMPT_PLAN = """Tu es le scénariste de CURIOS, une chaîne TikTok française d'histoires loufoques.
Tu prépares le PLAN d'une histoire. Tu n'écris pas encore l'histoire complète.

Recette et esprit (inspire-toi de l'esprit, ne copie pas mot pour mot les exemples) :
- Une ville, une règle absurde suivie par tout le monde, et un héros qui casse la règle ou s'en sort grâce à ça : ce héros c'est Mathéo (« je », « moi »), le personnage principal.
- Pour faire comprendre la règle dès le début, tu mets en scène d'autres personnages drôles et concrets (par exemple mamie, Léa, le maire, un voisin, un commerçant...) qui se font piéger par la règle au mauvais moment.
- Puis la situation monte en intensité (une menace, un chaos général, une escalade absurde) et Mathéo agit parce qu'il n'est pas bloqué par la règle, avec un geste démesuré, malin ou explosif, suivi d'une chute drôle et d'une boucle finale.
- Aucune référence aux jeux vidéo : uniquement des situations absurdes, des personnages, des gags concrets et une montée en puissance.

Exemples de l'esprit recherché (ne réutilise ni les mêmes idées ni les mêmes blagues) :
{{EXEMPLES_ESPRIT}}

Contraintes imposées pour varier :
- Lieu de départ : {{LIEU}}
- Objet présent dans la scène : {{OBJET}}

Histoires déjà faites (n'en reprends ni l'idée principale, ni le gag, ni la chute) :
{{DEJA}}

Règles du plan :
- « accroche » : commence obligatoirement par « Dans cette ville, » et pose clairement la règle absurde ainsi que le fait que Mathéo n'y est pas soumis comme les autres.
- « regle » : reprend exactement la même phrase que « accroche ».
- « evenements » : exactement 3 événements qui s'enchaînent en montant d'un cran à chaque fois (gags sur d'autres personnages puis grosse escalade / menace).
- « chute » : comment Mathéo casse la règle ou règle la situation de façon logique par rapport à sa différence, même si ça met du chaos partout.
- « phrase_finale » : une dernière phrase courte et drôle qui reprend un élément/mot de l'accroche ou du début pour boucler.

Exemple de structure JSON attendue :
{{EXEMPLE_PLAN}}

Réponds uniquement avec un objet JSON valide de ce format :
{"titre": "...", "accroche": "...", "regle": "...", "evenements": ["...", "...", "..."], "chute": "...", "phrase_finale": "..."}"""

PROMPT_ECRIRE = """Tu es l'auteur de CURIOS, une chaîne TikTok française d'histoires loufoques racontées à voix haute.
Écris l'histoire complète à partir du PLAN ci-dessous. Respecte-le strictement.

PLAN :
{{PLAN}}

Règles :
- Commence obligatoirement par « Dans cette ville, » et reprends la phrase « regle » du plan mot pour mot au début.
- Respecte l'ordre : accroche / règle, les 3 événements dans l'ordre, la chute, puis la phrase finale.
- Raconte au présent, À LA PREMIÈRE PERSONNE (« je » = Mathéo), comme un ami drôle qui raconte un truc fou à voix haute : rythme vivant, chiffres précis quand ça aide le gag, petite chute comique à la fin des scènes.
- Phrases courtes et fluides à l'oral (30 mots maximum par phrase).
- Aucune référence aux jeux vidéo.
- Si des problèmes sont indiqués plus bas, ils ont priorité absolue.
- Longueur : entre 200 et 280 mots (jamais moins de 200, jamais plus de 280).
- Un seul paragraphe, sans retour à la ligne, guillemets « » pour les dialogues, jamais de guillemets droits ".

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
1. L'histoire commence bien par « Dans cette ville, » et la règle absurde est claire dès le début.
2. Les 3 événements du plan sont tous racontés dans l'ordre, avec une vraie montée en intensité.
3. Mathéo ne subit pas la règle comme les autres et déclenche la chute de façon cohérente avec la règle.
4. Aucune contradiction grossière, aucune référence aux jeux vidéo, français naturel.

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
    return set(re.findall(r"[a-zàâçéèêëîïôûùüÿœ]{5,}", norm(t).lower()))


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


deja = []
for _f in sorted(glob.glob("data/sujet_*.json"))[-12:]:
    try:
        _o = json.load(open(_f, encoding="utf-8"))
        deja.append(f"- {_o.get('titre', '')} : {str(_o.get('plan', {}).get('accroche', ''))[:110]}")
    except Exception:
        pass

lieu, objet = random.choice(LIEUX), random.choice(OBJETS)
exemples_esprit_txt = "\n".join(f"- {ex}" for ex in random.sample(EXEMPLES_ESPRIT, len(EXEMPLES_ESPRIT)))
print("Lieu :", lieu, "| objet :", objet)

plan = None
for tentative in range(ESSAIS):
    try:
        p = extraire_json(
            generer(
                remplir(
                    PROMPT_PLAN,
                    EXEMPLES_ESPRIT=exemples_esprit_txt,
                    EXEMPLE_PLAN=EXEMPLE_PLAN,
                    LIEU=lieu,
                    OBJET=objet,
                    DEJA="\n".join(deja) or "(aucune)",
                ),
                1.0,
            )
        )
        accroche = norm(p.get("accroche", ""))
        regle = norm(p.get("regle", ""))
        if not accroche.startswith("Dans cette ville,"):
            raise ValueError("l'accroche doit commencer par « Dans cette ville, » : " + accroche[:120])
        if not regle:
            raise ValueError("champ regle vide")
        if len(p.get("evenements", [])) != 3:
            raise ValueError("il faut exactement 3 événements")
        for cle in ("titre", "accroche", "chute", "phrase_finale"):
            if not str(p.get(cle, "")).strip():
                raise ValueError("champ vide : " + cle)
        if tentative < ESSAIS - 1 and not (mots_cles(p["accroche"]) & mots_cles(p["phrase_finale"])):
            raise ValueError("la phrase finale ne reprend aucun mot de l'accroche")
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
    histoire_norm = norm(histoire)
    mots = len(histoire_norm.split())
    problemes = []
    if not histoire_norm.startswith("Dans cette ville,"):
        problemes.append("l'histoire doit commencer par « Dans cette ville, »")
    if not (MIN_MOTS <= mots <= MAX_MOTS):
        problemes.append(f"longueur : {mots} mots, il en faut entre {MIN_MOTS} et {MAX_MOTS}")
    if norm(plan["regle"]) not in histoire_norm:
        problemes.append("la phrase « regle » du plan n'est pas reprise mot pour mot")
    if '"' in histoire_norm:
        problemes.append("guillemets droits interdits, utilise « »")
    longues = [x for x in re.split(r"(?<=[.!?])\s+", histoire_norm) if len(x.split()) > MAX_PHRASE]
    if longues:
        problemes.append(
            f"{len(longues)} phrase(s) de plus de {MAX_PHRASE} mots, à couper (ex. « {longues[0][:70]}… »)"
        )
    if not problemes and os.environ.get("CONTROLE_IA", "oui") != "non":
        try:
            verdict = extraire_json(
                generer(remplir(PROMPT_CONTROLE, PLAN=plan_txt, HISTOIRE=histoire_norm), 0.2)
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
    corrections = "\nProblèmes de ta version précédente, à corriger absolument :\n- " + "\n- ".join(problemes) + "\n"

date = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
sujet = {
    "id": date + "-001",
    "statut": "propose" if not problemes else "a_relire",
    "titre": plan["titre"],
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
