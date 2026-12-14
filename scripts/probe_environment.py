"""Probe only: never install packages or change the selected interpreter."""
import argparse
import json
import platform
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--torch", action="store_true")
args = parser.parse_args()
result = {
    "executable": sys.executable,
    "version": platform.python_version(),
    "supported": (3, 12) <= sys.version_info[:2] <= (3, 13)
    and sys.maxsize > 2**32 and platform.machine().lower() in {"amd64", "x86_64"},
}
if args.torch:
    try:
        import torch
        import torchaudio

        # Check actual operation, rather than relying on nvcc or nvidia-smi alone.
        cuda = torch.cuda.is_available()
        device = "cuda" if cuda else "cpu"
        value = (torch.ones(2, device=device) + 1).sum().item()
        assert value == 4
        sf = torch.zeros(1, 160)
        torchaudio.functional.resample(sf, 16000, 8000)
        torch_version = torch.__version__
        audio_version = torchaudio.__version__
        major_minor = tuple(int(v) for v in torch_version.split("+")[0].split(".")[:2])
        result.update(torch=torch_version, torchaudio=audio_version, cuda=cuda,
                      runtime=torch.version.cuda,
                      reusable=major_minor >= (2, 7) and
                      torch_version.split("+")[0] == audio_version.split("+")[0])
    except Exception as exc:
        result.update(reusable=False, error=f"{type(exc).__name__}: {exc}")
print(json.dumps(result))
