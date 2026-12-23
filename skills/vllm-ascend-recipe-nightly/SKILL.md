---
name: vllm-ascend-recipe-nightly
description: >-
  End-to-end workflow for authoring, validating, and submitting vLLM-Ascend Model
  Recipes (recipes/overlays/) and Nightly SIT benchmark configs (tests/SIT/cases/models/configs/),
  plus CI gate triage and common Ascend A2/A3/950DT pitfalls. Use whenever adding or updating
  an Ascend model recipe overlay, wiring a Nightly SIT test case to a published recipe,
  validating rendered commands locally, or troubleshooting Recipe/Nightly PR CI failures.
---

# vLLM-Ascend Recipe & Nightly 用例开发指南

本 skill 沉淀了在 `vllm-project/vllm-ascend` 上新增/维护 **Model Recipe** 与 **Nightly SIT 用例**的标准流程、本地校验命令和实测避坑清单。

## 适用场景

- 新增或修改 `recipes/overlays/<Org>/<Model>.yaml`（A2 / A3 / 950DT 单机与 PD 分离）
- 新增或修改 `tests/SIT/cases/models/configs/<Org>/<Case>.yaml` 及 Nightly 调度配置
- 本地验证 Recipe 渲染结果、排查 Nightly 离线缓存 / 冷编译超时 / CI 门禁问题

---

## 一、核心原则（先确认再动手）

1. **分支归属**：
   - `recipes/` **仅在 `main` 分支维护与发布**，不需要反合 `releases/v0.xx.0rc`。
   - 若同步更新 `docs/source/tutorials/models/*.md`，需与 `recipes/` **拆成独立 PR**（`docs/` 与 `recipes/` CODEOWNERS 不同，混提会互相卡审批），且文档改动按需 cherry-pick 到发布分支。
2. **PR 拆分边界**：
   - **Recipe PR**：只改 `recipes/overlays/...`（必要时改 `recipes/tools/`）。
   - **Nightly SIT PR**：改 `tests/SIT/cases/models/configs/...`、`.github/workflows/schedule_nightly_test_*.yaml`、`.github/workflows/scripts/nightly_recipe.py` 及 `tests/ut/e2e/test_nightly_recipe.py`。
   - 按团队约定不额外添加 `release_notes/fragments/*.yaml`（除非明确要求）。
3. **Commit 规范**：所有提交必须带 DCO 签名（`git commit -s`）。

---

## 二、Model Recipe 编写与本地校验流程

详细字段规范与避坑项见 [references/recipe-overlay-checklist.md](./references/recipe-overlay-checklist.md)。

### Step 1：对齐基线与硬件矩阵
1. 从最新 `origin/main` 切新分支，对照目标模型的教程文档确定：
   - 支持硬件：`ascend_910b`（A2）、`ascend_910c`（A3）、`ascend_950dt`（A5 / 950DT）
   - 各硬件 `default_variant` 与 `strategy_hardware`（`single_node_tp` / `pd_cluster` / `single_node_dep`）
   - 若某硬件已收敛为 C8 权重（如 A3/A5 仅保留 `w4a8c8` / `w4a8c8-mxfp`），清理旧 W4A8 variant 与 preset；单硬件 variant 的 `tp` 直接写标量（如 `tp: 8`）。
2. 检查关键安全项：
   - **950DT 通信**：使用 `ASCEND_LOCAL_COMM_RES: '{"version":"1.3"}'`，不要写旧的 `ascend_local_comm_res_path: /etc/hixlep` 或挂载 `/etc/hixlep`。
   - **编译与图模式**：Recipe 默认关闭 `enable_static_kernel: false`、`enable_super_kernel: false`（可在 `notes` 中提示长稳场景可按需开启）；`--compilation-config` 仅保留 `cudagraph_mode: FULL_DECODE_ONLY`，避免硬编码易冲突的 `decode_cudagraph_capture_request_sizes` / `cudagraph_capture_sizes`。
   - **禁止临时路径**：不要写入 `/tmp/...` 到 `ASCEND_CUSTOM_OPP_PATH` 等环境变量。
   - **Prefix Cache**：上游 base recipe 通常默认带 `--enable-prefix-caching`。Decode 要关闭需同时配 `remove_args: ['--enable-prefix-caching']` 与 `--no-enable-prefix-caching`；若 P/D 双开则删除这两项（需要 YAML 可读性对称时可在 `decode.args` 显式写出）。

### Step 2：本地渲染与校验（提交前必跑）
```bash
node recipes/tools/validate-ascend.mjs \
  --renderer <renderer_dir> \
  --recipes ./recipes \
  --model "<Org>/<Model>" \
  --report /tmp/recipe_report.json
```
- **通过标准**：输出 `errors: 0`、`blocking: 0`。
- **必查项**：解析 `/tmp/recipe_report.json` 中各 preset（`single_node`、`pd_cluster` 的 `prefill`/`decode`）的最终 `workers[].argv`，确认：
  - `--gpu-memory-utilization`、`--block-size`、`--max-num-batched-tokens`、`--enable-prefix-caching` 等关键参数值与预期完全一致；
  - 没有重复 flag，也没有被 `remove_args` 误删。
