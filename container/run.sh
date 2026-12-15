#!/usr/bin/env bash
set -euo pipefail
exec 9>/state/build.lock
flock 9
mkdir -p "$HOME/.android" "$GRADLE_USER_HOME/wrapper" "$CARGO_HOME"
# The JVM defaults to the passwd home even when HOME points at persistent storage.
export ANDROID_USER_HOME="$HOME/.android" JAVA_TOOL_OPTIONS="-Duser.home=$HOME"
ln -sfnT /dists "$GRADLE_USER_HOME/wrapper/dists"
ln -sfnT /registry "$CARGO_HOME/registry"
if [[ -s /identity/debug.keystore && ! -f $HOME/.android/debug.keystore ]]; then
    install -m600 /identity/debug.keystore "$HOME/.android/debug.keystore"
fi
# Mounted host checkout may have a different UID. Only these read-only paths are trusted.
export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0=/source
export GIT_CONFIG_KEY_1=safe.directory GIT_CONFIG_VALUE_1=/source/.git
python3 /kit/container/sync.py
unset GIT_CONFIG_COUNT GIT_CONFIG_KEY_0 GIT_CONFIG_VALUE_0 GIT_CONFIG_KEY_1 GIT_CONFIG_VALUE_1
if [[ -d /shared/modules-2 ]]; then export GRADLE_RO_DEP_CACHE=/shared; fi
export CARGO_BUILD_JOBS=$SPATIAL_JOBS SPATIAL_BUILD_JOBS=$SPATIAL_JOBS
# Do not let Gradle daemons retain the project lock after the foreground process exits.
"$@" 9>&-
