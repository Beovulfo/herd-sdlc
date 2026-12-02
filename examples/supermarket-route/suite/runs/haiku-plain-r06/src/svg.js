// Renders the floor plan and one or more routes as a standalone SVG.

import { expandRoute } from './simulate.js';

export function renderRoutesSvg(store, routes, { px = 4, title = store.name } = {}) {
  const { grid } = store;
  const W = grid.width * px;
  const H = grid.height * px + 28;

  // Walls and fixtures as one compact path.
  let blocked = '';
  for (let y = 0; y < grid.height; y++) {
    for (let x = 0; x < grid.width; x++) {
      if (!grid.walkable[y * grid.width + x]) blocked += `M${x * px} ${y * px + 28}h${px}v${px}h-${px}z`;
    }
  }

  const products = store.items
    .map((it) => `<circle cx="${it.x * px + px / 2}" cy="${it.y * px + px / 2 + 28}" r="${px * 0.9}" fill="#f59e0b"/>`)
    .join('');

  const paths = routes
    .map((r) => {
      const { cells } = expandRoute(store, r.route);
      const pts = cells
        .map((c) => {
          const { x, y } = grid.coords(c);
          return `${x * px + px / 2},${y * px + px / 2 + 28}`;
        })
        .join(' ');
      return `<polyline points="${pts}" fill="none" stroke="${r.color}" stroke-width="${Math.max(1, px / 2)}" stroke-linejoin="round" opacity="0.85"><title>${r.label}</title></polyline>`;
    })
    .join('\n');

  const { x: ex, y: ey } = grid.coords(store.entrance);
  const { x: cx, y: cy } = grid.coords(store.checkout);
  const legend = routes
    .map((r, i) => `<text x="${8 + i * 260}" y="18" font-size="13" font-family="sans-serif" fill="${r.color}">■ ${r.label}</text>`)
    .join('');

  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
<rect width="${W}" height="${H}" fill="#ffffff"/>
${legend}
<path d="${blocked}" fill="#cbd5e1"/>
${products}
${paths}
<circle cx="${ex * px + px / 2}" cy="${ey * px + px / 2 + 28}" r="${px * 1.5}" fill="#16a34a"/>
<circle cx="${cx * px + px / 2}" cy="${cy * px + px / 2 + 28}" r="${px * 1.5}" fill="#dc2626"/>
<text x="${W - 8}" y="18" font-size="13" font-family="sans-serif" fill="#334155" text-anchor="end">${escapeXml(title)}</text>
</svg>
`;
}

function escapeXml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;' })[c]);
}
