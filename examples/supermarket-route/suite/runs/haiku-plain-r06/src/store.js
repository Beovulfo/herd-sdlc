// Loads a supermarket map and a shopping list, and precomputes everything the
// planner needs: pick cells for each product and the exact walking-distance
// matrix between all stops (entrance, every item, checkout).

import { Grid } from './grid.js';

// Shopping list format: one product per line, "id:short name" (the name is
// informative only; lookup is by id). Blank lines and lines starting with # are ignored.
export function parseShoppingList(text) {
  const entries = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const sep = line.indexOf(':');
    const id = (sep === -1 ? line : line.slice(0, sep)).trim();
    const shortName = sep === -1 ? '' : line.slice(sep + 1).trim();
    entries.push({ id, shortName });
  }
  return entries;
}

function resolvePoint(grid, point, ch, label) {
  if (point) {
    if (!grid.inBounds(point.x, point.y)) throw new Error(`${label} (${point.x},${point.y}) is outside the map`);
    return grid.index(point.x, point.y);
  }
  const found = grid.findChars(ch);
  if (found.length === 0) return null;
  return found[0];
}

// Chooses where the picker stands to take a product: the walkable cell next to the
// shelf that is closest (by walking) to the entrance. Products on floor cells are
// picked where they stand.
function pickCellFor(grid, cell, fromEntrance, id) {
  if (grid.isWalkable(cell)) return cell;
  let best = -1;
  for (const nb of grid.neighbors(cell)) {
    const d = fromEntrance[nb];
    if (d < 0) continue;
    if (best === -1 || d < fromEntrance[best]) best = nb;
  }
  if (best === -1) throw new Error(`product ${id} cannot be reached from any aisle`);
  return best;
}

export function loadStore(map, shoppingList) {
  if (!map || !Array.isArray(map.layout)) throw new Error('map.layout (array of strings) is required');
  const grid = new Grid(map.layout);
  const cellSizeM = map.cellSizeM ?? 1;
  if (!(cellSizeM > 0)) throw new Error('map.cellSizeM must be a positive number (metres per grid cell)');

  const entrance = resolvePoint(grid, map.entrance, 'S', 'entrance');
  if (entrance === null) throw new Error('no entrance: set map.entrance or mark one cell "S" in the layout');
  let checkout = resolvePoint(grid, map.checkout, 'E', 'checkout');
  if (checkout === null) checkout = entrance;
  if (!grid.isWalkable(entrance)) throw new Error('entrance must be on a walkable cell');
  if (!grid.isWalkable(checkout)) throw new Error('checkout must be on a walkable cell');

  const fromEntrance = grid.bfs(entrance).dist;

  // Index products by id.
  const byId = new Map();
  for (const p of map.products ?? []) {
    const id = String(p.id);
    if (byId.has(id)) throw new Error(`duplicate product id ${id} on the map`);
    if (!grid.inBounds(p.x, p.y)) throw new Error(`product ${id} at (${p.x},${p.y}) is outside the map`);
    const cell = grid.index(p.x, p.y);
    byId.set(id, {
      id,
      shortName: p.shortName ?? '',
      x: p.x,
      y: p.y,
      cell,
      pick: pickCellFor(grid, cell, fromEntrance, id),
    });
  }

  // Resolve the basket, reporting every unknown id at once.
  const missing = shoppingList.filter((e) => !byId.has(e.id)).map((e) => e.id);
  if (missing.length) throw new Error(`products not found on the map: ${missing.join(', ')}`);
  const items = shoppingList.map((e) => byId.get(e.id));

  // Stops: 0 = entrance, 1..n = items in requested order, n+1 = checkout.
  const stopCells = [entrance, ...items.map((it) => it.pick), checkout];
  const stopNames = ['entrance', ...items.map((it) => it.id), 'checkout'];
  const m = stopCells.length;
  const D = [];
  for (let i = 0; i < m; i++) {
    const { dist } = grid.bfs(stopCells[i]);
    const row = new Int32Array(m);
    for (let j = 0; j < m; j++) {
      const d = dist[stopCells[j]];
      if (d < 0) throw new Error(`${stopNames[j]} is unreachable from ${stopNames[i]}`);
      row[j] = d;
    }
    D.push(row);
  }

  return {
    name: map.name ?? 'store',
    grid,
    cellSizeM,
    entrance,
    checkout,
    items,
    n: items.length,
    stopCells,
    D,
  };
}
