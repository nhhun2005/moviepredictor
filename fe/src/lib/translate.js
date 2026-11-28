import english from '../data/en.json' with { type: 'json' }

export function translate(text, language = 'vi', values = {}) {
  const message = language === 'en' ? english[text] || text : text
  return String(message).replace(
    /\{(\w+)\}/g,
    (placeholder, key) => values[key] ?? placeholder
  )
}
