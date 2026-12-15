# SpatialBuildKit

x86-64 Linux 构建 PICO Spatial Android 应用。一个[公开 GHCR 镜像](https://github.com/zk-wz/SpatialBuildKit/pkgs/container/spatialbuildkit)，每份应用检出一个按需启动的工作容器。应用只提交自己的生产、快照和验包规则。构建不需要 IDE、图形桌面、宿主 Android 环境、Windows 服务或头显。

## 日常使用

在接入本工具的**应用仓库根**执行。宿主需要 Git、Python 3.11.4+、支持 `volume-subpath` 的 Docker Engine（Linux amd64 容器）。下载私有组件还需要有对应仓库读取权限的 `gh`。原生 Windows 可以用 `python sbk` 代替 `./sbk`，建议 `git -c core.autocrlf=false clone …`；仅 Linux / WSL2 经过实测。不要在不可信项目中挂入私有组件或设备凭据。

```sh
./sbk init                    # 仅构建；需要接受 Google Android SDK 条款
./sbk debug                   # tmp/sbk/app-debug.apk；可追加 Gradle 参数
./sbk exec bash -c 'rustc -V; java -version'
./sbk seed                    # 可选：首次成功构建后固定共享 Gradle 只读依赖集
./sbk volumes                 # 查看该工作副本的卷名
./sbk stop                    # 释放该 worker 和后台进程，不删卷
```

`image.lock` 固定 GHCR 内容摘要，可匿名拉取。离线已有同配方本地镜像时复用；可用 `./sbk image` 在本地构建，`./sbk image --print` 解析可用镜像名，或显式设置 `SBK_IMAGE`。镜像使用固定的 Arch 存档，包含 JDK 17、Rust、Zig、C/C++ 交叉工具、CMake 和 Meson。Google SDK、NDK、设备工具及业务数据都不发布到镜像。`SPATIAL_JOBS` 默认 4；更改 worker 参数或更新镜像后先 `./sbk stop`。

| 范围 | Docker 持久数据 |
| --- | --- |
| 多项目共享 | `spatial-android-sdk`：SDK 36、Build Tools 35.0.0 / 36.1.0、NDK 30.0.16248370；工作容器只读。`spatial-android-identity` 只存本机 Debug 签名，删除会影响覆盖安装。 |
| 依赖 | `spatial-gradle-dists`、`spatial-crates` 复用下载；`spatial-gradle-seed` 仅首次写入，之后只读。可设置 `SBK_GRADLE_SEED` 换新卷，不在运行中改种子。 |
| 每份检出 | `sbk-<项目>-<路径散列>-work` 保存源码镜像、子模块和原生产物，`-state` 保存各自可写的 Gradle 用户目录、Cargo 配置和输出。源码只读挂载；只同步 Git 跟踪文件及未忽略新文件。忽略的凭据不参与构建。 |
| 每个项目 | `spatial-<项目小写名>-inputs` 只读挂载为 `/inputs`。按应用说明提供受限输入；公开或仓库内可下载项走 `[[asset]]` 及 SHA-256。 |

只清理可复现的单个工作区时，先查 `volumes`，执行 `stop`，确认后仅删对应 `-work` / `-state`。不要对开发机执行全局 prune。源码修改在下一次命令时同步；`exec` 内改源码不回写宿主。交付物在应用的 `tmp/sbk/`，再次生成会替换同名输出。

## 设备

调试工具在宿主运行，不需要 Docker。使用 Node.js 20+、`npm install -g @picoxr/pico-cli` 和 [Platform Tools](https://developer.android.com/tools/releases/platform-tools)。让 `adb` 在 PATH 中可用，也可以通过 `ADB_PATH` 为两个命令选择同一个客户端。使用旧版设备卷的工作站先迁移 ADB 密钥和 PICO 用户资料，移除指向旧 `sbk` 的 `pico-cli` 链接。不要删除签名卷。

```sh
./sbk pico device list --format json
./sbk adb devices -l
./sbk pico app install tmp/sbk/app-debug.apk --replace --device SERIAL
```

Linux 由系统 ADB 监听热插拔。WSL2 可用已附加给 Linux 的 USB，或让 Windows 持有 USB：Windows 上安装 Platform Tools，将 `adb.exe` 放在 WSL PATH（禁用 PATH 继承时可单独为该程序建链接），然后把本仓的 `wsl-adb` 安装为 WSL 的 `adb` 命令。只选择一种方式。后者直接调用 Windows SDK 的客户端，不启动 Linux 服务，不改网络或防火墙。安装、推送、拉取时仅转换本机文件名，设备路径和 shell 参数原样传递。插拔、换端口无需指定总线号或重启容器；多台设备用序列号区分。设备首次授权需在头显确认，不要卸载签名不匹配的应用。

知识服务仍由宿主 PICO CLI 提供，MCP stdio 命令为 `pico-cli knowledge:server`。

## Linux 自部署（无 Docker、无 pacman）

若只需正式版，自部署与 VibeLab 使用同一份源码。快照分发后只需 JDK 17、SDK 36、Build Tools 35.0.0、公开 Gradle/Maven 网络和标准 shell。没有 SDK 时，`./sbk --local init cloud` 可在用户目录安装；不需要 Rust、NDK、Git 子模块或额外安装脚本。额外的 Studio 验包需要 `llvm-readelf`，不在 APK 构建任务内。

```sh
./sbk --local snapshot --pinned       # 只取组件并生成快照：Git、gh、Python 和 Bash 即可
./sbk --local release --pinned        # 生成、编译并验包，复用本机 Gradle 目录
# 或直接在交给平台的独立工程根：
cd tmp/sbk/snapshot && ./gradlew assembleRelease
```

需要从原生源码开发时先装系统依赖。Ubuntu 24.04 x86-64 示例（已有 JDK 17 时可省去 JDK 包）：

```sh
sudo apt-get install openjdk-17-jdk-headless ca-certificates git curl xz-utils unzip zip zstd \
    file build-essential pkg-config patch clang llvm lld cmake ninja-build libssl-dev \
    gcc-aarch64-linux-gnu libc6-dev-arm64-cross bison flex libtool autoconf automake \
    gettext gperf patchelf glslang-tools glslc libvulkan-dev libwayland-dev wayland-protocols \
    libxml-parser-perl libjson-perl python3 python3-venv python3-yaml python3-pil \
    python3-pyelftools python3-zstandard rsync jq
./sbk --local init
./sbk --local debug
```

`--local init` 不修改 shell 启动文件，不执行系统包管理器。默认路径 `~/.local/share/spatialbuildkit`，设置 `SBK_LOCAL_HOME` 可整体搬到指定的空目录。已有 `ANDROID_HOME`、`ANDROID_NDK_HOME`、`CARGO_HOME`、`RUSTUP_HOME` 优先；需要补装时应当可写。私有输入目录用 `SPATIAL_INPUTS`。单独的 rootfs 生产、模拟器和应用商店后台不属于 Android 构建依赖。

## 预制组件、CI 和 VibeLab

应用在 `spatial-build.toml` 固定 `kit`（本仓完整提交）、`repository`、`android`、`producer_inputs` 和 `[release]` 的 `tag` / `manifest_sha256`。应用的 `scripts/spatial-build.sh` 负责 `debug`、`prepare <新目录>`、`snapshot <预制目录> <新目录>` 和 `verify <已构建快照>`。生产端只打包应用允许的输入，不打包开发目录。`producer_inputs` 使用 Git pathspec；原生代码、生成器、版本锁和 gitlink 变更会阻断旧组件复用。

```sh
./sbk prepare                         # 从已提交输入生产 tmp/sbk/prebuilt.{json,tar.gz}
./sbk release --prebuilt tmp/sbk      # 隔离 JDK 17、空缓存、无 NDK 的打包及验包
# 同一份检出的构建命令顺序执行；本地和 Docker 同时写 tmp/sbk 时，后启动的命令会拒绝覆盖。
./sbk snapshot --pinned               # 从 GitHub Release 下载并校验组件，生成 tmp/sbk/snapshot
./sbk release --tag components-SHA    # 显式验证另一批组件
```

生产端把通过验包的两个 `prebuilt` 文件一起上传到对应**应用仓库**的独立 GitHub Release，记录生产 SHA，更新应用锁和 CI 引用。`--pinned` 同时校验 GitHub 资产摘要、清单锁、工程和输入指纹；`--tag` 是显式选择，仍验证资产与输入。没有预制参数时 `snapshot` / `release` 会先从源码生产。不得将受限原始输入发布到本仓。

应用的 Actions 使用固定 SHA 调用 [android.yml](.github/workflows/android.yml)。普通提交只生成快照、独立编译和验包。启用 `rebuild` 时先编原生组件，验包后在应用仓库建立 `components-<开发 SHA>`；`private_inputs` 项目必须从已授权的生产机提供预制组件。应用选择稳定标签或手动 `publish` 后，只将验过的源码树快进到该应用的 `vibelab` 分支；从 Actions 摘要取得 40 位提交 ID。不会替用户提交 PICO 审核或签名。APK、mapping 和凭据均不进入源码分支。

本仓 [image.yml](.github/workflows/image.yml) 在镜像配方变动或 `image-v*` 标签时通过 `GITHUB_TOKEN` 发布 GHCR。维护者应将包可见性设为公开，核对匿名拉取后更新 `image.lock`；应用升级时把引导器和工作流的 kit SHA 一起更新。
