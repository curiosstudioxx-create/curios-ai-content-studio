"""CURIOS : routeur d'IA 100 % gratuit (Gemini, Groq, OpenRouter) avec gestion des quotas, des pannes et de la puissance.

ask(prompt, tier="normal"|"fort"|"leger", temperature, check=None, json_mode=False) -> texte
  - tier = puissance voulue : "fort" (taches rares/difficiles), "normal" (travail habituel), "leger" (taches simples).
  - Si une reponse est mauvaise (check(texte) renvoie un probleme), on essaie un modele plus puissant.
  - Quota (429), panne (5xx), cle refusee (401/403), modele inconnu (404) : on passe au suivant sans jamais s'arreter.
GARANTIE ANTI-PAIEMENT : OpenRouter n'est appele QUE pour un modele dont l'id finit par ':free' ET dont le prix annonce est 0.
Groq : seulement les modeles de la liste. Gemini : cle gratuite. Aucun credit, abonnement ou palier payant n'est utilise ni demande.
"""
import json, os, re, time, urllib.error, urllib.request

GEMINI_BASE = os.environ.get("GEMINI_BASE", "https://generativelanguage.googleapis.com/v1beta")
GROQ_BASE = os.environ.get("GROQ_BASE", "https://api.groq.com/openai/v1")
OPENROUTER_BASE = os.environ.get("OPENROUTER_BASE", "https://openrouter.ai/api/v1")
CLE = {"gemini": os.environ.get("GEMINI_API_KEY", "").strip(), "groq": os.environ.get("GROQ_API_KEY", "").strip(),
       "openrouter": os.environ.get("OPENROUTER_API_KEY", "").strip()}
GEMINI_LEGER = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-2.5-flash-lite"
ORDRE_TIERS = ("leger", "normal", "fort")
TIMEOUT = 60


class LLMError(Exception):
    pass


# Puissance des modeles (modifiable sans toucher au code : variables LLM_GROQ_FORT="a,b" etc.)
def _liste(nom, defaut):
    v = os.environ.get(nom, "").strip()
    return [x.strip() for x in v.split(",") if x.strip()] if v else defaut


MODELES = {
    "gemini": {"fort": _liste("LLM_GEMINI_FORT", ["gemini-2.5-pro", "gemini-2.5-flash"]),
               "normal": _liste("LLM_GEMINI_NORMAL", [GEMINI_LEGER, "gemini-2.5-flash"]),
               "leger": _liste("LLM_GEMINI_LEGER", [GEMINI_LEGER, "gemini-2.0-flash"])},
    "groq": {"fort": _liste("LLM_GROQ_FORT", ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"]),
             "normal": _liste("LLM_GROQ_NORMAL", ["llama-3.3-70b-versatile", "openai/gpt-oss-20b"]),
             "leger": _liste("LLM_GROQ_LEGER", ["llama-3.1-8b-instant", "openai/gpt-oss-20b"])},
}
# Ordre des fournisseurs par tier : le plus adapte d'abord (le gratuit le plus large garde les gros modeles pour le rare).
FOURNISSEURS = {"fort": ("gemini", "groq", "openrouter"), "normal": ("groq", "gemini", "openrouter"),
                "leger": ("groq", "openrouter", "gemini")}
SECOURS = {}          # (fournisseur, modele) -> heure de reprise (quota atteint / panne)
MORTS = set()         # fournisseurs ou modeles inutilisables pour ce run (cle refusee, modele inconnu)
STATS = {}            # "fournisseur/modele" -> [reussites, echecs]
_OR_CACHE = {}


def _http(url, corps=None, entetes=None, methode=None):
    req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                 headers={"Content-Type": "application/json", **(entetes or {})}, method=methode)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def _attente(e, corps_err):
    """Secondes a attendre apres un 429 : Retry-After, sinon 'try again in 7.5s', sinon quota journalier = 6 h."""
    try:
        h = e.headers.get("Retry-After")
        if h and h.replace(".", "").isdigit():
            return min(float(h), 6 * 3600) + 1
    except Exception:
        pass
    m = re.search(r"try again in (?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", corps_err or "")
    if m and (m.group(1) or m.group(2)):
        return int(m.group(1) or 0) * 60 + float(m.group(2) or 0) + 1
    if re.search(r"per day|daily|RPD|TPD|free-models-per-day", corps_err or "", re.I):
        return 6 * 3600
    return 65.0


