// SPDX-License-Identifier: MIT
// Offline unit tests for Engine A simModel SSOT, scope lock, Clean Master shell,
// 6-frame Contact Sheet QA planner, and Clean Master dry-run exporter (Node >=22, 0 Chrome/npm required).

import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

import { runBuild } from "../scripts/build.mjs";
import { buildCleanMasterFfmpegArgs, runCleanRender } from "../scripts/render_clean_master.mjs";
import { buildSixFramePlan, runShoot } from "../scripts/shoot.mjs";
import { buildDirectorHtml } from "../src/director_shell.mjs";
import {
  BEATS,
  COLOR_LOCK_HEX,
  QA_CONTACT_SHEET_SHOTS,
  REEFER_CONSTANTS,
  assertScopeAllowed,
  evaluateTimeline,
  exportMetricsSsot,
  simModel,
} from "../src/sim_model.mjs";

test("simModel SSOT enforces Color Lock tokens and 5-beat timeline continuity (0-50s)", () => {
  assert.equal(COLOR_LOCK_HEX.clayLight, "#F1F0EA");
  assert.equal(COLOR_LOCK_HEX.clayMid, "#D6D4CC");
  assert.equal(COLOR_LOCK_HEX.clayDark, "#9B9991");
  assert.equal(COLOR_LOCK_HEX.graphite, "#4B4E54");
  assert.equal(COLOR_LOCK_HEX.coldAirCyan, "#06B6D4");
  assert.equal(COLOR_LOCK_HEX.warmReturnOrange, "#F97316");

  assert.equal(BEATS.length, 5);
  assert.deepEqual(
    BEATS.map((b) => [b.actName, b.startSec, b.endSec]),
    [
      ["Hook", 0, 6],
      ["Trial", 6, 16],
      ["PivotQuestion", 16, 30],
      ["Eureka", 30, 42],
      ["Echo", 42, 50],
    ],
  );
});

test("simModel distinguishes proper load below Red Load Line vs ceiling-touching short-circuit", () => {
  const normal = simModel({ timeSec: 23.0, mode: "proper_load" });
  assert.equal(normal.redLoadLineBreached, false);
  assert.equal(normal.airflowState, "normal_tbar_circulation");
  assert.equal(normal.ceilingClearanceMm, 125);
  assert.equal(normal.coldReachPct, 100);
  assert.equal(normal.shortCircuitRatio, 0);
  assert.equal(normal.supplyTempC, 2);
  assert.equal(normal.rearCargoTempC, 2);
  assert.equal(normal.rearHotspotIntensity, 0);

  const overloaded = simModel({ timeSec: 36.0, mode: "overloaded_short_circuit" });
  assert.equal(overloaded.redLoadLineBreached, true);
  assert.equal(overloaded.airflowState, "short_circuit_overloaded");
  assert.equal(overloaded.ceilingClearanceMm, 0);
  assert.equal(overloaded.coldReachPct, 35);
  assert.ok(overloaded.shortCircuitRatio > 0.8);
  assert.equal(overloaded.rearCargoTempC, 12);
  assert.ok(overloaded.rearHotspotIntensity > 0.9);

  // Beat 5 restores airflow below Red Load Line
  const restored = evaluateTimeline(46.0);
  assert.equal(restored.actName, "Echo");
  assert.equal(restored.redLoadLineBreached, false);
  assert.equal(restored.coldReachPct, 100);
  assert.equal(restored.rearCargoTempC, 2);
});

