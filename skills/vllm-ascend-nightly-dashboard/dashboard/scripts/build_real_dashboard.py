"""Build the curated real-data dashboard snapshot.

The snapshot is intentionally curated: it keeps Recipe vs SIT fallback,
attempts/reruns, actual hardware variants, failure reasons and per-metric
values. Run logs are required inputs; use sync_snapshot_inputs.py to fetch
missing ones before rebuilding.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from parse_metrics import parse_log, read_log_text

HERE = Path(__file__).resolve().parent
DASH_DIR = HERE.parent
DEFAULT_LOGS_DIR = DASH_DIR / "logs"
DATA_JSON = DASH_DIR / "data" / "dashboard.json"
DATA_JS = DASH_DIR / "data" / "dashboard.js"
META_JSON = HERE / "real_jobs_meta.json"

BEIJING = timezone(timedelta(hours=8))

RUN_SPECS = [
    # ------------------------------------------------------------------ A2
    {
        "case_id": "qwen3.8-27b-w8a8-a2",
        "job_id": "155119150878",
        "trigger": "Nightly",
        "status": "red",
        "issue": "镜像内缺少 nightly_recipe.py（工作流/镜像不同步）；回退 SIT 又遇到 safetensors checkpoint 损坏，服务启动失败",
        "action": "确认镜像包含 PR #23876 脚本；清理/重拉损坏的 checkpoint 后重跑",
        "failure_class": "recipe_script_missing",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 脚本缺失 → SIT 启动失败",
    },
    {
        "case_id": "qwen3.8-27b-w8a8-a2",
        "job_id": "155207670164",
        "trigger": "Nightly",
        "status": "yellow",
        "issue": "官网 Recipe 拉取返回 HTTP 503，回退 SIT 通过",
        "action": "瞬时错误，重试即可",
        "failure_class": "recipe_fetch_503",
        "recipe_result": "fail",
        "sit_result": "pass",
        "phase": "Recipe 失败 → SIT 回退通过",
    },
    {
        "case_id": "qwen3.8-27b-w8a8-a2",
        "job_id": "155881214026",
        "trigger": "Nightly",
        "status": "green",
        "issue": "Recipe 直接通过",
        "action": "",
        "failure_class": "none",
        "recipe_result": "pass",
        "sit_result": "not_run",
        "phase": "Recipe 直通",
    },
    {
        "case_id": "qwen3.8-27b-w8a8-a2",
        "job_id": "156403085888",
        "trigger": "Nightly",
        "status": "green",
        "issue": "Recipe 直接通过",
        "action": "",
        "failure_class": "none",
        "recipe_result": "pass",
        "sit_result": "not_run",
        "phase": "Recipe 直通",
    },
    # ------------------------------------------------------------------ A3
    {
        "case_id": "deepseek-v4-flash-w8a8-a3",
        "job_id": "155206833672",
        "trigger": "Nightly",
        "status": "yellow",
        "issue": "Recipe 继承 --kv-cache-dtype fp8，触发 A3 FP8_ATTENTION 断言；回退 SIT 通过（GPQA 89.39%）",
        "action": "PR #27381 已改 auto，12/21 起 Recipe 直通（已验证）",
        "failure_class": "recipe_config_assert",
        "recipe_result": "fail",
        "sit_result": "pass",
        "phase": "Recipe 失败 → SIT 回退通过",
    },
    {
        "case_id": "deepseek-v4-flash-w8a8-a3",
        "job_id": "155880835517",
        "trigger": "Nightly",
        "status": "yellow",
        "issue": "Recipe 继承 --kv-cache-dtype fp8，触发 A3 FP8_ATTENTION 断言；回退 SIT 通过（GPQA 86.36%）",
        "action": "PR #27381 已改 auto，12/21 起 Recipe 直通（已验证）",
        "failure_class": "recipe_config_assert",
        "recipe_result": "fail",
        "sit_result": "pass",
        "phase": "Recipe 失败 → SIT 回退通过",
    },
    {
        "case_id": "deepseek-v4-flash-w8a8-a3",
        "job_id": "156403134223",
        "trigger": "Nightly",
        "status": "yellow",
        "issue": "Recipe 继承 --kv-cache-dtype fp8，触发 A3 FP8_ATTENTION 断言；回退 SIT 通过（GPQA 87.88%）",
        "action": "PR #27381 已改 auto，12/21 起 Recipe 直通（已验证）",
        "failure_class": "recipe_config_assert",
        "recipe_result": "fail",
        "sit_result": "pass",
        "phase": "Recipe 失败 → SIT 回退通过",
    },
    # --------------------------------------------------------------- Qwen3.6
    {
        "case_id": "qwen3.6-27b-w8a8c8-a5",
        "job_id": "155391163124",
        "trigger": "Nightly",
        "status": "red",
        "issue": "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        "action": "对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        "failure_class": "cann_operator",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 失败 → SIT 失败",
    },
    {
        "case_id": "qwen3.6-27b-w8a8c8-a5",
        "job_id": "156013810063",
        "trigger": "Nightly",
        "status": "red",
        "issue": "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        "action": "对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        "failure_class": "cann_operator",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 失败 → SIT 失败",
    },
    {
        "case_id": "qwen3.6-27b-w8a8c8-a5",
        "job_id": "156250949222",
        "trigger": "Nightly",
        "status": "red",
        "issue": "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        "action": "对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        "failure_class": "cann_operator",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 失败 → SIT 失败",
    },
    {
        "case_id": "qwen3.6-27b-w8a8c8-a5",
        "job_id": "156403103240",
        "trigger": "Nightly",
        "status": "red",
        "issue": "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        "action": "对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        "failure_class": "cann_operator",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 失败 → SIT 失败",
    },
    {
        "case_id": "qwen3.6-27b-w8a8c8-a5",
        "job_id": "156525236519",
        "trigger": "Nightly",
        "status": "red",
        "issue": "GitHub 下载 upload-artifact action 超时，未进入模型启动",
        "action": "基础设施问题，重跑任务",
        "failure_class": "infra_action_download",
        "recipe_result": "not_run",
        "sit_result": "not_run",
        "phase": "基础设施失败（未启动）",
    },
    # ------------------------------------------------------------------ Qwen4
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "155391165509",
        "trigger": "Nightly",
        "status": "red",
        "issue": "950PR 节点：prefill_16k=23448、decode_16k=4969、decode_128k=1943 低于基线；回退 SIT 仍不达标，2h Job 超时",
        "action": "核对节点硬件；#28094 新基线已生效（12/25 起 950DT Recipe 通过）",
        "failure_class": "perf_below_baseline",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 性能失败 → SIT 失败",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "155636807855",
        "trigger": "Daily",
        "status": "green",
        "issue": "Recipe 直接通过（950DT，GPQA 85.86%）",
        "action": "",
        "failure_class": "none",
        "recipe_result": "pass",
        "sit_result": "not_run",
        "phase": "Recipe 直通",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "156013810110",
        "trigger": "Nightly",
        "status": "red",
        "issue": "950PR 节点：prefill_16k=23576、decode_128k=2231 低于基线；回退 SIT 不达标，2h Job 超时",
        "action": "核对节点硬件；#28094 新基线已生效（12/25 起 950DT Recipe 通过）",
        "failure_class": "perf_below_baseline",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 性能失败 → SIT 失败",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "156066727901",
        "trigger": "Daily",
        "status": "red",
        "issue": "950PR 节点：prefill_16k=23725、decode_128k=2170 低于基线；回退 SIT 仍不达标",
        "action": "核对节点硬件；#28094 新基线已生效（12/25 起 950DT Recipe 通过）",
        "failure_class": "perf_below_baseline",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 性能失败 → SIT 失败",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "156250949214",
        "trigger": "Nightly",
        "status": "red",
        "issue": "950PR 节点：prefill_16k=23545 低于基线；回退 SIT 不达标，2h Job 超时",
        "action": "核对节点硬件；#28094 新基线已生效（12/25 起 950DT Recipe 通过）",
        "failure_class": "perf_below_baseline",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 性能失败 → SIT 失败",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "156403103769",
        "trigger": "Nightly",
        "status": "red",
        "issue": "950DT 节点显存不足：仅剩 5.48/91.75 GiB（需 77.99 GiB），Recipe 与 SIT 均启动失败",
        "action": "清理残留 NPU 进程并隔离节点后重跑",
        "failure_class": "startup_oom",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "启动 OOM",
    },
    {
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "job_id": "156525236499",
        "trigger": "Nightly",
        "status": "red",
        "issue": "950PR 节点：prefill_16k=23560 低于基线；decode_128k=2327 卡线通过；回退 SIT 不达标，2h Job 超时",
        "action": "核对节点硬件；#28094 新基线已生效（12/25 起 950DT Recipe 通过）",
        "failure_class": "perf_below_baseline",
        "recipe_result": "fail",
        "sit_result": "fail",
        "phase": "Recipe 性能失败 → SIT 失败",
    },
]


def _spec(
    case_id: str,
    job_id: str,
    status: str,
    issue: str,
    *,
    action: str = "",
    failure_class: str = "none",
    recipe_result: str = "pass",
    sit_result: str = "not_run",
    phase: str = "Recipe 直通",
    trigger: str = "Nightly",
    hardware_actual: str | None = None,
) -> dict:
    spec = {
        "case_id": case_id,
        "job_id": job_id,
        "trigger": trigger,
        "status": status,
        "issue": issue,
        "action": action,
        "failure_class": failure_class,
        "recipe_result": recipe_result,
        "sit_result": sit_result,
        "phase": phase,
    }
    if hardware_actual:
        spec["hardware_actual"] = hardware_actual
    return spec


RUN_SPECS += [
    # -------------------------------------------------------------- A2 12/21+
    _spec("qwen3.8-27b-w8a8-a2", "157092201636", "green", "Recipe 直接通过"),
    _spec(
        "qwen3.8-27b-w8a8-a2",
        "157734108535",
        "yellow",
        "Recipe 拉取 read timeout，回退 SIT 通过",
        action="瞬时错误，重试即可",
        failure_class="recipe_fetch_timeout",
        recipe_result="fail",
        sit_result="pass",
        phase="Recipe 生成失败 → SIT 回退通过",
    ),
    _spec("qwen3.8-27b-w8a8-a2", "158826235829", "green", "Recipe 直接通过"),
    _spec("qwen3.8-27b-w8a8-a2", "158985831172", "green", "Recipe 直接通过"),
    _spec(
        "qwen3.8-27b-w8a8-a2",
        "159211077094",
        "yellow",
        "Recipe 拉取 HTTP 503，回退 SIT 通过",
        action="瞬时错误，重试即可",
        failure_class="recipe_fetch_503",
        recipe_result="fail",
        sit_result="pass",
        phase="Recipe 生成失败 → SIT 回退通过",
    ),
    _spec("qwen3.8-27b-w8a8-a2", "159520297658", "green", "Recipe 直接通过"),
    _spec("qwen3.8-27b-w8a8-a2", "159707661934", "green", "Recipe 直接通过"),
    # -------------------------------------------------------------- A3 12/21+
    _spec("deepseek-v4-flash-w8a8-a3", "157091898612", "green", "Recipe 直接通过（GPQA 87.37%）"),
    _spec("deepseek-v4-flash-w8a8-a3", "157839950552", "green", "Recipe 直接通过（GPQA 89.39%）"),
    _spec("deepseek-v4-flash-w8a8-a3", "158722274050", "green", "Recipe 直接通过（GPQA 89.39%）"),
    _spec(
        "deepseek-v4-flash-w8a8-a3",
        "159067488106",
        "red",
        "Recipe 与 SIT 均失败（RuntimeError: cancelled），未产出指标",
        action="重跑；关注 scheduled 抢占/runner 稳定性（#28140）",
        failure_class="infra_cancelled",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec("deepseek-v4-flash-w8a8-a3", "159210172073", "green", "Recipe 直接通过（GPQA 89.39%）"),
    _spec("deepseek-v4-flash-w8a8-a3", "159519900746", "green", "Recipe 直接通过（GPQA 86.87%）"),
    _spec("deepseek-v4-flash-w8a8-a3", "159707369625", "green", "Recipe 直接通过（GPQA 87.37%）"),
    # ----------------------------------------------------------- Qwen3.6 12/21+
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "157423236995",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "158248936357",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "158722162212",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "158822319902",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "159210258311",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "159707459474",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    # -------------------------------------------------------------- Qwen4 12/21+
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "157423236829",
        "red",
        "A5 节点系统错误：get_arch 返回 NULL / cann_get_soc_name failed；Recipe 与 SIT 均无法启动",
        action="隔离异常节点后重跑（节点硬件未识别）",
        failure_class="infra_node",
        recipe_result="fail",
        sit_result="fail",
        phase="启动失败（节点异常）",
        hardware_actual="A5（节点未识别）",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "158248936183",
        "red",
        "950DT 旧基线下 Recipe 4 项不达标（prefill_16k 22,297 / prefill_128k 155,354 / decode_128k 2,308 / e2e_16k 1,418）；SIT 回退未完成（runner k8s 中断，job 结论 success 但无最终结果）",
        action="复核 runner k8s；#28094 新基线已生效（12/25 起 Recipe 通过）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="incomplete",
        phase="Recipe 性能失败 → SIT 中断",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "158722162016",
        "red",
        "旧基线下 Recipe 性能不达标（prefill_16k 21,804 / e2e_16k 1,386 / e2e_128k 1,140）；SIT 回退同样偏低，约 2h 取消",
        action="关注 2h testcase 超时；#28094 新基线已生效（12/25 起 Recipe 通过）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="incomplete",
        phase="Recipe 性能失败 → SIT 未完成（取消）",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "158822320419",
        "red",
        "旧基线下 Recipe 性能不达标（prefill_16k 21,322 / e2e_16k 1,367 / e2e_128k 1,165）；SIT 回退仅跑完 prefill_16k 后约 2h 取消",
        action="关注 2h testcase 超时；#28094 新基线已生效（12/25 起 Recipe 通过）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="incomplete",
        phase="Recipe 性能失败 → SIT 未完成（取消）",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "159210258507",
        "red",
        "旧基线下 Recipe 性能不达标（prefill_16k 22,325 / e2e_16k 1,409）；SIT 回退同样偏低，约 2h 取消",
        action="关注 2h testcase 超时；#28094 新基线已生效（12/25 起 Recipe 通过）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="incomplete",
        phase="Recipe 性能失败 → SIT 未完成（取消）",
    ),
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
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "157510163456",
        "red",
        "Daily 950DT 旧基线 Recipe 多项不达标（prefill_16k 21,881 / decode_16k 5,369 / e2e_16k 1,397 等）；SIT 回退未完成，约 2h 取消",
        action="关注 2h testcase 超时；#28094 新基线已生效（12/25 起 Recipe 通过）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="incomplete",
        phase="Recipe 性能失败 → SIT 未完成（取消）",
        trigger="Daily",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "158450340920",
        "red",
        "Daily 950DT 旧基线 Recipe 多项不达标；SIT 回退也失败（最终 Recipe failed, SIT failed，1h35m）",
        action="复核基线/运行结果；#28094 新基线已生效",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 性能失败 → SIT 失败",
        trigger="Daily",
    ),
    # ------------------------------------------------------ 2026-12-25+ runs
    # A2
    _spec("qwen3.8-27b-w8a8-a2", "160161981788", "green", "Recipe 直接通过"),
    _spec("qwen3.8-27b-w8a8-a2", "160701617399", "green", "Recipe 直接通过"),
    _spec(
        "qwen3.8-27b-w8a8-a2",
        "161195115840",
        "yellow",
        "Recipe 拉取 read timeout，回退 SIT 通过",
        action="瞬时错误，重试即可",
        failure_class="recipe_fetch_timeout",
        recipe_result="fail",
        sit_result="pass",
        phase="Recipe 生成失败 → SIT 回退通过",
    ),
    # A3
    _spec(
        "deepseek-v4-flash-w8a8-a3",
        "160353622218",
        "red",
        "A3 节点端口 60000/60001 被占用，RmsNormDynamicQuant 通信初始化失败；Recipe 与 SIT 均失败",
        action="清理/隔离节点端口冲突的残留进程后重跑",
        failure_class="infra_port_conflict",
        recipe_result="fail",
        sit_result="fail",
        phase="节点端口冲突 → Recipe/SIT 失败",
    ),
    _spec("deepseek-v4-flash-w8a8-a3", "160744407998", "green", "Recipe 直接通过（GPQA 86.87%）"),
    _spec("deepseek-v4-flash-w8a8-a3", "161353365168", "green", "Recipe 直接通过（GPQA 84.85%）"),
    # Qwen3.6
    _spec("qwen3.6-27b-w8a8c8-a5", "159980760789", "green", "Recipe 直接通过（950DT，OTT 196.42）"),
    _spec("qwen3.6-27b-w8a8c8-a5", "160161744390", "green", "Recipe 直接通过（950DT，OTT 197.81）"),
    _spec("qwen3.6-27b-w8a8c8-a5", "160292022947", "green", "Recipe 直接通过（950DT，OTT 185.49）"),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "160701450148",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "161353345523",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；12/26 回退 ops-transformer 后复现，排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    # Qwen4
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "159986693770",
        "green",
        "Recipe 直接通过（950DT，GPQA 85.35%）",
        trigger="Daily",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "160161744263",
        "red",
        "950DT 首个请求失败：aclnnGenericBlockSparseAttention dtype/format 不匹配（Cannot find binary，CANN P036；与 12/25 ops-transformer 刷新窗口重合）",
        action="12/26 回退 ops-transformer 后恢复；继续观察新包复现",
        failure_class="operator_regression",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "160701450243",
        "green",
        "Recipe 直接通过（950DT，GPQA 87.37%）",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "161353346723",
        "green",
        "Recipe 直接通过（950DT，GPQA 87.88%）",
    ),
    # ------------------------------------------------------ 2026-12-28/29 runs
    _spec("qwen3.8-27b-w8a8-a2", "162154503384", "green", "Recipe 直接通过（OTT 245.55）"),
    _spec(
        "deepseek-v4-flash-w8a8-a3",
        "162154468288",
        "red",
        "A3 节点 IP 10.0.2.108 端口 60000–60002 已被占用，RmsNormDynamicQuant 通信初始化失败；Recipe 与 SIT 均失败",
        action="清理/隔离节点端口冲突的残留进程后重跑（12/26 出现过同类失败）",
        failure_class="infra_port_conflict",
        recipe_result="fail",
        sit_result="fail",
        phase="节点端口冲突 → Recipe/SIT 失败",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "162154451685",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "162154453958",
        "green",
        "Recipe 直接通过（950DT，GPQA 87.88%，新基线）",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "161735372518",
        "green",
        "Recipe 直接通过（950DT，GPQA 89.9%，新基线）",
        trigger="Daily",
    ),
    # ------------------------------------------------------ 2026-12-30 runs
    _spec("qwen3.8-27b-w8a8-a2", "162623783362", "green", "Recipe 直接通过（OTT 240.24）"),
    _spec("qwen3.8-27b-w8a8-a2", "162697789816", "green", "Recipe 直接通过（OTT 244.64）"),
    _spec(
        "deepseek-v4-flash-w8a8-a3",
        "162623412522",
        "yellow",
        "Recipe 环境继承了 #29018 新增的 TP_SOCKET_IFNAME: $IFACE_NAME 等变量但未展开为实际网卡名，DP Gloo 初始化报 Unable to find address（1 failed）；回退 SIT 通过（OTT 294.75，GPQA 89.39%）",
        action="检查 Recipe 渲染/启动对 $IFACE_NAME 的展开（#29018 引入），为 Recipe 路径补齐变量替换",
        failure_class="recipe_env_config",
        recipe_result="fail",
        sit_result="pass",
        phase="Recipe 失败 → SIT 回退通过",
    ),
    _spec(
        "qwen3.6-27b-w8a8c8-a5",
        "162905598083",
        "red",
        "QuantFlashAttn EZ1009：SoC ascend950 verification failed（Recipe 与回退 SIT 均失败）",
        action="对比 12/25 成功镜像/节点；排查 fed-1 包/节点",
        failure_class="cann_operator",
        recipe_result="fail",
        sit_result="fail",
        phase="Recipe 失败 → SIT 失败",
    ),
    _spec(
        "qwen4-35b-a3b-w4a8c8-a5-pd",
        "162905599592",
        "yellow",
        "Recipe 多项性能/精度校验失败：decode_16k/128k OTT 2477/1179（基线 4723/2130）、TPOT20_16k TPOT 23.7ms > 20ms、TPOT20_128k OTT 1023（基线 1106）、GPQA=0.0；回退 SIT 通过（GPQA 87.88%）",
        action="对比 12/29 Recipe 通过（cf2214b04）与同轮 SIT 通过；排查 3f890258（+72 commits）中 Qwen4/A5 性能相关改动（#27902、#29041、#28912、#29169 等）",
        failure_class="perf_below_baseline",
        recipe_result="fail",
        sit_result="pass",
        phase="Recipe 性能/精度校验失败 → SIT 回退通过",
    ),
]

CASE_LABELS = {
    "qwen3.8-27b-w8a8-a2": "Ascend910B (A2)",
    "deepseek-v4-flash-w8a8-a3": "Ascend910C (A3-560T)",
    "qwen3.6-27b-w8a8c8-a5": "Ascend950DT",
    "qwen4-35b-a3b-w4a8c8-a5-pd": "Ascend950DT",
}

CASE_NOTES = {
    "qwen3.8-27b-w8a8-a2": "PR #23876 合入后：12/18 镜像未更新、Recipe 503；随后 Recipe 为主；12/22、12/28 Recipe 拉取 read timeout、12/24 Recipe 503 均回退 SIT 通过；12/25、12/27、12/29、12/30 两轮 Recipe 直通（12/30 OTT 240.24 / 244.64）；12/21 OTT 342.33 异常高值（后续约 236–247）。",
    "deepseek-v4-flash-w8a8-a3": "12/18、12/20 因 --kv-cache-dtype fp8 触发 A3 断言回退 SIT；PR #27381 改 auto 后，12/22 起 Recipe 直通（12/27 继续通过）；12/24、12/26、12/29 有基础设施失败（无指标），12/26 与 12/29 同类为节点端口冲突；12/30 Recipe 因 TP_SOCKET_IFNAME 未展开（$IFACE_NAME）在 DP Gloo 初始化失败，回退 SIT 通过（GPQA 89.39%）。",
    "qwen3.6-27b-w8a8c8-a5": "12/19–24 持续 QuantFlashAttn EZ1009（Recipe 与 SIT 均失败）；12/25 傍晚–12/26 三次 Recipe 直通（950DT，OTT 185–198）；12/27–30 再次失败。12/25 包刷新、12/26 回退时间上相关，需确认；另有 scheduled 被抢占取消。",
    "qwen4-35b-a3b-w4a8c8-a5-pd": "早期 950PR 运行 prefill_16k 不达标；#28094（12/24）重标定 1P1D 基线并关闭 SIT Decode static kernel 后，12/25 Daily、12/27 两轮、12/29 与 12/28 Daily 的 950DT Recipe 均直通；12/30 Recipe 多项 decode/TPOT 性能与 GPQA 校验失败，回退 SIT 通过；12/26 一次 GenericBlockSparseAttention dtype/format 失败（与包刷新窗口重合），回退后恢复。历史 run 仍按旧基线保留。",
}

EVENTS = [
    {
        "date": "2026-12-18",
        "title": "PR #23876 合入",
        "detail": "Recipe Nightly 接入主仓",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/23876",
    },
    {
        "date": "2026-12-18",
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "title": "#26973",
        "detail": "Qwen4 PD 默认关闭 static kernel",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/26973",
    },
    {
        "date": "2026-12-19",
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "title": "#27216",
        "detail": "Qwen4 开启 prefix caching / 显存 0.85",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/27216",
    },
    {
        "date": "2026-12-21",
        "case_id": "deepseek-v4-flash-w8a8-a3",
        "title": "#27381",
        "detail": "A3 kv-cache-dtype 改 auto（12/22 起 Recipe 直通）",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/27381",
    },
    {
        "date": "2026-12-24",
        "case_id": "qwen4-35b-a3b-w4a8c8-a5-pd",
        "title": "#28094",
        "detail": "Qwen4 A5 1P1D 基线重标定，关闭 SIT Decode static kernel（12/25 起 950DT Recipe 通过）",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/28094",
    },
    {
        "date": "2026-12-24",
        "title": "#28140",
        "detail": "scheduled Nightly 不再被同 case 新调度抢占",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/28140",
    },
    {
        "date": "2026-12-25",
        "title": "#28525 / #28512",
        "detail": "A3/A5 FlashInfer 固定到 dev20261225；A2/A3/A5 ops-transformer 刷新到 12/24 build",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/28512",
    },
    {
        "date": "2026-12-26",
        "title": "#28573 / #28629",
        "detail": "回退前一天的 FlashInfer / ops-transformer 更新",
        "url": "https://github.com/vllm-project/vllm-ascend/pull/28629",
    },
]


def parse_hardware(case_id: str, log_text: str) -> str:
    m = re.search(r"\|\s*\d+\s*\|\s*(Ascend950(?:DT|PR))", log_text)
    if m:
        return m.group(1)
    return CASE_LABELS.get(case_id, "")


def parse_runner(log_text: str, meta: dict) -> str:
    m = re.search(r"Runner name: '([^']+)'", log_text)
    if m:
        return m.group(1)
    return meta.get("runner_name") or ""


def parse_version(log_text: str, meta: dict) -> str:
    m = re.search(r"VLLM_ASCEND_VERSION:\s*([0-9a-f]{7,40})", log_text)
    if m:
        return m.group(1)
    return meta.get("head_sha", "")


def to_beijing_date(iso_utc: str) -> str:
    dt = datetime.fromisoformat(iso_utc.replace("Z", "+00:00"))
    return dt.astimezone(BEIJING).strftime("%Y-%m-%d")


def build(logs_dir: Path = DEFAULT_LOGS_DIR, allow_missing_logs: bool = False) -> dict:
    base = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    meta = json.loads(META_JSON.read_text(encoding="utf-8"))
    missing_logs = [
        spec["job_id"]
        for spec in RUN_SPECS
        if not (logs_dir / f"job_{spec['job_id']}.log").exists()
    ]
    if missing_logs and not allow_missing_logs:
        raise SystemExit(
            f"missing {len(missing_logs)} job log(s) under {logs_dir}; "
            "run scripts/sync_snapshot_inputs.py first, or pass --allow-missing-logs "
            "to build with empty results for missing logs"
        )
    cases_by_id = {c["id"]: c for c in base["cases"]}

    runs_by_case: dict[str, list[dict]] = {cid: [] for cid in cases_by_id}
    for spec in RUN_SPECS:
        jid = spec["job_id"]
        meta_job = meta[jid]
        case_obj = cases_by_id[spec["case_id"]]
        log_path = logs_dir / f"job_{jid}.log"
        parsed = parse_log(str(log_path)) if log_path.exists() else {
            "recipe_metrics": {}, "sit_metrics": {}, "used_fallback": False,
        }
        log_text = read_log_text(log_path) if log_path.exists() else ""

        recipe_metrics = {
            k: v for k, v in parsed["recipe_metrics"].items()
            if k in {m["key"] for m in case_obj["metrics"]}
        }
        sit_metrics = {
            k: v for k, v in parsed["sit_metrics"].items()
            if k in {m["key"] for m in case_obj["metrics"]}
        }
        if recipe_metrics:
            values = recipe_metrics
            metrics_phase = "Recipe"
        elif sit_metrics:
            values = sit_metrics
            metrics_phase = "SIT 回退"
        else:
            values = {}
            metrics_phase = "无指标"

        started = meta_job["started_at"]
        completed = meta_job["completed_at"]
        start_dt = datetime.fromisoformat(started.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(completed.replace("Z", "+00:00"))
        run = {
            "id": f"{meta_job['run_id']}/{jid}",
            "workflow_run_id": str(meta_job["run_id"]),
            "job_id": str(jid),
            "timestamp": started,
            "trigger_at": meta_job.get("run_created_at"),
            "date": to_beijing_date(started),
            "trigger": spec["trigger"],
            "attempt": meta_job.get("run_attempt", 1),
            "run_attempt": meta_job.get("run_attempt", 1),
            "commit": meta_job.get("head_sha", ""),
            "vllm_version": parse_version(log_text, meta_job),
            "url": meta_job.get("html_url") or meta_job.get("run_url"),
            "run_url": meta_job.get("run_url"),
            "hardware_actual": spec.get("hardware_actual") or parse_hardware(spec["case_id"], log_text),
            "hardware_expected": case_obj.get("target_hardware") or CASE_LABELS.get(spec["case_id"]),
            "runner": parse_runner(log_text, meta_job),
            "duration_seconds": max(0, int((end_dt - start_dt).total_seconds())),
            "phase": spec["phase"],
            "recipe_result": spec["recipe_result"],
            "sit_result": spec["sit_result"],
            "metrics_phase": metrics_phase,
            "status": spec["status"],
            "failure_class": spec["failure_class"],
            "issue": spec["issue"],
            "action": spec["action"],
            "synthetic": False,
            "values": values,
            "updated_at": completed,
        }
        runs_by_case[spec["case_id"]].append(run)

    for case_id, runs in runs_by_case.items():
        runs.sort(key=lambda r: r["timestamp"])
        per_date: dict[str, int] = {}
        for r in runs:
            per_date[r["date"]] = per_date.get(r["date"], 0) + 1
            r["run_number"] = per_date[r["date"]]
        cases_by_id[case_id]["runs"] = runs
        cases_by_id[case_id]["note"] = CASE_NOTES.get(case_id, "")
        if case_id == "qwen4-35b-a3b-w4a8c8-a5-pd":
            cases_by_id[case_id]["hardware_label"] = "A5 · 950DT/950PR"
            cases_by_id[case_id]["target_hardware"] = "Ascend950DT"
        elif case_id == "qwen3.6-27b-w8a8c8-a5":
            cases_by_id[case_id]["hardware_label"] = "A5 · 950DT"
            cases_by_id[case_id]["target_hardware"] = "Ascend950DT"
        elif case_id == "qwen3.8-27b-w8a8-a2":
            cases_by_id[case_id]["hardware_label"] = "A2 · 910B"
            cases_by_id[case_id]["target_hardware"] = "Ascend910B"
        elif case_id == "deepseek-v4-flash-w8a8-a3":
            cases_by_id[case_id]["hardware_label"] = "A3-560T · 910C"
            cases_by_id[case_id]["target_hardware"] = "Ascend910C"

    all_runs = [r for runs in runs_by_case.values() for r in runs]
    dates = sorted({r["date"] for r in all_runs})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {
        "schema_version": 2,
        "generated_at": now,
        "timezone": "Asia/Shanghai",
        "demo": False,
        "source": {
            "repo": "vllm-project/vllm-ascend",
            "description": (
                "Real runs from vllm-project/vllm-ascend main scheduled Nightly attempts plus "
                "Qwen4 Daily attempts, 2026-12-18 ~ 2026-12-30 (Beijing), with Recipe vs SIT "
                "path, attempt chain, actual hardware and failure reasons from Actions logs."
            ),
            "refresh_url": base.get("source", {}).get("refresh_url"),
        },
        "events": EVENTS,
        "summary": {
            "cases": len(cases_by_id),
            "runs": len(all_runs),
            "dates": len(dates),
            "latest_date": dates[-1] if dates else None,
        },
        "cases": base["cases"],
    }
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the curated dashboard snapshot from job logs.")
    parser.add_argument(
        "--logs-dir",
        default=str(DEFAULT_LOGS_DIR),
        help=f"directory containing job_<id>.log (default: {DEFAULT_LOGS_DIR})",
    )
    parser.add_argument(
        "--allow-missing-logs",
        action="store_true",
        help="do not abort when some logs are missing; their runs get empty metrics",
    )
    args = parser.parse_args()
    data = build(Path(args.logs_dir), allow_missing_logs=args.allow_missing_logs)
    DATA_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    DATA_JS.write_text(
        "window.__DASHBOARD_DATA__ = "
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    print(f"wrote {DATA_JSON} ({len(data['cases'])} cases, {data['summary']['runs']} runs)")


if __name__ == "__main__":
    main()
