---
name: openeuler-kernel-ci
description: openEuler CI/CD 单PR流水线分析 — 跑一条已合并PR，从Jenkins console log + CI bot评论提取3项核心指标，输出带完整时间线的JSON
---

# openEuler CI/CD 单PR分析

## 概述

**默认行为**: 取仓库最新一条已合并 PR，从 Jenkins trigger console log + CI bot 评论中完整重建流水线时间线，输出 3 项核心指标。

适用于任何 openEuler 仓库（kernel, iSulad, A-Tune, stratovirt, bishengjdk-8 等）。

## 前置条件：Access Token

使用此 skill 需用户提供 GitCode Access Token（https://gitcode.com/settings/tokens，勾选 read_api）。

```bash
curl -H "PRIVATE-TOKEN: ${TOKEN}" "https://api.gitcode.com/api/v5/repos/openeuler/{repo}/pulls?access_token=${TOKEN}"
```

---

## 分析流程（3步）

### 步骤 1：取一条已合并 PR + 提取 CI bot 关键时间点

```bash
TOKEN="xxx"
API="https://api.gitcode.com/api/v5"
REPO="openeuler/kernel"

# 取最新一条已合并 PR
PR=$(curl -s "${API}/repos/${REPO}/pulls?state=merged&sort=created&direction=desc&per_page=1&access_token=${TOKEN}")
NUM=$(echo "$PR" | python3 -c "import json,sys; print(json.load(sys.stdin)[0]['number'])")

# 取 CI bot 评论
curl -s "${API}/repos/${REPO}/pulls/${NUM}/comments?per_page=50&access_token=${TOKEN}"
```

**从 bot 评论提取 4 个关键时间戳：**

```python
ci_processing = None  # "门禁正在运行"
ci_code_check = None  # Code Check 结果 (kernel: checkpatch/checkformat...)
ci_successful = None  # Build 结果 (kernel: check_package_license 即构建完成)
trigger_build_id = None
custom_check_id = None
first_arch = None     # 第一个架构名 (kernel: aarch64)

for c in sorted(comments, key=lambda x: x.created_at):
    if '门禁正在运行' in body:
        ci_processing = c.created_at
        trigger_build_id = re.search(r'trigger/\w+//?(\d+)', body).group(1)
    elif 'checkpatch' in body or 'checkformat' in body:
        ci_code_check = c.created_at  # Code Check SUCCESS
        m = re.search(r'custom/job/kernel/(\d+)', body)
        if m: custom_check_id = m.group(1)
    elif 'check_package_license' in body or ('check_build' in body and 'SUCCESS' in body):
        # kernel: check_package_license comment 即构建完成标志
        # 其他仓库: check_build SUCCESS
        ci_successful = c.created_at  # 构建完成 (含全部架构结果)
```

### 步骤 2：抓取 Jenkins 日志重建完整时间线

```bash
# 2a. Jenkins build 元数据（获取精确 startTime）
curl -s --max-time 10 \
  "https://ci.openeuler.openatom.cn/job/multiarch/job/openeuler/job/trigger/job/${REPO_SHORT}/${BUILD_ID}/api/json"
# → 取 timestamp (毫秒) + duration + result

# 2b. Trigger console 日志（纯文本，含毫秒级时间戳）
curl -s --max-time 20 \
  "https://ci.openeuler.openatom.cn/job/multiarch/job/openeuler/job/trigger/job/${REPO_SHORT}/${BUILD_ID}/consoleText"

# 2c. 第一个架构 build 元数据（获取精确"开始构建"时间戳）
# 从 console 末尾 arch_results 取第一个架构名和 build number
ARCH=$(echo "${arch_results}" | head -1 | awk '{print $1}')  # e.g. aarch64
ARCH_NUM=$(echo "${arch_results}" | head -1 | awk '{print $4}')  # e.g. #9995
curl -s --max-time 10 \
  "https://ci.openeuler.openatom.cn/job/multiarch/job/openeuler/job/${ARCH}/job/kernel/${ARCH_NUM}/api/json"
# → 取 timestamp → build_start (第一个架构编译启动时间)

# 2d. custom/kernel Code Check 元数据 (kernel 专用)
curl -s --max-time 10 \
  "https://ci.openeuler.openatom.cn/job/multiarch/job/openeuler/job/custom/job/kernel/${CUSTOM_CHECK_ID}/api/json"
# → 取 timestamp + duration → code_check 完整时间线
```

