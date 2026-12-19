// SPDX-License-Identifier: MIT
// Engine A Architectural CAD Core (Three.js) — adapted from Aaryan1524/Visualize v3.2.0 (MIT License).
// Provides strict monochrome Color Lock materials, architectural EdgesGeometry lines,
// volumetric GLSL fBM airVolume() shader for container duct airflow, and deterministic stage control.

import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

/* -------------------------------------------------------------------------- */
/*  Color Lock & Semantic Accent Tokens                                       */
/* -------------------------------------------------------------------------- */

export const MONOCHROME_TOKENS = Object.freeze({
  clayLight: 0xf1f0ea,
  clayMid: 0xd6d4cc,
  clayDark: 0x9b9991,
  graphite: 0x4b4e54,
});

export const SEMANTIC_ACCENTS = Object.freeze({
  coldAirCyan: 0x06b6d4,
  coldAirMist: 0x67e8f9,
  warmReturnOrange: 0xf97316,
  warmReturnGlow: 0xfdba74,
  redLoadLine: 0xef4444,
  blueprintBgTop: 0x0a1628,
  blueprintBgBottom: 0x0d1f3c,
});

export const ARCHITECTURAL_EDGE_COLOR = 0x2d3036;
export const ARCHITECTURAL_EDGE_OPACITY = 0.44;
export const XRAY_EDGE_GLOW_COLOR = 0x06b6d4;
export const XRAY_EDGE_GLOW_OPACITY = 0.72;

/**
 * Create a Dark Technical Blueprint translucent X-Ray glass material with cyan edge glow
 * (informed by CloudAI-X/threejs-skills PBR & glass material guidance).
 */
export function createXRayGlassMaterial(opts = {}) {
  const mat = new THREE.MeshPhysicalMaterial({
    color: opts.color ?? 0x1e3a5f,
    emissive: opts.emissive ?? 0x06b6d4,
    emissiveIntensity: opts.emissiveIntensity ?? 0.14,
    roughness: opts.roughness ?? 0.18,
    metalness: opts.metalness ?? 0.1,
    transmission: opts.transmission ?? 0.0,
    transparent: true,
    opacity: opts.opacity ?? 0.24,
    depthWrite: false,
    side: opts.side ?? THREE.DoubleSide,
  });
  mat.userData.isXRayGlass = true;
  mat.userData.baseOpacity = opts.opacity ?? 0.24;
  return mat;
}

/**
 * Generate a Dark Technical Blueprint gradient (#0A1628 -> #0D1F3C) with 1px cyan (#06B6D4,
 * opacity 0.15) blueprint grid texture for WebGL scene.background.
 */
export function createDarkBlueprintBackdropTexture(width = 1080, height = 1920) {
  if (typeof document === "undefined") return null;
  const cv = document.createElement("canvas");
  cv.width = width;
  cv.height = height;
  const ctx = cv.getContext("2d");
  if (!ctx) return null;

  const grad = ctx.createLinearGradient(0, 0, 0, height);
  grad.addColorStop(0, "#0A1628");
  grad.addColorStop(1, "#0D1F3C");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, width, height);

  // 1px cyan technical blueprint grid at opacity 0.15
  const step = 48;
  ctx.strokeStyle = "rgba(6, 182, 212, 0.15)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 0.5; x < width; x += step) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
  }
  for (let y = 0.5; y < height; y += step) {
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
  }
  ctx.stroke();

  // Subtle major crosshair ticks every 4 cells
  ctx.strokeStyle = "rgba(6, 182, 212, 0.26)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 0.5; x < width; x += step * 4) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
  }
  for (let y = 0.5; y < height; y += step * 4) {
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
  }
  ctx.stroke();

  const tex = new THREE.CanvasTexture(cv);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Create a matte-clay or satin-graphite architectural CAD material locked to
 * the 4 monochrome Color Lock tokens (`clayLight`, `clayMid`, `clayDark`, `graphite`).
 */
