#!/usr/bin/env bash
# Exact identity for the two pinned SDK native executables.
set -euo pipefail
{
  printf '%s\n' 'native-v1' "${RUNNER_OS:-unknown}" "${RUNNER_ARCH:-unknown}" "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
  uname -m
  cat /etc/os-release
  gcc --version
  g++ --version
  cmake --version
  ld --version
  ldd --version
  dpkg-query -W -f='${Package}=${Version}\n' | LC_ALL=C sort
  sha256sum upstreams.lock.json scripts/bootstrap.py scripts/build.sh scripts/ci_native_dependencies.sh scripts/ci_native_key.sh .github/workflows/ci.yml requirements.txt
  find patches third_party -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum
} | sha256sum | awk '{print "native-v1-" $1}'
