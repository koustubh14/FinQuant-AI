import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useThemeColors } from '../theme/ThemeProvider'
import type { MarketHistoryPoint } from '../types'

interface PriceChartProps {
  points: MarketHistoryPoint[]
  currency?: string
  showVolume?: boolean
}

export function PriceChart({ points, currency = 'INR', showVolume = true }: PriceChartProps) {
  const colors = useThemeColors()
  if (!points.length) {
    return <p className="muted small">No historical observations available for this range.</p>
  }
  const first = points[0].close
  const last = points[points.length - 1].close
  const isPositive = last >= first
  const stroke = isPositive ? colors.positive : colors.negative
  const hasVolume = showVolume && points.some((p) => p.volume != null && p.volume > 0)
  const prefix = currency === 'INR' ? '₹' : currency === 'USD' ? '$' : ''

  return (
    <div style={{ width: '100%' }} aria-label={`Historical price chart from ${points[0].date} to ${points[points.length - 1].date}`}>
      <div style={{ width: '100%', height: 280 }}>
        <ResponsiveContainer>
          <AreaChart data={points} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke={colors.grid} vertical={false} />
            <XAxis
              dataKey="date"
              tick={{ fill: colors.muted, fontSize: 11 }}
              tickLine={false}
              axisLine={{ stroke: colors.border }}
              minTickGap={36}
            />
            <YAxis
              domain={['auto', 'auto']}
              tick={{ fill: colors.muted, fontSize: 11 }}
              tickLine={false}
              axisLine={false}
              width={66}
              tickFormatter={(v) => `${prefix}${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`}
            />
            <Tooltip
              contentStyle={{
                background: colors.surface,
                border: `1px solid ${colors.border}`,
                borderRadius: 8,
                color: colors.text,
                fontSize: 12,
              }}
              labelStyle={{ color: colors.muted, marginBottom: 4 }}
              formatter={(value: unknown) => [
                `${prefix}${Number(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
                'Close',
              ]}
            />
            <Area
              type="monotone"
              dataKey="close"
              stroke={stroke}
              strokeWidth={2}
              fill={stroke}
              fillOpacity={0.09}
              isAnimationActive={false}
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
      {hasVolume ? (
        <div style={{ width: '100%', height: 84, marginTop: 8 }}>
          <ResponsiveContainer>
            <BarChart data={points} margin={{ top: 4, right: 12, left: 0, bottom: 0 }}>
              <XAxis dataKey="date" hide />
              <YAxis hide />
              <Tooltip
                contentStyle={{
                  background: colors.surface,
                  border: `1px solid ${colors.border}`,
                  borderRadius: 8,
                  color: colors.text,
                  fontSize: 12,
                }}
                formatter={(value: unknown) => [Number(value).toLocaleString('en-IN'), 'Volume']}
              />
              <Bar dataKey="volume" fill={colors.accent2} opacity={0.45} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : null}
    </div>
  )
}
