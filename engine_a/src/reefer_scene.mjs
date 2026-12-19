// SPDX-License-Identifier: MIT
// 40'HC Reefer Container X-Ray CAD Scene (Engine A: Three.js + GLSL airVolume()).
// Driven exclusively by simModel() SSOT for cutaway sweep, T-bar floor cold supply (#06B6D4),
// warm ceiling return (#F97316), and Red Load Line short-circuit hotspot transitions.

import * as THREE from "three";
import {
  SEMANTIC_ACCENTS,
  XRAY_EDGE_GLOW_COLOR,
  XRAY_EDGE_GLOW_OPACITY,
  addArchitecturalEdges,
  airVolume,
  boxPlate,
  createClayMaterial,
  createStudioStage,
  createXRayGlassMaterial,
  projectObjectAnchor,
} from "./engine_a_core.mjs";
import { BEATS, REEFER_CONSTANTS, evaluateTimeline, simModel } from "./sim_model.mjs";

// Scaled 3D scene dimensions (1 unit = 1 meter, centered at X=0, floor bottom at Y=0)
const L = REEFER_CONSTANTS.interiorLengthM; // 11.58 m interior cargo bay
const W = REEFER_CONSTANTS.interiorWidthM;  // 2.29 m
const H = REEFER_CONSTANTS.interiorHeightM; // 2.54 m
const WALL_T = 0.11;                        // Polyurethane insulated wall thickness
const EVAP_LEN = 0.62;                      // Front evaporator / reefer machinery bulkhead
const TBAR_H = 0.085;                       // Visual scale of 65mm T-bar extrusion for 9:16 legibility
const RED_LINE_Y = H - 0.16;                // 125mm ceiling clearance Red Load Line

export const CAMERA_PRESETS = Object.freeze({
  hero_40hc: { pos: [9.8, 4.2, 13.8], target: [0.0, 1.3, 0.0] },
  xray_shell: { pos: [7.2, 3.6, 11.6], target: [-0.4, 1.25, 0.0] },
  tbar_floor_closeup: { pos: [-2.4, 0.95, 5.2], target: [-2.2, 0.35, 0.0] },
  airflow_circulation: { pos: [0.6, 2.35, 12.6], target: [0.0, 1.28, 0.0] },
  red_load_line_shortcircuit: { pos: [2.2, 2.65, 11.4], target: [0.8, 1.65, 0.0] },
  rear_cargo_takeaway: { pos: [8.8, 3.8, 13.0], target: [0.2, 1.3, 0.0] },
});

function buildTBarFloor() {
  const group = new THREE.Group();
  group.name = "tbar_floor_assembly";

  // Insulated bottom subfloor slab (clayDark)
  const subfloor = boxPlate({
    width: L + EVAP_LEN + WALL_T * 2,
    height: 0.12,
    depth: W + WALL_T * 2,
    tone: "clayDark",
    name: "reefer_subfloor",
  });
  subfloor.position.set(-EVAP_LEN * 0.5, -0.06, 0);
  group.add(subfloor);

  // Extruded aluminum T-bar rails along the full 40'HC interior length (clayMid)
  const railCount = 12;
  const usableW = W - 0.24;
  for (let i = 0; i < railCount; i++) {
    const z = -usableW / 2 + (i / (railCount - 1)) * usableW;
    // Vertical stem of T-bar
    const stem = boxPlate({
      width: L,
      height: TBAR_H * 0.72,
      depth: 0.032,
      tone: "clayMid",
      name: `tbar_stem_${i}`,
    });
    stem.position.set(0, TBAR_H * 0.36, z);
    group.add(stem);

    // Top flange of T-bar supporting pallets
    const flange = boxPlate({
      width: L,
      height: TBAR_H * 0.28,
      depth: 0.095,
      tone: "clayLight",
      name: `tbar_flange_${i}`,
    });
    flange.position.set(0, TBAR_H * 0.86, z);
    group.add(flange);
  }
  return group;
}

