#!/usr/bin/env node
// Command-line interface for the supermarket route optimizer.
//
//   route.js compare   --map store.json --list basket.txt [--svg out.svg] [--walk 1.0] [--pick 10]
//   route.js simulate  --map store.json --list basket.txt [--route optimized|list|nearest] [--speed 60] [--walk 1.0] [--pick 10] [--no-sleep]
//   route.js benchmark [--runs 5]
//   route.js gen-map   --width 300 --height 200 --products 3000 --seed 1 --out store.json
//   route.js gen-basket --map store.json --size 30 --seed 2 --out basket.txt

import { readFileSync, writeFileSync } from 'node:fs';
import { parseShoppingList, loadStore } from '../src/store.js';
import { compareRoutes, DEFAULTS } from '../src/evaluate.js';
import { listOrderRoute, optimizeRoute, nearestNeighbourRoute } from '../src/planner.js';
import { simulateRoute } from '../src/simulate.js';
import { generateStore, generateBasket, formatShoppingList } from '../src/mapgen.js';
import { renderRoutesSvg } from '../src/svg.js';

function parseArgs(argv) {
  const command = argv[0];
  const flags = {};
  for (let i = 1; i < argv.length; i++) {
    const tok = argv[i];
    if (!tok.startsWith('--')) throw new Error(`unexpected argument: ${tok}`);
    const key = tok.slice(2);
    const next = argv[i + 1];
    if (next === undefined || next.startsWith('--')) {
      flags[key] = true;
    } else {
      flags[key] = next;
      i++;
    }
  }
  return { command, flags };
}

const num = (v, def) => (v === undefined ? def : Number(v));

function loadInputs(flags) {
  if (!flags.map || !flags.list) throw new Error('--map and --list are required');
  const map = JSON.parse(readFileSync(flags.map, 'utf8'));
  const list = parseShoppingList(readFileSync(flags.list, 'utf8'));
  return loadStore(map, list);
}

