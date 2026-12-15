#!/usr/bin/env bash
set -euo pipefail
# Only this short-lived container gets write access to the SDK. No SDK bits in the image.
exec 9>"$ANDROID_HOME/.spatial-init.lock"
flock 9
stage=$(mktemp -d "${TMPDIR:-/tmp}/sbk-install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
export HOME="$stage/home"
mkdir -p "$HOME"
cmd=$ANDROID_HOME/cmdline-tools/24.0
if [[ ! -x $cmd/bin/android ]]; then
    curl --fail --location --retry 3 https://dl.google.com/android/repository/commandlinetools-linux-17093898_latest.zip -o "$stage/tools.zip"
    echo "c71a5ad028f8cd0ed744b0876beb0007f93d082a7ba3e215685bb2b6420da9d3  $stage/tools.zip" | sha256sum -c -
    unzip -q "$stage/tools.zip" -d "$stage"
    mkdir -p "$ANDROID_HOME/cmdline-tools"
    mv "$stage/cmdline-tools" "$cmd"
fi
packages=(platforms/android-36 build-tools/35.0.0)
if [[ $1 != cloud ]]; then
    packages+=(build-tools/36.1.0 ndk/30.0.16248370 platform-tools)
fi
if [[ $1 == device ]]; then packages+=(sources/android-36); fi
for package in "${packages[@]}"; do
    if [[ ! -s $ANDROID_HOME/$package/source.properties ]]; then
        "$cmd/bin/android" --no-metrics --sdk="$ANDROID_HOME" sdk install "$package"
    fi
    # Android CLI extracts executables with mode 0744. The SDK volume is built by
    # root but used read-only by the worker, the verifier and the device client.
    if [[ $EUID == 0 && ! -e $ANDROID_HOME/$package/.sbk-readable ]]; then
        chmod -R a+rX "$ANDROID_HOME/$package"
        touch "$ANDROID_HOME/$package/.sbk-readable"
    fi
done
if [[ $1 != cloud && -d /identity && ! -e /identity/debug.keystore ]]; then
    # A checkout may be discarded without changing the local Android debug signer.
    keytool -genkeypair -keystore /identity/debug.keystore -storepass android -keypass android \
        -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=Android Debug,O=Android,C=US'
    chmod 600 /identity/debug.keystore
    chown builder:builder /identity/debug.keystore
fi
if [[ $1 == device ]]; then
    if [[ ! -x /opt/pico/bin/pico-cli ]] || ! /opt/pico/bin/pico-cli --version | grep -q '^pico-cli/1\.0\.0 '; then
        npm install --global --prefix /opt/pico --no-fund --no-audit @picoxr/pico-cli@1.0.0
    fi
    # Primer's launcher rejects Java < 21. Keep that runtime out of the Gradle 17 environment.
    if [[ ! -x /opt/pico/jdk-21.0.13.1/bin/java ]]; then
        curl -fsSL --retry 3 -o /tmp/jdk.tar.gz \
          'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_linux_hotspot_21.0.13.1_2.tar.gz'
        echo 'bb8a93f9ae6e7a693b2b721e85dbeff26ae1a77447985a8d7afcdd9c7cf6222e  /tmp/jdk.tar.gz' | sha256sum -c -
        mkdir /tmp/jdk
        tar --strip-components=1 -xf /tmp/jdk.tar.gz -C /tmp/jdk
        mv /tmp/jdk /opt/pico/jdk-21.0.13.1
    fi
    pico-cli --version
    adb version
fi
