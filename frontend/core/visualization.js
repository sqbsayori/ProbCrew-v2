/** 概率可视化纯计算层：无 DOM、无模型、无第三方依赖。 */

export const DISTRIBUTIONS = Object.freeze([
  { id: 'bernoulli', label: '0-1 分布', category: 'discrete', parameters: ['p'], formula_id: 'fm_bernoulli', kc_ids: ['kc_discrete_pmf'] },
  { id: 'binomial', label: '二项分布', category: 'discrete', parameters: ['n', 'p'], formula_id: 'fm_binomial', kc_ids: ['kc_binomial_distribution'] },
  { id: 'negative_binomial', label: '负二项分布', category: 'discrete', parameters: ['r', 'p'], formula_id: 'fm_negative_binomial', kc_ids: ['kc_negative_binomial_distribution'] },
  { id: 'geometric', label: '几何分布', category: 'discrete', parameters: ['p'], formula_id: 'fm_geometric', kc_ids: ['kc_geometric_distribution'] },
  { id: 'hypergeometric', label: '超几何分布', category: 'discrete', parameters: ['N', 'K', 'n'], formula_id: 'fm_hypergeometric', kc_ids: ['kc_hypergeometric_distribution'] },
  { id: 'poisson', label: '泊松分布', category: 'discrete', parameters: ['lambda'], formula_id: 'fm_poisson', kc_ids: ['kc_poisson_distribution'] },
  { id: 'uniform', label: '均匀分布', category: 'continuous', parameters: ['min', 'max'], formula_id: 'fm_uniform', kc_ids: ['kc_uniform_distribution'] },
  { id: 'exponential', label: '指数分布', category: 'continuous', parameters: ['lambda'], formula_id: 'fm_exponential', kc_ids: ['kc_exponential_distribution'] },
  { id: 'normal', label: '正态分布', category: 'continuous', parameters: ['mean', 'stddev'], formula_id: 'fm_normal_density', kc_ids: ['kc_normal_distribution'] },
  { id: 'chi_square', label: 'χ² 分布', category: 'continuous', parameters: ['df'], formula_id: 'fm_chi_square_distribution', kc_ids: ['kc_chi_square_distribution'] },
  { id: 'student_t', label: 't 分布', category: 'continuous', parameters: ['df'], formula_id: 'fm_t_distribution', kc_ids: ['kc_t_distribution'] },
  { id: 'f', label: 'F 分布', category: 'continuous', parameters: ['df1', 'df2'], formula_id: 'fm_f_distribution', kc_ids: ['kc_f_distribution'] },
])

export const DISTRIBUTION_BY_ID = Object.freeze(Object.fromEntries(DISTRIBUTIONS.map((item) => [item.id, item])))

const SQRT2 = Math.sqrt(2)
const MAX_SAMPLE_TOTAL = 2_000_000

export function finite(value, name = 'value') {
  const number = Number(value)
  if (!Number.isFinite(number)) throw new Error(`${name} 必须是有限数值`)
  return number
}

export function logGamma(z) {
  const coefficients = [
    676.5203681218851, -1259.1392167224028, 771.3234287776531,
    -176.6150291621406, 12.507343278686905, -0.13857109526572012,
    9.984369578019572e-6, 1.5056327351493116e-7,
  ]
  if (z < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * z)) - logGamma(1 - z)
  let x = 0.9999999999998099
  const shifted = z - 1
  for (let index = 0; index < coefficients.length; index += 1) x += coefficients[index] / (shifted + index + 1)
  const t = shifted + coefficients.length - 0.5
  return 0.5 * Math.log(2 * Math.PI) + (shifted + 0.5) * Math.log(t) - t + Math.log(x)
}

function logChoose(n, k) {
  return logGamma(n + 1) - logGamma(k + 1) - logGamma(n - k + 1)
}

export function normalPdf(x, mean = 0, stddev = 1) {
  const z = (finite(x, 'x') - finite(mean, 'mean')) / finite(stddev, 'stddev')
  return Math.exp(-0.5 * z * z) / (stddev * Math.sqrt(2 * Math.PI))
}

export function normalCdf(x, mean = 0, stddev = 1) {
  const z = (finite(x, 'x') - finite(mean, 'mean')) / (finite(stddev, 'stddev') * SQRT2)
  return 0.5 * (1 + erf(z))
}

