/**
 * 设置页（`#/settings`）—— N14 / N15 / N16 的承载页。
 *
 * 口径（不在本页自造）：
 *   - 供应商清单来自 `GET /api/model/providers`，**不在前端硬编码**（契约 `chat.schema.json`）；
 *   - 端点与 Key 只经 `core/auth.js` 的三个 `localStorage` 键读写（`docs/02 §7.4`）；
 *   - 告知文案取 `GET /api/me/notice` 的 `message`（`must_render`），本页只渲染不拼；
 *   - 自检走 `POST /api/model/ping`，与 `/api/chat` 共用服务端端点校验；
 *   - R-E：只用 `core/dom.js`；R-D：颜色等只取 `tokens.css`。
 */
import { el, mount, qs } from '../../core/dom.js';
import { register, parse, navigate } from '../../core/router.js';
import { get, patch, post } from '../../core/api.js';
import { emit, EVENTS } from '../../core/bus.js';
import {
  patchUiPreferences,
  readUiPreferences,
  resetUiPreferences,
  UI_PREFERENCE_DEFAULTS,
} from '../../core/ui-preferences.js';
import {
  clearCredentials,
  clearSession,
  endpoint,
  modelKey,
  setEndpoint,
  setModelKey,
  token,
  user,
} from '../../core/auth.js';
import { card, notice, statusBadge } from '../../components/index.js';

if (!document.querySelector('link[data-settings-style]')) {
  document.head.append(el('link', {
    rel: 'stylesheet',
    href: '/features/settings/styles.css',
    dataset: { settingsStyle: 'true' },
  }));
}

const LOOPBACK = /^http:\/\/(127\.0\.0\.1|localhost)(:[0-9]{1,5})?(\/[^\s]*)?$/;
const SETTINGS_TABS = Object.freeze([
  { id: 'appearance', label: '界面与体验' },
  { id: 'model', label: '模型连接' },
  { id: 'privacy', label: '数据与个性化' },
  { id: 'account', label: '账号与安全' },
]);

let settingsSeq = 0;

function normalizeSettingsTab(value) {
  if (value === 'notice') return 'privacy';
  return SETTINGS_TABS.some((tab) => tab.id === value) ? value : 'appearance';
}

function field(id, label, control, hint, extraClass = '') {
  return el('div', { class: `settings-field ${extraClass}`.trim() }, [
    el('label', { class: 'settings-field__label', for: id, text: label }),
    control,
    hint
      ? (hint instanceof Node ? hint : el('p', { class: 'settings-field__hint', text: hint }))
      : null,
  ].filter(Boolean));
}

function input(id, type, value = '') {
  return el('input', {
    class: 'settings-field__input',
    id,
    name: id,
    type,
    value,
    autocomplete: type === 'password' ? 'off' : 'off',
  });
}

function statusBox() {
  return el('div', { class: 'settings-status', role: 'status', 'aria-live': 'polite' });
}

function showStatus(box, message, tone = 'info') {
  mount(box, notice({ message, tone }));
}

function buildGate(main, message) {
  mount(main, el('section', { class: 'page settings-page' }, [
    el('header', { class: 'page__header' }, [
      el('div', { class: 'page__titles' }, [
        el('h1', { class: 'page__title', text: '设置' }),
        el('p', { class: 'page__subtitle', text: '模型端点与凭据 · 外传告知' }),
      ]),
    ]),
    card({
      title: '需要登录',
      body: el('div', { class: 'settings-body' }, [
        notice({ message, tone: 'warn' }),
        el('a', { class: 'button button--primary', href: '#/login', text: '去登录' }),
      ]),
    }),
  ]));
}

function visualizationPreferenceCard(preferences, box) {
  const status = statusBox()
  const allowed = el('input', {
    id: 'settings-personal-visualizations', type: 'checkbox',
    checked: Boolean(preferences?.allow_personal_visualization_recall),
  })
  allowed.addEventListener('change', async () => {
    allowed.disabled = true
    try {
      const next = await patch('/api/me/preferences', {
        allow_personal_visualization_recall: allowed.checked,
      })
      allowed.checked = Boolean(next.allow_personal_visualization_recall)
      showStatus(status, allowed.checked
        ? '已允许学习助手自动检索你的可视化资产。'
        : '已关闭学习助手对个人可视化资产的自动检索。', 'success')
    } catch (error) {
      allowed.checked = !allowed.checked
      showStatus(status, `保存个人可视化设置失败：${error?.message || '未知错误'}`, 'danger')
    } finally {
      allowed.disabled = false
    }
  })
  return card({
    title: '个人可视化与助手',
    body: el('div', { class: 'settings-body' }, [
      el('label', { class: 'settings-check', for: 'settings-personal-visualizations' }, [allowed,
        el('span', { text: '允许学习助手检索我的可视化资产' })]),
      el('p', { class: 'settings-field__hint', text: '默认关闭。关闭后仍可在“概率可视化”页面查看、调参和删除个人资产；不会自动开放给模型。用户主动从资产页带入时，可作为当前会话的单次授权。' }),
      status,
    ]),
  })
}

