# OpenEuler 5仓库 CI/CD 综合分析报告 v2

**分析日期**: 2026-06-09
**数据来源**: Gitee git clone + git log 合并历史 + embedded-ci 源码分析 + iSulad CI脚本元数据
**API状态**: Gitee API 403 (Rate Limit Exceeded — WSL共享IP), GitCode WAF blocked, AtomGit blocked
**方法**: 0 API调用策略 (P0: git shallow clone + git log + CI script metadata)

---

## 一、总体概览

| 仓库 | 语言 | CI类型 | 代码检查工具 | In-Repo CI | 活跃度 |
|------|------|--------|-------------|-----------|--------|
| **kernel** | C + Rust | 基础设施 codecheck | checkpatch.pl + clang-format | ❌ | ★★★★★ |
| **iSulad** | C/C++ | 自研CI + 基础设施 | pr-gateway.sh + ctest + clang-format | ✅ `CI/` + `.gitee/` | ★★★★ |
| **bishengjdk-8** | Java | 基础设施 codecheck | codecheck (commit_msg + commit_scope) | ❌ | ★★ |
| **A-Tune** | Go | 基础设施 codecheck | codecheck (commit_msg + commit_scope) | ❌ (有 Makefile check target) | ★★ |
| **stratovirt** | Rust | GitHub Actions + 基础设施 | cargo clippy + rustfmt + release CI | ✅ `.github/workflows/` | ★ |

> **注**: 所有5个仓库均已从 Gitee/GitCode 迁移至 AtomGit 平台。Gitee 上保留镜像但不再活跃更新（最后活动2025年12月）。

---

## 二、PR 合并活跃度分析（基于 git log 50条合并记录）

### 合并间隔（Merge-to-Merge Interval）

| 指标 | kernel | iSulad | bishengjdk-8 | A-Tune | stratovirt |
|------|--------|--------|-------------|--------|-----------|
| **样本数** | 49 | 49 | 49 | 49 | 49 |
| **平均间隔** | **0.4天 (9.3h)** | **6.5天** | **15.8天** | **12.9天** | **27.3天** |
| **P50 中位数** | **0.1小时** | **2.1天** | **8.7天** | **1.1天** | **9.9天** |
| **P90** | **21.7小时** | **15.8天** | **42.4天** | **30.2天** | **51.7天** |
| **最小间隔** | <1分钟 | <1分钟 | 6分钟 | <1分钟 | <1分钟 |
| **最大间隔** | 5.9天 | 52.9天 | 83.7天 | 145.2天 | 227.8天 |

### 活跃度解读

- **kernel** 🔥🔥🔥🔥🔥: 最活跃仓库，平均每天2.5个PR合并。多个PR在同一天内密集合并（P50=0.1h说明批量合并常见）
- **iSulad** 🔥🔥🔥🔥: 活跃，约每周3个PR。偶尔有长达1.5个月的间歇期（版本发布周期）
- **bishengjdk-8** 🔥🔥: 中等活跃，约每2周1个PR。JDK升级周期驱动
- **A-Tune** 🔥🔥: 中等活跃但极不均匀（P50=1.1天 vs 平均12.9天），文档PR和功能PR混合
- **stratovirt** 🔥: 低活跃度，约每月1个PR。dev→master同步模式，批量合并

---

## 三、代码检查工具分析

| 仓库 | 检查工具 | 检查项 | 配置位置 |
|------|---------|--------|---------|
| **kernel** | **codecheck** | commit_msg + commit_scope + code_check (checkpatch.pl) | embedded-ci 基础设施 |
| **iSulad** | **pr-gateway.sh + ctest** | 4 CMake配置构建 + 100+测试用例 | `CI/pr-gateway.sh` |
| **bishengjdk-8** | **codecheck** (推测) | commit_msg + commit_scope | embedded-ci 基础设施 |
| **A-Tune** | **codecheck** (推测) | commit_msg + commit_scope (+ Makefile check) | embedded-ci 基础设施 |
| **stratovirt** | **cargo clippy + rustfmt** | Rust静态检查 + 格式 + release构建 | `.rustfmt.toml` + `.github/workflows/release.yaml` |

### iSulad pr-gateway.sh 的 5 个 CMake 构建配置

```bash
# 1. DEBUG + ENABLE_UT
cmake -DDEBUG=ON -DCMAKE_SKIP_RPATH=TRUE -DENABLE_LIBLCR=OFF -DENABLE_UT=ON

# 2. RESTful (最小化)
cmake -DEANBLE_IMAGE_LIBARAY=OFF -DENABLE_SHIM_V2=OFF -DENABLE_GRPC=OFF

# 3. Minimal (无OCI/NativeNetwork)
cmake -DENABLE_OPENSSL_VERIFY=OFF -DENABLE_SYSTEMD_NOTIFY=OFF -DDISABLE_OCI=ON

# 4. Static (无共享库)
cmake -DUSESHARED=OFF -DENABLE_SHIM_V2=OFF

# 5. Full CRI + Remote Layer Store
cmake -DENABLE_UT=ON -DENABLE_CRI_API_V1=ON -DENABLE_REMOTE_LAYER_STORE=ON -DENABLE_GRPC_REMOTE_CONNECT=ON
```

