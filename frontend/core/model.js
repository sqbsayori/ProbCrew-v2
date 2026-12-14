/** 模型端点与凭据的共享可用性判断；知识检索和练习答疑共用。 */

const LOOPBACK_ENDPOINT = /^http:\/\/(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?(?:\/[^\s]*)?$/i

export function qaAvailability(config, key) {
  const provider = typeof config?.provider === 'string' ? config.provider.trim() : ''
  const model = typeof config?.model === 'string' ? config.model.trim() : ''
  const baseUrl = typeof config?.base_url === 'string' ? config.base_url.trim() : ''
  if (!provider || !model || !baseUrl) {
    return {
      available: false,
      code: 'endpoint_incomplete',
      message: '模型端点未配置完整：无需模型的检索、刷题与知识功能仍可使用；需要模型的生成或答疑暂不可用。请到设置页补齐 provider、model 与 base_url。',
    }
  }
  const hasCredential = typeof key === 'string' && key.trim().length > 0
  if (!hasCredential && !LOOPBACK_ENDPOINT.test(baseUrl)) {
    return {
      available: false,
      code: 'model_key_missing',
      message: '未配置模型凭据：无需模型的检索、刷题与知识功能仍可使用；需要模型的生成或答疑暂不可用。请到设置页填写 Key。',
    }
  }
  return { available: true, code: '', message: '' }
}
