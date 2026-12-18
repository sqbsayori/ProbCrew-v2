# ProbCrew B3 设计预览

这两个页面只用于确认视觉和交互，不属于正式产品路由：

- `components.html`：组件、反馈状态、公式、图表和 Agent 基础件。
- `shell.html`：顶栏、头像菜单、可调侧栏和课程首页单栏布局。
- `journey.html`：直接复制正式系统外壳与学习助手 DOM/样式，用于评审 B7 Course Journey UI；只增加 Journey 相关候选样式与静态交互。

`shell.html` 还提供独立个人主页、主区设置页和单栏 Agent 预览。900px 以下左侧导航自动改为抽屉，不占用主内容宽度。应用外壳固定为视口高度，顶栏不进入滚动区；首页、个人主页和设置使用全高主区滚动，学习助手使用全高双栏滚动，滚动条统一贴右并在顶栏下方延伸到底部。

设置只从头像菜单进入；侧栏不重复提供“设置”一级导航。个人主页只保留账号与学习概览，设置内容与其分离。设置页按“界面与体验 / 模型连接 / 数据与个性化 / 账号与安全”四组 Tab 展示，支持方向键、Home、End 切换。页面阐述栏不使用胶囊，加粗“设置”作为页面名；页面名、说明和 Tab 作为同一固定区域吸顶，左右边界与内容卡一致。会话历史在真实摘要持久化完成前不显示空壳入口。清除模型凭据使用共享 Modal，不调用浏览器原生确认框。

学习助手中的 RAG、案例和可视化摘要卡保持在内嵌回答中；打开完整内容时使用右侧工作栏。1280px 及以上主区与右栏并排，更窄时右栏覆盖显示。右栏默认 400px，可拖拽或使用方向键调整到 320–520px。

桌面右栏与主对话共用页面底色，只用一条分隔线划分，不再使用独立卡片外壳。用户消息按内容自适应宽度，短消息不再铺满对话区；对话与右栏滚动条统一为透明轨道和浅蓝灰滑块。

学习助手和右侧内容均使用整列滚动：页面阐述栏不再使用胶囊，加粗“学习助手”作为页面名；聊天记录使用从顶栏下沿延伸到底部的全高滚动容器，页面名与输入框作为固定浮层覆盖其上，聊天内容通过动态上下安全间距避免被遮挡。主对话与右栏滚动条贴右。左侧导航开关位于顶栏项目名右侧；移动抽屉的背景延伸至视口底部。

内容卡统一采用“标题左上、状态胶囊右上、灰色说明中部缩进、操作按钮左下”的结构；课程进度卡的进度条贴合卡片底边。优先复习、最近活动和个人主页学习概览复用同一结构。

字号、字重、左侧导航宽度、折叠状态和右栏宽度保存到 `probc v2.preview.preferences.v1`。components.html 与 shell.html 共用该状态；settings 页面可恢复全部默认值。

启动本地服务后直接访问：

```text
/preview/components.html
/preview/shell.html
```

约束：

- 不登录、不请求后端；只写预览偏好的 localStorage，不读写真实学习数据。
- 不修改正式 `frontend/index.html` 和 `features/` 路由。
- 设计确认后，再将令牌与共享组件迁入正式前端。
- 会话历史仍然是静态摘要；从历史继续时创建继承摘要的新会话，不保存完整聊天或真实用户数据。
- “新对话”清空当前活动会话，但保留已结束摘要。
- 事件 Toast 不提供关闭按钮，信息/成功/警告/危险分别在 1.5/2/3/4 秒后自动消失。

2026-12-05：B3 已迁入正式 `frontend/index.html` 与 `styles/**`。预览目录继续独立维护，正式导航不链接预览；正式偏好使用 `probc v2.ui.preferences.v1`，本目录继续使用 `probc v2.preview.preferences.v1`。

2026-12-18：`components.html` 新增“学习助手过程 · 2 行滚动思考”候选，用于确认思考和工具并列时的过程展示：进行中固定 2 行滚动，推理结束后自动折叠为 1 行，支持重新播放和手动展开/收起。该候选已于 2026-12-18 迁入正式学习助手：正式设置页提供显示开关，默认隐藏，隐藏模式只显示“正在思考…”状态，不传输思考正文；预览页作为视觉基线保留。

2026-12-07：`components.html` 新增“统一基础组件”和“统一教学交互”两组候选，类名统一使用 `ui-*`。候选已完成正式迁移，预览页继续作为视觉基线。正式实现位于 `frontend/components/index.js`、`frontend/styles/components.css` 和 `frontend/styles/pages.css`。候选范围：

- 基础件：`ui-badge`、`ui-resource-card`、`ui-field`、`ui-input`、`ui-parameter`、`ui-feedback`、`ui-formula`。资源卡不显示类型胶囊与辅助小字；标题左上、知识点胶囊右上、灰色简述居中、主操作左下。
- 教学交互：`ui-choice`、`ui-step-progress`、`ui-chart`、`ui-tree`。
- 单选组支持方向键、Home、End；参数滑块实时更新输出；所有候选样式只使用 `preview/styles/tokens.css` 中的色板。

## Journey 预览页（B7 候选）

访问：

```text
/preview/journey.html
```

该页面不使用 `shell.html` 的 `pv-*` 模拟外壳，而是直接复用正式系统：

- 正式 `app-shell`、`app-sidebar`（含侧栏品牌、折叠按钮和底部账号）和 `app-main` DOM；不再使用顶部栏
- 正式 `styles/tokens.css`、`styles/app.css`、`styles/components.css`、`styles/pages.css`
- 正式 `features/assistant/styles.css`
- 正式学习助手的 `assistant-page`、`assistant-workspace`、`assistant-thread`、`assistant-composer` 和右侧资源工作区结构
- 正式组件 `agentMessage`、`assistantArtifactList`、`formulaSurface`、`choiceGroup`、`feedbackPanel`、`parameterControl`、`miniBarChart`

Journey 候选样式只在 `styles/journey.css` 中新增，颜色、间距和圆角全部来自正式 `tokens.css`。

当前可直接操作验证：

- 结束当前路径 → 空白目标输入态
- 生成学习路径 → 总览到概念步骤
- `我已理解 → 下一步建议` → 人工确认卡片
- 可视化实验 → 右栏参数图和资源 tabs
- 理解检查 → 确定性反馈、错误补救与完成总结
- 桌面、900px 以下和 640px 以下的路径条折叠布局

本页面不调用后端，不写入真实学习数据。