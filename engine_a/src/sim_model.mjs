// SPDX-License-Identifier: MIT
// Single Source of Truth (simModel) for 40'HC Reefer Container T-Bar Floor Airflow.
// Controls X-Ray cutaway geometry, GLSL airVolume() intensity, thermal zones,
// camera beats, and Emma #8-compatible metrics_ssot parity (zero rogue numbers).

export const COLOR_LOCK_HEX = Object.freeze({
  clayLight: "#F1F0EA",
  clayMid: "#D6D4CC",
  clayDark: "#9B9991",
  graphite: "#4B4E54",
  coldAirCyan: "#06B6D4",
  coldAirMist: "#67E8F9",
  warmReturnOrange: "#F97316",
  warmReturnGlow: "#FDBA74",
  redLoadLine: "#EF4444",
  studioBg: "#0A1628",
  studioBgBottom: "#0D1F3C",
});

export const DARK_BLUEPRINT_THEME = Object.freeze({
  background: "gradient(#0A1628, #0D1F3C)",
  bgTopHex: "#0A1628",
  bgBottomHex: "#0D1F3C",
  gridOverlay: "technical_blueprint_1px_cyan_opacity_0.15",
  gridColorHex: "#06B6D4",
  gridOpacity: 0.15,
  shellMaterial: "translucent_xray_glass_with_edges_glow",
  supplyAirColor: "#06B6D4",
  returnAndOverloadColor: "#F97316",
  redLoadLineColor: "#EF4444",
  disableZeroMeridianWatermark: true,
  footerSourceEn: "Source: ISO 668 · ISO 1496-2 · Refrigerated Container Handbook",
  footerSourceVi: "Nguồn: ISO 668 · ISO 1496-2 · Sổ tay Container Lạnh",
});

export const ASPECT_CANVAS = Object.freeze({
  "9:16": Object.freeze({ width: 1080, height: 1920 }),
  "16:9": Object.freeze({ width: 1920, height: 1080 }),
});

export function resolveAspectCanvas(aspect = "9:16") {
  const key = String(aspect || "9:16").trim();
  const entry = ASPECT_CANVAS[key];
  if (!entry) {
    throw new Error(`Unsupported aspect '${key}'. Expected '9:16' or '16:9' (no 16:9->9:16 cropping).`);
  }
  return { aspect: key, width: entry.width, height: entry.height };
}

export const REEFER_CONSTANTS = Object.freeze({
  specId: "xray_04_reefer_container_airflow",
  containerLengthFt: 40,
  exteriorLengthM: 12.192,
  interiorLengthM: 11.58,
  interiorWidthM: 2.29,
  interiorHeightM: 2.54,
  tbarFloorHeightMm: 65,
  redLoadLineClearanceMm: 125,
  supplyAirTempC: 2,
  shortCircuitRearTempC: 12,
  shortCircuitReachPct: 35,
  nominalLoadHeightPct: 88,
  overloadedHeightPct: 104,
  targetDurationSec: 50.0,
  fps: 30,
  canvasWidth: 1080,
  canvasHeight: 1920,
});

export const FORBIDDEN_SCOPE_PATTERNS = Object.freeze([
  /incoterms/i,
  /fob[_-]?cif/i,
  /fca[_-]?exw/i,
  /(?:^|[^a-z0-9])tpl[_-]?05(?:$|[^a-z0-9])/i,
]);

/**
 * Scope lock guard: Engine A 3D cutaway is strictly forbidden for the
 * 11-episode Incoterms 2020 series (which remains a linear tabletop diorama / 2D handover).
 */
export function assertScopeAllowed(topicSlug) {
  const slug = String(topicSlug ?? "").trim();
  if (!slug) {
    throw new Error("Engine A scope guard: topicSlug must be a non-empty string.");
  }
  for (const pat of FORBIDDEN_SCOPE_PATTERNS) {
    if (pat.test(slug)) {
      throw new Error(
        `Engine A scope lock violation: '${slug}' belongs to the Incoterms 2020 series, ` +
          "which must NOT use 3D cutaway (Engine A). Keep linear tabletop diorama or 2D handover.",
      );
    }
  }
  return true;
}

