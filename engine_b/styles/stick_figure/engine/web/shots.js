// Stick Figure Experimental Shots (Engine B clean port, 0% Kokoro/Parakeet/gTTS)
// Supports native 9:16 (1080x1920) and 16:9 (1920x1080) without cropping.
// Clean Master mode draws 0% burned text.

const WORDS = window.WORDS || [];
const SHOTS = [];

(function buildShowcaseShots() {
  const dur = Number((window.__STICK_CONFIG && window.__STICK_CONFIG.duration) || 15.0);
  const t1 = Math.min(4.0, dur * (4 / 15));
  const t2 = Math.min(10.0, dur * (10 / 15));
  const isWide = W > H;
  const cx = W * 0.5;
  const floorY = isWide ? H * 0.78 : H * 0.68;
  const charScale = isWide ? 470 : 540;

  function drawStageBackdrop(ctx, t, warmBoost) {
    const sky = ctx.createLinearGradient(0, 0, 0, H);
    sky.addColorStop(0, warmBoost ? '#261447' : '#1b1d3a');
    sky.addColorStop(0.65, warmBoost ? '#46215e' : '#2d3561');
    sky.addColorStop(1, '#1c182c');
    ctx.fillStyle = sky;
    ctx.fillRect(0, 0, W, H);

    // Stage floor planks
    ctx.fillStyle = '#c58b52';
    ctx.fillRect(0, floorY, W, H - floorY);
    ctx.fillStyle = '#a96f3a';
    ctx.fillRect(0, floorY, W, 24);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    ctx.beginPath();
    ctx.moveTo(0, floorY);
    ctx.lineTo(W, floorY);
    ctx.stroke();

    // Spotlight cone from top center
    const sway = Math.sin(t * 2.2) * (isWide ? 45 : 30);
    const cone = ctx.createLinearGradient(cx + sway, 0, cx, floorY + 120);
    cone.addColorStop(0, 'rgba(255, 243, 176, 0.52)');
    cone.addColorStop(0.75, 'rgba(255, 232, 130, 0.22)');
    cone.addColorStop(1, 'rgba(255, 232, 130, 0.04)');
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(cx - 50 + sway, 0);
    ctx.lineTo(cx + 50 + sway, 0);
    ctx.lineTo(cx + (isWide ? 420 : 340), floorY + 140);
    ctx.lineTo(cx - (isWide ? 420 : 340), floorY + 140);
    ctx.closePath();
    ctx.fillStyle = cone;
    ctx.fill();
    ctx.restore();

    // Floor spotlight oval
    ellipse(ctx, cx, floorY + 38, isWide ? 310 : 260, 56);
    ctx.fillStyle = 'rgba(255, 244, 186, 0.38)';
    ctx.fill();
  }

  function drawCurtains(ctx, openFrac) {
    const cw = Math.max(40, (W * 0.5) * (1 - openFrac * 0.84));
    for (const side of [-1, 1]) {
      const x0 = side < 0 ? 0 : W - cw;
      const grad = ctx.createLinearGradient(x0, 0, x0 + cw, 0);
      grad.addColorStop(0, '#9d172d');
      grad.addColorStop(0.5, '#c91f3b');
      grad.addColorStop(1, '#7f1224');
      ctx.fillStyle = grad;
      ctx.fillRect(x0, 0, cw, floorY + 24);
      ctx.strokeStyle = INK;
      ctx.lineWidth = 7;
      ctx.strokeRect(x0, -6, cw, floorY + 30);
    }
    // Top valance
    ctx.fillStyle = '#8b1427';
    ctx.fillRect(0, 0, W, isWide ? 82 : 115);
    ctx.fillStyle = '#f5c542';
    ctx.fillRect(0, isWide ? 74 : 107, W, 12);
  }

  // Beat 1 (0..4s): Bright stage spotlight, stick actor pauses with confused pose & sweat drops
  SHOTS.push({
    start: 0.0,
    end: t1,
    tr: 'whip',
    draw(ctx, lt, t) {
      const camZoom = 1.0 + easeOut(clamp(lt / Math.max(0.5, t1))) * 0.07;
      const [sx, sy] = shake(t, 3.0, 0.8, 1);
      ctx.save();
      ctx.translate(cx + sx, H * 0.48 + sy);
      ctx.scale(camZoom, camZoom);
      ctx.translate(-cx, -H * 0.48);

      drawStageBackdrop(ctx, t, false);
      drawCurtains(ctx, 0.72 + 0.12 * easeOut(clamp(lt / 1.2)));

      const hop = Math.abs(Math.sin(lt * 4.5)) * 18;
      drawStick(ctx, {
        x: cx,
        y: floorY + 18 - hop,
        s: charScale,
        hat: 'none',
        cols: PAL.blue,
        headTilt: Math.sin(lt * 3.4) * 0.16,
        lean: 0.04 * Math.sin(lt * 2.5),
        arms: {
          L: [-0.95 - 0.12 * Math.sin(lt * 4), -0.65],
          R: [1.05 + 0.12 * Math.cos(lt * 4), -0.5],
        },
        legs: { L: [0.16, -0.06], R: [0.16, -0.06] },
        face: { brow: 'worried', mouth: 'o', eyes: 'wide' },
      });

      // Comic thought bubbles + sweat (100% non-text visual gags)
      const popK = backOut(clamp((lt - 0.55) / 0.35));
      if (popK > 0.01) {
        sweat(ctx, cx + 110, floorY - charScale * 0.84, 24 * popK, 0.95);
        star5(ctx, cx - 155, floorY - charScale * 0.96, 30 * popK, lt * 1.4, '#ffd23a');
        burst(ctx, cx + 165, floorY - charScale * 0.92, 34 * popK, 9, '#ff6b6b', 7);
      }
      ctx.restore();
    },
  });

  // Beat 2 (4..10s): Split gag — silly hopping stick leg vs cheering theater curtain opening
  SHOTS.push({
    start: t1,
    end: t2,
    tr: 'whip',
    draw(ctx, lt, t) {
      const midX = cx;
      const splitSpan = Math.max(0.5, t2 - t1);
      const openFrac = easeOut(clamp((lt - 0.4) / (splitSpan * 0.55)));

      // Left panel: silly hopping stick figure on bright comic yellow backdrop
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, midX, H);
      ctx.clip();
      ctx.fillStyle = '#ffe58f';
      ctx.fillRect(0, 0, midX, H);
      ctx.fillStyle = '#f2c94c';
      ctx.fillRect(0, floorY, midX, H - floorY);
      const bounce = Math.abs(Math.sin(lt * 7.2)) * 85;
      drawStick(ctx, {
        x: midX * 0.52,
        y: floorY + 12 - bounce,
        s: charScale * 0.86,
        hat: 'none',
        cols: PAL.red,
        lean: Math.sin(lt * 7.2) * 0.18,
        arms: { L: [1.3, -0.4], R: [1.3, -0.4] },
        legs: { L: [0.05, 0.05], R: [1.15, -1.35] },
        face: { brow: 'shock', mouth: 'open', eyes: 'wide' },
      });
      burst(ctx, midX * 0.52 + 88, floorY - 56 - bounce * 0.4, 48 + Math.sin(lt * 10) * 8, 11, '#ff7849', 12);
      ctx.restore();

      // Right panel: cheering theater curtain opening wide with spotlight stars
      ctx.save();
      ctx.beginPath();
      ctx.rect(midX, 0, W - midX, H);
      ctx.clip();
      ctx.fillStyle = '#1f295c';
      ctx.fillRect(midX, 0, W - midX, H);
      ctx.fillStyle = '#c58b52';
      ctx.fillRect(midX, floorY, W - midX, H - floorY);
      const rCx = midX + (W - midX) * 0.5;
      ellipse(ctx, rCx, floorY + 25, 210, 44);
      ctx.fillStyle = 'rgba(255, 243, 176, 0.42)';
      ctx.fill();
      drawStick(ctx, {
        x: rCx,
        y: floorY + 14 - Math.abs(Math.sin(lt * 5.2)) * 26,
        s: charScale * 0.86,
        hat: 'none',
        cols: PAL.green,
        arms: { L: [2.35, -0.25], R: [2.35, -0.25] },
        legs: { L: [0.22, -0.05], R: [0.22, -0.05] },
        face: { brow: 'happy', mouth: 'grin', eyes: 'happy' },
        blush: true,
      });
      // Right panel curtain sweep
      const cEdge = (W - midX) * 0.44 * (1 - openFrac * 0.82);
      ctx.fillStyle = '#c91f3b';
      ctx.fillRect(midX, 0, cEdge, floorY + 20);
      ctx.fillRect(W - cEdge, 0, cEdge, floorY + 20);
      for (let i = 0; i < 4; i++) {
        star5(ctx, rCx + (i - 1.5) * 95, floorY - charScale * 0.92 + Math.sin(lt * 4 + i) * 18, 22, lt + i, '#ffe14d');
      }
      ctx.restore();

      // Bold comic split divider line
      line(ctx, midX, 0, midX, H, 12, INK);
    },
  });

  // Beat 3 (10..15s): Confident stick actor bows under confetti dots with clean caption space
  SHOTS.push({
    start: t2,
    end: dur,
    tr: 'cut',
    draw(ctx, lt, t) {
      drawStageBackdrop(ctx, t, true);
      drawCurtains(ctx, 0.96);

      const bowK = ease(clamp(lt / 1.1));
      drawStick(ctx, {
        x: cx,
        y: floorY + 18,
        s: charScale * 1.02,
        hat: 'none',
        cols: PAL.purple,
        lean: 0.24 * Math.sin(bowK * Math.PI * 0.7),
        headTilt: 0.12 * bowK,
        arms: {
          L: [1.6 + 0.55 * bowK, -0.35],
          R: [0.85 + 0.8 * bowK, -0.5],
        },
        legs: { L: [0.18, -0.04], R: [0.26, -0.08] },
        face: { brow: 'happy', mouth: 'grin', eyes: 'happy' },
        blush: true,
      });

      // Deterministic celebratory confetti dots (staying above lower caption safe band)
      const colors = ['#ffd23a', '#38bdf8', '#f97316', '#4ade80', '#f472b6', '#ffffff'];
      const R = rng(42);
      for (let i = 0; i < 48; i++) {
        const bx = R() * W;
        const speed = 130 + R() * 210;
        const y0 = -R() * 400;
        const py = ((y0 + lt * speed) % (floorY + 60) + (floorY + 60)) % (floorY + 60);
        const px = bx + Math.sin(lt * 3.1 + i) * 28;
        const rad = 8 + (i % 4) * 4;
        circle(ctx, px, py, rad);
        fillStroke(ctx, colors[i % colors.length], 3, INK);
      }
    },
  });
})();