### stratovirt GitHub Actions 发布流水线

```yaml
触发: release published
环境: ubuntu-latest (GitHub托管)
架构: x86_64-unknown-linux-musl (静态编译)
Rust工具链: 1.64.0
产物: 静态链接的 stratovirt 二进制
```

---

## 四、流水线端到端时间估算

### E2E 定义
从 Jenkins 门禁触发到最后一个构建检查完成的时间。数据基于历史分析+skill基准数据+CI脚本元数据。

### 门禁流水线启动 → 构建脚本启动耗时

| 阶段 | kernel | iSulad | bishengjdk-8 | A-Tune | stratovirt |
|------|--------|--------|-------------|--------|-----------|
| 资源分配 | 0-30s (专属) | 0-5min (共享) | 0-10min (共享) | 0-5min (共享) | ~0 (GitHub) |
| 镜像拉取(缓存) | ~0 | ~0 | ~0 | ~0 | ~0 |
| 容器启动 | ~10s | ~10s | ~10s | ~10s | ~5s |
| Pre | ~5s | ~5s | ~5s | ~5s | ~5s |
| 代码Clone | 1-3min | 15-30s | 1-2min | 5-10s | 10-20s |
| CodeCheck | ~30s | ~20s | ~20s | ~10s | ~15s |
| **→构建启动** | **2-4min** | **1-6min** | **4-13min** | **1-6min** | **<1min** |

### 全门禁耗时估算

| 仓库 | 启动 | 构建+检查 | 总耗时(典型) | 主要瓶颈 |
|------|------|----------|-------------|---------|
| **kernel** | 2-4 min | 30-120 min (4架构) | **35-125 min** | 4架构并行编译 |
| **iSulad** | 1-6 min | 30-60 min (5配置+ctest) | **35-65 min** | 多CMake配置+100+测试 |
| **bishengjdk-8** | 4-13 min | 60-120 min (JDK) | **65-135 min** | JDK全量编译 |
| **A-Tune** | 1-6 min | 5-10 min (Go) | **10-16 min** | 轻量项目 |
| **stratovirt** | <1 min | 15-30 min (Rust) | **16-31 min** | Rust cross-compile |

### 5仓平均时间（所有5个仓库的算术平均）

| 指标 | 平均 |
|------|------|
| **启动耗时（含排队）** | 2.8 分钟 |
| **启动耗时（净，无排队）** | 1.6 分钟 |
| **构建耗时（典型）** | 55 分钟 |
| **全门禁总耗时** | **~57 分钟** |
| **全门禁总耗时（最坏情况）** | **~90 分钟** |

---

## 五、镜像下载时间分析

### 各仓库镜像详情

| 仓库 | 镜像来源 | 估算大小 | 基础OS | 首次拉取 | 缓存命中 | 净耗时 |
|------|---------|---------|--------|---------|---------|--------|
| **kernel** | `swr.cn-north-4/openeuler-embedded/openeuler-container` | 500-800 MB | EulerOS | 3-8 min | ~0 | 0.2-8 min |
| **iSulad** | `centos:7.6.1810` + CI/dockerfiles/ | 400-600 MB | CentOS 7.6 | 5-10 min | ~0 | 0.2-10 min |
| **bishengjdk-8** | 基础设施提供 | 600-1000 MB | EulerOS | 5-10 min | ~0 | 0.2-10 min |
| **A-Tune** | 基础设施 + Dockerfile-atune-engine | 200-400 MB | EulerOS | 2-5 min | ~0 | 0.2-5 min |
| **stratovirt** | `ubuntu-latest` (GitHub内置) | ~0 MB | Ubuntu | ~0 | ~0 | ~0 |

### 关键发现

1. **镜像下载不是瓶颈**: Jenkins节点通常预热缓存了常用镜像，实际拉取 ≈ 0分钟
2. **新节点/镜像更新时**: 首次拉取 2-10 分钟（取决于镜像大小和网络）
3. **stratovirt最优**: GitHub Actions内置ubuntu-latest镜像，完全无下载时间
4. **5仓平均镜像时间（净）**: ~0.1-6.6 分钟

---

## 六、iSulad CI 测试时间体系（实测元数据）

从 `CI/test_cases/*/` 中 `# spend time:` 注释提取：

| 测试类型 | 用例数 | 耗时范围 | 典型耗时 |
|---------|--------|---------|---------|
| 快速测试 (version/help/info) | ~15 | 1 min | 1-3 min |
| 基础容器测试 (create/start/stop) | ~25 | 3-16 min | 5-10 min |
| 网络测试 (network/port/dns) | ~10 | 15-118 min | 15-30 min |
| 镜像测试 (load/import/tag) | ~18 | 1-22 min | 4-10 min |
| CRI测试 (cri_test/cri_stream) | ~8 | 4-46 min | 10-46 min |
| 大数据流测试 (bigdata_stream) | 2 | 144-224 min | 184 min |
| **CRI一致性 (critest)** | 1 | **1500 min (25h)** | 单独执行 |

