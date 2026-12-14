"""Run a bounded local HTTP smoke test with the real installed model.

Usage: <venv-python> tests/smoke_live_server.py --speech <Japanese WAV>
The child server is always stopped, including failures and timeouts.
"""
import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import soundfile as sf


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--speech", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env.update(MIRAI_PARAKEET_HOME=str(root / ".runtime-native"),
               HF_HOME=str(root / ".runtime-native/cache/huggingface"),
               MIRAI_PARAKEET_API_KEY="smoke-test-only", PYTHONIOENCODING="utf-8",
               PYTHONNOUSERSITE="1", PYTHONFAULTHANDLER="1")
    log_path = root / "logs/server-smoke.log"
    fixture = root / "logs/server-smoke-glossary.txt"
    fixture.write_text("", encoding="utf-8")
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, "-u", str(root / "mirai_parakeet_server.py"),
                                    "--host", "127.0.0.1", "--port", str(port), "--glossary", str(fixture)], cwd=root, env=env,
                                   stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            url = f"http://127.0.0.1:{port}"
            with httpx.Client(base_url=url, timeout=120, trust_env=False) as client:
                for attempt in range(180):
                    if process.poll() is not None:
                        raise RuntimeError(f"Server exited {process.returncode}; see {log_path}")
                    try:
                        response = client.get("/health", timeout=1)
                        if response.status_code == 200 and response.json()["status"] == "ok":
                            break
                    except httpx.TransportError:
                        pass
                    if attempt % 15 == 0:
                        print(f"Waiting for real model startup ({attempt}s)...", flush=True)
                    time.sleep(1)
                else:
                    raise TimeoutError("Model startup timeout")
                print("HEALTH", response.json(), flush=True)
                assert client.get("/v1/models").status_code == 401
                client.headers["Authorization"] = "Bearer smoke-test-only"
                assert client.get("/v1/models").status_code == 200
                silence = io.BytesIO()
                sf.write(silence, np.zeros(16000), 16000, format="WAV")
                result = client.post("/v1/audio/transcriptions", data={"response_format": "verbose_json"},
                                     files={"file": ("silence.wav", silence.getvalue(), "audio/wav")})
                result.raise_for_status()
                assert result.json()["suppressed"] and result.json()["text"] == ""
                print("SILENCE OK", flush=True)
                for fmt in ("json", "text", "verbose_json"):
                    result = client.post("/v1/audio/transcriptions",
                                         data={"model": "large-v3-turbo", "language": "ja", "response_format": fmt},
                                         files={"file": (args.speech.name, args.speech.read_bytes(), "audio/wav")})
                    result.raise_for_status()
                    text = result.text if fmt == "text" else result.json()["text"]
                    assert text.strip(), f"Empty speech result: {result.text}"
                    print(fmt, json.dumps(text, ensure_ascii=False), flush=True)
                    if fmt == "verbose_json":
                        assert not result.json()["suppressed"]
                        assert not result.json()["retry_used"]
                fixture.write_text("音声認識\nテスト\n", encoding="utf-8")
                for enabled in (True, False):
                    if not enabled:
                        fixture.write_text("", encoding="utf-8")
                    result = client.post("/v1/audio/transcriptions",
                                         data={"language": "ja", "response_format": "verbose_json"},
                                         files={"file": (args.speech.name, args.speech.read_bytes(), "audio/wav")})
                    result.raise_for_status()
                    assert result.json()["word_boosting"]["applied"] == enabled
                    assert result.json()["text"].strip()
                    print("LIVE DICTIONARY", result.json()["word_boosting"], flush=True)
                print("REAL HTTP / GPU / SPEECH SMOKE TEST PASSED", flush=True)
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
            fixture.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
