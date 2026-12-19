#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Engine A esbuild bundler for 40'HC Reefer Container X-Ray CAD scene.
// Supports `--clean-master` (1080x1920, 0% text/UI/kokoro-js) and `--dry-run` (offline QA).

import { mkdirSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { buildDirectorHtml } from "../src/director_shell.mjs";
import {
  REEFER_CONSTANTS,
  assertScopeAllowed,
  exportMetricsSsot,
  resolveAspectCanvas,
} from "../src/sim_model.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ENGINE_A_ROOT = resolve(HERE, "..");

function parseArgs(argv) {
  const opts = {
    cleanMaster: false,
    dryRun: false,
    specId: REEFER_CONSTANTS.specId,
    width: REEFER_CONSTANTS.canvasWidth,
    height: REEFER_CONSTANTS.canvasHeight,
    out: null,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--clean-master") opts.cleanMaster = true;
    else if (a === "--studio") opts.cleanMaster = false;
    else if (a === "--dry-run") opts.dryRun = true;
    else if (a === "--spec-id") opts.specId = argv[++i];
    else if (a === "--aspect") {
      const resolved = resolveAspectCanvas(argv[++i]);
      opts.aspect = resolved.aspect;
      opts.width = resolved.width;
      opts.height = resolved.height;
    }
    else if (a === "--width") opts.width = Number(argv[++i]);
    else if (a === "--height") opts.height = Number(argv[++i]);
    else if (a === "--out") opts.out = resolve(argv[++i]);
    else throw new Error(`Unknown argument: ${a}`);
  }
  opts.out =
    opts.out ||
    join(
      ENGINE_A_ROOT,
      "dist",
      opts.cleanMaster ? "reefer_40hc_clean.html" : "reefer_40hc_studio.html",
    );
  return opts;
}

export async function runBuild(opts) {
  assertScopeAllowed(opts.specId);

  if (opts.dryRun) {
    const htmlPreview = buildDirectorHtml({
      specId: opts.specId,
      width: opts.width,
      height: opts.height,
      cleanMaster: opts.cleanMaster,
      kokoroEnabled: false,
      engineBundle: "/* dry-run placeholder bundle */",
    });
    const plan = {
      status: "dry_run_ok",
      spec_id: opts.specId,
      clean_master: opts.cleanMaster,
      kokoro_tts_disabled: true,
      canvas: { width: opts.width, height: opts.height, fps: REEFER_CONSTANTS.fps },
      out_path: opts.out,
      html_bytes: Buffer.byteLength(htmlPreview, "utf8"),
      metrics_ssot_keys: Object.keys(exportMetricsSsot()),
    };
    return plan;
  }

  const require = createRequire(new URL("../package.json", import.meta.url));
  const esbuild = require("esbuild");
  const bundleRes = esbuild.buildSync({
    entryPoints: [join(ENGINE_A_ROOT, "src", "reefer_scene.mjs")],
    bundle: true,
    write: false,
    format: "iife",
    platform: "browser",
    target: ["es2022"],
    minify: true,
  });

  const html = buildDirectorHtml({
    specId: opts.specId,
    width: opts.width,
    height: opts.height,
    cleanMaster: opts.cleanMaster,
    kokoroEnabled: false,
    engineBundle: bundleRes.outputFiles[0].text,
  });

  mkdirSync(dirname(opts.out), { recursive: true });
  writeFileSync(opts.out, html, "utf8");
  return {
    status: "built",
    spec_id: opts.specId,
    clean_master: opts.cleanMaster,
    kokoro_tts_disabled: true,
    out_path: opts.out,
    html_bytes: Buffer.byteLength(html, "utf8"),
  };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const opts = parseArgs(process.argv.slice(2));
  const result = await runBuild(opts);
  console.log(JSON.stringify(result, null, 2));
}
