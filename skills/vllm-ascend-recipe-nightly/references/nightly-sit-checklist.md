# Nightly SIT Benchmark Config Checklist (`tests/SIT/cases/models/configs/`)

用于编写、对接 Recipe 与排查 `tests/SIT/cases/models/configs/<Org>/<Case>.yaml` 的核对表。

## 1. 对接 Recipe (`nightly_recipe.py`)

在 SIT YAML 顶部声明 `recipe:` 块后，Nightly 会通过 `.github/workflows/scripts/nightly_recipe.py` 从 `https://recipes.vllm.ai` 拉取渲染结果并生成临时 SIT 配置：

```yaml
# 单机示例
recipe:
  hf_id: Qwen/Qwen3.8-27B
  hardware: ascend_910b
  variant: ascend_w8a8
  deploy_type: single_node

# PD 分离示例
recipe:
  hf_id: Qwen/Qwen4-35B-A3B
  hardware: ascend_950dt
  variant: ascend_a5_w4a8c8_mxfp
  deploy_type: pd_cluster
  preset: ascend_950dt_pd
```

注意 `nightly_recipe.py` 的自动转换规则：
- 自动剥离 Recipe 渲染出的 `--host`、`--port`、`--served-model-name`，统一追加 `--port $SERVER_PORT`（或 PD 对应端口变量）。
- 仅对 `ENV_REFERENCE_KEYS`（`LD_PRELOAD`、`LD_LIBRARY_PATH`）展开 `$VAR` / `${VAR}` 引用，其余环境变量保持字面量传入进程。
- **确认依赖关系**：如果某 SIT YAML 没有 `recipe:` 块，说明它是独立 Nightly 用例；清理 Recipe 中的旧 variant 时**不要误删**无 `recipe:` 块的独立 SIT 用例。

## 2. PD 分离服务配置要点

- `service_mode: "pd"`
- `envs`：
  - `ASCEND_RT_VISIBLE_DEVICES` 按 instance 顺序声明（如 `"2,3"` 表示 instance 0 Prefill 用 NPU 2，instance 1 Decode 用 NPU 3）。
  - 端口占位：`PREFILL_PORT: "DEFAULT_PORT"`、`DECODE_PORT: "DEFAULT_PORT"`、`PROXY_PORT: "DEFAULT_PORT"`。
  - A5 通信：`ASCEND_LOCAL_COMM_RES: '{"version":"1.3"}'`（避免依赖宿主机 `/etc/hixlep`）。
- `pd_server_envs`：数组顺序严格对应 `[Prefill, Decode]`，冷启动超时建议 Prefill `2400`、Decode `4800`。
- `pd_server_cmds`：数组顺序 `[Prefill, Decode]`，首元素为 `*model`，监听端口分别用 `$PREFILL_PORT` / `$DECODE_PORT`，`--served-model-name` 用 `*model`。

## 3. Benchmarks 与离线数据缓存（高频坑）

1. **阶段隔离**：在每组性能/精度压测前加 `reset_prefix_cache`（`POST http://127.0.0.1:$SERVER_PORT/reset_prefix_cache`），避免前序请求污染 prefix cache 命中率。
2. **Warmup 与稳态分离**：长上下文（如 128k prefix90）或纯 Decode 低时延测试前先加小样本 `warmup` case（`request_rate: 0`），再跑正式基线压测。
3. **A5 离线缓存分离（ModelScope vs HuggingFace）**：
   - A5 runner 运行时设置 `HF_HUB_OFFLINE`，无法访问外网。
   - **ModelScope 缓存**（`~/.cache/modelscope/...`）与 **HuggingFace 缓存**（`~/.cache/huggingface/...`）是完全分开的，不会互通。
   - 若 AISBench 通过 `dataset_path` 读 HF 缓存报 `Cannot find the requested files in the cached path and outgoing traffic has been disabled`：
     - **方案 A**：在 `prepare_*`（`case_type: curl_cmd`）里用 `tools.aisbench.maybe_download_from_modelscope` 从 ModelScope 本地缓存生成测试集，然后在压测 case 中改用 `dataset_path_local`。
     - **方案 B**：向离线缓存同步工具提交对应平台（`huggingface` / `modelscope`）的数据集缓存下载请求（注意确认 HF 数据集是否为 gated）。

## 4. Workflow 注册与单测

- 注册到对应硬件调度文件：
  - A2：`.github/workflows/schedule_nightly_test_a2.yaml`
  - A3：`.github/workflows/schedule_nightly_test_a3.yaml`
  - A5：`.github/workflows/schedule_nightly_test_a5.yaml`
- 若改动了 `nightly_recipe.py` 或新增了 `recipe:` 渲染逻辑，运行：
  ```bash
  pytest tests/ut/e2e/test_nightly_recipe.py -v
  ```
- 若冷编译耗时超过 `RemotePDServer` 默认等待时间，同步核对服务端就绪超时配置。
