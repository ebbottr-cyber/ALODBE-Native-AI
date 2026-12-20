// ALODBE 3D AI Ofisi — Three.js ile kullanıcının tarayıcısında işlenir (sunucuda GPU/CPU yükü yoktur).
// Karakter hareketleri /api/office/state'ten gelen GERÇEK durumlara bağlıdır: sohbet, görev, toplantı,
// akademi, kutlama ve dinlenme durumları backend'de kaydedilir; bu dosya yalnızca bunları görselleştirir.
import * as THREE from "/static/vendor/three.bundle.min.js";

const { OrbitControls } = THREE;

// -- ofis yerleşimi (metre) -----------------------------------------------------------------
// x: sol(-) / sağ(+), z: arka(-) / ön(+). Kamera önden (z+) yukarıdan bakar.
export const ROOMS = {
  yonetici: { name: "Genel Müdür Odası", x: -16, z: -9.5, w: 12, d: 9, floor: "#7a644f" },
  yardimci: { name: "Müdür Yardımcısı Odası", x: -6, z: -9.5, w: 8, d: 9, floor: "#75614f" },
  toplanti: { name: "Toplantı Salonu", x: 4, z: -9.5, w: 12, d: 9, floor: "#56607a" },
  sunucu: { name: "Sunucu Odası", x: 16, z: -9.5, w: 12, d: 9, floor: "#3a414d" },
  calisma: { name: "Uzman Çalışma Alanı", x: -6, z: 1.5, w: 32, d: 13, floor: "#5b6475" },
  akademi: { name: "Akademi / Araştırma Merkezi", x: 16, z: 4.5, w: 12, d: 17, floor: "#4b6b62" },
  dinlenme: { name: "Dinlenme Alanı", x: -14, z: 11, w: 16, d: 6, floor: "#7a5a50" },
  lobi: { name: "Lobi", x: 2, z: 11, w: 16, d: 6, floor: "#5b6475" },
};

const DESKS = {
  yonetici: { x: -16, z: -11, big: true },
  yardimci: { x: -6, z: -11, big: true },
  "masa-1": { x: -19, z: -1 }, "masa-2": { x: -13.5, z: -1 }, "masa-3": { x: -8, z: -1 }, "masa-4": { x: -2.5, z: -1 },
  "masa-5": { x: -19, z: 4.5 }, "masa-6": { x: -13.5, z: 4.5 }, "masa-7": { x: -8, z: 4.5 }, "masa-8": { x: -2.5, z: 4.5 },
};

const DOORS = { yonetici: [-16, -4], yardimci: [-6, -4], toplanti: [4, -4], akademi: [9, 4.5], dinlenme: [-14, 7] };

const STATE_LABEL = {
  idle: "Hazır", talking: "Konuşuyor", thinking: "Düşünüyor", working: "Çalışıyor", learning: "Öğreniyor",
  meeting: "Toplantıda", celebrating: "Kutluyor", resting: "Dinleniyor", waiting: "Onay bekliyor",
};
export { STATE_LABEL };

const QUALITY = {
  low: { pixelRatio: 1, shadows: false, antialias: false, segments: 20, fps: 30, lights: false },
  medium: { pixelRatio: 1.5, shadows: true, shadowSize: 1024, antialias: true, segments: 32, fps: 60, lights: false },
  high: { pixelRatio: 2, shadows: true, shadowSize: 2048, antialias: true, segments: 48, fps: 60, lights: true },
};

export function webglAvailable() {
  try {
    const canvas = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (canvas.getContext("webgl2") || canvas.getContext("webgl")));
  } catch (err) {
    return false;
  }
}

function seatPositions(cx, cz, rx, rz, n) {
  return Array.from({ length: n }, (_, i) => {
    const a = (i / n) * Math.PI * 2;
    return [cx + Math.cos(a) * rx, cz + Math.sin(a) * rz];
  });
}
const SPOTS = {
  toplanti: seatPositions(4, -9.5, 3.6, 2.4, 10),
  akademi: [[12.5, 0], [14.5, 0], [16.5, 0], [18.5, 0], [12.5, 8], [14.5, 8], [16.5, 8], [18.5, 8], [13.5, 11.5], [17.5, 11.5]],
  dinlenme: [[-20, 10], [-18, 12.5], [-16, 10], [-14, 12.5], [-12, 10], [-10, 12.5], [-19, 12.8], [-15, 9.2], [-11, 12.8], [-8, 10]],
};

function homePosition(room) {
  const desk = DESKS[room];
  if (desk) return [desk.x, desk.z + (desk.big ? 1.4 : 1.15)];
  return [0, 6];
}

function roomOf(x, z) {
  for (const [id, r] of Object.entries(ROOMS)) {
    if (Math.abs(x - r.x) <= r.w / 2 && Math.abs(z - r.z) <= r.d / 2) return id;
  }
  return "calisma";
}

// -- yardımcılar ----------------------------------------------------------------------------
function canvasTexture(width, height) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return { canvas, ctx: canvas.getContext("2d"), texture };
}

function wrapText(ctx, text, x, y, maxWidth, lineHeight, maxLines) {
  const words = String(text || "").split(/\s+/);
  let line = "";
  let lines = 0;
  for (const word of words) {
    const test = line ? line + " " + word : word;
    if (ctx.measureText(test).width > maxWidth && line) {
      ctx.fillText(line, x, y + lines * lineHeight);
      lines += 1;
      line = word;
      if (lines >= maxLines) return;
    } else {
      line = test;
    }
  }
  if (line && lines < maxLines) ctx.fillText(line, x, y + lines * lineHeight);
}

function shade(hex, amount) {
  const c = new THREE.Color(hex);
  c.offsetHSL(0, 0, amount);
  return "#" + c.getHexString();
}

