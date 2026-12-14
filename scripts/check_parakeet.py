"""Download the model and verify real model restoration and inference."""
import json
import os
from pathlib import Path

base = Path(os.environ.get("MIRAI_PARAKEET_HOME", "/opt/mirai-parakeet"))
base.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(base / "cache" / "huggingface"))

print('Checking NumPy / audio / PyTorch imports...', flush=True)
import numpy as np
import soundfile as sf
import torch
from huggingface_hub import HfApi, hf_hub_download
print('Checking NeMo imports...', flush=True)
from nemo.collections.asr.models import ASRModel
print('NeMo import OK. Resolving model...', flush=True)

repo = "dena-ai/parakeet-tdt_ctc-0.6b-ja-dialogue"
manifest = base / "model.json"
# Pin the first resolved model revision for repeat runs of this installation.
revision = json.loads(manifest.read_text())["revision"] if manifest.exists() else HfApi().model_info(repo).sha
checkpoint = hf_hub_download(repo, "parakeet-tdt_ctc-0.6b-ja-dialogue.nemo", revision=revision)
device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"PyTorch {torch.__version__}; device={device}", flush=True)
if device == "cpu":
    print("CUDA unavailable: using CPU (slower). NVIDIA GPU needs a compatible Windows driver.", flush=True)
model = ASRModel.restore_from(checkpoint, map_location=torch.device(device))
model.eval()
wav = base / "silence.wav"
sf.write(wav, np.zeros(16000, dtype=np.float32), 16000)
with torch.inference_mode():
    output = model.transcribe([str(wav)], batch_size=1)
print(f"Smoke test output: {output}", flush=True)
manifest.write_text(json.dumps({"repo": repo, "revision": revision, "checkpoint": checkpoint, "device": device}, indent=2))
