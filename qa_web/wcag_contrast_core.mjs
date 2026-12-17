// Copyright 2026 Google LLC
// SPDX-License-Identifier: Apache-2.0
//
// Modification Notice (Apache-2.0 Section 4(b)):
// Extracted and adapted from google-gemini/demolab (skills/nano-banana-parallax/scripts/layer_pipeline.mjs)
// at commit 482f4ef68d6faf4daca4443aca7a63d073f8f21d. All paid image-generation client code has been
// removed; this module is a pure zero-dependency Node ESM (>=22) WCAG 2.1 pixel-contrast engine.

const WEIGHT_MAP = { normal: 400, bold: 700, bolder: 700, lighter: 300 };
const HEX_RE = /^#([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;
const RGB_RE =
  /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)(?:\s*,\s*([\d.]+))?\s*\)$/i;

const LIN_LUT = Float64Array.from({ length: 256 }, (_, i) => {
  const c = i / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
});

/**
 * Parse and range-check a numeric input.
 */
export function parseNum(raw, label, lo = -Infinity, hi = Infinity, gt = false) {
  const s = String(raw ?? '').trim();
  const n = s ? Number(s) : NaN;
  if (!Number.isFinite(n) || (gt ? n <= lo : n < lo) || n > hi) {
    throw new Error(`Invalid ${label}: "${raw}".`);
  }
  return n;
}

/**
 * Parse CSS hex (#rgb, #rgba, #rrggbb, #rrggbbaa) or rgb()/rgba() into [r, g, b, alpha].
 */
export function parseCssColor(raw) {
  const text = String(raw ?? '').trim();
  const hexM = HEX_RE.exec(text);
  if (hexM) {
    let h = hexM[1];
    if (h.length <= 4) h = h.replace(/(.)/g, '$1$1');
    return [
      parseInt(h.slice(0, 2), 16),
      parseInt(h.slice(2, 4), 16),
      parseInt(h.slice(4, 6), 16),
      h.length === 8 ? parseInt(h.slice(6, 8), 16) / 255 : 1,
    ];
  }
  const m = RGB_RE.exec(text);
  if (m) {
    const ch = [m[1], m[2], m[3]].map((v) =>
      Math.round(parseNum(v, `RGB channel in "${raw}"`, 0, 255))
    );
    const a = m[4] !== undefined ? parseNum(m[4], `alpha in "${raw}"`, 0, 1) : 1;
    return [...ch, a];
  }
  throw new Error(`Unsupported color format: ${JSON.stringify(raw)}`);
}

/**
 * Compute WCAG 2.1 relative luminance for 8-bit sRGB channels [0..255].
 */
export function rgbLuma(r, g, b) {
  const ir = Math.max(0, Math.min(255, Math.round(r)));
  const ig = Math.max(0, Math.min(255, Math.round(g)));
  const ib = Math.max(0, Math.min(255, Math.round(b)));
  return 0.2126 * LIN_LUT[ir] + 0.7152 * LIN_LUT[ig] + 0.0722 * LIN_LUT[ib];
}

/**
 * Compute WCAG 2.1 contrast ratio between two relative luminances.
 */
export function wcagRatio(l1, l2) {
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

/**
 * 2D integral-image window sum over a (2*radius + 1) square neighborhood.
 */
export function boxSum2d(mask, width, height, radius) {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width <= 0 || height <= 0) {
    throw new Error(`Invalid dimensions for boxSum2d: ${width}x${height}`);
  }
  if (!Number.isInteger(radius) || radius < 0) {
    throw new Error(`Invalid radius for boxSum2d: ${radius}`);
  }
  if (mask.length < width * height) {
    throw new Error(`Mask buffer too small: expected at least ${width * height}, got ${mask.length}`);
  }

  const pad = radius + 1;
  const pw = width + 2 * radius + 1;
  const csum = new Int32Array(pw * (height + 2 * radius + 1));

  for (let y = 0; y < height; y++) {
    let rowSum = 0;
    const dst = (y + pad) * pw;
    const prev = dst - pw;
    for (let x = 0; x < width; x++) {
      rowSum += mask[y * width + x];
      csum[dst + x + pad] = csum[prev + x + pad] + rowSum;
    }
    for (let x = width; x < width + radius; x++) {
      csum[dst + x + pad] = csum[prev + x + pad] + rowSum;
    }
  }
  for (let y = height; y < height + radius; y++) {
    const dst = (y + pad) * pw;
    csum.copyWithin(dst, dst - pw, dst);
  }

  const win = 2 * radius + 1;
  const out = new Int32Array(width * height);
  for (let y = 0; y < height; y++) {
    const r1 = (y + win) * pw;
    const r0 = y * pw;
    for (let x = 0; x < width; x++) {
      out[y * width + x] = csum[r1 + x + win] - csum[r0 + x + win] - csum[r1 + x] + csum[r0 + x];
    }
  }
  return out;
}

