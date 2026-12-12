#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Engine A Contact Sheet QA Shooter (`scripts/shoot.mjs`)
// Adapted from Aaryan1524/Visualize v3.2.0 `scripts/shoot.mjs` (MIT License).
// Captures a 6-frame camera & cutaway QA contact sheet via headless Chromium (`puppeteer-core`)
// and stitches a 360p 3x2 grid via FFmpeg before launching full 1080x1920 Clean Master export.

import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  QA_CONTACT_SHEET_SHOTS,
  REEFER_CONSTANTS,
  assertScopeAllowed,
  evaluateTimeline,
} from "../src/sim_model.mjs";

const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/Applications/Chromium.app/Contents/MacOS/Chromium",
  "/usr/bin/google-chrome",
  "/usr/bin/google-chrome-stable",
  "/usr/bin/chromium",
  "/usr/bin/chromium-browser",
];

function findChromeExecutable() {
  const hit = CHROME_CANDIDATES.find((p) => p && existsSync(p));
  if (!hit) {
    throw new Error(
      "Headless Chrome/Chromium binary not found. Set CHROME_PATH (run on Mac mini M4 Pro or GitHub Actions, never on VPS).",
    );
  }
  return hit;
}

export function buildSixFramePlan({
  specId = REEFER_CONSTANTS.specId,
  tileWidth = 360,
  tileHeight = 640,
  cleanMaster = true,
} = {}) {
  assertScopeAllowed(specId);
  const frames = QA_CONTACT_SHEET_SHOTS.map((shot, idx) => {
    const state = evaluateTimeline(shot.timeSec, { cameraPreset: shot.cameraPreset });
    return {
      index: idx,
      id: shot.id,
      label: shot.label,
      time_sec: shot.timeSec,
      camera_preset: shot.cameraPreset,
      cutaway_progress: state.cutawayProgress,
      load_height_pct: state.loadHeightPct,
      red_load_line_breached: state.redLoadLineBreached,
      cold_reach_pct: state.coldReachPct,
      rear_cargo_temp_c: state.rearCargoTempC,
      airflow_state: state.airflowState,
    };
  });
  return {
    schema_version: "1.0.0",
    spec_id: specId,
    engine: "engine_a_threejs_cad",
    clean_master_zero_text: Boolean(cleanMaster),
    kokoro_tts_disabled: true,
    resolution: "360p",
    frame_count: frames.length,
    grid: { cols: 3, rows: 2 },
    tile_dimensions: { width: tileWidth, height: tileHeight },
    sheet_dimensions: { width: tileWidth * 3, height: tileHeight * 2 },
    frames,
  };
}

function parseArgs(argv) {
  const opts = {
    html: null,
    out: resolve("out/contact_sheet_6frames_360p.png"),
    manifestOut: resolve("out/contact_sheet_manifest.json"),
    specId: REEFER_CONSTANTS.specId,
    tileWidth: 360,
    tileHeight: 640,
    cleanMaster: true,
    dryRun: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--html") opts.html = resolve(argv[++i]);
    else if (a === "--out") opts.out = resolve(argv[++i]);
    else if (a === "--manifest") opts.manifestOut = resolve(argv[++i]);
    else if (a === "--spec-id") opts.specId = argv[++i];
    else if (a === "--tile-width") opts.tileWidth = Number(argv[++i]);
    else if (a === "--tile-height") opts.tileHeight = Number(argv[++i]);
    else if (a === "--studio-ui") opts.cleanMaster = false;
    else if (a === "--dry-run") opts.dryRun = true;
    else throw new Error(`Unknown argument: ${a}`);
  }
  return opts;
}

export async function runShoot(opts) {
  const plan = buildSixFramePlan({
    specId: opts.specId,
    tileWidth: opts.tileWidth,
    tileHeight: opts.tileHeight,
    cleanMaster: opts.cleanMaster,
  });

  mkdirSync(dirname(opts.manifestOut), { recursive: true });
  writeFileSync(opts.manifestOut, JSON.stringify(plan, null, 2), "utf8");

  if (opts.dryRun) {
    return { status: "dry_run_ok", manifest_path: opts.manifestOut, plan };
  }

  if (!opts.html || !existsSync(opts.html)) {
    throw new Error(`Built Engine A HTML not found at '${opts.html}'. Run scripts/build.mjs first.`);
  }

  const { default: puppeteer } = await import("puppeteer-core");
  const chromeBin = findChromeExecutable();
  const workDir = mkdtempSync(join(tmpdir(), "engine_a_shoot_"));
  const browser = await puppeteer.launch({
    executablePath: chromeBin,
    headless: true,
    args: [
      "--no-sandbox",
      "--disable-setuid-sandbox",
      "--use-gl=angle",
      "--use-angle=swiftshader",
      "--enable-webgl",
      "--ignore-gpu-blocklist",
    ],
  });

  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`));
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(`console.error: ${msg.text()}`);
    });

    await page.setViewport({
      width: opts.tileWidth,
      height: opts.tileHeight,
      deviceScaleFactor: 1,
    });

    const query = opts.cleanMaster ? "?clean=1&ui=0&audio=0" : "";
    await page.goto(`${pathToFileURL(opts.html).href}${query}`, { waitUntil: "load" });
    await page.waitForFunction(() => Boolean(window.__engineA), { timeout: 10000 });

    for (const frame of plan.frames) {
      await page.evaluate(
        (t, preset) => {
          window.__engineA.seekTime(t, { cameraPreset: preset });
        },
        frame.time_sec,
        frame.camera_preset,
      );
      await page.evaluate(
        () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
      );
      const tilePath = join(workDir, `frame_${String(frame.index).padStart(2, "0")}.png`);
      await page.screenshot({ path: tilePath, type: "png" });
    }

    if (errors.length) {
      throw new Error(`Headless Chrome reported errors during QA shoot:\n${errors.join("\n")}`);
    }

    mkdirSync(dirname(opts.out), { recursive: true });
    execFileSync("ffmpeg", [
      "-loglevel",
      "error",
      "-y",
      "-framerate",
      "1",
      "-i",
      join(workDir, "frame_%02d.png"),
      "-vf",
      "tile=3x2:padding=4:margin=4:color=0x081120",
      "-frames:v",
      "1",
      opts.out,
    ]);

    return {
      status: "captured",
      contact_sheet_png: opts.out,
      manifest_path: opts.manifestOut,
      frame_count: plan.frame_count,
    };
  } finally {
    await browser.close();
    rmSync(workDir, { recursive: true, force: true });
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2));
  const result = await runShoot(opts);
  console.log(JSON.stringify(result, null, 2));
}