// -- robot karakter --------------------------------------------------------------------------
class Robot {
  constructor(employee, quality, index) {
    this.e = employee;
    this.index = index;
    this.state = "idle";
    this.room = employee.room;
    this.detail = "";
    this.path = [];
    this.flying = false;
    this.speed = 3.2;
    this.phase = Math.random() * Math.PI * 2;
    this.blinkAt = 2 + Math.random() * 4;
    this.mouth = 0;
    this.expression = "";
    this.facing = 0;
    const seg = quality.segments;
    const radius = employee.level === "director" ? 0.62 : employee.level === "deputy" ? 0.58 : 0.52;
    this.radius = radius;

    this.group = new THREE.Group();
    this.group.name = "robot-" + employee.id;
    this.body = new THREE.Group(); // yükseklik/zıplama
    this.group.add(this.body);

    // Yuvarlanan gövde kabuğu: ana renk + aksan şeritleri (yuvarlanma görünür olsun diye)
    const shellTex = canvasTexture(256, 128);
    const g = shellTex.ctx;
    g.fillStyle = employee.color;
    g.fillRect(0, 0, 256, 128);
    const grad = g.createLinearGradient(0, 0, 0, 128);
    grad.addColorStop(0, "rgba(255,255,255,0.25)");
    grad.addColorStop(0.5, "rgba(255,255,255,0)");
    grad.addColorStop(1, "rgba(0,0,0,0.25)");
    g.fillStyle = grad;
    g.fillRect(0, 0, 256, 128);
    g.fillStyle = employee.accent;
    for (let i = 0; i < 4; i += 1) g.fillRect(i * 64 + 26, 0, 6, 128);
    shellTex.texture.needsUpdate = true;
    this.shell = new THREE.Mesh(
      new THREE.SphereGeometry(radius, seg, Math.round(seg * 0.75)),
      new THREE.MeshStandardMaterial({ map: shellTex.texture, metalness: 0.35, roughness: 0.35 }),
    );
    this.shell.castShadow = true;
    this.body.add(this.shell);

    // Dönmeyen baş: yüz vizörü + aksesuarlar (yön değiştirir, yuvarlanmaz)
    this.head = new THREE.Group();
    this.body.add(this.head);
    this.face = canvasTexture(256, 128);
    this.visor = new THREE.Mesh(
      new THREE.SphereGeometry(radius * 1.02, seg, Math.round(seg / 2), Math.PI * 0.18, Math.PI * 0.64, Math.PI * 0.22, Math.PI * 0.42),
      new THREE.MeshStandardMaterial({ map: this.face.texture, emissive: 0xffffff, emissiveMap: this.face.texture,
        emissiveIntensity: 0.9, roughness: 0.15, metalness: 0.2 }),
    );
    // vizör segmenti phi=π/2 merkezli olduğundan +z (ön) yönüne bakar
    this.head.add(this.visor);

    const accentMat = new THREE.MeshStandardMaterial({ color: employee.accent, metalness: 0.7, roughness: 0.25,
      emissive: employee.accent, emissiveIntensity: 0.15 });
    this.ring = new THREE.Mesh(new THREE.TorusGeometry(radius * 1.03, radius * 0.06, 10, seg), accentMat);
    this.ring.rotation.x = Math.PI / 2;
    this.ring.position.y = -radius * 0.18;
    this.head.add(this.ring);

    if (employee.gender === "kadın") {
      // Kadın karakterler: iki yuvarlak kulak kapsülü ve üstte küçük taç halkası
      for (const side of [-1, 1]) {
        const pod = new THREE.Mesh(new THREE.SphereGeometry(radius * 0.22, 16, 12), accentMat);
        pod.position.set(side * radius * 0.72, radius * 0.62, 0);
        this.head.add(pod);
      }
      const tiara = new THREE.Mesh(new THREE.TorusGeometry(radius * 0.28, radius * 0.04, 8, 24), accentMat);
      tiara.position.y = radius * 1.0;
      tiara.rotation.x = Math.PI / 2;
      this.head.add(tiara);
    } else {
      // Erkek karakterler: anten + yan kulaklıklar
      const stick = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, radius * 0.5, 8), accentMat);
      stick.position.y = radius * 1.18;
      this.head.add(stick);
      this.tip = new THREE.Mesh(new THREE.SphereGeometry(radius * 0.1, 12, 10),
        new THREE.MeshStandardMaterial({ color: employee.accent, emissive: employee.accent, emissiveIntensity: 1.2 }));
      this.tip.position.y = radius * 1.45;
      this.head.add(this.tip);
      for (const side of [-1, 1]) {
        const ear = new THREE.Mesh(new THREE.CylinderGeometry(radius * 0.2, radius * 0.2, radius * 0.16, 20), accentMat);
        ear.rotation.z = Math.PI / 2;
        ear.position.set(side * radius * 0.98, 0, 0);
        this.head.add(ear);
      }
    }
    if (employee.level === "director" || employee.level === "deputy") {
      // Yöneticiler: altın rozet
      const badge = new THREE.Mesh(new THREE.OctahedronGeometry(radius * 0.13),
        new THREE.MeshStandardMaterial({ color: "#d4af37", metalness: 0.9, roughness: 0.2, emissive: "#6b5310" }));
      badge.position.set(radius * 0.55, -radius * 0.25, radius * 0.75);
      this.head.add(badge);
    }

    // Uçuş itici ışığı
    this.thruster = new THREE.Mesh(new THREE.ConeGeometry(radius * 0.3, radius * 0.8, 16, 1, true),
      new THREE.MeshBasicMaterial({ color: "#7fdcff", transparent: true, opacity: 0.0, depthWrite: false }));
    this.thruster.rotation.x = Math.PI;
    this.thruster.position.y = -radius * 1.05;
    this.body.add(this.thruster);

    // Gölge diski (gölgeler kapalıyken de zemin teması)
    this.shadow = new THREE.Mesh(new THREE.CircleGeometry(radius * 0.9, 24),
      new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.35, depthWrite: false }));
    this.shadow.rotation.x = -Math.PI / 2;
    this.shadow.position.y = 0.02;
    this.group.add(this.shadow);

    // Durum efektleri
    this.fx = new THREE.Group();
    this.body.add(this.fx);
    this.orbiters = [];
    for (let i = 0; i < 3; i += 1) {
      const dot = new THREE.Mesh(new THREE.SphereGeometry(0.06, 8, 6),
        new THREE.MeshBasicMaterial({ color: employee.accent }));
      this.orbiters.push(dot);
      this.fx.add(dot);
    }
    this.book = new THREE.Mesh(new THREE.TorusGeometry(radius * 0.55, 0.025, 6, 40),
      new THREE.MeshBasicMaterial({ color: "#7cf3c8", transparent: true, opacity: 0.85 }));
    this.book.position.y = radius * 1.6;
    this.book.rotation.x = Math.PI / 2;
    this.fx.add(this.book);
    this.pulse = new THREE.Mesh(new THREE.RingGeometry(radius * 0.95, radius * 1.15, 32),
      new THREE.MeshBasicMaterial({ color: "#f1b44c", transparent: true, opacity: 0.6, side: THREE.DoubleSide, depthWrite: false }));
    this.pulse.rotation.x = -Math.PI / 2;
    this.pulse.position.y = 0.04;
    this.group.add(this.pulse);
    this.confetti = [];
    const colors = ["#ff6f61", "#ffd166", "#06d6a0", "#118ab2", "#ef476f", employee.accent];
    for (let i = 0; i < 18; i += 1) {
      const piece = new THREE.Mesh(new THREE.PlaneGeometry(0.08, 0.14),
        new THREE.MeshBasicMaterial({ color: colors[i % colors.length], side: THREE.DoubleSide }));
      piece.userData.v = new THREE.Vector3();
      piece.visible = false;
      this.confetti.push(piece);
      this.group.add(piece);
    }

    // İsim etiketi
    this.label = canvasTexture(512, 128);
    this.sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.label.texture, depthTest: false, transparent: true }));
    this.sprite.scale.set(3.0, 0.75, 1);
    this.sprite.position.y = 2.45;
    this.sprite.renderOrder = 10;
    this.group.add(this.sprite);

    // Tıklama alanı
    this.hit = new THREE.Mesh(new THREE.SphereGeometry(radius * 1.6, 8, 6), new THREE.MeshBasicMaterial({ visible: false }));
    this.hit.userData.employee = employee.id;
    this.body.add(this.hit);

    const [hx, hz] = homePosition(employee.room);
    this.group.position.set(hx, 0, hz);
    this.target = [hx, hz];
    this.facing = 0; // boşta kameraya (kullanıcıya) bakar
    this.drawLabel();
    this.drawFace(0);
  }

  drawLabel(highlight = false) {
    const { ctx, canvas, texture } = this.label;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = highlight ? "rgba(91,140,255,0.92)" : "rgba(12,16,26,0.78)";
    const w = 500;
    ctx.beginPath();
    ctx.roundRect(6, 10, w - 12, 108, 40);
    ctx.fill();
    ctx.fillStyle = this.e.color;
    ctx.beginPath();
    ctx.arc(58, 64, 24, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = this.e.accent;
    ctx.lineWidth = 5;
    ctx.stroke();
    ctx.fillStyle = "#fff";
    ctx.font = "bold 40px 'Segoe UI', sans-serif";
    ctx.fillText(this.e.name, 96, 58);
    ctx.font = "28px 'Segoe UI', sans-serif";
    ctx.fillStyle = "#c9d4ea";
    ctx.fillText(STATE_LABEL[this.state] || this.state, 96, 96);
    texture.needsUpdate = true;
  }

  drawFace(t) {
    const expr = this.currentExpression(t);
    if (expr === this.expression) return;
    this.expression = expr;
    const { ctx, texture } = this.face;
    ctx.fillStyle = "#0b1020";
    ctx.fillRect(0, 0, 256, 128);
    const glow = this.state === "waiting" ? "#ffd166" : "#7fe7ff";
    ctx.fillStyle = glow;
    ctx.strokeStyle = glow;
    ctx.lineWidth = 7;
    ctx.lineCap = "round";
    const eye = (x, kind) => {
      ctx.beginPath();
      if (kind === "closed") { ctx.moveTo(x - 16, 56); ctx.lineTo(x + 16, 56); ctx.stroke(); }
      else if (kind === "happy") { ctx.arc(x, 62, 16, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke(); }
      else if (kind === "focus") { ctx.fillRect(x - 17, 46, 34, 14); }
      else if (kind === "up") { ctx.ellipse(x + 4, 46, 11, 15, 0, 0, Math.PI * 2); ctx.fill(); }
      else { ctx.ellipse(x, 54, 12, 17, 0, 0, Math.PI * 2); ctx.fill(); }
      if (this.e.gender === "kadın" && kind !== "closed" && kind !== "happy") {
        ctx.beginPath(); ctx.moveTo(x - 14, 34); ctx.lineTo(x - 20, 28); ctx.moveTo(x + 14, 34); ctx.lineTo(x + 20, 28); ctx.stroke();
      }
    };
    const [kind, mouth] = expr.split(":");
    eye(96, kind);
    eye(160, kind);
    ctx.beginPath();
    if (mouth === "open") { ctx.ellipse(128, 92, 12, 10, 0, 0, Math.PI * 2); ctx.fill(); }
    else if (mouth === "smile") { ctx.arc(128, 80, 20, Math.PI * 0.15, Math.PI * 0.85); ctx.stroke(); }
    else if (mouth === "big") { ctx.arc(128, 78, 22, 0, Math.PI); ctx.fill(); }
    else if (mouth === "dots") { for (const dx of [-18, 0, 18]) { ctx.beginPath(); ctx.arc(128 + dx, 94, 4, 0, Math.PI * 2); ctx.fill(); } }
    else if (mouth === "z") { ctx.font = "bold 30px sans-serif"; ctx.fillText("z", 180, 40); ctx.font = "bold 22px sans-serif"; ctx.fillText("z", 202, 22); }
    else { ctx.moveTo(116, 92); ctx.lineTo(140, 92); ctx.stroke(); }
    texture.needsUpdate = true;
  }

  currentExpression(t) {
    const blink = (t % this.blinkAt) < 0.12;
    switch (this.state) {
      case "talking": return `${blink ? "closed" : "open"}:${Math.sin(t * 14 + this.phase) > 0 ? "open" : "line"}`;
      case "thinking": return "up:dots";
      case "working": return `${blink ? "closed" : "focus"}:line`;
      case "learning": return `${blink ? "closed" : "up"}:smile`;
      case "meeting": return `${blink ? "closed" : "open"}:smile`;
      case "celebrating": return "happy:big";
      case "resting": return "closed:z";
      case "waiting": return "open:dots";
      default: return `${blink ? "closed" : "open"}:smile`;
    }
  }

  setState(info) {
    const changed = info.state !== this.state || info.room !== this.room || info.detail !== this.detail;
    this.state = info.state;
    this.room = info.room;
    this.detail = info.detail || "";
    this.jobId = info.job_id;
    if (!changed) return;
    this.drawLabel(this.highlighted);
    const target = this.targetFor(info);
    if (Math.hypot(target[0] - this.target[0], target[1] - this.target[1]) > 0.05) this.goTo(target);
  }

  targetFor(info) {
    if (SPOTS[info.room]) return SPOTS[info.room][this.index % SPOTS[info.room].length];
    return homePosition(info.home || this.e.room);
  }

  goTo(target) {
    const pos = this.group.position;
    const from = roomOf(pos.x, pos.z);
    const to = roomOf(target[0], target[1]);
    const path = [];
    if (from !== to) {
      if (DOORS[from]) path.push(DOORS[from]);
      if (DOORS[to]) path.push(DOORS[to]);
    }
    path.push(target);
    this.path = path;
    this.target = target;
    let length = 0;
    let [px, pz] = [pos.x, pos.z];
    for (const [x, z] of path) { length += Math.hypot(x - px, z - pz); px = x; pz = z; }
    this.flying = length > 9; // uzak hedefe uçar, yakın hedefe yuvarlanır
  }

  update(dt, t) {
    const pos = this.group.position;
    const r = this.radius;
    let moving = false;
    if (this.path.length) {
      const [tx, tz] = this.path[0];
      const dx = tx - pos.x;
      const dz = tz - pos.z;
      const dist = Math.hypot(dx, dz);
      const step = (this.flying ? this.speed * 1.6 : this.speed) * dt;
      if (dist <= step) {
        pos.x = tx;
        pos.z = tz;
        this.path.shift();
      } else {
        pos.x += (dx / dist) * step;
        pos.z += (dz / dist) * step;
        moving = true;
        this.facing = Math.atan2(dx, dz);
        if (!this.flying) {
          // yuvarlanma: kat edilen yol / yarıçap kadar dönüş, hareket yönüne dik eksende
          const axis = new THREE.Vector3(dz / dist, 0, -dx / dist);
          this.shell.rotateOnWorldAxis(axis, step / r);
        }
      }
    }
    const arrived = !this.path.length;
    if (arrived) {
      this.flying = false;
      // varışta bakış yönü: masada monitöre (arka), toplantıda masanın merkezine, diğerlerinde kameraya
      if (SPOTS.toplanti.includes(this.target)) this.facing = Math.atan2(4 - pos.x, -9.5 - pos.z);
      else if (this.state === "talking" || this.state === "celebrating") this.facing = 0;
      else if ((this.state === "working" || this.state === "thinking") && DESKS[this.e.room] &&
        Math.hypot(pos.x - homePosition(this.e.room)[0], pos.z - homePosition(this.e.room)[1]) < 0.1) this.facing = Math.PI; // monitöre döner
      else this.facing = 0;
    }
    // yön yumuşatma
    let diff = this.facing - this.head.rotation.y;
    diff = Math.atan2(Math.sin(diff), Math.cos(diff));
    this.head.rotation.y += diff * Math.min(1, dt * 6);

    // yükseklik: uçarken yukarıda, otururken hafif süzülme
    let baseY = r + 0.08;
    let bob = Math.sin(t * 2 + this.phase) * 0.04;
    if (this.flying && moving) { baseY = 2.4; bob = Math.sin(t * 6) * 0.06; }
    if (this.state === "celebrating" && arrived) bob = Math.abs(Math.sin(t * 5 + this.phase)) * 0.55;
    if (this.state === "talking") bob = Math.abs(Math.sin(t * 8 + this.phase)) * 0.06;
    if (this.state === "working") bob = Math.abs(Math.sin(t * 12 + this.phase)) * 0.025;
    if (this.state === "resting") bob = Math.sin(t * 1 + this.phase) * 0.02;
    const y = this.body.position.y + ((baseY + bob) - this.body.position.y) * Math.min(1, dt * 5);
    this.body.position.y = y;
    if (this.state === "celebrating" && arrived) this.head.rotation.y += dt * 4;
    this.thruster.material.opacity = this.flying && moving ? 0.55 + Math.sin(t * 30) * 0.2 : 0;
    this.shadow.material.opacity = 0.35 / (1 + (y - r) * 0.8);
    this.shadow.scale.setScalar(1 / (1 + (y - r) * 0.3));

    // efektler
    const thinking = this.state === "thinking";
    this.orbiters.forEach((dot, i) => {
      dot.visible = thinking;
      if (thinking) {
        const a = t * 2.5 + (i * Math.PI * 2) / 3;
        dot.position.set(Math.cos(a) * r * 1.4, r * 1.5 + Math.sin(a * 2) * 0.08, Math.sin(a) * r * 1.4);
      }
    });
    this.book.visible = this.state === "learning";
    if (this.book.visible) { this.book.rotation.z = t * 1.5; this.book.scale.setScalar(1 + Math.sin(t * 3) * 0.08); }
    this.pulse.visible = this.state === "waiting";
    if (this.pulse.visible) { const s = 1 + ((t * 0.8) % 1) * 0.6; this.pulse.scale.setScalar(s); this.pulse.material.opacity = 0.7 * (1.6 - s); }
    if (this.tip) this.tip.material.emissiveIntensity = this.state === "working" ? 1 + Math.sin(t * 10) : 1.2;
    this.updateConfetti(dt, arrived && this.state === "celebrating");
    this.drawFace(t);
  }

  updateConfetti(dt, active) {
    for (const piece of this.confetti) {
      if (!piece.visible) {
        if (active && Math.random() < dt * 6) {
          piece.visible = true;
          piece.position.set((Math.random() - 0.5) * 0.4, this.radius * 2, (Math.random() - 0.5) * 0.4);
          piece.userData.v.set((Math.random() - 0.5) * 2.2, 2.5 + Math.random() * 2, (Math.random() - 0.5) * 2.2);
        }
        continue;
      }
      piece.userData.v.y -= 6 * dt;
      piece.position.addScaledVector(piece.userData.v, dt);
      piece.rotation.x += dt * 8;
      piece.rotation.y += dt * 5;
      if (piece.position.y < 0.05) piece.visible = false;
    }
  }

  setHighlight(on) {
    if (this.highlighted === on) return;
    this.highlighted = on;
    this.drawLabel(on);
  }
}

// -- ofis sahnesi ----------------------------------------------------------------------------
export class Office3D {
  constructor(container, employees, { quality = "medium", onSelect = () => {} } = {}) {
    this.container = container;
    this.employees = employees;
    this.qualityName = QUALITY[quality] ? quality : "medium";
    this.q = QUALITY[this.qualityName];
    this.onSelect = onSelect;
    this.robots = new Map();
    this.screens = {};
    this.dayMode = "auto";
    this.visible = true;
    this.lastFrame = 0;
    this.state = null;
    this.build();
  }

  build() {
    const q = this.q;
    this.renderer = new THREE.WebGLRenderer({ antialias: q.antialias, powerPreference: "low-power" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, q.pixelRatio));
    this.renderer.shadowMap.enabled = q.shadows;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.domElement.className = "office-canvas";
    this.container.append(this.renderer.domElement);

    this.scene = new THREE.Scene();
    this.scene.fog = new THREE.Fog("#0d1220", 60, 120);
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
    this.camera.position.set(-2, 21, 23);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(-2, 0, -0.5);
    this.controls.enableDamping = true;
    this.controls.minDistance = 8;
    this.controls.maxDistance = 90;
    this.controls.maxPolarAngle = Math.PI * 0.47;
    this.controls.update();
    // Dar/dikey ekranda (telefon) tüm ofis sığsın diye kamera uzaklaşır; kullanıcı döndürünce dokunulmaz.
    this.userMoved = false;
    this.controls.addEventListener("start", () => { this.userMoved = true; });

    this.hemi = new THREE.HemisphereLight("#dfe9ff", "#2a2420", 0.9);
    this.scene.add(this.hemi);
    this.sun = new THREE.DirectionalLight("#fff3e0", 1.6);
    this.sun.position.set(-18, 30, 18);
    this.sun.castShadow = q.shadows;
    if (q.shadows) {
      this.sun.shadow.mapSize.set(q.shadowSize, q.shadowSize);
      Object.assign(this.sun.shadow.camera, { left: -30, right: 30, top: 25, bottom: -25, near: 1, far: 90 });
      this.sun.shadow.bias = -0.0005;
    }
    this.scene.add(this.sun);
    this.lampLights = [];
    if (q.lights) {
      for (const [x, z] of [[-16, -9], [4, -9], [16, 4], [-8, 2], [-14, 11]]) {
        const light = new THREE.PointLight("#ffd9a0", 0, 18, 1.5);
        light.position.set(x, 3.2, z);
        this.scene.add(light);
        this.lampLights.push(light);
      }
    }

    this.buildFloorAndWalls();
    this.buildFurniture();
    this.employees.forEach((e, i) => {
      const robot = new Robot(e, q, i);
      this.robots.set(e.id, robot);
      this.scene.add(robot.group);
    });

    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    const canvas = this.renderer.domElement;
    let down = null;
    canvas.addEventListener("pointerdown", (ev) => { down = [ev.clientX, ev.clientY]; });
    canvas.addEventListener("pointerup", (ev) => {
      if (down && Math.hypot(ev.clientX - down[0], ev.clientY - down[1]) < 6) {
        const id = this.pick(ev.clientX, ev.clientY);
        if (id) this.onSelect(id);
      }
      down = null;
    });
    canvas.addEventListener("pointermove", (ev) => {
      if (ev.pointerType !== "mouse") return;
      const id = this.pick(ev.clientX, ev.clientY);
      canvas.style.cursor = id ? "pointer" : "grab";
      for (const [rid, robot] of this.robots) robot.setHighlight(rid === id);
    });
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.resize();
    this.applyDayNight();
    this.loop = this.loop.bind(this);
    this.raf = requestAnimationFrame(this.loop);
  }

  material(color, extra = {}) {
    return new THREE.MeshStandardMaterial({ color, roughness: 0.75, metalness: 0.05, ...extra });
  }

  box(w, h, d, mat, x, y, z, { cast = true, receive = true } = {}) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    mesh.position.set(x, y, z);
    mesh.castShadow = cast && this.q.shadows;
    mesh.receiveShadow = receive && this.q.shadows;
    this.scene.add(mesh);
    return mesh;
  }

  buildFloorAndWalls() {
    const base = new THREE.Mesh(new THREE.PlaneGeometry(48, 32), this.material("#2f3542"));
    base.rotation.x = -Math.PI / 2;
    base.receiveShadow = this.q.shadows;
    this.scene.add(base);
    for (const [id, r] of Object.entries(ROOMS)) {
      const tile = new THREE.Mesh(new THREE.PlaneGeometry(r.w - 0.1, r.d - 0.1), this.material(r.floor, { roughness: 0.6 }));
      tile.rotation.x = -Math.PI / 2;
      tile.position.set(r.x, 0.01, r.z);
      tile.receiveShadow = this.q.shadows;
      tile.name = "floor-" + id;
      this.scene.add(tile);
      // oda adı zemin etiketi
      const { canvas, ctx, texture } = canvasTexture(512, 64);
      ctx.fillStyle = "rgba(255,255,255,0.55)";
      ctx.font = "bold 34px 'Segoe UI', sans-serif";
      ctx.textAlign = "center";
      ctx.fillText(r.name.toUpperCase(), 256, 44);
      texture.needsUpdate = true;
      const label = new THREE.Mesh(new THREE.PlaneGeometry(6, 0.75),
        new THREE.MeshBasicMaterial({ map: texture, transparent: true, depthWrite: false }));
      label.rotation.x = -Math.PI / 2;
      label.position.set(r.x, 0.03, r.z + r.d / 2 - 0.7);
      this.scene.add(label);
      void canvas;
    }
    // dış duvarlar (arka ve yanlar), ön taraf açık kalır (kamera görüşü)
    const wallMat = this.material("#3c4454", { roughness: 0.9 });
    this.box(44, 3.2, 0.3, wallMat, 0, 1.6, -14.15);
    this.box(0.3, 3.2, 28.3, wallMat, -22.15, 1.6, 0);
    this.box(0.3, 3.2, 28.3, wallMat, 22.15, 1.6, 0);
    // pencereler (arka duvar): gündüz/gece rengi değişir
    this.windowMat = new THREE.MeshStandardMaterial({ color: "#9cc8ff", emissive: "#9cc8ff", emissiveIntensity: 0.6 });
    for (const x of [-18, -12, -7, 0, 8]) this.box(3.2, 1.4, 0.05, this.windowMat, x, 1.9, -13.98, { cast: false });

    // cam bölmeler
    this.glassMat = new THREE.MeshStandardMaterial({ color: "#a8d8ff", transparent: true, opacity: 0.16, roughness: 0.05,
      metalness: 0.1, depthWrite: false, side: THREE.DoubleSide });
    const frameMat = this.material("#9aa4b5", { metalness: 0.8, roughness: 0.3 });
    const glass = (x1, z1, x2, z2) => {
      const len = Math.hypot(x2 - x1, z2 - z1);
      const cx = (x1 + x2) / 2;
      const cz = (z1 + z2) / 2;
      const angle = Math.atan2(z2 - z1, x2 - x1);
      const pane = new THREE.Mesh(new THREE.BoxGeometry(len, 2.6, 0.06), this.glassMat);
      pane.position.set(cx, 1.3, cz);
      pane.rotation.y = -angle;
      this.scene.add(pane);
      const top = new THREE.Mesh(new THREE.BoxGeometry(len, 0.08, 0.1), frameMat);
      top.position.set(cx, 2.64, cz);
      top.rotation.y = -angle;
      this.scene.add(top);
      const bottom = top.clone();
      bottom.position.y = 0.04;
      this.scene.add(bottom);
    };
    // üst odaların ön cam cepheleri (kapı boşluklarıyla)
    for (const id of ["yonetici", "yardimci", "toplanti", "sunucu"]) {
      const r = ROOMS[id];
      const left = r.x - r.w / 2;
      const right = r.x + r.w / 2;
      const door = id === "sunucu" ? r.x : DOORS[id][0];
      glass(left + 0.1, -5, door - 0.9, -5);
      glass(door + 0.9, -5, right - 0.1, -5);
    }
    for (const x of [-10, -2, 10]) glass(x, -13.9, x, -5.1);
    // akademi
    glass(10, -3, 10, 3.6);
    glass(10, 5.4, 10, 12.9);
    glass(10.1, -3, 21.9, -3);
    // dinlenme alanı
    glass(-21.9, 8, -15, 8);
    glass(-13, 8, -6, 8);
  }

  buildFurniture() {
    const wood = this.material("#8a6a4f", { roughness: 0.55 });
    const dark = this.material("#2b2f38", { roughness: 0.5, metalness: 0.3 });
    const white = this.material("#e9ecef", { roughness: 0.4 });
    const plantMat = this.material("#2f8f5b");
    const potMat = this.material("#d7d2c8");
    const plant = (x, z, s = 1) => {
      this.box(0.5 * s, 0.6 * s, 0.5 * s, potMat, x, 0.3 * s, z);
      const leaves = new THREE.Mesh(new THREE.SphereGeometry(0.55 * s, 12, 10), plantMat);
      leaves.position.set(x, 1.0 * s, z);
      leaves.castShadow = this.q.shadows;
      this.scene.add(leaves);
    };

    // masalar ve görev ekranları
    for (const [room, d] of Object.entries(DESKS)) {
      const w = d.big ? 3.4 : 2.4;
      this.box(w, 0.08, 1.2, d.big ? wood : white, d.x, 0.78, d.z);
      for (const sx of [-1, 1]) this.box(0.08, 0.76, 1.0, dark, d.x + sx * (w / 2 - 0.1), 0.38, d.z);
      this.screens[room] = this.makeScreen(1.3, 0.78, d.x, 1.35, d.z - 0.35, 0, 320, 192);
      this.box(0.08, 0.5, 0.08, dark, d.x, 0.98, d.z - 0.4);
    }
    // genel müdür odası: koltuk takımı, bitki
    this.box(2.6, 0.45, 0.9, this.material("#2c3e66"), -19.5, 0.23, -6.2);
    plant(-21, -13);
    plant(-11, -13);
    plant(-2.8, -13, 0.8);
    // toplantı salonu: oval masa + duvar ekranı
    const table = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 0.1, 48), wood);
    table.scale.set(2.6, 1, 1.5);
    table.position.set(4, 0.78, -9.5);
    table.castShadow = this.q.shadows;
    this.scene.add(table);
    this.box(0.5, 0.75, 0.5, dark, 4, 0.38, -9.5);
    this.screens.meeting = this.makeScreen(6, 2.1, 4, 1.85, -13.85, 0, 768, 270);
    // sunucu odası: raflar ve LED'ler
    this.leds = [];
    for (let i = 0; i < 5; i += 1) {
      const x = 12 + i * 2;
      this.box(1.2, 2.4, 1, this.material("#15181d", { metalness: 0.6, roughness: 0.4 }), x, 1.2, -12.6);
      for (let j = 0; j < 6; j += 1) {
        const led = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.05, 0.02),
          new THREE.MeshBasicMaterial({ color: j % 3 ? "#33ff99" : "#5b8cff" }));
        led.position.set(x - 0.35 + (j % 3) * 0.35, 0.5 + Math.floor(j / 3) * 1.0 + i * 0.05, -12.08);
        this.scene.add(led);
        this.leds.push(led);
      }
    }
    this.screens.server = this.makeScreen(3.2, 1.6, 16, 1.6, -6, Math.PI, 512, 256);
    // akademi: kitaplık, holo masa, ekran
    for (const z of [-1.5, 2, 5.5, 9]) this.box(0.5, 2.4, 2.6, wood, 21.6, 1.2, z);
    const holo = new THREE.Mesh(new THREE.CylinderGeometry(1.4, 1.4, 0.1, 40),
      new THREE.MeshStandardMaterial({ color: "#1b4d46", emissive: "#2ee6c1", emissiveIntensity: 0.25 }));
    holo.position.set(15.5, 0.75, 4);
    this.scene.add(holo);
    this.holo = new THREE.Mesh(new THREE.IcosahedronGeometry(0.6, 1),
      new THREE.MeshBasicMaterial({ color: "#5cf2d0", wireframe: true, transparent: true, opacity: 0.7 }));
    this.holo.position.set(15.5, 1.7, 4);
    this.scene.add(this.holo);
    this.screens.academy = this.makeScreen(4.6, 1.8, 16, 1.7, -2.85, 0, 640, 250);
    // görev panosu (çalışma alanı)
    this.screens.board = this.makeScreen(5.4, 2.6, 4.5, 1.8, -3.6, 0, 640, 308);
    this.box(0.12, 0.6, 0.12, dark, 4.5, 0.3, -3.6);
    // dinlenme alanı: kanepe, sehpa, bitkiler
    this.box(4, 0.5, 1, this.material("#7a4b3a"), -16, 0.25, 13.3);
    this.box(4, 0.7, 0.3, this.material("#7a4b3a"), -16, 0.6, 13.75);
    this.box(1.6, 0.4, 0.9, wood, -16, 0.2, 11.5);
    const coffee = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.1, 0.18, 12), white);
    coffee.position.set(-16, 0.49, 11.5);
    this.scene.add(coffee);
    plant(-21, 9, 1.2);
    plant(-7, 13);
    // lobi: resepsiyon
    this.box(4, 1, 0.8, this.material("#20283a", { metalness: 0.4 }), 2, 0.5, 12.8);
    const logo = canvasTexture(512, 128);
    logo.ctx.fillStyle = "#d4af37";
    logo.ctx.font = "bold 72px 'Segoe UI', sans-serif";
    logo.ctx.textAlign = "center";
    logo.ctx.fillText("ALODBE", 256, 90);
    logo.texture.needsUpdate = true;
    const sign = new THREE.Mesh(new THREE.PlaneGeometry(3, 0.75), new THREE.MeshBasicMaterial({ map: logo.texture, transparent: true }));
    sign.position.set(2, 1.05, 13.21);
    sign.rotation.y = Math.PI;
    this.scene.add(sign);
    // gece aydınlatması: çalışma alanı ve odalarda ışık şeritleri (cam çerçeve üstünde, yukarıdan bakınca ince görünür)
    this.lampMat = new THREE.MeshStandardMaterial({ color: "#fff7e6", emissive: "#ffe2b0", emissiveIntensity: 0 });
    for (const [x, z, w] of [[-16, -13.6, 8], [-6, -13.6, 5], [4, -13.6, 4], [16, -13.6, 8], [21.7, 4.5, 0.2], [-14, 13.7, 8], [-21.7, 1.5, 0.2]]) {
      const strip = new THREE.Mesh(new THREE.BoxGeometry(w > 1 ? w : 0.12, 0.06, w > 1 ? 0.12 : 10), this.lampMat);
      strip.position.set(x, 3.0, z);
      this.scene.add(strip);
    }
  }

  makeScreen(w, h, x, y, z, rotY, cw, ch) {
    const tex = canvasTexture(cw, ch);
    const frame = new THREE.Mesh(new THREE.BoxGeometry(w + 0.1, h + 0.1, 0.06), this.material("#111", { metalness: 0.5 }));
    frame.position.set(x, y, z);
    frame.rotation.y = rotY;
    this.scene.add(frame);
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ map: tex.texture, toneMapped: false }));
    screen.position.set(0, 0, 0.035);
    frame.add(screen);
    return { ...tex, key: "" };
  }

  drawScreen(screen, key, draw) {
    if (!screen || screen.key === key) return;
    screen.key = key;
    const { ctx, canvas } = screen;
    ctx.fillStyle = "#0c1424";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    draw(ctx, canvas.width, canvas.height);
    screen.texture.needsUpdate = true;
  }

  // -- veri ------------------------------------------------------------------------------
  update(state) {
    this.state = state;
    for (const c of state.characters) {
      const robot = this.robots.get(c.employee);
      if (robot) robot.setState(c);
    }
    const byRoom = Object.fromEntries(state.characters.map((c) => [c.home, c]));
    for (const [room] of Object.entries(DESKS)) {
      const c = byRoom[room];
      if (!c) continue;
      const e = this.robots.get(c.employee).e;
      const away = c.room !== c.home;
      this.drawScreen(this.screens[room], `${c.state}|${c.detail}|${c.job_id}|${away}`, (ctx, w, h) => {
        ctx.fillStyle = e.color;
        ctx.fillRect(0, 0, w, 34);
        ctx.fillStyle = "#fff";
        ctx.font = "bold 22px 'Segoe UI', sans-serif";
        ctx.fillText(e.name, 10, 25);
        ctx.font = "20px 'Segoe UI', sans-serif";
        ctx.fillStyle = c.state === "working" ? "#7cf3c8" : c.state === "waiting" ? "#ffd166" : "#c9d4ea";
        ctx.fillText((STATE_LABEL[c.state] || c.state) + (c.job_id ? `  · Görev #${c.job_id}` : ""), 10, 64);
        ctx.fillStyle = "#e6eaf2";
        ctx.font = "18px 'Segoe UI', sans-serif";
        wrapText(ctx, c.detail || (away ? "Masada değil" : "Yeni görev bekliyor"), 10, 96, w - 20, 24, 4);
      });
    }
    const jobs = state.jobs || [];
    const jobColor = { running: "#7cf3c8", queued: "#9fb4ff", waiting_approval: "#ffd166", paused: "#c9d4ea",
      done: "#34c38f", failed: "#f46a6a", cancelled: "#8e99ad" };
    this.drawScreen(this.screens.board, JSON.stringify(jobs), (ctx, w) => {
      ctx.fillStyle = "#5b8cff";
      ctx.font = "bold 30px 'Segoe UI', sans-serif";
      ctx.fillText("GÖREV PANOSU", 16, 40);
      ctx.font = "21px 'Segoe UI', sans-serif";
      if (!jobs.length) { ctx.fillStyle = "#8e99ad"; ctx.fillText("Henüz görev yok", 16, 90); }
      jobs.slice(0, 6).forEach((j, i) => {
        ctx.fillStyle = jobColor[j.status] || "#fff";
        ctx.fillText(`#${j.id} ${j.status}`, 16, 84 + i * 37);
        ctx.fillStyle = "#e6eaf2";
        ctx.fillText(String(j.title).slice(0, 34), 200, 84 + i * 37);
        void w;
      });
    });
    const meeting = state.meeting;
    const inMeeting = state.characters.filter((c) => c.state === "meeting" || (c.state === "talking" && c.room === "toplanti"));
    this.drawScreen(this.screens.meeting, JSON.stringify([meeting, inMeeting.map((c) => c.employee)]), (ctx) => {
      ctx.fillStyle = "#d4af37";
      ctx.font = "bold 34px 'Segoe UI', sans-serif";
      ctx.fillText("TOPLANTI", 20, 46);
      ctx.fillStyle = "#e6eaf2";
      ctx.font = "26px 'Segoe UI', sans-serif";
      if (meeting) {
        wrapText(ctx, `#${meeting.id} ${meeting.topic} (${meeting.status === "running" ? "sürüyor" : "planlandı"})`, 20, 96, 720, 32, 2);
        ctx.fillStyle = "#9fb4ff";
        ctx.fillText("Katılımcılar: " + (inMeeting.map((c) => c.name).join(", ") || "—"), 20, 190);
      } else {
        ctx.fillStyle = "#8e99ad";
        ctx.fillText("Şu anda toplantı yok", 20, 100);
      }
    });
    const learners = state.characters.filter((c) => c.state === "learning");
    this.drawScreen(this.screens.academy, JSON.stringify(learners.map((c) => [c.employee, c.detail])), (ctx) => {
      ctx.fillStyle = "#5cf2d0";
      ctx.font = "bold 32px 'Segoe UI', sans-serif";
      ctx.fillText("AKADEMİ", 20, 44);
      ctx.font = "22px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#e6eaf2";
      if (!learners.length) ctx.fillText("Şu anda öğrenen yok", 20, 96);
      learners.slice(0, 5).forEach((c, i) => ctx.fillText(`${c.name}: ${(c.detail || "").slice(0, 40)}`, 20, 92 + i * 32));
    });
    const res = state.resources || {};
    const engine = state.engine || {};
    this.drawScreen(this.screens.server, JSON.stringify([res, engine]), (ctx, w) => {
      ctx.fillStyle = "#33ff99";
      ctx.font = "bold 28px 'Segoe UI', sans-serif";
      ctx.fillText("SUNUCU", 16, 38);
      ctx.font = "22px 'Segoe UI', sans-serif";
      ctx.fillStyle = "#e6eaf2";
      ctx.fillText(`Model: ${engine.model || "yüklü değil"} (${engine.state || "?"})`, 16, 80);
      ctx.fillText(`ALODBE RAM: ${res.alodbe_gb ?? "?"} / ${res.budget_gb ?? "?"} GB`, 16, 116);
      ctx.fillText(`Sistem RAM: %${Math.round(res.system_percent ?? 0)}  ·  CPU: %${Math.round(res.cpu_percent ?? 0)}`, 16, 152);
      const pct = Math.min(1, (res.alodbe_gb || 0) / (res.budget_gb || 10));
      ctx.fillStyle = "#26324a";
      ctx.fillRect(16, 180, w - 32, 22);
      ctx.fillStyle = pct > 0.85 ? "#f46a6a" : "#34c38f";
      ctx.fillRect(16, 180, (w - 32) * pct, 22);
    });
  }

  // -- gündüz / gece -------------------------------------------------------------------
  setDayMode(mode) {
    this.dayMode = mode;
    this.applyDayNight();
  }

  isNight() {
    if (this.dayMode === "day") return false;
    if (this.dayMode === "night") return true;
    const hour = new Date().getHours();
    return hour < 7 || hour >= 19;
  }

  applyDayNight() {
    const night = this.isNight();
    this.night = night;
    this.scene.background = new THREE.Color(night ? "#070a14" : "#bcd3ea");
    this.scene.fog.color.set(night ? "#070a14" : "#bcd3ea");
    this.hemi.intensity = night ? 0.75 : 1.0;
    this.sun.intensity = night ? 0.55 : 1.7;
    this.sun.color.set(night ? "#8fa8ff" : "#fff3e0");
    this.windowMat.color.set(night ? "#1a2550" : "#9cc8ff");
    this.windowMat.emissive.set(night ? "#1a2550" : "#cfe6ff");
    this.lampMat.emissiveIntensity = night ? 1.6 : 0.1;
    for (const light of this.lampLights) light.intensity = night ? 14 : 0;
  }

  // -- etkileşim ------------------------------------------------------------------------
  pick(clientX, clientY) {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.set(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects([...this.robots.values()].map((r) => r.hit), false);
    return hits.length ? hits[0].object.userData.employee : null;
  }

  // Test/teşhis: sahneyi çizip ortadaki satırdan farklı renk sayısını döndürür (boş tuval kontrolü).
  sampleColors() {
    this.renderer.render(this.scene, this.camera);
    const gl = this.renderer.getContext();
    const w = gl.drawingBufferWidth;
    const h = gl.drawingBufferHeight;
    const px = new Uint8Array(4);
    const colors = new Set();
    for (let i = 1; i < 40; i += 1) {
      gl.readPixels(Math.floor((w * i) / 40), Math.floor((h * i) / 40), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
      colors.add(px.slice(0, 3).join(","));
    }
    return colors.size;
  }

  screenPosition(id) {
    const robot = this.robots.get(id);
    if (!robot) return null;
    const v = new THREE.Vector3();
    robot.body.getWorldPosition(v);
    v.project(this.camera);
    const rect = this.renderer.domElement.getBoundingClientRect();
    return { x: rect.left + ((v.x + 1) / 2) * rect.width, y: rect.top + ((1 - v.y) / 2) * rect.height };
  }

  focus(id) {
    const robot = this.robots.get(id);
    if (!robot) return;
    const p = robot.group.position;
    this.userMoved = true;
    this.controls.target.set(p.x, 0.5, p.z);
    this.camera.position.set(p.x, 9, p.z + 11);
    this.controls.update();
  }

  resize() {
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    if (!this.userMoved) this.fitView();
  }

  fitView() {
    // Masaüstü (en/boy >= 1.45) için ayarlı görünüm; dar ekranda mesafe ölçülü artar (karekök, en fazla 1.8 kat):
    // telefonda çalışma alanı okunur kalır, kenar odalar iki parmakla kaydırılarak görülür.
    const factor = Math.min(1.8, Math.max(1, Math.sqrt(1.45 / this.camera.aspect)));
    this.controls.target.set(-2, 0, -0.5);
    this.camera.position.set(-2, 21 * factor, -0.5 + 23.5 * factor);
    if (this.scene.fog) { this.scene.fog.near = 60 * factor; this.scene.fog.far = 120 * factor; }
    this.controls.update();
  }

  setVisible(visible) {
    this.visible = visible;
  }

  loop(now) {
    this.raf = requestAnimationFrame(this.loop);
    if (!this.visible || document.hidden) { this.lastFrame = now; return; }
    const minDelta = 1000 / this.q.fps - 1;
    if (now - this.lastFrame < minDelta) return;
    const dt = Math.min(0.1, (now - (this.lastFrame || now)) / 1000);
    this.lastFrame = now;
    const t = now / 1000;
    if (this.night !== this.isNight()) this.applyDayNight();
    for (const robot of this.robots.values()) robot.update(dt, t);
    if (this.holo) this.holo.rotation.y += dt * 0.6;
    const busy = this.state && this.state.engine && this.state.engine.state === "ready";
    const speed = busy ? 8 : 2;
    this.leds.forEach((led, i) => { led.visible = Math.sin(t * speed + i * 1.7) > -0.3; });
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
    this.frames = (this.frames || 0) + 1;
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.resizeObserver.disconnect();
    this.controls.dispose();
    this.scene.traverse((obj) => {
      if (obj.geometry) obj.geometry.dispose();
      if (obj.material) {
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) { if (m.map) m.map.dispose(); m.dispose(); }
      }
    });
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}

// -- WebGL yoksa 2D yedek görünüm ------------------------------------------------------------
export class Office2D {
  constructor(container, employees, { onSelect = () => {} } = {}) {
    this.container = container;
    this.employees = employees;
    this.onSelect = onSelect;
    this.root = document.createElement("div");
    this.root.className = "office2d";
    for (const [id, r] of Object.entries(ROOMS)) {
      const room = document.createElement("div");
      room.className = "office2d-room";
      room.dataset.room = id;
      Object.assign(room.style, this.rect(r.x - r.w / 2, r.z - r.d / 2, r.w, r.d));
      room.style.background = r.floor;
      const label = document.createElement("span");
      label.textContent = r.name;
      room.append(label);
      this.root.append(room);
    }
    this.dots = new Map();
    employees.forEach((e, i) => {
      const dot = document.createElement("button");
      dot.className = "office2d-bot";
      dot.style.background = e.color;
      dot.style.borderColor = e.accent;
      dot.title = e.name;
      dot.dataset.employee = e.id;
      dot.textContent = e.name.replace("ALODBE-", "").slice(0, 2);
      dot.addEventListener("click", () => this.onSelect(e.id));
      this.root.append(dot);
      this.dots.set(e.id, { dot, index: i });
      this.place(e.id, homePosition(e.room));
    });
    container.append(this.root);
  }

  rect(x, z, w, d) {
    return { left: `${((x + 22) / 44) * 100}%`, top: `${((z + 14) / 28) * 100}%`, width: `${(w / 44) * 100}%`, height: `${(d / 28) * 100}%` };
  }

  place(id, [x, z]) {
    const { dot } = this.dots.get(id);
    dot.style.left = `calc(${((x + 22) / 44) * 100}% - 16px)`;
    dot.style.top = `calc(${((z + 14) / 28) * 100}% - 16px)`;
  }

  update(state) {
    for (const c of state.characters) {
      const entry = this.dots.get(c.employee);
      if (!entry) continue;
      const spot = SPOTS[c.room] ? SPOTS[c.room][entry.index % SPOTS[c.room].length] : homePosition(c.home);
      this.place(c.employee, spot);
      entry.dot.dataset.state = c.state;
      entry.dot.title = `${c.name} — ${STATE_LABEL[c.state] || c.state}${c.detail ? ": " + c.detail : ""}`;
    }
  }

  screenPosition(id) {
    const rect = this.dots.get(id).dot.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  }

  setVisible() {}
  setDayMode() {}
  focus() {}
  dispose() { this.root.remove(); }
}
