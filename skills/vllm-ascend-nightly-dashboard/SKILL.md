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

- 在线看板：<https://chaosv598.github.io/choasv5-skills/>
- 单文件直接打开：`dashboard/dist/vllm-ascend-nightly-dashboard.html`
- 本地服务：

  ```bash
  cd dashboard
  python -m http.server 8090 --bind 127.0.0.1
  # http://127.0.0.1:8090/
  ```

- 当前快照结论与待办：`references/snapshot-2026-12-30.md`
- 2026-12-29 旧快照：`references/snapshot-2026-12-29.md`
- 2026-12-28 旧快照：`references/snapshot-2026-12-28.md`
- 2026-12-25 旧快照：`references/snapshot-2026-12-25.md`
- 页面、字段、构建命令的完整说明：`dashboard/README.md`
- 新 run 的采集、分类和提交步骤：`references/refresh-runbook.md`

## 当前快照（2026-12-30）

随仓库交付的快照为 **72 条 run、13 个日期（2026-12-18 至 2026-12-30，北京时间）**，
`demo: false`；29 绿 / 9 黄 / 34 红。页面把 status 分成三种颜色：绿色 Recipe 直通、
黄色 Recipe 失败后 SIT 回退通过、红色失败/取消/启动异常。

- **A2 Qwen3.8**：17 条，12 绿 / 4 黄 / 1 红；12/27、12/29、12/30 两轮 Recipe
  直通（12/29 OTT 245.55，12/30 240.24 / 244.64），12/28 Recipe 拉取 read
  timeout 后回退 SIT 通过；12/22、12/24
  也各有一次超时/503。12/21 的 OTT 342.33 是异常高值。
- **A3 DeepSeek-V4-Flash**：15 条，8 绿 / 4 黄 / 3 红；PR #27381 后 Recipe 在
  12/27 继续直通；12/29 出现与 12/26 同类的节点端口冲突（IP 10.0.2.108 的
  60000–60002 被占用）；12/30 Recipe 因 `TP_SOCKET_IFNAME` 未展开
  （`$IFACE_NAME`）在 DP Gloo 初始化失败，回退 SIT 通过（GPQA 89.39%）；12/24
  为一次调度取消。
- **A5 Qwen3.6**：18 条，3 绿 / 15 红；12/25 傍晚至 12/26 三次 Recipe 直通
  （950DT，OTT 185–198），12/27–30 再次报 `QuantFlashAttn` EZ1009。12/25
  ops-transformer/FlashInfer 包刷新、12/26 回退与结果时间上相关，需继续确认；
  另有 scheduled 抢占取消未入表。
- **A5 Qwen4 PD**：22 条，6 绿 / 1 黄 / 15 红；#28094 重标定后，12/25 Daily、
  12/27 两轮、12/28 Daily、12/29 Nightly 的 950DT Recipe 均通过（12/29 GPQA
  87.88）；12/30 Recipe 多项 decode/TPOT 性能与 GPQA 校验失败（decode_16k/128k
  OTT 2477/1179、TPOT 20ms 超限、GPQA 0.0），回退 SIT 通过（GPQA 87.88）；12/26
  一次 950DT 运行在 `aclnnGenericBlockSparseAttention` 上 dtype/format
  失败（与包刷新窗口重合），12/26 回退后恢复。更早的 950PR/950DT 失败仍以旧
  基线历史状态保留在 run 中。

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

## 部署

仓库根目录 `.github/workflows/nightly-dashboard.yml` 在 dashboard 文件变化或手动
触发时，把 `dashboard/` 作为 GitHub Pages 站点发布，地址为
<https://chaosv598.github.io/choasv5-skills/>。它只发布已提交的静态页面/数据，
**不会自动发现或归类新 run**；数据更新仍按上面的快照刷新流程重建、提交后触发。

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
2. **Qwen4 基线已切换，历史 run 仍按旧基线留档。** `data/dashboard.json` 里
   Qwen4 的当前指标基线已更新为 #28094 的新值（`prefill_16k` 21000 等），
   12/25 起的 Recipe 通过结果按新基线展示；12/25 之前 run 的 issue/status 仍保留
   当时的旧基线语境。
3. **原始 job log 不在仓库里。** 需要联网和 `gh` 权限；不要把 `dashboard/logs/`
   下的日志、token 或私有数据提交进仓库。
4. 目前页面依赖本仓库内的 `dashboard/` 静态资源，不依赖 CDN；生产发布时不要把
   legacy workflow 当作新快照的自动刷新器。
