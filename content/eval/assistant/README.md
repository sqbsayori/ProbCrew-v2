# Agent 模式分层测评集（D3-B）

B6.7 之后 legacy 将被 Agent 模式全面替代，本目录只服务于 **Agent 模式** 的测试与微调，不再为 legacy 图补规则。

## 文件

| 文件 | 作用 |
|---|---|
| `cases.json` | 48 条消息级测评用例（全部 `contract`；无遗留 `target` 差距），覆盖 5 层能力 |
| `scripts/assistant_eval.py` | 离线规则评测 + `--live` 在线 Agent SSE 评测运行器 |
| `scripts/assistant_latency_probe.py` | 在线 SSE 分阶段延迟探针：规划、工具、首字、流式正文、校验收口 |
| `backend/tests/test_assistant_eval.py` | 测评集结构、离线基线与在线判分逻辑的回归 |
| `backend/tests/test_assistant_latency_probe.py` | 延迟探针阶段拆分、无正文报告与本地 SSE 采集回归 |

## 五层能力

| 类别 | 含义 | 典型例子 |
|---|---|---|
| `normal_chat` | 正常交流：寒暄、身份、能力说明、闲聊、告别 | 你好 / 介绍一下你自己 / 谢谢 |
| `tool_call` | 明确调用工具：课程证据、学情、计划、案例、可视化、检查题 | 贝叶斯公式解决什么问题 / 我目前哪里薄弱 |
| `mixed` | 一条消息里显式组合多个任务 | 泊松分布可视化并查看我的薄弱点 |
| `colloquial_mixed` | 口语化、含同义替换或隐含并列的混合任务 | 我最近概率老是丢分，帮我看看哪不行，再找点能练的 |
| `hidden_semantics` | 隐藏语义：不直接说工具或知识点，要用上下文/常识推断 | 那个画图的东西在哪看 / 上次那个病患筛查的例子我还想再看一遍 |

## 用例字段

- `rule`：离线规则提示与确定性 Adapter 期望（`detect_intent_candidates` / `DeterministicPlannerAdapter`）；`needs_planner` 只是规则不确定性指标，不参与运行时控制。
  - `primary_intent`（可为 `null` 表示不约束）、`required_intents`、`needs_planner`、`tools`、`tools_mode=exact|contains`。
- `live`：在线 Agent 运行期望。
  - `accept_intents`、`must_call_tools`、`must_not_call_tools`、`accept_status`、`min_answer_chars`、`require_verification`。
- `tier`：
  - `contract`：当前规则基线必须通过，作为回归门禁；
  - `target`：目标行为，当前是差距（GAP），用于驱动优化；关闭后把用例升为 `contract`。
  - 2026-12-16 规划节点 Phase 1 后：48 条全部 `contract`；原 target 15 条已升层，`hid_09` 的无模型规则缺口补齐后也升为 `contract`。

## 运行

离线（不触网，CI 可跑）：

```powershell
python scripts/assistant_eval.py                 # contract 失败返回 1；target 差距只展示
python scripts/assistant_eval.py --strict        # target 有差距也返回 1
python scripts/assistant_eval.py --json-out output/assistant-eval.json
```

在线（对运行中的 Agent 模式正式服务逐条跑 `/api/assistant/turn`，需要用户 token 与模型 Key）：

```powershell
$env:PROBCREW_EVAL_USERNAME = 'your-user'
$env:PROBCREW_EVAL_PASSWORD = 'your-password'
$env:PROBCREW_EVAL_MODEL_KEY = 'your-model-key'
python scripts/assistant_eval.py --live `
  --base-url http://127.0.0.1:8000 `
  --provider deepseek --model deepseek-chat `
  --endpoint-base-url https://api.deepseek.com/v1 `
  --json-out output/assistant-eval-live.json
```

报告只包含 `case_id`、类别、判定、实际意图/工具名、`plans` / `replanned`、`artifacts` / `visible_resource_cards`、状态与延迟；不回显回答正文与凭据。

## 延迟分阶段诊断

总耗时超过 8 秒时，需要先区分规划模型、工具执行和成文流式输出各占多少。复用上面的在线环境变量后运行：

```powershell
python scripts/assistant_latency_probe.py `
  --provider deepseek --model deepseek-flash `
  --endpoint-base-url https://api.deepseek.com/v1 `
  --json-out output/assistant-latency-probe.json
```

默认运行 12 条代表性用例，覆盖五类任务、0–3 个工具以及存在重规划的场景；可显式指定：

```powershell
python scripts/assistant_latency_probe.py --all
python scripts/assistant_latency_probe.py --category colloquial_mixed
python scripts/assistant_latency_probe.py --case-id col_05 --case-id hid_01
```

报告包含以下阶段（单位毫秒）：`connect_ms`、`planning_ms`、`tool_wall_ms`、`tool_server_ms`、`compose_ttft_ms`、`compose_stream_ms`、`post_stream_ms`、`other_ms`，同时记录 `answer_chars`、`plans`、`replanned`、工具名、状态与本地 P90。报告不包含回答正文、登录 Token 或模型 Key。
