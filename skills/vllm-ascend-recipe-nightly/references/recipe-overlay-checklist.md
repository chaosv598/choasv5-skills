# Model Recipe Overlay Checklist (`recipes/overlays/`)

用于编写与审查 `recipes/overlays/<Org>/<Model>.yaml` 的逐项核对表。

## 1. 元数据与硬件矩阵

- [ ] `meta.hardware` 仅列出已验证硬件（`ascend_910b` / `ascend_910c` / `ascend_950dt`）。
- [ ] `meta.default_variant` 为每个支持硬件指定默认 variant（如 A2 `ascend_w4a8`、A3 `ascend_w4a8c8`、950DT `ascend_a5_w4a8c8_mxfp`）。
- [ ] `strategy_hardware` 准确声明 `pd_cluster` / `single_node_dep` 支持的硬件。
- [ ] 单硬件 variant 的 `tp` 写成标量整数（如 `tp: 8`），不要写成单 key 字典。
- [ ] 清理已下线的旧 variant（如 A3/A5 统一切到 C8 后，从 `ascend_w4a8` 移除 `ascend_910c`，移除 `ascend_a5_w4a8_mxfp` 及对应 `*_single_host_pd` preset、notes、guide 链接）。

## 2. 镜像、挂载与环境变量

- [ ] Docker 镜像与硬件匹配：`nightly-main`（A2）、`nightly-main-a3`（A3）、`nightly-main-a5`（950DT）；A2/A3 `docker_shm_size: 128g`，950DT `500g` 且 `docker_ub: true`。
- [ ] **950DT 通信**：使用 `ASCEND_LOCAL_COMM_RES: '{"version":"1.3"}'`，不要写旧的 `ascend_local_comm_res_path: /etc/hixlep`，也不要要求挂载宿主机 `/etc/hixlep`。
- [ ] **禁止临时路径**：不写入 `/tmp/...` 到 `ASCEND_CUSTOM_OPP_PATH` 或 `LD_LIBRARY_PATH`。
- [ ] **禁止写死内网 IP / 密钥**：统一使用 `$LOCAL_SERVICE_IP`、`$PREFILL_NODE_1`、`$DECODE_NODE_1`、`$IFACE_NAME` 等占位符。

## 3. 推理参数与 PD 角色配置

- [ ] **Prefix Caching 继承检查**：
  - 上游 base recipe 默认带 `--enable-prefix-caching`。
  - 如 Decode 需关闭：同时写 `remove_args: ['--enable-prefix-caching']` 和 `- '--no-enable-prefix-caching'`。
  - 如 P/D 双开：删掉 `remove_args` 和 `--no-enable-prefix-caching`（可按需在 `decode.args` 显式写出，本地校验确认渲染 `argv` 不重复）。
- [ ] **Static Kernel / Super Kernel**：默认 `enable_static_kernel: false`、`enable_super_kernel: false`，缩短冷启动编译时间；在 `notes` 中说明长稳部署可按需开启 `enable_static_kernel: true`。
- [ ] **CUDA Graph / ACL Graph**：Decode 仅配 `cudagraph_mode: FULL_DECODE_ONLY`，不要硬编码 `decode_cudagraph_capture_request_sizes` 或 `cudagraph_capture_sizes`。
- [ ] **显存与批大小**：与对应模型教程文档保持一致（如 `--gpu-memory-utilization`、`--block-size`、`--max-num-batched-tokens`、`--max-model-len`）。
- [ ] **超时设置**：Prefill `VLLM_ENGINE_READY_TIMEOUT_S: '2400'`，Decode `4800`。

## 4. 本地验证命令

```bash
# 1) 渲染与静态校验（要求 errors=0, blocking=0）
node recipes/tools/validate-ascend.mjs \
  --renderer <renderer_dir> \
  --recipes ./recipes \
  --model "Qwen/Qwen4-35B-A3B" \
  --report /tmp/report.json

# 2) 抽查每个 preset / worker 渲染后的关键 argv
node -e '
const r = JSON.parse(require("fs").readFileSync("/tmp/report.json", "utf8"));
for (const s of r.results || []) {
  if (!s.preset) continue;
  console.log("===", s.preset, s.hardware, s.variant, "===");
  for (const w of s.workers || []) {
    const a = w.argv || [];
    const get = f => { const i = a.indexOf(f); return i >= 0 ? a[i+1] : "N/A"; };
    console.log(" ", w.role,
      "gpu-mem:", get("--gpu-memory-utilization"),
      "block-size:", get("--block-size"),
      "batched:", get("--max-num-batched-tokens"),
      "prefix:", a.filter(x => x.includes("prefix-caching")));
  }
}
'
```