function percentileSorted(arr, q) {
  if (arr.length <= 1) return arr[0] ?? 0;
  const idx = (q / 100) * (arr.length - 1);
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  return lo === hi ? arr[lo] : arr[lo] + (idx - lo) * (arr[hi] - arr[lo]);
}

export function resolveBoxPixels(region, imgW, imgH) {
  const norm = (vals) => Math.max(...vals.map(Math.abs)) <= 1.05;
  let x0, y0, x1, y1;
  if ('x0' in region && 'y0' in region && 'x1' in region && 'y1' in region) {
    [x0, y0, x1, y1] = ['x0', 'y0', 'x1', 'y1'].map((k) => parseNum(region[k], k));
    if (norm([x0, y0, x1, y1])) {
      x0 *= imgW;
      x1 *= imgW;
      y0 *= imgH;
      y1 *= imgH;
    }
  } else {
    let [x, y, w, h] = ['x', 'y', 'w', 'h'].map((k) => parseNum(region[k], k));
    if (norm([x, y, w, h])) {
      x *= imgW;
      w *= imgW;
      y *= imgH;
      h *= imgH;
    }
    x0 = x;
    y0 = y;
    x1 = x + w;
    y1 = y + h;
  }
  const ix0 = Math.max(0, Math.min(imgW - 2, Math.round(x0)));
  const iy0 = Math.max(0, Math.min(imgH - 2, Math.round(y0)));
  return [
    ix0,
    iy0,
    Math.max(ix0 + 2, Math.min(imgW, Math.round(x1))),
    Math.max(iy0 + 2, Math.min(imgH, Math.round(y1))),
  ];
}

