// Seeded generator of synthetic supermarket maps and shopping baskets.
// Used for demos and benchmarks; real maps can be any JSON in the same format.

export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const BRANDS = ['Alpha', 'Nordic', 'Casa', 'Verde', 'Sunny', 'Oro', 'Dolce', 'Terra', 'Bell', 'Kiro'];
const ITEMS = [
  'Milk', 'Yogurt', 'Cheese', 'Bread', 'Rice', 'Pasta', 'Olive Oil', 'Coffee', 'Tea', 'Juice',
  'Cereal', 'Eggs', 'Butter', 'Chips', 'Cola', 'Water', 'Soap', 'Shampoo', 'Detergent', 'Beans',
  'Flour', 'Sugar', 'Honey', 'Ham', 'Salmon', 'Apples', 'Bananas', 'Tomatoes', 'Onions', 'Lemons',
];
const SIZES = ['250g', '500g', '1kg', '1L', '750ml', '330ml', '6x', '12x'];

// Builds a rectangular hall: outer walls, long shelf rows separated by 3-wide aisles,
// cross-aisle gaps, a few freestanding islands, one entrance and one far-away checkout.
export function generateStore({
  name = 'Synthetic hypermarket',
  width = 300,
  height = 200,
  cellSizeM = 0.5,
  productCount = 3000,
  seed = 1,
} = {}) {
  if (width < 20 || height < 20) throw new Error('store must be at least 20x20 cells');
  const rnd = mulberry32(seed);
  const g = Array.from({ length: height }, () => Array(width).fill('.'));
  for (let x = 0; x < width; x++) {
    g[0][x] = '#';
    g[height - 1][x] = '#';
  }
  for (let y = 0; y < height; y++) {
    g[y][0] = '#';
    g[y][width - 1] = '#';
  }

  // Shelf rows: one shelf cell thick, three aisle cells apart, with cross-aisle gaps.
  for (let y = 4; y < height - 4; y += 4) {
    for (let x = 3; x < width - 3; x++) {
      if ((x - 3) % 40 >= 36) continue;
      g[y][x] = 'F';
    }
  }
  // Freestanding islands (2x2 fixtures) at random spots.
  const islands = Math.floor((width * height) / 4000);
  for (let s = 0; s < islands; s++) {
    const x = 5 + Math.floor(rnd() * (width - 12));
    const y = 5 + Math.floor(rnd() * (height - 12));
    if (g[y][x] === '.' && g[y + 1][x] === '.' && g[y][x + 1] === '.' && g[y + 1][x + 1] === '.') {
      for (const [dx, dy] of [[0, 0], [1, 0], [0, 1], [1, 1]]) g[y + dy][x + dx] = 'F';
    }
  }

  const cx = Math.floor(width / 2);
  g[height - 1][cx] = 'S';
  g[Math.floor(height / 2)][width - 1] = 'E';

  // Products go on shelf cells, chosen at random.
  const shelves = [];
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) if (g[y][x] === 'F') shelves.push([x, y]);
  for (let i = shelves.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [shelves[i], shelves[j]] = [shelves[j], shelves[i]];
  }
  const count = Math.min(productCount, shelves.length);
  const products = [];
  for (let i = 0; i < count; i++) {
    const [x, y] = shelves[i];
    const item = ITEMS[Math.floor(rnd() * ITEMS.length)];
    const size = SIZES[Math.floor(rnd() * SIZES.length)];
    const brand = BRANDS[Math.floor(rnd() * BRANDS.length)];
    products.push({
      id: String(4000000 + i),
      shortName: `${item} ${size}`,
      brand,
      x,
      y,
    });
  }

  return {
    name,
    cellSizeM,
    layout: g.map((row) => row.join('')),
    entrance: { x: cx, y: height - 1 },
    checkout: { x: width - 1, y: Math.floor(height / 2) },
    products,
  };
}

// Random basket of `size` distinct products. The list order is the customer's order.
export function generateBasket(map, size, seed = 1) {
  const rnd = mulberry32(seed);
  const pool = map.products.slice();
  const basket = [];
  for (let i = 0; i < Math.min(size, pool.length); i++) {
    const j = i + Math.floor(rnd() * (pool.length - i));
    [pool[i], pool[j]] = [pool[j], pool[i]];
    basket.push({ id: pool[i].id, shortName: pool[i].shortName });
  }
  return basket;
}

export function formatShoppingList(entries) {
  return entries.map((e) => `${e.id}:${e.shortName}`).join('\n') + '\n';
}
