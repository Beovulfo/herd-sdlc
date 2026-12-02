// Compares the list-order route (baseline) with the optimized route.

import { listOrderRoute, nearestNeighbourRoute, optimizeRoute } from './planner.js';
import { routeKpis } from './simulate.js';

export const DEFAULTS = { walkSpeedMps: 1.0, pickSeconds: 10, seed: 1, kicks: 40 };

export function compareRoutes(store, opts = {}) {
  const o = { ...DEFAULTS, ...opts };
  const kpiOpts = { walkSpeedMps: o.walkSpeedMps, pickSeconds: o.pickSeconds };
  const listRoute = listOrderRoute(store.n);
  const nnRoute = nearestNeighbourRoute(store.D, store.n);
  const { route: optRoute, exact } = optimizeRoute(store.D, store.n, { seed: o.seed, kicks: o.kicks });

  const list = routeKpis(store, listRoute, kpiOpts);
  const nearest = routeKpis(store, nnRoute, kpiOpts);
  const optimized = { ...routeKpis(store, optRoute, kpiOpts), exact };

  const saving = (base, opt) => (base > 0 ? 1 - opt / base : 0);
  return {
    list,
    nearest,
    optimized,
    saving: {
      distance: saving(list.distanceM, optimized.distanceM),
      time: saving(list.timeS, optimized.timeS),
      distanceVsNearest: saving(nearest.distanceM, optimized.distanceM),
      timeVsNearest: saving(nearest.timeS, optimized.timeS),
    },
  };
}
