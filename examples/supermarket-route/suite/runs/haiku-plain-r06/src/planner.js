// Route planning over the stop distance matrix D (see store.js).
//
// A route is an array of stop indices [0, ...item stops in visiting order, n+1]:
// it starts at the entrance (0), visits every item (1..n) once, and ends at the
// checkout (n+1). Planning is an open-path TSP with fixed endpoints.

const EPS = 1e-9;

export const EXACT_MAX_ITEMS = 13; // Held-Karp is O(2^n * n^2): exact up to here

export function routeCost(D, route) {
  let total = 0;
  for (let k = 0; k + 1 < route.length; k++) total += D[route[k]][route[k + 1]];
  return total;
}

// Baseline: visit the items in the order the customer listed them.
export function listOrderRoute(n) {
  const route = [0];
  for (let i = 1; i <= n; i++) route.push(i);
  route.push(n + 1);
  return route;
}

// Reference heuristic: always walk to the closest remaining item.
export function nearestNeighbourRoute(D, n) {
  const todo = new Set();
  for (let i = 1; i <= n; i++) todo.add(i);
  const route = [0];
  let cur = 0;
  while (todo.size) {
    let best = -1;
    for (const j of todo) {
      if (best === -1 || D[cur][j] < D[cur][best]) best = j;
    }
    route.push(best);
    todo.delete(best);
    cur = best;
  }
  route.push(n + 1);
  return route;
}

// Exact optimum via Held-Karp dynamic programming over subsets of items.
export function heldKarpRoute(D, n) {
  if (n === 0) return [0, 1];
  const states = 1 << n;
  const dp = new Float64Array(states * n).fill(Infinity);
  const par = new Int8Array(states * n).fill(-1);
  for (let j = 0; j < n; j++) dp[(1 << j) * n + j] = D[0][j + 1];
  for (let mask = 1; mask < states; mask++) {
    for (let j = 0; j < n; j++) {
      if (!(mask & (1 << j))) continue;
      const cur = dp[mask * n + j];
      if (cur === Infinity) continue;
      for (let k = 0; k < n; k++) {
        if (mask & (1 << k)) continue;
        const nm = mask | (1 << k);
        const val = cur + D[j + 1][k + 1];
        if (val < dp[nm * n + k]) {
          dp[nm * n + k] = val;
          par[nm * n + k] = j;
        }
      }
    }
  }
  const full = states - 1;
  let bestJ = 0;
  let bestVal = Infinity;
  for (let j = 0; j < n; j++) {
    const val = dp[full * n + j] + D[j + 1][n + 1];
    if (val < bestVal) {
      bestVal = val;
      bestJ = j;
    }
  }
  const order = [];
  let mask = full;
  let j = bestJ;
  while (j !== -1) {
    order.push(j + 1);
    const pj = par[mask * n + j];
    mask ^= 1 << j;
    j = pj;
  }
  order.reverse();
  return [0, ...order, n + 1];
}

// Local search on an open path with fixed endpoints (path[0] and path[last] never move).
function twoOpt(D, p) {
  let improved = false;
  const L = p.length;
  for (let i = 1; i < L - 2; i++) {
    for (let j = i + 1; j < L - 1; j++) {
      const a = p[i - 1];
      const b = p[i];
      const c = p[j];
      const d = p[j + 1];
      const delta = D[a][c] + D[b][d] - D[a][b] - D[c][d];
      if (delta < -EPS) {
        for (let lo = i, hi = j; lo < hi; lo++, hi--) [p[lo], p[hi]] = [p[hi], p[lo]];
        improved = true;
      }
    }
  }
  return improved;
}

// Move a segment of 1..3 consecutive stops elsewhere, optionally reversed.
function orOpt(D, p) {
  const L = p.length;
  for (let k = 1; k <= 3; k++) {
    for (let i = 1; i + k - 1 <= L - 2; i++) {
      const prev = p[i - 1];
      const s0 = p[i];
      const s1 = p[i + k - 1];
      const next = p[i + k];
      const removeGain = D[prev][s0] + D[s1][next] - D[prev][next];
      if (removeGain <= EPS) continue;
      const candidates = [];
      for (let q = 0; q <= L - 2; q++) {
        if (q > i - 2 && q < i + k) continue; // edges touching the segment
        candidates.push(q);
      }
      for (const q of candidates) {
        const a = p[q];
        const b = p[q + 1];
        const fwd = D[a][s0] + D[s1][b] - D[a][b];
        const rev = D[a][s1] + D[s0][b] - D[a][b];
        const insert = Math.min(fwd, rev);
        if (insert - removeGain < -EPS) {
          const seg = p.splice(i, k);
          const at = p.indexOf(a);
          p.splice(at + 1, 0, ...(rev < fwd ? seg.reverse() : seg));
          return true;
        }
      }
    }
  }
  return false;
}

function localSearch(D, p) {
  let improved = true;
  while (improved) {
    improved = twoOpt(D, p) || orOpt(D, p);
  }
  return p;
}

// Double-bridge kick on the interior of the path (endpoints untouched).
// For cuts i < j < k inside 1..L-2 the result is p[0..i] + p[j+1..k] + p[i+1..j] + p[k+1..].
function doubleBridge(p, rnd) {
  const L = p.length;
  const interior = L - 2;
  if (interior < 4) return p.slice();
  const cuts = new Set();
  while (cuts.size < 3) cuts.add(1 + Math.floor(rnd() * interior));
  const [i, j, k] = [...cuts].sort((x, y) => x - y);
  return [...p.slice(0, i + 1), ...p.slice(j + 1, k + 1), ...p.slice(i + 1, j + 1), ...p.slice(k + 1)];
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Best route found: exact for small baskets, otherwise iterated local search
// (2-opt + or-opt, with double-bridge kicks) started from nearest-neighbour.
export function optimizeRoute(D, n, { seed = 1, kicks = 40 } = {}) {
  if (n <= EXACT_MAX_ITEMS) return { route: heldKarpRoute(D, n), exact: true };
  return { route: heuristicRoute(D, n, { seed, kicks }), exact: false };
}

// Iterated local search, usable for any basket size.
export function heuristicRoute(D, n, { seed = 1, kicks = 40 } = {}) {
  const rnd = mulberry32(seed);
  let best = localSearch(D, nearestNeighbourRoute(D, n).slice());
  let bestCost = routeCost(D, best);
  for (let it = 0; it < kicks; it++) {
    const cand = localSearch(D, doubleBridge(best, rnd));
    const cost = routeCost(D, cand);
    if (cost < bestCost - EPS) {
      best = cand;
      bestCost = cost;
    }
  }
  return best;
}