function uiPreferenceCard() {
  let preferences = readUiPreferences();
  const update = (patch) => { preferences = patchUiPreferences(preferences, patch); };
  const fontScale = el('input', {
    class: 'settings-range', type: 'range', min: '0.9', max: '1.2', step: '0.01', value: String(preferences.fontScale),
    'aria-label': '页面字号',
  });
  const fontOutput = el('output', { class: 'settings-range__output', text: `${Math.round(preferences.fontScale * 100)}%` });
  const sidebarWidth = el('input', {
    class: 'settings-range', type: 'range', min: '200', max: '320', step: '8', value: String(preferences.sidebarWidth),
    'aria-label': '左侧导航宽度',
  });
  const sidebarOutput = el('output', { class: 'settings-range__output', text: `${preferences.sidebarWidth} px` });
  const panelWidth = el('input', {
    class: 'settings-range', type: 'range', min: '320', max: '520', step: '16', value: String(preferences.assistantPanelWidth),
    'aria-label': '学习助手右栏宽度',
  });
  const panelOutput = el('output', { class: 'settings-range__output', text: `${preferences.assistantPanelWidth} px` });
  const showReasoning = el('input', {
    id: 'settings-show-reasoning',
    type: 'checkbox',
    checked: Boolean(preferences.showReasoning),
  });
  showReasoning.addEventListener('change', () => {
    update({ showReasoning: showReasoning.checked });
  });
  const weightButtons = [400, 500].map((weight) => el('button', {
    class: 'settings-segment__button', type: 'button', text: weight === 400 ? '标准' : '稍粗',
    'aria-pressed': String(preferences.fontWeight === weight),
    onclick: (clickEvent) => {
      preferences = patchUiPreferences(preferences, { fontWeight: weight });
      for (const button of weightButtons) button.setAttribute('aria-pressed', String(button === clickEvent.currentTarget));
    },
  }));
  fontScale.addEventListener('input', () => {
    fontOutput.textContent = `${Math.round(Number(fontScale.value) * 100)}%`;
    update({ fontScale: Number(fontScale.value) });
  });
  sidebarWidth.addEventListener('input', () => {
    sidebarOutput.textContent = `${sidebarWidth.value} px`;
    update({ sidebarWidth: Number(sidebarWidth.value) });
  });
  panelWidth.addEventListener('input', () => {
    panelOutput.textContent = `${panelWidth.value} px`;
    update({ assistantPanelWidth: Number(panelWidth.value) });
  });
  const reset = el('button', {
    class: 'button button--ghost', type: 'button', text: '恢复界面默认值',
    onclick: () => {
      preferences = resetUiPreferences();
      fontScale.value = String(UI_PREFERENCE_DEFAULTS.fontScale);
      fontOutput.textContent = '100%';
      sidebarWidth.value = String(UI_PREFERENCE_DEFAULTS.sidebarWidth);
      sidebarOutput.textContent = `${UI_PREFERENCE_DEFAULTS.sidebarWidth} px`;
      panelWidth.value = String(UI_PREFERENCE_DEFAULTS.assistantPanelWidth);
      panelOutput.textContent = `${UI_PREFERENCE_DEFAULTS.assistantPanelWidth} px`;
      showReasoning.checked = UI_PREFERENCE_DEFAULTS.showReasoning;
      for (const button of weightButtons) button.setAttribute('aria-pressed', String(button.textContent === '标准'));
    },
  });
  return card({
    title: '界面与体验',
    description: '这些偏好仅保存在当前浏览器，不会写入学习画像。',
    body: el('div', { class: 'settings-ui-grid' }, [
      el('label', { class: 'settings-range-field' }, [
        el('span', { class: 'settings-range-label' }, ['页面字号 · ', fontOutput]),
        fontScale,
      ]),
      el('div', { class: 'settings-field' }, [
        el('span', { class: 'settings-field__label', text: '内容字重' }),
        el('div', { class: 'settings-segment', role: 'group', 'aria-label': '内容字重' }, weightButtons),
      ]),
      el('label', { class: 'settings-range-field' }, [
        el('span', { class: 'settings-range-label' }, ['左侧导航宽度 · ', sidebarOutput]),
        sidebarWidth,
      ]),
      el('label', { class: 'settings-range-field' }, [
        el('span', { class: 'settings-range-label' }, ['学习助手右栏宽度 · ', panelOutput]),
        panelWidth,
      ]),
      el('div', { class: 'settings-field settings-ui-grid__wide' }, [
        el('label', { class: 'settings-check', for: 'settings-show-reasoning' }, [
          showReasoning,
          el('span', { text: '显示模型思考过程' }),
        ]),
        el('p', { class: 'settings-field__hint', text: '关闭时只显示“正在思考…”状态，不显示、不传输具体思考内容；开启后推理中固定显示 2 行滚动，推理结束自动折叠为 1 行。' }),
      ]),
      el('div', { class: 'settings-actions' }, [reset]),
    ]),
  });
}

