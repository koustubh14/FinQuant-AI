import { Monitor, Moon, Sun } from 'lucide-react'
import { useTheme } from '../theme/ThemeProvider'
import type { ThemePreference } from '../theme/ThemeProvider'

const OPTIONS: Array<{ key: ThemePreference; label: string; Icon: typeof Sun }> = [
  { key: 'light', label: 'Light theme', Icon: Sun },
  { key: 'dark', label: 'Dark theme', Icon: Moon },
  { key: 'system', label: 'System theme', Icon: Monitor },
]

export function ThemeToggle() {
  const { theme, setTheme } = useTheme()
  return (
    <div className="theme-toggle" role="radiogroup" aria-label="Theme preference">
      {OPTIONS.map(({ key, label, Icon }) => {
        const active = theme === key
        return (
          <button
            key={key}
            type="button"
            role="radio"
            aria-checked={active}
            aria-label={label}
            title={label}
            className={`theme-toggle-btn${active ? ' active' : ''}`}
            onClick={() => setTheme(key)}
          >
            <Icon size={14} strokeWidth={2} aria-hidden="true" />
          </button>
        )
      })}
    </div>
  )
}
