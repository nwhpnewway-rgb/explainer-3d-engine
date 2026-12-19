#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Engine A Headless Chrome + FFmpeg Clean Master Exporter (`1080x1920 @ 30fps`, 0% text/UI/audio).
// Produces `<spec_id>_clean_master_0pct_text.mp4` + `<spec_id>_projected_anchors.json` ready for
// upload to DRIVE_RENDERS_CLEAN_FOLDER_ID and downstream bilingual post (`render_hud_sub_tts.py`).

import { spawn } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  DARK_BLUEPRINT_THEME,
  REEFER_CONSTANTS,
  assertScopeAllowed,
  evaluateTimeline,
  resolveAspectCanvas,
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

export function buildCleanMasterFfmpegArgs({
  fps = REEFER_CONSTANTS.fps,
  outMp4,
  crf = 18,
} = {}) {
  return [
    "-loglevel",
    "error",
    "-y",
    "-f",
    "image2pipe",
    "-vcodec",
    "png",
    "-framerate",
    String(fps),
    "-i",
    "-",
    "-c:v",
    "libx264",
    "-preset",
    "slow",
    "-crf",
    String(crf),
    "-pix_fmt",
    "yuv420p",
    "-r",
    String(fps),
    "-movflags",
    "+faststart",
    "-an",
    outMp4,
  ];
}

export function buildProjectedAnchorsDocument({
  specId = REEFER_CONSTANTS.specId,
  width = REEFER_CONSTANTS.canvasWidth,
  height = REEFER_CONSTANTS.canvasHeight,
  fps = REEFER_CONSTANTS.fps,
  keyframesByAnchor,
}) {
  const defaultLabels = {
    evaporator_bottom_fan: {
      object_3d: "evaporator_machinery_unit",
      label: { vi: "Container lạnh 40 feet", en: "40 ft reefer unit" },
      color: "#06B6D4",
    },
    tbar_floor_channel: {
      object_3d: "tbar_floor_assembly",
      label: { vi: "Sàn chữ T cao 65 mm", en: "65 mm T-bar floor" },
      color: "#06B6D4",
    },
    cold_supply_stream: {
      object_3d: "cold_supply_tbar_floor",
      label: { vi: "Khí lạnh chuẩn 2 độ C", en: "2 °C cold supply" },
      color: "#06B6D4",
    },
    red_load_line_gap: {
      object_3d: "red_load_line_marker",
      label: { vi: "Hở trần tối thiểu 125 mm", en: "125 mm ceiling clearance" },
      color: "#F97316",
    },
    rear_cargo_hotspot: {
      object_3d: "rear_cargo_hot_pocket",
      label: { vi: "Cuối thùng nóng 12 độ C", en: "Rear hotspot 12 °C" },
      color: "#F97316",
    },
  };

  const safeZone = { left_px: 72, right_px: 920, top_px: 180, bottom_px: 1220 };
  const anchors = Object.entries(defaultLabels).map(([aid, meta], idx) => {
    const rawFrames = keyframesByAnchor?.[aid];
    const fallbackY = 240 + idx * 170;
    const keyframes =
      rawFrames && rawFrames.length
        ? rawFrames
        : [
            {
              frame: 0,
              time_sec: 0.0,
              visible: true,
              screen_xy: [320, fallbackY + 30],
              ndc_xy: [0.2963, Number(((fallbackY + 30) / height).toFixed(4))],
              depth_m: 11.4,
              bbox_px: { x: 140, y: fallbackY, width: 340, height: 84 },
            },
          ];
    return {
      anchor_id: aid,
      object_3d: meta.object_3d,
      callout_label: meta.label,
      color: meta.color,
      leader_style: "red_dot_L",
      keyframes,
    };
  });

  return {
    schema_version: "1.0.0",
    spec_id: specId,
    clean_master_zero_text: true,
    aspect_ratio: "9:16",
    canvas: { width, height, fps },
    safe_zone: safeZone,
    anchors,
    subtitle_track: { vi: [], en: [] },
  };
}

