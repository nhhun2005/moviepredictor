import { useLanguage } from '../lib/i18n'

export default function Field({ label, name, errors, hint, children }) {
  const { t } = useLanguage()
  return (
    <div className={`field ${errors[name] ? 'invalid' : ''}`}>
      <label htmlFor={name}>{label}</label>
      {children}
      {errors[name] ? (
        <span id={`${name}-error`} className="field-error">
          {t(errors[name])}
        </span>
      ) : (
        hint && <span id={`${name}-hint`} className="field-hint">{hint}</span>
      )}
    </div>
  )
}