def _openrouter_modeles(tier):
    """Modeles OpenRouter GRATUITS (id en ':free' ET prix 0), classes par puissance estimee."""
    if "liste" not in _OR_CACHE:
        liste = []
        try:
            for m in _http(f"{OPENROUTER_BASE}/models", entetes={"Authorization": "Bearer " + CLE["openrouter"]}, methode="GET").get("data", []):
                p = m.get("pricing") or {}
                if str(m.get("id", "")).endswith(":free") and float(p.get("prompt", 1) or 0) == 0 and float(p.get("completion", 1) or 0) == 0:
                    liste.append(m["id"])
        except Exception as e:
            print("LLM openrouter : liste des modeles gratuits indisponible :", repr(e)[:120])
        _OR_CACHE["liste"] = liste

    def taille(i):
        n = re.findall(r"(\d+(?:\.\d+)?)b", i.lower())
        return max((float(x) for x in n), default=30.0)
    tri = sorted(_OR_CACHE["liste"], key=taille, reverse=True)
    if tier == "fort":
        return tri[:3]
    if tier == "normal":
        return [i for i in tri if 20 <= taille(i) < 150][:3] or tri[:3]
    return sorted(tri, key=taille)[:3]


def _candidats(tier):
    out = []
    for f in FOURNISSEURS[tier]:
        if not CLE[f] or f in MORTS:
            continue
        for m in (_openrouter_modeles(tier) if f == "openrouter" else MODELES[f][tier]):
            if (f, m) not in MORTS and SECOURS.get((f, m), 0) <= time.time():
                out.append((f, m))
    return out


def _appel(f, m, prompt, temperature, json_mode):
    if f == "gemini":
        cfg = {"temperature": temperature, **({"responseMimeType": "application/json"} if json_mode else {})}
        r = _http(f"{GEMINI_BASE}/models/{m}:generateContent?key={CLE['gemini']}", {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
        return "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"] if not p.get("thought")).strip()
    if f == "openrouter" and not (m.endswith(":free")):
        raise LLMError("modele non gratuit refuse : " + m)           # garde-fou anti-paiement
    base = GROQ_BASE if f == "groq" else OPENROUTER_BASE
    corps = {"model": m, "messages": [{"role": "user", "content": prompt}], "temperature": temperature}
    if json_mode and f == "groq":
        corps["response_format"] = {"type": "json_object"}
    r = _http(f"{base}/chat/completions", corps, {"Authorization": "Bearer " + CLE[f]})
    return (r["choices"][0]["message"].get("content") or "").strip()


def ask(prompt, tier="normal", temperature=0.7, check=None, json_mode=False):
    tiers = ORDRE_TIERS[ORDRE_TIERS.index(tier):]               # si le resultat est insuffisant : tier plus puissant
    dernier = "aucun fournisseur disponible (cles absentes ou quotas atteints)"
    essayes = set()
    for t in tiers:
        for f, m in _candidats(t):
            if f in MORTS or (f, m) in MORTS or (f, m) in essayes:   # deja essaye, ou coupe pendant la boucle (cle refusee, modele inconnu)
                continue
            essayes.add((f, m))
            t0 = time.time()
            try:
                texte = _appel(f, m, prompt, temperature, json_mode)
                if not texte:
                    raise ValueError("reponse vide")
            except urllib.error.HTTPError as e:
                corps_err = ""
                try:
                    corps_err = e.read().decode("utf-8", "ignore")[:300]
                except Exception:
                    pass
                STATS.setdefault(f"{f}/{m}", [0, 0])[1] += 1
                if e.code == 429:
                    SECOURS[(f, m)] = time.time() + _attente(e, corps_err)
                    dernier = f"{f}/{m} : quota atteint"
                elif e.code in (401, 403):
                    MORTS.add(f)
                    dernier = f"{f} : cle refusee ({e.code})"
                elif e.code in (400, 404):
                    MORTS.add((f, m))
                    dernier = f"{f}/{m} : modele indisponible ({e.code}) {corps_err[:80]}"
                else:
                    SECOURS[(f, m)] = time.time() + 60
                    dernier = f"{f}/{m} : erreur {e.code}"
                print("LLM", dernier)
                continue
            except Exception as e:
                STATS.setdefault(f"{f}/{m}", [0, 0])[1] += 1
                SECOURS[(f, m)] = time.time() + 30
                dernier = f"{f}/{m} : {repr(e)[:100]}"
                print("LLM", dernier)
                continue
            if check:
                try:
                    pb = check(texte)
                except Exception as e:
                    pb = repr(e)[:100]
                if pb:
                    STATS.setdefault(f"{f}/{m}", [0, 0])[1] += 1
                    dernier = f"{f}/{m} : resultat insuffisant ({str(pb)[:80]})"
                    print("LLM", dernier, "-> modele suivant / plus puissant")
                    continue
            STATS.setdefault(f"{f}/{m}", [0, 0])[0] += 1
            print(f"LLM [{tier}] {f}/{m} ok ({time.time() - t0:.1f}s)")
            return texte
    raise LLMError("aucun modele n'a donne de resultat : " + dernier)


def resume():
    return {k: {"ok": v[0], "echecs": v[1]} for k, v in STATS.items()}
