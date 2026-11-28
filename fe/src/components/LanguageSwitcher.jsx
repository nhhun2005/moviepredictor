import { useEffect, useId, useRef, useState } from 'react'
import { useLanguage } from '../lib/i18n'
import Icon from './Icon'
import './LanguageSwitcher.css'

const languages = [
  { value: 'vi', label: 'Tiếng Việt', code: 'VI' },
  { value: 'en', label: 'English', code: 'EN' }
]

export default function LanguageSwitcher() {
  const { language, setLanguage } = useLanguage()
  const [open, setOpen] = useState(false)
  const containerRef = useRef(null)
  const triggerRef = useRef(null)
  const optionRefs = useRef([])
  const menuId = useId()
  const current = languages.find((item) => item.value === language)
  const label = language === 'en' ? 'Language' : 'Ngôn ngữ'

  useEffect(() => {
    if (!open) return
    optionRefs.current[
      languages.findIndex((item) => item.value === language)
    ]?.focus()
    const dismissOutside = (event) => {
      if (!containerRef.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('focusin', dismissOutside)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('focusin', dismissOutside)
    }
  }, [open, language])

  function onKeyDown(event) {
    if (event.key === 'Escape' && open) {
      event.preventDefault()
      setOpen(false)
      triggerRef.current?.focus()
    } else if (event.key === 'Tab') {
      setOpen(false)
    } else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      event.preventDefault()
      if (!open) {
        setOpen(true)
        return
      }
      const index = optionRefs.current.indexOf(document.activeElement)
      const next =
        event.key === 'Home'
          ? 0
          : event.key === 'End'
            ? languages.length - 1
            : (index +
                (event.key === 'ArrowDown' ? 1 : -1) +
                languages.length) %
              languages.length
      optionRefs.current[next]?.focus()
    }
  }

  return (
    <div className="language-switcher" ref={containerRef} onKeyDown={onKeyDown}>
      <button
        type="button"
        className="language-trigger"
        ref={triggerRef}
        aria-label={`${label}: ${current.label}`}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => setOpen((value) => !value)}
      >
        <Icon name="globe" size={16} />
        <span>{current.label}</span>
        <span className="language-chevron">
          <Icon name="chevron" size={13} />
        </span>
      </button>
      {open && (
        <div
          className="language-menu"
          id={menuId}
          role="menu"
          aria-label={label}
        >
          {languages.map((item, index) => (
            <button
              key={item.value}
              type="button"
              ref={(element) => {
                optionRefs.current[index] = element
              }}
              className="language-option"
              role="menuitemradio"
              aria-label={item.label}
              aria-checked={language === item.value}
              tabIndex={-1}
              onClick={() => {
                setLanguage(item.value)
                setOpen(false)
                triggerRef.current?.focus()
              }}
            >
              <span className="language-code" aria-hidden="true">
                {item.code}
              </span>
              <span>{item.label}</span>
              {language === item.value && <Icon name="check" size={15} />}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
