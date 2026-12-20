interface SparklineProps {
  data: number[]
  width?: number
  height?: number
  positive?: boolean
  label?: string
}

export function Sparkline({
  data,
  width = 96,
  height = 28,
  positive,
  label = 'Price trend sparkline',
}: SparklineProps) {
  if (!data || data.length < 2) {
    return (
      <span className="muted tiny" aria-label="Sparkline unavailable">
        —
      </span>
    )
  }
  const min = Math.min(...data)
  const max = Math.max(...data)
  const span = max - min || 1
  const pad = 2
  const pts = data
    .map((v, i) => {
      const x = pad + (i / (data.length - 1)) * (width - pad * 2)
      const y = height - pad - ((v - min) / span) * (height - pad * 2)
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')

  const isPos = positive ?? data[data.length - 1] >= data[0]
  const stroke = isPos ? 'var(--positive)' : 'var(--negative)'

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      className="sparkline"
      role="img"
      aria-label={label}
    >
      <polyline fill="none" stroke={stroke} strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" points={pts} />
    </svg>
  )
}
