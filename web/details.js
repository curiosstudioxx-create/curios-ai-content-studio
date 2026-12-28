// Relief et finitions, ajoutés par-dessus la ville sans la modifier.
(() => {
  let graine = 11;
  const h01 = () => (graine = graine * 16807 % 2147483647) / 2147483647;
  const un = a => a[h01() * a.length | 0];
  const groupe = new T.Group();
  S.add(groupe);
  const verts = ['#3f8f46', '#56a84f', '#2f7d3a'], fleurs = ['#e8506a', '#ffd23f', '#ffffff', '#a86bd6'];

  for (const l of lieux) {
    const [, , x, z, q, w, h, mur] = l, a = q * Math.PI / 2;
    // u = le long de la façade, v = vers la rue (la façade est à v = 5)
    const b = (u, y, v, lx, ly, lz, c, g = 'box') => {
      const m = piece(groupe, x + u * Math.cos(a) + v * Math.sin(a), y, z - u * Math.sin(a) + v * Math.cos(a), lx, ly, lz, c, g);
      m.rotation.y = a; m.receiveShadow = true;
    };
    b(0, .55, 5.2, w + .5, 1.1, .5, '#8f8577');                       // soubassement
    for (const y of [5.6, h]) { b(0, y, 5.3, w + .9, .28, .8, '#efe6d2'); b(0, y + .22, 5.2, w + .6, .18, .6, '#cbbfa6'); } // corniches
    for (const u of [-w / 2, w / 2]) for (let y = 1.3; y < h; y += .75) b(u, y, 5.15, (y / .75 | 0) % 2 ? .9 : .65, .62, .55, '#ddd2bb', 'rb'); // pierres d'angle
    b(w / 2 - .75, h / 2, 5.3, .2, h, .2, '#5b626b', 'cyl');          // gouttière
    for (let i = 0; i < 3; i++) b(0, .12 + i * .14, 6.4 - i * .35, 3.6 - i * .4, .16, .8, '#c9c2b4'); // marches
    for (const s of [-1, 1]) {
      b(s * (w / 2 - 1.3), .45, 6, 2, .9, .8, '#8a5a36', 'rb');        // jardinière
      for (let i = 0; i < 9; i++) b(s * (w / 2 - 1.3) + (h01() - .5) * 1.7, 1 + h01() * .35, 6 + (h01() - .5) * .5, .5, .5, .5, un(verts), 'ball');
      for (let i = 0; i < 6; i++) b(s * (w / 2 - 1.3) + (h01() - .5) * 1.7, 1.35 + h01() * .2, 6.3, .18, .18, .18, un(fleurs), 'ball');
      b(s * (w / 2 + .9), .5, 7.2, 1, 1, 1, '#b5603a', 'cyl');          // arbuste en pot
      for (let i = 0; i < 3; i++) b(s * (w / 2 + .9), 1.5 + i * .7, 7.2, 1.6 - i * .4, 1, 1.6 - i * .4, verts[i], 'ball');
      b(s * 2.1, 3.3, 5.45, .3, .5, .3, '#ffd98a', 'rb'); b(s * 2.1, 3.65, 5.45, .5, .12, .5, '#2a2438'); // appliques
    }
    b(-w / 2 + 1, 7.2, 5.45, 1.3, .8, .55, '#d9dde1', 'rb'); b(-w / 2 + 1, 7.2, 5.75, .6, .6, .06, '#6b7178', 'cyl'); // climatiseur
    const coin = w / 2 + 2.2;
    b(-coin, .6, 9, .9, 1.2, .9, '#2f6b4a', 'cyl'); b(-coin, 1.25, 9, 1, .15, 1, '#24503a', 'cyl'); // poubelle
    b(coin, .45, 9.4, .9, .9, .9, '#a8743f', 'rb'); b(coin + .2, 1.2, 9.3, .7, .6, .7, '#c28a4c', 'rb'); // caisses
    for (const u of [-7, -5.6, 5.6, 7]) { b(u, .55, 13.4, .28, 1.1, .28, '#2a2e36', 'cyl'); b(u, 1.15, 13.4, .38, .38, .38, '#d9b44a', 'ball'); } // bornes
    for (let i = 0; i < 70; i++) b((h01() - .5) * (w + 8), .2, 5.8 + h01() * 8, .12 + h01() * .2, .05, .12 + h01() * .2, un(['#8d8494', '#c9c2b4', '#6f8f4a', '#d9a441'])); // gravillons et feuilles
  }

  // Réalisme : grain des matières, asphalte, marquages, ombres au pied des façades
  const toile = (n, dessin, rep = 1) => {
    const c = document.createElement('canvas'); c.width = c.height = n;
    dessin(c.getContext('2d'));
    const t = new T.CanvasTexture(c);
    t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(rep, rep);
    t.encoding = T.sRGBEncoding; t.anisotropy = 8;
    return t;
  };
  const grain = (min, rep) => toile(256, g => {
    for (let y = 0; y < 256; y += 2) for (let x = 0; x < 256; x += 2) {
      const v = min + h01() * (255 - min) | 0;
      g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(x, y, 2, 2);
    }
  }, rep);
  M.mat.map = grain(218, 1); M.mat.bumpMap = grain(0, 1); M.mat.bumpScale = .03; M.mat.needsUpdate = true;

  const poser = (geo, x, y, z, m, ry = 0) => {
    const p = new T.Mesh(geo.rotateX(-Math.PI / 2), m);
    p.position.set(x, y, z); p.rotation.y = ry; p.receiveShadow = true; groupe.add(p);
  };
  poser(new T.CircleGeometry(130, 64), 0, -.07, 0, new T.MeshStandardMaterial({ map: grain(170, 60), color: '#5c5e63', roughness: .92 }));
  const peinture = new T.MeshStandardMaterial({ color: '#d8d5c8', roughness: .8 });
  for (const c of [-100, -60, -20, 20, 60, 100]) for (let t = -96; t <= 96; t += 6) {
    if (Math.abs((t % 40 + 40) % 40 - 20) < 6 || Math.hypot(c, t) > 128) continue; // pas dans les carrefours
    poser(new T.PlaneGeometry(.25, 2.5), c, -.05, t, peinture);
    poser(new T.PlaneGeometry(2.5, .25), t, -.05, c, peinture);
  }
  const contact = new T.MeshBasicMaterial({ transparent: true, opacity: .45, depthWrite: false, map: toile(128, g => {
    g.shadowColor = g.fillStyle = '#000'; g.shadowBlur = 20; g.fillRect(22, 22, 84, 84);
  }) });
  for (const [, , x, z, q, w] of lieux) poser(new T.PlaneGeometry(w + 5, 15), x, .17, z, contact, q * Math.PI / 2);

  // Flou en haut et en bas : effet maquette, qui détache les personnages du fond
  const flou = new T.ShaderPass({
    uniforms: { tDiffuse: { value: null }, pas: { value: new T.Vector2() } },
    vertexShader: vs,
    fragmentShader: `uniform sampler2D tDiffuse;uniform vec2 pas;varying vec2 vUv;
void main(){float f=smoothstep(.2,.5,abs(vUv.y-.46));vec4 c=texture2D(tDiffuse,vUv);
for(int i=0;i<8;i++){float a=float(i)*.785398;c+=texture2D(tDiffuse,vUv+vec2(cos(a),sin(a))*pas*f);}
gl_FragColor=c/9.;}`
  });
  comp.insertPass(flou, comp.passes.length - 1);

  const preparer = STUDIO.preparer;
  STUDIO.preparer = (persos, largeur, hauteur, soirDemande) => {
    preparer(persos, largeur, hauteur, soirDemande);
    // soleil plus bas et moins de lumière d'appoint : ombres longues, volumes lisibles
    axe.set(55, 45, 30).normalize(); dr.set(0, 1, 0).cross(axe).normalize(); ht.copy(axe).cross(dr);
    sun.intensity = 2.1; hemi.intensity = .28;
    sun.shadow.mapSize.set(4096, 4096);
    // couleurs moins « jouet », halo plus discret, vitres plus réfléchissantes
    grade.uniforms.sat.value = 1.02; grade.uniforms.gain.value.set(1.06, 1, .95);
    bloom.strength = .12; M.win.envMapIntensity = 1.3;
    flou.uniforms.pas.value.set(7 / 1080, 7 / 1920);
  };
})();
