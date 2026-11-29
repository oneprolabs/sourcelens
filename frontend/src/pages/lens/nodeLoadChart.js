export function buildNodeLoadChart(samples) {
  const valid = (sample) =>
    Number.isInteger(sample?.active_run_count) && sample.active_run_count >= 0
  const maximum = Math.max(
    0,
    ...samples.filter(valid).map((sample) => sample.active_run_count)
  )
  const ceiling = Math.max(10, Math.ceil(maximum / 4) * 4)
  const width = Math.max(1, samples.length - 1)
  const bucketWidth = 590 / width
  const segments = []
  let segment = []
  samples.forEach((sample, index) => {
    if (valid(sample)) {
      segment.push({
        index,
        x: 40 + (index / width) * 590,
        y: 116 - (sample.active_run_count / ceiling) * 106,
        sample
      })
    } else if (segment.length) {
      segments.push(segment)
      segment = []
    }
  })
  if (segment.length) segments.push(segment)
  return {
    bucketWidth,
    ceiling,
    segments,
    ticks: [0, 10, 20, 30, 40, 50]
      .filter((index) => index < samples.length)
      .map((index) => ({
        x: 40 + (index / width) * 590,
        sample: samples[index]
      }))
  }
}
