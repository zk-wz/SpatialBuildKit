#!/usr/bin/env bash
# Opt-in only. No root, shell-profile edits, system package manager or device tools.
set -euo pipefail
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'Linux amd64 required' >&2; exit 2; }
root=${SBK_LOCAL_HOME:?}
kit=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$root"
exec 8>"$root/.init.lock"
flock 8
for name in curl unzip tar git java javac; do
    command -v "$name" >/dev/null || { echo "Missing $name; see SpatialBuildKit prerequisites" >&2; exit 1; }
done
javac -version | grep -E '^javac 17\.' || { echo 'Use JDK 17 for Android builds' >&2; exit 1; }
if [[ ! -s $ANDROID_HOME/platforms/android-36/android.jar || ! -x $ANDROID_HOME/build-tools/35.0.0/aapt2 ||
      ( $1 != cloud && ( ! -x $ANDROID_HOME/build-tools/36.1.0/aapt2 || ! -e $ANDROID_NDK_HOME/source.properties ) ) ]]; then
    mkdir -p "$ANDROID_HOME"
    TMPDIR="$root" bash "$kit/container/init.sh" "$1"
fi
if [[ $1 == cloud ]]; then exit 0; fi
for name in gcc g++ make pkg-config patch openssl; do
    command -v "$name" >/dev/null || { echo "Missing $name; see SpatialBuildKit prerequisites" >&2; exit 1; }
done
stage=$(mktemp -d "$root/bootstrap.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
fetch() {
    curl -fsSL --retry 3 -o "$stage/$1" "$2"
    printf '%s  %s\n' "$3" "$stage/$1" | sha256sum -c -
}
if ! command -v rustup >/dev/null; then
    fetch rustup-init https://static.rust-lang.org/rustup/archive/1.29.3/x86_64-unknown-linux-gnu/rustup-init \
        b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55
    chmod +x "$stage/rustup-init"
    "$stage/rustup-init" -y --no-modify-path --default-toolchain none --no-update-default-toolchain
fi
rustup toolchain install "$RUSTUP_TOOLCHAIN" --no-self-update --profile minimal --component rustfmt \
    --target aarch64-linux-android,aarch64-unknown-linux-musl,aarch64-unknown-linux-gnu,x86_64-unknown-linux-musl
for package in cargo-ndk:4.1.2 cargo-zigbuild:0.25.0; do
    name=${package%:*}
    version=${package#*:}
    cmd=("$name")
    if [[ $name == cargo-ndk ]]; then cmd=(cargo ndk); fi
    if [[ $("${cmd[@]}" --version 2>/dev/null || true) != "$name $version" ]]; then
        CARGO_TARGET_DIR="$stage/cargo" cargo install --locked --version "=$version" "$name"
    fi
done
if [[ $(zig version 2>/dev/null || true) != 0.17.1 ]]; then
    fetch zig.tar.xz https://ziglang.org/download/0.17.1/zig-x86_64-linux-0.17.1.tar.xz \
        3581863e3cbcfd0fce0efc682ce7e9e93da96668a977791d356a26d2a7e9b17a
    tar -xJf "$stage/zig.tar.xz" -C "$stage"
    mv "$stage/zig-x86_64-linux-0.17.1" "$root/zig-0.17.1"
fi
if [[ $(meson --version 2>/dev/null || true) != 1.12.1 ]] || ! python3 -c 'import mako, packaging' 2>/dev/null; then
    python3 -m venv --system-site-packages "$root/python"
    "$root/python/bin/python" -m pip install --no-cache-dir --disable-pip-version-check meson==1.12.1 Mako==1.3.10 packaging
fi
cargo ndk --version
cargo-zigbuild --version
zig version
meson --version
