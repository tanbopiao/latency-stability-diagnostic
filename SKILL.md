---
name: latency-stability-diagnostic
description: 对智能体项目做时延与稳定性体检：超时、重试、并发控制与指标暴露。
---

# 时延稳定体检（Latency & Stability Diagnostic）

当用户要检查项目的超时/重试/并发处理是否健壮时使用。只读扫描。

## 用法

```bash
python3 latency_diagnose.py <project_dir> [--json]
```

## 输出说明

生成报告目录下的 Markdown 与 JSON 报告；findings 带稳定编号与整改建议。
