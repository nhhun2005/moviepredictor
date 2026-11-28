import { useEffect, useState } from 'react'
import { LanguageContext } from '../lib/i18n'
import { translate } from '../lib/translate'

const LANGUAGE_KEY = 'moviepredictor.language'

export default function LanguageProvider({ children }) {
  const [language, updateLanguage] = useState(() => {
    try {
      return localStorage.getItem(LANGUAGE_KEY) === 'en' ? 'en' : 'vi'
    } catch {
      return 'vi'
    }
  })
  const setLanguage = (value) => {
    if (value !== 'vi' && value !== 'en') return
    updateLanguage(value)
    try {
      localStorage.setItem(LANGUAGE_KEY, value)
    } catch {
      /* Storage can be disabled. */
    }
  }
  useEffect(() => {
    document.documentElement.lang = language
    document.title =
      language === 'en'
        ? 'MoviePredict — Explore your movie’s potential'
        : 'MoviePredict — Khám phá tiềm năng bộ phim'
  }, [language])
  const t = (text, values) => translate(text, language, values)
  return (
    <LanguageContext.Provider
      value={{
        language,
        setLanguage,
        locale: language === 'en' ? 'en-US' : 'vi-VN',
        t
      }}
    >
      {children}
    </LanguageContext.Provider>
  )
}
