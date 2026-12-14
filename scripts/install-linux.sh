#!/usr/bin/env bash
set -Eeuo pipefail
trap 'echo "ERROR: Linux installation failed at line $LINENO" >&2' ERR
project="$1"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y python3 python3-venv python3-dev build-essential git ffmpeg libsndfile1 ca-certificates
mkdir -p /opt/mirai-parakeet
python3 -m venv /opt/mirai-parakeet/venv
export HF_HOME=/opt/mirai-parakeet/cache/huggingface
export PIP_CACHE_DIR=/opt/mirai-parakeet/cache/pip
export PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONHOME
python=/opt/mirai-parakeet/venv/bin/python
"$python" -m pip install 'pip==25.3' 'setuptools==80.9.0' wheel
"$python" -m pip install 'torch==2.11.0' 'torchaudio==2.11.0' --index-url https://download.pytorch.org/whl/cu129
"$python" -m pip install -c "$project/scripts/constraints.txt" 'nemo_toolkit[asr]==3.0.0'
"$python" -m pip check
# Copy Python source into the Linux filesystem; independent of checkout line endings.
cp "$project/scripts/check_parakeet.py" /opt/mirai-parakeet/check_parakeet.py
"$python" /opt/mirai-parakeet/check_parakeet.py
"$python" -m pip freeze > "$project/logs/installed-packages.txt"
printf '%s\n' 'Setup complete.'
