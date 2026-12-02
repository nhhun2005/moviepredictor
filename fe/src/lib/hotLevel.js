/**
 * UI presentation bands for HOT probability.
 * These are display-only conventions and are not calibrated or data-optimized thresholds.
 */
export const HOT_LEVELS = Object.freeze([
  Object.freeze({
    key: 'low',
    label: 'Thấp',
    rangeLabel: '<30%',
    min: 0,
    max: 0.3,
    minInclusive: true,
    maxInclusive: false
  }),
  Object.freeze({
    key: 'medium',
    label: 'Trung bình',
    rangeLabel: '30–<70%',
    min: 0.3,
    max: 0.7,
    minInclusive: true,
    maxInclusive: false
  }),
  Object.freeze({
    key: 'high',
    label: 'Cao',
    rangeLabel: '≥70%',
    min: 0.7,
    max: 1,
    minInclusive: true,
    maxInclusive: true
  })
])

function matchesLevel(probability, level) {
  const aboveMin = level.minInclusive
    ? probability >= level.min
    : probability > level.min
  const belowMax = level.maxInclusive
    ? probability <= level.max
    : probability < level.max
  return aboveMin && belowMax
}

/**
 * Returns the presentation band metadata for a probability in [0, 1],
 * or null if the input is missing, non-numeric, non-finite, or out of range.
 */
export function getHotLevel(probability) {
  if (typeof probability !== 'number' || !Number.isFinite(probability)) {
    return null
  }
  if (probability < 0 || probability > 1) {
    return null
  }
  return HOT_LEVELS.find((level) => matchesLevel(probability, level)) ?? null
}
