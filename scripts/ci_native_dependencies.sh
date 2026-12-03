#!/usr/bin/env bash
# GitHub-hosted Ubuntu runners normally already provide these tools.
set -euo pipefail
missing=()
for tool in gcc g++ make cmake patch git; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    missing+=("$tool")
  fi
done
if (( ${#missing[@]} )); then
  echo "Missing tools: ${missing[*]}"
  apt_opts=(-o Acquire::Retries=2 -o Acquire::http::Timeout=20 -o Acquire::https::Timeout=20 -o DPkg::Lock::Timeout=30)
  sudo apt-get "${apt_opts[@]}" update
  sudo apt-get "${apt_opts[@]}" install -y build-essential cmake patch git
else
  echo "Using preinstalled runner build tools"
fi
for tool in gcc g++ make cmake patch git; do
  "$tool" --version
done
