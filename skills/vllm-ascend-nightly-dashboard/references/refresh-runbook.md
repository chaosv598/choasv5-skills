# 刷新 / 扩展 Runbook

以下路径以 skill 根目录为准；页面与构建细节见 `../dashboard/README.md`，当前快照
结论见 `snapshot-2026-12-25.md`。

## 0. 前置条件

- Python 3.10+、Node.js 18+（跑 DOM smoke test 用）；
- `gh` 已登录，且有 `vllm-project/vllm-ascend` 的读取权限；
- 当前 builder 只解析 **job log**。artifacts（`nightly-a2`、`nightly-a5` 等）适合
  交叉核对，但不是 `build_real_dashboard.py` 的输入。

## 1. 发现新 run

主仓 Nightly 的 workflow 与标题：

| Case | workflow 文件 | 页面里的 case id |
| --- | --- | --- |
| A2 Qwen3.8 | `schedule_nightly_test_a2.yaml` | `qwen3.8-27b-w8a8-a2` |
| A3-560T DeepSeek | `schedule_nightly_test_a3_560t.yaml` | `deepseek-v4-flash-w8a8-a3` |
| A5 Qwen3.6 / Qwen4 PD | `schedule_nightly_test_a5.yaml` | `qwen3.6-27b-w8a8c8-a5` / `qwen4-35b-a3b-w4a8c8-a5-pd` |

```bash
gh run list --repo vllm-project/vllm-ascend \
  --workflow schedule_nightly_test_a5.yaml \
  --created '>=2026-12-25' --limit 50 \
  --json databaseId,displayTitle,headBranch,status,conclusion,createdAt,event

gh api repos/vllm-project/vllm-ascend/actions/runs/<run_id>/jobs?per_page=100 \
  --jq '.jobs[] | {id, name, conclusion, started_at, completed_at}'
```

- 只取 `headBranch == main` 且标题为 `(scheduled)` 的 run；PR 触发和
  release 分支不要混入。同一天可能有多次 scheduled 运行。
- `Nightly-A5 (Daily)` 目前只纳入 Qwen4 对照；Daily 的 A3 成功和 Qwen3.6 跳过
  不在当前口径内。
- 找 case job：job name 含 `, <case name>,`。A3 有
  `DeepSeek-V4-Flash-W8A8-A3-MRV2`，不要误配到 recipe case。
- 数据日期是 job `started_at` 转北京时间，不是 run 创建日期；builder 会自动算。

## 2. 判断 status 和字段

在 job log 中重点看：

- `Running YAML-driven test with config: /tmp/test-logs/recipe...`：Recipe 阶段；
- 同一行后面出现 `tests/SIT/...`：发生 SIT 回退；
- `Recipe Nightly pytest failed` / `NIGHTLY RESULT: final=...`（新 workflow）；
- `= 1 passed ...` / `= 1 failed ...`、`FAILED tests/...`；
- 硬件：日志中 `| n | Ascend950DT` / `Ascend950PR` 表格；
- 常见错误关键词：`aclnnQuantFlashAttn`、`VllmConfig`、`get_arch`、
  `Benchmark failed`。

### status 约定（builder 的 RUN_SPECS 中）

| status | 含义 | recipe_result | sit_result |
| --- | --- | --- | --- |
| `green` | Recipe 直接通过 | `pass` | `not_run` |
| `yellow` | Recipe 生成/执行失败，回退 SIT 通过 | `fail` | `pass` |
| `red` | 失败、性能不达标、启动/基础设施失败、取消 | 按实际 | 按实际 |

`sit_result` 除了 `pass` / `fail` / `not_run`，当前还使用 `incomplete`（例如
Qwen4 的 SIT 回退在 2h 取消或 runner 中断前未完成）。`metrics_phase` 由 builder
根据日志解析结果自动得出，不是 spec 字段。

### 当前常见的归因