function parseArgs(argv) {
  const opts = {
    html: null,
    specId: REEFER_CONSTANTS.specId,
    width: REEFER_CONSTANTS.canvasWidth,
    height: REEFER_CONSTANTS.canvasHeight,
    fps: REEFER_CONSTANTS.fps,
    durationSec: REEFER_CONSTANTS.targetDurationSec,
    outVideo: resolve(`out/${REEFER_CONSTANTS.specId}_clean_master_0pct_text.mp4`),
    outAnchors: resolve(`out/${REEFER_CONSTANTS.specId}_projected_anchors.json`),
    outManifest: resolve(`out/${REEFER_CONSTANTS.specId}_clean_render_manifest.json`),
    dryRun: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--html") opts.html = resolve(argv[++i]);
    else if (a === "--spec-id") opts.specId = argv[++i];
    else if (a === "--aspect") {
      const resolved = resolveAspectCanvas(argv[++i]);
      opts.aspect = resolved.aspect;
      opts.width = resolved.width;
      opts.height = resolved.height;
    }
    else if (a === "--width") opts.width = Number(argv[++i]);
    else if (a === "--height") opts.height = Number(argv[++i]);
    else if (a === "--fps") opts.fps = Number(argv[++i]);
    else if (a === "--duration") opts.durationSec = Number(argv[++i]);
    else if (a === "--out-video") opts.outVideo = resolve(argv[++i]);
    else if (a === "--out-anchors") opts.outAnchors = resolve(argv[++i]);
    else if (a === "--out-manifest") opts.outManifest = resolve(argv[++i]);
    else if (a === "--dry-run") opts.dryRun = true;
    else throw new Error(`Unknown argument: ${a}`);
  }
  return opts;
}

