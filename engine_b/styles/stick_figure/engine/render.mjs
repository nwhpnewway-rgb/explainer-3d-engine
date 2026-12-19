#!/usr/bin/env node
// Engine B — stick-figure experimental renderer (MIT clean extraction, 0% Kokoro/Parakeet/symlinks).
// Supports native declarative aspect 9:16 (1080x1920) or 16:9 (1920x1080) without cropping.
//
// Usage:
//   node render.mjs --dry-run [--aspect 9:16|16:9] [--duration 15]
//   node render.mjs video <out.mp4> [--aspect 9:16|16:9] [--duration 15] [--clean-master]

import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import process from 'node:process';
import { spawn } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const ENGINE_ROOT = path.dirname(fileURLToPath(import.meta.url));
export const WEB_ROOT = path.join(ENGINE_ROOT, 'web');
export const DEFAULT_NODE_MODULES_ROOT = path.resolve(
  process.env.ENGINE_B_NODE_MODULES || path.join(ENGINE_ROOT, '..', '..', '..', 'node_modules')
);

const ASPECT_CANVAS = {
  '9:16': [1080, 1920],
  '16:9': [1920, 1080],
};

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
};

export function resolveCanvas(aspect = '9:16') {
  const entry = ASPECT_CANVAS[aspect];
  if (!entry) {
    throw new Error(`Unsupported aspect '${aspect}'. Expected '9:16' or '16:9'.`);
  }
  return { aspect, width: entry[0], height: entry[1] };
}

export function resolveSafePath(rawUrl, webRoot = WEB_ROOT) {
  if (typeof rawUrl !== 'string' || rawUrl.includes('\0')) {
    return { ok: false, status: 400 };
  }
  let decoded;
  try {
    decoded = decodeURIComponent(rawUrl.split('?')[0]);
  } catch {
    return { ok: false, status: 400 };
  }
  if (decoded.includes('\0') || decoded.includes('\\') || decoded.split('/').includes('..')) {
    return { ok: false, status: 403 };
  }
  const normalized = path.posix.normalize('/' + decoded);
  if (normalized.split('/').includes('..')) {
    return { ok: false, status: 403 };
  }
  const baseRoot = path.resolve(webRoot);
  const relPath = normalized.slice(1) || 'index.html';
  const resolved = path.resolve(baseRoot, relPath);
  if (resolved !== baseRoot && !resolved.startsWith(baseRoot + path.sep)) {
    return { ok: false, status: 403 };
  }
  return { ok: true, status: 200, filePath: resolved, baseRoot };
}

function parseArgs(argv) {
  const opts = {
    mode: 'dry-run',
    outMp4: 'stick_figure_clean.mp4',
    aspect: '9:16',
    fps: 30,
    durationSec: 15.0,
    cleanMaster: true,
    dryRun: false,
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--dry-run') opts.dryRun = true;
    else if (a === '--aspect') opts.aspect = argv[++i];
    else if (a === '--fps') opts.fps = Number(argv[++i]);
    else if (a === '--duration') opts.durationSec = Number(argv[++i]);
    else if (a === '--clean-master') opts.cleanMaster = true;
    else if (a === '--with-captions') opts.cleanMaster = false;
    else if (a === 'video') {
      opts.mode = 'video';
      opts.outMp4 = argv[++i] || opts.outMp4;
    }
  }
  return opts;
}

async function run() {
  const opts = parseArgs(process.argv.slice(2));
  const canvas = resolveCanvas(opts.aspect);
  const totalFrames = Math.max(1, Math.round(opts.durationSec * opts.fps));
  const plan = {
    mode: opts.dryRun || opts.mode === 'dry-run' ? 'dry_run' : opts.mode,
    style: 'stick_figure_experimental',
    aspect: canvas.aspect,
    width: canvas.width,
    height: canvas.height,
    fps: opts.fps,
    duration_sec: opts.durationSec,
    total_frames: totalFrames,
    clean_master_zero_text: opts.cleanMaster,
    tts_policy: 'OmniVoice / edge-tts EN 0.95x (0% local 1GB models, 0% gTTS)',
    out_video: opts.outMp4,
  };
  if (opts.dryRun || opts.mode === 'dry-run') {
    console.log(JSON.stringify(plan, null, 2));
    return;
  }

  const pwPath = path.join(DEFAULT_NODE_MODULES_ROOT, 'playwright', 'index.mjs');
  const pwUrl = fs.existsSync(pwPath)
    ? pathToFileURL(pwPath).href
    : 'playwright';
  const { chromium } = await import(pwUrl);

  const server = http.createServer((req, res) => {
    const mapped = resolveSafePath(req.url || '/', WEB_ROOT);
    if (!mapped.ok) {
      res.writeHead(mapped.status);
      res.end();
      return;
    }
    fs.readFile(mapped.filePath, (err, data) => {
      if (err) {
        res.writeHead(404);
        res.end();
        return;
      }
      const ext = path.extname(mapped.filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
      res.end(data);
    });
  });

  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();

  const browser = await chromium.launch({
    headless: true,
    args: ['--no-sandbox', '--disable-setuid-sandbox'],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: canvas.width, height: canvas.height },
      deviceScaleFactor: 1,
    });
    const cleanParam = opts.cleanMaster ? '1' : '0';
    const url = `http://127.0.0.1:${port}/index.html?aspect=${encodeURIComponent(canvas.aspect)}&width=${canvas.width}&height=${canvas.height}&fps=${opts.fps}&duration=${opts.durationSec}&clean=${cleanParam}`;
    await page.goto(url, { waitUntil: 'load' });

    fs.mkdirSync(path.dirname(path.resolve(opts.outMp4)), { recursive: true });
    const ff = spawn(
      'ffmpeg',
      [
        '-y',
        '-loglevel',
        'error',
        '-f',
        'image2pipe',
        '-framerate',
        String(opts.fps),
        '-c:v',
        'mjpeg',
        '-i',
        '-',
        '-c:v',
        'libx264',
        '-preset',
        'medium',
        '-crf',
        '18',
        '-pix_fmt',
        'yuv420p',
        '-r',
        String(opts.fps),
        '-movflags',
        '+faststart',
        '-an',
        opts.outMp4,
      ],
      { stdio: ['pipe', 'inherit', 'inherit'] }
    );

    for (let f = 0; f < totalFrames; f++) {
      const dataUrl = await page.evaluate(frameIdx => {
        window.renderFrame(frameIdx);
        return window.grab(0.94);
      }, f);
      const buf = Buffer.from(dataUrl.split(',')[1], 'base64');
      if (!ff.stdin.write(buf)) {
        await new Promise(resolve => ff.stdin.once('drain', resolve));
      }
    }
    ff.stdin.end();
    const code = await new Promise(resolve => ff.on('close', resolve));
    if (code !== 0) {
      throw new Error(`ffmpeg exited with code ${code}`);
    }
    console.log(JSON.stringify({ ...plan, status: 'rendered' }, null, 2));
  } finally {
    await browser.close();
    server.close();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  await run();
}