**Console 日志解析：**

```python
clean = re.sub(r'\x1b\[[0-9;]*m', '', log_text)
ts_re = re.compile(r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d{3} \[.*?\]')

for line in clean.split('\n'):
    m = ts_re.search(line)
    if not m: continue
    ts = m.group(1)
    msg_match = re.search(r'\]\s*:\s*(.+)', line[m.end():])
    msg = msg_match.group(1).strip().lower() if msg_match else ''

    if msg.startswith('cloning repository'): stages['clone_start'] = ts
    elif 'fetch finished' in msg:            stages['clone_end'] = ts
    elif 'AC START' in msg:                  stages['ac_start'] = ts
    elif re.search(r'check\s+\S+\s+sca\s', msg):       stages['sca_start'] = ts
    elif 'sca check task success' in msg:               stages['sca_end'] = ts
    elif re.search(r'check\s+\S+\s+code\s', msg):       stages['code_start'] = ts
    elif 'check code pass' in msg or 'check code fail' in msg: stages['code_end'] = ts
    elif re.search(r'check\s+\S+\s+license\s', msg):    stages['license_start'] = ts
    elif 'license_in_repo pass' in msg:                  stages['license_end'] = ts
    elif 'save ac result' in msg:                        stages['ac_save'] = ts
```

**Build jobs 完成情况（从 console 末尾抓取）：**

```python
# 匹配 "multiarch » openeuler » {arch} » kernel #XXXX completed. Result was {STATUS}"
arch_results = re.findall(r'(\w+) » kernel #(\d+) completed\. Result was (\w+)', clean)
```

### 步骤 3：计算 3 项指标 + 输出 JSON (含流水线时间线)

**⚠️ 指标定义（2026-06-27 修正）：**

```python
# 指标1: 环境获取 = PR created → ci_processing (门禁正在运行)
#   包含: webhook + K8s pod调度 + 容器启动 + git clone
#   (Jenkins startTime 比 ci_processing 早; bot 在 clone 完成<1s 后发送)
env_s = (ci_processing_dt - pr_created_dt).total_seconds()
# 分解: node_assignment + agent_startup + git_checkout

# 指标2: 构建准备 = ci_processing → 开始构建 (第一个架构编译启动)
#   包含: AC License 检查 + 下游 Job 分发等待
#   (kernel: License check ~85s + dispatch wait ~13s)
build_start_dt = parse_datetime(aarch64_api_json['timestamp'])  # 第一个 arch start
prep_s = (build_start_dt - ci_processing_dt).total_seconds()
# 分解: ac_license_check + build_trigger_wait

# extra: 构建用时 = 开始构建 → ci_successful
build_s = (ci_successful_dt - build_start_dt).total_seconds()

# 指标3: PR E2E = ci_processing → ci_successful (最后一次成功)
e2e_s = (ci_successful_dt - ci_processing_dt).total_seconds()
```

**流水线时间线生成（必须输出）：**

分析完成后必须输出 ASCII 时间线，格式如下：

```
HH:MM:SS  PR created
  ↓ Xs   K8s Pod调度
HH:MM:SS  Jenkins trigger #XXXXX start
  ↓ Xs   Agent容器启动
HH:MM:SS  git clone (depth=4)
  ↓ Xs
HH:MM:SS  clone完成 → ci_processing bot 发送 ✉️
HH:MM:SS  AC License检查开始
  ├──────────────────────────────┐
  │ HH:MM:SS  custom/kernel#XXXXX  │  Code Check 并行 (N项)
  │   ... Xs ...                  │
  │ HH:MM:SS  Code Check done     │  bot @ HH:MM:SS
  └──────────────────────────────┘
  ↓ Xs   License完成
  ↓ Xs   下游Job分发等待
HH:MM:SS  🏗️ N架构并行编译开始
  ├─ arch1 (Xs) ✅/❌
  ├─ arch2       ✅/❌
  └─ ...
HH:MM:SS  Jenkins trigger 完成
  ↓ Xs   收尾 + Bot通知
HH:MM:SS  ci_successful ✉️
```

