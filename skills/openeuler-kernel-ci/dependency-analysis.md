# OpenEuler 5仓库 依赖项管理方式分析

**分析日期**: 2026-06-09
**核心问题**: 各仓库构建依赖如何获取？手动下载？OBS？GitCode/Gitee？

---

## 总览

| 仓库 | 主要依赖源 | 是否使用 OBS | 是否手动下载 | 语言生态 |
|------|-----------|-------------|-------------|---------|
| **kernel** | Docker 镜像预装 + 自包含构建 | ❌ | ❌ | C (Kconfig/Makefile) |
| **iSulad** | **dnf (Huawei Cloud 镜像)** + **git clone (Gitee)** | ❌ | ❌ | C/C++ (CMake) |
| **bishengjdk-8** | Docker 镜像预装 + autoconf 系统库检测 | ❌ | ❌ (有 wget 能力但未启用) | Java (autoconf) |
| **A-Tune** | **Go modules (vendor)** + **git clone (Gitee)** + pip3 | ❌ | ❌ | Go (go.mod) |
| **stratovirt** | **Cargo/crates.io** + **yum** + GitHub Actions apt | ❌ | ❌ | Rust (Cargo.toml) |

> **结论：五个仓库全部不依赖 OBS，不手动下载。依赖来自系统包管理器 + Git 克隆 + 语言包管理器。**

---

## 各仓库详细分析

### 1. kernel — 自包含 Linux 内核构建

```
依赖模型: Docker 镜像预装 → Kconfig/Makefile 自包含构建
```

| 依赖层 | 来源 | 说明 |
|--------|------|------|
| 交叉编译工具链 | Docker 镜像 (`swr.cn-north-4/openeuler-embedded/openeuler-container`) | gcc, binutils, make 等预装在容器中 |
| 内核配置 | Kconfig (`.config`) | 内核自带配置系统 |
| 构建系统 | Makefile + Makefile.oever | 开源内核标准构建 |
| 外部依赖 | **无** | kernel 不依赖外部库 |

**方式**: 基础设施在 Docker 镜像中预装好所有工具链，CI 流水线启动容器后直接 `make`，无需任何包管理或下载操作。

---

### 2. iSulad — dnf 安装 + Git 克隆混合

```
依赖模型: dnf/yum (Huawei Cloud 镜像) + git clone (Gitee) + pip3
```

#### 系统包（dnf install）

来源：`repo.huaweicloud.com/openeuler`（华为云 openEuler 镜像，由 `pr-gateway.sh` 替换 repo 地址）

| 阶段 | 包 | 来源 |
|------|----|------|
| 构建工具 | cmake, gcc-c++, make, git, patch, doxygen | dnf → Huawei Cloud |
| 运行时库 | grpc, protobuf, libcurl, sqlite, libseccomp, libcap, libselinux, systemd, libarchive, device-mapper, libwebsockets, yajl, libevhtp, libevent, ncurses | dnf → Huawei Cloud |
| 测试框架 | gtest-devel, gmock-devel | dnf → Huawei Cloud |
| Python | meson, ninja | pip3 install |

#### Git 克隆（源码构建）

| 组件 | 仓库 | 说明 |
|------|------|------|
| lcr | `gitee.com/openeuler/lcr.git` | iSulad 容器运行时（核心依赖） |
| cri-tools (crictl) | `gitee.com/duguhaotian/cri-tools.git` | CRI 测试工具 |
| CNI plugins | `gitee.com/duguhaotian/plugins.git` | 容器网络插件 |
| CNI dnsname | `gitee.com/zh_xiaoyu/dnsname.git` | DNS 解析 CNI 插件 |
| cmake | `gitee.com/src-openeuler/cmake.git` | Dockerfile 中源码构建新版 cmake |
| protobuf | `gitee.com/src-openeuler/protobuf.git` | Dockerfile 中源码构建 |
| c-ares | `gitee.com/src-openeuler/c-ares.git` | DNS 解析库 |

**方式**: 系统级依赖通过 `dnf install` 从华为云镜像获取；特殊组件通过 `git clone` 从 Gitee 拉源码本地编译。两者结合，无 OBS 参与。

**RPM 包构建** (`iSulad.spec`):
- `BuildRequires`: 声明编译依赖 → openEuler RPM 仓库自动解析
- 通过 `rpmbuild` 或 `dnf builddep` 安装

---

### 3. bishengjdk-8 — 自包含 Java/OpenJDK 构建

```
依赖模型: Docker 镜像预装 JDK + autoconf 检测系统库
```

| 依赖层 | 来源 | 说明 |
|--------|------|------|
| Boot JDK | Docker 镜像预装 | 需要一个已安装的 JDK 来编译新 JDK |
| 系统库 | autoconf (`common/autoconf/libraries.m4`) | 自动检测已安装的 C 库 |
| 构建系统 | autoconf + Makefile | OpenJDK 标准构建 |
| 外部下载 | `builddeps.m4` 支持 wget/ftp | **能力存在但未被 CI 使用** |

**方式**: 与 kernel 相同——Docker 容器中预装所有依赖（Boot JDK、GCC、CUPS、X11、ALSA 等），CI 流水线启动容器后直接 `./configure && make`。