export function erf(x) {
  const sign = x < 0 ? -1 : 1
  const ax = Math.abs(x)
  const t = 1 / (1 + 0.3275911 * ax)
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-ax * ax)
  return sign * y
}

function regularizedGammaP(a, x) {
  if (x <= 0) return 0
  if (x < a + 1) {
    let sum = 1 / a
    let term = sum
    for (let n = 1; n < 300; n += 1) {
      term *= x / (a + n)
      sum += term
      if (Math.abs(term) < Math.abs(sum) * 1e-13) break
    }
    return sum * Math.exp(-x + a * Math.log(x) - logGamma(a))
  }
  return 1 - regularizedGammaQ(a, x)
}

function regularizedGammaQ(a, x) {
  const tiny = 1e-300
  let b = x + 1 - a
  let c = 1 / tiny
  let d = 1 / b
  let h = d
  for (let i = 1; i < 300; i += 1) {
    const an = -i * (i - a)
    b += 2
    d = an * d + b
    if (Math.abs(d) < tiny) d = tiny
    c = b + an / c
    if (Math.abs(c) < tiny) c = tiny
    d = 1 / d
    const delta = d * c
    h *= delta
    if (Math.abs(delta - 1) < 1e-13) break
  }
  return Math.exp(-x + a * Math.log(x) - logGamma(a)) * h
}

function betaContinuedFraction(a, b, x) {
  const tiny = 1e-300
  let qab = a + b
  let qap = a + 1
  let qam = a - 1
  let c = 1
  let d = 1 - qab * x / qap
  if (Math.abs(d) < tiny) d = tiny
  d = 1 / d
  let h = d
  for (let m = 1; m <= 300; m += 1) {
    const m2 = 2 * m
    let aa = m * (b - m) * x / ((qam + m2) * (a + m2))
    d = 1 + aa * d
    if (Math.abs(d) < tiny) d = tiny
    c = 1 + aa / c
    if (Math.abs(c) < tiny) c = tiny
    d = 1 / d
    h *= d * c
    aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
    d = 1 + aa * d
    if (Math.abs(d) < tiny) d = tiny
    c = 1 + aa / c
    if (Math.abs(c) < tiny) c = tiny
    d = 1 / d
    const delta = d * c
    h *= delta
    if (Math.abs(delta - 1) < 1e-13) break
  }
  return h
}

export function regularizedBeta(a, b, x) {
  if (x <= 0) return 0
  if (x >= 1) return 1
  const front = Math.exp(logGamma(a + b) - logGamma(a) - logGamma(b) + a * Math.log(x) + b * Math.log(1 - x))
  if (x < (a + 1) / (a + b + 2)) return front * betaContinuedFraction(a, b, x) / a
  return 1 - front * betaContinuedFraction(b, a, 1 - x) / b
}

export function validateParameters(distribution, parameters) {
  const def = DISTRIBUTION_BY_ID[distribution]
  if (!def) return '分布类型不在白名单内'
  const p = parameters || {}
  try {
    const number = (key, min, max, integer = false) => {
      if (!(key in p)) throw new Error(`缺少参数 ${key}`)
      const value = finite(p[key], key)
      if (integer && !Number.isInteger(value)) throw new Error(`${key} 必须是整数`)
      if (value < min || value > max) throw new Error(`${key} 超出范围`)
      return value
    }
    if (distribution === 'bernoulli') number('p', 0, 1)
    if (distribution === 'binomial') { number('n', 1, 10000, true); number('p', 0, 1) }
    if (distribution === 'negative_binomial') { number('r', 1, 10000, true); number('p', 1e-6, 1) }
    if (distribution === 'geometric') number('p', 1e-6, 1)
    if (distribution === 'hypergeometric') {
      const N = number('N', 2, 100000, true)
      number('K', 0, N, true)
      const n = number('n', 1, 10000, true)
      if (n > N) throw new Error('n 不能大于 N')
    }
    if (distribution === 'poisson') number('lambda', 0, 10000)
    if (distribution === 'uniform') { if (number('min', -1e6, 1e6) >= number('max', -1e6, 1e6)) throw new Error('min 必须小于 max') }
    if (distribution === 'exponential') number('lambda', 1e-6, 10000)
    if (distribution === 'normal') { number('mean', -1e6, 1e6); number('stddev', 1e-6, 1e6) }
    if (distribution === 'chi_square' || distribution === 'student_t') number('df', 1e-6, 100000)
    if (distribution === 'f') { number('df1', 1e-6, 100000); number('df2', 1e-6, 100000) }
    return ''
  } catch (error) {
    return error.message
  }
}

