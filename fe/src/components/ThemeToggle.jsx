import { useEffect, useState } from 'react'
import { useLanguage } from '../lib/i18n'
import Icon from './Icon'

const THEME_KEY = 'moviepredictor.theme'

export default function ThemeToggle() {
  const { language } = useLanguage()
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem(THEME_KEY) === 'light' ? 'light' : 'dark'
    } catch {
      return 'dark'
    }
  })
  const isLight = theme === 'light'
  const label =
    language === 'en'
      ? `Switch to ${isLight ? 'dark' : 'light'} mode`
      : `Chuyển sang giao diện ${isLight ? 'tối' : 'sáng'}`

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', isLight ? '#fffdf8' : '#161512')
  }, [theme, isLight])

  function toggle() {
    const next = isLight ? 'dark' : 'light'
    setTheme(next)
    try {
      localStorage.setItem(THEME_KEY, next)
    } catch {
      /* The toggle still works when storage is disabled. */
    }
  }

  return (
    <button
      type="button"
      className="theme-toggle"
      onClick={toggle}
      aria-label={label}
      title={label}
      aria-pressed={isLight}
    >
      <Icon name={isLight ? 'moon' : 'sun'} size={16} />
      <span>{isLight ? 'Dark' : 'Light'}</span>
    </button>
  )
}