function patchBgStats(buf, channels, imgW, x0, y0, x1, y1, fgRgb, fgAlpha, fgLuma) {
  const [fr, fg, fb] = fgRgb;
  const threshSq = 38 * 38;
  const w = x1 - x0;
  const total = (y1 - y0) * w;
  const translucent = fgAlpha < 0.999;

  // Estimate rendered glyph RGB over median background so translucent text strokes are masked.
  let [mr, mg, mb] = fgRgb;
  if (translucent && total > 0) {
    const step = Math.max(1, Math.floor(total / 256));
    const sr = [], sg = [], sb = [];
    for (let p = 0; p < total; p += step) {
      const i = ((y0 + Math.floor(p / w)) * imgW + x0 + (p % w)) * channels;
      sr.push(buf[i]);
      sg.push(buf[i + 1]);
      sb.push(buf[i + 2]);
    }
    const med = (a) => a.sort((x, y) => x - y)[a.length >> 1];
    mr = fgAlpha * fr + (1 - fgAlpha) * med(sr);
    mg = fgAlpha * fg + (1 - fgAlpha) * med(sg);
    mb = fgAlpha * fb + (1 - fgAlpha) * med(sb);
  }

  let bgCount = 0;
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      const i = (y * imgW + x) * channels;
      const dr = buf[i] - mr;
      const dg = buf[i + 1] - mg;
      const db = buf[i + 2] - mb;
      if (dr * dr + dg * dg + db * db > threshSq) bgCount++;
    }
  }

  const useAll = bgCount < Math.max(20, Math.floor(0.45 * total));
  const count = useAll ? total : bgCount;
  const ratios = new Float64Array(count);
  const lumas = new Float64Array(count);
  const rs = new Uint8Array(count);
  const gs = new Uint8Array(count);
  const bs = new Uint8Array(count);

  let k = 0;
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      const i = (y * imgW + x) * channels;
      const r = buf[i];
      const g = buf[i + 1];
      const b = buf[i + 2];
      const dr = r - mr;
      const dg = g - mg;
      const db = b - mb;
      if (!useAll && dr * dr + dg * dg + db * db <= threshSq) continue;
      const bgLuma = rgbLuma(r, g, b);
      const effFgLuma = translucent
        ? rgbLuma(
            Math.round(fgAlpha * fr + (1 - fgAlpha) * r),
            Math.round(fgAlpha * fg + (1 - fgAlpha) * g),
            Math.round(fgAlpha * fb + (1 - fgAlpha) * b)
          )
        : fgLuma;
      lumas[k] = bgLuma;
      ratios[k] = wcagRatio(effFgLuma, bgLuma);
      rs[k] = r;
      gs[k] = g;
      bs[k] = b;
      k++;
    }
  }

  ratios.sort();
  rs.sort();
  gs.sort();
  bs.sort();

  let sum = 0;
  for (let i = 0; i < count; i++) sum += lumas[i];
  const meanBgLuma = count ? sum / count : 0;
  let sq = 0;
  for (let i = 0; i < count; i++) sq += (lumas[i] - meanBgLuma) ** 2;

  return {
    ratios,
    meanBgLuma,
    std: count ? Math.sqrt(sq / count) : 0,
    medBgRgb: [rs, gs, bs].map((c) => Math.round(percentileSorted(c, 50))),
  };
}

/**
 * Evaluate WCAG 2.1 pixel contrast over an in-memory RGBA (or RGB) buffer.
 *
 * Checks:
 *  - Median contrast >= reqRatio (4.5 normal text, 3.0 large >= 24px or bold >= 18.66px)
 *  - Worst-15% pixel contrast >= reqRatio * worstFactor
 *  - 3x2 / 2x2 sub-cell minimum median >= reqRatio * worstFactor
 *  - Bottom-30% last-line p20 contrast >= reqRatio * worstFactor
 *  - Background luminance standard deviation (lumaStd <= maxLumaStd unless allowBusyBg)
 */
