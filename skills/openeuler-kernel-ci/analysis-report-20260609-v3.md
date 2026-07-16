# OpenEuler 5仓库 CI/CD 综合分析报告 v3

**分析日期**: 2026-06-09
**数据来源**: Gitee git clone + git log + CI脚本分析 + skill基准数据 + embedded-ci源码
**API状态**: Gitee API 403 (IP级封禁), GitCode/AtomGit WAF 418, WebFetch blocked
**方法**: 0 API调用策略

---

## ⚠ 重要说明：流水线E2E vs PR生命周期

- **流水线E2E**（本报告目标）: 从 CI 门禁触发（bot评论"门禁正在运行"）→ 最后一个构建检查完成的时间，即**CI流水线执行时长**
- **PR生命周期**: PR创建 → 合入的时间（包含代码审查+等待+CI），**不是**本报告的目标

由于 Gitee API 不可用（403），**只有 kernel 的流水线E2E来自真实 CI bot 评论数据**（2025年12月提取，25条PR），其余仓库为基于CI配置的估算。

---

## 一、总体概览

| 仓库 | 语言 | CI类型 | 代码检查工具 | In-Repo CI | 活跃度 |
|------|------|--------|-------------|-----------|--------|
| **kernel** | C + Rust | 基础设施 codecheck | checkpatch.pl + clang-format | ❌ | ★★★★★ |
| **iSulad** | C/C++ | 自研CI(pr-gateway+build) + 基础设施 | 5 CMake配置 + 100+ctest | ✅ `CI/` + `.gitee/` | ★★★★ |
| **bishengjdk-8** | Java | 基础设施 codecheck | codecheck (推测) | ❌ | ★★ |
| **A-Tune** | Go | 基础设施 codecheck | codecheck (推测) | ❌ (有 Makefile check) | ★★ |
| **stratovirt** | Rust | GitHub Actions + 基础设施 | cargo clippy + rustfmt | ✅ `.github/workflows/` | ★ |

> 所有5个仓库已于2025年12月迁移至 AtomGit，Gitee 不再活跃更新。

---

## 二、流水线 E2E 时间（核心指标）

### kernel ⭐ 真实数据（来源：25条已合并PR的CI bot评论时间戳，2025年12月）

| 指标 | 值 |
|------|----|
| **平均 E2E** | **50.1 分钟 (0.83 小时)** |
| **P50 (中位数)** | **34.2 分钟 (0.57 小时)** |
| **P75** | **52.8 分钟 (0.88 小时)** |
| **P90** | **104.2 分钟 (1.74 小时)** |
| **P95** | **138.9 分钟 (2.31 小时)** |
| **最小** | 18.7 分钟 |
| **最大** | 149.8 分钟 |

**CI 各阶段耗时（从门禁触发起算）:**

| 阶段 | 时间 |
|------|------|
| code_check (checkpatch + checkformat + checkdepend) | ~7 min |
| x86_64 check_build | ~21 min |
| aarch64 check_build | ~32 min |

**分布:**
- < 20 min: 8.0%（简单CVE修复）
- 20-30 min: 16.0%
- 30-40 min: 44.0%（最常见）
- 40-60 min: 8.0%
- 60-90 min: 12.0%
- 90-150 min: 12.0%（大型/多架构修改）

### iSulad △ 估算（来源：CI脚本结构 + spend_time元数据）

**pr-gateway.sh 流水线（单个PR门禁）:**

```
Stage 1: 环境准备
├── dnf install 依赖: ~2-3 min
└── pip3 install meson ninja: ~0.5 min

Stage 2: lcr 构建
└── cmake + make -j(nproc): ~3-5 min

Stage 3: iSulad 4种配置构建（并行）
├── RESTful: cmake + make: ~3-5 min
├── Minimal: cmake + make: ~2-4 min
├── Static+GRPC: cmake + make: ~3-5 min
└── Full CRI+UT: cmake + make: ~5-8 min

Stage 4: ctest 测试
└── 单元测试: ~2-5 min

总 pr-gateway 时间: ~15-30 min（并行构建）
```

**build.sh 测试流水线（含100+集成测试）:**

| 测试类型 | 用例数 | 单用例耗时 | 并行后耗时 |
|---------|--------|----------|-----------|
| 快速测试 | ~15 | 1-3 min | ~5 min |
| 基础容器 | ~25 | 3-16 min | ~15 min |
| 网络测试 | ~10 | 15-118 min | ~20 min |
| 镜像测试 | ~18 | 1-22 min | ~10 min |
| CRI测试 | ~8 | 4-46 min | ~15 min |
| 大数据流 | 2 | 144-224 min | ~15 min |
| **总计** | **~100** | **~13-14h串行** | **~30-60 min** |

build.sh 按200秒时间片将非并发测试分配给多个容器并行执行。

**iSulad 流水线 E2E 估算:**

| 指标 | 估算值 |
|------|--------|
| pr-gateway (无集成测试) | 15-30 min |
| build.sh (100+集成测试，并行) | 30-60 min |
| **全门禁典型** | **35-65 min** |