export const BEATS = Object.freeze([
  Object.freeze({
    index: 0,
    actName: "Hook",
    id: "hook_top_vs_bottom",
    startSec: 0.0,
    endSec: 6.0,
    cameraPreset: "hero_40hc",
    cameraZoom: 1.0,
    mode: "proper_load",
  }),
  Object.freeze({
    index: 1,
    actName: "Trial",
    id: "xray_shell_tbar_floor",
    startSec: 6.0,
    endSec: 16.0,
    cameraPreset: "tbar_floor_closeup",
    cameraZoom: 1.18,
    mode: "proper_load",
  }),
  Object.freeze({
    index: 2,
    actName: "PivotQuestion",
    id: "circulation_cyan_orange",
    startSec: 16.0,
    endSec: 30.0,
    cameraPreset: "airflow_circulation",
    cameraZoom: 1.04,
    mode: "proper_load",
  }),
  Object.freeze({
    index: 3,
    actName: "Eureka",
    id: "red_load_line_shortcircuit",
    startSec: 30.0,
    endSec: 42.0,
    cameraPreset: "red_load_line_shortcircuit",
    cameraZoom: 1.12,
    mode: "overloaded_short_circuit",
  }),
  Object.freeze({
    index: 4,
    actName: "Echo",
    id: "takeaway_restored_airflow",
    startSec: 42.0,
    endSec: 50.0,
    cameraPreset: "rear_cargo_takeaway",
    cameraZoom: 1.0,
    mode: "proper_load",
  }),
]);

export const QA_CONTACT_SHEET_SHOTS = Object.freeze([
  Object.freeze({
    id: "01_hook_exterior_tease",
    label: "Beat 1 (3.0s) — 40ft HC Exterior & Cutaway Start",
    timeSec: 3.0,
    cameraPreset: "hero_40hc",
  }),
  Object.freeze({
    id: "02_xray_shell_peel",
    label: "Beat 2 (10.0s) — Polyurethane Wall X-Ray Slice",
    timeSec: 10.0,
    cameraPreset: "xray_shell",
  }),
  Object.freeze({
    id: "03_tbar_floor_closeup",
    label: "Beat 2 (14.0s) — 65mm T-Bar Floor Air Channels",
    timeSec: 14.0,
    cameraPreset: "tbar_floor_closeup",
  }),
  Object.freeze({
    id: "04_circulation_cyan_orange",
    label: "Beat 3 (23.0s) — Proper Load Cyan Supply & Orange Return",
    timeSec: 23.0,
    cameraPreset: "airflow_circulation",
  }),
  Object.freeze({
    id: "05_red_load_line_shortcircuit",
    label: "Beat 4 (36.0s) — Red Load Line Breach & Short-Circuit",
    timeSec: 36.0,
    cameraPreset: "red_load_line_shortcircuit",
  }),
  Object.freeze({
    id: "06_takeaway_restored",
    label: "Beat 5 (46.0s) — Restored Headspace & Uniform 2C Cooling",
    timeSec: 46.0,
    cameraPreset: "rear_cargo_takeaway",
  }),
]);

function clamp(v, lo, hi) {
  return Math.min(hi, Math.max(lo, v));
}

function lerp(a, b, t) {
  return a + (b - a) * clamp(t, 0, 1);
}

function smoothstep(edge0, edge1, x) {
  const t = clamp((x - edge0) / Math.max(1e-6, edge1 - edge0), 0, 1);
  return t * t * (3 - 2 * t);
}

/**
 * Single Source of Truth physics & visual state model (`simModel`).
 * Accepts either explicit control parameters or timeline-derived values.
 */