- **Windows 环境注意**：运行 `validate-source.mjs` 时需先设 `$env:CI = "true"` 以避免 symlink `EPERM`。

---

## 三、Nightly SIT 用例编写与接入流程

详细字段规范、离线缓存机制与超时排查见 [references/nightly-sit-checklist.md](./references/nightly-sit-checklist.md)。

### Step 1：编写 SIT 配置文件
位置：`tests/SIT/cases/models/configs/<Org>/<Model>-<Quant>-<Chip>[-PD].yaml`

1. **优先对接已发布 Recipe**（在文件顶部声明 `recipe:` 块）：
   ```yaml
   recipe:
     hf_id: Qwen/Qwen4-35B-A3B
     hardware: ascend_950dt          # ascend_910b | ascend_910c | ascend_950dt
     variant: ascend_a5_w4a8c8_mxfp
     deploy_type: pd_cluster         # single_node | pd_cluster
     preset: ascend_950dt_pd         # pd_cluster 必填；single_node 可选 point
   ```
   - 运行时 `.github/workflows/scripts/nightly_recipe.py` 会拉取 `https://recipes.vllm.ai` 的 JSON 渲染结果，剥离 `--host`/`--port`/`--served-model-name` 并替换为 SIT 托管端口占位符（`$SERVER_PORT` / `$PREFILL_PORT` / `$DECODE_PORT`）。
   - 同时保留文件内的 `envs`、`pd_server_envs`、`pd_server_cmds`（或 `server_cmd`）作为本地直跑与回退基线。
2. **PD 分离多卡与超时配置**：
   - `ASCEND_RT_VISIBLE_DEVICES` 按 instance 顺序切卡（如 1P1D 用 `"2,3"` → P 用 2、D 用 3）。
   - `pd_server_envs` 中给足冷编译超时（如 Prefill `2400`、Decode `4800`）；若涉及 `RemotePDServer` 启动超时，同步检查框架侧等待上限。
3. **Benchmarks（性能 & 精度）设计**：
   - 每个阶段前插 `reset_prefix_cache`（`POST /reset_prefix_cache`）避免串扰。
   - **A5 离线缓存陷阱**：A5 runner 断网（`HF_HUB_OFFLINE`），且 **ModelScope 缓存与 HuggingFace 缓存相互独立**！
     - AISBench 默认读 HF 缓存；若 HF 缓存缺失而 ModelScope 已有，可在 `prepare_*` 步骤用 `maybe_download_from_modelscope` 生成本地 `dataset_path_local`，或提前向缓存同步工具提数据下载请求。

### Step 2：注册调度与单测验证
1. 在对应的 `.github/workflows/schedule_nightly_test_{a2,a3,a5}.yaml` 中挂载新用例。
2. 若修改了 `nightly_recipe.py` 渲染逻辑，补充并运行单元测试：
   ```bash
   pytest tests/ut/e2e/test_nightly_recipe.py -v
   ```

---

## 四、提 PR、CI 门禁与高频排障

1. **提交与触发 CI**：
   - `git commit -s` 提交，推到个人 fork 后 `gh pr create`。
   - 每次 push 新 commit 不会自动重跑完整 CI，按需评论 `/ci run`（仅重跑失败 job 用 `/ci rerun`）。
   - Recipe PR 打开后会自动生成 **Recipe Preview** 评论链接，打开核对实际渲染命令。
2. **机器人检视（`gemini-code-assist[bot]`）处理**：
   - 合理建议（如单硬件 `tp` 简化、冗余参数、JSON/YAML 笔误）直接修。
   - 误报建议（如要求删除未绑定 `recipe:` 的独立 SIT 配置、或强制补 `release_notes/fragments/`）核实后跳过并在回复中说明。
3. **常见 CI 红灯速查**：

| 现象 / 报错 | 根因 | 处理方式 |
| --- | --- | --- |
| `ci-gate` 报 `CODEOWNERS approval gate failed` | 对应目录 owner 尚未 approve | 找对应 owner（`recipes/` / `docs/` / `tests/`）点 Approve |
| owner 已 approve 但 `ci-gate` 仍红 | `ci-gate` 在 approve 前已结束，`refresh-ci-gate` 未自动重拉 | 在 PR 下评论 `/ci rerun` |
| `CSRC build workflows changed on main, please rebase` | `main` 合入了 CSRC 缓存 workflow 改动 | `git fetch origin main && git rebase origin/main`，强推并 `/ci run` |
| `Jobs without a job container are forbidden on this runner` | Self-hosted Runner 集群策略/基础设施异常 | 与 PR 无关，联系 CI 运维修复后 `/ci rerun` |
| A5 Nightly 报 `Cannot find the requested files in the cached path` | A5 离线 runner 缺少对应 HF/ModelScope 数据集缓存 | 走离线缓存同步或改用 `maybe_download_from_modelscope` 生成 `dataset_path_local` |
