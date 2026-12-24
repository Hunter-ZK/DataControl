#!/bin/bash
# macOS ships Bash 3.2. Do not require Homebrew, Xcode, or a global Python.
set -euo pipefail
umask 077
scratch=
finish() {
    status=$?
    if [ -n "$scratch" ]; then rm -rf -- "$scratch"; fi
    if [ "$status" -ne 0 ] && [ "$status" -ne 130 ] && [ "$status" -ne 143 ]; then
        echo "启动未完成。请检查上方错误、解压目录和网络。首次安装需要访问 PyPI 和 GitHub。"
        if [ -z "${CI:-}" ] && [ -t 0 ]; then read -r -p "按回车关闭窗口。" _ || true; fi
    fi
    exit "$status"
}
trap finish EXIT
cd "$(dirname "$0")"
if [ -d "application/scripts" ]; then cd application; fi
test -f scripts/demo_runtime.py && test -f demo-requirements.lock || {
    echo "请先解压整个 DataControl 压缩包，再双击启动文件。"; exit 1;
}
export DC_DEMO_HOME="${DC_DEMO_HOME:-$HOME/Library/Application Support/DataControl/NativeDemo}"
case "$DC_DEMO_HOME" in /*) ;; *) echo "DC_DEMO_HOME 应为绝对路径。"; exit 1 ;; esac
runtime="$DC_DEMO_HOME/runtime"
mkdir -p "$runtime"

# Exact PyPI wheel and extracted executable digests, uv 0.13.15.
arch=$(/usr/bin/uname -m)
case "$arch" in
    arm64)
        wheel=11/e6/4aa347863e6dfd61e834e529ea8b0d16e357cc798ced8af406cc13cb1f35/uv-0.13.15-py3-none-macosx_11_0_arm64.whl
        sha=ad07db18d9b73584fdd080232756121175c8444f09a1c2198c5652f5ff28a796
        binary=fbcf4b4edc568df6bf7340a5d2521bc8e1312f95f04a69b6f0e82e28214e1d30
        ;;
    x86_64)
        wheel=56/40/51cc69e0b10352e7904b3fa2e578449d829326d49e7ad29a1d5e0c49673e/uv-0.13.15-py3-none-macosx_10_12_x86_64.whl
        sha=c3ca48aa0e7c8a9af3af6317f4e9c7be139df337a0bb3c6259512cc650f18680
        binary=f142d73713a262299c1ace1550bf4773a8c46b9f1f931b59433cfee18356a364
        ;;
    *) echo "本启动器仅支持 Apple Silicon 和 Intel Mac。"; exit 1 ;;
esac
digest() { /usr/bin/shasum -a 256 < "$1" | /usr/bin/cut -d ' ' -f 1; }
export DC_DEMO_UV="$runtime/uv-0.13.15-$arch"
echo "DataControl · 正在检查本机验收环境。首次安装需联网，请保留此窗口。"
if [ ! -x "$DC_DEMO_UV" ] || [ "$(digest "$DC_DEMO_UV")" != "$binary" ]; then
    scratch=$(mktemp -d "$runtime/install.XXXXXXXX")
    /usr/bin/curl -q -fL --proto '=https' --retry 2 --connect-timeout 15 --max-time 240 \
        "https://files.pythonhosted.org/packages/$wheel" -o "$scratch/uv.whl"
    [ "$(digest "$scratch/uv.whl")" = "$sha" ] || { echo "安装包校验失败。"; exit 1; }
    /usr/bin/unzip -p "$scratch/uv.whl" 'uv-0.13.15.data/scripts/uv' > "$scratch/uv"
    [ "$(digest "$scratch/uv")" = "$binary" ] || { echo "安装程序校验失败。"; exit 1; }
    chmod 700 "$scratch/uv"
    mv -f "$scratch/uv" "$DC_DEMO_UV"
    rm -rf -- "$scratch"
    scratch=
fi
# Ignore settings from a developer shell, including package and Python mirrors.
set +u  # Bash 3.2 may treat an empty prefix expansion as unset.
for key in "${!UV_@}"; do unset "$key"; done
set -u
unset VIRTUAL_ENV PYTHONPATH PYTHONHOME
export UV_PYTHON_INSTALL_DIR="$runtime/python" UV_CACHE_DIR="$runtime/cache"
"$DC_DEMO_UV" run --no-config --no-project --isolated --python cpython@3.13 \
    --system-certs --quiet python -I -X utf8 -u scripts/demo_runtime.py "$@"
