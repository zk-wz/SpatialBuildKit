# SpatialBuildKit

用同一套命令构建 PICO Spatial Android 应用。**在应用仓库根目录运行 `./sbk`，不用单独克隆本仓库。** 应用会按 `spatial-build.toml` 下载指定版本的工具。

## 从源码生成调试 APK

宿主机准备 Git、Python 3.11.4+ 和 Docker（Linux amd64 容器，支持 `volume-subpath`）。不需要 Android Studio、宿主 SDK 或头显。需要从 GitHub 下载附件时，先用有应用仓库读取权限的 `gh` 登录。

```sh
./sbk init    # 首次安装共享 Android SDK / NDK，需要接受 Google SDK 条款
./sbk debug   # 日常开发；产物为 tmp/sbk/app-debug.apk
```

应用有自己的输入要求：SpatialStudio 会下载锁定的 ARM sysroot；SpatialAnimator 从源码编译 MMD；bs4pico 需要先按应用说明提供授权的 Unity 输入。**只想用现成组件打 Release，不必准备这些原始输入。**

## 我该用哪条命令？

| 目标 | 在应用仓库执行 | 得到什么 |
| --- | --- | --- |
| 日常调试 | `./sbk debug`，可追加 Gradle 参数 | Debug APK |
| 只导出独立 Android 工程 | `./sbk --local snapshot --pinned` | `tmp/sbk/snapshot/`，Linux 上不需要 Docker 或 SDK |
| 用锁定组件验证 Release | `./sbk init cloud` 后 `./sbk release --pinned` | 隔离编译并验包；APK 在快照的 `app/build/outputs/apk/release/` |
| 改了原生代码，自己验证整条链 | `./sbk init` 后 `./sbk release` | 从源码生产组件、导出、编译并验包 |
| 连头显 | `./sbk adb devices -l` | 使用[宿主机的设备工具](#设备)，不走容器 |

`init` 只需在准备相应环境时执行。`--local` 是**不用 Docker**，放在子命令前；`--pinned` 是**用应用锁定的组件**，不代表最新版。再次生成会替换 `tmp/sbk/` 中的同名输出，同一工作区不要同时跑两个构建。

## GitHub Actions

应用推送代码后，[共享工作流](.github/workflows/android.yml)先生成独立源码，再在干净环境用 JDK 17、SDK 36、Build Tools 35.0.0 执行 `./gradlew assembleRelease`，最后按应用规则验包。**复用的是组件，每次仍用本次源码生成 APK。**

| 场景 | Actions 怎么做 |
| --- | --- |
| SpatialStudio、SpatialAnimator，不填参数 | 优先锁定组件，其次查当前提交历史中输入相同的 `components-<提交号>`。都不匹配就从源码重建。 |
| bs4pico（`private_inputs: true`） | 只用锁定或明确指定的组件。输入变化时在授权机器上生产，不把 Unity 原件交给 Actions。 |
| 手动填 `components` 或勾选 `rebuild` | 二选一：只用指定 GitHub Release，或强制重建。私有输入项目不能在云端重建。 |

看本次提交的 `snapshot` 日志：`Snapshot: … (prebuilt from …)` 是组件来源。`build` 通过才算验包成功。重建并通过后，默认分支或 `v*` 标签才会在**应用仓库**保存组件预发布；PR 不发布。普通推送不动 `vibelab`，不上传 GitCode，也不送审。应用推送 `v*` 标签或在默认分支手动勾选 `publish` 时，才快进 `vibelab` 并输出供手动提交的 SHA。

### 组件不匹配怎么办？

`The prebuilt components do not match the current producer inputs` 表示所选组件和当前源码、生成规则或输入资产不一致。先看应用 `spatial-build.toml` 的 `producer_inputs` 和 `[[asset]]`，不要删除校验或改摘要。普通 CI 留空自动选择；本地和私有输入项目按以下方式选：

- 已有匹配的 GitHub Release：把 `--pinned` 换成 `--tag "components-$SHA"`，`SHA` 为生产组件的完整提交号。
- 需要自己生产：提交相关输入后执行 `./sbk prepare`，再用 `./sbk release --prebuilt tmp/sbk` 验包。需要共享时，只向有相应权限的应用仓库发布配套的 `prebuilt.json` 和 `prebuilt.tar.gz`。要固定为新基线，再更新 `[release]` 的 `tag` 和 `manifest_sha256`。
- 附件缺失、无权访问或摘要不同：先核对仓库、标签、两个附件和 `gh` 权限。这类错误不会触发静默换包。

## 设备

安装 [Platform Tools](https://developer.android.com/tools/releases/platform-tools)；需要 PICO CLI 时另装 Node.js 20+ 和 `npm install -g @picoxr/pico-cli`。`adb` 放入 PATH，或用 `ADB_PATH` 指定客户端。首次连接需在头显授权。

```sh
./sbk pico device list --format json
./sbk pico app install tmp/sbk/app-debug.apk --replace --device SERIAL
```

WSL2 只选一种 USB 归属。Linux 持有 USB 时用 Linux ADB；Windows 持有时，让 WSL 能找到 `adb.exe`，将 [wsl-adb](wsl-adb) 作为 WSL 的 `adb`。后者只转换安装、推送和拉取的宿主路径，不启动第二个 ADB 服务。不要因签名不符卸载已有应用。

## 按需配置

<details>
<summary>容器、缓存和清理</summary>

源码只读挂载，Git 跟踪文件和未忽略的新文件同步到工作卷。`./sbk exec bash -c 'java -version'` 在工作容器执行，改动不回写宿主。不要在不可信的项目中挂载私有输入。

| 范围 | 持久数据 |
| --- | --- |
| 每份检出 | `-work` 是源码镜像、子模块和原生产物；`-state` 是 Gradle、Cargo 配置和输出。 |
| 每个应用 | `spatial-<项目小写名>-inputs` 只读挂载到 `/inputs`。 |
| 跨项目 | `spatial-android-sdk`、`spatial-gradle-dists`、`spatial-crates` 存工具和依赖。**保留 `spatial-android-identity`，其中的 Debug 签名决定能否覆盖安装。** |

`./sbk volumes` 查看本检出的卷名。`./sbk stop` 只删工作容器，保留卷；更换镜像或修改 `SPATIAL_JOBS`（默认 4）后先执行它。清理时只删确认可重建的本检出 `-work` / `-state`，不用全局 prune。首次构建成功后可用 `./sbk seed` 生成只读依赖集，换新集用 `SBK_GRADLE_SEED` 指定新卷。

`image.lock` 固定[公开 GHCR 镜像](https://github.com/zk-wz/SpatialBuildKit/pkgs/container/spatialbuildkit)的摘要。可复用同配方的本地镜像，拉取失败时按 [Dockerfile](Dockerfile) 构建。`./sbk image --print` 解析镜像名，`./sbk image` 本地构建，`SBK_IMAGE` 显式选择镜像。

</details>

<details>
<summary>Linux 无 Docker 构建与 Windows 宿主</summary>

仅编译已有快照：在独立工程根用 JDK 17、SDK 36、Build Tools 35.0.0 和 Gradle/Maven 网络运行 `./gradlew assembleRelease`。不需要 NDK 或 Rust。可在应用仓库用 `./sbk --local init cloud` 准备 Android 工具，`./sbk --local release --pinned` 会额外验包（SpatialStudio 需要 `llvm-readelf`）。

从原生源码开发：Ubuntu 24.04 x86-64 示例。`--local init` 安装开发工具，包括 Build Tools 36.1.0 和 NDK 30.0.16248370，不运行系统包管理器，不改 shell 配置。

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

默认目录 `~/.local/share/spatialbuildkit`，可用 `SBK_LOCAL_HOME` 指定。已有 `ANDROID_HOME`、`ANDROID_NDK_HOME`、`CARGO_HOME`、`RUSTUP_HOME` 优先。私有输入目录用 `SPATIAL_INPUTS`。

Linux / WSL2 已实测。原生 Windows 可用 `python sbk` 调用 Docker 模式，建议克隆时设 `-c core.autocrlf=false`。

</details>

<details>
<summary>接入应用或升级构建工具</summary>

应用根保留 `sbk` 引导器和 `spatial-build.toml`。升级时同步修改 `kit` 与 Actions 的 `uses: zk-wz/SpatialBuildKit/.github/workflows/android.yml@…`，两处使用同一个完整提交号。`repository` 指向应用仓库，`android` 指向 Android 工程；`producer_inputs` 用 Git pathspec 声明影响组件的源码、工具、版本锁和 gitlink，不要漏掉实际打包的文件。

应用的 `scripts/spatial-build.sh` 实现 `debug`、`prepare <新目录>`、`snapshot <预制目录> <新目录>` 和 `verify <已构建快照>`。APK、签名和原始授权输入不进快照。

[镜像工作流](.github/workflows/image.yml)只在配方相关改动、`image-v*` 标签或手动触发时构建。维护者确认 GHCR 包可匿名拉取后再更新 `image.lock`。镜像不包含 Google SDK、NDK、设备工具或应用数据。

</details>
