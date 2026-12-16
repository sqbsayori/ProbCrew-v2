/** 模型状态文案：区分单轮调用失败与模型配置不可用。 */

export function modelWarningMessage(modelStatus, modelError = '') {
  if (modelStatus === 'stream_interrupted') {
    return '模型回答中途中断，已保留已生成内容；可重新提问或查看工具证据。'
  }
  if (modelStatus === 'stream_unavailable') {
    return '当前模型不支持流式输出，已完整返回回答。'
  }
  if (modelStatus !== 'unavailable') return null

  const code = String(modelError || '')
  if (code === 'endpoint_missing' || code === 'endpoint_incomplete') {
    return '还没有配置可用模型端点，已切换为课程检索。'
  }
  if (code === 'model_key_missing') {
    return '还没有配置模型凭据，已切换为课程检索。'
  }
  if (code === 'model_key_invalid') {
    return '模型凭据无效，已切换为课程检索。'
  }
  if (code === 'model_quota_exceeded') {
    return '模型服务当前受限或额度不足，已切换为课程检索。'
  }
  if (code === 'model_unreachable' || code === 'invalid_response' || code === 'invalid_request') {
    return '模型本轮调用失败，已切换为课程检索。'
  }
  return '模型本轮未返回内容，已切换为课程检索。'
}
