#!/usr/bin/env bash
set -Eeuo pipefail
project="$1"
shift
export MIRAI_PARAKEET_HOME=/opt/mirai-parakeet
export HF_HOME=/opt/mirai-parakeet/cache/huggingface
export PIP_CACHE_DIR=/opt/mirai-parakeet/cache/pip
export PYTHONNOUSERSITE=1
export PYTHONFAULTHANDLER=1
unset PYTHONPATH PYTHONHOME
python=/opt/mirai-parakeet/venv/bin/python
if ! "$python" -c 'import fastapi, uvicorn, multipart, webrtcvad, imageio_ffmpeg'; then
    "$python" -m pip install -r "$project/requirements-server.txt"
fi
exec "$python" -u "$project/mirai_parakeet_server.py" "$@"
