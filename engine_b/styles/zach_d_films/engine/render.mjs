// Engine B — zach-d-films headless Chromium render server & frame pipe.
// Adapted from artemnovitckii/claude-animation-skills@53f914f7c694b4d4db707e34ebf9af5b3fc18814 (MIT).
// Refactored for 0% symlinks/junctions: /node_modules/* resolves directly to real
// engine_blueprint/engine_b/node_modules with strict path-traversal and symlink rejection.
//
// Usage:
//   node render.mjs --dry-run
//   node render.mjs stills 0.5,3,7.2 out_dir
//   node render.mjs video out.mp4 [fps] [from] [to]

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

export const ENGINE_ROOT = path.dirname(fileURLToPath(import.meta.url));
export const DEFAULT_NODE_MODULES_ROOT = path.resolve(
  process.env.ENGINE_B_NODE_MODULES || path.join(ENGINE_ROOT, '..', '..', '..', 'node_modules')
);

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.woff2': 'font/woff2',
  '.m4a': 'audio/mp4',
  '.wav': 'audio/wav',
};

/**
 * Safely map an incoming HTTP URL path to a file inside either engineRoot or
 * nodeModulesRoot (for /node_modules/*). Rejects null bytes, malformed URI
 * encoding, directory traversal outside baseRoot, and symbolic links.
 */
export function resolveSafePath(
  rawUrl,
  engineRoot = ENGINE_ROOT,
  nodeModulesRoot = DEFAULT_NODE_MODULES_ROOT
) {
  if (typeof rawUrl !== 'string' || rawUrl.includes('\0')) {
    return { ok: false, status: 400, reason: 'null-byte-or-invalid-url' };
  }
  let decoded;
  try {
    decoded = decodeURIComponent(rawUrl.split('?')[0]);
  } catch {
    return { ok: false, status: 400, reason: 'bad-uri-encoding' };
  }
  if (decoded.includes('\0') || decoded.includes('\\')) {
    return { ok: false, status: 403, reason: 'forbidden-character' };
  }
  if (decoded.split('/').includes('..')) {
    return { ok: false, status: 403, reason: 'path-traversal' };
  }

  const normalized = path.posix.normalize('/' + decoded);
  if (normalized.split('/').includes('..')) {
    return { ok: false, status: 403, reason: 'path-traversal' };
  }

  let baseRoot = path.resolve(engineRoot);
  let relPath = normalized.slice(1) || 'index.html';
  if (normalized === '/node_modules' || normalized.startsWith('/node_modules/')) {
    baseRoot = path.resolve(nodeModulesRoot);
    relPath = normalized.slice('/node_modules/'.length);
    if (!relPath) {
      return { ok: false, status: 403, reason: 'directory-listing-forbidden' };
    }
  }

  const resolved = path.resolve(baseRoot, relPath);
  if (resolved !== baseRoot && !resolved.startsWith(baseRoot + path.sep)) {
    return { ok: false, status: 403, reason: 'escape-base-root' };
  }
  return { ok: true, status: 200, filePath: resolved, baseRoot };
}

function hasSymlinkComponent(targetPath, baseRoot) {
  let cur = targetPath;
  const stop = path.resolve(baseRoot);
  while (true) {
    try {
      const st = fs.lstatSync(cur);
      if (st.isSymbolicLink()) return true;
    } catch {
      return false;
    }
    if (cur === stop) break;
    const parent = path.dirname(cur);
    if (parent === cur) break;
    cur = parent;
  }
  return false;
}

export function createStaticServer(
  engineRoot = ENGINE_ROOT,
  nodeModulesRoot = DEFAULT_NODE_MODULES_ROOT
) {
  return http.createServer((req, res) => {
    const mapped = resolveSafePath(req.url || '/', engineRoot, nodeModulesRoot);
    if (!mapped.ok) {
      res.writeHead(mapped.status);
      res.end();
      return;
    }
    if (hasSymlinkComponent(mapped.filePath, mapped.baseRoot)) {
      res.writeHead(403);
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
      res.writeHead(200, { 'content-type': MIME_TYPES[ext] || 'application/octet-stream' });
      res.end(data);
    });
  });
}

