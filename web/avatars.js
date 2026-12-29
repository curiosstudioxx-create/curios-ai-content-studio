// Tes personnages 3D (web/glb/*.glb) : lecture du fichier et animation sans squelette.
// Modèles « blocs » : la pièce de chaque sommet est écrite dans le fichier. Sinon elle est devinée d'après la forme.
window.AVATARS = (() => {
  const modeles = {};
  const lisse = (a, b, v) => { const t = Math.min(1, Math.max(0, (v - a) / (b - a))); return t * t * (3 - 2 * t); };
  const borne = (v, a, b) => Math.min(b, Math.max(a, v));

  function lire(tampon) { // lecteur GLB minimal : un seul objet, une seule texture
    const n = new DataView(tampon).getUint32(12, true);
    const j = JSON.parse(new TextDecoder().decode(new Uint8Array(tampon, 20, n)));
    const bin = tampon.slice(28 + n);
    const acc = i => {
      const a = j.accessors[i], v = j.bufferViews[a.bufferView];
      const Type = { 5126: Float32Array, 5125: Uint32Array, 5123: Uint16Array, 5121: Uint8Array }[a.componentType];
      return new Type(bin, (v.byteOffset || 0) + (a.byteOffset || 0), a.count * { SCALAR: 1, VEC2: 2, VEC3: 3 }[a.type]);
    };
    const p = j.meshes[0].primitives[0], im = j.bufferViews[j.images[0].bufferView];
    const idx = p.indices == null ? null : acc(p.indices);
    const eclater = (t, k) => {
      if (!idx) return t;
      const o = new Float32Array(idx.length * k);
      for (let i = 0; i < idx.length; i++) for (let c = 0; c < k; c++) o[i * k + c] = t[idx[i] * k + c];
      return o;
    };
    return {
      pos: eclater(acc(p.attributes.POSITION), 3), uv: eclater(acc(p.attributes.TEXCOORD_0), 2),
      part: p.attributes._PART == null ? null : eclater(acc(p.attributes._PART), 1),
      image: new Uint8Array(bin, im.byteOffset || 0, im.byteLength), mime: j.images[0].mimeType
    };
  }

  function normales(pos) { // lissées : les sommets au même endroit partagent la même normale
    const id = new Int32Array(pos.length / 3), vus = new Map();
    for (let i = 0; i < id.length; i++) {
      const c = `${Math.round(pos[3 * i] * 2000)},${Math.round(pos[3 * i + 1] * 2000)},${Math.round(pos[3 * i + 2] * 2000)}`;
      if (!vus.has(c)) vus.set(c, i);
      id[i] = vus.get(c);
    }
    const s = new Float32Array(pos.length), nb = id.length;
    for (let t = 0; t < nb; t += 3) {
      const [a, b, c] = [0, 1, 2].map(k => 3 * (t + k));
      const u = [0, 1, 2].map(k => pos[b + k] - pos[a + k]), v = [0, 1, 2].map(k => pos[c + k] - pos[a + k]);
      const f = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
      for (const q of [a, b, c]) for (let k = 0; k < 3; k++) s[3 * id[q / 3] + k] += f[k];
    }
    const out = new Float32Array(pos.length);
    for (let i = 0; i < id.length; i++) {
      const q = 3 * id[i], l = Math.hypot(s[q], s[q + 1], s[q + 2]) || 1;
      for (let k = 0; k < 3; k++) out[3 * i + k] = s[q + k] / l;
    }
    return out;
  }

  // membres : 0 jambe gauche, 1 jambe droite, 2 bras gauche, 3 bras droit, 4 tête
  const PIVOTS = [[-.3, 1.5, 0], [.3, 1.5, 0], [-.6, 2.65, 0], [.6, 2.65, 0], [0, 2.95, 0]];
  // Anciens modèles d'un seul bloc : bras et jambes devinés triangle par triangle.
  function decouper(pos) {
    const membre = new Uint8Array(pos.length / 3), poids = new Float32Array(pos.length / 3);
    for (let t = 0; t < poids.length; t += 3) {
      const [x, y, z] = [0, 1, 2].map(k => (pos[3 * t + k] + pos[3 * t + 3 + k] + pos[3 * t + 6 + k]) / 3);
      const ax = Math.abs(x), droite = x > 0 ? 1 : 0;
      const bord = y < 1.9 ? borne(.68 + (1.9 - y) * .24, .68, .8) : borne(.68 - (y - 1.9) * .2, .56, .68);
      const bras = ax > bord && y > (ax > .85 ? 1.05 : 1.45) && y < 2.8 && z > -.45;
      const jambe = !bras && y < 1.5 && z > -.6; // la queue reste en place
      for (let i = t; i < t + 3; i++) {
        membre[i] = bras ? 2 + droite : jambe ? droite : 4;
        poids[i] = bras || jambe ? 1 : lisse(2.85, 3.05, pos[3 * i + 1]);
      }
    }
    return { membre, poids };
  }

  // modèles « blocs » : 4 membres, tête, et le corps (5) qui ne bouge pas
  const PIVOTS_BLOCS = [[-.41, 1.55, 0], [.41, 1.55, 0], [-.72, 3, 0], [.72, 3, 0], [0, 3.12, 0]];
  function pieces(part) {
    const membre = new Uint8Array(part.length), poids = new Float32Array(part.length);
    for (let i = 0; i < part.length; i++) { membre[i] = Math.min(4, part[i]); poids[i] = part[i] < 5 ? 1 : 0; }
    return { membre, poids, pivots: PIVOTS_BLOCS };
  }

  // angles = 5 rotations [x, y, z] ; chaque sommet tourne autour de son pivot selon son poids
  function deformer(m, angles, sortiePos, sortieNor) {
    const { pos, nor, membre, poids } = m;
    for (let i = 0; i < poids.length; i++) {
      const w = poids[i], q = 3 * i, k = membre[i], a = angles[k], p = (m.pivots || PIVOTS)[k];
      let x = pos[q] - p[0], y = pos[q + 1] - p[1], z = pos[q + 2] - p[2];
      let u = nor[q], v = nor[q + 1], t = nor[q + 2], c, s, h;
      if (w > 0) {
        if (a[2]) { c = Math.cos(a[2] * w); s = Math.sin(a[2] * w); h = x; x = c * h - s * y; y = s * h + c * y; h = u; u = c * h - s * v; v = s * h + c * v; }
        if (a[1]) { c = Math.cos(a[1] * w); s = Math.sin(a[1] * w); h = x; x = c * h + s * z; z = -s * h + c * z; h = u; u = c * h + s * t; t = -s * h + c * t; }
        if (a[0]) { c = Math.cos(a[0] * w); s = Math.sin(a[0] * w); h = y; y = c * h - s * z; z = s * h + c * z; h = v; v = c * h - s * t; t = s * h + c * t; }
      }
      sortiePos[q] = x + p[0]; sortiePos[q + 1] = y + p[1]; sortiePos[q + 2] = z + p[2];
      sortieNor[q] = u; sortieNor[q + 1] = v; sortieNor[q + 2] = t;
    }
  }

  function preparerModele(tampon) {
    const m = lire(tampon);
    m.nor = normales(m.pos);
    return Object.assign(m, m.part ? pieces(m.part) : decouper(m.pos));
  }

  async function charger(nom, base64) {
    const m = preparerModele(Uint8Array.from(atob(base64), c => c.charCodeAt(0)).buffer);
    const t = new T.Texture(await createImageBitmap(new Blob([m.image], { type: m.mime })));
    t.flipY = false; t.encoding = T.sRGBEncoding; t.anisotropy = 8; t.needsUpdate = true;
    m.matiere = new T.MeshStandardMaterial({ map: t, roughness: .55, emissive: '#fff', emissiveMap: t, emissiveIntensity: .14, envMapIntensity: .45, side: T.DoubleSide });
    modeles[nom] = m;
  }

  // même interface que les personnages en blocs : a, m (4 membres), tete, puis animer()
  function creer(nom) {
    const d = modeles[nom], a = new T.Group(), geo = new T.BufferGeometry();
    const pos = new T.BufferAttribute(d.pos.slice(), 3), nor = new T.BufferAttribute(d.nor.slice(), 3);
    geo.setAttribute('position', pos); geo.setAttribute('normal', nor); geo.setAttribute('uv', new T.BufferAttribute(d.uv, 2));
    const mesh = new T.Mesh(geo, d.matiere);
    mesh.castShadow = mesh.receiveShadow = true; mesh.frustumCulled = false;
    a.add(mesh);
    const m = [0, 1, 2, 3].map(() => new T.Object3D()), tete = new T.Object3D();
    const animer = () => {
      const [jg, jd, bg, bd] = m.map(o => o.rotation);
      const jambe = r => [borne(r.x, -1.1, .9), 0, 0];
      const bras = r => [borne(r.x, -1.5, 1.2), 0, borne(r.z, -1.9, 1.9)];
      const h = tete.rotation;
      deformer(d, [jambe(jg), jambe(jd), bras(bg), bras(bd), [h.x, h.y, h.z]], pos.array, nor.array);
      pos.needsUpdate = nor.needsUpdate = true;
    };
    return { a, m, tete, animer };
  }

  return { charger, creer, noms: () => Object.keys(modeles).sort(), preparerModele, deformer };
})();
