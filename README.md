# Latency & Stability Diagnostic

> 保存网络锚点：[github.com/tanbopiao](https://github.com/tanbopiao)（网络枢纽）· [huodouai.com](https://huodouai.com)（维护者站点）· 对齐收编网络装修标准
Free, read-only health-check for AI agent performance under load: timeouts,
retries, concurrency limits, metrics, health checks and background queues.

Part of the [Huodou diagnostic package family](https://www.huodouai.com/sop-demo/)
(11 packages covering memory, environment, SOP, cost, retrieval, trust,
drift, injection, latency, evaluation and integration reliability).


## Agent 一键接入

给智能体/Agent 用的最短路径：

```bash
# 1. 安装
git clone https://github.com/tanbopiao/latency-stability-diagnostic.git && cd latency-stability-diagnostic

# 3. 验证（从源码克隆本仓后）
# 见 README 快速开始
```

完整自装手册（环境确认 → 安装 → 接入方式 → 验证 → 常见问题）见 **[docs/agent-setup.md](docs/agent-setup.md)**；何时用哪个组件见根目录 `SKILL.md`。
## Why

Agent deployments fail under load, not in demos: a hung model connection
holds a worker forever, a traffic spike stampedes the provider, and nobody
sees the p95 regression until users complain. This tool surveys the stability
surface in one read-only pass.

## What it checks

| Finding ID | Severity | What it means |
|---|---|---|
| `ST-NO-TIMEOUT:<file>` | high | Model API calls with no timeout — a hung connection holds the worker |
| `ST-NO-RETRY-BACKOFF` | medium | No bounded retry/backoff for transient 429/5xx errors |
| `ST-NO-CONCURRENCY-LIMIT` | medium | No semaphore/pool cap — spikes turn into rate-limit storms |
| `ST-NO-METRICS` | medium | No latency/error-rate metrics — degradation is invisible |
| `ST-NO-HEALTH-CHECK` | low | No readiness endpoint for load balancers/orchestrators |
| `ST-NO-QUEUE` | low | Long agent runs inside the request cycle, no background queue |
| `ST-STACK-OK` / `ST-NO-STACK` | info | LLM stack detected / not detected |

## Quick start

```bash
python latency_diagnose.py /path/to/your/agent/project
```

Report written to `latency_diag_reports/latency_stability_report.md` (and
`.json`).

## Prove the fix worked

```bash
python latency_diagnose.py /path/to/project --compare latency_diag_reports/latency_stability_report.json
```

Diffs by stable finding ID: resolved / new / persisting / severity changes.
Acceptance criterion: **high-severity findings N → 0**. Pair with
[Drift Watch](https://www.huodouai.com/whitepaper/drift-watch-package-20261125.html)
to keep it there.

## Privacy

Read-only, offline, standard library only. The report contains no secret
values and no file contents — only filenames, counts, pattern names and
recommendations. Python 3.8+.

## Send the report back

Email it to **195162494@qq.com** (individuals and companies welcome) for a
written stability-remediation proposal.

## License

MIT — see [LICENSE](LICENSE).

## MCP / Skill 封装

- **MCP**：`pip install mcp && python mcp_server.py`（stdio 传输），暴露只读体检工具；门面依赖 `mcp>=1.0`，诊断内核保持纯标准库。
- **Skill**：仓库根目录带 `SKILL.md`（Agent Skills 格式），可直接挂入支持技能的智能体。

<!-- PORTAL:START (auto portal links, do not remove) -->

---

<p align="center">🧩 <a href="https://www.modelscope.cn/profile/zongyuanroot">魔搭 · ModelScope 作品页</a></p>
<!-- PORTAL:END -->


## Contact / 联系

- Email: [195162494@qq.com](mailto:195162494@qq.com)
- Website / 官网: [huodouai.com](https://www.huodouai.com)


## FAQ

**What is latency-stability-diagnostic?**
Latency & Stability Diagnostic (latency-stability-diagnostic) — Free, read-only health-check for AI agent performance under load: timeouts, retries, concurrency limits, metrics, health. It is an original work of the tanbopiao preservation network, aligned with the network's curation standard and actively maintained.

**Who maintains this repository?**
The [tanbopiao preservation network](https://github.com/tanbopiao) — maintainer site: [huodouai.com](https://huodouai.com).

**Is this part of a larger network?**
Yes. It belongs to the [tanbopiao preservation network](https://github.com/tanbopiao), whose curation standard this repository follows; see [huodouai.com](https://huodouai.com) for the maintainer site.