export function simModel(params = {}) {
  const timeSec = clamp(Number(params.timeSec ?? 0), 0, REEFER_CONSTANTS.targetDurationSec);
  const fanSpeedPct = clamp(Number(params.fanSpeedPct ?? 100), 0, 100);
  const fanFactor = fanSpeedPct / 100;

  let beat = BEATS[0];
  for (const b of BEATS) {
    if (timeSec >= b.startSec && (timeSec < b.endSec || b.index === BEATS.length - 1)) {
      beat = b;
      break;
    }
  }

  // Default cutaway progress & load height derived smoothly from timeSec unless overridden
  let autoCutaway = 0.0;
  let autoLoadHeightPct = REEFER_CONSTANTS.nominalLoadHeightPct;
  let autoCameraPreset = beat.cameraPreset;
  let autoCameraZoom = beat.cameraZoom;

  if (timeSec < 6.0) {
    autoCutaway = lerp(0.0, 0.18, smoothstep(1.5, 6.0, timeSec));
    autoLoadHeightPct = REEFER_CONSTANTS.nominalLoadHeightPct;
  } else if (timeSec < 16.0) {
    autoCutaway = lerp(0.18, 0.9, smoothstep(6.0, 13.0, timeSec));
    autoLoadHeightPct = REEFER_CONSTANTS.nominalLoadHeightPct;
    autoCameraPreset = timeSec < 11.5 ? "xray_shell" : "tbar_floor_closeup";
    autoCameraZoom = timeSec < 11.5 ? 1.06 : 1.22;
  } else if (timeSec < 30.0) {
    autoCutaway = lerp(0.9, 1.0, smoothstep(16.0, 18.0, timeSec));
    autoLoadHeightPct = REEFER_CONSTANTS.nominalLoadHeightPct;
  } else if (timeSec < 42.0) {
    autoCutaway = 1.0;
    const overloadRamp = smoothstep(30.5, 33.5, timeSec);
    autoLoadHeightPct = lerp(
      REEFER_CONSTANTS.nominalLoadHeightPct,
      REEFER_CONSTANTS.overloadedHeightPct,
      overloadRamp,
    );
  } else {
    autoCutaway = lerp(1.0, 0.88, smoothstep(45.0, 50.0, timeSec));
    const restoreRamp = smoothstep(42.0, 44.5, timeSec);
    autoLoadHeightPct = lerp(
      REEFER_CONSTANTS.overloadedHeightPct,
      REEFER_CONSTANTS.nominalLoadHeightPct,
      restoreRamp,
    );
  }

  const cutawayProgress = clamp(
    params.cutawayProgress != null ? Number(params.cutawayProgress) : autoCutaway,
    0,
    1,
  );

  let loadHeightPct;
  if (params.loadHeightPct != null) {
    loadHeightPct = clamp(Number(params.loadHeightPct), 50, 108);
  } else if (params.mode === "overloaded_short_circuit") {
    loadHeightPct = REEFER_CONSTANTS.overloadedHeightPct;
  } else if (params.mode === "proper_load") {
    loadHeightPct = REEFER_CONSTANTS.nominalLoadHeightPct;
  } else {
    loadHeightPct = autoLoadHeightPct;
  }

  const cameraPreset = String(params.cameraPreset ?? autoCameraPreset);
  const cameraZoom = clamp(Number(params.cameraZoom ?? autoCameraZoom), 0.75, 1.6);

  // Red Load Line sits at 95% interior height (leaving 125mm ceiling air-return clearance)
  const redLoadLinePct = 95.0;
  const redLoadLineBreached = loadHeightPct > redLoadLinePct;
  const breachFrac = smoothstep(redLoadLinePct, REEFER_CONSTANTS.overloadedHeightPct, loadHeightPct);

  // Ceiling clearance collapses from 125 mm to 0 mm as cargo exceeds the Red Load Line
  const ceilingClearanceMm = Math.round(
    REEFER_CONSTANTS.redLoadLineClearanceMm * (1 - breachFrac),
  );

  // Short-circuit ratio: 0 when properly loaded, ramps up to 0.88 when ceiling channel is sealed
  const shortCircuitRatio = Number((breachFrac * 0.88).toFixed(4));

  // Effective cold-air reach along the 40ft container length collapses from 100% down to 35%
  const coldReachPct = Math.round(
    lerp(100, REEFER_CONSTANTS.shortCircuitReachPct, breachFrac),
  );

  // Rear cargo zone temperature rises from 2 C nominal up to 12 C hot pocket under short-circuit
  const supplyTempC = REEFER_CONSTANTS.supplyAirTempC;
  const rearCargoTempC = Number(
    lerp(
      REEFER_CONSTANTS.supplyAirTempC,
      REEFER_CONSTANTS.shortCircuitRearTempC,
      breachFrac,
    ).toFixed(1),
  );

  // Volumetric shader intensities (strictly coupled to SSOT state)
  const coldFlowIntensity = Number((fanFactor * lerp(0.95, 0.72, breachFrac)).toFixed(4));
  const warmReturnIntensity = Number((fanFactor * lerp(0.82, 0.45, breachFrac)).toFixed(4));
  const rearHotspotIntensity = Number((breachFrac * 0.96).toFixed(4));
  const tbarChannelOpen = true;
  const shellCutawayOpacity = Number(lerp(1.0, 0.14, cutawayProgress).toFixed(4));

  const airflowState = redLoadLineBreached
    ? "short_circuit_overloaded"
    : "normal_tbar_circulation";

  return {
    specId: REEFER_CONSTANTS.specId,
    timeSec: Number(timeSec.toFixed(3)),
    beatIndex: beat.index,
    beatId: beat.id,
    actName: beat.actName,
    cameraPreset,
    cameraZoom: Number(cameraZoom.toFixed(3)),
    cutawayProgress: Number(cutawayProgress.toFixed(4)),
    shellCutawayOpacity,
    fanSpeedPct,
    loadHeightPct: Number(loadHeightPct.toFixed(1)),
    redLoadLinePct,
    redLoadLineBreached,
    tbarChannelOpen,
    tbarFloorHeightMm: REEFER_CONSTANTS.tbarFloorHeightMm,
    ceilingClearanceMm,
    airflowState,
    shortCircuitRatio,
    coldReachPct,
    coldFlowIntensity,
    warmReturnIntensity,
    rearHotspotIntensity,
    supplyTempC,
    rearCargoTempC,
    colors: {
      coldAir: COLOR_LOCK_HEX.coldAirCyan,
      warmReturn: COLOR_LOCK_HEX.warmReturnOrange,
      redLoadLine: COLOR_LOCK_HEX.redLoadLine,
    },
    hudReadout: {
      containerLengthFt: REEFER_CONSTANTS.containerLengthFt,
      tbarFloorHeightMm: REEFER_CONSTANTS.tbarFloorHeightMm,
      ceilingClearanceMm,
      supplyTempC,
      rearCargoTempC,
      coldReachPct,
      statusCode: airflowState,
    },
  };
}

