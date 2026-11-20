# 第四阶段 D1 RAG 验收记录

- 日期：2026-11-21
- 工作树：`C:\Users\lyh\Desktop\prob-v2-stage4`
- 分支：`codex/stage4-rag-plan`

## 1. 数据评估

来源：`https://github.com/ayhe123/probabilityTheory-lecturenote`

- 固定提交：`e5b7e1047970c290256fdea2957a278aad89ef7f`
- 许可：`CC-BY-4.0`，在项目语料白名单内
- 主体：单份 LaTeX 讲义，7 章笔记 + 7 章习题/答案
- 规模：约 15 万字节；110 个公式环境、29 个定理/定义环境、95 道习题
- 使用范围：讲义全部章节；排除 `simulation` 代码
- 运行期输出：75 个带 `cite_id`、来源 URL、章节、许可和 revision 的 Markdown chunk

该数据适合 D1 的结构化检索、引用与拒答演示。局限是它并非当前项目 DAG 的逐节点配套教材，部分统计/随机过程主题没有覆盖；这些应通过 D2 向量检索或补充语料处理。

## 2. 运行命令

```text
python scripts/ingest_lecturenote.py --source <lecturenote-repo> --revision e5b7e1047970c290256fdea2957a278aad89ef7f
python scripts/rag_eval.py
python -m pytest -q backend/tests
```

## 3. RAG 基线

| 指标 | 实测 | 门槛 |
|---|---:|---:|
| Recall@5 | 0.90 | ≥ 0.80 |
| MRR@10 | 0.7469 | ≥ 0.65 |
| nDCG@5 | 0.7843 | ≥ 0.75 |
| 引用 ID 合法率 | 100%（自动校验） | 100% |
| 引用 quote 支撑校验 | 100%（quote 必须逐字存在于本轮证据） | 100% |
| 无答案正确拒答率 | 100% | ≥ 0.90 |
| 无依据误答率 | 0% | ≤ 0.10 |
| 检索 P95 延迟 | 27.66 ms | 记录项 |

## 4. 已实现能力

- 问句噪声剥离与确定性别名：`贝叶斯公式 → Bayes 公式`、`大数定律 → 大数律`、`方差 → Var`、`协方差 → Cov`。
- 查询词元覆盖率门限，避免 `傅里叶变换` 仅因共享“变换”而误命中。
- Top-3 完整证据正文进入模型提示词。
- 模型输出 `cite_id + quote`，程序校验引用来自本轮证据且 quote 逐字存在。
- 前端显示检索命中数与课程来源卡片。

## 5. 尚未覆盖

- 当前语料不等于项目 DAG 的完整教材：部分统计、随机过程章节需要后续补充。
- D1 仍使用词法检索与规则别名；更广泛的同义表达由 D2 的向量检索/查询改写解决。
- 答辩现场仍需对真实模型输出做人工语义抽样，验证“quote 支撑结论”而不只是“quote 存在”。