- A2：`Recipe preparation failed: HTTP Error 503` 或 read timeout → 回退 SIT；
  若镜像缺 `nightly_recipe.py` 或 checkpoint 损坏则红。
- A3：Recipe 启动 `VllmConfig`/`FP8_ATTENTION` 失败后回退；PR #27381 后正常
  走 Recipe。`RuntimeError: cancelled`/节点端口冲突归类为基础设施，不给绿。
- A5 Qwen3.6：`aclnnQuantFlashAttn ... SoC ascend950 verification failed` 时
  Recipe/SIT 都红；12/25–26 曾在 fed-8 上 Recipe 通过，12/26 回退
  ops-transformer/FlashInfer 后又在 fed-1 失败——要同时记录镜像包版本和节点池。
- A5 Qwen4：旧基线下的 `Benchmark failed: ... verification failed` 是
  `perf_below_baseline`；#28094 后按新基线 Recipe 通过；SIT 未完成的标
  `incomplete`；2h 取消/抢占用 `phase` 和 `issue` 说明；`get_arch` 失败用
  `infra_node`。12/25 包刷新窗口的 `aclnnGenericBlockSparseAttention`
  dtype/format 失败应标 `operator_regression` 并记录镜像 commit。
- **job conclusion 不能单独当结果**：例如 12/22 的 Qwen4 job 结论是 success，
  但 pytest 日志只有 Recipe failure、SIT 没有最终结果，应标红并在 issue 里写明。

## 3. 在 `RUN_SPECS` 增加一条 run

编辑 `dashboard/scripts/build_real_dashboard.py`。新条目追加到文件末尾的
`RUN_SPECS += [...]`，优先使用 `_spec(...)`：

```python
_spec(
    "qwen4-35b-a3b-w4a8c8-a5-pd",
    "159707459675",
    "red",
    "旧基线下 Recipe 性能不达标（prefill_16k 22,468 / e2e_16k 1,424）；SIT 回退同样偏低，约 2h 取消",
    action="关注 2h testcase 超时；#28094 新基线已生效（12/25 起 Recipe 通过）",
    failure_class="perf_below_baseline",
    recipe_result="fail",
    sit_result="incomplete",
    phase="Recipe 性能失败 → SIT 未完成（取消）",
    trigger="Nightly",
    hardware_actual="A5（节点未识别）",  # 只当日志里没有硬件表格时传
),
```

- `job_id` 用字符串；它会进入 `real_jobs_meta.json` 和 `logs/job_<id>.log`。
- 如果只想加数据、不加入当前 curated 列表（例如纯抢占取消），在
  `CASE_NOTES` / `EVENTS` 里注明，而不是硬塞一个空 run。
- 当前 curated 约定：main scheduled Nightly 实际进入测试的尝试 + Qwen4 Daily
  对照；纯测试前取消不逐条列。
- 新增或更新 case 的 `CASE_NOTES`、`EVENTS` 也在同一文件里，随后会在
  `build_real_dashboard.py` 的 build 中写入数据。

## 4. 同步 metadata/log

```bash
cd dashboard
python scripts/sync_snapshot_inputs.py --job-id 159707459675
# 全部 RUN_SPECS job：
python scripts/sync_snapshot_inputs.py
```

- 新 job 的 metadata 缺失时会写进 `scripts/real_jobs_meta.json`；
- log 写入 `logs/job_<id>.log`，该目录 gitignored；
- `--refresh-meta` / `--refresh-logs` 可强制重拉；
- 旧 log 在 PowerShell 下可能是 UTF-16，`gh` 下载是 UTF-8；
  `parse_metrics.read_log_text()` 会自动识别。

## 5. 更新指标基线

case/metric 的基础定义在 `data/dashboard.json`，`build_real_dashboard.py`
只替换 runs，不修改 metrics。Qwen4 的 base metrics 已在 2026-12-28 随第一个
post-#28094 快照更新为新基线（如 `prefill_16k.itt`.baseline=21000.00）；2026-12-25
之前的 run 仍保留当时的旧基线 issue/status 语境。

