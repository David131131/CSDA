import { chanceOfFive, collectOutcomes } from "./score.js";

// Valve's ordered matching list for the six-team pools in rounds four and five.
// Digits refer to positions in the pool after Buchholz and initial-seed sorting.
const latePatterns = [
  "162534",
  "162435",
  "152634",
  "152436",
  "142635",
  "142536",
  "162345",
  "152346",
  "132645",
  "132546",
  "142356",
  "132456",
  "123645",
  "123546",
  "123456",
].map((pattern) => Array.from(pattern, (d) => Number(d) - 1));

function pair(pool, opponents, round) {
  const seen = (a, b) => (opponents[a] & (1 << b)) !== 0;
  if (round >= 4) {
    for (const pattern of latePatterns) {
      const order = pattern.map((i) => pool[i]);
      if (
        !seen(order[0], order[1]) &&
        !seen(order[2], order[3]) &&
        !seen(order[4], order[5])
      )
        return order;
    }
    throw Error("No legal late-round pairing");
  }
  if (!pool.length) return [];
  const [first, ...others] = pool;
  for (let i = others.length - 1; i >= 0; i--) {
    if (seen(first, others[i])) continue;
    const rest = pair(
      [...others.slice(0, i), ...others.slice(i + 1)],
      opponents,
      round,
    );
    if (rest) return [first, others[i], ...rest];
  }
  return null;
}

function randomSource(seed) {
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    // Mix high and low bits before converting to a uniform draw.
    let x = Math.imul(seed ^ (seed >>> 16), 0x85ebca6b);
    x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
    return ((x ^ (x >>> 16)) >>> 0) / 4294967296;
  };
}

export const slots = ["unbeaten", "advance", "winless"];
const capacities = [2, 6, 2];

// Optimize the entire slip jointly: assigning a team to one slot removes it
// from the other two. Expected correct picks is additive even for linked results.
export function allocate(teams) {
  let states = new Map([["0,0,0", { score: 0, counts: [0, 0, 0], picks: [] }]]);
  for (const [index, team] of teams.entries()) {
    const next = new Map(states);
    for (const state of states.values()) {
      for (const [group, slot] of slots.entries()) {
        if (state.counts[group] >= capacities[group]) continue;
        const counts = state.counts.slice();
        counts[group]++;
        const key = counts.join(","),
          score = state.score + team[slot];
        if (!next.has(key) || next.get(key).score < score) {
          next.set(key, {
            counts,
            score,
            picks: [...state.picks, { index, slot }],
          });
        }
      }
    }
    states = next;
  }
  return states.get("2,6,2").picks;
}

function matrixOdds(matrix, field, firstMatch) {
  const cutoff = Date.parse(matrix.asOf);
  const generated = Date.parse(matrix.generatedAt);
  const kickoff = Date.parse(firstMatch);
  if (
    !["frozen", "replay"].includes(matrix.mode) ||
    !(cutoff < kickoff && generated >= cutoff) ||
    (matrix.mode === "frozen" && generated >= kickoff)
  )
    throw Error("Invalid matrix dates");
  const order = new Map(field.map((team, i) => [team.id, i]));
  const odds = field.map(() => Array(field.length).fill(null));
  for (const [a, b, p] of matrix.probabilities) {
    const i = order.get(a), j = order.get(b);
    if (
      i === undefined || j === undefined || i === j ||
      odds[i][j] !== null || !Number.isFinite(p) || p < 0 || p > 1
    )
      throw Error("Invalid matchup probability");
    odds[i][j] = p;
    odds[j][i] = 1 - p;
  }
  if (odds.some((row, i) => row.some((p, j) => i !== j && p === null)))
    throw Error("Incomplete matchup matrix");
  return odds;
}

