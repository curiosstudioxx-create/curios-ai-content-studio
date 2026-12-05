# Agent Conformite : regarde la video et signale les risques (plagiat, droits, contenu interdit).
# Il REDUIT le risque, il ne garantit PAS la legalite. La decision finale est celle de l'humain.
import base64, glob, json, os, subprocess, sys, urllib.request

CLE = os.environ.get("GEMINI_API_KEY", "")
MODELES = [os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"), "gemini-2.0-flash"]
OUT = "output"
PROMPT = """Tu es un verificateur de conformite pour une video TikTok humoristique generee par IA.
Regarde ces images (extraites de la video) et le texte. Signale UNIQUEMENT ce que tu vois vraiment :
- personnage protege reconnaissable (Pikachu, Mario, etc.), logo ou marque reconnaissable
- vraie personne ou celebrite reconnaissable, ou personne qui semble mineure realiste
- texte lisible copie, filigrane d'un autre service
- contenu violent, haineux, sexuel ou dangereux
Reponds en JSON strict : {"verdict":"ok"|"a_verifier"|"bloquer","problemes":["..."]}
bloquer = personnage/marque/personne reelle clairement reconnaissable ou contenu interdit.
a_verifier = doute. ok = rien vu. Ne devine pas."""


def images(video, n=8):
    for f in glob.glob(OUT + "/_cf_*.jpg"):
        os.remove(f)
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", video], capture_output=True, text=True).stdout or 0)
    res = []
    for i in range(n):
        p = f"{OUT}/_cf_{i}.jpg"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * (i + .5) / n:.2f}", "-i", video,
            "-frames:v", "1", "-vf", "scale=360:-2", p])
        if os.path.exists(p):
            res.append(base64.b64encode(open(p, "rb").read()).decode())
            os.remove(p)
    return res


def appeler(texte, imgs):
    parts = [{"text": texte}] + [{"inline_data": {"mime_type": "image/jpeg", "data": b}} for b in imgs]
    corps = json.dumps({"contents": [{"parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0}}).encode()
    for m in MODELES:
        try:
            u = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
            r = urllib.request.Request(u, corps, {"x-goog-api-key": CLE, "Content-Type": "application/json"})
            rep = json.load(urllib.request.urlopen(r, timeout=120))
            return json.loads(rep["candidates"][0]["content"]["parts"][0]["text"])
        except Exception as e:
            print("Conformite:", m, "echec", e)
    return None


def main(appel=appeler):
    videos = [v for v in (OUT + "/curios-final.mp4", OUT + "/curios.mp4") if os.path.exists(v)]
    if not videos:
        print("Conformite: pas de video."); return None
    texte = PROMPT
    try:
        sb = json.load(open("work/storyboard.json"))
        texte += "\n\nTexte de la video :\n" + " ".join(s["narration"] for s in sb["scenes"]) + \
                 "\n\nPersonnage/style : " + sb.get("bible", "")
    except Exception:
        pass
    rep = None
    if CLE or appel is not appeler:
        rep = appel(texte, images(videos[0]))
    if rep is None:
        rep = {"verdict": "a_verifier", "problemes": ["Analyse automatique impossible : verifie toi-meme."]}
    if rep.get("verdict") not in ("ok", "a_verifier", "bloquer"):
        rep["verdict"] = "a_verifier"
    rep["checklist"] = [
        "Activer l'etiquette 'Contenu genere par IA' sur TikTok (obligatoire, contenu realiste).",
        "Mettre dans la description : Voix : Piper TTS (SIWIS, CC BY 4.0).",
        "Aucune musique utilisee (pas de risque de droits musicaux).",
        "Ne pas montrer de mineur realiste ni de vraie personne.",
    ]
    rep["avertissement"] = "Controle automatique = aide, pas garantie legale. Decision finale : l'humain."
    json.dump(rep, open(OUT + "/rapport-conformite.json", "w"), ensure_ascii=False, indent=1)
    print("Conformite:", rep["verdict"], rep["problemes"])
    if rep["verdict"] == "bloquer":
        print("::warning::Conformite : BLOQUER - ne poste pas cette video (voir rapport-conformite.json).")
    return rep


if __name__ == "__main__":
    main()
