import test from 'node:test'
import assert from 'node:assert/strict'

import {
  axisTicks,
  bayesPosterior,
  cdf,
  computeClt,
  computeDistributionSeries,
  createRng,
  histogram,
  pmf,
  valueAt,
  validateParameters,
  validateSpec,
} from '../core/visualization.js'

const close = (actual, expected, tolerance = 1e-6) => {
  assert.ok(Math.abs(actual - expected) <= tolerance, `${actual} != ${expected}`)
}

test('normal and special-function CDFs use stable reference values', () => {
  close(cdf('normal', 0, { mean: 0, stddev: 1 }), 0.5, 1e-8)
  close(cdf('chi_square', 2, { df: 2 }), 1 - Math.exp(-1), 1e-7)
  close(cdf('student_t', 0, { df: 8 }), 0.5, 1e-8)
  close(cdf('f', 1, { df1: 2, df2: 2 }), 0.5, 1e-7)
})

test('discrete probabilities and cumulative sums are coherent', () => {
  close(pmf('binomial', 3, { n: 10, p: 0.3 }), 0.266827932, 1e-8)
  const hyper = computeDistributionSeries({ distribution: 'hypergeometric', parameters: { N: 50, K: 10, n: 8 } })
  const total = hyper.points.reduce((sum, point) => sum + point.y, 0)
  close(total, 1, 1e-10)
  const binomial = computeDistributionSeries({ distribution: 'binomial', parameters: { n: 10, p: 0.3 } })
  close(valueAt(binomial, 5).y, pmf('binomial', 5, { n: 10, p: 0.3 }), 1e-12)
})

test('all twelve distribution families produce finite curves', () => {
  const samples = [
    ['bernoulli', { p: 0.4 }], ['binomial', { n: 12, p: 0.3 }],
    ['negative_binomial', { r: 4, p: 0.4 }], ['geometric', { p: 0.25 }],
    ['hypergeometric', { N: 40, K: 12, n: 8 }], ['poisson', { lambda: 3.5 }],
    ['uniform', { min: -1, max: 2 }], ['exponential', { lambda: 1.5 }],
    ['normal', { mean: 1, stddev: 2 }], ['chi_square', { df: 6 }],
    ['student_t', { df: 9 }], ['f', { df1: 5, df2: 18 }],
  ]
  for (const [distribution, parameters] of samples) {
    const result = computeDistributionSeries({ distribution, parameters })
    assert.ok(result.points.length > 1)
    assert.ok(result.points.every((point) => Number.isFinite(point.x) && Number.isFinite(point.y) && Number.isFinite(point.cumulative)))
  }
})

test('seeded sampling is deterministic and respects relative CLT behavior', () => {
  const first = computeClt('uniform', { min: 0, max: 1 }, 20, 400, 42)
  const second = computeClt('uniform', { min: 0, max: 1 }, 20, 400, 42)
  assert.deepEqual(first.means, second.means)
  assert.ok(first.variance > 0)
  const rngA = createRng(7)
  const rngB = createRng(7)
  assert.equal(rngA(), rngB())
})

test('Bayesian posterior normalizes weighted hypotheses', () => {
  const result = bayesPosterior({ hypotheses: [
    { label: '患病', prior: 0.01, likelihood: 0.95 },
    { label: '未患病', prior: 0.99, likelihood: 0.05 },
  ] })
  close(result.evidence, 0.059, 1e-12)
  close(result.rows.reduce((sum, row) => sum + row.posterior, 0), 1, 1e-12)
})

test('invalid distribution parameters and budgets are rejected', () => {
  assert.match(validateParameters('uniform', { min: 2, max: 1 }), /min/)
  assert.match(validateParameters('binomial', { n: 2.5, p: 0.3 }), /整数/)
  const errors = validateSpec({
    kind: 'distribution_experiment', concept_ids: ['kc_poisson_distribution'],
    parameters: { distribution: 'poisson', distribution_parameters: { lambda: 2 }, sample_size: 100000, repetitions: 100000, seed: 1 },
  })
  assert.ok(errors.some((item) => item.includes('200 万')))
})

test('large histogram input and degenerate geometric support stay safe', () => {
  const values = Array.from({ length: 200000 }, (_, index) => index / 1000)
  const bins = histogram(values, 50)
  assert.equal(bins.length, 50)
  const geometric = computeDistributionSeries({ distribution: 'geometric', parameters: { p: 1 } })
  assert.deepEqual(geometric.points.map((point) => point.x), [1])
})

test('axis ticks respect discrete support and avoid duplicate labels', () => {
  assert.deepEqual(axisTicks(-0.5, 1.5, { discreteValues: [0, 1] }), [0, 1])
  const largeSupport = Array.from({ length: 20 }, (_, index) => index)
  const selected = axisTicks(0, 19, { discreteValues: largeSupport, maxTicks: 7 })
  assert.equal(selected.length, 7)
  assert.equal(selected[0], 0)
  assert.equal(selected.at(-1), 19)
  assert.equal(new Set(selected).size, selected.length)
  const continuous = axisTicks(0, 1, { maxTicks: 7 })
  assert.equal(continuous.length, 7)
  assert.equal(new Set(continuous).size, continuous.length)
})