test("exportMetricsSsot matches Emma #8 anti-rogue-number contract and spoken guard", () => {
  const metrics = exportMetricsSsot();
  const keys = Object.keys(metrics);
  assert.deepEqual(keys, [
    "container_length_ft",
    "tbar_floor_height_mm",
    "red_load_line_clearance_mm",
    "supply_air_temp_c",
    "short_circuit_reach_pct",
    "short_circuit_rear_temp_c",
  ]);
  const digitOrSym = /[0-9°~%$€£¥±×÷/\\#@&^*+=<>|]/;
  for (const [k, m] of Object.entries(metrics)) {
    assert.equal(typeof m.value, "number", `${k}.value must be numeric`);
    assert.ok(m.display.vi && m.display.en, `${k} missing display text`);
    assert.ok(m.spoken.vi && m.spoken.en, `${k} missing spoken text`);
    assert.equal(digitOrSym.test(m.spoken.vi), false, `Forbidden token in ${k}.spoken.vi`);
    assert.equal(digitOrSym.test(m.spoken.en), false, `Forbidden token in ${k}.spoken.en`);
  }
});

test("Scope lock rejects Incoterms 2020 series from Engine A 3D cutaway", () => {
  assert.equal(assertScopeAllowed("xray_04_reefer_container_airflow"), true);
  for (const bad of [
    "poc_nwl_incoterms_fob_cif",
    "incoterms_2020_exw",
    "nwl_tpl_05_cif_handover",
    "fob_cif_comparison",
  ]) {
    assert.throws(() => assertScopeAllowed(bad), /scope lock violation/i);
  }
});

test("Clean Master director HTML disables 100% UI chrome and kokoro-js audio", () => {
  const cleanHtml = buildDirectorHtml({ cleanMaster: true, kokoroEnabled: false });
  assert.ok(cleanHtml.includes('data-clean-master="true"'));
  assert.equal(cleanHtml.includes('class="sd-dock"'), false);
  assert.equal(cleanHtml.includes('class="sd-telemetry"'), false);
  assert.equal(cleanHtml.includes("kokoro-js"), false);
  assert.ok(cleanHtml.includes('"kokoroEnabled":false'));

  assert.throws(
    () => buildDirectorHtml({ cleanMaster: true, kokoroEnabled: true }),
    /forbids built-in kokoro-js/i,
  );
});

test("Dry-run build, 6-frame Contact Sheet QA shoot, and 1080x1920 Clean Master exporter work offline", async () => {
  const tmp = mkdtempSync(join(tmpdir(), "engine_a_test_"));
  try {
    const buildPlan = await runBuild({
      cleanMaster: true,
      dryRun: true,
      specId: REEFER_CONSTANTS.specId,
      width: 1080,
      height: 1920,
      out: join(tmp, "clean.html"),
    });
    assert.equal(buildPlan.status, "dry_run_ok");
    assert.equal(buildPlan.clean_master, true);
    assert.equal(buildPlan.kokoro_tts_disabled, true);

    assert.equal(QA_CONTACT_SHEET_SHOTS.length, 6);
    const shootRes = await runShoot({
      dryRun: true,
      specId: REEFER_CONSTANTS.specId,
      tileWidth: 360,
      tileHeight: 640,
      cleanMaster: true,
      out: join(tmp, "contact_sheet.png"),
      manifestOut: join(tmp, "contact_sheet_manifest.json"),
    });
    assert.equal(shootRes.status, "dry_run_ok");
    const sheetMeta = JSON.parse(readFileSync(join(tmp, "contact_sheet_manifest.json"), "utf8"));
    assert.equal(sheetMeta.frame_count, 6);
    assert.deepEqual(sheetMeta.sheet_dimensions, { width: 1080, height: 1280 });
    assert.equal(sheetMeta.frames[3].red_load_line_breached, false);
    assert.equal(sheetMeta.frames[4].red_load_line_breached, true);
    assert.equal(sheetMeta.frames[4].cold_reach_pct, 35);

    const renderRes = await runCleanRender({
      dryRun: true,
      specId: REEFER_CONSTANTS.specId,
      width: 1080,
      height: 1920,
      fps: 30,
      durationSec: 50,
      outVideo: join(tmp, "clean_master.mp4"),
      outAnchors: join(tmp, "projected_anchors.json"),
      outManifest: join(tmp, "clean_render_manifest.json"),
    });
    assert.equal(renderRes.status, "dry_run_ok");
    assert.equal(renderRes.total_frames, 1500);
    assert.equal(renderRes.clean_master_zero_text, true);
    assert.equal(renderRes.clean_master_zero_audio, true);
    assert.ok(renderRes.ffmpeg_command.includes("-an"));
    assert.ok(renderRes.ffmpeg_command.includes("yuv420p"));

    const ffArgs = buildCleanMasterFfmpegArgs({ fps: 30, outMp4: "out.mp4" });
    assert.ok(ffArgs.includes("-an"));

    const plan6 = buildSixFramePlan();
    assert.equal(plan6.grid.cols * plan6.grid.rows, 6);
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});
