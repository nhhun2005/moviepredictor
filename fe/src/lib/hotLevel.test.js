import assert from 'node:assert/strict'
import test, { after, before } from 'node:test'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { HOT_LEVELS, getHotLevel } from './hotLevel.js'
import { translate } from './translate.js'

test('HOT_LEVELS defines the three presentation bands in order', () => {
  assert.deepEqual(
    HOT_LEVELS.map(({ key, label, rangeLabel }) => ({
      key,
      label,
      rangeLabel
    })),
    [
      { key: 'low', label: 'Thấp', rangeLabel: '<30%' },
      { key: 'medium', label: 'Trung bình', rangeLabel: '30–<70%' },
      { key: 'high', label: 'Cao', rangeLabel: '≥70%' }
    ]
  )
})

test('getHotLevel maps exact probability boundaries', () => {
  assert.equal(getHotLevel(0)?.key, 'low')
  assert.equal(getHotLevel(0)?.label, 'Thấp')
  assert.equal(getHotLevel(0.299999)?.key, 'low')

  assert.equal(getHotLevel(0.3)?.key, 'medium')
  assert.equal(getHotLevel(0.3)?.label, 'Trung bình')
  assert.equal(getHotLevel(0.699999)?.key, 'medium')

  assert.equal(getHotLevel(0.7)?.key, 'high')
  assert.equal(getHotLevel(0.7)?.label, 'Cao')
  assert.equal(getHotLevel(1)?.key, 'high')
})

test('getHotLevel returns null for missing, non-numeric, or out-of-range inputs', () => {
  const invalidInputs = [
    undefined,
    null,
    Number.NaN,
    Number.POSITIVE_INFINITY,
    Number.NEGATIVE_INFINITY,
    -0.0001,
    -1,
    1.0001,
    2,
    '0.5',
    '0',
    '',
    true,
    false,
    {},
    []
  ]
  for (const input of invalidInputs) {
    assert.equal(getHotLevel(input), null)
  }
})

let viteServer
let ResultPanel
let LanguageContext

before(async () => {
  viteServer = await createServer({
    server: { middlewareMode: true },
    appType: 'custom',
    logLevel: 'silent'
  })
  const [panelMod, i18nMod] = await Promise.all([
    viteServer.ssrLoadModule('/src/components/ResultPanel.jsx'),
    viteServer.ssrLoadModule('/src/lib/i18n.js')
  ])
  ResultPanel = panelMod.default
  LanguageContext = i18nMod.LanguageContext
})

after(async () => {
  await viteServer?.close()
})

function renderResultPanel({ prediction = null, busy = false, language = 'vi' }) {
  const locale = language === 'en' ? 'en-US' : 'vi-VN'
  const t = (text, values) => translate(text, language, values)
  return renderToStaticMarkup(
    React.createElement(
      LanguageContext.Provider,
      { value: { language, setLanguage: () => {}, locale, t } },
      React.createElement(ResultPanel, {
        prediction,
        busy,
        onExport: () => {}
      })
    )
  )
}

test('ResultPanel renders legend intervals and active level in Vietnamese and English', () => {
  const prediction = {
    result: {
      predicted_revenue: 42000000,
      hot_probability: 0.25,
      is_hot: false
    }
  }
  const htmlVi = renderResultPanel({ prediction, busy: false, language: 'vi' })
  assert.match(htmlVi, /Mức xác suất/)
  assert.match(htmlVi, /hot-level--low/)
  assert.match(htmlVi, /&lt;30%/)
  assert.match(htmlVi, /30–&lt;70%/)
  assert.match(htmlVi, /≥70%/)
  assert.match(htmlVi, /class="is-active is-low" aria-current="true"/)

  const htmlEn = renderResultPanel({ prediction, busy: false, language: 'en' })
  assert.match(htmlEn, /Probability level/)
  assert.match(htmlEn, /Low/)
  assert.match(htmlEn, /Medium/)
  assert.match(htmlEn, /High/)
  assert.match(htmlEn, /class="is-active is-low" aria-current="true"/)
})

test('ResultPanel highlights medium and high bands at exact thresholds', () => {
  const medHtml = renderResultPanel({
    prediction: {
      result: {
        predicted_revenue: 50000000,
        hot_probability: 0.3,
        is_hot: false
      }
    }
  })
  assert.match(medHtml, /hot-level--medium/)
  assert.match(medHtml, /class="is-active is-medium" aria-current="true"/)

  const highHtml = renderResultPanel({
    prediction: {
      result: {
        predicted_revenue: 90000000,
        hot_probability: 0.7,
        is_hot: true
      }
    }
  })
  assert.match(highHtml, /hot-level--high/)
  assert.match(highHtml, /class="is-active is-high" aria-current="true"/)
})

test('ResultPanel hides active level when empty or busy so no stale level is shown', () => {
  const emptyHtml = renderResultPanel({ prediction: null, busy: false })
  assert.doesNotMatch(emptyHtml, /hot-level--/)
  assert.doesNotMatch(emptyHtml, /aria-current="true"/)
  assert.match(emptyHtml, /Chưa có kết quả phân loại/)
  assert.match(emptyHtml, /&lt;30%/)

  const busyHtml = renderResultPanel({
    prediction: {
      result: {
        predicted_revenue: 80000000,
        hot_probability: 0.85,
        is_hot: true
      }
    },
    busy: true
  })
  assert.doesNotMatch(busyHtml, /hot-level--/)
  assert.doesNotMatch(busyHtml, /aria-current="true"/)
  assert.match(busyHtml, /Đang chạy mô hình/)
})

test('ResultPanel keeps is_hot verdict independent of presentation probability band', () => {
  const highProbNotHot = renderResultPanel({
    prediction: {
      result: {
        predicted_revenue: 60000000,
        hot_probability: 0.92,
        is_hot: false
      }
    },
    language: 'vi'
  })
  assert.match(highProbNotHot, /hot-level--high/)
  assert.match(highProbNotHot, /Được phân loại là chưa HOT/)
  assert.doesNotMatch(highProbNotHot, /Được phân loại là phim HOT/)

  const lowProbIsHot = renderResultPanel({
    prediction: {
      result: {
        predicted_revenue: 60000000,
        hot_probability: 0.12,
        is_hot: true
      }
    },
    language: 'en'
  })
  assert.match(lowProbIsHot, /hot-level--low/)
  assert.match(lowProbIsHot, /Classified as a HOT movie/)
  assert.doesNotMatch(lowProbIsHot, /Classified as not HOT/)
})