export function createClayMaterial(tone = "clayLight", opts = {}) {
  if (!(tone in MONOCHROME_TOKENS)) {
    throw new Error(`Invalid Color Lock tone '${tone}'. Allowed: ${Object.keys(MONOCHROME_TOKENS).join(", ")}`);
  }
  const isGraphite = tone === "graphite";
  const mat = new THREE.MeshStandardMaterial({
    color: MONOCHROME_TOKENS[tone],
    roughness: opts.roughness ?? (isGraphite ? 0.54 : 0.78),
    metalness: opts.metalness ?? (isGraphite ? 0.24 : 0.06),
    side: opts.side ?? THREE.FrontSide,
    transparent: Boolean(opts.transparent),
    opacity: opts.opacity ?? 1.0,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1,
  });
  mat.userData.tone = tone;
  mat.userData.baseOpacity = opts.opacity ?? 1.0;
  return mat;
}

/**
 * Attach crisp muted architectural charcoal contour lines (`EdgesGeometry`)
 * to a structural CAD mesh.
 */
export function addArchitecturalEdges(mesh, thresholdDeg = 18, opts = {}) {
  const edgeGeo = new THREE.EdgesGeometry(mesh.geometry, thresholdDeg);
  const baseOpacity = opts.opacity ?? ARCHITECTURAL_EDGE_OPACITY;
  const lineMat = new THREE.LineBasicMaterial({
    color: opts.color ?? ARCHITECTURAL_EDGE_COLOR,
    transparent: true,
    opacity: baseOpacity,
    depthWrite: false,
  });
  lineMat.userData.isArchitecturalEdge = true;
  lineMat.userData.baseOpacity = baseOpacity;

  const lines = new THREE.LineSegments(edgeGeo, lineMat);
  lines.name = `${mesh.name || "cad_solid"}_edges`;
  lines.renderOrder = 2;
  mesh.add(lines);
  return lines;
}

/**
 * Build a solid structural CAD box plate locked to monochrome Color Lock with contour edges.
 */
export function boxPlate({
  width,
  height,
  depth,
  tone = "clayMid",
  name = "plate",
  roughness,
  metalness,
  edgeThresholdDeg = 18,
}) {
  const geo = new THREE.BoxGeometry(width, height, depth);
  const mat = createClayMaterial(tone, { roughness, metalness });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.name = name;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  addArchitecturalEdges(mesh, edgeThresholdDeg);
  return mesh;
}

/* -------------------------------------------------------------------------- */
/*  Volumetric GLSL fBM Airflow Primitive: airVolume()                        */
/*  Adapted from Aaryan1524/Visualize v3.2.0 `airVolume()` for rectangular    */
/*  container channels (T-bar floor supply, cargo risers, ceiling return).    */
/* -------------------------------------------------------------------------- */