function buildEvaporatorUnit() {
  const group = new THREE.Group();
  group.name = "evaporator_machinery_unit";
  const frontX = -L / 2 - EVAP_LEN / 2;

  // Main refrigeration machinery housing (graphite)
  const housing = boxPlate({
    width: EVAP_LEN,
    height: H + WALL_T * 2,
    depth: W + WALL_T * 2,
    tone: "graphite",
    name: "evaporator_housing",
  });
  housing.position.set(frontX, H / 2, 0);
  group.add(housing);

  // Interior return-air baffle plate (clayDark)
  const baffle = boxPlate({
    width: 0.06,
    height: H - 0.56,
    depth: W - 0.12,
    tone: "clayDark",
    name: "evaporator_baffle",
  });
  baffle.position.set(-L / 2 + 0.06, H * 0.52, 0);
  group.add(baffle);

  // Twin bottom supply blower fans (graphite + spinning blades)
  const fans = [];
  for (const zOff of [-0.52, 0.52]) {
    const shroudGeo = new THREE.CylinderGeometry(0.24, 0.24, 0.14, 24);
    const shroud = new THREE.Mesh(shroudGeo, createClayMaterial("graphite", { metalness: 0.35 }));
    shroud.rotation.z = Math.PI / 2;
    shroud.position.set(-L / 2 + 0.05, 0.24, zOff);
    addArchitecturalEdges(shroud, 24);
    group.add(shroud);

    const rotor = new THREE.Group();
    rotor.position.set(-L / 2 + 0.11, 0.24, zOff);
    for (let b = 0; b < 6; b++) {
      const blade = new THREE.Mesh(
        new THREE.BoxGeometry(0.03, 0.21, 0.05),
        createClayMaterial("clayLight", { roughness: 0.45 }),
      );
      blade.rotation.x = (b / 6) * Math.PI * 2;
      blade.position.y = Math.cos(blade.rotation.x) * 0.09;
      blade.position.z = Math.sin(blade.rotation.x) * 0.09;
      rotor.add(blade);
    }
    group.add(rotor);
    fans.push(rotor);
  }

  return { group, fans };
}

function buildInsulatedShell() {
  const group = new THREE.Group();
  group.name = "insulated_polyurethane_shell";

  // Rear structural door frame (clayDark)
  const rearDoor = boxPlate({
    width: WALL_T,
    height: H + WALL_T * 2,
    depth: W + WALL_T * 2,
    tone: "clayDark",
    name: "rear_insulated_doors",
  });
  rearDoor.position.set(L / 2 + WALL_T / 2, H / 2, 0);
  group.add(rearDoor);

  // Back wall (always visible in cross-section, clayLight exterior + clayMid foam core)
  const backWall = boxPlate({
    width: L,
    height: H,
    depth: WALL_T,
    tone: "clayLight",
    name: "back_insulated_wall",
  });
  backWall.position.set(0, H / 2, -W / 2 - WALL_T / 2);
  group.add(backWall);

  // Ceiling slab (polyurethane insulated roof, clayLight)
  const roof = boxPlate({
    width: L + WALL_T,
    height: WALL_T,
    depth: W + WALL_T * 2,
    tone: "clayLight",
    name: "insulated_roof_panel",
  });
  roof.position.set(WALL_T * 0.5, H + WALL_T / 2, 0);
  group.add(roof);

  // Cutaway front wall panels — Dark Technical Blueprint translucent X-Ray glass shell with cyan edge glow
  const sliceCount = 10;
  const sliceWidth = L / sliceCount;
  const frontSlices = [];
  for (let i = 0; i < sliceCount; i++) {
    const x = -L / 2 + (i + 0.5) * sliceWidth;
    const mat = createXRayGlassMaterial({ opacity: 0.34 });
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(sliceWidth - 0.015, H, WALL_T), mat);
    mesh.name = `front_cutaway_slice_${i}`;
    mesh.position.set(x, H / 2, W / 2 + WALL_T / 2);
    mesh.castShadow = false;
    mesh.receiveShadow = true;
    addArchitecturalEdges(mesh, 18, {
      color: XRAY_EDGE_GLOW_COLOR,
      opacity: XRAY_EDGE_GLOW_OPACITY,
    });
    group.add(mesh);
    frontSlices.push({ mesh, mat, index: i, frac: (i + 0.5) / sliceCount });
  }

  // Outer X-Ray wireframe edge-glow cage framing the 40 ft ISO reefer envelope
  const shellCageGeo = new THREE.BoxGeometry(L + EVAP_LEN + WALL_T * 2 + 0.04, H + WALL_T * 2 + 0.04, W + WALL_T * 2 + 0.04);
  const shellCageEdges = new THREE.EdgesGeometry(shellCageGeo, 15);
  const shellCage = new THREE.LineSegments(
    shellCageEdges,
    new THREE.LineBasicMaterial({
      color: XRAY_EDGE_GLOW_COLOR,
      transparent: true,
      opacity: 0.62,
      depthWrite: false,
    }),
  );
  shellCage.name = "xray_shell_edge_glow_cage";
  shellCage.position.set(-EVAP_LEN * 0.5, H / 2, 0);
  shellCage.renderOrder = 5;
  group.add(shellCage);

  // Interior Red Load Line stripe painted on back wall & bulkhead at 125mm below ceiling
  const redMat = new THREE.MeshStandardMaterial({
    color: SEMANTIC_ACCENTS.redLoadLine,
    emissive: SEMANTIC_ACCENTS.redLoadLine,
    emissiveIntensity: 0.35,
    roughness: 0.4,
  });
  const redStrip = new THREE.Mesh(new THREE.BoxGeometry(L - 0.1, 0.042, 0.025), redMat);
  redStrip.name = "red_load_line_marker";
  redStrip.position.set(0, RED_LINE_Y, -W / 2 + 0.015);
  group.add(redStrip);

  return { group, frontSlices, redStrip };
}

