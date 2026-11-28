import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  ApiError,
  request,
  toPayload,
  validateForm,
  validateResult
} from './api.js'

const form = {
  title: 'Not sent to model',
  company: ' Warner Bros. ',
  director: 'Christopher Nolan',
  actor: 'Christian Bale',
  budget_adj: '150000000',
  runtime: '120',
  release_month: '6',
  release_year: '2027',
  genres: ['Action', 'Adventure', 'Action']
}

test('payload matches strict FastAPI schema and does not send display-only title', () => {
  assert.deepEqual(toPayload(form), {
    company: 'Warner Bros.',
    director: 'Christopher Nolan',
    actor: 'Christian Bale',
    budget_adj: 150000000,
    runtime: 120,
    release_month: 6,
    release_year: 2027,
    genres: ['Action', 'Adventure']
  })
})
test('observed ranges are not enforced as hard limits', () => {
  assert.deepEqual(
    validateForm({ ...form, budget_adj: '1', runtime: '400' }, [
      'Action',
      'Adventure'
    ]),
    {}
  )
})
test('invalid numbers and genres are rejected before sending', () => {
  const errors = validateForm(
    {
      ...form,
      budget_adj: 'Infinity',
      runtime: '12.5',
      release_month: '13',
      release_year: '',
      genres: ['Unsupported']
    },
    ['Action']
  )
  for (const field of [
    'budget_adj',
    'runtime',
    'release_month',
    'release_year',
    'genres'
  ])
    assert.ok(errors[field])
})
test('API client posts JSON to the configured API and preserves independent HOT label', async () => {
  const result = {
    predicted_revenue: 100000000,
    hot_probability: 0.9,
    is_hot: false
  }
  let captured
  const received = await request('/api/v1/predictions', {
    baseUrl: 'https://api.example.test/',
    method: 'POST',
    body: JSON.stringify(toPayload(form)),
    fetcher: async (url, options) => {
      captured = { url, options }
      return new Response(JSON.stringify(result), { status: 200 })
    }
  })
  assert.equal(captured.url, 'https://api.example.test/api/v1/predictions')
  assert.equal(captured.options.method, 'POST')
  assert.equal(typeof JSON.parse(captured.options.body).runtime, 'number')
  assert.equal(validateResult(received).is_hot, false)
})
test('422 validation errors are mapped to form fields', async () => {
  await assert.rejects(
    request('/api/v1/predictions', {
      fetcher: async () =>
        new Response(
          JSON.stringify({
            detail: [{ loc: ['body', 'genres'], msg: 'Unsupported genre' }]
          }),
          { status: 422 }
        )
    }),
    (error) =>
      error instanceof ApiError &&
      error.status === 422 &&
      error.fields.genres === 'Unsupported genre'
  )
})
test('503 is distinguished from a disconnected API', async () => {
  await assert.rejects(
    request('/ready', {
      fetcher: async () => new Response('{}', { status: 503 })
    }),
    (error) => error.status === 503
  )
  await assert.rejects(
    request('/health', {
      fetcher: async () => {
        throw new TypeError('Failed to fetch')
      }
    }),
    (error) => error instanceof ApiError && error.status === 0
  )
})
test('malformed successful output cannot be displayed as a valid prediction', () => {
  for (const result of [
    {},
    { predicted_revenue: -1, hot_probability: 0.5, is_hot: true },
    { predicted_revenue: 10, hot_probability: 1.5, is_hot: true },
    { predicted_revenue: 10, hot_probability: 0.5, is_hot: 'true' }
  ])
    assert.throws(() => validateResult(result), ApiError)
})
