---
name: vllm-ascend-nightly-dashboard
description: >-
  TRIGGER: build, refresh, analyze, or publish the static performance dashboard for
  the four recipe-enabled vLLM-Ascend Nightly cases (Qwen3.8 A2, DeepSeek-V4-Flash
  A3-560T, Qwen3.6 A5, Qwen4 A5-PD), including Recipe-vs-SIT fallback, stage-level
  metrics, hardware/failure triage, and periodic snapshot updates; also use when
  asked to regenerate the Nightly dashboard, add a run or case, or inspect its
  results. SKIP: authoring raw recipes or SIT configs (use the
  vllm-ascend-recipe-nightly skill) and unrelated vLLM work.
---

# vLLM-Ascend Nightly 性能仪表盘

这个 skill 把 `vllm-project/vllm-ascend` 四个 recipe-enabled Nightly case 的真实
Actions 运行打包成一个可离线打开的静态仪表盘，并附上构建、刷新、校验代码：

| Case | 硬件 | 部署 |
| --- | --- | --- |
| Qwen3.8-27B-w8a8-A2 | Ascend 910B (A2) | single-node |
| DeepSeek-V4-Flash-W8A8-A3 | Ascend 910C (A3-560T) | single-node |
| qwen3.6-27B-w8a8c8-A5 | Ascend 950DT (A5) | single-node |
| Qwen4-35B-A3B-W4A8C8-A5-PD | Ascend 950DT (A5) | single-node PD (1P1D) |

## 先看哪里

- 单文件直接打开：`dashboard/dist/vllm-ascend-nightly-dashboard.html`
- 本地服务：

  ```bash
  cd dashboard
  python -m http.server 8090 --bind 127.0.0.1
  # http://127.0.0.1:8090/
  ```

- 当前快照结论与待办：`references/snapshot-2026-12-25.md`
- 页面、字段、构建命令的完整说明：`dashboard/README.md`
- 新 run 的采集、分类和提交步骤：`references/refresh-runbook.md`

## 当前快照（2026-12-25）

随仓库交付的快照为 **47 条 run、8 个日期（2026-12-18 至 2026-12-25，北京时间）**，
`demo: false`。页面把 status 分成三种颜色：绿色 Recipe 直通、黄色 Recipe 失败后
SIT 回退通过、红色失败/取消/启动异常。

- **A2 Qwen3.8**：11 条，7 绿 / 3 黄 / 1 红；12/22 Recipe 拉取 read timeout、
  12/24 HTTP 503 均回退 SIT 通过；12/21 的 OTT 342.33 是异常高值。
- **A3 DeepSeek-V4-Flash**：10 条；PR #27381 改 `kv-cache-dtype=auto` 后，12/22 起
  6 轮 Recipe 直通；12/24 有一次启动阶段失败但无指标。
- **A5 Qwen3.6**：11 条全红；`QuantFlashAttn` EZ1009（CANN P253 / Ascend950DT）
  持续复现，Recipe 和 SIT 都失败，没有可用性能数据。
- **A5 Qwen4 PD**：15 条，1 绿 / 14 红；12/19 Daily 950DT 通过；12/22 的 950DT
  1P1D Recipe 在旧基线下仍有多项不达标，SIT 回退因 runner k8s 中断未完成；
  12/22–25 有多轮约 2h 取消。PR #28094（12/24）已重标定 1P1D 基线并关闭 SIT
  Decode static kernel，但新基线后的第一轮结果还没出现。

> 过时即改：每次刷新快照时，同步更新这一节、`references/snapshot-<date>.md` 和
> `dashboard/README.md` 的当前快照段，或者至少新增一份带日期的 reference。

## 刷新 / 重建

先确认 `gh` 已登录，且 `dashboard/scripts/build_real_dashboard.py` 的 `RUN_SPECS`
覆盖了目标 job。日志不提交到仓库，缺失时运行：

```bash
cd dashboard
python scripts/sync_snapshot_inputs.py          # 补 metadata 和 logs/job_<id>.log
python scripts/build_real_dashboard.py          # 生成 data/dashboard.json + .js
python scripts/build_single_page.py             # 生成 dist/ 单文件
node scripts/test_dashboard.js                  # DOM 冒烟测试
```

- 日志默认放在 `dashboard/logs/`（已 gitignore）；`build_real_dashboard.py`
  缺日志会直接中止，避免静默丢失指标。`--allow-missing-logs` 只用于明确的部分构建。
- 两个脚本都支持 `--logs-dir <dir>`；`sync_snapshot_inputs.py` 还支持 `--job-id`、
  `--refresh-meta`、`--refresh-logs`。
- 新增 run、升级基线、改 `RUN_SPECS`、更新 `CASE_NOTES` / `EVENTS` 的完整步骤见
  `references/refresh-runbook.md`。

## 数据模型与解读要点

- 快照基线数据在 `dashboard/data/dashboard.json`：每个 case 包含 `metrics`、
  `kpis`、`overview_*` 指针和 `runs`。`build_real_dashboard.py` 从已有
  `data/dashboard.json` 读取 case/metric 定义，只重建 `runs`、note 和 events。
- `dashboard/scripts/build_real_dashboard.py` 的 `RUN_SPECS` 是当前快照的
  **策展清单**；每条 spec 记录 job id、trigger、status、phase、recipe_result、
  sit_result、failure_class、issue、action。新条目优先用文件内的 `_spec(...)`。
- 每个 run 带 `trigger`（Nightly/Daily）、`attempt`、`phase`、`recipe_result`、
  `sit_result`、`hardware_actual`、`metrics_phase`、`failure_class`、`issue`、
  `action`、`duration_seconds`；数据日期按 job `started_at` 转北京时间。
- Qwen4 的 1P1D 数据是多 stage 的：prefill/decode/E2E/GPQA 的指标 key 前缀分别
  是 `prefill_*`、`decode_*`、`perf_TPOT20_*`、`acc-*`，每个 stage 一个
  primary metric。页面用 stage 级 KPI 卡片、Metrics 的 Stage 过滤和 Runs 详情
  展示多条用例；失败 stage 的数值和原因写入 run issue。
- 指标阈值语义以 `tools/aisbench.py` 为准：throughput baseline×threshold、TPOT
  上限、accuracy 的 baseline±threshold。基线为占位值（如 Qwen3.6 A5=1）时只做
  参考，不应据此判断性能回归。

## 当前约束（重要）

1. **这是策展快照，不是自动流水线。** 当前口径是 main scheduled Nightly 中实际进入
   测试的尝试 + Qwen4 Daily 对照；纯抢占取消、A3 Daily 成功等没有全部纳入。
   旧的 `build_data.py` 与 `workflow/perf_dashboard.yml` 仍是 demo/live 逻辑，
   **没有**接入 `build_real_dashboard.py`。
2. **Qwen4 的历史基线尚未切换。** 当前 `data/dashboard.json` 里 Qwen4 的指标基线
   仍是 #28094 之前的值，以便历史 run 的状态和图表基线一致；第一次加入
   post-#28094 run 时，要同步修改 Qwen4 的基础指标基线（见 refresh-runbook）。
3. **原始 job log 不在仓库里。** 需要联网和 `gh` 权限；不要把 `dashboard/logs/`
   下的日志、token 或私有数据提交进仓库。
4. 目前页面依赖本仓库内的 `dashboard/` 静态资源，不依赖 CDN；生产发布时不要把
   legacy workflow 当作新快照的自动刷新器。