export function forecast(stage, runs = 50000, { useMatrix = Boolean(stage.matrix) } = {}) {
  const { openers, matrix } = stage;
  const field = [
    ...openers.map((m) => m.higherSeed),
    ...openers.map((m) => m.lowerSeed),
  ];
  if (
    openers.length !== 8 ||
    new Set(field.map((t) => t.id)).size !== 16 ||
    field.some((t) => !Number.isFinite(t.elo)) ||
    openers.some(
      (m) =>
        !Number.isFinite(m.winProbability) ||
        m.winProbability < 0 ||
        m.winProbability > 1,
    ) ||
    !(Date.parse(stage.asOf) < Date.parse(stage.firstMatch))
  )
    throw Error("Incomplete or late stage snapshot");
  const odds = useMatrix ? matrixOdds(matrix, field, stage.firstMatch) : field.map((a) =>
    field.map((b) => {
      const p = 1 / (1 + 10 ** ((b.elo - a.elo) / 400));
      return p * p * (3 - 2 * p);
    }),
  );
  const openings = openers.map((m, i) => useMatrix ? odds[i][i + 8] : m.winProbability);
  const random = randomSource(20261202);
  const counts = field.map(() => ({ unbeaten: 0, advance: 0, winless: 0 }));
  function simulateStage() {
    const wins = Array(16).fill(0),
      losses = Array(16).fill(0),
      opponents = Array(16).fill(0);
    function play(a, b, p) {
      const aWon = random() < p;
      wins[aWon ? a : b]++;
      losses[aWon ? b : a]++;
      opponents[a] |= 1 << b;
      opponents[b] |= 1 << a;
    }
    openings.forEach((p, i) => play(i, i + 8, p));
    for (let round = 2; round <= 5; round++) {
      const pools = new Map();
      const difficulty = field.map((_, i) =>
        wins.reduce(
          (sum, w, j) => sum + (opponents[i] & (1 << j) ? w - losses[j] : 0),
          0,
        ),
      );
      for (let i = 0; i < 16; i++) {
        if (wins[i] === 3 || losses[i] === 3) continue;
        if (!pools.has(wins[i])) pools.set(wins[i], []);
        pools.get(wins[i]).push(i);
      }
      for (const pool of pools.values()) {
        pool.sort((a, b) => difficulty[b] - difficulty[a] || a - b);
        const order = pair(pool, opponents, round);
        if (!order) throw Error("No legal Swiss pairing");
        for (let i = 0; i < order.length; i += 2) {
          const a = order[i],
            b = order[i + 1];
          play(a, b, odds[a][b]);
        }
      }
    }
    return wins.map((w, i) => {
      if (w === 3) return losses[i] === 0 ? "unbeaten" : "advance";
      return w === 0 ? "winless" : null;
    });
  }
  for (let i = 0; i < runs; i++) {
    simulateStage().forEach((slot, t) => {
      if (slot) counts[t][slot]++;
    });
  }
  const teams = field.map((team, i) => {
    const probabilities = Object.fromEntries(
      slots.map((slot) => [slot, counts[i][slot] / runs]),
    );
    return {
      ...team,
      seed: i + 1,
      opponent: field[(i + 8) % 16].name,
      opener:
        i < 8 ? openings[i] : 1 - openings[i - 8],
      ...probabilities,
      qualify: probabilities.advance + probabilities.unbeaten,
    };
  });
  const picks = allocate(teams);
  for (const { index, slot } of picks) teams[index].pick = slot;
  const checkRuns = 20000;
  const samples = collectOutcomes(checkRuns, simulateStage);

  const { openers: unused, matrix: unusedMatrix, ...metadata } = stage;
  return {
    ...metadata,
    matrixMode: matrix?.mode,
    usesMatrix: useMatrix,
    ...(useMatrix ? { asOf: matrix.asOf, model: matrix.model, matrixMatches: matrix.probabilities.length } : {}),
    runs,
    teams,
    checkRuns,
    passChance: chanceOfFive(samples, picks),
    samples,
  };
}
