"""Rendu : blender -b -P engine/render.py -- storyboard.json apercu|final|eevee
La ville est reconstruite à l'identique depuis world/*.json, UNE fois ; les plans ne bougent que caméra et acteurs."""
import json, math, pathlib, sys
import bpy
from mathutils import Matrix, Vector

RACINE = pathlib.Path(__file__).resolve().parent.parent
lire = lambda n: json.loads((RACINE / "world" / n).read_text(encoding="utf-8"))
VILLE, PERSOS = lire("city.json"), lire("characters.json")
MATIERES = {}


def v(x, y, z):  # JSON (y = hauteur) -> Blender (z = hauteur)
    return Vector((x, -z, y))


def matiere(c):
    k = tuple(c)
    if k not in MATIERES:
        m = MATIERES[k] = bpy.data.materials.new("m")
        m.diffuse_color = (*c, 1)
        m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*c, 1)
    return MATIERES[k]


def vide(nom, pos, parent=None):
    o = bpy.data.objects.new(nom, None)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.parent = pos, parent
    return o


def bloc(nom, pos, taille, couleur, parent=None):
    x, y, z = (t / 2 for t in (taille[0], taille[2], taille[1]))
    pts = [(a, b, c) for a in (-x, x) for b in (-y, y) for c in (-z, z)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me = bpy.data.meshes.new(nom)
    me.from_pydata(pts, [], faces)
    me.materials.append(matiere(couleur))
    o = bpy.data.objects.new(nom, me)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.parent = pos, parent
    return o


def personnage(nom, p):
    racine, peau = vide(nom, (0, 0, 0)), (0.9, 0.6, 0.42)
    bloc(nom, v(0, 1.65, 0), (1, 1.1, 0.55), p["haut"], racine)
    bloc(nom, v(0, 2.6, 0), (0.75, 0.75, 0.75), peau, racine)
    bloc(nom, v(0, 3.08, 0), (0.82, 0.24, 0.82), p["tete"], racine)
    for x in (-0.16, 0.16):
        bloc(nom, v(x, 2.7, -0.39), (0.1, 0.1, 0.04), (0, 0, 0), racine)
    membres = []
    for x, y, c, long in ((-0.25, 1.1, p["bas"], 1.1), (0.25, 1.1, p["bas"], 1.1),
                          (-0.68, 2.15, peau, 1.1), (0.68, 2.15, peau, 1.1)):
        pivot = vide(nom, v(x, y, 0), racine)  # hanche ou épaule
        bloc(nom, v(0, -long / 2, 0), (0.34, long, 0.4), c, pivot)
        membres.append(pivot)
    return racine, membres


def animer(racine, membres, action, t, s):
    """t : 0->1 dans le plan, s : secondes."""
    jg, jd, bg, bd = membres
    for m in membres:
        m.rotation_euler = (0, 0, 0)
    pas = math.sin(s * (13 if action == "courir" else 7))
    if action in ("marcher", "courir"):
        jg.rotation_euler.x = bd.rotation_euler.x = 0.7 * pas
        jd.rotation_euler.x = bg.rotation_euler.x = -0.7 * pas
        racine.location.x -= (4 if action == "courir" else 2) * (1 - t)
    elif action in ("lever", "danser"):
        bg.rotation_euler.y, bd.rotation_euler.y = 2.6, -2.6
        if action == "danser":
            racine.location.x += 0.4 * math.sin(s * 6)
            racine.location.z += 0.3 * abs(math.sin(s * 6))
    elif action == "sauter":
        racine.location.z += abs(math.sin(s * 5))
    elif action == "pointer":
        bd.rotation_euler.x = -1.5
    elif action in ("prendre", "poser"):
        bg.rotation_euler.x = bd.rotation_euler.x = -1.2
    elif action == "asseoir":
        jg.rotation_euler.x = jd.rotation_euler.x = -1.5
        racine.location.z -= 0.6
    else:
        bd.rotation_euler.x = -0.4 - 0.3 * math.sin(s * 5)


# cadrage : distance, hauteur caméra, hauteur visée
CADRES = {"large": (26, 7, 3), "moyen": (13, 3.5, 2), "rapproche": (8, 3, 2.3), "gros": (4.5, 2.8, 2.6),
          "detail": (5, 2.5, 1.5), "contre_plongee": (10, 0.8, 3)}


def main():
    chemin, qualite = sys.argv[sys.argv.index("--") + 1:]
    chemin = pathlib.Path(chemin).resolve()
    plans = json.loads(chemin.read_text(encoding="utf-8"))["plans"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    decor = [bloc(n, v(x, y, z), (w, h, d), c) for n, x, y, z, w, h, d, c in VILLE["blocs"]]
    bpy.context.view_layer.update()
    empreinte = lambda: [(o.name, tuple(tuple(r) for r in o.matrix_world)) for o in decor]
    avant = empreinte()
    acteurs = {n: personnage(n, p) for n, p in PERSOS.items()}
    carton = bloc("carton", (0, 0, 0), (0.9, 0.7, 0.7), (0.55, 0.35, 0.15))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    soleil = bpy.data.objects.new("soleil", bpy.data.lights.new("soleil", "SUN"))
    for o in (cam, soleil):
        sc.collection.objects.link(o)
    soleil.data.energy, soleil.rotation_euler = 3, (math.radians(50), 0, math.radians(25))
    sc.camera, cam.data.lens = cam, 32
    sc.world = bpy.data.worlds.new("ciel")
    sc.world.color = VILLE["couleur_ciel"]
    if qualite == "eevee":
        try:
            sc.render.engine = "BLENDER_EEVEE_NEXT"
        except TypeError:
            sc.render.engine = "BLENDER_EEVEE"
    else:
        sc.render.engine = "BLENDER_WORKBENCH"
        sc.display.shading.color_type, sc.display.shading.show_shadows = "MATERIAL", True
    sc.render.resolution_x, sc.render.resolution_y = (540, 960) if qualite == "apercu" else (1080, 1920)

    images = chemin.parent / "images"
    images.mkdir(exist_ok=True)
    for f in images.glob("*.png"):
        f.unlink()
    n = 0
    for k, plan in enumerate(plans):
        cx, cz = VILLE["lieux"][plan["lieu"]]["centre"]
        ici = plan["personnages"]
        total = 1 if qualite == "apercu" else plan["images"]
        for i in range(total):
            t = 0.5 if total == 1 else i / (total - 1)
            for nom, (racine, membres) in acteurs.items():
                for o in [racine, *racine.children_recursive]:
                    o.hide_render = nom not in ici
                if nom in ici:
                    j = ici.index(nom)
                    # premier au centre, les suivants alternent à droite et à gauche
                    racine.location = v(cx + (j + 1) // 2 * 1.9 * (1 if j % 2 else -1), 0, cz + 0.6 * ((j + 1) // 2))
                    animer(racine, membres, plan["action"], t, i / 30)
            etat = plan["carton"]
            carton.hide_render = True
            if etat and etat.get("porteur") in ici:
                carton.hide_render = False
                carton.location = acteurs[etat["porteur"]][0].location + v(0, 1.5, -0.7)
            elif etat and etat.get("lieu") == plan["lieu"]:
                carton.hide_render = False
                carton.location = v(cx + 1, 0.35, cz - 1.2)
            dist, haut, vise = CADRES[plan["cadrage"]]
            cible = v(cx, vise, cz)
            # la caméra avance doucement et alterne de côté d'un plan à l'autre
            ecart = v(0, haut - vise, -dist * (1.08 - 0.16 * t))
            angle = math.radians((-1) ** k * (8 + 6 * t))
            cam.location = cible + Matrix.Rotation(angle, 3, "Z") @ ecart
            cam.rotation_euler = (cible - cam.location).to_track_quat("-Z", "Y").to_euler()
            n += 1
            sc.render.filepath = str(images / f"{n:05d}.png")
            bpy.ops.render.render(write_still=True)
    bpy.context.view_layer.update()
    assert empreinte() == avant, "le décor a changé entre les plans"
    print(f"OK : {n} images, décor identique ({len(decor)} blocs)")


main()