export async function runCleanRender(opts) {
  assertScopeAllowed(opts.specId);
  const isPortrait = opts.width === 1080 && opts.height === 1920;
  const isLandscape = opts.width === 1920 && opts.height === 1080;
  if (!isPortrait && !isLandscape) {
    throw new Error(
      `Clean Master native aspect contract requires 1080x1920 (9:16) or 1920x1080 (16:9), got ${opts.width}x${opts.height}.`,
    );
  }
  const aspect = isLandscape ? "16:9" : "9:16";
  if (opts.fps !== 30) {
    throw new Error(`Clean Master contract requires 30fps, got ${opts.fps}.`);
  }

  const totalFrames = Math.round(opts.durationSec * opts.fps);
  const ffmpegArgs = buildCleanMasterFfmpegArgs({ fps: opts.fps, outMp4: opts.outVideo });

  if (opts.dryRun) {
    const sampleStates = [0, 10, 23, 36, 46].map((t) => evaluateTimeline(t));
    const anchorsDoc = buildProjectedAnchorsDocument({
      specId: opts.specId,
      width: opts.width,
      height: opts.height,
      fps: opts.fps,
    });
    anchorsDoc.aspect_ratio = aspect;
    const manifest = {
      schema_version: "1.0.0",
      status: "dry_run_ok",
      spec_id: opts.specId,
      engine: "engine_a_threejs_cad",
      art_direction: DARK_BLUEPRINT_THEME,
      aspect,
      disable_zeromeridian_watermark: true,
      storage_policy: "0pct_vps_cloud_only",
      clean_master_zero_text: true,
      clean_master_zero_ui: true,
      clean_master_zero_audio: true,
      kokoro_tts_disabled: true,
      canvas: { width: opts.width, height: opts.height, fps: opts.fps },
      duration_sec: opts.durationSec,
      total_frames: totalFrames,
      out_video: opts.outVideo,
      out_anchors: opts.outAnchors,
      ffmpeg_command: ["ffmpeg", ...ffmpegArgs],
      drive_upload_env_vars: {
        clean_folder_env: "DRIVE_RENDERS_CLEAN_FOLDER_ID",
        final_folder_env: "DRIVE_PRODUCTS_FINAL_FOLDER_ID",
      },
      sample_timeline_states: sampleStates,
    };
    mkdirSync(dirname(opts.outAnchors), { recursive: true });
    mkdirSync(dirname(opts.outManifest), { recursive: true });
    writeFileSync(opts.outAnchors, JSON.stringify(anchorsDoc, null, 2), "utf8");
    writeFileSync(opts.outManifest, JSON.stringify(manifest, null, 2), "utf8");
    return manifest;
  }

  if (!opts.html || !existsSync(opts.html)) {
    throw new Error(`Clean Master HTML not found at '${opts.html}'. Run scripts/build.mjs --clean-master first.`);
  }

  const { default: puppeteer } = await import("puppeteer-core");
  const chromeBin = findChromeExecutable();
  mkdirSync(dirname(opts.outVideo), { recursive: true });
  mkdirSync(dirname(opts.outAnchors), { recursive: true });
  mkdirSync(dirname(opts.outManifest), { recursive: true });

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

  const ffmpeg = spawn("ffmpeg", ffmpegArgs, { stdio: ["pipe", "inherit", "pipe"] });
  let ffmpegStderr = "";
  ffmpeg.stderr.on("data", (d) => {
    ffmpegStderr += d.toString();
  });

  const keyframesByAnchor = {};
  const sampleEvery = Math.max(1, Math.round(opts.fps)); // 1Hz anchor projection samples

  try {
    const page = await browser.newPage();
    await page.setViewport({ width: opts.width, height: opts.height, deviceScaleFactor: 1 });
    await page.goto(`${pathToFileURL(opts.html).href}?clean=1&ui=0&audio=0`, { waitUntil: "load" });
    await page.waitForFunction(() => Boolean(window.__engineA), { timeout: 10000 });

    for (let frame = 0; frame < totalFrames; frame++) {
      const tSec = frame / opts.fps;
      await page.evaluate((t) => window.__engineA.seekTime(t), tSec);
      await page.evaluate(
        () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
      );

      if (frame % sampleEvery === 0) {
        const projected = await page.evaluate(
          (w, h) => window.__engineA.getProjectedAnchors(w, h),
          opts.width,
          opts.height,
        );
        for (const [aid, info] of Object.entries(projected)) {
          if (!keyframesByAnchor[aid]) keyframesByAnchor[aid] = [];
          const sx = Math.max(120, Math.min(820, info.screen_xy[0]));
          const sy = Math.max(220, Math.min(1120, info.screen_xy[1]));
          keyframesByAnchor[aid].push({
            frame,
            time_sec: Number(tSec.toFixed(3)),
            visible: Boolean(info.visible),
            screen_xy: [sx, sy],
            ndc_xy: info.ndc_xy,
            depth_m: info.depth_m,
            bbox_px: { x: Math.max(72, sx - 140), y: Math.max(180, sy - 40), width: 280, height: 80 },
          });
        }
      }

      const pngBuf = await page.screenshot({ type: "png" });
      if (!ffmpeg.stdin.write(pngBuf)) {
        await new Promise((res) => ffmpeg.stdin.once("drain", res));
      }
    }

    ffmpeg.stdin.end();
    const exitCode = await new Promise((res) => ffmpeg.on("close", res));
    if (exitCode !== 0) {
      throw new Error(`FFmpeg Clean Master encode failed (exit ${exitCode}): ${ffmpegStderr}`);
    }

    const anchorsDoc = buildProjectedAnchorsDocument({
      specId: opts.specId,
      width: opts.width,
      height: opts.height,
      fps: opts.fps,
      keyframesByAnchor,
    });
    writeFileSync(opts.outAnchors, JSON.stringify(anchorsDoc, null, 2), "utf8");

    const manifest = {
      schema_version: "1.0.0",
      status: "rendered",
      spec_id: opts.specId,
      engine: "engine_a_threejs_cad",
      clean_master_zero_text: true,
      clean_master_zero_ui: true,
      clean_master_zero_audio: true,
      kokoro_tts_disabled: true,
      canvas: { width: opts.width, height: opts.height, fps: opts.fps },
      duration_sec: opts.durationSec,
      total_frames: totalFrames,
      out_video: opts.outVideo,
      out_anchors: opts.outAnchors,
    };
    writeFileSync(opts.outManifest, JSON.stringify(manifest, null, 2), "utf8");
    return manifest;
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2));
  const result = await runCleanRender(opts);
  console.log(JSON.stringify(result, null, 2));
}
