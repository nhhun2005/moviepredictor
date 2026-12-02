import { useLanguage } from '../lib/i18n'
import Icon from './Icon'
import { money, percent } from '../lib/format'
import { HOT_LEVELS, getHotLevel } from '../lib/hotLevel'

export default function ResultPanel({ prediction, busy, onExport }) {
  const { locale, t } = useLanguage()
  const result = prediction?.result
  const hotLevel = !busy && result ? getHotLevel(result.hot_probability) : null
  return (
    <aside
      className="results"
      aria-label={t('Kết quả dự đoán')}
      aria-busy={busy}
    >
      <span className="sr-only" role="status">
        {busy
          ? t('Đang phân tích thông tin phim.')
          : result
            ? `${t('Dự đoán hoàn tất.')} ${t('Doanh thu')} ${money(result.predicted_revenue)}. ${t('Xác suất HOT')} ${percent(result.hot_probability, locale)}.${hotLevel ? ` ${t('Mức xác suất')}: ${t(hotLevel.label)} (${hotLevel.rangeLabel}).` : ''} ${result.is_hot ? t('Phim HOT.') : t('Phim chưa HOT.')}`
            : t('Chưa có kết quả dự đoán.')}
      </span>
      <div className="result-heading">
        <h2>{t('Kết quả dự đoán')}</h2>
      </div>
      <div className="revenue-card">
        <div className="eyebrow">
          <Icon name="chart" size={16} />
          {t('DOANH THU DỰ KIẾN')}
        </div>
        {result ? (
          <>
            <h3 className="revenue-value">{money(result.predicted_revenue)}</h3>
            <p>{t('USD · quy về giá trị năm 2010')}</p>
          </>
        ) : (
          <>
            <div className="revenue-placeholder">
              $ <span>— — —</span>
            </div>
            <p>{t('Kết quả sẽ xuất hiện sau khi phân tích')}</p>
          </>
        )}
        <div className="mini-bars" aria-hidden="true">
          {[
            25, 40, 33, 58, 48, 72, 65, 88, 78, 100, 89, 115, 107, 132, 124,
            145, 132, 158, 148, 175, 161, 188, 174, 198
          ].map((h, i) => (
            <i key={i} style={{ height: `${h / 3}px` }} />
          ))}
        </div>
        <div className="revenue-foot">
          <span>
            <span className="tiny-dot" />
            {t('Ước tính từ mô hình doanh thu')}
          </span>
          <Icon name="globe" size={15} />
        </div>
      </div>
      <div className="hot-card">
        <div className="hot-title">
          <span className="icon-tile">
            <Icon name="fire" />
          </span>
          <div>
            <h3>{t('Tiềm năng trở thành HOT')}</h3>
            <p>{t('So với các phim cùng giai đoạn')}</p>
          </div>
        </div>
        <div className={`gauge ${busy ? 'is-loading' : ''}`}>
          <svg viewBox="0 0 240 140" aria-hidden="true">
            <defs>
              <linearGradient id="gauge-gradient">
                <stop offset="0" stopColor="var(--gauge-low, #facc15)" />
                <stop offset="0.5" stopColor="var(--gauge-mid, #fb923c)" />
                <stop offset="1" stopColor="var(--gauge-high, #ef4444)" />
              </linearGradient>
            </defs>
            <path className="gauge-track" d="M25 120a95 95 0 0 1 190 0" />
            <path
              className="gauge-fill"
              d="M25 120a95 95 0 0 1 190 0"
              pathLength="100"
              strokeDasharray={`${result ? result.hot_probability * 100 : 0} 100`}
              opacity={result ? 1 : 0}
            />
          </svg>
          <div className="gauge-value">
            <strong>
              {busy
                ? '···'
                : result
                  ? percent(result.hot_probability, locale)
                  : '—'}
            </strong>
            <span>{busy ? t('Đang chạy mô hình') : t('Xác suất HOT')}</span>
          </div>
          <div className="gauge-labels">
            <span>0%</span>
            <span>100%</span>
          </div>
        </div>
        {hotLevel && (
          <div
            className={`hot-level hot-level--${hotLevel.key}`}
            data-hot-level={hotLevel.key}
            aria-label={`${t('Mức xác suất HOT')}: ${t(hotLevel.label)} (${hotLevel.rangeLabel})`}
          >
            <span className="hot-level-caption">{t('Mức xác suất')}</span>
            <strong className="hot-level-value">
              <i className="hot-level-dot" aria-hidden="true" />
              {t(hotLevel.label)}
              <small className="hot-level-range">{hotLevel.rangeLabel}</small>
            </strong>
          </div>
        )}
        <div
          className="gauge-legend"
          role="list"
          aria-label={t('Thang mức xác suất HOT')}
        >
          {HOT_LEVELS.map((level) => {
            const isActive = hotLevel?.key === level.key
            return (
              <span
                key={level.key}
                role="listitem"
                className={isActive ? `is-active is-${level.key}` : undefined}
                aria-current={isActive ? 'true' : undefined}
              >
                <b className="gauge-legend-title">
                  <i aria-hidden="true" />
                  {t(level.label)}
                </b>
                <small className="gauge-legend-range">{level.rangeLabel}</small>
                {isActive && <em className="sr-only"> ({t('Hiện tại')})</em>}
              </span>
            )
          })}
        </div>
        <div className={`hot-verdict ${result?.is_hot ? 'positive' : ''}`}>
          <Icon
            name={result ? (result.is_hot ? 'fire' : 'info') : 'clock'}
            size={16}
          />
          <span>
            {result
              ? result.is_hot
                ? t('Được phân loại là phim HOT')
                : t('Được phân loại là chưa HOT')
              : t('Chưa có kết quả phân loại')}
          </span>
        </div>
      </div>
      {result && (
        <button className="export-button" onClick={onExport}>
          <Icon name="download" size={16} />
          {t('Tải kết quả JSON')}
        </button>
      )}
      <div className="result-note">
        <Icon name="info" size={16} />
        <p>{t('Dự đoán mang tính tham khảo.')}</p>
      </div>
    </aside>
  )
}
