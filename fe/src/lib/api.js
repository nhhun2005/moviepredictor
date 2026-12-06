export class ApiError extends Error {
  constructor(message, status = 0, fields = {}, detail = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.fields = fields
    this.detail = detail
  }
}

export async function request(
  path,
  { baseUrl = '/backend', fetcher = fetch, responseType = 'json', ...options } = {}
) {
  let response
  try {
    response = await fetcher(`${baseUrl.replace(/\/$/, '')}${path}`, {
      ...options,
      headers: { 'Content-Type': 'application/json', ...options.headers },
      signal: options.signal ?? AbortSignal.timeout(20000)
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError(
      error.name === 'TimeoutError'
        ? 'Backend phản hồi quá lâu. Vui lòng thử lại.'
        : 'Không kết nối được backend. Hãy kiểm tra máy chủ API và thử lại.'
    )
  }
  if (response.ok && responseType === 'csv') {
    if (!response.headers.get('content-type')?.startsWith('text/csv'))
      throw new ApiError('API trả về dữ liệu không hợp lệ.')
    return response.blob()
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const fields = {}
    if (Array.isArray(body?.detail)) {
      for (const item of body.detail) {
        const field = item.loc?.[1]
        if (field) fields[field] = item.msg
      }
    }
    throw new ApiError(
      response.status === 422
        ? 'Thông tin phim chưa hợp lệ. Kiểm tra các trường được đánh dấu.'
        : response.status === 503
          ? 'Mô hình chưa sẵn sàng. Hãy kiểm tra các file model và khởi động lại backend.'
          : 'Backend chưa xử lý được yêu cầu. Vui lòng thử lại.',
      response.status,
      fields,
      body?.detail
    )
  }
  if (!body || typeof body !== 'object')
    throw new ApiError('API trả về dữ liệu không hợp lệ.')
  return body
}

export function validateResult(result) {
  if (
    typeof result.predicted_revenue !== 'number' ||
    !Number.isFinite(result.predicted_revenue) ||
    result.predicted_revenue < 0 ||
    typeof result.hot_probability !== 'number' ||
    !Number.isFinite(result.hot_probability) ||
    result.hot_probability < 0 ||
    result.hot_probability > 1 ||
    typeof result.is_hot !== 'boolean'
  ) {
    throw new ApiError(
      'Kết quả API không đúng định dạng. Vui lòng kiểm tra backend.'
    )
  }
  return result
}

export function toPayload(form) {
  return {
    company: form.company.trim(),
    director: form.director.trim(),
    actor: form.actor.trim(),
    budget_adj: Number(form.budget_adj),
    runtime: Number(form.runtime),
    release_month: Number(form.release_month),
    release_year: Number(form.release_year),
    genres: [...new Set(form.genres)]
  }
}

export function validateForm(form, genres) {
  const errors = {}
  for (const key of ['company', 'director', 'actor']) {
    if (!form[key].trim()) errors[key] = 'Vui lòng nhập thông tin này.'
  }
  const payload = toPayload(form)
  if (!Number.isFinite(payload.budget_adj) || payload.budget_adj <= 0)
    errors.budget_adj = 'Ngân sách phải là số lớn hơn 0.'
  for (const key of ['runtime', 'release_year', 'release_month']) {
    if (!Number.isSafeInteger(payload[key]) || payload[key] <= 0)
      errors[key] = 'Vui lòng nhập số nguyên dương.'
  }
  if (payload.release_month > 12)
    errors.release_month = 'Tháng phát hành phải từ 1 đến 12.'
  if (!payload.genres.length || payload.genres.some((g) => !genres.includes(g)))
    errors.genres = 'Chọn ít nhất một thể loại được hỗ trợ.'
  return errors
}