function accountInfoCard() {
  const current = user();
  const displayName = current?.display_name || current?.username || '课程用户';
  const roleLabel = current?.role === 'admin' ? '管理员' : '学生';
  return card({
    title: '账号信息',
    badges: [statusBadge({ label: roleLabel, tone: 'muted' })],
    description: '账号身份来自当前登录会话，不在此处修改显示名称。',
    body: el('dl', { class: 'settings-account' }, [
      el('div', {}, [el('dt', { text: '显示名称' }), el('dd', { text: displayName })]),
      el('div', {}, [el('dt', { text: '登录账号' }), el('dd', { text: current?.username || '暂不可用' })]),
      el('div', {}, [el('dt', { text: '账号角色' }), el('dd', { text: roleLabel })]),
    ]),
  });
}

function buildPage(main, providers, current, noticeStatus, preferences, box, route, providerError = '') {
  const providerSelect = el('select', { class: 'settings-field__input', id: 'settings-provider' },
    providers.map((item) => el('option', {
      value: item.provider,
      text: item.label,
      selected: current?.provider === item.provider,
    })));
  if (!providers.length) {
    const savedProvider = String(current?.provider || '')
    providerSelect.append(el('option', {
      value: savedProvider,
      text: savedProvider ? `${savedProvider}（供应商清单暂不可用）` : '供应商清单暂不可用',
      selected: true,
    }))
  } else if (!current?.provider) providerSelect.value = providers[0].provider;

  const providerHint = el('p', { class: 'settings-field__hint' });
  const defaultOf = (id) => providers.find((item) => item.provider === id)?.default_base_url ?? '';
  const initialProvider = providerSelect.value;
  let autoUrl = current?.base_url ?? defaultOf(initialProvider);
  const contextWindowInput = input('settings-context-window', 'number', String(current?.context_window ?? 131072))
  contextWindowInput.min = '4096'
  contextWindowInput.max = '1048576'
  contextWindowInput.step = '1024'
  const modelInput = input('settings-model', 'text', current?.model ?? '');
  const urlInput = input('settings-base-url', 'url', autoUrl);
  const keyInput = input('settings-model-key', 'password');
  keyInput.placeholder = modelKey() ? '已保存；留空表示不修改' : '粘贴你的 API Key';
  const loopback = el('input', {
    id: 'settings-loopback',
    type: 'checkbox',
    checked: LOOPBACK.test(current?.base_url ?? ''),
  });
  const save = el('button', { class: 'button button--primary', type: 'submit', text: '保存配置' });
  const ping = el('button', { class: 'button', type: 'button', text: '保存并自检' });
  const clear = el('button', { class: 'button', type: 'button', text: '清除已保存凭据' });
  if (!providers.length) {
    providerSelect.disabled = true
    modelInput.disabled = true
    urlInput.disabled = true
    keyInput.disabled = true
    contextWindowInput.disabled = true
    loopback.disabled = true
    save.disabled = true
    ping.disabled = true
  }
  const oldPw = input('settings-old-pw', 'password');
  const newPw = input('settings-new-pw', 'password');
  const confirmPw = input('settings-confirm-pw', 'password');
  const changePw = el('button', { class: 'button button--primary', type: 'submit', text: '修改密码' });
  const securityBox = statusBox();
  const endpointUnverified = () => showStatus(
    box,
    '端点仍未验证。点击“保存并自检”后会显示服务器返回的可操作结果。',
    'warn',
  );
  if (providers.length && !providerError) endpointUnverified();

  function syncProviderHint() {
    const selected = providers.find((item) => item.provider === providerSelect.value);
    providerHint.textContent = selected
      ? `${selected.requires_key ? '该供应商需要 Key' : '该端点可不需要 Key'}${selected.default_base_url ? ` · 默认地址 ${selected.default_base_url}` : ''}`
      : '';
  }
  syncProviderHint();

  providerSelect.addEventListener('change', () => {
    const next = defaultOf(providerSelect.value);
    if (!urlInput.value || urlInput.value === autoUrl) urlInput.value = next;
    autoUrl = next;
    syncProviderHint();
  });

  function collect() {
    const provider = providerSelect.value;
    const model = modelInput.value.trim();
    const baseUrl = urlInput.value.trim()
    const contextWindowText = contextWindowInput.value.trim()
    const contextWindow = contextWindowText ? Number(contextWindowText) : null;
    if (!provider || !model || !baseUrl) throw new Error('供应商、模型名与端点地址都必须填写。');
    if (contextWindow !== null && (!Number.isInteger(contextWindow) || contextWindow < 4096 || contextWindow > 1048576)) {
      throw new Error('上下文窗口必须是 4096 到 1048576 之间的整数。')
    }
    if (!/^https:\/\//.test(baseUrl) && !(loopback.checked && LOOPBACK.test(baseUrl))) {
      throw new Error('非本机端点必须使用 https；本机端点需勾选"允许本机端点"并使用 127.0.0.1 或 localhost 的地址。');
    }
    return { provider, model, base_url: baseUrl, ...(contextWindow !== null ? { context_window: contextWindow } : {}) };
  }

  function persist() {
    const config = collect();
    setEndpoint(config);
    const typed = keyInput.value;
    if (typed) {
      setModelKey(typed);
      keyInput.value = '';
      keyInput.placeholder = '已保存；留空表示不修改';
    }
    const selected = providers.find((item) => item.provider === config.provider);
    if (!modelKey() && selected?.requires_key) {
      showStatus(box, '端点已保存，但还没有保存 Key —— 自检与答疑都会返回 model_key_missing。', 'warn');
      return false;
    }
    showStatus(box, '配置已保存到本机浏览器，但端点仍未验证。点击“保存并自检”获取结果。', 'warn');
    return true;
  }

  const form = el('form', { class: 'settings-form settings-form--model' }, [
    field('settings-provider', '供应商', providerSelect, providerHint),
    field('settings-model', '模型名', modelInput, '例如 deepseek-chat；会拼进上游请求体。'),
    field('settings-context-window', '上下文窗口', contextWindowInput, '可选，默认 128K；仅用于本地预算，不会发送给模型。'),
    field('settings-base-url', '端点地址', urlInput, '远程端点必须 https；本机端点仅单机部署可用。', 'settings-form__wide'),
    el('label', { class: 'settings-check settings-form__wide', for: 'settings-loopback' }, [
      loopback,
      el('span', { text: '允许本机端点（仅 PROBCREW_DEPLOYMENT=single 时服务端放行）' }),
    ]),
    field('settings-model-key', '模型凭据（X-Model-Key）', keyInput, '只保存在本机浏览器，随请求头发送；不落库、不进日志。', 'settings-form__wide'),
    box,
    el('div', { class: 'settings-actions settings-form__wide' }, [save, ping, clear]),
  ]);

  for (const control of [providerSelect, modelInput, contextWindowInput, urlInput, keyInput, loopback]) {
    control.addEventListener(control.type === 'checkbox' || control.tagName === 'SELECT' ? 'change' : 'input', () => {
      if (!providers.length || providerError) return;
      endpointUnverified();
    });
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    try { persist(); } catch (error) { showStatus(box, error.message, 'danger'); }
  });

  ping.addEventListener('click', async () => {
    let ok = false;
    try { ok = persist(); } catch (error) { showStatus(box, error.message, 'danger'); return; }
    if (!ok) return;
    ping.disabled = true;
    try {
      const result = await post('/api/model/ping', endpoint(), { modelKey: true });
      if (result?.ok) {
        showStatus(box, `自检通过：${Math.round(result.latency_ms)} ms。`, 'success');
      } else {
        showStatus(box, result?.message || '自检未通过：端点没有返回可用回答。', 'danger');
      }
    } catch (error) {
      showStatus(box, `自检失败：${error?.message || '未知错误'}`, 'danger');
    } finally {
      ping.disabled = false;
    }
  });

  clear.addEventListener('click', () => {
    clearCredentials();
    keyInput.value = '';
    keyInput.placeholder = '粘贴你的 API Key';
    showStatus(box, '已清除本机保存的模型凭据。', 'info');
  });

  const securityForm = el('form', { class: 'settings-form' }, [
    field('settings-old-pw', '当前密码', oldPw, ''),
    field('settings-new-pw', '新密码', newPw, '1–72 个字符；修改后所有设备都需要重新登录。'),
    field('settings-confirm-pw', '确认新密码', confirmPw, ''),
    el('div', { class: 'settings-actions' }, [changePw]),
  ]);
  securityForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!oldPw.value || !newPw.value) {
      showStatus(securityBox, '当前密码与新密码都必须填写。', 'warn');
      return;
    }
    if (newPw.value !== confirmPw.value) {
      showStatus(securityBox, '两次输入的新密码不一致。', 'danger');
      return;
    }
    changePw.disabled = true;
    try {
      await post('/api/auth/password', {
        old_password: oldPw.value,
        new_password: newPw.value,
      });
      // 改密成功 ⇒ 服务端撤销该用户全部令牌（含本次）⇒ 必须重新登录。
      clearCredentials();
      clearSession();
      window.addEventListener('hashchange', () => {
        emit(EVENTS.NOTICE, { message: '密码已修改，请用新密码重新登录。', tone: 'success' });
      }, { once: true });
      navigate('#/login');
    } catch (error) {
      const message = error?.code === 'bad_credentials'
        ? '当前密码不正确。'
        : `修改失败：${error?.message || '未知错误'}`;
      showStatus(securityBox, message, 'danger');
    } finally {
      changePw.disabled = false;
    }
  });

  const egress = noticeStatus?.egress === 'remote'
    ? `远程（${noticeStatus.provider || '未知供应商'} / ${noticeStatus.model || '未知模型'}）`
    : noticeStatus?.egress === 'loopback' ? '本机端点（不发往第三方）' : '尚无问答记录';

  const noticeBox = el('div', { class: 'settings-notice' });
  const ack = el('button', { class: 'button', type: 'button', text: '我已知悉' });
  ack.disabled = !noticeStatus?.ask;
  ack.addEventListener('click', async () => {
    ack.disabled = true;
    try {
      const next = await post('/api/me/notice', { ack: true });
      mount(noticeBox, notice({ message: next.message, tone: 'info' }));
      ack.disabled = true;
      showStatus(box, '已记录告知确认。', 'success');
    } catch (error) {
      ack.disabled = false;
      showStatus(box, `告知确认失败：${error?.message || '未知错误'}`, 'danger');
    }
  });
  mount(noticeBox, notice({
    message: noticeStatus?.message || '告知状态暂不可用。',
    tone: noticeStatus?.egress === 'remote' ? 'warn' : 'info',
  }));

  const noticeCard = card({
    title: '数据去向与告知',
    body: el('div', { class: 'settings-body' }, [
      el('p', { class: 'settings-meta' }, [
        el('span', { class: 'settings-meta__label', text: '最近一次实际去向：' }),
        el('strong', { text: egress }),
      ]),
      el('p', { class: 'settings-meta' }, [
        el('span', { class: 'settings-meta__label', text: '载荷范围：' }),
        el('span', { text: (noticeStatus?.payload_fields || []).join('、') || '—' }),
      ]),
      noticeBox,
      el('div', { class: 'settings-actions' }, [ack]),
      el('p', { class: 'settings-field__hint', text: '告知确认是每账号一次；未确认时切页也会继续提示。' }),
    ]),
  });
  noticeCard.dataset.settingsCard = 'notice';

  const panels = {
    appearance: el('div', { class: 'settings-panel-stack' }, [uiPreferenceCard()]),
    model: el('div', { class: 'settings-panel-stack' }, [
      card({
        title: '模型连接',
        description: '配置学习助手使用的端点。模型凭据只保存在当前浏览器。',
        body: el('div', { class: 'settings-body' }, [
          providerError || !providers.length
            ? notice({
              message: `模型供应商清单暂不可用，其他设置仍可正常使用。${providerError ? `原因：${providerError}` : ''}`,
              tone: 'danger',
            })
            : null,
          form,
        ].filter(Boolean)),
      }),
    ]),
    privacy: el('div', { class: 'settings-panel-stack' }, [noticeCard, visualizationPreferenceCard(preferences, box)]),
    account: el('div', { class: 'settings-panel-stack' }, [
      accountInfoCard(),
      card({
        title: '账号安全',
        description: '修改密码会撤销所有设备上的登录令牌，需要重新登录。',
        body: el('div', { class: 'settings-body' }, [
          notice({ message: '这是安全操作，修改完成后当前会话也会退出。', tone: 'info' }),
          securityForm,
          securityBox,
        ]),
      }),
    ]),
  }
  for (const [id, panel] of Object.entries(panels)) {
    panel.id = `settings-panel-${id}`
    panel.className = 'settings-panel settings-panel-stack'
    panel.setAttribute('role', 'tabpanel')
    panel.setAttribute('aria-labelledby', `settings-tab-${id}`)
  }

  const tabButtons = SETTINGS_TABS.map((tab) => el('button', {
    class: 'settings-tab', type: 'button', role: 'tab', id: `settings-tab-${tab.id}`,
    'aria-controls': `settings-panel-${tab.id}`, 'aria-selected': 'false', text: tab.label,
  }))
  const activateTab = (value, { push = false } = {}) => {
    const active = normalizeSettingsTab(value)
    for (const button of tabButtons) {
      const selected = button.id === `settings-tab-${active}`
      button.setAttribute('aria-selected', String(selected))
      button.tabIndex = selected ? 0 : -1
    }
    for (const [id, panel] of Object.entries(panels)) panel.hidden = id !== active
    page.dataset.settingsTab = active
    if (push) window.history.pushState(null, '', `#/settings?tab=${active}`)
    main.scrollTo({ top: 0, behavior: 'auto' })
  }
  for (const button of tabButtons) button.addEventListener('click', () => activateTab(button.id.replace('settings-tab-', ''), { push: true }))
  const tablist = el('nav', { class: 'settings-tabbar', role: 'tablist', 'aria-label': '设置分组' }, tabButtons)
  tablist.addEventListener('keydown', (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const current = tabButtons.findIndex((button) => button.getAttribute('aria-selected') === 'true')
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? tabButtons.length - 1
        : event.key === 'ArrowRight' ? (current + 1) % tabButtons.length
          : (current - 1 + tabButtons.length) % tabButtons.length
    tabButtons[next].focus()
    tabButtons[next].click()
  })

  const page = el('section', { class: 'page settings-page', dataset: { block: 'settings' } }, [
    el('div', { class: 'settings-sticky app-sticky-head' }, [
      el('header', { class: 'settings-page-head' }, [
        el('h1', { class: 'settings-page-title', text: '设置' }),
        el('p', { class: 'settings-page-description', text: '调整学习空间、模型连接与账号安全；界面偏好仅保存在当前浏览器。' }),
      ]),
      tablist,
    ]),
    el('div', { class: 'settings-panels' }, Object.values(panels)),
  ])
  activateTab(route.query?.tab)
  mount(main, page)
}