本次实际修改的 Qwen4 基线（保留作下一次对照）：

| metric key | old baseline | new baseline |
| --- | ---: | ---: |
| `prefill_16k.itt` | 25233.33 | 21000.00 |
| `prefill_128k_prefix90.itt` | 178042.92 | 153000.00 |
| `decode_16k_low_latency.ott` | 5667.13 | 4723.42 |
| `decode_128k_low_latency.ott` | 2449.36 | 2129.94 |
| `perf_TPOT20_16k_1.ott` | 1543.42 | 1310.00 |
| `perf_TPOT20_128k_1_prefix90.ott` | 1233.88 | 1106.45 |

其他 case 的 baseline 也在同一位置。A2/A3 当前的 throughput baseline 明显
低于实测值，Qwen3.6 仍是占位值 1；如要调整守护阈值，请按各自 SIT YAML
重新校准并与用户确认。改 baseline 会影响 KPI 卡片的对比，但不会改已写入的
run.status（状态是 RUN_SPECS 的策展值），需同时检查一致性。

## 6. 构建与校验

```bash
cd dashboard
python scripts/build_real_dashboard.py
python scripts/build_single_page.py
node scripts/test_dashboard.js
```

- 如果 builder 报 `missing ... job log`，先跑 `sync_snapshot_inputs.py`，不要
  直接把 `--allow-missing-logs` 当成默认选项。
- 看输出里的 `summary.runs`、`latest_date` 和 `events` 是否合理；
- 可选：用浏览器核对页面上的 Qwen4 stage 卡片和 issue 文案。

## 7. 文档与截图

- 同步更新 `SKILL.md` 的“当前快照”小节、`dashboard/README.md` 的当前数据段，
  并新增 `references/snapshot-<date>.md`（不要把上一天的文件悄悄覆盖掉）；
- `dashboard/screenshots/` 是静态交付物；如需重拍，用本地浏览器截图并替换，
  明确截图的日期/快照版本；
- 所有数据/日志都应来自公开 Actions；不要提交 token、私有日志或大型原始日志。

## 8. 验证清单

- [ ] 新 run 的 job_id 已在 `RUN_SPECS`，metadata 已进 `real_jobs_meta.json`
- [ ] `logs/job_<id>.log` 存在，且日志是一个真实 job（不是 PR 或 MRV2）
- [ ] status 与日志中的 pytest/aisbench 结论一致
- [ ] `recipe_result` / `sit_result` / `phase` / `issue` 能解释该 run
- [ ] 改动基线时，已更新 README/SKILL 的说明
- [ ] `build_real_dashboard.py`、`build_single_page.py`、`test_dashboard.js` 均通过
- [ ] 没有把 `logs/` 或临时文件带进提交

## 9. 扩展 stage / case

- **新 stage**（同 case 加一个 benchmark）：在基础 `data/dashboard.json` 的
  `metrics` 里增加以 `stage.metric` 为 key 的定义（`stage`、`stage_label`、
  `kind`、`direction`、`baseline`/`threshold`/`limit`、`unit`、`primary` 等），
  并把 stage 名加入 `scripts/parse_metrics.py` 的 `interesting` 映射；如有
  primary 变化，同步 `kpis` 和 `overview_*`。
- **新 case**：除上述 metric 外，需要补 `id`、`name`、`config_name`、
  `workflow`、`artifact`、硬件/部署标签、`kpis` 等字段；同时更新
  `CASE_LABELS`、`CASE_NOTES`、`RUN_SPECS`。旧的 `build_data.py` 里有最初的
  case/YAML 生成逻辑，可作为字段来源，但不要直接假设它仍然适配当前主仓。
- 任何扩展到 5 个及以上 case 或改 workflow 的变化，都应跑完整构建和页面回归，
  并更新 `dashboard/README.md` 的 case 表。
