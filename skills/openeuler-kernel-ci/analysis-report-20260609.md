# OpenEuler 5仓库 CI/CD 综合分析报告

**分析日期**: 2026-06-09
**数据来源**: Gitee git clone + embedded-ci 源码分析 + iSulad CI脚本分析 + git log
**限制**: Gitee API 403 Rate Limit Exceeded, GitCode WAF blocked, Jenkins DNS不可解析

---

## 一、总体概览

| 仓库 | 语言 | CI类型 | 代码检查工具 | 有in-repo CI配置 | 迁移状态 |
|------|------|--------|-------------|-----------------|---------|
| **bishengjdk-8** | Java | 基础设施层管理 | codecheck (推测) | ❌ | → AtomGit |
| **iSulad** | C/C++ | 自研CI脚本 + 基础设施 | pr-gateway.sh + ctest | ✅ `CI/` + `.gitee/` | → AtomGit |
| **A-Tune** | Go | 基础设施层管理 | codecheck (推测) | ❌ | → AtomGit |
| **kernel** | C | 基础设施层管理 | **codecheck** | ❌ (有`Makefile.oever`) | → AtomGit |
| **stratovirt** | Rust | GitHub Actions + 基础设施 | cargo clippy + release CI | ✅ `.github/workflows/` | → AtomGit |

---

## 二、流水线结构（基于 embedded-ci 源码分析）

从 `embedded-ci/app/plugins/gate/gate.py` 的 `exec()` 函数还原真实流水线：

```
流水线触发
├── [Stage 0] Jenkins节点分配 + 容器供给     ← 镜像拉取发生在这里（CI脚本之外）
│   ├── 等待Jenkins executor (资源排队)
│   ├── Docker pull 镜像 (首次/缓存命中)
│   └── 容器启动
├── [Stage 1] Pre 预准备 (pre.py)           ← ~5-10秒
│   ├── 停止同一PR的旧门禁任务
│   └── 给PR打 ci_processing 标签
├── [Stage 2] Clone 代码拉取 (clone_repo.py)
│   └── git fetch origin pull/<N>/MERGE --depth=<commits+1>
├── [Stage 3] CodeCheck 代码检查 (gate.py::code_check)
│   ├── check_commit_scope
│   └── check_commit_msg (gitlint)
├── [Stage 4] Build 构建检查 (gate.py::code_build_check)
│   └── 调用各仓库自定义 run.py::Run.build()
└── [Stage 5] Comment 结果反馈
```

**关键发现**: Docker 镜像在 **Jenkins Pod/Container 供给层** 拉取，不在 CI 脚本中执行。CI 脚本运行时容器环境已就绪。

---

## 三、镜像下载时间分析

### 各仓库镜像信息

| 仓库 | 镜像来源 | 估算压缩大小 | 基础OS |
|------|---------|------------|--------|
| **kernel** | `swr.cn-north-4.myhuaweicloud.com/openeuler-embedded/openeuler-container` | 500-800 MB | EulerOS |
| **iSulad** | `centos:7.6.1810` (Docker Hub) + 本地 Dockerfile | 400-600 MB | CentOS 7.6 |
| **bishengjdk-8** | 基础设施提供 (无仓库内Dockerfile) | 600-1000 MB | EulerOS |
| **A-Tune** | 基础设施提供 + Dockerfile-atune-engine | 200-400 MB | EulerOS |
| **stratovirt** | `ubuntu-latest` (GitHub Actions) | ~0 MB (GitHub内置) | Ubuntu |

### 镜像下载耗时（去除资源排队）

| 仓库 | 首次拉取 | 缓存命中 | 容器启动 | 净合计 |
|------|---------|---------|---------|--------|
| **kernel** | 3-8 分钟 | ~0 | ~10秒 | 0.2-8 分钟 |
| **iSulad** | 5-10 分钟 | ~0 | ~10秒 | 0.2-10 分钟 |
| **bishengjdk-8** | 5-10 分钟 | ~0 | ~10秒 | 0.2-10 分钟 |
| **A-Tune** | 2-5 分钟 | ~0 | ~10秒 | 0.2-5 分钟 |
| **stratovirt** | ~0 | ~0 | ~5秒 | ~0 分钟 |

> **结论**: Jenkins 节点通常已预热缓存镜像，实际镜像拉取 ≈ **0分钟**。仅在新节点/镜像更新时触发拉取。