export function validateSpec(spec) {
  if (!spec || typeof spec !== 'object') return ['spec 必须是对象']
  const errors = []
  if (!['pmf_pdf_cdf', 'bayes_update', 'clt_sampling', 'distribution_experiment'].includes(spec.kind)) errors.push('可视化类型不在白名单内')
  if (!Array.isArray(spec.concept_ids) || !spec.concept_ids.length) errors.push('至少需要一个知识点')
  if (spec.kind === 'pmf_pdf_cdf') {
    if (!Array.isArray(spec.series) || spec.series.length < 1 || spec.series.length > 4) errors.push('分布图需要 1–4 个序列')
    const categories = new Set()
    for (const series of spec.series || []) {
      const error = validateParameters(series.distribution, series.parameters)
      if (error) errors.push(`${series.label || series.series_id}: ${error}`)
      else categories.add(DISTRIBUTION_BY_ID[series.distribution].category)
    }
    if (categories.size > 1) errors.push('同一图内的序列必须同为离散或连续分布')
  }
  if (spec.kind === 'bayes_update') {
    const hypotheses = spec.parameters?.hypotheses || []
    if (hypotheses.length < 2 || hypotheses.length > 20) errors.push('贝叶斯更新需要 2–20 个假设')
    const sum = hypotheses.reduce((acc, item) => acc + Number(item.prior || 0), 0)
    if (Math.abs(sum - 1) > 1e-6) errors.push('先验概率之和必须为 1')
  }
  if (spec.kind === 'clt_sampling' || spec.kind === 'distribution_experiment') {
    const params = spec.parameters || {}
    const total = Number(params.sample_size) * Number(params.repetitions)
    if (!(total <= MAX_SAMPLE_TOTAL)) errors.push('采样总量不得超过 200 万')
  }
  return errors
}

export function distributionDomain(distribution, parameters, points = 240) {
  const p = parameters
  if (distribution === 'uniform') {
    const pad = Math.max((p.max - p.min) * 0.08, 1e-6)
    return [p.min - pad, p.max + pad, points]
  }
  if (distribution === 'exponential') return [0, Math.max(8 / p.lambda, 1), points]
  if (distribution === 'normal') return [p.mean - 5 * p.stddev, p.mean + 5 * p.stddev, points]
  if (distribution === 'chi_square') return [0, Math.max(p.df + 7 * Math.sqrt(2 * p.df), 10), points]
  if (distribution === 'student_t') {
    const sd = p.df > 2 ? Math.sqrt(p.df / (p.df - 2)) : 2
    return [-Math.max(5, 6 * sd), Math.max(5, 6 * sd), points]
  }
  if (distribution === 'f') {
    const mean = p.df2 > 2 ? p.df2 / (p.df2 - 2) : 2
    const variance = p.df2 > 4 ? 2 * p.df2 ** 2 * (p.df1 + p.df2 - 2) / (p.df1 * (p.df2 - 2) ** 2 * (p.df2 - 4)) : 8
    return [0, Math.max(1, mean + 6 * Math.sqrt(variance)), points]
  }
  return [0, 1, points]
}

