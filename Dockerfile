FROM docker.io/library/archlinux:base-devel@sha256:77c25013573c376b92eb96021aa0e2920d7430c0cb81c44dcfe98838d4b05b4a
LABEL org.opencontainers.image.source="https://github.com/zk-wz/SpatialBuildKit" \
      org.opencontainers.image.description="SpatialBuildKit | Arch Linux x86-64 build tools"

# Freeze the complete rolling distribution, not just the handful of direct dependencies.
ARG ARCH_DATE=2026/12/14
RUN --mount=type=cache,target=/var/cache/pacman/pkg,sharing=locked \
    printf 'Server = https://archive.archlinux.org/repos/%s/$repo/os/$arch\n' "$ARCH_DATE" > /etc/pacman.d/mirrorlist && \
    pacman -Syyuu --needed --noconfirm --disable-download-timeout \
        ca-certificates curl git jq rsync unzip zip zstd openssh \
        jdk17-openjdk rustup cargo-ndk cargo-zigbuild zig \
        cmake ninja meson clang llvm lld aarch64-linux-gnu-gcc aarch64-linux-gnu-glibc \
        glslang shaderc vulkan-headers wayland wayland-protocols patchelf gperf \
        perl-xml-parser perl-json python python-mako python-packaging python-yaml \
        python-pillow python-pyelftools python-zstandard nodejs-lts-krypton npm && \
    rm -rf /var/lib/pacman/sync/*

ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk RUSTUP_HOME=/opt/rustup \
    ANDROID_HOME=/opt/android-sdk ANDROID_SDK_ROOT=/opt/android-sdk \
    ANDROID_NDK_HOME=/opt/android-sdk/ndk/30.0.16248370 \
    LANG=C.UTF-8 PICO_CLI_NO_TELEMETRY=1
ENV PATH="${JAVA_HOME}/bin:${ANDROID_HOME}/platform-tools:${ANDROID_HOME}/cmdline-tools/24.0/bin:/opt/pico/bin:${PATH}"
ARG RUST=1.100.1
RUN rustup toolchain install "$RUST" --profile minimal --component rustfmt --no-self-update \
        --target aarch64-linux-android,aarch64-unknown-linux-musl,aarch64-unknown-linux-gnu,x86_64-unknown-linux-musl && \
    rustup default "$RUST" && chmod -R a+rX "$RUSTUP_HOME" && \
    useradd -m -u 1000 -s /bin/bash builder && mkdir -p /work /state && chown builder:builder /work /state

# Android SDK/NDK and the vendor CLI are installed only on the developer's machine.
USER builder
WORKDIR /work
RUN javac -version && rustc -V && cargo ndk --version && cargo-zigbuild --version && \
    zig version && cmake --version && node --version && aarch64-linux-gnu-gcc -dumpmachine
