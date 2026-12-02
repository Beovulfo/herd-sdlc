// Grid model of a supermarket floor plan.
//
// Any layout works: walkable cells are the aisle floor ('.'), the entrance ('S')
// and the checkout ('E'). Every other character (shelves, walls, fixtures,
// columns, ...) blocks movement. Distances are shortest walking paths on the
// 4-connected grid, computed with BFS, so open floors, islands, dead ends and
// arbitrary aisle networks are all handled without special cases.

export const WALKABLE = new Set(['.', 'S', 'E']);

const DIRS = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
];

export class Grid {
  constructor(rows) {
    if (!Array.isArray(rows) || rows.length === 0) {
      throw new Error('layout must be a non-empty array of strings');
    }
    this.height = rows.length;
    this.width = Math.max(...rows.map((r) => r.length));
    this.chars = rows.map((r) => r.padEnd(this.width, '#'));
    this.walkable = new Uint8Array(this.width * this.height);
    for (let y = 0; y < this.height; y++) {
      for (let x = 0; x < this.width; x++) {
        this.walkable[y * this.width + x] = WALKABLE.has(this.chars[y][x]) ? 1 : 0;
      }
    }
  }

  get size() {
    return this.width * this.height;
  }

  index(x, y) {
    return y * this.width + x;
  }

  coords(i) {
    return { x: i % this.width, y: Math.floor(i / this.width) };
  }

  inBounds(x, y) {
    return Number.isInteger(x) && Number.isInteger(y) && x >= 0 && y >= 0 && x < this.width && y < this.height;
  }

  isWalkable(i) {
    return this.walkable[i] === 1;
  }

  // Indices of every cell whose character equals `ch`.
  findChars(ch) {
    const out = [];
    for (let y = 0; y < this.height; y++) {
      for (let x = 0; x < this.width; x++) {
        if (this.chars[y][x] === ch) out.push(this.index(x, y));
      }
    }
    return out;
  }

  // Walkable 4-neighbours of cell i.
  neighbors(i) {
    const { x, y } = this.coords(i);
    const out = [];
    for (const [dx, dy] of DIRS) {
      const nx = x + dx;
      const ny = y + dy;
      if (this.inBounds(nx, ny) && this.isWalkable(this.index(nx, ny))) out.push(this.index(nx, ny));
    }
    return out;
  }

  // Single-source BFS. Returns { dist, parent } as typed arrays over all cells;
  // dist is -1 for unreachable cells, parent is -1 for the source.
  bfs(source) {
    const W = this.width;
    const H = this.height;
    const n = W * H;
    const dist = new Int32Array(n).fill(-1);
    const parent = new Int32Array(n).fill(-1);
    const queue = new Int32Array(n);
    let head = 0;
    let tail = 0;
    dist[source] = 0;
    queue[tail++] = source;
    while (head < tail) {
      const cur = queue[head++];
      const x = cur % W;
      const y = (cur - x) / W;
      const d = dist[cur] + 1;
      const visit = (nb) => {
        if (this.walkable[nb] && dist[nb] === -1) {
          dist[nb] = d;
          parent[nb] = cur;
          queue[tail++] = nb;
        }
      };
      if (x > 0) visit(cur - 1);
      if (x < W - 1) visit(cur + 1);
      if (y > 0) visit(cur - W);
      if (y < H - 1) visit(cur + W);
    }
    return { dist, parent };
  }

  // Cell indices from the BFS source to `target` (inclusive), or null if unreachable.
  pathTo(search, target) {
    if (search.dist[target] < 0) return null;
    const path = [];
    for (let c = target; c !== -1; c = search.parent[c]) path.push(c);
    path.reverse();
    return path;
  }
}
