// Draws banner.svg: a deck of keys, edge to edge, whose lit ones spell DACX.
// Each letter carries one media key, in the app's own order: Pause, Play, Previous, Next.
// Colours are the app's (mobile/lib/theme.dart). Run: node brand/generate.js
const fs = require('fs');
const path = require('path');

const W = 1280, COLS = 24, ROWS = 7, GAP = 8, EDGE = 12;
const KEY = (W - 2 * EDGE - GAP * (COLS - 1)) / COLS;
const H = Math.round(2 * EDGE + ROWS * KEY + (ROWS - 1) * GAP);
const RADIUS = KEY * 0.2;

const BG = '#060608', SLOT = '#0e0e11', EDGE_LINE = '#1c1c22';
const VIOLET = '#7c3aed', GREEN = '#1ed760', INK = '#ffffff';

const LETTERS = [
  ['###.', '#..#', '#..#', '#..#', '###.'],
  ['.##.', '#..#', '####', '#..#', '#..#'],
  ['.###', '#...', '#...', '#...', '.###'],
  ['#...#', '.#.#.', '..#..', '.#.#.', '#...#'],
];
// Which key of each letter carries a glyph: [row, col, glyph]
const GLYPHS = [[2, 0, 'pause'], [2, 1, 'play'], [2, 0, 'prev'], [2, 2, 'next']];

const n = (v) => +v.toFixed(2);

function glyph(kind, cx, cy, fill) {
  const s = KEY * 0.2;
  const bar = (x) => `<rect x="${n(x)}" y="${n(cy - s)}" width="${n(s * 0.5)}" height="${n(2 * s)}" rx="1.5"/>`;
  const tri = (x, dir) => `<path d="M${n(x)} ${n(cy - s)}L${n(x + dir * s * 1.5)} ${n(cy)}L${n(x)} ${n(cy + s)}Z"/>`;
  const shape = {
    pause: bar(cx - s * 0.75) + bar(cx + s * 0.25),
    play: tri(cx - s * 0.6, 1),
    prev: bar(cx - s) + tri(cx + s, -1),
    next: tri(cx - s, 1) + bar(cx + s * 0.5),
  }[kind];
  return `<g fill="${fill}">${shape}</g>`;
}

const lit = new Map();
LETTERS.forEach((rows, i) => rows.forEach((row, r) => [...row].forEach((c, k) => {
  if (c !== '#') return;
  const [gr, gc, kind] = GLYPHS[i];
  lit.set(`${r + 1},${2 + i * 5 + k}`, r === gr && k === gc ? kind : '');
})));

let slots = '', keys = '';
for (let r = 0; r < ROWS; r++) {
  for (let c = 0; c < COLS; c++) {
    const x = EDGE + c * (KEY + GAP), y = EDGE + r * (KEY + GAP);
    const box = `x="${n(x)}" y="${n(y)}" width="${n(KEY)}" height="${n(KEY)}" rx="${n(RADIUS)}"`;
    slots += `<rect ${box}/>`;
    const kind = lit.get(`${r},${c}`);
    if (kind === undefined) continue;
    const playing = kind === 'play';
    const mark = kind ? glyph(kind, x + KEY / 2, y + KEY / 2, playing ? BG : INK) : '';
    // Left to right, top to bottom within a column, like the app's own start.
    keys += `<g class="k" style="animation-delay:${n(0.15 + c * 0.035 + r * 0.03)}s"><rect ${box} fill="${playing ? GREEN : VIOLET}"/>${mark}</g>\n`;
  }
}

// Keys are fully drawn without the animation, so a viewer that ignores it still sees the name.
fs.writeFileSync(path.join(__dirname, 'banner.svg'), `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="A deck of dark keys. The lit ones spell DACX.">
<style>
  .k { animation: on .45s cubic-bezier(.2,.8,.2,1) backwards; transform-box: fill-box; transform-origin: center }
  @keyframes on { from { opacity: 0; transform: scale(.86) } }
  @media (prefers-reduced-motion: reduce) { .k { animation: none } }
</style>
<rect width="${W}" height="${H}" fill="${BG}"/>
<g fill="${SLOT}" stroke="${EDGE_LINE}">${slots}</g>
${keys}</svg>
`);
console.log(`banner.svg ${W} x ${H}`);