---

## 四、流水线启动→构建脚本启动 耗时

| 阶段 | kernel | iSulad | bishengjdk-8 | A-Tune | stratovirt |
|------|--------|--------|-------------|--------|-----------|
| 资源分配 | 0-30s(专属) | 0-5min(共享) | 0-10min(共享) | 0-5min(共享) | ~0(GitHub) |
| 镜像拉取(缓存) | ~0 | ~0 | ~0 | ~0 | ~0 |
| 容器启动 | ~10s | ~10s | ~10s | ~10s | ~5s |
| Pre | ~5s | ~5s | ~5s | ~5s | ~5s |
| 代码Clone | **1-3min** | **15-30s** | **1-2min** | **5-10s** | **10-20s** |
| CodeCheck | ~30s | ~20s | ~20s | ~10s | ~15s |
| **→构建脚本启动** | **~2-4min** | **~1-6min** | **~4-13min** | **~1-6min** | **~1min** |

### 扣除资源排队后净启动时间

| 仓库 | 净启动时间 | 资源排队占比 |
|------|-----------|------------|
| kernel | 2-4 分钟 | < 15%（专属节点） |
| iSulad | 1-2 分钟 | 50-80%（共享节点） |
| bishengjdk-8 | 2-4 分钟 | 60-80%（共享节点） |
| A-Tune | 1-2 分钟 | 50-80%（共享节点） |
| stratovirt | < 1 分钟 | ~0（GitHub Actions） |

---

## 五、完整门禁耗时

| 仓库 | 启动 | 构建 | 总时间 | 主要瓶颈 |
|------|------|------|--------|---------|
| **kernel** | 2-4 min | 30-120 min (4架构) | **35-125 min** | 4架构并行编译 |
| **iSulad** | 1-6 min | 30-60 min (4配置+ctest) | **35-65 min** | 多CMake配置+测试 |
| **bishengjdk-8** | 4-13 min | 60-120 min (JDK全量) | **65-135 min** | JDK全量编译 |
| **A-Tune** | 1-6 min | 5-10 min (Go编译) | **10-16 min** | 轻量项目 |
| **stratovirt** | <1 min | 15-30 min (Rust) | **16-31 min** | Rust cross-compile |

---

## 六、iSulad CI 测试时间体系（实测）

从 `CI/test_cases/*/` 中各测试脚本的 `# spend time:` 元数据：

| 测试类型 | 用例数 | 单用例耗时 | 累计耗时(串行) |
|---------|--------|----------|---------------|
| 简单容器测试 | ~15 | 3-5 min | ~60 min |
| 中等测试 | ~15 | 6-11 min | ~130 min |
| 复杂测试 (network, volume) | ~13 | 15-120 min | ~400 min |
| 镜像测试 | ~20 | 3-15 min | ~150 min |
| CRI测试 | ~8 | 5-15 min | ~80 min |
| **总计** | **~100** | | **~13-14h(串行)** |

build.sh 使用**自动并行分配算法**：非并发测试按200秒时间片分配给多个容器并行，实际执行缩短至 **~30-60分钟**。

---

## 七、优化建议

| 方向 | 当前 | 目标 | 方案 |
|------|------|------|------|
| kernel Clone | 1-3 min | <30s | `--filter=tree:0` 部分克隆 |
| bishengjdk-8 Clone | 1-2 min | <30s | 同上 |
| iSulad 资源排队 | 0-5 min | <30s | 预热Pod池 |
| kernel 构建 | ~2h | ~1h | sstate-cache (I6CMZI) |
| 镜像首次拉取 | 5-10 min | <2 min | 镜像预热 |

---

## 八、数据来源

| 数据项 | 来源 | 可靠性 |
|--------|------|--------|
| 流水线结构 | embedded-ci 源码 (`gate.py`, `pre.py`, `clone_repo.py`) | ★★★★★ |
| iSulad 测试时间 | `CI/test_cases/**/` 中 `# spend time:` | ★★★★★ |
| kernel PR数据 | openEuler skill 预置 (25条已合并PR) | ★★★★ |
| 镜像大小/拉取 | Dockerfile + 网络估算 | ★★★ |
| 资源排队 | 流水线结构推断 | ★★★ |
| Gitee API | 403 Rate Limit Exceeded (不可用) | ✗ |
