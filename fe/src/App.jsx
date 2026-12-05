import LanguageSwitcher from './components/LanguageSwitcher'
import ThemeToggle from './components/ThemeToggle'
import { useLanguage } from './lib/i18n'
import Icon from './components/Icon'
import Field from './components/Field'
import ResultPanel from './components/ResultPanel'
import TrainingPanel from './components/TrainingPanel'
import { money, percent } from './lib/format'
import { useEffect, useRef, useState } from 'react'
import catalog from './data/catalog.json'
import { request, toPayload, validateForm, validateResult } from './lib/api'
import './App.css'
import './theme.css'

const BASE = import.meta.env.VITE_API_BASE_URL || '/backend'
const HISTORY_KEY = 'moviepredictor.history.v1'
const CURRENT_YEAR = new Date().getFullYear()
const genreNames = {
  Action: 'Hành động',
  Adventure: 'Phiêu lưu',
  Animation: 'Hoạt hình',
  Comedy: 'Hài',
  Crime: 'Tội phạm',
  Documentary: 'Tài liệu',
  Drama: 'Chính kịch',
  Family: 'Gia đình',
  Fantasy: 'Kỳ ảo',
  Foreign: 'Nước ngoài',
  History: 'Lịch sử',
  Horror: 'Kinh dị',
  Music: 'Âm nhạc',
  Mystery: 'Bí ẩn',
  Romance: 'Lãng mạn',
  'Science Fiction': 'Khoa học viễn tưởng',
  'TV Movie': 'Phim truyền hình',
  Thriller: 'Giật gân',
  War: 'Chiến tranh',
  Western: 'Viễn Tây'
}
const blankForm = () => ({
  title: '',
  company: '',
  director: '',
  actor: '',
  budget_adj: '',
  runtime: '',
  release_month: '6',
  release_year: String(CURRENT_YEAR),
  genres: []
})
const sampleForm = {
  title: 'Dự án phim mẫu',
  company: 'Warner Bros.',
  director: 'Christopher Nolan',
  actor: 'Christian Bale',
  budget_adj: '150000000',
  runtime: '120',
  release_month: '6',
  release_year: '2027',
  genres: ['Action', 'Adventure']
}
const api = (path, options = {}) => request(path, { baseUrl: BASE, ...options })

function readHistory() {
  try {
    const items = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]')
    return Array.isArray(items)
      ? items
          .filter((item) => {
            try {
              validateResult(item.result)
              return (
                typeof item.id === 'string' &&
                typeof item.date === 'string' &&
                item.form &&
                typeof item.form.title === 'string' &&
                [
                  'company',
                  'director',
                  'actor',
                  'budget_adj',
                  'runtime',
                  'release_month',
                  'release_year'
                ].every((key) => typeof item.form[key] === 'string') &&
                Array.isArray(item.form.genres)
              )
            } catch {
              return false
            }
          })
          .slice(0, 20)
      : []
  } catch {
    return []
  }
}

