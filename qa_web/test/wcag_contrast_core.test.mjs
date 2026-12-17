// Copyright 2026 Google LLC / HaRiSystem
// SPDX-License-Identifier: Apache-2.0
// Pure offline Node --test suite for wcag_contrast_core.mjs (zero external deps).

import test from 'node:test';
import assert from 'node:assert/strict';
import {
  boxSum2d,
  evaluateRegionContrast,
  parseCssColor,
  parseNum,
  rgbLuma,
  wcagRatio,
} from '../wcag_contrast_core.mjs';

function makeSolidRgba(width, height, r, g, b, a = 255) {
  const buf = new Uint8Array(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    buf[i * 4] = r;
    buf[i * 4 + 1] = g;
    buf[i * 4 + 2] = b;
    buf[i * 4 + 3] = a;
  }
  return buf;
}

function makeSplitRgba(width, height, topRgb, botRgb) {
  const buf = new Uint8Array(width * height * 4);
  const midY = Math.floor(height / 2);
  for (let y = 0; y < height; y++) {
    const [r, g, b] = y < midY ? topRgb : botRgb;
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      buf[i] = r;
      buf[i + 1] = g;
      buf[i + 2] = b;
      buf[i + 3] = 255;
    }
  }
  return buf;
}

test('parseNum validates finite numbers and inclusive/exclusive bounds', () => {
  assert.equal(parseNum('0.25', 'p', 0, 1), 0.25);
  assert.equal(parseNum(0, 'lo', 0, 1, false), 0);
  assert.throws(() => parseNum(0, 'gt', 0, 1, true), /Invalid gt/);
  assert.throws(() => parseNum('abc', 'num'), /Invalid num/);
  assert.throws(() => parseNum(2, 'hi', 0, 1), /Invalid hi/);
});

test('parseCssColor parses #rgb, #rgba, #rrggbb, #rrggbbaa, rgb(), and rgba()', () => {
  assert.deepEqual(parseCssColor('#0f8'), [0, 255, 136, 1]);
  const shortRgba = parseCssColor('#f008');
  assert.deepEqual(shortRgba.slice(0, 3), [255, 0, 0]);
  assert.ok(Math.abs(shortRgba[3] - 0x88 / 255) < 1e-6);

  assert.deepEqual(parseCssColor('#1a2b3c'), [0x1a, 0x2b, 0x3c, 1]);
  const longRgba = parseCssColor('#11223380');
  assert.deepEqual(longRgba.slice(0, 3), [0x11, 0x22, 0x33]);
  assert.ok(Math.abs(longRgba[3] - 0x80 / 255) < 1e-6);

  assert.deepEqual(parseCssColor('rgb(12, 34, 56)'), [12, 34, 56, 1]);
  assert.deepEqual(parseCssColor('rgba(12, 34, 56, 0.5)'), [12, 34, 56, 0.5]);

  assert.throws(() => parseCssColor('hsl(120, 50%, 50%)'), /Unsupported color format/);
  assert.throws(() => parseCssColor('rgb(300, 0, 0)'), /Invalid RGB channel/);
});

test('rgbLuma and wcagRatio match exact WCAG 2.1 specification', () => {
  const black = rgbLuma(0, 0, 0);
  const white = rgbLuma(255, 255, 255);
  assert.equal(black, 0);
  assert.ok(Math.abs(white - 1) < 1e-12);
  assert.ok(Math.abs(wcagRatio(white, black) - 21.0) < 1e-9);
  assert.equal(wcagRatio(0.5, 0.5), 1.0);
});

test('boxSum2d computes exact integral-image neighborhood sums across corners and center', () => {
  // 4x4 grid of all ones with radius 1 (3x3 window)
  const w = 4;
  const h = 4;
  const ones = new Uint8Array(w * h).fill(1);
  const sums = boxSum2d(ones, w, h, 1);

  // Corners see 2x2 = 4 pixels; edges see 2x3 = 6; interior sees 3x3 = 9
  assert.equal(sums[0], 4);
  assert.equal(sums[1], 6);
  assert.equal(sums[3], 4);
  assert.equal(sums[1 * w + 1], 9);
  assert.equal(sums[2 * w + 2], 9);
  assert.equal(sums[3 * w + 3], 4);

  // Single impulse at (2, 1) with radius 1 affects only its 3x3 footprint
  const impulse = new Uint8Array(w * h);
  impulse[1 * w + 2] = 1;
  const impSum = boxSum2d(impulse, w, h, 1);
  assert.equal(impSum[0], 0);
  assert.equal(impSum[1 * w + 2], 1);
  assert.equal(impSum[0 * w + 1], 1);
  assert.equal(impSum[2 * w + 3], 1);
  assert.equal(impSum[3 * w + 0], 0);
});