export function pdf(distribution, x, p) {
  if (distribution === 'uniform') return x >= p.min && x <= p.max ? 1 / (p.max - p.min) : 0
  if (distribution === 'exponential') return x >= 0 ? p.lambda * Math.exp(-p.lambda * x) : 0
  if (distribution === 'normal') return normalPdf(x, p.mean, p.stddev)
  if (distribution === 'chi_square') {
    if (x <= 0) return 0
    const k = p.df / 2
    return Math.exp((k - 1) * Math.log(x) - x / 2 - k * Math.log(2) - logGamma(k))
  }
  if (distribution === 'student_t') {
    const df = p.df
    return Math.exp(logGamma((df + 1) / 2) - logGamma(df / 2) - 0.5 * Math.log(df * Math.PI) - ((df + 1) / 2) * Math.log(1 + x * x / df))
  }
  if (distribution === 'f') {
    if (x <= 0) return 0
    const { df1, df2 } = p
    return Math.exp(0.5 * df1 * Math.log(df1 / df2) + (df1 / 2 - 1) * Math.log(x) - 0.5 * (df1 + df2) * Math.log(1 + df1 * x / df2) - (logGamma(df1 / 2) + logGamma(df2 / 2) - logGamma((df1 + df2) / 2)))
  }
  return 0
}

export function cdf(distribution, x, p) {
  if (distribution === 'uniform') return x <= p.min ? 0 : x >= p.max ? 1 : (x - p.min) / (p.max - p.min)
  if (distribution === 'exponential') return x <= 0 ? 0 : 1 - Math.exp(-p.lambda * x)
  if (distribution === 'normal') return normalCdf(x, p.mean, p.stddev)
  if (distribution === 'chi_square') return x <= 0 ? 0 : regularizedGammaP(p.df / 2, x / 2)
  if (distribution === 'student_t') {
    if (x === 0) return 0.5
    const beta = regularizedBeta(p.df / 2, 0.5, p.df / (p.df + x * x))
    return x > 0 ? 1 - 0.5 * beta : 0.5 * beta
  }
  if (distribution === 'f') {
    if (x <= 0) return 0
    return regularizedBeta(p.df1 / 2, p.df2 / 2, p.df1 * x / (p.df1 * x + p.df2))
  }
  return 0
}

function discreteSupport(distribution, p) {
  if (distribution === 'bernoulli') return [0, 1]
  if (distribution === 'binomial') return [0, p.n]
  if (distribution === 'geometric') return p.p >= 1 ? [1, 1] : [1, Math.min(10000, Math.ceil(Math.log(0.001) / Math.log(1 - p.p)))]
  if (distribution === 'negative_binomial') {
    const mean = p.r * (1 - p.p) / p.p
    const sd = Math.sqrt(p.r * (1 - p.p)) / p.p
    return [0, Math.min(10000, Math.ceil(Math.max(mean + 6 * sd, 10)))]
  }
  if (distribution === 'hypergeometric') return [Math.max(0, p.n - (p.N - p.K)), Math.min(p.n, p.K)]
  if (distribution === 'poisson') return [0, Math.min(10000, Math.ceil(p.lambda + 6 * Math.sqrt(p.lambda) + 10))]
  return [0, 1]
}

export function pmf(distribution, k, p) {
  if (!Number.isInteger(k)) return 0
  if (distribution === 'bernoulli') return k === 0 ? 1 - p.p : k === 1 ? p.p : 0
  if (distribution === 'binomial') return k >= 0 && k <= p.n ? Math.exp(logChoose(p.n, k) + k * Math.log(Math.max(p.p, 1e-300)) + (p.n - k) * Math.log(Math.max(1 - p.p, 1e-300))) : 0
  if (distribution === 'geometric') return k >= 1 ? Math.pow(1 - p.p, k - 1) * p.p : 0
  if (distribution === 'negative_binomial') return k >= 0 ? Math.exp(logChoose(k + p.r - 1, k) + k * Math.log(1 - p.p) + p.r * Math.log(p.p)) : 0
  if (distribution === 'hypergeometric') {
    const low = Math.max(0, p.n - (p.N - p.K))
    const high = Math.min(p.n, p.K)
    return k >= low && k <= high ? Math.exp(logChoose(p.K, k) + logChoose(p.N - p.K, p.n - k) - logChoose(p.N, p.n)) : 0
  }
  if (distribution === 'poisson') return k >= 0 ? Math.exp(-p.lambda + k * Math.log(Math.max(p.lambda, 1e-300)) - logGamma(k + 1)) : 0
  return 0
}

