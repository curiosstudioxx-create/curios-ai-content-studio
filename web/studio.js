// Pilote de tournage, injecté dans web/ville.html (qui n'est pas modifié).
// Chaque image est calculée à partir du temps : deux lancements donnent le même film.
window.STUDIO = (() => {
  const gens = {}, rayon = new T.Raycaster();
  let decor, carton, persos;
  const rgb = c => `rgb(${c.map(v => Math.round(v * 255)).join(',')})`;

  function habitant(p) {
    const a = new T.Group(), peau = '#f0c08f', haut = rgb(p.haut), m = [];
    for (const i of [-1, 1]) { const q = pivot(a, i * .3, 1.2); piece(q, 0, -.55, 0, .55, 1.15, .6, rgb(p.bas)); piece(q, 0, -1.1, .1, .6, .28, .8, '#22242a'); m.push(q); }
    for (const i of [-1, 1]) { const q = pivot(a, i * .88, 2.3); piece(q, 0, -.45, 0, .46, 1, .55, haut); piece(q, 0, -1.05, 0, .42, .36, .5, peau); m.push(q); }
    piece(a, 0, 1.85, 0, 1.25, 1.3, .72, haut); piece(a, 0, 3.05, 0, 1.25, 1.15, 1.15, peau);
    piece(a, 0, 3.6, -.08, 1.34, .42, 1.22, rgb(p.tete)); piece(a, 0, 3.2, -.52, 1.34, .8, .3, rgb(p.tete));
    for (const i of [-1, 1]) { piece(a, i * .27, 3.12, .58, .16, .24, .06, '#1d1a18'); piece(a, i * .27, 3.38, .58, .32, .08, .05, '#3a2418'); }
    piece(a, 0, 2.75, .58, .38, .1, .05, '#7a2630');
    S.add(a);
    return { a, m };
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
    for (const n in persos) gens[n] = habitant(persos[n]);
    carton = new T.Group(); piece(carton, 0, 0, 0, 1, .8, .8, '#9a6434'); S.add(carton);
    moi.visible = false;
    autos.forEach(o => o.visible = false); // sinon elles traversent les acteurs
  }

  function pose(g, action, t, s) {
    const [jg, jd, bg, bd] = g.m;
    g.m.forEach(q => q.rotation.set(0, 0, 0));
    const pas = Math.sin(s * (action === 'courir' ? 13 : 7));
    let haut = Math.abs(Math.sin(s * 2)) * .04;
    if (action === 'marcher' || action === 'courir') { jg.rotation.x = bd.rotation.x = .7 * pas; jd.rotation.x = bg.rotation.x = -.7 * pas; haut = Math.abs(pas) * .15; }
    else if (action === 'lever' || action === 'danser') { bg.rotation.z = -2.6; bd.rotation.z = 2.6; if (action === 'danser') haut = Math.abs(Math.sin(s * 6)) * .5; }
    else if (action === 'sauter') haut = Math.abs(Math.sin(s * 5)) * 1.2;
    else if (action === 'pointer') bd.rotation.x = -1.5;
    else if (action === 'prendre' || action === 'poser') bg.rotation.x = bd.rotation.x = -1.2;
    else if (action === 'asseoir') { jg.rotation.x = jd.rotation.x = -1.5; haut = -.6; }
    else bd.rotation.x = -.4 - .3 * Math.sin(s * 5);
    return haut;
  }

  // cadrage : distance, hauteur caméra, hauteur visée
  const CADRES = { large: [28, 11, 4], moyen: [15, 4.6, 2.4], rapproche: [10, 3.6, 2.6], gros: [6.5, 3.2, 3], detail: [7, 3, 1.8], contre_plongee: [13, 1.2, 4] };

  function image(plan, idVille, k, t, s, temps) {
    const l = lieux.find(x => x[0] === idVille);
    if (!l) throw new Error('Lieu absent de la ville : ' + idVille);
    const a = l[4] * Math.PI / 2, avant = [Math.sin(a), Math.cos(a)], droite = [Math.cos(a), -Math.sin(a)];
    const sx = l[2] + avant[0] * 9, sz = l[3] + avant[1] * 9, e = t * t * (3 - 2 * t);
    anime(temps);

    for (const n in gens) {
      const g = gens[n], j = plan.personnages.indexOf(n);
      g.a.visible = j >= 0;
      if (j < 0) continue;
      const rang = Math.floor((j + 1) / 2), cote = rang * 2.1 * (j % 2 ? 1 : -1);
      const bouge = plan.action === 'marcher' || plan.action === 'courir';
      const recul = bouge ? (plan.action === 'courir' ? 6 : 3) * (1 - e) : 0;
      const haut = pose(g, plan.action, t, s + j * .3);
      g.a.position.set(sx + droite[0] * (cote - recul) - avant[0] * rang * .8, .2 + haut, sz + droite[1] * (cote - recul) - avant[1] * rang * .8);
      g.a.rotation.y = bouge && t < .8 ? a + Math.PI / 2 : a;
    }

    const etat = plan.carton, porteur = etat && etat.porteur && plan.personnages.includes(etat.porteur) && gens[etat.porteur];
    carton.visible = !!porteur || !!(etat && etat.lieu === plan.lieu);
    if (porteur) carton.position.set(porteur.a.position.x + avant[0], porteur.a.position.y + 1.7, porteur.a.position.z + avant[1]);
    else carton.position.set(sx + droite[0] * 1.6 + avant[0], .6, sz + droite[1] * 1.6 + avant[1]);

    const [dist, hc, hv] = CADRES[plan.cadrage] || CADRES.moyen;
    const angle = a + (k % 2 ? -1 : 1) * (.18 + .14 * e), d = dist * (1.1 - .15 * e);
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