async function main() {
  const args = process.argv.slice(2);
  let aspect = '9:16';
  const filteredArgs = [];
  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--aspect' && i + 1 < args.length) {
      aspect = args[++i];
    } else {
      filteredArgs.push(args[i]);
    }
  }
  if (aspect !== '9:16' && aspect !== '16:9') {
    throw new Error(`Unsupported aspect '${aspect}'. Expected '9:16' or '16:9' (never crop 16:9 to 9:16).`);
  }
  const viewport = aspect === '16:9' ? { width: 1280, height: 720 } : { width: 720, height: 1280 };
  const targetCanvas = aspect === '16:9' ? { width: 1920, height: 1080 } : { width: 1080, height: 1920 };

  if (filteredArgs.includes('--dry-run') || filteredArgs.includes('-h') || filteredArgs.includes('--help')) {
    const manifest = {
      style: 'zach-d-films',
      mode: 'dry_run',
      aspect,
      engineRoot: ENGINE_ROOT,
      nodeModulesRoot: DEFAULT_NODE_MODULES_ROOT,
      viewport,
      targetCanvas,
      glMode: process.env.GL === 'swiftshader' ? 'swiftshader' : 'gpu',
      symlinksAllowed: false,
    };
    console.log(JSON.stringify(manifest, null, 2));
    return;
  }

  const [mode, a, b, c, d] = filteredArgs;
  if (!mode || !a) {
    throw new Error(
      'Usage: node render.mjs [--dry-run | stills <t1,t2> <out_dir> | video <out.mp4> [fps] [from] [to]]'
    );
  }

  const { chromium } = await import('playwright');
  const server = createStaticServer(ENGINE_ROOT, DEFAULT_NODE_MODULES_ROOT).listen(0, '127.0.0.1');
  if (!server.listening) {
    await new Promise((ok, fail) => {
      server.once('listening', ok);
      server.once('error', fail);
    });
  }
  const { port } = server.address();

  const glArgs =
    process.env.GL === 'swiftshader'
      ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']
      : ['--enable-gpu'];
  const browserPref = process.env.ANIM_BROWSER || (process.platform === 'win32' ? 'chrome' : 'bundled');
  const launchBrowser = (br) =>
    chromium.launch({
      ...(br === 'bundled' ? {} : { channel: br }),
      args: [...glArgs, '--ignore-gpu-blocklist'],
    });

  const browser = await launchBrowser(browserPref).catch((err) => {
    if (process.env.ANIM_BROWSER || browserPref === 'bundled') throw err;
    console.log(`[render] could not start ${browserPref}; using Playwright Chromium`);
    return launchBrowser('bundled');
  });

  try {
    const page = await browser.newPage({ viewport });
    page.on('console', (m) => {
      if (m.type() === 'error' || m.type() === 'warning') console.log('[page]', m.text());
    });
    page.on('pageerror', (err) => console.log('[pageerror]', err.message));

    await page.goto(`http://127.0.0.1:${port}/index.html?render=1&aspect=${encodeURIComponent(aspect)}`);
    await page.waitForFunction(() => window.renderAt && window.ready);
    await page.evaluate(() => window.ready);
    const shot = () => page.screenshot({ clip: { x: 0, y: 0, width: viewport.width, height: viewport.height }, type: 'png' });

    if (mode === 'stills') {
      if (!b) throw new Error('stills mode requires <out_dir>');
      fs.mkdirSync(b, { recursive: true });
      for (const t of a.split(',').map(Number)) {
        const t0 = Date.now();
        await page.evaluate((ts) => window.renderAt(ts), t);
        fs.writeFileSync(path.join(b, `t_${t.toFixed(2)}.png`), await shot());
        console.log('still', t, Date.now() - t0, 'ms');
      }
    } else if (mode === 'video') {
      const fps = Number(b || 30);
      const dur = await page.evaluate(() => window.DURATION);
      const from = Number(c || 0);
      const to = Math.min(Number(d || dur), dur);
      const n0 = Math.round(from * fps);
      const n1 = Math.floor(to * fps);
      const ff = spawn(
        'ffmpeg',
        [
          '-y',
          '-v',
          'error',
          '-f',
          'image2pipe',
          '-framerate',
          String(fps),
          '-c:v',
          'png',
          '-i',
          '-',
          '-c:v',
          'libx264',
          '-preset',
          'medium',
          '-crf',
          '17',
          '-pix_fmt',
          'yuv420p',
          a,
        ],
        { stdio: ['pipe', 'inherit', 'inherit'] }
      );
      const tStart = Date.now();
      for (let n = n0; n < n1; n++) {
        await page.evaluate((ts) => window.renderAt(ts), n / fps);
        const buf = await shot();
        if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once('drain', r));
        if (n % 30 === 0) {
          console.log(`frame ${n}/${n1} ${((Date.now() - tStart) / (n - n0 + 1)).toFixed(0)} ms/frame`);
        }
      }
      ff.stdin.end();
      await new Promise((r) => ff.on('close', r));
    } else {
      throw new Error(`Unknown render mode: ${mode}`);
    }
  } finally {
    await browser.close();
    server.close();
  }
}

function realpathSafe(p) {
  try {
    return fs.realpathSync(p);
  } catch {
    return path.resolve(p);
  }
}

if (process.argv[1] && realpathSafe(process.argv[1]) === realpathSafe(fileURLToPath(import.meta.url))) {
  main().catch((err) => {
    console.error(`[render] error: ${err.message}`);
    process.exit(1);
  });
}
