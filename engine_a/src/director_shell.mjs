// SPDX-License-Identifier: MIT
// Studio Director Shell for Engine A — adapted from Aaryan1524/Visualize v3.2.0 (MIT License).
// Supports Clean Master mode (`cleanMaster: true` or `?clean=1&ui=0&audio=0`) which disables
// 100% of web chrome (dock, controls, subtitles, telemetry, callouts) and built-in kokoro-js voice.

import { BEATS, DARK_BLUEPRINT_THEME, REEFER_CONSTANTS } from "./sim_model.mjs";

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeScript(src) {
  return String(src ?? "").replace(/<\/(script)/gi, "<\\/$1");
}

function safeJson(data) {
  return JSON.stringify(data)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

/**
 * Render a self-contained HTML page hosting the Engine A 3D CAD canvas.
 *
 * When `cleanMaster` is true:
 * - Zero control bar, dock, step tabs, web subtitles, telemetry, or callout overlays are rendered.
 * - Built-in `kokoro-js` TTS is completely disabled (`kokoroEnabled: false`, `voice: null`).
 * - Canvas is locked full-bleed to `width x height` (default 1080x1920 vertical 9:16).
 */
export function buildDirectorHtml({
  title = "40ft HC Reefer Container X-Ray Airflow",
  specId = REEFER_CONSTANTS.specId,
  width = REEFER_CONSTANTS.canvasWidth,
  height = REEFER_CONSTANTS.canvasHeight,
  cleanMaster = true,
  kokoroEnabled = false,
  engineBundle = "",
} = {}) {
  if (cleanMaster && kokoroEnabled) {
    throw new Error("Clean Master mode forbids built-in kokoro-js audio (kokoroEnabled must be false).");
  }

  const runtimeConfig = {
    specId,
    width,
    height,
    aspect: width > height ? "16:9" : "9:16",
    fps: REEFER_CONSTANTS.fps,
    durationSec: REEFER_CONSTANTS.targetDurationSec,
    cleanMaster: Boolean(cleanMaster),
    uiEnabled: !cleanMaster,
    subtitlesEnabled: !cleanMaster,
    telemetryEnabled: !cleanMaster,
    dockEnabled: !cleanMaster,
    kokoroEnabled: false,
    darkBlueprint: true,
    disableZeroMeridianWatermark: true,
    footerSourceEn: DARK_BLUEPRINT_THEME.footerSourceEn,
    beats: BEATS,
  };

  const studioChromeHtml = cleanMaster
    ? ""
    : `
  <header class="sd-top" id="sd-top">
    <span class="sd-title">${esc(title)}</span>
    <span class="sd-badge">ENGINE A · STUDIO QA</span>
  </header>
  <aside class="sd-telemetry" id="sd-telemetry">
    <div><span>State</span><strong id="t-state">normal_tbar_circulation</strong></div>
    <div><span>Reach</span><strong id="t-reach">100%</strong></div>
    <div><span>Rear Temp</span><strong id="t-temp">2 °C</strong></div>
    <div><span>Clearance</span><strong id="t-gap">125 mm</strong></div>
  </aside>
  <nav class="sd-dock" id="sd-dock" aria-label="Beat controls">
    ${BEATS.map(
      (b) =>
        `<button type="button" class="sd-btn" data-step="${b.index}">${b.index + 1}. ${esc(b.actName)}</button>`,
    ).join("\n    ")}
    <button type="button" class="sd-btn" id="sd-toggle-overload">Toggle Red Load Line Breach</button>
  </nav>`;

  return `<!doctype html>
<html lang="en" data-clean-master="${cleanMaster ? "true" : "false"}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>${esc(title)}</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%;
      height: 100%;
      overflow: hidden;
      background: linear-gradient(180deg, #0A1628 0%, #0D1F3C 100%);
      font-family: system-ui, -apple-system, sans-serif;
      color: #f1f0ea;
    }
    #stage {
      position: fixed;
      inset: 0;
      width: 100vw;
      height: 100vh;
      overflow: hidden;
      background: linear-gradient(180deg, #0A1628 0%, #0D1F3C 100%);
    }
    html[data-clean-master="true"] .sd-top,
    html[data-clean-master="true"] .sd-telemetry,
    html[data-clean-master="true"] .sd-dock,
    html[data-clean-master="true"] .sd-subtitle-wrap,
    html[data-clean-master="true"] .sd-callouts,
    html[data-clean-master="true"] #sd-callout-svg {
      display: none !important;
      visibility: hidden !important;
      pointer-events: none !important;
    }
    .sd-top {
      position: fixed; top: 16px; left: 16px; right: 16px; z-index: 10;
      display: flex; justify-content: space-between; align-items: center;
      padding: 10px 14px; border-radius: 10px; background: rgba(8, 17, 32, 0.78);
      border: 1px solid rgba(203, 213, 225, 0.18); font-size: 13px;
    }
    .sd-telemetry {
      position: fixed; top: 72px; right: 16px; z-index: 10;
      display: grid; gap: 6px; padding: 10px 12px; border-radius: 10px;
      background: rgba(8, 17, 32, 0.82); border: 1px solid rgba(6, 182, 212, 0.35);
      font-size: 12px; min-width: 180px;
    }
    .sd-telemetry div { display: flex; justify-content: space-between; gap: 12px; }
    .sd-dock {
      position: fixed; left: 16px; right: 16px; bottom: 16px; z-index: 10;
      display: flex; flex-wrap: wrap; gap: 8px; justify-content: center;
      padding: 10px; border-radius: 12px; background: rgba(8, 17, 32, 0.82);
      border: 1px solid rgba(203, 213, 225, 0.18);
    }
    .sd-btn {
      background: #1e293b; color: #f1f0ea; border: 1px solid rgba(203, 213, 225, 0.25);
      border-radius: 8px; padding: 6px 10px; font-size: 12px; cursor: pointer;
    }
    .sd-btn:hover { border-color: #06b6d4; }
  </style>
</head>
<body>
  <main id="stage" aria-label="Engine A 3D CAD Reefer Viewport"></main>${studioChromeHtml}
  <script>
    window.__ENGINE_A_CONFIG = ${safeJson(runtimeConfig)};
  </script>
  <script>
${safeScript(engineBundle)}
  </script>
  <script>
    (function bootEngineADirector() {
      var cfg = window.__ENGINE_A_CONFIG || {};
      var params = new URLSearchParams(window.location.search);
      var cleanFlag =
        cfg.cleanMaster === true ||
        params.get("clean") === "1" ||
        params.get("ui") === "0";
      if (cleanFlag) {
        document.documentElement.setAttribute("data-clean-master", "true");
        cfg.cleanMaster = true;
        cfg.uiEnabled = false;
        cfg.subtitlesEnabled = false;
        cfg.telemetryEnabled = false;
        cfg.dockEnabled = false;
        cfg.kokoroEnabled = false;
      }

      var stageEl = document.getElementById("stage");
      var controller = null;
      if (typeof window.__mountReeferEngineA === "function") {
        controller = window.__mountReeferEngineA(stageEl, {
          width: window.innerWidth || cfg.width || 1080,
          height: window.innerHeight || cfg.height || 1920,
          pixelRatio: 1,
        });
      }

      function syncTelemetry(st) {
        if (!st || cfg.cleanMaster) return;
        var elState = document.getElementById("t-state");
        var elReach = document.getElementById("t-reach");
        var elTemp = document.getElementById("t-temp");
        var elGap = document.getElementById("t-gap");
        if (elState) elState.textContent = st.airflowState;
        if (elReach) elReach.textContent = st.coldReachPct + "%";
        if (elTemp) elTemp.textContent = st.rearCargoTempC + " °C";
        if (elGap) elGap.textContent = st.ceilingClearanceMm + " mm";
      }

      if (!cfg.cleanMaster && controller) {
        document.querySelectorAll(".sd-btn[data-step]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            syncTelemetry(controller.seekStep(Number(btn.getAttribute("data-step"))));
          });
        });
        var toggleBtn = document.getElementById("sd-toggle-overload");
        if (toggleBtn) {
          toggleBtn.addEventListener("click", function () {
            var cur = controller.getState();
            var nextMode = cur.redLoadLineBreached ? "proper_load" : "overloaded_short_circuit";
            syncTelemetry(controller.setParams({ mode: nextMode, loadHeightPct: null }));
          });
        }
      }

      var api = {
        config: cfg,
        seekTime: function (t, overrides) {
          if (!controller) return null;
          var st = controller.seekTime(t, overrides);
          syncTelemetry(st);
          return st;
        },
        seekStep: function (idx) {
          if (!controller) return null;
          var st = controller.seekStep(idx);
          syncTelemetry(st);
          return st;
        },
        seek: function (ms) {
          return api.seekTime(Number(ms) / 1000);
        },
        setParams: function (p) {
          if (!controller) return null;
          var st = controller.setParams(p);
          syncTelemetry(st);
          return st;
        },
        getState: function () {
          return controller ? controller.getState() : null;
        },
        getProjectedAnchors: function (w, h) {
          return controller ? controller.getProjectedAnchors(w, h) : {};
        },
      };

      window.__engineA = api;
      window.__viz = api;
      if (controller) {
        syncTelemetry(controller.getState());
      }
    })();
  </script>
</body>
</html>
`;
}
