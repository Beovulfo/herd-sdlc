import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Grid } from '../src/grid.js';
import { parseShoppingList, loadStore } from '../src/store.js';
import { listOrderRoute, nearestNeighbourRoute, heldKarpRoute, optimizeRoute, routeCost } from '../src/planner.js';
import { simulateRoute, runRoute, routeKpis, expandRoute } from '../src/simulate.js';
import { compareRoutes } from '../src/evaluate.js';
import { generateStore, generateBasket } from '../src/mapgen.js';

// A 7x5 store: entrance bottom-left, checkout far right, one shelf bar with a gap.
const SMALL = {
  name: 'small',
  cellSizeM: 1,
  layout: [
    '#######',
    '#.....#',
    '#FFF..#',
    '#.....#',
    '#S...E#',
  ],
  products: [
    { id: 'A', shortName: 'Apples', x: 1, y: 2 },
    { id: 'B', shortName: 'Bread', x: 3, y: 2 },
    { id: 'C', shortName: 'Cola', x: 5, y: 0 }, // wall cell: picked from the aisle beside it
  ],
};

function permutations(arr) {
  if (arr.length <= 1) return [arr];
  const out = [];
  arr.forEach((v, i) => {
    for (const rest of permutations([...arr.slice(0, i), ...arr.slice(i + 1)])) out.push([v, ...rest]);
  });
  return out;
}

function randomMatrix(m, seed) {
  let s = seed;
  const rnd = () => ((s = (Math.imul(s, 1103515245) + 12345) & 0x7fffffff) / 0x7fffffff);
  const D = [];
  for (let i = 0; i < m; i++) D.push(new Int32Array(m));
  for (let i = 0; i < m; i++) for (let j = i + 1; j < m; j++) D[i][j] = D[j][i] = 1 + Math.floor(rnd() * 50);
  return D;
}

test('BFS gives shortest walking distances and respects walls', () => {
  const g = new Grid(['....', '.##.', '....']);
  const { dist } = g.bfs(g.index(0, 0));
  assert.equal(dist[g.index(3, 0)], 3);
  assert.equal(dist[g.index(3, 1)], 4);
  // (1,1) and (2,1) are walls: (3,2) is reached via the bottom row, 5 steps.
  assert.equal(dist[g.index(1, 1)], -1);
  assert.equal(dist[g.index(3, 2)], 5);
});

test('store: pick cell is the aisle nearest the entrance; distances are exact', () => {
  const list = parseShoppingList('A:Apples\nB:Bread\nC:Cola\n');
  const store = loadStore(SMALL, list);
  assert.equal(store.n, 3);
  const g = store.grid;
  // Apples on (1,2): accessible from (1,1) and (1,3); (1,3) is nearer the entrance (1,4).
  assert.equal(store.stopCells[1], g.index(1, 3));
  // Cola on the wall-row shelf is not walkable; its access cell (5,1) is picked.
  assert.equal(store.stopCells[3], g.index(5, 1));
  // Matrix is symmetric and zero on the diagonal.
  for (let i = 0; i < store.D.length; i++) {
    assert.equal(store.D[i][i], 0);
    for (let j = 0; j < store.D.length; j++) assert.equal(store.D[i][j], store.D[j][i]);
  }
});

test('store: unknown product ids are all reported at once', () => {
  assert.throws(() => loadStore(SMALL, parseShoppingList('X:nope\nY:nope2\n')), /X, Y/);
});

test('store: unreachable products are rejected', () => {
  const map = { ...SMALL, layout: ['#####', '#S#E#', '#####'], products: [{ id: 'A', shortName: 'a', x: 2, y: 0 }] };
  assert.throws(() => loadStore(map, parseShoppingList('A:a')), /unreachable|cannot be reached/);
});

test('parseShoppingList handles comments, blanks and missing names', () => {
  const list = parseShoppingList('# basket\n\n4006:Milk 1L\n 123 \n');
  assert.deepEqual(list, [
    { id: '4006', shortName: 'Milk 1L' },
    { id: '123', shortName: '' },
  ]);
});

test('Held-Karp matches brute force on random matrices', () => {
  for (let n = 1; n <= 6; n++) {
    for (let seed = 1; seed <= 5; seed++) {
      const D = randomMatrix(n + 2, seed * 31 + n);
      const items = Array.from({ length: n }, (_, i) => i + 1);
      let best = Infinity;
      for (const p of permutations(items)) best = Math.min(best, routeCost(D, [0, ...p, n + 1]));
      const route = heldKarpRoute(D, n);
      assert.equal(routeCost(D, route), best, `n=${n} seed=${seed}`);
      assert.deepEqual([...route].sort((a, b) => a - b), [0, ...items, n + 1].sort((a, b) => a - b));
    }
  }
});

test('heuristic returns a valid route no worse than nearest-neighbour', () => {
  const map = generateStore({ width: 120, height: 80, productCount: 800, seed: 3 });
  const store = loadStore(map, generateBasket(map, 25, 9));
  const { route, exact } = optimizeRoute(store.D, store.n, { seed: 1 });
  assert.equal(exact, false);
  assert.equal(route[0], 0);
  assert.equal(route[route.length - 1], store.n + 1);
  assert.deepEqual([...route.slice(1, -1)].sort((a, b) => a - b), Array.from({ length: store.n }, (_, i) => i + 1));
  assert.ok(routeCost(store.D, route) <= routeCost(store.D, nearestNeighbourRoute(store.D, store.n)));
});

test('simulation: live distance and time equal the planner numbers', () => {
  const map = generateStore({ width: 90, height: 60, productCount: 400, seed: 5, cellSizeM: 0.5 });
  const store = loadStore(map, generateBasket(map, 12, 4));
  const route = listOrderRoute(store.n);
  const opts = { walkSpeedMps: 1.2, pickSeconds: 7 };
  const expected = routeKpis(store, route, opts);
  const end = runRoute(store, route, opts);
  assert.ok(Math.abs(end.distanceM - expected.distanceM) < 1e-9);
  assert.ok(Math.abs(end.timeS - expected.timeS) < 1e-9);
  assert.equal(end.picked, store.n);
  assert.equal(end.steps, expandRoute(store, route).cells.length - 1);
});

test('simulation: events are time-ordered, picks happen at item stops, checkout last', () => {
  const store = loadStore(SMALL, parseShoppingList('C:Cola\nA:Apples\nB:Bread\n'));
  // Items in list order are C, A, B (stops 1, 2, 3). Route visits A, B, then C.
  const route = [0, 2, 3, 1, 4];
  const events = [...simulateRoute(store, route)];
  for (let k = 1; k < events.length; k++) assert.ok(events[k].t >= events[k - 1].t);
  const picks = events.filter((e) => e.type === 'pick').map((e) => e.item.id);
  assert.deepEqual(picks, ['A', 'B', 'C']);
  assert.equal(events.at(-2).type, 'checkout');
  assert.equal(events.at(-1).type, 'done');
});

test('optimized route is never worse than list-order and reports a saving', () => {
  const map = generateStore({ width: 150, height: 100, productCount: 1200, seed: 7 });
  const store = loadStore(map, generateBasket(map, 18, 2));
  const r = compareRoutes(store, { seed: 2 });
  assert.ok(r.optimized.distanceM <= r.list.distanceM + 1e-9);
  assert.ok(r.saving.distance >= 0);
  assert.ok(r.saving.time <= 1);
});
