// Pilote de tournage, injecté dans web/ville.html (qui n'est pas modifié).
// Chaque image est calculée à partir du temps : deux lancements donnent le même film.
window.STUDIO = (() => {
  const gens = {}, rayon = new T.Raycaster();
  let decor, carton, persos;
  // quel modèle de web/glb pour quel rôle (sinon : à tour de rôle)
  const CHOIX = { matheo: 'lion', mamie: 'arlequin', voisin: 'chat', patron: 'requin', maire: 'beret', boulangere: 'beret', facteur: 'requin' };
  const rgb = c => `rgb(${c.map(v => Math.round(v * 255)).join(',')})`;

  function secours(p) { // bonhomme en blocs, seulement si web/glb est vide
    const a = new T.Group(), tete = new T.Object3D();
    const m = [[-.35, 1.5], [.35, 1.5], [-.9, 2.7], [.9, 2.7]].map(([x, y], i) => {
      const q = pivot(a, x, y);
      piece(q, 0, -.7, 0, .55, 1.4, .65, rgb(i < 2 ? p.bas : p.haut), 'rb');
      return q;
    });
    piece(a, 0, 2.2, 0, 1.3, 1.3, .8, rgb(p.haut), 'rb');
    piece(a, 0, 3.6, 0, 1.5, 1.4, 1.4, '#ffe0c4', 'rb');
    return { a, m, tete, animer: () => {} };
  }

  function habitant(n, i) {
    const noms = AVATARS.noms();
    const g = noms.length ? AVATARS.creer(noms.includes(CHOIX[n]) ? CHOIX[n] : noms[i % noms.length]) : secours(persos[n]);
    S.add(g.a);
    return g;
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
    Object.keys(persos).forEach((n, i) => gens[n] = habitant(n, i));
    const contour = new T.DirectionalLight('#bcd8ff', .45); // liseré de lumière derrière les personnages
    contour.position.set(-30, 25, -40); S.add(contour);
    carton = new T.Group(); piece(carton, 0, 0, 0, 1, .8, .8, '#9a6434');
    piece(carton, 0, .01, 0, .2, .82, .82, '#d9b77a'); S.add(carton);
    moi.visible = false;
    autos.forEach(o => o.visible = false); // sinon elles traversent les acteurs
  }

  function pose(g, action, t, s, parle) {
    const [jg, jd, bg, bd] = g.m;
    g.m.forEach(q => q.rotation.set(0, 0, 0));
    g.a.rotation.z = 0;
    g.tete.rotation.set(.03 * Math.sin(s * 2.6) + (parle ? .06 * Math.sin(s * 11) : 0), .1 * Math.sin(s * 1.4), .04 * Math.sin(s * 1.9));
    bg.rotation.z = -.12; bd.rotation.z = .12;
    const pas = Math.sin(s * (action === 'courir' ? 13 : 7));
    let haut = Math.abs(Math.sin(s * 2.6)) * .06;
    if (action === 'marcher' || action === 'courir') { jg.rotation.x = bd.rotation.x = .7 * pas; jd.rotation.x = bg.rotation.x = -.7 * pas; haut = Math.abs(pas) * .2; }
    else if (action === 'danser') {
      const r = Math.sin(s * 6);
      bg.rotation.z = -1.1 - .8 * r; bd.rotation.z = 1.1 - .8 * r;
      jg.rotation.x = -Math.max(0, r) * .9; jd.rotation.x = Math.min(0, r) * .9;
      g.a.rotation.z = r * .1; g.tete.rotation.z = -r * .2; haut = Math.abs(r) * .4;
    }
    else if (action === 'lever') { bg.rotation.z = -1.8 - .1 * Math.sin(s * 9); bd.rotation.z = 1.8 + .1 * Math.sin(s * 9); }
    else if (action === 'sauter') { haut = Math.abs(Math.sin(s * 5)) * 1.2; bg.rotation.z = -1.7; bd.rotation.z = 1.7; jg.rotation.x = jd.rotation.x = -haut * .4; }
    else if (action === 'pointer') { bd.rotation.x = -1.4; g.tete.rotation.y = 0; }
    else if (action === 'prendre' || action === 'poser') bg.rotation.x = bd.rotation.x = -1.2;
    else if (action === 'asseoir') { jg.rotation.x = jd.rotation.x = -1.1; haut = -.7; }
    else if (parle) { bd.rotation.x = -.7 - .5 * Math.sin(s * 5); bd.rotation.z = .35; }
    return haut;
  }

  // cadrage : distance, hauteur caméra, hauteur visée
  const CADRES = { large: [28, 11, 4], moyen: [15, 4.6, 2.7], rapproche: [11, 3.9, 3], gros: [7, 3.8, 3.3], detail: [7, 3, 1.8], contre_plongee: [13, 1.2, 4] };

  function image(plan, idVille, k, t, s, temps) {
    const l = lieux.find(x => x[0] === idVille);
    if (!l) throw new Error('Lieu absent de la ville : ' + idVille);
    const a = l[4] * Math.PI / 2, avant = [Math.sin(a), Math.cos(a)], droite = [Math.cos(a), -Math.sin(a)];
    const sx = l[2] + avant[0] * 9, sz = l[3] + avant[1] * 9, e = t * t * (3 - 2 * t);
    anime(temps);

    const etat = plan.carton, nom = etat && etat.porteur && plan.personnages.includes(etat.porteur) ? etat.porteur : null;
    const serre = plan.cadrage === 'gros' || plan.cadrage === 'detail'; // plan serré : un seul personnage
    let large = 1.5; // demi-largeur à garder dans l'image
    const visibles = [];

    for (const n in gens) {
      const g = gens[n], j = plan.personnages.indexOf(n);
      const vedette = nom ? n === nom : j === 0;
      g.a.visible = j >= 0 && (!serre || vedette);
      if (!g.a.visible) continue;
      const rang = Math.floor((j + 1) / 2), cote = serre ? 0 : rang * 2.8 * (j % 2 ? 1 : -1);
      const bouge = plan.action === 'marcher' || plan.action === 'courir';
      const recul = bouge ? (plan.action === 'courir' ? 6 : 3) * (1 - e) : 0;
      const haut = pose(g, plan.action, t, s + j * .3, j === 0);
      g.a.position.set(sx + droite[0] * (cote - recul) - avant[0] * rang * .8, .2 + haut, sz + droite[1] * (cote - recul) - avant[1] * rang * .8);
      g.a.rotation.y = bouge && t < .8 ? a + Math.PI / 2 : a;
      g.tete.rotation.y -= Math.sign(cote) * .4; // les autres regardent le centre
      large = Math.max(large, Math.abs(cote) + 1.4);
      visibles.push(g);
    }

    const porteur = nom && gens[nom];
    carton.visible = !!porteur || !!(etat && etat.lieu === plan.lieu);
    if (porteur) {
      porteur.m[2].rotation.set(-1.2, 0, 0); porteur.m[3].rotation.set(-1.2, 0, 0); // les deux bras tiennent le carton
      carton.position.set(porteur.a.position.x + avant[0], porteur.a.position.y + 1.9, porteur.a.position.z + avant[1]);
    } else carton.position.set(sx + droite[0] * 1.8 + avant[0], .6, sz + droite[1] * 1.8 + avant[1]);
    visibles.forEach(g => g.animer());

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
