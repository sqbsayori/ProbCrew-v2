# 修改记录

## 2026-12-07 19:32:17 +08:00 · 案例重置语义修正

- 修改位置：`backend/app/learning/cases.py`、`frontend/features/cases/index.js`、`contracts/case.schema.json`、`backend/tests/test_cases.py`、`frontend/tests/cases.test.js`、`docs/04-契约层说明.md`、`docs/第四阶段D3-B个性化综合学习助教计划.md`
- 修改原因：原“重置浏览”只清除浏览状态，检查题最新作答仍被恢复，导致选项、反馈和步骤完成状态在重置后继续保留。
- 修改内容：重置接口同时删除该案例的检查尝试；前端重置时取消待执行的交互保存，等待在途浏览写入结束并阻止重置期间的新写入，同时清空选项、反馈、步骤完成依据和证据状态；同步更新契约、接口说明、阶段文档和测试。