---

## 输出 JSON 格式 (v2 — 对齐 pytorch_build_analysis.json)

基于 `C:\Users\Administrator\.claude\skills\pytorch_build_analysis.json` 的格式规范：

```json
{
  "meta": {
    "pr": 24163,
    "repo": "openeuler/kernel",
    "pr_url": "...",
    "pipeline_name": "multiarch/openeuler/trigger/kernel#9900",
    "pipeline_state": "运行成功" | "运行失败",
    "pipeline_url": "...",
    "comment_time": "2026-06-24T10:00:52+08:00",
    "fetched_at": "ISO8601",
    "analyzed_at": "ISO8601",
    "analysis_method": "jenkins_console_log_parse"
  },
  "builds": [
    {
      "task_name": "Build_Kernel_7Arch",
      "stage": "编译构建",
      "status": "passed" | "failed",
      "detail_url": "...",
      "time": { "start": "ISO8601", "end": "ISO8601", "duration_seconds": 1496.0 },
      "pre_build": {
        "total_seconds": 288.0,
        "pct_of_total": 19.3,
        "orchestrator": "jenkins-k8s",
        "note": "pre_build = PR created → 第一个架构编译启动",
        "actions": [
          {
            "key": "node_assignment",
            "name": "K8s Pod调度分配",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 18.3,
            "evidence": "PR created → Jenkins trigger start; K8s agent pod assigned"
          },
          {
            "key": "agent_startup",
            "name": "Agent容器启动",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 3.7,
            "evidence": "Running as SYSTEM on K8s pod; [EnvInject]"
          },
          {
            "key": "git_checkout",
            "name": "代码检出",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 86.0,
            "evidence": "cloning repository depth=4; fetch finished"
          },
          {
            "key": "ac_license_check",
            "name": "License检查 (AC)",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 174.0,
            "evidence": "check kernel license; license_in_repo pass; save ac result"
          },
          {
            "key": "build_trigger_wait",
            "name": "构建触发等待",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 12.7,
            "evidence": "AC save → first arch build start; Jenkins downstream dispatching"
          }
        ]
      },
      "build_phases": {
        "total_seconds": 1208.0,
        "pct_of_total": 80.7,
        "note": "build_phases = 第一个架构编译启动 → ci_successful",
        "actions": [
          {
            "key": "arch_builds_parallel",
            "name": "7架构并行编译",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 1208.0,
            "evidence": "aarch64=SUCCESS(880s) x86-64=SUCCESS ... riscv64=FAILURE(484s)"
          },
          {
            "key": "cleanup_and_notify",
            "name": "收尾与Bot通知",
            "start": "ISO8601", "end": "ISO8601",
            "duration_seconds": 17.7,
            "evidence": "WS-CLEANUP; Trigger comment/kernel; bot通知"
          }
        ]
      },
      "parallel_tasks": [
        {
          "key": "code_check_custom_kernel",
          "name": "Code Check (checkpatch/checkformat/checkdepend/checkkabi/checkconflict/checkbinary)",
          "job": "multiarch/openeuler/custom/kernel#XXXXX",
          "start": "ISO8601", "end": "ISO8601",
          "duration_seconds": 419.0,
          "parallel_to": "git_checkout + ac_license_check + arch_builds_parallel",
          "evidence": "custom/kernel job: 与主线完全并行 (在git clone完成前即启动); 6项检查全部通过"
        }
      ],
      "summary": {
        "pre_build_seconds": 288.0,
        "build_seconds": 1208.0,
        "unattributed_seconds": 0.0,
        "key_bottleneck": "aarch64 编译 (880s) + License检查 (85s)",
        "key_bottleneck_seconds": 965.0,
        "arch_results": { "aarch64": "SUCCESS (880s)", "x86_64": "SUCCESS", "riscv64": "FAILURE (484s)", "...": "..." },
        "failed_architectures": ["riscv64"],
        "ac_result": { "check_package_license": "WARNING (copyright_in_repo)" }
      }
    }
  ]
}
```