export function evaluateRegionContrast(
  rgbaBuffer,
  width,
  height,
  regions,
  { minRatioOverride = null, worstFactor = 0.85, maxLumaStd = 0.2, allowBusyBg = false } = {}
) {
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 2 || height < 2) {
    throw new Error(`Invalid image dimensions: ${width}x${height}`);
  }
  const pixelCount = width * height;
  let channels;
  if (rgbaBuffer.length === pixelCount * 4) {
    channels = 4;
  } else if (rgbaBuffer.length === pixelCount * 3) {
    channels = 3;
  } else {
    throw new Error(
      `Invalid pixel buffer length ${rgbaBuffer.length} for ${width}x${height} (expected ${pixelCount * 4} RGBA or ${pixelCount * 3} RGB bytes)`
    );
  }

  const parsedMinRatio =
    minRatioOverride !== null && minRatioOverride !== undefined
      ? parseNum(minRatioOverride, '--min-ratio', 0, Infinity, true)
      : null;
  const parsedMaxLumaStd = parseNum(maxLumaStd, '--max-luma-std', 0, 1);

  let allPassed = true;
  const results = [];

  for (const region of regions) {
    const label = String(region.label || 'text');
    const [fr, fg, fb, fgAlpha] = parseCssColor(region.color);
    const fgRgb = [fr, fg, fb];
    const fontSize =
      region.fontSize != null && region.fontSize !== ''
        ? parseNum(String(region.fontSize).trim().replace(/px$/i, ''), 'fontSize', 0, Infinity, true)
        : 16;
    const rawW = String(region.fontWeight ?? 400).trim().toLowerCase();
    const fontWeight = Object.hasOwn(WEIGHT_MAP, rawW)
      ? WEIGHT_MAP[rawW]
      : Math.round(parseNum(rawW, 'fontWeight', 1, 1000));
    const isLarge = fontSize >= 24 || (fontSize >= 18.66 && fontWeight >= 700);
    const reqRatio =
      parsedMinRatio ??
      (region.minRatio != null
        ? parseNum(region.minRatio, `${label}.minRatio`, 0, Infinity, true)
        : isLarge
          ? 3.0
          : 4.5);
    const reqWorst = reqRatio * worstFactor;

    const [x0, y0, x1, y1] = resolveBoxPixels(region, width, height);
    const fgLuma = rgbLuma(fr, fg, fb);
    const main = patchBgStats(rgbaBuffer, channels, width, x0, y0, x1, y1, fgRgb, fgAlpha, fgLuma);
    const medRatio = percentileSorted(main.ratios, 50);
    const worstP15 = percentileSorted(main.ratios, 15);
    const lumaStd = main.std;
    const meanBgLuma = main.meanBgLuma;

    const boxW = x1 - x0;
    const boxH = y1 - y0;
    const botY0 = Math.max(y0, Math.min(y1 - 2, y0 + Math.round(boxH * 0.7)));
    const bot = patchBgStats(rgbaBuffer, channels, width, x0, botY0, x1, y1, fgRgb, fgAlpha, fgLuma);
    const lastLineMed = percentileSorted(bot.ratios, 50);
    const lastLineP20 = percentileSorted(bot.ratios, 20);

    let worstCellMed = medRatio;
    if (boxW >= 30 && boxH >= 16) {
      const cols = boxW >= 90 ? 3 : 2;
      for (let r = 0; r < 2; r++) {
        const cy0 = y0 + Math.round((boxH * r) / 2);
        const cy1 = y0 + Math.round((boxH * (r + 1)) / 2);
        for (let c = 0; c < cols; c++) {
          const cx0 = x0 + Math.round((boxW * c) / cols);
          const cx1 = x0 + Math.round((boxW * (c + 1)) / cols);
          if (cx1 > cx0 && cy1 > cy0) {
            const cell = patchBgStats(rgbaBuffer, channels, width, cx0, cy0, cx1, cy1, fgRgb, fgAlpha, fgLuma);
            worstCellMed = Math.min(worstCellMed, percentileSorted(cell.ratios, 50));
          }
        }
      }
    }

    const reasons = [];
    if (medRatio < reqRatio) reasons.push(`median ${medRatio.toFixed(2)}:1 < ${reqRatio.toFixed(2)}:1`);
    if (worstP15 < reqWorst) reasons.push(`worst-15% ${worstP15.toFixed(2)}:1 < ${reqWorst.toFixed(2)}:1`);
    if (worstCellMed < reqWorst) {
      reasons.push(`worst-subcell ${worstCellMed.toFixed(2)}:1 < ${reqWorst.toFixed(2)}:1`);
    }
    if (lastLineP20 < reqWorst) {
      reasons.push(`last-line(bot-30%) ${lastLineP20.toFixed(2)}:1 < ${reqWorst.toFixed(2)}:1`);
    }
    if (!(allowBusyBg || region.allowBusyBg) && lumaStd > parsedMaxLumaStd) {
      reasons.push(`crosses horizon/busy edge (lumaStd=${lumaStd.toFixed(2)} > ${parsedMaxLumaStd.toFixed(2)})`);
    }

    const passed = reasons.length === 0;
    if (!passed) allPassed = false;
    results.push({
      label,
      passed,
      isLarge,
      reqRatio,
      fontSize,
      fontWeight,
      box: [x0, y0, x1, y1],
      fgRgb,
      fgAlpha,
      medBgRgb: main.medBgRgb,
      meanBgLuma,
      lumaStd,
      bgStd: lumaStd,
      medRatio,
      worstCellMed,
      worstP15,
      lastLineMed,
      lastLineP20,
      reasons,
    });
  }

  return { passed: allPassed, results };
}