function buildCargoPallets() {
  const group = new THREE.Group();
  group.name = "cargo_pallet_stacks";
  const stacks = [];
  const bayCount = 8;
  const baySpacing = (L - 0.7) / bayCount;

  for (let i = 0; i < bayCount; i++) {
    const x = -L / 2 + 0.65 + (i + 0.45) * baySpacing;
    const isRearZone = i >= 4;

    // Pallet base resting squarely on top of T-bar floor flanges (clayDark)
    const pallet = boxPlate({
      width: baySpacing * 0.78,
      height: 0.13,
      depth: W - 0.36,
      tone: "clayDark",
      name: `pallet_base_${i}`,
    });
    pallet.position.set(x, TBAR_H + 0.065, 0);
    group.add(pallet);

    // Lower cargo tier (clayMid)
    const lowerHeight = 1.15;
    const lowerCargo = boxPlate({
      width: baySpacing * 0.76,
      height: lowerHeight,
      depth: W - 0.42,
      tone: "clayMid",
      name: `cargo_lower_${i}`,
    });
    lowerCargo.position.set(x, TBAR_H + 0.13 + lowerHeight / 2, 0);
    group.add(lowerCargo);

    // Upper cargo tier — scales vertically with simModel.loadHeightPct to breach Red Load Line
    const upperMat = createClayMaterial("clayLight", { roughness: 0.72 });
    const upperGeo = new THREE.BoxGeometry(baySpacing * 0.74, 1.0, W - 0.44);
    const upperCargo = new THREE.Mesh(upperGeo, upperMat);
    upperCargo.name = `cargo_upper_${i}`;
    upperCargo.castShadow = true;
    upperCargo.receiveShadow = true;
    addArchitecturalEdges(upperCargo, 20);
    group.add(upperCargo);

    stacks.push({
      index: i,
      x,
      isRearZone,
      baseY: TBAR_H + 0.13 + lowerHeight,
      upperCargo,
      upperMat,
    });
  }

  return { group, stacks };
}

/**
 * Mount the 40'HC Reefer Container Engine A CAD scene into `containerEl`.
 */