function mmss(sec) {
  const s = Math.round(sec);
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

const pct = (x) => `${(x * 100).toFixed(1)}%`;

function cmdCompare(flags) {
  const store = loadInputs(flags);
  const opts = {
    walkSpeedMps: num(flags.walk, DEFAULTS.walkSpeedMps),
    pickSeconds: num(flags.pick, DEFAULTS.pickSeconds),
    seed: num(flags.seed, DEFAULTS.seed),
  };
  const r = compareRoutes(store, opts);
  const row = (label, a, b, c, unit) => `${label.padEnd(26)}${a.padStart(14)}${b.padStart(14)}${c.padStart(14)}  ${unit}`;

  console.log(`Store: ${store.name} | grid ${store.grid.width}x${store.grid.height} | ${store.cellSizeM} m/cell`);
  console.log(`Basket: ${store.n} items | walk ${opts.walkSpeedMps} m/s | ${opts.pickSeconds} s per pick`);
  console.log('');
  console.log(row('KPI', 'list-order', 'nearest-nb', 'optimized', ''));
  console.log(row('distance-covered (m)', r.list.distanceM.toFixed(1), r.nearest.distanceM.toFixed(1), r.optimized.distanceM.toFixed(1), ''));
  console.log(row('time-to-prepare (min)', (r.list.timeS / 60).toFixed(2), (r.nearest.timeS / 60).toFixed(2), (r.optimized.timeS / 60).toFixed(2), ''));
  console.log('');
  console.log(`Saving vs list-order: distance ${pct(r.saving.distance)} | time-to-prepare ${pct(r.saving.time)}`);
  console.log(`Saving vs nearest-nb: distance ${pct(r.saving.distanceVsNearest)} | time-to-prepare ${pct(r.saving.timeVsNearest)}`);
  console.log(`Optimizer: ${r.optimized.exact ? 'exact (Held-Karp)' : 'heuristic (2-opt + or-opt + kicks)'}`);
  console.log(`Target >30% time saving: ${r.saving.time > 0.3 ? 'MET' : 'NOT MET'}`);

  if (flags.svg) {
    const svg = renderRoutesSvg(store, [
      { route: listOrderRoute(store.n), color: '#dc2626', label: `list-order ${mmss(r.list.timeS)}` },
      { route: r.optimized.route, color: '#16a34a', label: `optimized ${mmss(r.optimized.timeS)}` },
    ], { title: `${store.name} — basket of ${store.n}` });
    writeFileSync(flags.svg, svg);
    console.log(`SVG written to ${flags.svg}`);
  }
}

async function cmdSimulate(flags) {
  const store = loadInputs(flags);
  const opts = {
    walkSpeedMps: num(flags.walk, DEFAULTS.walkSpeedMps),
    pickSeconds: num(flags.pick, DEFAULTS.pickSeconds),
  };
  const which = flags.route ?? 'optimized';
  let route;
  if (which === 'list') route = listOrderRoute(store.n);
  else if (which === 'nearest') route = nearestNeighbourRoute(store.D, store.n);
  else if (which === 'optimized') route = optimizeRoute(store.D, store.n, { seed: num(flags.seed, 1) }).route;
  else throw new Error(`--route must be optimized, list or nearest (got ${which})`);

  // speed = simulated seconds per real second (e.g. 60 => a minute of walking takes 1 s).
  const speed = num(flags.speed, 60);
  const sleep = flags['no-sleep'] ? null : (ms) => new Promise((res) => setTimeout(res, ms));
  const tty = process.stdout.isTTY;
  console.log(`Simulating "${which}" route through ${store.name}, ${store.n} items (speed x${speed})`);
  let prevT = 0;
  let lastDraw = 0;
  let livePending = false;
  const draw = (ev) => {
    const line = `t=${mmss(ev.timeS)}  distance=${ev.distanceM.toFixed(1).padStart(7)} m  picked=${String(ev.picked).padStart(3)}/${store.n}`;
    if (tty) {
      process.stdout.write(`\r${line}`);
      livePending = true;
    }
  };
  for (const ev of simulateRoute(store, route, opts)) {
    if (sleep && ev.t > prevT) await sleep(((ev.t - prevT) * 1000) / speed);
    prevT = ev.t;
    if (ev.type === 'pick') {
      if (livePending) process.stdout.write('\n');
      livePending = false;
      console.log(`  pick ${ev.item.id.padEnd(9)} ${ev.item.shortName.padEnd(18)} at t=${mmss(ev.timeS)} dist=${ev.distanceM.toFixed(1)} m`);
    } else if (ev.type === 'checkout') {
      if (livePending) process.stdout.write('\n');
      livePending = false;
      console.log(`  at checkout t=${mmss(ev.timeS)}`);
    } else if (ev.type === 'done') {
      if (livePending) process.stdout.write('\n');
      console.log(`DONE  time-to-prepare-basket=${mmss(ev.timeS)} (${ev.timeS.toFixed(1)} s)  distance-covered=${ev.distanceM.toFixed(1)} m  steps=${ev.steps}`);
    } else if (ev.type === 'move' || ev.type === 'start') {
      const now = Date.now();
      if (now - lastDraw > 100 || ev.type === 'start') {
        draw(ev);
        lastDraw = now;
      }
    }
  }
}

function cmdBenchmark(flags) {
  const runs = num(flags.runs, 5);
  const configs = [
    { label: 'small  120x80  (800 SKUs)', width: 120, height: 80, products: 800, sizes: [10, 20] },
    { label: 'medium 200x150 (2000 SKUs)', width: 200, height: 150, products: 2000, sizes: [10, 20, 40] },
    { label: 'large  300x200 (3000 SKUs)', width: 300, height: 200, products: 3000, sizes: [20, 40] },
    { label: 'xlarge 500x300 (8000 SKUs)', width: 500, height: 300, products: 8000, sizes: [40] },
  ];
  console.log(`Benchmark: ${runs} seeded runs per row; list-order = customer order; time = walk + picks`);
  console.log('');
  console.log('store                          basket  dist-save(min/mean)  time-save(min/mean)  time-save vs nearest-nb(mean)  plan+sim ms');
  let all = [];
  for (const c of configs) {
    for (const size of c.sizes) {
      const dist = [];
      const time = [];
      const timeNN = [];
      let optMs = 0;
      for (let s = 1; s <= runs; s++) {
        const map = generateStore({ width: c.width, height: c.height, productCount: c.products, seed: s });
        const basket = generateBasket(map, size, 1000 + s);
        const store = loadStore(map, basket);
        const t0 = Date.now();
        const r = compareRoutes(store, { seed: s });
        optMs += Date.now() - t0;
        dist.push(r.saving.distance);
        time.push(r.saving.time);
        timeNN.push(r.saving.timeVsNearest);
      }
      all = all.concat(time);
      const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
      const minOf = (a) => Math.min(...a);
      console.log(
        `${c.label.padEnd(31)}${String(size).padStart(6)}  ${pct(minOf(dist)).padStart(9)} / ${pct(mean(dist)).padEnd(8)}  ${pct(minOf(time)).padStart(9)} / ${pct(mean(time)).padEnd(8)}  ${pct(mean(timeNN)).padStart(20)}  ${(optMs / runs).toFixed(1)} ms`,
      );
    }
  }
  const mn = Math.min(...all);
  console.log('');
  console.log(`Worst-case time saving vs list-order across all rows: ${pct(mn)}; rows where it is >30%: ${all.filter((x) => x > 0.3).length}/${all.length}`);
}

async function main() {
  const { command, flags } = parseArgs(process.argv.slice(2));
  switch (command) {
    case 'compare':
      return cmdCompare(flags);
    case 'simulate':
      return await cmdSimulate(flags);
    case 'benchmark':
      return cmdBenchmark(flags);
    case 'gen-map': {
      const map = generateStore({
        width: num(flags.width, 300),
        height: num(flags.height, 200),
        productCount: num(flags.products, 3000),
        cellSizeM: num(flags.cell, 0.5),
        seed: num(flags.seed, 1),
        name: flags.name ?? 'Synthetic hypermarket',
      });
      writeFileSync(flags.out ?? 'store.json', JSON.stringify(map));
      return console.log(`Map written: ${map.products.length} products, ${map.layout[0].length}x${map.layout.length} cells`);
    }
    case 'gen-basket': {
      const map = JSON.parse(readFileSync(flags.map, 'utf8'));
      const basket = generateBasket(map, num(flags.size, 30), num(flags.seed, 2));
      writeFileSync(flags.out ?? 'basket.txt', formatShoppingList(basket));
      return console.log(`Basket written: ${basket.length} items`);
    }
    default:
      console.log('usage: route.js <compare|simulate|benchmark|gen-map|gen-basket> [flags]  (see README.md)');
      process.exitCode = command ? 1 : 0;
  }
}

try {
  await main();
} catch (err) {
  console.error(`error: ${err.message}`);
  process.exitCode = 1;
}