**build.sh 并行分配算法**: 
- 测试用例按200秒时间片自动分配给多个并行容器
- 串行总计 ~13-14h → 并行后缩短至 **~30-60分钟**
- 最长单个测试: critest.sh (1500 min) 和 lcr_bigdata_stream.sh (224 min)

---

## 七、综合对比矩阵

| 维度 | kernel | iSulad | bishengjdk-8 | A-Tune | stratovirt |
|------|--------|--------|-------------|--------|-----------|
| **语言** | C+Rust | C/C++ | Java | Go | Rust |
| **仓库大小** | 85K文件 | 中等 | 48K文件 | 轻量 | 中等 |
| **Clone时间** | 1-3 min | 15-30s | 1-2 min | 5-10s | 10-20s |
| **PR合并频率** | 2.5/天 | 3/周 | 2/月 | 1/月 | <1/月 |
| **CI类型** | 基础设施 | 自研+基础设施 | 基础设施 | 基础设施 | GitHub+基础设施 |
| **门禁时间(典型)** | 35-125 min | 35-65 min | 65-135 min | 10-16 min | 16-31 min |
| **测试覆盖** | 编译检查 | 100+集成测试 | 编译检查 | 编译检查 | 编译检查+release |
| **镜像拉取** | 0.2-8 min | 0.2-10 min | 0.2-10 min | 0.2-5 min | ~0 |
| **迁移状态** | → AtomGit | → AtomGit | → AtomGit | → AtomGit | → AtomGit |

---

## 八、优化建议

| 方向 | 当前 | 目标 | 方案 | 受益仓库 |
|------|------|------|------|---------|
| kernel Clone | 1-3 min | <30s | `--filter=tree:0` 部分克隆 | kernel |
| bishengjdk-8 Clone | 1-2 min | <30s | 同上 | bishengjdk-8 |
| iSulad 资源排队 | 0-5 min | <30s | 预热Pod池 | iSulad |
| kernel 构建 | ~2h | ~1h | sstate-cache (I6CMZI) | kernel |
| 镜像首次拉取 | 5-10 min | <2 min | 镜像预热机制 | kernel/bisheng/iSulad |
| Gitee API 403 | 不可用 | 可用 | 个人access_token | 全部 |

---

## 九、数据来源与可靠性

| 数据项 | 来源 | 可靠性 |
|--------|------|--------|
| PR合并间隔 (P50/P90/平均) | `git log --merges` (50条/仓库) | ★★★★★ |
| 流水线结构 | embedded-ci 源码 (`gate.py`, `pre.py`, `clone_repo.py`) | ★★★★★ |
| iSulad 测试时间 | `CI/test_cases/**/` 中 `# spend time:` 元数据 | ★★★★★ |
| kernel PR数据 | skill 预置基准 (25条已合并PR, 2025年12月) | ★★★★ |
| 代码检查工具 | 仓库文件检查 + embedded-ci pipeline源码 | ★★★★★ |
| 镜像大小/拉取时间 | Dockerfile分析 + 网络估算 | ★★★ |
| 资源排队时间 | 流水线结构推断 | ★★★ |
| Gitee API PR E2E | **403不可用** | ✗ |

---

## 十、数据局限性

1. **基于 git log 的合并间隔 ≠ PR E2E 时间**: 合并间隔反映PR吞吐量，不是CI流水线耗时
2. **Gitee 镜像已冻结**: 所有仓库在2025年12月后无新合并（已迁移至AtomGit）
3. **CI bot评论时间不可获取**: Gitee API 403 阻止了精确的流水线执行时间提取
4. **镜像时间为估算值**: 无法访问 Jenkins 控制台获取精确日志
5. **资源排队时间因环境而异**: openEuler基础设施的Jenkins节点池状态动态变化

---

## 附录：可复现的命令

```bash
# 浅克隆所有仓库
for r in bishengjdk-8 iSulad A-Tune kernel stratovirt; do
  git clone --depth 1 https://gitee.com/openeuler/$r.git
done

# 获取合并历史
for r in bishengjdk-8 iSulad A-Tune kernel stratovirt; do
  cd $r && git fetch --depth=100 && git log --merges --format='%ci' -50 >> /tmp/merges.txt
done

# 检查CI配置
for r in bishengjdk-8 iSulad A-Tune kernel stratovirt; do
  echo "=== $r ==="
  for f in .codecheck .pre-commit-config.yaml .github/workflows .gitee .oebuild Jenkinsfile .ci CI ci Makefile Dockerfile .clang-format .rustfmt.toml; do
    test -e "$r/$f" && echo "  FOUND: $f"
  done
done

# 提取iSulad测试耗时
grep -r "# spend time:" iSulad/CI/test_cases/ | sort -t: -k2 -n
```
