# 报告与整合咨询文档静态视觉模板目录（`backend/app/templates/`）

## 跨成员协作交接约定（第 14–15 轮分工）

1. **视觉模板提供方（成员 C，Day 7–8 交付）**：
   - `standard_report.html`：像素级覆盖《核保结论报告模版.pdf》全部 17 项主表字段 + 4 列核保规则详情表，并补充对话问答摘要、核心风险点红黄绿标注与补充资料建议。
   - `integrated_doc.html`：面向客户/销售代理人的整合咨询文档模板，支持按需显隐【预核保参考结论】【疾病医学科普（含来源链接与更新时间）】【五分类所需补充资料清单】以及底部【销售人员电子名片（含微信二维码）】。

2. **数据绑定契约（统一读取 `docs/contracts/samples/03_case_report_snapshot.json`）**：
   - 模板采用标准 Jinja2 占位语法（如 `{{ case.case_id }}`、`{{ case.conclusion }}`、`{% for rule in case.hit_rules %}`），字段名严格与 `03_case_report_snapshot.json` 一致。

3. **后端渲染服务方（成员 B，`backend/app/reports/`）**：
   - 读取 SQLite `underwriting_cases` 快照与 `agent_cards` 电子名片，注入上述两套 HTML 模板，通过 Playwright / WeasyPrint 输出标准 A4 PDF 或移动端高清分享长图（PNG）。