export async function renderSettings(route = parse()) {
  const main = qs('#app-main');
  if (!main) return;
  const seq = ++settingsSeq;
  if (!token()) {
    buildGate(main, '设置模型端点与凭据需要先登录。');
    return;
  }
  const box = statusBox();
  try {
    const [providerResult, noticeStatus, preferences] = await Promise.all([
      get('/api/model/providers', { silent: true }).then((body) => ({
        providers: Array.isArray(body?.providers) ? body.providers : [],
        error: '',
      })).catch((error) => ({
        providers: [],
        error: error?.message || '读取失败',
      })),
      get('/api/me/notice', { silent: true }).catch(() => null),
      get('/api/me/preferences', { silent: true }).catch(() => null),
    ]);
    if (seq !== settingsSeq) return;
    buildPage(main, providerResult.providers, endpoint(), noticeStatus, preferences, box, route, providerResult.error);
  } catch (error) {
    if (seq !== settingsSeq) return;
    mount(main, el('section', { class: 'page settings-page' }, [
      el('header', { class: 'page__header' }, [
        el('div', { class: 'page__titles' }, [
          el('h1', { class: 'page__title', text: '设置' }),
          el('p', { class: 'page__subtitle', text: '模型端点与凭据 · 外传告知' }),
        ]),
      ]),
      notice({ message: `设置页读取失败：${error?.message || '未知错误'}`, tone: 'danger' }),
    ]));
  }
}

register('#/settings', renderSettings);