### pre_build.actions 映射规则

| 数据源 | key | 说明 |
|------|-----|------|
| PR API + Jenkins api/json | `node_assignment` | PR created → Jenkins startTime (K8s pod调度) |
| Jenkins startTime → console clone_start | `agent_startup` | 容器启动 + 环境注入 |
| console clone_start → clone_end | `git_checkout` | git clone (depth=4) |
| console license_start → ac_save | `ac_license_check` | License检查 (kernel) |
| console ac_save → first arch build start | `build_trigger_wait` | 下游Job分发等待 (kernel ~13s) |
| console sca_start → sca_end | `ac_sca_check` | SCA检查 (UBSCore仓库) |
| console code_start → code_end | `ac_code_check` | Code检查 (UBSCore仓库) |
| console antipoison_start → antipoison_end | `ac_antipoison_check` | AntiPoison检查 |

### build_phases.actions 映射规则

| 数据源 | key | 说明 |
|------|-----|------|
| console arch completed lines | `arch_builds_parallel` | 各架构并行编译 |
| ci_successful bot comment | `cleanup_and_notify` | 收尾 |

### parallel_tasks 映射规则

| 条件 | key | 说明 |
|------|-----|------|
| kernel 仓库 + custom/kernel job | `code_check_custom_kernel` | checkpatch等并行于Build |


---

## 指标速查

| 指标 | 计算 | 数据源 |
|------|------|--------|
| **1. 环境获取** | PR created → ci_processing (门禁正在运行) | PR API + bot 评论 |
| **2. 构建准备** | ci_processing → 开始构建 (第一个架构编译启动) | bot 评论 + Jenkins arch api/json |
| **extra 构建用时** | 开始构建 → ci_successful | Jenkins arch + bot 评论 |
| **3. PR E2E** | ci_processing → ci_successful (最后一次成功) | bot 评论 |

### 指标边界说明

```
PR created
  ├─ [1. 环境获取 ] ─────────────────────────────────┤ ci_processing
  │   = K8s调度 + 容器启动 + git clone                 │
  │                                                     ├─ [2. 构建准备 ] ─────┤ 开始构建 (arch start)
  │                                                     │   = AC检查 + Job分发   │
  │                                                     │                       ├─ [extra 构建用时] ──┤ ci_successful
  │                                                     │                       │   = 并行编译 + 收尾   │
  ├─ [3. PR E2E ] ───────────────────────────────────────────────────────────────────────────────────┤
```

> **关键发现**: Jenkins startTime 比 ci_processing 早（bot 在 git clone **完成后**才发评论）。K8s 调度 + git clone 全部在 ci_processing 之前发生。AC 检查完成到第一个架构编译启动有 ~13s 的下游 Job 分发延迟。

---

## 不同仓库的 AC 检查差异

| 仓库 | SCA | Code | License | AntiPoison | Build | Trigger Job 耗时(估) |
|------|:--:|:--:|:--:|:--:|:--:|:--:|
| kernel | — | ✅ (并行custom job) | ✅ | — | 7架构 | ~2.5min |
| iSulad | ✅ | ✅ | ✅ | ✅ | x86_64+aarch64 | ~2.5min |
| A-Tune | ✅ | ✅ | ✅ | — | — | ~2.3min |
| stratovirt | ✅ | ✅ | ✅ | — | — | ~3min |
| bishengjdk-8 | — | ✅ | ✅ | — | x86_64+aarch64 (JDK全量) | ~3min |

## API 端点速查

| 用途 | 端点 |
|------|------|
| 最新已合并 PR | `GET /api/v5/repos/{repo}/pulls?state=merged&per_page=1&access_token={TOKEN}` |
| PR 评论 | `GET /api/v5/repos/{repo}/pulls/{num}/comments?per_page=50&access_token={TOKEN}` |
| Jenkins build 元数据 | `GET https://ci.openeuler.openatom.cn/job/.../trigger/job/{repo}/{build}/api/json` |
| Jenkins console 日志 | `GET https://ci.openeuler.openatom.cn/job/.../trigger/job/{repo}/{build}/consoleText` |