const AIR_VOLUME_VERT = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalView;
  void main() {
    vUv = uv;
    vNormalView = normalize(normalMatrix * normal);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

const AIR_VOLUME_FRAG = /* glsl */ `
  varying vec2 vUv;
  varying vec3 vNormalView;

  uniform float uTime;
  uniform float uOpacity;
  uniform float uLayerPhase;
  uniform float uFlowDir;
  uniform float uReachFrac;
  uniform float uShortCircuit;
  uniform float uDarkMode;
  uniform vec3 uColor;
  uniform vec3 uSecondary;

  float hash3(vec3 p) {
    p = fract(p * 0.3183099 + vec3(0.11, 0.17, 0.23));
    p *= 17.0;
    return fract(p.x * p.y * p.z * (p.x + p.y + p.z));
  }

  float noise3(vec3 x) {
    vec3 i = floor(x);
    vec3 f = fract(x);
    f = f * f * (3.0 - 2.0 * f);
    return mix(
      mix(
        mix(hash3(i + vec3(0.0, 0.0, 0.0)), hash3(i + vec3(1.0, 0.0, 0.0)), f.x),
        mix(hash3(i + vec3(0.0, 1.0, 0.0)), hash3(i + vec3(1.0, 1.0, 0.0)), f.x),
        f.y
      ),
      mix(
        mix(hash3(i + vec3(0.0, 0.0, 1.0)), hash3(i + vec3(1.0, 0.0, 1.0)), f.x),
        mix(hash3(i + vec3(0.0, 1.0, 1.0)), hash3(i + vec3(1.0, 1.0, 1.0)), f.x),
        f.y
      ),
      f.z
    );
  }

  float fbm(vec3 p) {
    float v = 0.0;
    float a = 0.54;
    for (int i = 0; i < 4; i++) {
      v += a * noise3(p);
      p = p * 2.05 + vec3(1.7, 3.1, 2.3);
      a *= 0.5;
    }
    return v;
  }

  void main() {
    float axial = clamp(vUv.x, 0.0, 1.0);
    float span = clamp(vUv.y, 0.0, 1.0);

    // Respect effective axial reach (e.g. collapses from 1.0 to 0.35 on Red Load Line breach)
    float reachMask = 1.0 - smoothstep(max(0.08, uReachFrac - 0.14), min(1.0, uReachFrac + 0.04), axial);

    float flowCoord = axial * 3.8 - uTime * 1.35 * uFlowDir + uLayerPhase * 1.9;
    vec3 coord = vec3(flowCoord, span * 2.6 + uLayerPhase, uLayerPhase * 0.7);
    float warp = fbm(coord * 0.9);
    vec3 warped = coord + vec3(warp * 0.65, (warp - 0.5) * 0.72, (0.5 - warp) * 0.5);
    float mist = fbm(warped);
    float streaks = fbm(vec3(axial * 2.4 - uTime * 1.95 * uFlowDir, span * 5.2, uLayerPhase));
    float density = smoothstep(0.22, 0.84, mist * 0.62 + streaks * 0.46);

    float nz = abs(normalize(vNormalView).z);
    float opticalDepth = mix(1.18, 0.42, pow(nz, 1.1));
    float edgeFeather = smoothstep(0.0, 0.12, axial) * (1.0 - smoothstep(0.86, 1.0, axial));
    float spanFeather = smoothstep(0.0, 0.14, span) * (1.0 - smoothstep(0.86, 1.0, span));

    vec3 baseCol = mix(uColor, uSecondary, clamp(0.24 + streaks * 0.65, 0.0, 1.0));
    vec3 col = mix(baseCol, baseCol * 1.18, uDarkMode);

    float boost = mix(1.0, 1.16, uShortCircuit);
    float alpha = density * opticalDepth * edgeFeather * spanFeather * reachMask * uOpacity * boost;
    if (alpha < 0.005) discard;
    gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.62));
  }
`;

const AIR_PUFF_VERT = /* glsl */ `
  attribute float aSize;
  attribute float aAlpha;
  varying float vAlpha;
  uniform float uPixelRatio;
  void main() {
    vAlpha = aAlpha;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    gl_PointSize = clamp(aSize * uPixelRatio, 10.0, 130.0);
  }
`;

const AIR_PUFF_FRAG = /* glsl */ `
  varying float vAlpha;
  uniform float uOpacity;
  uniform float uDarkMode;
  uniform vec3 uColor;
  uniform vec3 uSecondary;
  void main() {
    vec2 p = (gl_PointCoord - 0.5) * 2.0;
    p.x *= 0.62;
    p.y *= 1.15;
    float r2 = dot(p, p);
    if (r2 > 1.0) discard;
    float soft = exp(-r2 * 2.7) * pow(1.0 - r2, 1.5);
    vec3 col = mix(mix(uColor, uSecondary, 0.35), mix(uColor, uSecondary, 0.7) * 1.15, uDarkMode);
    float a = soft * vAlpha * uOpacity;
    if (a < 0.004) discard;
    gl_FragColor = vec4(col, clamp(a, 0.0, 0.24));
  }
`;

/**
 * Volumetric GLSL fBM airflow ribbon + billowing Gaussian vapor puffs for
 * container channels (T-bar floor supply, vertical risers, ceiling return, hot zones).
 */
export function airVolume(opts = {}) {
  const group = new THREE.Group();
  group.name = opts.name || "airVolume";
  group.userData.isAirVolume = true;

  const length = Math.max(0.2, opts.length ?? 10.0);
  const height = Math.max(0.08, opts.height ?? 0.35);
  const depth = Math.max(0.1, opts.depth ?? 1.8);
  const x0 = opts.x0 ?? -length / 2;
  const y0 = opts.y0 ?? 0;
  const z0 = opts.z0 ?? 0;
  const flowDir = opts.flowDir ?? 1; // +1 toward rear doors, -1 returning to evaporator
  const baseOpacity = opts.opacity ?? 0.42;
  const baseSpeed = opts.speed ?? 0.85;
  const colorHex = opts.color ?? SEMANTIC_ACCENTS.coldAirCyan;
  const secondaryHex = opts.secondaryColor ?? SEMANTIC_ACCENTS.coldAirMist;
  const orientation = opts.orientation ?? "horizontal"; // "horizontal" | "vertical"

  const shellMaterials = [];
  const layerOffsets = [-0.34, 0.0, 0.34];
  const layerWeights = [0.46, 0.64, 0.46];

  for (let i = 0; i < layerOffsets.length; i++) {
    const geo =
      orientation === "vertical"
        ? new THREE.PlaneGeometry(height, length, 24, 36)
        : new THREE.PlaneGeometry(length, depth, 48, 16);

    const mat = new THREE.ShaderMaterial({
      vertexShader: AIR_VOLUME_VERT,
      fragmentShader: AIR_VOLUME_FRAG,
      uniforms: {
        uTime: { value: 0 },
        uOpacity: { value: baseOpacity * layerWeights[i] },
        uLayerPhase: { value: i * 1.43 },
        uFlowDir: { value: flowDir },
        uReachFrac: { value: 1.0 },
        uShortCircuit: { value: 0.0 },
        uDarkMode: { value: 1.0 },
        uColor: { value: new THREE.Color(colorHex) },
        uSecondary: { value: new THREE.Color(secondaryHex) },
      },
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    mat.userData.layerWeight = layerWeights[i];
    shellMaterials.push(mat);

    const mesh = new THREE.Mesh(geo, mat);
    mesh.name = `${group.name}_layer_${i}`;
    mesh.renderOrder = 3;
    if (orientation === "vertical") {
      mesh.rotation.z = Math.PI / 2;
      mesh.position.set(x0 + length / 2, y0 + height / 2, z0 + layerOffsets[i] * depth);
    } else {
      mesh.rotation.x = -Math.PI / 2;
      mesh.position.set(x0 + length / 2, y0 + layerOffsets[i] * height, z0);
    }
    group.add(mesh);
  }

  const puffCount = Math.max(16, Math.round(opts.puffCount ?? 96));
  const puffPositions = new Float32Array(puffCount * 3);
  const puffSizes = new Float32Array(puffCount);
  const puffAlphas = new Float32Array(puffCount);

  const puffs = [];
  for (let i = 0; i < puffCount; i++) {
    puffs.push({
      phase: (i * 0.6180339887) % 1,
      lateral: ((i * 7 + 3) * 0.381966) % 1 - 0.5,
      vertical: ((i * 11 + 5) * 0.271828) % 1 - 0.5,
      speedJitter: 0.8 + 0.4 * (((i * 13 + 2) * 0.414213) % 1),
      size: 36 + 34 * (((i * 17 + 1) * 0.314159) % 1),
    });
  }

  const puffGeo = new THREE.BufferGeometry();
  const posAttr = new THREE.BufferAttribute(puffPositions, 3);
  const sizeAttr = new THREE.BufferAttribute(puffSizes, 1);
  const alphaAttr = new THREE.BufferAttribute(puffAlphas, 1);
  puffGeo.setAttribute("position", posAttr);
  puffGeo.setAttribute("aSize", sizeAttr);
  puffGeo.setAttribute("aAlpha", alphaAttr);

  const puffMat = new THREE.ShaderMaterial({
    vertexShader: AIR_PUFF_VERT,
    fragmentShader: AIR_PUFF_FRAG,
    uniforms: {
      uPixelRatio: {
        value: typeof window !== "undefined" ? Math.min(2, window.devicePixelRatio || 1) : 1,
      },
      uOpacity: { value: baseOpacity * 0.45 },
      uDarkMode: { value: 1.0 },
      uColor: { value: new THREE.Color(colorHex) },
      uSecondary: { value: new THREE.Color(secondaryHex) },
    },
    transparent: true,
    depthWrite: false,
  });

  const points = new THREE.Points(puffGeo, puffMat);
  points.name = `${group.name}_puffs`;
  points.renderOrder = 4;
  points.frustumCulled = false;
  group.add(points);

  const update = (absTimeSec, updateOpts = {}) => {
    const speedScale = updateOpts.speedScale ?? 1.0;
    const opacityScale = Math.max(0, Math.min(2, updateOpts.opacityScale ?? 1.0));
    const reachFrac = Math.max(0.1, Math.min(1.0, updateOpts.reachFrac ?? 1.0));
    const shortCircuit = Math.max(0, Math.min(1.0, updateOpts.shortCircuit ?? 0.0));
    const simTime = absTimeSec * baseSpeed * speedScale;

    if (updateOpts.colorHex !== undefined) {
      for (const sm of shellMaterials) sm.uniforms.uColor.value.setHex(updateOpts.colorHex);
      puffMat.uniforms.uColor.value.setHex(updateOpts.colorHex);
    }

    const effOpacity = baseOpacity * opacityScale;
    for (const sm of shellMaterials) {
      sm.uniforms.uTime.value = simTime;
      sm.uniforms.uReachFrac.value = reachFrac;
      sm.uniforms.uShortCircuit.value = shortCircuit;
      sm.uniforms.uOpacity.value = effOpacity * sm.userData.layerWeight;
    }
    puffMat.uniforms.uOpacity.value = effOpacity * 0.36;

    for (let i = 0; i < puffs.length; i++) {
      const p = puffs[i];
      const rawPhase = (p.phase + simTime * 0.45 * p.speedJitter * flowDir) % 1;
      const t = rawPhase < 0 ? rawPhase + 1 : rawPhase;
      const effT = t * reachFrac;

      if (orientation === "vertical") {
        puffPositions[i * 3] = x0 + effT * length;
        puffPositions[i * 3 + 1] = y0 + t * height;
        puffPositions[i * 3 + 2] = z0 + p.lateral * depth * 0.85;
      } else {
        puffPositions[i * 3] = x0 + effT * length;
        puffPositions[i * 3 + 1] = y0 + p.vertical * height * 0.7;
        puffPositions[i * 3 + 2] = z0 + p.lateral * depth * 0.85;
      }
      puffSizes[i] = p.size * (0.85 + 0.3 * Math.sin(t * Math.PI));
      puffAlphas[i] = Math.sin(t * Math.PI) * (opacityScale > 0.01 ? 1.0 : 0.0);
    }
    posAttr.needsUpdate = true;
    sizeAttr.needsUpdate = true;
    alphaAttr.needsUpdate = true;
  };

  return { group, update };
}

/**
 * Project a 3D world position to 2D canvas pixel coordinates for projected_anchors.json.
 */
export function projectObjectAnchor(object3d, camera, width, height) {
  const worldPos = new THREE.Vector3();
  object3d.getWorldPosition(worldPos);
  const ndc = worldPos.clone().project(camera);
  const visible = ndc.z >= -1 && ndc.z <= 1;
  const sx = Math.round(((ndc.x + 1) * 0.5) * width);
  const sy = Math.round(((1 - ndc.y) * 0.5) * height);
  const depthM = Number(camera.position.distanceTo(worldPos).toFixed(3));
  return {
    visible,
    screen_xy: [sx, sy],
    ndc_xy: [Number(((ndc.x + 1) * 0.5).toFixed(4)), Number(((1 - ndc.y) * 0.5).toFixed(4))],
    depth_m: depthM,
  };
}

/**
 * Create the architectural CAD Three.js studio stage with deterministic rendering
 * (`preserveDrawingBuffer: true`) for headless Chromium 1080x1920 capture.
 */
export function createStudioStage(containerEl, opts = {}) {
  const width = opts.width ?? (containerEl.clientWidth || 1080);
  const height = opts.height ?? (containerEl.clientHeight || 1920);
  const bgHex = opts.backgroundHex ?? SEMANTIC_ACCENTS.blueprintBgTop;
  const darkBlueprint = opts.darkBlueprint !== false;

  const scene = new THREE.Scene();
  const blueprintTex = darkBlueprint ? createDarkBlueprintBackdropTexture(width, height) : null;
  scene.background = blueprintTex || new THREE.Color(bgHex);

  const camera = new THREE.PerspectiveCamera(opts.fov ?? 36, width / height, 0.1, 120);
  camera.position.set(11.5, 4.6, 13.5);

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    alpha: false,
    preserveDrawingBuffer: true,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(opts.pixelRatio ?? 1);
  renderer.setSize(width, height, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.domElement.style.width = "100%";
  renderer.domElement.style.height = "100%";
  renderer.domElement.style.display = "block";
  containerEl.appendChild(renderer.domElement);

  const pmrem = new THREE.PMREMGenerator(renderer);
  const envTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
  scene.environment = envTarget.texture;
  scene.environmentIntensity = 0.55;

  // Three-point architectural lighting rig
  const keyLight = new THREE.DirectionalLight(0xfffaf2, 1.85);
  keyLight.position.set(10, 14, 12);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(2048, 2048);
  keyLight.shadow.bias = -0.0004;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight(0xbfe3ff, 0.85);
  fillLight.position.set(-12, 7, -6);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight(0xdbeafe, 0.95);
  rimLight.position.set(0, 9, -14);
  scene.add(rimLight);

  const hemi = new THREE.HemisphereLight(0xe2e8f0, 0x0f172a, 0.55);
  scene.add(hemi);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = false;
  controls.target.set(0, 1.25, 0);
  controls.update();

  const root = new THREE.Group();
  root.name = "engine_a_root";
  scene.add(root);

  // Subtle 3D technical blueprint floor reference grid (cyan #06B6D4 @ 0.15 opacity)
  if (darkBlueprint) {
    const floorGrid = new THREE.GridHelper(28, 28, SEMANTIC_ACCENTS.coldAirCyan, SEMANTIC_ACCENTS.coldAirCyan);
    floorGrid.name = "technical_blueprint_floor_grid";
    floorGrid.position.set(0, -0.14, 0);
    const mats = Array.isArray(floorGrid.material) ? floorGrid.material : [floorGrid.material];
    for (const m of mats) {
      m.transparent = true;
      m.opacity = 0.15;
      m.depthWrite = false;
    }
    scene.add(floorGrid);
  }

  const setCameraPose = (pos, target, zoom = 1.0) => {
    camera.position.set(pos[0], pos[1], pos[2]);
    controls.target.set(target[0], target[1], target[2]);
    camera.zoom = zoom;
    camera.updateProjectionMatrix();
    controls.update();
  };

  const resize = (w, h) => {
    camera.aspect = w / Math.max(1, h);
    camera.updateProjectionMatrix();
    renderer.setSize(w, h, false);
  };

  const render = () => {
    renderer.render(scene, camera);
  };

  const dispose = () => {
    controls.dispose();
    envTarget.dispose();
    pmrem.dispose();
    renderer.dispose();
  };

  return { scene, camera, renderer, controls, root, setCameraPose, resize, render, dispose };
}
