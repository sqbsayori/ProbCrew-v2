/** 兼容旧深链接：#/wrong 统一进入练习页内的错题复习视图。 */
import { register, navigate } from '../../core/router.js'

export function renderWrong(route = { query: {} }) {
  const query = new URLSearchParams({ view: 'wrong' })
  if (route.query.kc) query.set('kc', route.query.kc)
  navigate(`#/practice?${query.toString()}`)
}

register('#/wrong', renderWrong)
