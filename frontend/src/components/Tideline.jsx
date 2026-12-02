/**
 * Tideline — the product's signature visual motif.
 *
 * Both "risk score" and "mood" are fundamentally the same kind of thing:
 * a single value drifting over time around a calm baseline. Instead of a
 * generic progress bar, we draw a soft wave (the baseline every patient
 * "rests" on) with a marker riding on it at the current value — closer to
 * the crest signals more movement away from baseline, in either a
 * reassuring (sage) or concerning (clay) direction depending on tone.
 */

const WIDTH = 300;
const HEIGHT = 34;
const MID = HEIGHT / 2;
const AMPLITUDE = 10;

function waveY(x) {
  return MID + AMPLITUDE * Math.sin((x / WIDTH) * Math.PI * 2.4);
}

function wavePath() {
  let d = `M0,${waveY(0).toFixed(1)}`;
  for (let x = 0; x <= WIDTH; x += 15) {
    d += ` L${x},${waveY(x).toFixed(1)}`;
  }
  return d;
}

function colorFor(tone, normalized) {
  // normalized: 0 (calm/good) -> 1 (concerning), regardless of tone
  if (normalized > 0.66) return "var(--clay)";
  if (normalized > 0.33) return "#b99a5c";
  return "var(--sage)";
}

export default function Tideline({ value, min = 0, max = 1, tone = "risk", label }) {
  const clamped = Math.max(min, Math.min(max, value));
  const ratio = (clamped - min) / (max - min || 1);
  // For "mood" tone, higher value = better, so invert for color/concern logic
  const concern = tone === "mood" ? 1 - ratio : ratio;
  const x = ratio * WIDTH;
  const y = waveY(x);
  const color = colorFor(tone, concern);

  return (
    <div className="tideline">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="none">
        <path d={wavePath()} fill="none" stroke="var(--line)" strokeWidth="2" />
        <circle cx={x} cy={y} r="5.5" fill={color} stroke="var(--paper-raised)" strokeWidth="2" />
      </svg>
      {label && (
        <div className="tideline-marker-label" style={{ color }}>
          {label}
        </div>
      )}
    </div>
  );
}
