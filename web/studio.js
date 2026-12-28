// Pilote de tournage, injecté dans web/ville.html (qui n'est pas modifié).
// Chaque image est calculée à partir du temps : deux lancements donnent le même film.
window.STUDIO = (() => {
  const gens = {}, rayon = new T.Raycaster();
  let decor, carton, persos;
  const rgb = c => `rgb(${c.map(v => Math.round(v * 255)).join(',')})`;

  // plastique brillant « jouet haut de gamme »
  const vernis = {};
  const plastique = c => vernis[c] ||= new T.MeshStandardMaterial({ color: c, roughness: .38, envMapIntensity: .55 });
  function bloc(par, x, y, z, w, h, d, c, g = 'rb', rz = 0) {
    const m = piece(par, x, y, z, w, h, d, c, g);
    m.material = plastique(c); m.rotation.z = rz; m.receiveShadow = true;
    return m;
  }

  // visage dessiné : grands yeux brillants, sourcils, joues, bouche
  function visage(iris, bouche, ferme, surpris) {
    const c = document.createElement('canvas'); c.width = c.height = 256;
    const g = c.getContext('2d');
    const rond = (x, y, rx, ry, col) => { g.fillStyle = col; g.beginPath(); g.ellipse(x, y, rx, ry, 0, 0, 7); g.fill(); };
    const trait = (l, col, pts) => { g.strokeStyle = col; g.lineWidth = l; g.lineCap = 'round'; g.beginPath(); g.moveTo(pts[0], pts[1]); g.quadraticCurveTo(pts[2], pts[3], pts[4], pts[5]); g.stroke(); };
    for (const s of [-1, 1]) {
      const x = 128 + s * 52, lever = surpris ? 12 : 0;
      if (ferme) trait(9, '#1c1420', [x - 30, 118, x, 138, x + 30, 118]);
      else {
        rond(x, 120, 31, surpris ? 39 : 34, '#fff'); rond(x, 125, surpris ? 17 : 23, surpris ? 21 : 28, iris); rond(x, 129, surpris ? 8 : 12, surpris ? 11 : 16, '#140c18');
        rond(x - 9, 112, 9, 10, '#fff'); rond(x + 9, 139, 4, 4, '#fff');
        trait(11, '#1c1420', [x - 34, 100 - lever, x, 74 - lever, x + 34, 98 - lever]);
        trait(6, '#1c1420', [x + s * 30, 96 - lever, x + s * 40, 90 - lever, x + s * 44, 80 - lever]); // cils
      }
      trait(7, '#3a2430', [x - 26, 66 - lever * 2, x, 52 - lever * 2, x + 26, 64 - lever * 2]);
      rond(x + s * 20, 170, 20, 9, 'rgba(240,110,130,.45)');
    }
    if (surpris) { rond(128, 196, 18, 26, '#5a1626'); rond(128, 210, 11, 8, '#e8667a'); }
    else if (bouche) { rond(128, 192, 30, 24, '#5a1626'); rond(128, 204, 18, 9, '#e8667a'); g.fillStyle = '#fff'; g.fillRect(108, 172, 40, 9); }
    else trait(8, '#7a2634', [100, 184, 128, 212, 156, 184]);
    const t = new T.CanvasTexture(c); t.encoding = T.sRGBEncoding; t.anisotropy = 8;
    return t;
  }

  const ACCENTS = ['#ffc933', '#2fd0c4', '#ff5fa2', '#8f6bff'];
  const IRIS = ['#2bb8d9', '#c2410c', '#7c4dff', '#1f9d55'];

  function habitant(p, n) {
    const a = new T.Group(), peau = '#ffe0c4', haut = rgb(p.haut), bas = rgb(p.bas), poil = rgb(p.tete);
    const accent = ACCENTS[n % 4], m = [];

    for (const s of [-1, 1]) { // jambes : pantalon ample, sangle, énormes baskets à lacets
      const q = pivot(a, s * .36, 1.52);
      bloc(q, 0, -.45, 0, .64, .95, .72, bas);
      bloc(q, 0, -.55, 0, .68, .13, .76, accent);
      bloc(q, 0, -.3, .36, .34, .28, .08, haut);                 // genouillère
      bloc(q, 0, -.93, 0, .76, .2, .84, '#f7f5ef');
      bloc(q, 0, -1.16, .14, .82, .5, 1.1, haut);
      bloc(q, 0, -1.42, .16, .92, .2, 1.24, '#f7f5ef');
      bloc(q, 0, -1.31, .16, .94, .07, 1.26, accent);
      for (let i = 0; i < 3; i++) for (const r of [-.5, .5]) bloc(q, 0, -1.28 + i * .13, .71, .46, .055, .05, '#f7f5ef', 'box', r);
      m.push(q);
    }
    for (const s of [-1, 1]) { // bras : manche bouffante à bandes, bracelet, moufle
      const q = pivot(a, s * .92, 2.72);
      bloc(q, 0, -.28, 0, .66, .72, .76, haut);
      for (const y of [-.34, -.5]) bloc(q, 0, y, 0, .69, .08, .79, '#f7f5ef');
      bloc(q, 0, -.72, 0, .44, .4, .5, peau);
      bloc(q, 0, -.96, 0, .56, .24, .62, accent);
      bloc(q, 0, -1.24, 0, .5, .42, .54, peau);
      bloc(q, -s * .24, -1.14, .14, .18, .24, .2, peau);
      m.push(q);
    }

    bloc(a, 0, 2.2, 0, 1.3, 1.25, .82, haut);                  // blouson
    bloc(a, 0, 1.62, 0, 1.36, .24, .88, '#24202c');             // ceinture et boucle
    bloc(a, 0, 1.62, .46, .34, .3, .08, accent);
    bloc(a, 0, 2.28, .42, .07, .92, .04, accent, 'box');        // fermeture éclair
    for (const s of [-1, 1]) {
      bloc(a, s * .36, 2.66, .4, .56, .18, .16, '#f7f5ef', 'rb', s * .35); // col
      bloc(a, s * .4, 1.98, .42, .34, .3, .06, accent);                    // poches
    }
    bloc(a, -.34, 2.36, .43, .3, .3, .06, '#f7f5ef', 'rb', .785);          // écusson
    bloc(a, -.34, 2.36, .47, .15, .15, .05, accent, 'ball');
    for (let i = 0; i < 6; i++) bloc(a, .24 + i * .09, 1.46 - Math.sin(i / 5 * Math.PI) * .2, .47, .1, .1, .06, '#d9dde3', 'ball'); // chaîne
    bloc(a, 0, 2.85, 0, .5, .2, .5, peau, 'cyl');

    const tete = new T.Group(); tete.position.y = 2.85; a.add(tete);
    bloc(tete, 0, .82, 0, 1.78, 1.62, 1.6, peau);
    const faces = [visage(IRIS[n % 4]), visage(IRIS[n % 4], true), visage(IRIS[n % 4], false, true), visage(IRIS[n % 4], false, false, true)];
    const face = new T.Mesh(new T.PlaneGeometry(1.72, 1.6), new T.MeshStandardMaterial({ map: faces[0], transparent: true, roughness: .6, emissive: '#fff', emissiveMap: faces[0], emissiveIntensity: .18 }));
    face.position.set(0, .8, .815); tete.add(face);

    bloc(tete, 0, 1.6, -.05, 1.94, .46, 1.78, poil);            // cheveux
    bloc(tete, 0, .8, -.72, 1.92, 1.75, .42, poil);
    for (const s of [-1, 1]) {
      bloc(tete, s * .92, .86, -.14, .26, 1.45, 1.1, poil);
      bloc(tete, s * .86, .35, .62, .22, 1.2, .24, poil, 'rb', s * .1); // mèches devant les oreilles
    }
    for (let i = 0; i < 5; i++) bloc(tete, -.68 + i * .34, 1.53 - (i % 2) * .07, .8, .42, .4, .2, i === 3 ? accent : poil, 'rb', (i - 2) * -.22);

    switch (n % 4) { // un accessoire propre à chaque personnage
      case 0: // casquette et casque audio
        bloc(tete, 0, 1.96, -.05, 1.8, .4, 1.65, haut); bloc(tete, 0, 1.84, .95, 1.35, .14, .7, accent);
        for (const s of [-1, 1]) { bloc(tete, s * 1.08, .8, 0, .62, .26, .62, '#24202c', 'cyl', Math.PI / 2); bloc(tete, s * 1.23, .8, 0, .4, .08, .4, accent, 'cyl', Math.PI / 2); }
        break;
      case 1: // bonnet à pompon
        bloc(tete, 0, 1.99, -.08, 1.9, .55, 1.75, accent); bloc(tete, 0, 1.8, -.06, 2, .2, 1.85, '#f7f5ef');
        bloc(tete, 0, 2.46, -.08, .62, .62, .62, '#f7f5ef', 'ball');
        break;
      case 2: // deux chignons et leurs rubans
        for (const s of [-1, 1]) { bloc(tete, s * .72, 2.06, -.1, .82, .82, .82, poil, 'ball'); bloc(tete, s * .66, 1.8, -.1, .6, .14, .6, accent, 'cyl'); }
        break;
      default: // haut-de-forme de travers
        bloc(tete, .18, 1.9, -.05, 1.6, .12, 1.6, '#24202c', 'cyl', -.12); bloc(tete, .24, 2.34, -.05, 1, .85, 1, '#24202c', 'cyl', -.12);
        bloc(tete, .2, 2.04, -.05, 1.04, .18, 1.04, accent, 'cyl', -.12);
    }
    S.add(a);
    return { a, m, tete, face, faces };
  }

  function preparer(donnees, largeur, hauteur, soirDemande) {
    persos = donnees;
    R.setAnimationLoop(null);
    document.querySelector('nav').style.display = 'none';
    R.setPixelRatio(1); R.setSize(largeur, hauteur); R.domElement.style.margin = '0';
    comp.setPixelRatio(1); comp.setSize(largeur, hauteur);
    C.aspect = largeur / hauteur; C.fov = 52; C.updateProjectionMatrix();
    soir = !!soirDemande; amb(); look();
    decor = S.children.filter(o => o.isInstancedMesh && o.castShadow);
    Object.keys(persos).forEach((n, i) => gens[n] = habitant(persos[n], i));
    const contour = new T.DirectionalLight('#bcd8ff', .45); // liseré de lumière derrière les personnages
    contour.position.set(-30, 25, -40); S.add(contour);
    carton = new T.Group(); piece(carton, 0, 0, 0, 1, .8, .8, '#9a6434');
    piece(carton, 0, .01, 0, .2, .82, .82, '#d9b77a'); S.add(carton); // ruban adhésif
    moi.visible = false;
    autos.forEach(o => o.visible = false); // sinon elles traversent les acteurs
  }

  function pose(g, action, t, s, parle) {
    const [jg, jd, bg, bd] = g.m;
    g.m.forEach(q => q.rotation.set(0, 0, 0));
    g.a.rotation.z = 0;
    g.tete.rotation.set(.03 * Math.sin(s * 2.6), .1 * Math.sin(s * 1.4), .04 * Math.sin(s * 1.9));
    bg.rotation.z = -.12; bd.rotation.z = .12;
    const pas = Math.sin(s * (action === 'courir' ? 13 : 7));
    let haut = Math.abs(Math.sin(s * 2.6)) * .06;
    if (action === 'marcher' || action === 'courir') { jg.rotation.x = bd.rotation.x = .7 * pas; jd.rotation.x = bg.rotation.x = -.7 * pas; haut = Math.abs(pas) * .2; }
    else if (action === 'danser') {
      const r = Math.sin(s * 6);
      bg.rotation.z = -1.5 - 1.1 * r; bd.rotation.z = 1.5 - 1.1 * r;
      jg.rotation.x = -Math.max(0, r) * .9; jd.rotation.x = Math.min(0, r) * .9;
      g.a.rotation.z = r * .1; g.tete.rotation.z = -r * .2; haut = Math.abs(r) * .4;
    }
    else if (action === 'lever') { bg.rotation.z = -2.7 - .15 * Math.sin(s * 9); bd.rotation.z = 2.7 + .15 * Math.sin(s * 9); }
    else if (action === 'sauter') { haut = Math.abs(Math.sin(s * 5)) * 1.2; bg.rotation.z = -2; bd.rotation.z = 2; jg.rotation.x = jd.rotation.x = -haut * .4; }
    else if (action === 'pointer') { bd.rotation.x = -1.55; g.tete.rotation.y = 0; }
    else if (action === 'prendre' || action === 'poser') bg.rotation.x = bd.rotation.x = -1.2;
    else if (action === 'asseoir') { jg.rotation.x = jd.rotation.x = -1.5; haut = -.8; }
    else if (parle) { bd.rotation.x = -.7 - .5 * Math.sin(s * 5); bd.rotation.z = .35; }

    // visage : surprise, bouche qui parle, clignement des yeux
    let image = s % 3.1 > 2.95 ? 2 : 0;
    if (action === 'sauter' || action === 'courir' || action === 'lever') image = 3;
    if (parle && Math.sin(s * 15) + .5 * Math.sin(s * 9) > 0) image = 1;
    g.face.material.map = g.face.material.emissiveMap = g.faces[image];
    return haut;
  }

  // cadrage : distance, hauteur caméra, hauteur visée
  const CADRES = { large: [28, 11, 4], moyen: [15, 4.6, 2.7], rapproche: [11, 3.9, 3], gros: [7, 3.8, 3.5], detail: [7, 3, 1.8], contre_plongee: [13, 1.2, 4] };

  function image(plan, idVille, k, t, s, temps) {
    const l = lieux.find(x => x[0] === idVille);
    if (!l) throw new Error('Lieu absent de la ville : ' + idVille);
    const a = l[4] * Math.PI / 2, avant = [Math.sin(a), Math.cos(a)], droite = [Math.cos(a), -Math.sin(a)];
    const sx = l[2] + avant[0] * 9, sz = l[3] + avant[1] * 9, e = t * t * (3 - 2 * t);
    anime(temps);

    const etat = plan.carton, nom = etat && etat.porteur && plan.personnages.includes(etat.porteur) ? etat.porteur : null;
    const serre = plan.cadrage === 'gros' || plan.cadrage === 'detail'; // plan serré : un seul personnage
    let large = 1.5; // demi-largeur à garder dans l'image

    for (const n in gens) {
      const g = gens[n], j = plan.personnages.indexOf(n);
      const vedette = nom ? n === nom : j === 0;
      g.a.visible = j >= 0 && (!serre || vedette);
      if (!g.a.visible) continue;
      const rang = Math.floor((j + 1) / 2), cote = serre ? 0 : rang * 2.6 * (j % 2 ? 1 : -1);
      const bouge = plan.action === 'marcher' || plan.action === 'courir';
      const recul = bouge ? (plan.action === 'courir' ? 6 : 3) * (1 - e) : 0;
      const haut = pose(g, plan.action, t, s + j * .3, j === 0);
      g.a.position.set(sx + droite[0] * (cote - recul) - avant[0] * rang * .8, .2 + haut, sz + droite[1] * (cote - recul) - avant[1] * rang * .8);
      g.a.rotation.y = bouge && t < .8 ? a + Math.PI / 2 : a;
      g.tete.rotation.y -= Math.sign(cote) * .4; // les autres regardent le centre
      large = Math.max(large, Math.abs(cote) + 1.4);
    }

    const porteur = nom && gens[nom];
    carton.visible = !!porteur || !!(etat && etat.lieu === plan.lieu);
    if (porteur) {
      const [, , bg, bd] = porteur.m;
      bg.rotation.set(-1.2, 0, 0); bd.rotation.set(-1.2, 0, 0); // les deux bras tiennent le carton
      carton.position.set(porteur.a.position.x + avant[0], porteur.a.position.y + 1.8, porteur.a.position.z + avant[1]);
    } else carton.position.set(sx + droite[0] * 1.8 + avant[0], .6, sz + droite[1] * 1.8 + avant[1]);

    const [dist, hc, hv] = CADRES[plan.cadrage] || CADRES.moyen;
    const angle = a + (k % 2 ? -1 : 1) * (.18 + .14 * e);
    let d = dist * (1.1 - .15 * e) * (1 + Math.max(0, .1 - t)); // petit coup de zoom au début du plan
    d = Math.max(d, large / (Math.tan(C.fov * Math.PI / 360) * C.aspect)); // personne n'est coupé sur les côtés
    const cible = new T.Vector3(sx, hv, sz), voulu = new T.Vector3(sx + Math.sin(angle) * d, hc, sz + Math.cos(angle) * d);
    const axe = voulu.clone().sub(cible), longueur = axe.length();
    // caméra devant tout obstacle : jamais à l'intérieur d'un mur ou d'un arbre
    rayon.set(cible, axe.normalize()); rayon.far = longueur;
    const choc = rayon.intersectObjects(decor, false)[0];
    C.position.copy(cible).addScaledVector(axe, choc ? Math.max(4, choc.distance - .8) : longueur);
    C.lookAt(cible);

    sky.position.copy(C.position); mirror.visible = false;
    S.fog.near = 220; S.fog.far = 1600;
    ombre(cible);
    comp.render();
  }

  return { preparer, image };
})();
