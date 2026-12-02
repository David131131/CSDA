const bytesPerStage = 4;
const teamsPerByte = 4;
const outcomeCode = { unbeaten: 1, advance: 2, winless: 3 };

// Each simulated stage stores one two-bit result per team in seed order.
// Zero represents an elimination other than 0–3.
function saveOutcome(samples, run, outcome) {
  for (const [index, slot] of outcome.entries()) {
    const byte = run * bytesPerStage + Math.floor(index / teamsPerByte);
    const shift = (index % teamsPerByte) * 2;
    samples[byte] |= (outcomeCode[slot] ?? 0) << shift;
  }
}

export function chanceOfFive(samples, picks) {
  if (picks.length < 5) return 0;
  const checks = picks.map(({ index, slot }) => ({
    offset: Math.floor(index / teamsPerByte),
    shift: (index % teamsPerByte) * 2,
    code: outcomeCode[slot],
  }));

  let passes = 0;
  for (let run = 0; run < samples.length; run += bytesPerStage) {
    let hits = 0;
    for (const { offset, shift, code } of checks) {
      if (((samples[run + offset] >>> shift) & 3) === code && ++hits === 5) {
        passes++;
        break;
      }
    }
  }
  return passes / (samples.length / bytesPerStage);
}

export function collectOutcomes(runs, simulateStage) {
  const samples = new Uint8Array(runs * bytesPerStage);
  for (let run = 0; run < runs; run++) {
    saveOutcome(samples, run, simulateStage());
  }
  return samples;
}