export function mountReeferScene(containerEl, opts = {}) {
  const stage = createStudioStage(containerEl, {
    width: opts.width ?? REEFER_CONSTANTS.canvasWidth,
    height: opts.height ?? REEFER_CONSTANTS.canvasHeight,
    backgroundHex: SEMANTIC_ACCENTS.blueprintBgTop,
    darkBlueprint: opts.darkBlueprint !== false,
    pixelRatio: opts.pixelRatio ?? 1,
  });

  const tbarFloor = buildTBarFloor();
  const evaporator = buildEvaporatorUnit();
  const shell = buildInsulatedShell();
  const cargo = buildCargoPallets();

  stage.root.add(tbarFloor);
  stage.root.add(evaporator.group);
  stage.root.add(shell.group);
  stage.root.add(cargo.group);

  // Volumetric GLSL airVolume() layers driven by simModel()
  const coldFloorFlow = airVolume({
    name: "cold_supply_tbar_floor",
    x0: -L / 2 + 0.15,
    y0: TBAR_H * 0.45,
    z0: 0,
    length: L - 0.35,
    height: 0.12,
    depth: W - 0.28,
    flowDir: 1,
    color: SEMANTIC_ACCENTS.coldAirCyan,
    secondaryColor: SEMANTIC_ACCENTS.coldAirMist,
    opacity: 0.56,
    speed: 1.05,
    puffCount: 110,
  });

  const coldRiserFlow = airVolume({
    name: "cold_vertical_cargo_riser",
    x0: -L / 2 + 0.5,
    y0: TBAR_H + 0.15,
    z0: 0,
    length: L - 1.0,
    height: H - 0.45,
    depth: W - 0.4,
    flowDir: 1,
    orientation: "vertical",
    color: SEMANTIC_ACCENTS.coldAirCyan,
    secondaryColor: SEMANTIC_ACCENTS.coldAirMist,
    opacity: 0.34,
    speed: 0.72,
    puffCount: 84,
  });

  const warmCeilingReturn = airVolume({
    name: "warm_ceiling_return_flow",
    x0: -L / 2 + 0.15,
    y0: H - 0.08,
    z0: 0,
    length: L - 0.35,
    height: 0.12,
    depth: W - 0.32,
    flowDir: -1,
    color: SEMANTIC_ACCENTS.warmReturnOrange,
    secondaryColor: SEMANTIC_ACCENTS.warmReturnGlow,
    opacity: 0.5,
    speed: 0.95,
    puffCount: 96,
  });

  const shortCircuitLoop = airVolume({
    name: "short_circuit_front_loop",
    x0: -L / 2 + 0.25,
    y0: H * 0.45,
    z0: 0,
    length: L * 0.32,
    height: H * 0.65,
    depth: W - 0.45,
    flowDir: -1,
    orientation: "vertical",
    color: SEMANTIC_ACCENTS.coldAirCyan,
    secondaryColor: SEMANTIC_ACCENTS.coldAirMist,
    opacity: 0.0,
    speed: 1.45,
    puffCount: 72,
  });

  const rearHotPocket = airVolume({
    name: "rear_cargo_hot_pocket",
    x0: 0.4,
    y0: H * 0.56,
    z0: 0,
    length: L * 0.44,
    height: H * 0.62,
    depth: W - 0.36,
    flowDir: 1,
    color: SEMANTIC_ACCENTS.warmReturnOrange,
    secondaryColor: SEMANTIC_ACCENTS.warmReturnGlow,
    opacity: 0.0,
    speed: 0.42,
    puffCount: 88,
  });

  stage.root.add(coldFloorFlow.group);
  stage.root.add(coldRiserFlow.group);
  stage.root.add(warmCeilingReturn.group);
  stage.root.add(shortCircuitLoop.group);
  stage.root.add(rearHotPocket.group);

  // Named 3D anchor targets for projected_anchors.json
  const anchorObjects = {
    evaporator_bottom_fan: new THREE.Object3D(),
    tbar_floor_channel: new THREE.Object3D(),
    cold_supply_stream: new THREE.Object3D(),
    red_load_line_gap: new THREE.Object3D(),
    rear_cargo_hotspot: new THREE.Object3D(),
  };
  anchorObjects.evaporator_bottom_fan.position.set(-L / 2 + 0.2, 0.35, 0.8);
  anchorObjects.tbar_floor_channel.position.set(-1.6, 0.14, 0.9);
  anchorObjects.cold_supply_stream.position.set(-0.2, 1.05, 0.6);
  anchorObjects.red_load_line_gap.position.set(0.6, RED_LINE_Y, 0.4);
  anchorObjects.rear_cargo_hotspot.position.set(3.4, 1.55, 0.4);
  for (const [k, obj] of Object.entries(anchorObjects)) {
    obj.name = `anchor_${k}`;
    stage.root.add(obj);
  }

  let currentState = evaluateTimeline(0);
  const warmTint = new THREE.Color(SEMANTIC_ACCENTS.warmReturnOrange);
  const clayBase = new THREE.Color(0xf1f0ea);

  const applyState = (state) => {
    currentState = state;
    const preset = CAMERA_PRESETS[state.cameraPreset] || CAMERA_PRESETS.hero_40hc;
    stage.setCameraPose(preset.pos, preset.target, state.cameraZoom);

    // Animate cutaway front-wall X-Ray glass slices smoothly
    for (const s of shell.frontSlices) {
      const reveal = Math.max(0, Math.min(1, (s.frac - state.cutawayProgress) * 5.0));
      s.mesh.visible = reveal > 0.03;
      s.mat.opacity = reveal * 0.34;
    }

    // Animate top cargo stack height based on loadHeightPct (88% safe vs 104% touching roof)
    const targetTopY = Math.min(H - 0.01, (state.loadHeightPct / 100) * H);
    for (const st of cargo.stacks) {
      const hUpper = Math.max(0.2, targetTopY - st.baseY);
      st.upperCargo.scale.y = hUpper;
      st.upperCargo.position.set(st.x, st.baseY + hUpper / 2, 0);

      // Subtle thermal warm shift on rear cargo cartons during short-circuit overload
      if (st.isRearZone && state.rearHotspotIntensity > 0.01) {
        st.upperMat.color.copy(clayBase).lerp(warmTint, state.rearHotspotIntensity * 0.42);
        st.upperMat.emissive.copy(warmTint);
        st.upperMat.emissiveIntensity = state.rearHotspotIntensity * 0.18;
      } else {
        st.upperMat.color.copy(clayBase);
        st.upperMat.emissive.setHex(0x000000);
        st.upperMat.emissiveIntensity = 0;
      }
    }

    // Spin evaporator bottom supply fans deterministically from timeSec
    for (const fan of evaporator.fans) {
      fan.rotation.x = state.timeSec * 14.0 * (state.fanSpeedPct / 100);
    }

    // Update volumetric GLSL airVolume() channels
    const reachFrac = state.coldReachPct / 100;
    coldFloorFlow.update(state.timeSec, {
      opacityScale: state.coldFlowIntensity,
      reachFrac,
      shortCircuit: state.shortCircuitRatio,
    });
    coldRiserFlow.update(state.timeSec, {
      opacityScale: state.coldFlowIntensity * 0.9,
      reachFrac,
      shortCircuit: state.shortCircuitRatio,
    });
    warmCeilingReturn.update(state.timeSec, {
      opacityScale: state.warmReturnIntensity,
      reachFrac: 1.0,
      shortCircuit: state.shortCircuitRatio,
    });
    shortCircuitLoop.update(state.timeSec, {
      opacityScale: state.shortCircuitRatio * 1.15,
      reachFrac: 1.0,
      shortCircuit: state.shortCircuitRatio,
    });
    rearHotPocket.update(state.timeSec, {
      opacityScale: state.rearHotspotIntensity * 1.05,
      reachFrac: 1.0,
      shortCircuit: state.shortCircuitRatio,
    });

    stage.render();
  };

  const seekTime = (timeSec, overrides = {}) => {
    const st = evaluateTimeline(timeSec, overrides);
    applyState(st);
    return st;
  };

  const seekStep = (stepIdx) => {
    const beat = BEATS[Math.max(0, Math.min(BEATS.length - 1, Number(stepIdx) || 0))];
    return seekTime((beat.startSec + beat.endSec) * 0.5);
  };

  const setParams = (params) => {
    const st = simModel({ ...currentState, ...params });
    applyState(st);
    return st;
  };

  const getProjectedAnchors = (width = REEFER_CONSTANTS.canvasWidth, height = REEFER_CONSTANTS.canvasHeight) => {
    const out = {};
    for (const [aid, obj] of Object.entries(anchorObjects)) {
      out[aid] = projectObjectAnchor(obj, stage.camera, width, height);
    }
    return out;
  };

  applyState(currentState);

  return {
    stage,
    seekTime,
    seekStep,
    setParams,
    getState: () => ({ ...currentState }),
    getProjectedAnchors,
    dispose: () => stage.dispose(),
  };
}

if (typeof window !== "undefined") {
  window.__mountReeferEngineA = mountReeferScene;
}