`builddeps.m4` 文件包含通过 wget/ftp 从私有服务器下载构建依赖的能力，但这是 OpenJDK 上游的标准机制，在 openEuler CI 环境中不被触发。

---

### 4. A-Tune — Go Modules + Git Clone

```
依赖模型: Go modules (vendor) + git clone (Gitee) + pip3
```

#### Go 依赖（go.mod, -mod=vendor）

```
go 1.14

require (
    github.com/antlr/antlr4       // 语法解析器
    github.com/bndr/gotabulate    // 表格格式化
    github.com/go-xorm/xorm       // ORM
    github.com/mattn/go-sqlite3   // SQLite 驱动
    github.com/sirupsen/logrus    // 日志
    github.com/urfave/cli         // CLI 框架
    google.golang.org/grpc        // gRPC
    gopkg.in/yaml.v2              // YAML 解析
    ...
)
```

使用 `-mod=vendor` 标志 → 所有 Go 依赖已 **vendored（打包在仓库内）**，构建时不需要网络。

#### Python 依赖

| 组件 | 方式 | 来源 |
|------|------|------|
| A-Tune-Collector | `git clone` → `python3 setup.py install` | `gitee.com/openeuler/A-Tune-Collector.git` |
| atune-collector | pip3 install/uninstall | PyPI / 系统 pip |

#### RPM 构建

```makefile
rpm:
    rpmbuild -ba misc/atune.spec
```

**方式**: Go 依赖 vendored 在仓库内（离线构建），Collector 通过 git clone 从 Gitee 拉取。无 OBS 参与。

---

### 5. stratovirt — Cargo + yum + GitHub Actions

```
依赖模型: Cargo (crates.io) + yum + apt (GitHub Actions)
```

#### Rust 依赖（Cargo.toml）

195 个传递依赖（Cargo.lock），核心直接依赖：

```toml
[dependencies]
thiserror = "1.0"     # 错误处理
anyhow = "1.0"        # 错误处理
log = "0.4"           # 日志
machine = { path = "machine" }           # 本地子 crate
machine_manager = { path = "machine_manager" }
util = { path = "util" }
trace = { path = "trace" }
hisysevent = { path = "hisysevent" }
```

- Rust 依赖从 **crates.io** 下载（`cargo build` 自动处理）
- 5 个子 crate 通过 `path =` 本地引用

#### 系统依赖

| 环境 | 命令 | 包 |
|------|------|----|
| openEuler Jenkins | `yum install` | pixman-devel, libcap-ng-devel, cyrus-sasl-devel, pulseaudio, clang, gtk3-devel, libusbx, alsa-lib-devel |
| GitHub Actions | `apt install` | musl-tools |
| GitHub Actions | `actions-rs/toolchain` | Rust 1.64.0, musl targets |

#### 特殊：OpenHarmony 构建

`build.rs` 中检测 `OHOS_SDK` 环境变量 → 使用 OpenHarmony SDK 的 sysroot 进行交叉编译。这是通过环境变量指向本地路径，不通过网络下载。

**方式**: Rust crate 从 crates.io 自动下载，系统库通过 yum/apt 安装。GitHub Actions 中通过 `actions-rs/toolchain` 安装 Rust 工具链。无 OBS 参与。

---

## 结论对比

```
依赖来源分布：

kernel:
  └── Docker 镜像预装 100%

iSulad:
  ├── dnf/yum (Huawei Cloud openEuler 镜像) ~70%
  ├── git clone (Gitee)                       ~25%
  └── pip3                                     ~5%

bishengjdk-8:
  └── Docker 镜像预装 100%

A-Tune:
  ├── Go modules vendor (离线)                ~60%
  ├── git clone (Gitee)                       ~30%
  └── pip3                                    ~10%

stratovirt:
  ├── Cargo/crates.io                         ~60%
  ├── yum/apt                                  ~35%
  └── actions-rs/toolchain (GitHub)            ~5%
```

### 关键发现

1. **OBS（Open Build Service）**: 五个仓库**全部不使用** OBS。openEuler 的 OBS 实例 (`build.openeuler.org`) 用于 RPM 包的分发构建，但 CI 门禁流水线不依赖它。

2. **手动下载**: **不存在**。所有依赖通过包管理器或 git clone 自动化获取。

3. **实际依赖获取路径**:
   - **系统包**: `repo.huaweicloud.com/openeuler` 镜像（通过 dnf/yum）
   - **Git 源码**: `gitee.com/openeuler/*` 和 `gitee.com/src-openeuler/*`
   - **语言生态**: crates.io (Rust) / GitHub (Go, vendored) / PyPI (Python)
   - **Docker 镜像**: `swr.cn-north-4.myhuaweicloud.com` (Huawei Cloud SWR)

4. **GitCode 的角色**: 仅为源码托管和 PR/MR 管理平台。**构建依赖不从 GitCode 下载**（iSulad 的 git clone 指向的是 Gitee，不是 GitCode）。

5. **基础设施层**: embedded-ci 的 Docker 镜像 (`openeuler-embedded/openeuler-container`) 预装了编译工具链和常用库，使得 kernel 和 bishengjdk-8 可以"零依赖启动"直接构建。
