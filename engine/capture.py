"""Filme web/ville.html avec Chrome : une capture par image."""
import base64, json, pathlib, subprocess, sys

RACINE = pathlib.Path(__file__).resolve().parent.parent
REPERE = "window.CURIOS={"
TAILLES = {"apercu": (540, 960), "final": (720, 1280), "eevee": (1080, 1920)}


def page_studio(dossier):
    source = RACINE / "web" / "ville.html"
    if not source.exists():
        raise SystemExit("Il manque web/ville.html : ajoute ton fichier de la ville sous ce nom.")
    html = source.read_text(encoding="utf-8")
    if REPERE not in html:
        raise SystemExit(f"web/ville.html ne contient pas « {REPERE} » : le pilote ne sait pas où se brancher.")
    pilote = "\n".join((RACINE / "web" / f).read_text(encoding="utf-8") for f in ("avatars.js", "studio.js", "details.js"))
    sortie = dossier / "studio.html"
    sortie.write_text(html.replace(REPERE, pilote + "\n" + REPERE, 1), encoding="utf-8")
    return sortie


def filmer(plans, qualite):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright==1.55.0"], check=True)
        from playwright.sync_api import sync_playwright
    lire = lambda n: json.loads((RACINE / "world" / n).read_text(encoding="utf-8"))
    ville, persos = lire("city.json"), lire("characters.json")
    dossier = RACINE / "output" / "curios3d"
    images = dossier / "images"
    images.mkdir(parents=True, exist_ok=True)
    for f in images.glob("*.png"):
        f.unlink()
    largeur, hauteur = TAILLES[qualite]
    with sync_playwright() as p:
        options = dict(args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        try:  # Chrome est déjà installé sur les machines GitHub
            navigateur = p.chromium.launch(channel="chrome", **options)
        except Exception:
            navigateur = p.chromium.launch(**options)
        page = navigateur.new_page(viewport={"width": largeur, "height": hauteur})
        erreurs = []
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(page_studio(dossier).as_uri(), timeout=300000)
        try:
            page.wait_for_function("window.STUDIO", timeout=300000)
        except Exception:
            raise SystemExit("La ville n'a pas démarré : " + " | ".join(erreurs))
        modeles = sorted(RACINE.glob("web/**/*.glb"))  # tes personnages
        for f in modeles:
            page.evaluate("([n,d]) => AVATARS.charger(n,d)", [f.stem, base64.b64encode(f.read_bytes()).decode()])
        print(f"{len(modeles)} personnage(s) 3D chargé(s)", flush=True)
        page.evaluate("([p,l,h]) => STUDIO.preparer(p,l,h,false)", [persos, largeur, hauteur])
        n, temps = 0, 0.0
        for k, plan in enumerate(plans):
            total = 1 if qualite == "apercu" else plan["images"]
            for i in range(total):
                t = 0.5 if total == 1 else i / (total - 1)
                s = i / 30
                page.evaluate("([p,v,k,t,s,c]) => STUDIO.image(p,v,k,t,s,c)",
                              [plan, ville["lieux"][plan["lieu"]]["ville"], k, t, s, temps + s])
                n += 1
                page.screenshot(path=str(images / f"{n:05d}.png"), timeout=120000)
                if n % 100 == 0:
                    print(n, "images", flush=True)
            temps += total / 30
        navigateur.close()
    if erreurs:
        raise SystemExit("Erreurs dans la ville : " + " | ".join(erreurs))
    print(f"OK : {n} images")
