"""Director : histoire -> plans. Déterministe, ne modifie JAMAIS le texte."""
import json, pathlib, re, unicodedata

RACINE = pathlib.Path(__file__).resolve().parent.parent
lire = lambda n: json.loads((RACINE / "world" / n).read_text(encoding="utf-8"))
# Premier motif trouvé = action / cadrage du plan
ACTIONS = [("poser", r"\b(pose|depose)"), ("prendre", r"\b(prend|ramasse|saisit|attrape)"),
           ("courir", r"\b(court|courent|courir|fonce|se precipite)"), ("danser", r"\bdans(e|ent)\b"),
           ("sauter", r"\bsaut"), ("lever", r"\b(leve|levent|applaudi|crie)"), ("asseoir", r"\b(assoi|assis)"),
           ("pointer", r"\b(montre|pointe|designe|annonce)"),
           ("marcher", r"\b(arrive|marche|avance|entre|sort|s'approche|part)")]
CADRAGES = [("detail", r"\b(main|carton|burger|cle|lettre)s?\b"), ("large", r"\b(foule|tout le monde|habitants|ville|devant la mairie)\b"),
            ("contre_plongee", r"\b(maire|geant|immense)\b"), ("gros", r"\b(surpris|stupeur|yeux|sourit|visage)"),
            ("rapproche", r"\b(apercoit|regarde|dit|demande|repond|annonce)")]


def plat(t):
    t = unicodedata.normalize("NFD", t.lower().replace("’", "'"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def cite(alias, texte):
    return any(re.search(rf"\b{re.escape(a)}s?\b", texte) for a in alias)


def decouper(histoire):
    return [p for p in re.split(r"(?<=[.!?…])\s+", histoire.strip()) if p]


def diriger(histoire, lieu_defaut="place_mairie", persos_defaut=("matheo",)):
    ville, persos = lire("city.json"), lire("characters.json")
    lieu, presents, carton = lieu_defaut, list(persos_defaut), None
    inconnus = [p for p in presents if p not in persos]
    if lieu not in ville["lieux"] or inconnus:
        raise ValueError(f"Lieu ou personnage inconnu : {lieu} {inconnus}")
    plans, alertes = [], []
    for i, seg in enumerate(decouper(histoire)):
        t = plat(seg)
        # Le dernier lieu cité gagne ("de la mairie vers le restaurant")
        trouves = [(m.start(), n) for n, l in ville["lieux"].items() for a in l["alias"]
                   for m in re.finditer(rf"\b{a}s?\b", t)]
        if trouves:
            lieu = max(trouves)[1]
        nommes = [n for n, p in persos.items() if cite(p["alias"], t)]
        presents = nommes or presents  # pronoms : on garde les mêmes
        foule = re.search(r"\b(foule|tout le monde|habitants)\b", t)
        visibles = presents + ([n for n in persos if n.startswith("habitant")] if foule else [])
        action = next((a for a, m in ACTIONS if re.search(m, t)), "parler")
        if action == "parler":
            alertes.append(f"plan {i + 1} : aucune action reconnue")
        cadrage = next((c for c, m in CADRAGES if re.search(m, t)), "moyen")
        if "carton" in t and action == "prendre":
            carton = {"porteur": presents[0]}
        elif action == "poser" and carton and "porteur" in carton:
            carton = {"lieu": lieu}
        elif "carton" in t and carton is None:
            carton = {"lieu": lieu}
        plans.append({"texte": seg, "lieu": lieu, "personnages": list(visibles), "action": action,
                      "cadrage": cadrage, "carton": carton})
    assert " ".join(p["texte"] for p in plans).split() == histoire.split(), "le texte a été modifié"
    return {"histoire_originale": histoire, "plans": plans, "alertes": alertes}