export function discreteCdf(distribution, x, p) {
  if (distribution === 'geometric') {
    if (x < 1) return 0
    return 1 - Math.pow(1 - p.p, Math.floor(x))
  }
  const [low] = discreteSupport(distribution, p)
  let total = 0
  const top = Math.floor(x)
  if (top < low) return 0
  if (distribution === 'poisson') return 1 - regularizedGammaQ(Math.floor(x) + 1, p.lambda)
  if (distribution === 'negative_binomial') return regularizedBeta(p.p, p.r, Math.max(0, x) + 1)
  for (let k = low; k <= top; k += 1) total += pmf(distribution, k, p)
  return Math.min(1, total)
}

export function computeDistributionSeries(series) {
  const def = DISTRIBUTION_BY_ID[series.distribution]
  if (!def) throw new Error('未知分布')
  if (def.category === 'discrete') {
    const [low, high] = discreteSupport(series.distribution, series.parameters)
    const points = []
    let total = 0
    for (let k = low; k <= high; k += 1) {
      const mass = pmf(series.distribution, k, series.parameters)
      total += mass
      points.push({ x: k, y: mass, cumulative: Math.min(1, total) })
    }
    return { category: 'discrete', domain: [low - 0.5, high + 0.5], points }
  }
  const [low, high, count] = distributionDomain(series.distribution, series.parameters)
  const points = []
  for (let index = 0; index < count; index += 1) {
    const x = low + (high - low) * index / (count - 1)
    points.push({ x, y: pdf(series.distribution, x, series.parameters), cumulative: cdf(series.distribution, x, series.parameters) })
  }
  return { category: 'continuous', domain: [low, high], points }
}

export function valueAt(computed, x) {
  if (computed.category === 'discrete') {
    const rounded = Math.round(x)
    const point = computed.points.reduce((best, item) => Math.abs(item.x - rounded) < Math.abs(best.x - rounded) ? item : best, computed.points[0])
    return { x: point.x, y: point.y, pdf: point.y, pmf: point.y, cdf: point.cumulative }
  }
  const series = computed.points
  const left = series.reduce((best, item) => Math.abs(item.x - x) < Math.abs(best.x - x) ? item : best, series[0])
  return { x: left.x, pdf: left.y, pmf: 0, cdf: left.cumulative }
}

/**
 * 生成不重复的坐标轴刻度。离散支撑集优先使用实际取值，避免 0-1 分布出现小数刻度。
 */
export function axisTicks(low, high, { discreteValues = [], maxTicks = 7 } = {}) {
  const minimum = Number(low)
  const maximum = Number(high)
  const count = Math.max(2, Math.floor(Number(maxTicks) || 7))
  if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || maximum < minimum) return []
  const values = [...new Set(discreteValues
    .map(Number)
    .filter((value) => Number.isFinite(value) && value >= minimum && value <= maximum))]
    .sort((left, right) => left - right)
  if (values.length) {
    if (values.length <= count) return values
    const selected = []
    for (let index = 0; index < count; index += 1) {
      const position = Math.round(index * (values.length - 1) / (count - 1))
      selected.push(values[position])
    }
    selected.push(values[values.length - 1])
    return [...new Set(selected)].sort((left, right) => left - right)
  }
  if (minimum === maximum) return [minimum]
  return Array.from({ length: count }, (_, index) => minimum + (maximum - minimum) * index / (count - 1))
}

export function bayesPosterior(parameters) {
  const rows = parameters.hypotheses.map((item) => ({ ...item, weighted: item.prior * item.likelihood }))
  const evidence = rows.reduce((sum, item) => sum + item.weighted, 0)
  return { rows: rows.map((item) => ({ ...item, posterior: evidence > 0 ? item.weighted / evidence : 0 })), evidence }
}

export function createRng(seed) {
  let state = Number(seed) >>> 0
  return () => {
    state += 0x6D2B79F5
    let value = state
    value = Math.imul(value ^ (value >>> 15), value | 1)
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61)
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

function sampleNormal(rng) {
  const u = Math.max(rng(), 1e-12)
  const v = rng()
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v)
}

function sampleGamma(rng, shape, scale = 1) {
  if (shape < 1) return sampleGamma(rng, shape + 1, scale) * Math.pow(rng(), 1 / shape)
  const d = shape - 1 / 3
  const c = 1 / Math.sqrt(9 * d)
  while (true) {
    const x = sampleNormal(rng)
    const v = Math.pow(1 + c * x, 3)
    if (v <= 0) continue
    const u = rng()
    if (u < 1 - 0.0331 * x ** 4 || Math.log(u) < 0.5 * x * x + d * (1 - v + Math.log(v))) return d * v * scale
  }
}