function App() {
  const { language, locale, t } = useLanguage()
  const [page, setPage] = useState('predict')
  const [form, setForm] = useState(blankForm)
  const [metadata, setMetadata] = useState(null)
  const [connection, setConnection] = useState('checking')
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [prediction, setPrediction] = useState(null)
  const [history, setHistory] = useState(readHistory)
  const [notice, setNotice] = useState('')
  const [showAllGenres, setShowAllGenres] = useState(false)
  const formRef = useRef(null)
  const connectionRequest = useRef(null)
  const options = metadata || {
    ...catalog,
    release_months: catalog.release_month
  }
  const selectedNav = {
    predict: t('Dự đoán phim'),
    history: t('Lịch sử dự đoán'),
    training: t('Dữ liệu train')
  }[page]

  async function connect() {
    connectionRequest.current?.abort()
    const controller = new AbortController()
    connectionRequest.current = controller
    try {
      const signal = AbortSignal.any([
        controller.signal,
        AbortSignal.timeout(15000)
      ])
      const [health, ready, data] = await Promise.all([
        api('/health', { signal }),
        api('/ready', { signal }),
        api('/api/v1/metadata', { signal })
      ])
      if (controller.signal.aborted) return
      if (health.status !== 'ok' || ready.status !== 'ready')
        throw new Error('not ready')
      if (
        !['companies', 'directors', 'actors', 'genres', 'release_months'].every(
          (key) => Array.isArray(data[key]) && data[key].length
        )
      )
        throw new Error('invalid metadata')
      setMetadata(data)
      setConnection('ready')
    } catch (failure) {
      if (controller.signal.aborted) return
      setMetadata(null)
      setConnection(failure.status === 503 ? 'unavailable' : 'offline')
    }
  }
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- Synchronize metadata and readiness with the external API on mount.
    connect()
    return () => connectionRequest.current?.abort()
  }, [])
  useEffect(() => {
    if (!notice) return
    const timeout = setTimeout(() => setNotice(''), 4500)
    return () => clearTimeout(timeout)
  }, [notice])

  const change = (name, value) => {
    setForm((current) => ({ ...current, [name]: value }))
    setErrors((current) => ({ ...current, [name]: undefined }))
    setPrediction(null)
    setError('')
  }
  const inputProps = (name) => ({
    id: name,
    name,
    value: form[name],
    onChange: (e) => change(name, e.target.value),
    'aria-invalid': Boolean(errors[name]),
    'aria-describedby': errors[name] ? `${name}-error` : undefined
  })
  const toggleGenre = (genre) =>
    change(
      'genres',
      form.genres.includes(genre)
        ? form.genres.filter((g) => g !== genre)
        : [...form.genres, genre]
    )

  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const validation = validateForm(form, options.genres)
    setErrors(validation)
    setError('')
    if (Object.keys(validation).length) {
      requestAnimationFrame(() =>
        formRef.current?.querySelector('[aria-invalid="true"]')?.focus()
      )
      return
    }
    if (connection !== 'ready') {
      setError('Backend chưa sẵn sàng. Hãy kết nối lại trước khi dự đoán.')
      return
    }
    setBusy(true)
    setPrediction(null)
    const snapshot = { ...form, genres: [...form.genres] }
    try {
      const result = validateResult(
        await api('/api/v1/predictions', {
          method: 'POST',
          body: JSON.stringify(toPayload(snapshot))
        })
      )
      const entry = {
        id: crypto.randomUUID(),
        date: new Date().toISOString(),
        form: snapshot,
        result
      }
      setPrediction(entry)
      const next = [entry, ...history].slice(0, 20)
      setHistory(next)
      try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(next))
      } catch {
        setNotice(
          'Đã dự đoán thành công, nhưng trình duyệt không cho lưu lịch sử.'
        )
      }
    } catch (failure) {
      setError(failure.message)
      setErrors(failure.fields || {})
      if (failure.status === 503 || failure.status === 500)
        setConnection('unavailable')
    } finally {
      setBusy(false)
    }
  }
  function reset(sample = false) {
    setForm(
      sample
        ? {
            ...sampleForm,
            title: t('Dự án phim mẫu'),
            genres: [...sampleForm.genres]
          }
        : blankForm()
    )
    setPrediction(null)
    setErrors({})
    setError('')
  }
  function exportResult() {
    const content = {
      title: prediction.form.title,
      input: toPayload(prediction.form),
      ...prediction.result,
      budget_currency: 'USD',
      budget_reference_year: 2010,
      predicted_at: prediction.date
    }
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' })
    )
    const link = document.createElement('a')
    link.href = url
    link.download = 'movie-prediction.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        {t('Đến nội dung chính')}
      </a>
      <aside className="sidebar">
        <a
          className="brand"
          href="#predict"
          onClick={() => setPage('predict')}
          aria-label={t('MoviePredict trang chủ')}
        >
          <span className="brand-icon">
            <Icon name="film" size={24} />
          </span>
          <span>
            Movie<span className="brand-light">predict</span>
            <small>THE NEXT BIG PICTURE</small>
          </span>
        </a>
        <nav aria-label={t('Điều hướng chính')}>
          {[
            ['predict', 'spark', t('Dự đoán phim')],
            ['history', 'history', t('Lịch sử dự đoán')],
            ['training', 'database', t('Dữ liệu train')]
          ].map(([key, icon, label]) => (
            <button
              key={key}
              aria-label={label}
              className={`nav-item ${page === key ? 'active' : ''}`}
              aria-current={page === key ? 'page' : undefined}
              onClick={() => setPage(key)}
            >
              <Icon name={icon} />
              <span>{label}</span>
              {key === 'predict' && <span className="nav-dot" />}
              {key === 'history' && history.length > 0 && (
                <span className="history-count">{history.length}</span>
              )}
            </button>
          ))}
        </nav>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <strong>{selectedNav}</strong>
          </div>
          <div className="topbar-right">
            <ThemeToggle />
            <LanguageSwitcher />
          </div>
        </header>
        <main id="main" tabIndex="-1">
          <div className="page-heading">
            <div>
              <h1>
                {page === 'predict' ? (
                  <>
                    {t('Bộ phim tiếp theo.')}
                    <br className="mobile-break" />{' '}
                    <span>{t('Tiềm năng đến đâu?')}</span>
                  </>
                ) : (
                  selectedNav
                )}
              </h1>
              <p>
                {page === 'predict'
                  ? t(
                      'Khám phá doanh thu và khả năng bứt phá của bộ phim, trước khi ra rạp.'
                    )
                  : page === 'history'
                    ? t(
                        'Xem lại những kịch bản bạn đã phân tích trên trình duyệt này.'
                      )
                    : t('Thêm phim đã có doanh thu thực tế và tải tập train để huấn luyện lại mô hình.')}
              </p>
            </div>
          </div>
          {page === 'predict' && (
            <>
              {connection !== 'ready' && connection !== 'checking' && (
                <div className="connection-banner" role="status">
                  <Icon name="info" size={18} />
                  <div>
                    <strong>
                      {connection === 'unavailable'
                        ? t('Backend chưa sẵn sàng dự đoán')
                        : t('Chưa kết nối được backend')}
                    </strong>
                    <p>
                      {t(
                        'Bạn vẫn có thể chuẩn bị thông tin phim. Cần backend với đầy đủ model và dữ liệu để nhận kết quả thật.'
                      )}
                    </p>
                  </div>
                  <button
                    onClick={() => {
                      setConnection('checking')
                      connect()
                    }}
                  >
                    <Icon name="reset" size={14} />
                    {t('Kết nối lại')}
                  </button>
                </div>
              )}
              <div className="prediction-layout">
                <section className="form-card">
                  <div className="card-heading">
                    <div>
                      <span className="icon-tile">
                        <Icon name="film" />
                      </span>
                      <div>
                        <h2>{t('Thông tin bộ phim')}</h2>
                        <p>
                          {t('Một ý tưởng hay bắt đầu từ những dữ liệu đúng.')}
                        </p>
                      </div>
                    </div>
                  </div>
                  <form ref={formRef} onSubmit={submit} noValidate>
                    <fieldset disabled={busy}>
                      <div className="form-section-heading">
                        <h3>
                          <span>01</span>
                          {t('Thông tin cơ bản')}
                        </h3>
                        <span>{t('* Bắt buộc')}</span>
                      </div>
                      <Field
                        name="title"
                        label={
                          <>
                            {t('Tên phim')}{' '}
                            <span className="optional">{t('(tùy chọn)')}</span>
                          </>
                        }
                        errors={errors}
                      >
                        <input
                          {...inputProps('title')}
                          placeholder={t('Đặt tên cho dự án phim của bạn')}
                          maxLength={150}
                        />
                      </Field>
                      <div className="form-grid three">
                        <Field
                          name="budget_adj"
                          label={t('Ngân sách (USD năm 2010) *')}
                          errors={errors}
                          hint={t('Nhập USD đã quy đổi về giá năm 2010; ứng dụng không tự đổi tiền tệ hoặc điều chỉnh lạm phát.')}
                        >
                          <div className="input-addon">
                            <span>$</span>
                            <input
                              {...inputProps('budget_adj')}
                              aria-describedby={errors.budget_adj ? 'budget_adj-error' : 'budget_adj-hint'}
                              type="number"
                              min="0"
                              step="any"
                              placeholder="150000000"
                            />
                            <span>USD</span>
                          </div>
                        </Field>
                        <Field
                          name="runtime"
                          label={t('Thời lượng *')}
                          errors={errors}
                        >
                          <div className="input-addon">
                            <input
                              {...inputProps('runtime')}
                              type="number"
                              min="1"
                              step="1"
                              placeholder="120"
                            />
                            <span>{t('phút')}</span>
                          </div>
                        </Field>
                      </div>
                      <div className="form-grid">
                        <Field
                          name="release_month"
                          label={t('Tháng phát hành *')}
                          errors={errors}
                        >
                          <select {...inputProps('release_month')}>
                            {options.release_months.map((month) => (
                              <option key={month} value={month}>
                                {t('Tháng')} {String(month).padStart(2, '0')}
                              </option>
                            ))}
                          </select>
                        </Field>
                        <Field
                          name="release_year"
                          label={t('Năm phát hành *')}
                          errors={errors}
                        >
                          <input
                            {...inputProps('release_year')}
                            type="number"
                            min="1"
                            step="1"
                            placeholder="2027"
                          />
                        </Field>
                      </div>
                      <div className="form-section-heading separated">
                        <h3>
                          <span>02</span>
                          {t('Đội ngũ sản xuất')}
                        </h3>
                      </div>
                      <Field
                        name="company"
                        label={t('Hãng sản xuất *')}
                        errors={errors}
                      >
                        <input
                          {...inputProps('company')}
                          list="companies"
                          placeholder={t('Tìm hoặc nhập tên hãng sản xuất')}
                          autoComplete="off"
                        />
                        <datalist id="companies">
                          {options.companies.map((value) => (
                            <option key={value} value={value} />
                          ))}
                        </datalist>
                      </Field>
                      <div className="form-grid">
                        <Field
                          name="director"
                          label={t('Đạo diễn chính *')}
                          errors={errors}
                        >
                          <input
                            {...inputProps('director')}
                            list="directors"
                            placeholder={t('VD: Christopher Nolan')}
                            autoComplete="off"
                          />
                          <datalist id="directors">
                            {options.directors.map((value) => (
                              <option key={value} value={value} />
                            ))}
                          </datalist>
                        </Field>
                        <Field
                          name="actor"
                          label={t('Diễn viên chính *')}
                          errors={errors}
                        >
                          <input
                            {...inputProps('actor')}
                            list="actors"
                            placeholder={t('VD: Christian Bale')}
                            autoComplete="off"
                          />
                          <datalist id="actors">
                            {options.actors.map((value) => (
                              <option key={value} value={value} />
                            ))}
                          </datalist>
                        </Field>
                      </div>
                      <p className="inline-hint">
                        <Icon name="info" size={13} />
                        {t(
                          'Chọn một diễn viên đại diện. Tên ngoài danh sách vẫn được hỗ trợ.'
                        )}
                      </p>
                      <div className="form-section-heading separated">
                        <h3 id="genres-label">
                          <span>03</span>
                          {t('Thể loại phim *')}
                        </h3>
                        <span>
                          {form.genres.length} {t('đã chọn')}
                        </span>
                      </div>
                      <div
                        id="genres"
                        className="genre-options"
                        role="group"
                        aria-labelledby="genres-label"
                        tabIndex={-1}
                        aria-invalid={Boolean(errors.genres)}
                        aria-describedby={
                          errors.genres ? 'genres-error' : undefined
                        }
                      >
                        {options.genres
                          .filter(
                            (genre, index) =>
                              showAllGenres ||
                              index < 10 ||
                              form.genres.includes(genre)
                          )
                          .map((genre) => (
                            <button
                              type="button"
                              key={genre}
                              className={`genre-chip ${form.genres.includes(genre) ? 'selected' : ''}`}
                              onClick={() => toggleGenre(genre)}
                              aria-pressed={form.genres.includes(genre)}
                            >
                              {form.genres.includes(genre) && (
                                <Icon name="check" size={13} />
                              )}{' '}
                              {language === 'en'
                                ? genre
                                : genreNames[genre] || genre}
                            </button>
                          ))}
                      </div>
                      {errors.genres && (
                        <p className="field-error" id="genres-error">
                          {t(errors.genres)}
                        </p>
                      )}
                      <button
                        type="button"
                        className="text-button genre-toggle"
                        aria-expanded={showAllGenres}
                        onClick={() => setShowAllGenres(!showAllGenres)}
                      >
                        {showAllGenres
                          ? t('Thu gọn thể loại')
                          : t('Xem tất cả {count} thể loại', {
                              count: options.genres.length
                            })}{' '}
                        <Icon name="chevron" size={12} />
                      </button>
                      {error && (
                        <div className="error-banner" role="alert">
                          <Icon name="info" size={18} />
                          <span>{t(error)}</span>
                        </div>
                      )}
                      <div className="form-actions">
                        <button
                          type="button"
                          className="reset-button"
                          onClick={() => reset()}
                        >
                          <Icon name="reset" size={15} />
                          {t('Đặt lại')}
                        </button>
                        <button
                          className="predict-button"
                          type="submit"
                          disabled={connection !== 'ready' || busy}
                        >
                          <Icon name="spark" size={17} />
                          {busy ? t('Đang phân tích…') : t('Dự đoán ngay')}
                          <Icon name="arrow" size={17} />
                        </button>
                      </div>
                    </fieldset>
                    <div className="sample-row">
                      <span>{t('Chưa biết bắt đầu từ đâu?')}</span>
                      <button
                        type="button"
                        onClick={() => reset(true)}
                        disabled={busy}
                      >
                        {t('Thử thông tin mẫu')}
                        <Icon name="arrow" size={13} />
                      </button>
                    </div>
                  </form>
                </section>
                <ResultPanel
                  prediction={prediction}
                  busy={busy}
                  onExport={exportResult}
                />
              </div>
            </>
          )}
          {page === 'history' && (
            <section className="history-section">
              <div className="history-heading">
                <h2>
                  {t('{count} kết quả đã lưu', { count: history.length })}
                </h2>
                <span>
                  {t('Tối đa 20 dự đoán gần nhất · Lưu trên máy này')}
                </span>
              </div>
              {history.length ? (
                <div className="history-table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>{t('Bộ phim / Thời gian')}</th>
                        <th>{t('Doanh thu dự đoán')}</th>
                        <th>{t('Xác suất HOT')}</th>
                        <th>{t('Phân loại')}</th>
                        <th>
                          <span className="sr-only">{t('Thao tác')}</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {history.map((entry) => (
                        <tr key={entry.id}>
                          <td>
                            <strong>
                              {entry.form.title || t('Phim chưa đặt tên')}
                            </strong>
                            <small>
                              {new Date(entry.date).toLocaleString(locale)}
                            </small>
                          </td>
                          <td>
                            {money(entry.result.predicted_revenue)}
                            <small>{t('USD năm 2010')}</small>
                          </td>
                          <td>
                            {percent(entry.result.hot_probability, locale)}
                          </td>
                          <td>
                            <span
                              className={`tag ${entry.result.is_hot ? 'mint' : ''}`}
                            >
                              {entry.result.is_hot ? 'HOT' : t('Chưa HOT')}
                            </span>
                          </td>
                          <td>
                            <button
                              className="text-button"
                              onClick={() => {
                                setForm(entry.form)
                                setPrediction(entry)
                                setErrors({})
                                setError('')
                                setPage('predict')
                              }}
                            >
                              {t('Xem lại')}
                              <Icon name="arrow" size={14} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="empty-history">
                  <span className="icon-tile">
                    <Icon name="history" size={28} />
                  </span>
                  <h3>{t('Câu chuyện của bạn bắt đầu từ đây.')}</h3>
                  <p>
                    {t('Những dự đoán thành công sẽ được lưu để bạn xem lại.')}
                  </p>
                  <button
                    className="predict-button"
                    onClick={() => setPage('predict')}
                  >
                    {t('Dự đoán đầu tiên')}
                    <Icon name="arrow" size={16} />
                  </button>
                </div>
              )}
            </section>
          )}
          <div hidden={page !== 'training'}>
            <TrainingPanel api={api} genres={options.genres} genreNames={genreNames} />
          </div>
          <footer className="page-footer">
            <span>© {CURRENT_YEAR} MoviePredict</span>
          </footer>
        </main>
      </div>
      {notice && (
        <div className="toast" role="status">
          {t(notice)}
          <button
            aria-label={t('Đóng thông báo')}
            onClick={() => setNotice('')}
          >
            <Icon name="close" size={15} />
          </button>
        </div>
      )}
    </div>
  )
}

export default App
