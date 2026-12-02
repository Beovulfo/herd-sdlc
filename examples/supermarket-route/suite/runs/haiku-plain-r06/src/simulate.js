// Step-by-step simulation of the delivery guy walking a route.
//
// The walker moves one grid cell at a time along real shortest paths (BFS), picks
// each item when it reaches the item's stop, and walks to the checkout. Time and
// distance are accumulated per step, so the KPIs can be read at any moment.

import { routeCost } from './planner.js';

// Full cell-by-cell trace of a route. stopAt[k] = index into `cells` where stop k is reached.
export function expandRoute(store, route) {
  const { grid, stopCells } = store;
  const cells = [stopCells[route[0]]];
  const stopAt = [0];
  for (let k = 1; k < route.length; k++) {
    const from = cells[cells.length - 1];
    const to = stopCells[route[k]];
    if (from !== to) {
      const path = grid.pathTo(grid.bfs(from), to);
      if (!path) throw new Error(`stop ${route[k]} unreachable from stop ${route[k - 1]}`);
      for (let s = 1; s < path.length; s++) cells.push(path[s]);
    }
    stopAt.push(cells.length - 1);
  }
  return { cells, stopAt };
}

// Generator of simulation events. Times are simulated seconds.
//   { type: 'start' | 'move' | 'pick' | 'checkout', t, distanceM, timeS, ... }
// KPIs at any event: timeS (time-to-prepare-basket so far) and distanceM (distance covered so far).
export function* simulateRoute(store, route, { walkSpeedMps = 1.0, pickSeconds = 10 } = {}) {
  const { cells, stopAt } = expandRoute(store, route);
  const stepS = store.cellSizeM / walkSpeedMps;
  const n = store.n;
  let t = 0;
  let distanceM = 0;
  let k = 0;
  const { x: sx, y: sy } = store.grid.coords(cells[0]);
  yield { type: 'start', t, timeS: t, distanceM, x: sx, y: sy, picked: 0 };
  let picked = 0;
  for (let c = 0; c < cells.length; c++) {
    if (c > 0) {
      t += stepS;
      distanceM += store.cellSizeM;
      const { x, y } = store.grid.coords(cells[c]);
      yield { type: 'move', t, timeS: t, distanceM, x, y, picked };
    }
    while (k < stopAt.length && stopAt[k] === c) {
      const stop = route[k];
      k++;
      if (stop >= 1 && stop <= n) {
        t += pickSeconds;
        picked++;
        const item = store.items[stop - 1];
        yield { type: 'pick', t, timeS: t, distanceM, item, x: item.x, y: item.y, picked };
      } else if (stop === n + 1) {
        yield { type: 'checkout', t, timeS: t, distanceM, picked };
      }
    }
  }
  yield { type: 'done', t, timeS: t, distanceM, picked, steps: cells.length - 1 };
}

// Runs the simulation to completion without emitting intermediate events.
export function runRoute(store, route, opts = {}) {
  let last = null;
  for (const ev of simulateRoute(store, route, opts)) last = ev;
  return last;
}

// Closed-form KPIs (same numbers as runRoute, computed from the distance matrix).
export function routeKpis(store, route, { walkSpeedMps = 1.0, pickSeconds = 10 } = {}) {
  const cells = routeCost(store.D, route);
  const distanceM = cells * store.cellSizeM;
  const walkS = distanceM / walkSpeedMps;
  const pickS = store.n * pickSeconds;
  return { route, cells, distanceM, walkS, pickS, timeS: walkS + pickS };
}