/**
 * Evaluate the 50s deterministic timeline at timeSec (seconds).
 */
export function evaluateTimeline(timeSec, overrides = {}) {
  return simModel({ ...overrides, timeSec });
}

/**
 * Export Emma #8-compatible metrics_ssot object directly from REEFER_CONSTANTS.
 * Guarantees 100% numeric parity between Engine A 3D simulation, HUD callouts,
 * narration, subtitles, and Pre-Render QA Gate (0% rogue numbers).
 */
export function exportMetricsSsot() {
  return {
    container_length_ft: {
      value: REEFER_CONSTANTS.containerLengthFt,
      unit: "ft",
      display: {
        vi: "40 feet",
        en: "40 ft",
      },
      spoken: {
        vi: "bốn mươi phít",
        en: "forty feet",
      },
      description:
        "Standard ISO 40-foot High Cube refrigerated container nominal exterior length",
    },
    tbar_floor_height_mm: {
      value: REEFER_CONSTANTS.tbarFloorHeightMm,
      unit: "mm",
      display: {
        vi: "65 mm",
        en: "65 mm",
      },
      spoken: {
        vi: "sáu mươi lăm mi-li-mét",
        en: "sixty-five millimeters",
      },
      description:
        "Representative aluminum T-bar floor rail channel height lifting cargo pallets for bottom air delivery",
    },
    red_load_line_clearance_mm: {
      value: REEFER_CONSTANTS.redLoadLineClearanceMm,
      unit: "mm",
      display: {
        vi: "125 mm",
        en: "125 mm",
      },
      spoken: {
        vi: "một trăm hai mươi lăm mi-li-mét",
        en: "one hundred twenty-five millimeters",
      },
      description:
        "Minimum overhead return-air clearance below ceiling demarcated by the interior Red Load Line",
    },
    supply_air_temp_c: {
      value: REEFER_CONSTANTS.supplyAirTempC,
      unit: "celsius",
      display: {
        vi: "2 độ C",
        en: "2 °C",
      },
      spoken: {
        vi: "hai độ xê",
        en: "two degrees Celsius",
      },
      description:
        "Representative chilled fresh-produce supply air setpoint delivered through the T-bar floor",
    },
    short_circuit_reach_pct: {
      value: REEFER_CONSTANTS.shortCircuitReachPct,
      unit: "percent",
      display: {
        vi: "35%",
        en: "35%",
      },
      spoken: {
        vi: "ba mươi lăm phần trăm",
        en: "thirty-five percent",
      },
      description:
        "Illustrative severe-overload simModel output for effective cold-air reach when ceiling clearance is blocked above the Red Load Line (not a fixed industry constant)",
    },
    short_circuit_rear_temp_c: {
      value: REEFER_CONSTANTS.shortCircuitRearTempC,
      unit: "celsius",
      display: {
        vi: "12 độ C",
        en: "12 °C",
      },
      spoken: {
        vi: "mười hai độ xê",
        en: "twelve degrees Celsius",
      },
      description:
        "Illustrative severe-overload simModel output for warm pocket temperature near the rear doors during return-air short-circuiting (not a fixed industry constant)",
    },
  };
}