test('evaluateRegionContrast passes high contrast and fails low contrast', () => {
  const darkBg = makeSolidRgba(120, 60, 16, 24, 40);
  const passAudit = evaluateRegionContrast(darkBg, 120, 60, [
    { label: 'body', color: '#f3f4f6', fontSize: 16, fontWeight: 400, x0: 10, y0: 10, x1: 110, y1: 50 },
  ]);
  assert.equal(passAudit.passed, true);
  assert.equal(passAudit.results[0].reqRatio, 4.5);
  assert.ok(passAudit.results[0].medRatio > 14);
  assert.ok(passAudit.results[0].lumaStd < 0.001);

  const midBg = makeSolidRgba(120, 60, 95, 95, 95);
  const failAudit = evaluateRegionContrast(midBg, 120, 60, [
    { label: 'low-contrast', color: '#777777', fontSize: 16, fontWeight: 400, x0: 10, y0: 10, x1: 110, y1: 50 },
  ]);
  assert.equal(failAudit.passed, false);
  assert.ok(failAudit.results[0].reasons.some((r) => r.includes('median')));
});

test('evaluateRegionContrast enforces WCAG 2.1 large text thresholds (24px or bold >= 18.66px)', () => {
  // Background #1a1a1a vs foreground #6f6f6f gives contrast ratio ~3.57:1:
  // passes >= 3.0 (large text) and fails < 4.5 (normal text).
  const bg = makeSolidRgba(120, 60, 0x1a, 0x1a, 0x1a);
  const baseBox = { color: '#6f6f6f', x0: 10, y0: 10, x1: 110, y1: 50 };

  const normal16 = evaluateRegionContrast(bg, 120, 60, [{ ...baseBox, label: 'normal-16', fontSize: 16, fontWeight: 400 }]);
  assert.equal(normal16.passed, false);
  assert.equal(normal16.results[0].isLarge, false);
  assert.equal(normal16.results[0].reqRatio, 4.5);

  const nonBold1866 = evaluateRegionContrast(bg, 120, 60, [{ ...baseBox, label: 'reg-18.66', fontSize: 18.66, fontWeight: 400 }]);
  assert.equal(nonBold1866.passed, false);
  assert.equal(nonBold1866.results[0].isLarge, false);

  const bold1866 = evaluateRegionContrast(bg, 120, 60, [{ ...baseBox, label: 'bold-18.66', fontSize: 18.66, fontWeight: 700 }]);
  assert.equal(bold1866.passed, true);
  assert.equal(bold1866.results[0].isLarge, true);
  assert.equal(bold1866.results[0].reqRatio, 3.0);

  const large24 = evaluateRegionContrast(bg, 120, 60, [{ ...baseBox, label: 'large-24', fontSize: 24, fontWeight: 400 }]);
  assert.equal(large24.passed, true);
  assert.equal(large24.results[0].isLarge, true);
  assert.equal(large24.results[0].reqRatio, 3.0);
});

test('evaluateRegionContrast rejects busy horizon background unless allowBusyBg is enabled', () => {
  // Top half very light (#f0f0f0), bottom half very dark (#101010) -> lumaStd ~0.44 > 0.20.
  // Use #7c7c7c foreground (or use minRatioOverride: 1.5 so only lumaStd triggers the gate).
  const splitBg = makeSplitRgba(120, 60, [240, 240, 240], [16, 16, 16]);
  const region = { label: 'cover-title', color: '#8a8a8a', fontSize: 48, fontWeight: 700, x0: 10, y0: 10, x1: 110, y1: 50 };

  const strict = evaluateRegionContrast(splitBg, 120, 60, [region], {
    minRatioOverride: 1.5,
    maxLumaStd: 0.2,
    allowBusyBg: false,
  });
  assert.equal(strict.passed, false);
  assert.ok(strict.results[0].lumaStd > 0.35);
  assert.ok(strict.results[0].reasons.some((r) => r.includes('busy edge')));

  const perRegionOverride = evaluateRegionContrast(
    splitBg,
    120,
    60,
    [{ ...region, allowBusyBg: true }],
    { minRatioOverride: 1.5, maxLumaStd: 0.2 }
  );
  assert.equal(perRegionOverride.passed, true);

  const globalOverride = evaluateRegionContrast(splitBg, 120, 60, [region], {
    minRatioOverride: 1.5,
    maxLumaStd: 0.2,
    allowBusyBg: true,
  });
  assert.equal(globalOverride.passed, true);
});