export function sampleDistribution(distribution, p, rng) {
  if (distribution === 'bernoulli') return rng() < p.p ? 1 : 0
  if (distribution === 'binomial') {
    if (p.n > 200) return Math.max(0, Math.round(p.n * p.p + Math.sqrt(p.n * p.p * (1 - p.p)) * sampleNormal(rng)))
    let count = 0
    for (let index = 0; index < p.n; index += 1) if (rng() < p.p) count += 1
    return count
  }
  if (distribution === 'geometric') return Math.max(1, Math.ceil(Math.log(Math.max(1 - rng(), 1e-12)) / Math.log(1 - p.p)))
  if (distribution === 'negative_binomial') {
    if (p.r > 200) return Math.max(0, Math.round(p.r * (1 - p.p) / p.p + Math.sqrt(p.r * (1 - p.p)) / p.p * sampleNormal(rng)))
    let failures = 0
    let successes = 0
    while (successes < p.r) rng() < p.p ? successes += 1 : failures += 1
    return failures
  }
  if (distribution === 'hypergeometric') {
    let successes = p.K
    let failures = p.N - p.K
    let count = 0
    for (let draw = 0; draw < p.n; draw += 1) {
      if (rng() * (successes + failures) < successes) { count += 1; successes -= 1 } else failures -= 1
    }
    return count
  }
  if (distribution === 'poisson') {
    if (p.lambda > 50) return Math.max(0, Math.round(p.lambda + Math.sqrt(p.lambda) * sampleNormal(rng)))
    const limit = Math.exp(-p.lambda)
    let product = 1
    let count = 0
    do { count += 1; product *= rng() } while (product > limit)
    return count - 1
  }
  if (distribution === 'uniform') return p.min + rng() * (p.max - p.min)
  if (distribution === 'exponential') return -Math.log(Math.max(1 - rng(), 1e-12)) / p.lambda
  if (distribution === 'normal') return p.mean + p.stddev * sampleNormal(rng)
  if (distribution === 'chi_square') return sampleGamma(rng, p.df / 2, 2)
  if (distribution === 'student_t') return sampleNormal(rng) / Math.sqrt(sampleGamma(rng, p.df / 2, 2) / p.df)
  if (distribution === 'f') return (sampleGamma(rng, p.df1 / 2, 2) / p.df1) / (sampleGamma(rng, p.df2 / 2, 2) / p.df2)
  throw new Error('未知分布')
}

export function computeClt(baseDistribution, parameters, sampleSize, repetitions, seed) {
  const rng = createRng(seed)
  const means = []
  for (let run = 0; run < repetitions; run += 1) {
    let total = 0
    for (let index = 0; index < sampleSize; index += 1) total += sampleDistribution(baseDistribution, parameters, rng)
    means.push(total / sampleSize)
  }
  const mean = means.reduce((sum, value) => sum + value, 0) / means.length
  const variance = means.reduce((sum, value) => sum + (value - mean) ** 2, 0) / Math.max(1, means.length - 1)
  return { means, mean, variance }
}

export function computeDistributionExperiment(distribution, parameters, sampleSize, repetitions, seed) {
  const rng = createRng(seed)
  const values = []
  const total = Math.min(sampleSize * repetitions, MAX_SAMPLE_TOTAL)
  for (let index = 0; index < total; index += 1) values.push(sampleDistribution(distribution, parameters, rng))
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / Math.max(1, values.length - 1)
  return { values, mean, variance, total }
}

export function histogram(values, bins = 40) {
  if (!values.length) return []
  let low = values[0]
  let high = values[0]
  for (const value of values) {
    if (value < low) low = value
    if (value > high) high = value
  }
  if (low === high) return [{ x: low, count: values.length }]
  const width = (high - low) / bins
  const counts = Array.from({ length: bins }, (_, index) => ({ x: low + width * (index + 0.5), count: 0 }))
  for (const value of values) counts[Math.min(bins - 1, Math.floor((value - low) / width))].count += 1
  return counts
}
