#!/usr/bin/env bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
upstream=${LAB_UPSTREAM:-/workspace/integration-upstream}
dt_python=${LAB_DT_PYTHON:-/tmp/int-dt/bin/python}
qp_python=${LAB_QP_PYTHON:-/tmp/int-qp/bin/python}
export UV_CACHE_DIR=${UV_CACHE_DIR:-/tmp/integration-cache}
export UV_PYTHON_INSTALL_DIR=${UV_PYTHON_INSTALL_DIR:-/tmp/int-pythons}
mkdir -p "$upstream"
checkout() {
    local path="$upstream/$1" remote="$2" sha="$3"
    if [[ ! -e "$path" ]]; then
        git init -q "$path"
        git -C "$path" remote add origin "$remote"
        git -C "$path" fetch -q --depth=1 origin "$sha"
        git -C "$path" switch -q --detach FETCH_HEAD
    fi
    if [[ $(git -C "$path" rev-parse HEAD) != "$sha" ]] || [[ -n $(git -C "$path" status --porcelain) ]]; then
        echo "Source checkout requires a clean pinned revision: $path" >&2
        exit 1
    fi
}
checkout DeepTutor https://github.com/HKUDS/DeepTutor 122cd9846e692fe8e5637815a626e906d4f7dc9c
checkout QwenPaw https://github.com/agentscope-ai/QwenPaw 0853f0cad2ad76e7b96bb87ec9afe4e2a77e727b
for py in "$dt_python" "$qp_python"; do
    if [[ ! -x "$py" ]]; then
        uv venv --python python3.12 "$(dirname "$(dirname "$py")")"
    fi
done
uv pip install --system-certs --python "$dt_python" -r "$here/constraints/dt.txt"
uv pip install --system-certs --python "$qp_python" -r "$here/constraints/qp.txt" "$upstream/QwenPaw"
