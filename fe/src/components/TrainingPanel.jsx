import { useRef, useState } from 'react'
import Field from './Field'
import Icon from './Icon'
import TrainingImport from './TrainingImport'
import { toPayload, validateForm } from '../lib/api'
import { useLanguage } from '../lib/i18n'

const MOVIES_PATH = '/api/v1/training/movies'
const emptyForm = () => ({
  title: '', company: '', director: '', actor: '',
  release_month: '', release_year: '', runtime: '',
  budget_adj: '', revenue_adj: '', genres: []
})
const fields = [
  ['title', 'Tên phim', { maxLength: 500 }],
  ['company', 'Hãng sản xuất'],
  ['director', 'Đạo diễn'],
  ['actor', 'Diễn viên chính'],
  ['release_year', 'Năm phát hành', { type: 'number', min: 1, max: 9999 }],
  ['release_month', 'Tháng phát hành', { type: 'number', min: 1, max: 12 }],
  ['runtime', 'Thời lượng (phút)', { type: 'number', min: 1, max: 2147483647 }],
  ['budget_adj', 'Ngân sách (USD năm 2010)', { type: 'number', step: 'any' }],
  ['revenue_adj', 'Doanh thu thực tế (USD năm 2010)', { type: 'number', step: 'any' }]
]
const databaseError = 'Không truy cập được tập train. Hãy kiểm tra PostgreSQL và cấu hình backend.'
const errorMessage = (error) => error.status === 503 ? databaseError : error.message

export default function TrainingPanel({ api, genres, genreNames }) {
  const { language, t } = useLanguage()
  const [form, setForm] = useState(emptyForm)
  const [errors, setErrors] = useState({})
  const [saveError, setSaveError] = useState('')
  const [downloadError, setDownloadError] = useState('')
  const [savedTitle, setSavedTitle] = useState('')
  const [saving, setSaving] = useState(false)
  const [downloading, setDownloading] = useState(false)
  const formRef = useRef(null)
  const requestId = useRef(null)

  function change(name, value) {
    setForm((current) => ({ ...current, [name]: value }))
    setErrors((current) => ({ ...current, [name]: undefined }))
    setSaveError('')
    setSavedTitle('')
    requestId.current = null
  }

  function focusError() {
    requestAnimationFrame(() =>
      formRef.current?.querySelector('[aria-invalid="true"]')?.focus()
    )
  }

  async function save(event) {
    event.preventDefault()
    if (saving) return
    const validation = validateForm(form, genres)
    const title = form.title.trim()
    const revenue = Number(form.revenue_adj)
    if (!title) validation.title = 'Vui lòng nhập thông tin này.'
    for (const [name, max] of [['release_year', 9999], ['runtime', 2147483647]]) {
      if (Number(form[name]) > max) validation[name] = 'Giá trị vượt quá giới hạn cho phép.'
    }
    if (!Number.isFinite(revenue) || revenue <= 0)
      validation.revenue_adj = 'Doanh thu phải là số lớn hơn 0.'
    setErrors(validation)
    setSaveError('')
    setSavedTitle('')
    if (Object.keys(validation).length) {
      focusError()
      return
    }

    setSaving(true)
    try {
      requestId.current ??= crypto.randomUUID()
      await api(MOVIES_PATH, {
        method: 'POST',
        body: JSON.stringify({
          ...toPayload(form), title, revenue_adj: revenue, request_id: requestId.current
        })
      })
      requestId.current = null
      setForm(emptyForm())
      setSavedTitle(title)
    } catch (error) {
      setSaveError(errorMessage(error))
      setErrors(error.fields || {})
      if (Object.keys(error.fields || {}).length) focusError()
    } finally {
      setSaving(false)
    }
  }

  async function download() {
    setDownloading(true)
    setDownloadError('')
    try {
      const file = await api(`${MOVIES_PATH}.csv`, { responseType: 'csv' })
      const url = URL.createObjectURL(file)
      const link = document.createElement('a')
      link.href = url
      link.download = 'movies_train.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (error) {
      setDownloadError(errorMessage(error))
    } finally {
      setDownloading(false)
    }
  }

  return (
    <section className="form-card training-panel" aria-labelledby="training-heading">
      <div className="card-heading training-heading">
        <h2 id="training-heading">{t('Thêm phim vào tập train')}</h2>
        <div className="training-header-actions">
          <TrainingImport api={api} disabled={saving} errorMessage={errorMessage} />
          <button className="training-download" type="button" onClick={download}
            disabled={downloading || saving}>
            <Icon name="download" size={16} />
            {t(downloading ? 'Đang xuất CSV…' : 'Xuất toàn bộ CSV train')}
          </button>
        </div>
      </div>
      {downloadError && <p className="training-feedback field-error" role="alert">{t(downloadError)}</p>}
      <form ref={formRef} onSubmit={save} noValidate>
        <fieldset disabled={saving} className="training-fields">
          <div className="form-grid">
            {fields.map(([name, label, inputAttributes]) => {
              const id = `train-${name}`
              return (
                <Field key={name} name={id} label={t(label)} errors={{ [id]: errors[name] }}>
                  <input
                    id={id}
                    name={name}
                    value={form[name]}
                    onChange={(event) => change(name, event.target.value)}
                    aria-invalid={Boolean(errors[name])}
                    aria-describedby={errors[name] ? `${id}-error` : undefined}
                    required
                    {...inputAttributes}
                  />
                </Field>
              )
            })}
          </div>
          <div className="form-section-heading separated">
            <h3 id="train-genres-label">{t('Thể loại')}</h3>
          </div>
          <div className="genre-options" role="group" aria-labelledby="train-genres-label"
            aria-invalid={Boolean(errors.genres)} tabIndex={-1}
            aria-describedby={errors.genres ? 'train-genres-error' : undefined}>
            {genres.map((genre) => {
              const selected = form.genres.includes(genre)
              return (
                <button
                  key={genre}
                  className={`genre-chip ${selected ? 'selected' : ''}`}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => change('genres', selected
                    ? form.genres.filter((item) => item !== genre)
                    : [...form.genres, genre])}
                >
                  {selected && <Icon name="check" size={13} />}
                  {language === 'en' ? genre : genreNames[genre] || genre}
                </button>
              )
            })}
          </div>
          {errors.genres && <p id="train-genres-error" className="field-error">{t(errors.genres)}</p>}
          {saveError && <div className="error-banner" role="alert">{t(saveError)}</div>}
          <p className="training-feedback" role="status">
            {savedTitle && t('Đã thêm “{title}” vào tập train.', { title: savedTitle })}
          </p>
          <div className="form-actions training-actions">
            <button className="predict-button" type="submit">
              <Icon name="check" size={16} />
              {t(saving ? 'Đang lưu…' : 'Lưu vào tập train')}
            </button>
          </div>
        </fieldset>
      </form>
    </section>
  )
}
