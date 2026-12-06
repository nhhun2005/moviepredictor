import { useRef, useState } from 'react'
import Icon from './Icon'
import { useLanguage } from '../lib/i18n'

const csvErrors = {
  encoding: 'Hãy lưu tệp CSV với mã hóa UTF-8.',
  header: 'Các cột CSV chưa đúng. Hãy dùng hàng tiêu đề trong tệp mẫu.',
  row: 'Dòng {line} không đúng định dạng CSV.',
  field: 'Dòng {line}: cột {field} có giá trị không hợp lệ.',
  empty: 'Tệp CSV cần có ít nhất một dòng phim.',
  too_many_rows: 'Mỗi tệp chỉ được chứa tối đa 1.000 phim.',
  too_large: 'Tệp CSV vượt quá 2 MB.',
  conflict: 'Tệp đã thay đổi. Hãy chọn lại tệp CSV.'
}

export default function TrainingImport({ api, disabled, errorMessage }) {
  const { t } = useLanguage()
  const dialog = useRef(null)
  const requestId = useRef(null)
  const [file, setFile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [imported, setImported] = useState(null)

  function reset() {
    setFile(null)
    setError('')
    setImported(null)
    requestId.current = null
  }

  async function submit(event) {
    event.preventDefault()
    if (busy || !file) return
    const form = event.currentTarget
    setError('')
    if (file.size > 2 * 1024 * 1024) {
      setError(t(csvErrors.too_large))
      return
    }
    setBusy(true)
    try {
      requestId.current ??= crypto.randomUUID()
      const result = await api(`/api/v1/training/movies/import?request_id=${requestId.current}`, {
        method: 'POST',
        headers: { 'Content-Type': 'text/csv' },
        body: file,
        signal: AbortSignal.timeout(60000)
      })
      setImported(result.imported)
      setFile(null)
      form.reset()
      requestId.current = null
    } catch (failure) {
      const message = Object.hasOwn(csvErrors, failure.detail?.code)
        ? csvErrors[failure.detail.code]
        : errorMessage(failure)
      setError(t(message, failure.detail || {}))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <button className="training-download" type="button" disabled={disabled}
        onClick={() => dialog.current.showModal()}>
        <Icon name="upload" size={16} />
        {t('Nhập CSV train')}
      </button>
      <dialog ref={dialog} className="training-import" aria-labelledby="training-import-heading"
        onClose={(event) => {
          event.currentTarget.querySelector('form').reset()
          reset()
        }}
        onCancel={(event) => { if (busy) event.preventDefault() }}>
        <form onSubmit={submit}>
          <h2 id="training-import-heading">{t('Nhập CSV train')}</h2>
          <p id="training-import-hint">
            {t('Dùng mẫu CSV UTF-8, xóa các dòng ví dụ và nhập tối đa 1.000 phim (2 MB). Phân cách các thể loại bằng dấu |.')}
          </p>
          <a className="training-download" href={`${import.meta.env.BASE_URL}movies_train_template.csv`} download>
            <Icon name="download" size={16} />
            {t('Tải mẫu CSV')}
          </a>
          <div className="field">
            <label htmlFor="training-import-file">{t('Chọn tệp CSV')}</label>
            <input id="training-import-file" type="file" accept=".csv,text/csv" disabled={busy}
              aria-describedby="training-import-hint"
              onChange={(event) => {
                reset()
                setFile(event.target.files[0] || null)
              }} />
          </div>
          {error && <p className="field-error" role="alert">{error}</p>}
          <p role="status">{imported !== null && t('Đã nhập {count} phim vào tập train.', { count: imported })}</p>
          <div className="training-import-actions">
            <button className="training-download" type="button" disabled={busy}
              onClick={() => dialog.current.close()}>{t('Đóng')}</button>
            <button className="predict-button" type="submit" disabled={busy || !file}>
              {t(busy ? 'Đang nhập CSV…' : 'Nhập dữ liệu')}
            </button>
          </div>
        </form>
      </dialog>
    </>
  )
}