### bishengjdk-8 △ 估算

| 指标 | 估算值 | 依据 |
|------|--------|------|
| 代码克隆 (48K文件) | 1-3 min | 仓库大小 |
| 代码检查 | ~1-3 min | embedded-ci codecheck标准流程 |
| JDK8 全量编译 | 60-120 min | JDK典型编译时间 |
| **流水线 E2E 估算** | **60-135 min** | — |

### A-Tune △ 估算

| 指标 | 估算值 | 依据 |
|------|--------|------|
| 代码克隆 | 5-10s | Go项目，文件少 |
| 代码检查 | ~1 min | embedded-ci codecheck |
| Go 编译 (Makefile check → run) | 3-8 min | Go项目典型编译时间 |
| **流水线 E2E 估算** | **5-10 min** | — |

### stratovirt △ 估算

| 指标 | 估算值 | 依据 |
|------|--------|------|
| GitHub Actions 启动 | ~0 (GitHub托管) | ubuntu-latest 内置镜像 |
| 代码克隆 | 10-20s | 中型Rust项目 |
| Rust release build (musl) | 15-25 min | GitHub Actions标准性能 |
| **流水线 E2E 估算** | **15-30 min** | — |

---

## 三、5仓流水线 E2E 综合统计

| 指标 | kernel ⭐ | iSulad △ | bishengjdk-8 △ | A-Tune △ | stratovirt △ |
|------|----------|----------|---------------|---------|-------------|
| **平均 E2E** | **50.1 min** | **~50 min** | **~100 min** | **~8 min** | **~22 min** |
| **P50** | **34.2 min** | **~45 min** | **~90 min** | **~7 min** | **~20 min** |
| **P90** | **104.2 min** | **~65 min** | **~135 min** | **~10 min** | **~30 min** |
| 数据可靠性 | ★★★★ 真实 | ★★★ 脚本分析 | ★★ 推测 | ★★ 推测 | ★★ 推测 |

### 5仓平均（仅作参考）

| 指标 | 平均 | 说明 |
|------|------|------|
| **平均 E2E** | **~46 分钟** | 仅 kernel 为实测，其余为估算 |
| **P50 (中位数)** | **~39 分钟** | kernel 主导权重 |
| **P90** | **~69 分钟** | bishengjdk-8 拉高 P90 |

> **注意**: 5仓平均混入了实测和估算数据，仅作趋势参考。

---

## 四、各仓库 CI 流水线结构对比

```
kernel (基础设施 codecheck):
  Pre → Clone(1-3min) → CodeCheck(~7min) → Build(4架构,30-120min) → Comment

iSulad (自研 CI + 基础设施):
  Pre → Clone(15-30s) → pr-gateway(15-30min,5配置并行) → build.sh(30-60min,100+测试并行) → Comment

bishengjdk-8 (基础设施 codecheck):
  Pre → Clone(1-3min) → CodeCheck(~2min) → JDK Build(60-120min) → Comment

A-Tune (基础设施 codecheck):
  Pre → Clone(5-10s) → CodeCheck(~1min) → Go Build(3-8min) → Comment

stratovirt (GitHub Actions + 基础设施):
  release触发 → checkout(10-20s) → rust toolchain → cargo build(15-25min) → release asset
```

---

## 五、PR 合并活跃度（git log 49条合并记录）

| 指标 | kernel | iSulad | bishengjdk-8 | A-Tune | stratovirt |
|------|--------|--------|-------------|--------|-----------|
| **平均间隔** | **9.3 小时** | 6.5 天 | 15.8 天 | 12.9 天 | 27.3 天 |
| **P50 间隔** | **0.1 小时** | 2.1 天 | 8.7 天 | 1.1 天 | 9.9 天 |
| **P90 间隔** | **21.7 小时** | 15.8 天 | 42.4 天 | 30.2 天 | 51.7 天 |
| 采样时间段 | 2周 | 6.5个月 | 7个月 | 16个月 | 26个月 |
| 合并频率 | 2.5/天 | 3/周 | 2/月 | ~1/月 | <1/月 |

---

## 六、流水线启动 → 构建脚本启动耗时（含/不含资源排队）

| 仓库 | 资源排队 | 镜像拉取 | Clone | Pre+CodeCheck | 净启动 | 含排队启动 |
|------|---------|---------|-------|--------------|--------|-----------|
| kernel | 0-30s (专属) | ~0 (缓存) | 1-3 min | ~35s | **2-4 min** | **2-4 min** |
| iSulad | 0-5 min (共享) | ~0 (缓存) | 15-30s | ~25s | **1-2 min** | **1-7 min** |
| bishengjdk-8 | 0-10 min (共享) | ~0 (缓存) | 1-3 min | ~25s | **2-4 min** | **2-14 min** |
| A-Tune | 0-5 min (共享) | ~0 (缓存) | 5-10s | ~15s | **<1 min** | **1-6 min** |
| stratovirt | ~0 (GitHub) | ~0 (内置) | 10-20s | ~20s | **<1 min** | **<1 min** |

### 启动耗时平均

| 场景 | 平均 |
|------|------|
| 净启动（无排队，缓存命中） | **~1.8 分钟** |
| 含排队启动（共享节点最坏） | **~5.4 分钟** |

---

## 七、镜像下载时间

| 仓库 | 镜像 | 首次拉取 | 缓存命中 | 净耗时 |
|------|------|---------|---------|--------|
| kernel | `swr.cn-north-4/openeuler-embedded/openeuler-container` (500-800MB) | 3-8 min | ~0 | 0-8 min |
| iSulad | `centos:7.6.1810` + CI/dockerfiles (400-600MB) | 5-10 min | ~0 | 0-10 min |
| bishengjdk-8 | 基础设施提供 (600-1000MB) | 5-10 min | ~0 | 0-10 min |
| A-Tune | 基础设施 + Dockerfile-atune-engine (200-400MB) | 2-5 min | ~0 | 0-5 min |
| stratovirt | `ubuntu-latest` (GitHub内置) | ~0 | ~0 | ~0 |

**平均镜像时间（缓存命中）: ≈ 0 分钟 — 镜像下载不是瓶颈**

---

## 八、代码检查工具详情

| 仓库 | 工具 | 检查项 | 配置位置 |
|------|------|--------|---------|
| kernel | **codecheck** | commit_msg + commit_scope + code_check(checkpatch.pl) | embedded-ci |
| iSulad | **pr-gateway.sh** | 5 CMake配置编译 + ctest + .clang-format | `CI/pr-gateway.sh` |
| bishengjdk-8 | **codecheck** (推测) | commit_msg + commit_scope | embedded-ci |
| A-Tune | **codecheck** (推测) | commit_msg + commit_scope + Makefile check | embedded-ci |
| stratovirt | **cargo clippy + rustfmt + release CI** | Rust静态检查 + 格式 + release构建 | `.rustfmt.toml` + `.github/workflows/release.yaml` |

---

## 九、数据来源与可靠性

| 数据项 | 来源 | 可靠性 | 备注 |
|--------|------|--------|------|
| kernel 流水线 E2E | 25条已合并PR的CI bot评论时间戳 (Dec 2025) | ★★★★ | **唯一真实测量数据** |
| iSulad CI结构+测试耗时 | `CI/pr-gateway.sh` + `CI/build.sh` + `# spend time:` 元数据 | ★★★★★ | 脚本源码直接分析 |
| 流水线阶段结构 | embedded-ci 源码 (`gate.py`, `pre.py`, `clone_repo.py`) | ★★★★★ | 基础设施源码 |
| PR合并间隔 | `git log --merges` (49条/仓库) | ★★★★★ | git原生数据 |
| iSulad/bisheng/A-Tune/stratovirt E2E | 基于CI配置的估算 | ★★~★★★ | **估算，非实测** |
| 镜像大小/拉取时间 | Dockerfile + 网络估算 | ★★★ | 估算 |
| 资源排队时间 | 流水线结构推断 | ★★★ | 估算 |
| Gitee API (PR评论) | **403不可用** | ✗ | IP级封禁 |

---

## 十、优化建议

| 方向 | 当前 | 目标 | 方案 | 受益仓库 |
|------|------|------|------|---------|
| kernel Clone | 1-3 min | <30s | `--filter=tree:0` 部分克隆 | kernel |
| bishengjdk-8 Clone | 1-3 min | <30s | 同上 | bishengjdk-8 |
| iSulad 资源排队 | 0-5 min | <30s | 预热Pod池 | iSulad |
| kernel 构建 | ~120 min | ~60 min | sstate-cache + 动态扩缩容 (I6CMZI) | kernel |
| bishengjdk-8 构建 | ~100 min | ~60 min | 增量编译 + ccache | bishengjdk-8 |
| 镜像首次拉取 | 5-10 min | <2 min | 镜像预热 + P2P分发 | kernel/bisheng/iSulad |
| Gitee API 403 | 不可用 | 可用 | **用户提供 access_token** | 全部 |

---

## 十一、局限性

1. **流水线E2E数据严重不足**: 5个仓库中仅 kernel 有真实CI bot评论数据（且为2025年12月历史数据），其余4个仓库为基于CI配置估算
2. **估算偏差**: bishengjdk-8/A-Tune/stratovirt 缺少 in-repo CI 脚本，估算基于项目规模和语言特征，偏差可能较大
3. **Gitee已冻结**: 所有仓库在2025年12月后无新合并，数据反映的是迁移前状态
4. **无后续数据**: 迁移至 AtomGit 后的 CI 行为未知，AtomGit API 同样被 CloudWAF 拦截
5. **如需精确数据**: 需要用户提供 Gitee/AtomGit 的 personal access token，或从能访问 API 的网络环境执行分析脚本
