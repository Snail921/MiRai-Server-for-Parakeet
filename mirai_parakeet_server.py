"""MiRAI Head transcription API backed by the installed Japanese Parakeet model."""
from __future__ import annotations

import argparse
import copy
import hmac
import ipaddress
import json
import math
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
import webrtcvad
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse, PlainTextResponse
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parent
MODEL_REPO = "dena-ai/parakeet-tdt_ctc-0.6b-ja-dialogue"
MODEL_NAME = MODEL_REPO.split("/")[-1]
SAMPLE_RATE = 16000
WHISPER_ALIASES = {
    "whisper-1", "tiny", "tiny.en", "base", "base.en", "small", "small.en",
    "medium", "medium.en", "large", "large-v1", "large-v2", "large-v3",
    "large-v3-turbo", "turbo",
}


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    model: str = MODEL_REPO
    model_dir: Path = field(default_factory=lambda: ROOT / "models")
    device: str = "auto"
    home: Path = field(default_factory=lambda: Path(os.environ.get("MIRAI_PARAKEET_HOME", str(ROOT / ".runtime-native"))))
    max_upload_bytes: int = 25 * 1024 * 1024
    max_audio_seconds: float = 300.0
    glossary_path: Path = field(default_factory=lambda: ROOT / "glossary.txt")
    glossary_boost: float = 1.0
    api_key: str = ""


class Glossary:
    """Reload UTF-8 dictionaries. source<TAB>replacement explicitly corrects text.

    Single words and replacement targets also become decoding-time boost phrases.
    """
    def __init__(self, path: Path):
        self.path = path

    def read(self, language: str | None = None) -> tuple[list[str], list[tuple[str, str]], str]:
        path = self.path
        if language and re.fullmatch(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", language):
            localized = path.with_name(f"{path.stem}.{language}{path.suffix}")
            if localized.is_file():
                path = localized
        if not path.is_file():
            return [], [], ""
        terms, replacements = [], []
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            source, separator, target = line.partition("\t")
            if separator:
                if not source.strip() or not target.strip():
                    raise ValueError(f"Invalid glossary replacement in {path.name}")
                replacements.append((source.strip(), target.strip()))
                terms.append(target.strip())
            else:
                terms.append(line)
        return list(dict.fromkeys(terms)), replacements, path.name

    @staticmethod
    def apply(text: str, replacements: list[tuple[str, str]]) -> str:
        # One pass prevents correction chains and makes longer aliases win.
        mapping = dict(replacements)
        if not mapping:
            return text
        pattern = "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True))
        return re.sub(pattern, lambda match: mapping[match.group()], text)


def repetitive(text: str) -> bool:
    words = re.findall(r"[^\W_]+", text.casefold())
    if words and max(words.count(word) for word in set(words)) >= max(6, len(words) * 0.6):
        return True
    compact = "".join(c.casefold() for c in text if c.isalnum())
    for width in range(1, min(16, len(compact) // 6) + 1):
        for start in range(width):
            unit = compact[start:start + width]
            count = 0
            while unit and compact[start + count * width:start + (count + 1) * width] == unit:
                count += 1
            if count >= 6 and count * width >= len(compact) * 0.6:
                return True
    return False


class JapanesePhraseTokenizer:
    """Allow Japanese phrases to match inside a sentence without a space.

    This model tokenizes isolated Japanese words with a standalone SentencePiece
    dummy-prefix token. Keeping that prefix in the boost tree would limit matches
    to sentence starts. Normal ASR tokenization is left unchanged.
    """
    def __init__(self, tokenizer):
        self.original = tokenizer

    def __getattr__(self, name):
        return getattr(self.original, name)

    def text_to_ids(self, text, *args, **kwargs):
        ids = self.original.text_to_ids(text, *args, **kwargs)
        # Foreign proper names also occur without spaces in Japanese sentences.
        # Remove only a standalone prefix; keep merged tokens such as '▁Mi'.
        if len(ids) > 1:
            if self.original.ids_to_tokens(ids[:1]) == ["▁"]:
                return ids[1:]
        return ids


def decode_audio(path: Path, maximum_seconds: float) -> np.ndarray:
    """Read common libsndfile formats; bundled FFmpeg handles other containers."""
    try:
        info = sf.info(path)
    except (RuntimeError, sf.LibsndfileError):
        info = None
    if info is not None:
        if info.samplerate <= 0 or not 1 <= info.channels <= 32:
            raise ValueError("Invalid audio sample rate or channel count")
        if info.duration > maximum_seconds:
            raise ValueError(f"Audio exceeds {maximum_seconds:g} seconds")
        audio, rate = sf.read(path, dtype="float32", always_2d=True)
        audio = audio.mean(axis=1)
        if rate != SAMPLE_RATE:
            divisor = math.gcd(rate, SAMPLE_RATE)
            audio = resample_poly(audio, SAMPLE_RATE // divisor, rate // divisor)
    else:
        import imageio_ffmpeg
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(path),
                   "-t", str(maximum_seconds + 1), "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
                   "-f", "f32le", "pipe:1"]
        try:
            result = subprocess.run(command, capture_output=True, timeout=60, check=True,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Audio could not be decoded") from exc
        audio = np.frombuffer(result.stdout, dtype="<f4").copy()
    if audio.size == 0 or not np.isfinite(audio).all():
        raise ValueError("Audio contains no valid samples")
    if len(audio) / SAMPLE_RATE > maximum_seconds:
        raise ValueError(f"Audio exceeds {maximum_seconds:g} seconds")
    return np.asarray(audio, dtype=np.float32)


def speech_gate(audio: np.ndarray) -> tuple[bool, dict[str, Any]]:
    duration = len(audio) / SAMPLE_RATE
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio ** 2)))
    diagnostics: dict[str, Any] = {"duration": duration, "peak": peak, "rms": rms}
    if duration < 0.25:
        return False, {**diagnostics, "reason": "too_short"}
    if peak < 0.01 or rms < 0.0015:
        return False, {**diagnostics, "reason": "low_energy"}
    pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
    frame_bytes = SAMPLE_RATE * 30 // 1000 * 2
    frames = len(pcm) // frame_bytes
    vad = webrtcvad.Vad(2)
    voiced = sum(vad.is_speech(pcm[i * frame_bytes:(i + 1) * frame_bytes], SAMPLE_RATE) for i in range(frames))
    ratio = voiced / max(frames, 1)
    accepted = voiced >= 3 and ratio >= 0.12
    return accepted, {**diagnostics, "voiced_frames": voiced, "total_frames": frames,
                      "voiced_ratio": ratio, "reason": "speech" if accepted else "vad_rejected"}


class ParakeetModels:
    def __init__(self, config: Settings):
        self.config = config
        self.lock = threading.RLock()
        self.model: Any = None
        self.model_id = ""
        self.device = "cpu"
        self._base_decoding: Any = None
        self._boost_signature: tuple | None = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def resolve(self, requested: str | None) -> tuple[str, str]:
        name = (requested or self.config.model).strip() or self.config.model
        if name.lower() in WHISPER_ALIASES:
            name = self.config.model
        if name in {"parakeet", MODEL_NAME, MODEL_REPO}:
            return MODEL_REPO, MODEL_NAME
        # Requests can only select checkpoints within the configured model folder.
        if Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("Unknown model: choose a listed model ID")
        candidate = (self.config.model_dir / (name if name.endswith(".nemo") else f"{name}.nemo")).resolve()
        if candidate.parent != self.config.model_dir.resolve() or not candidate.is_file():
            raise ValueError(f"Unknown model: {name}")
        return str(candidate), candidate.stem

    def checkpoint(self, source: str) -> str:
        if source != MODEL_REPO:
            return source
        manifest = self.config.home / "model.json"
        pinned = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
        if pinned.get("repo") != MODEL_REPO:
            pinned = {}
        cached = Path(pinned.get("checkpoint", ""))
        if cached.is_file():
            return str(cached)
        local = self.config.model_dir / f"{MODEL_NAME}.nemo"
        if local.is_file():
            return str(local)
        from huggingface_hub import HfApi, hf_hub_download
        revision = pinned.get("revision") or HfApi().model_info(MODEL_REPO).sha
        checkpoint = hf_hub_download(MODEL_REPO, f"{MODEL_NAME}.nemo", revision=revision)
        self.config.home.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"repo": MODEL_REPO, "revision": revision, "checkpoint": checkpoint}, indent=2), encoding="utf-8")
        return checkpoint

    def load(self, requested: str | None = None) -> None:
        source, model_id = self.resolve(requested)
        with self.lock:
            if self.loaded and model_id == self.model_id:
                return
            import torch
            from nemo.collections.asr.models import ASRModel
            device = self.config.device
            if device == "auto":
                device = "cuda" if torch.cuda.is_available() else "cpu"
            if device == "cuda" and not torch.cuda.is_available():
                raise RuntimeError("CUDA requested, but PyTorch cannot access the GPU")
            print(f"Loading Parakeet '{model_id}' on {device} ...", flush=True)
            # Fully restore before publishing the new model to request threads.
            restored = ASRModel.restore_from(self.checkpoint(source), map_location=torch.device(device))
            restored.eval()
            self.model, self.model_id, self.device = restored, model_id, device
            self._base_decoding = copy.deepcopy(restored.cfg.decoding)
            self._boost_signature = None
            print(f"Parakeet model '{model_id}' is ready.", flush=True)

    def configure_boosting(self, terms: list[str]) -> None:
        """Called under the model lock; dictionary changes cannot cross requests."""
        phrases = tuple(dict.fromkeys(terms)) if self.config.glossary_boost > 0 else ()
        signature = (phrases, self.config.glossary_boost)
        if self._boost_signature == signature:
            return
        if not phrases and self._boost_signature is None:
            self._boost_signature = signature
            return
        from omegaconf import OmegaConf
        from nemo.collections.asr.parts.context_biasing.boosting_graph_batched import BoostingTreeModelConfig

        previous = copy.deepcopy(self.model.cfg.decoding)
        config = OmegaConf.create(OmegaConf.to_container(self._base_decoding, resolve=True))
        if phrases:
            config.strategy = "greedy_batch"
            config.greedy.loop_labels = True
            # Native Windows has no standard Triton wheel. The PyTorch backend
            # supports the same tree scoring without custom CUDA compilation.
            config.greedy.use_cuda_graph_decoder = False
            config.greedy.boosting_tree = OmegaConf.structured(BoostingTreeModelConfig(
                key_phrases_list=list(phrases), source_lang="ja", use_triton=False,
                context_score=1.0, depth_scaling=2.0,
            ))
            config.greedy.boosting_tree_alpha = self.config.glossary_boost
        try:
            tokenizer = self.model.tokenizer
            try:
                if phrases:
                    self.model.tokenizer = JapanesePhraseTokenizer(tokenizer)
                self.model.change_decoding_strategy(config, verbose=False)
            finally:
                self.model.tokenizer = tokenizer
                if hasattr(self.model.decoding, "tokenizer"):
                    self.model.decoding.tokenizer = tokenizer
        except Exception as exc:
            # A failed update must not leave half-configured decoder state.
            try:
                self.model.change_decoding_strategy(previous, verbose=False)
            except Exception:
                self.model = None
                self._boost_signature = None
            raise RuntimeError("Could not configure glossary phrase boosting") from exc
        self._boost_signature = signature
        print(f"Glossary phrase boosting: {len(phrases)} phrase(s), strength={self.config.glossary_boost:g}", flush=True)

    def transcribe(self, audio_path: Path, requested: str | None, terms: list[str] | None = None) -> tuple[str, str]:
        import torch
        # NeMo transcription mutates decoder state; requests must not interleave.
        with self.lock:
            self.load(requested)
            # Build the tree outside inference_mode: its persistent buffers need
            # normal tensor version counters for NeMo's PyTorch scoring cache.
            self.configure_boosting(terms or [])
            with torch.inference_mode():
                output = self.model.transcribe([str(audio_path)], batch_size=1, verbose=False)
            if isinstance(output, tuple):
                output = output[0]
            hypothesis = output[0]
            text = hypothesis if isinstance(hypothesis, str) else hypothesis.text
            return str(text).strip(), self.model_id


def connection_urls(host: str, port: int) -> list[str]:
    if host not in {"0.0.0.0", "", "::"}:
        return [f"http://{'[' + host + ']' if ':' in host else host}:{port}"]
    addresses = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))
            addresses.add(sock.getsockname()[0])
    except OSError:
        pass
    try:
        addresses.update(item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return [f"http://{address}:{port}" for address in sorted(addresses)
            if not (ipaddress.ip_address(address).is_loopback or ipaddress.ip_address(address).is_link_local)]


class UploadLimit:
    def __init__(self, app, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        try:
            length = int(headers.get(b"content-length", b"0"))
        except ValueError:
            return await JSONResponse({"detail": "Invalid Content-Length"}, status_code=400)(scope, receive, send)
        if length > self.limit:
            return await JSONResponse({"detail": "Audio request is too large"}, status_code=413)(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.limit:
                raise HTTPException(413, "Audio request is too large")
            return message

        await self.app(scope, limited_receive, send)


def create_app(config: Settings, engine: Any = None) -> FastAPI:
    models = engine if engine is not None else ParakeetModels(config)
    glossary = Glossary(config.glossary_path)

    @asynccontextmanager
    async def lifespan(app):
        models.load(config.model)
        print("\nMiRAI Head connection URL(s):", flush=True)
        for url in connection_urls(config.host, config.port) or [f"http://127.0.0.1:{config.port} (local only)"]:
            print(f"  {url}", flush=True)
        print("", flush=True)
        yield

    app = FastAPI(title="MiRAI Parakeet OpenAI-Compatible Server", version="1.0.0", lifespan=lifespan)
    app.state.models = models
    app.add_middleware(UploadLimit, limit=config.max_upload_bytes + 1024 * 1024)

    def authorize(token):
        if config.api_key and not hmac.compare_digest((token or "").encode(), f"Bearer {config.api_key}".encode()):
            raise HTTPException(401, "Invalid or missing bearer token")

    @app.get("/health")
    def health():
        terms, _, filename = glossary.read("ja")
        return {"status": "ok" if models.loaded else "loading", "model": models.model_id or config.model,
                "device": models.device, "glossary_terms": len(terms), "glossary_file": filename,
                "glossary_boost": config.glossary_boost}

    @app.get("/v1/models")
    def list_models(authorization: str | None = Header(default=None)):
        authorize(authorization)
        local = [p.stem for p in config.model_dir.glob("*.nemo") if p.resolve().parent == config.model_dir.resolve()]
        ids = sorted(set([MODEL_NAME, models.model_id or config.model] + local))
        return {"object": "list", "data": [{"id": name, "object": "model", "owned_by": "local"} for name in ids]}

    @app.post("/v1/audio/transcriptions")
    def transcribe(file: UploadFile = File(...), model: str = Form(default="whisper-1"),
                   language: str | None = Form(default=None), response_format: str = Form(default="json"),
                   prompt: str | None = Form(default=None), temperature: float = Form(default=0.0),
                   authorization: str | None = Header(default=None)):
        started = time.perf_counter()
        completed = None
        try:
            authorize(authorization)
            response_format = response_format.strip().lower()
            if response_format not in {"json", "text", "verbose_json"}:
                raise HTTPException(400, "response_format must be json, text, or verbose_json")
            if not 0 <= temperature <= 1:
                raise HTTPException(400, "temperature must be between 0 and 1")
            normalized_language = (language or "auto").strip().lower()
            if normalized_language not in {"", "auto", "ja", "japanese", "ja-jp", "ja_jp"}:
                raise HTTPException(400, "This Parakeet model supports Japanese (ja) only")
            models.resolve(model)
            terms, replacements, glossary_file = glossary.read("ja")
            # Each request owns all temporary files, including exceptions and silence.
            with tempfile.TemporaryDirectory(prefix="mirai-parakeet-") as folder:
                source = Path(folder) / "upload.audio"
                copied = 0
                with source.open("wb") as stream:
                    while chunk := file.file.read(1024 * 1024):
                        copied += len(chunk)
                        if copied > config.max_upload_bytes:
                            raise HTTPException(413, "Audio file is too large")
                        stream.write(chunk)
                if copied == 0:
                    raise HTTPException(400, "Audio file is empty")
                audio = decode_audio(source, config.max_audio_seconds)
                accepted, vad = speech_gate(audio)
                reason = "" if accepted else vad["reason"]
                text, used_model = "", models.model_id or config.model
                if accepted:
                    normalized = Path(folder) / "speech.wav"
                    sf.write(normalized, audio, SAMPLE_RATE, subtype="PCM_16")
                    text, used_model = models.transcribe(normalized, model, terms=terms)
                    if repetitive(text):
                        text, reason = "", "repetition"
                    else:
                        text = glossary.apply(text, replacements)
                # Do not fabricate Whisper confidence scores or word timestamps.
                verbose = {"task": "transcribe", "language": "ja", "text": text, "model": used_model,
                           "duration": vad["duration"], "glossary_terms": len(terms), "glossary_file": glossary_file,
                           "segments": [], "suppressed": bool(reason), "suppressed_reason": reason,
                           "retry_used": False, "vad": vad, "quality": {"repeated": reason == "repetition"},
                           "word_boosting": {"applied": bool(accepted and terms and config.glossary_boost > 0),
                                             "terms": len(terms), "strength": config.glossary_boost},
                           "ignored_parameters": (["prompt"] if prompt else []) + (["temperature"] if temperature else [])}
            completed = text
            if response_format == "text":
                return PlainTextResponse(text)
            return JSONResponse(verbose if response_format == "verbose_json" else {"text": text})
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception as exc:
            print(f"Transcription error: {type(exc).__name__}: {exc}", flush=True)
            raise HTTPException(500, "Transcription failed; see the server console") from exc
        finally:
            file.file.close()
            elapsed = time.perf_counter() - started
            if completed is not None:
                print(f"STT completed: {elapsed:.3f}s | text={json.dumps(completed, ensure_ascii=False)}", flush=True)
            else:
                print(f"STT failed: {elapsed:.3f}s", flush=True)

    return app


def main():
    parser = argparse.ArgumentParser(description="MiRAI Head compatible Japanese Parakeet server")
    parser.add_argument("--host", default=os.getenv("MIRAI_PARAKEET_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MIRAI_PARAKEET_PORT", "8000")))
    parser.add_argument("--model", default=os.getenv("MIRAI_PARAKEET_MODEL", MODEL_REPO))
    parser.add_argument("--model-dir", type=Path, default=Path(os.getenv("MIRAI_PARAKEET_MODEL_DIR", str(ROOT / "models"))))
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default=os.getenv("MIRAI_PARAKEET_DEVICE", "auto"))
    parser.add_argument("--max-upload-mib", type=int, default=int(os.getenv("MIRAI_PARAKEET_MAX_UPLOAD_MIB", "25")))
    parser.add_argument("--max-audio-seconds", type=float, default=300)
    parser.add_argument("--glossary", type=Path, default=Path(os.getenv("MIRAI_PARAKEET_GLOSSARY", str(ROOT / "glossary.txt"))))
    parser.add_argument("--glossary-boost", type=float, default=float(os.getenv("MIRAI_PARAKEET_GLOSSARY_BOOST", "1.0")),
                        help="Phrase boosting strength (default: 1.0; 0 disables decoding-time boosting)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.max_upload_mib < 1 or not math.isfinite(args.max_audio_seconds) or args.max_audio_seconds <= 0:
        parser.error("Invalid port, upload limit or audio duration limit")
    if not math.isfinite(args.glossary_boost) or args.glossary_boost < 0:
        parser.error("--glossary-boost must be a finite non-negative number")
    configured_model = MODEL_REPO if args.model.lower() in WHISPER_ALIASES else args.model
    config = Settings(host=args.host, port=args.port, model=configured_model, model_dir=args.model_dir.expanduser().resolve(),
                      device=args.device, max_upload_bytes=args.max_upload_mib * 1024 * 1024,
                      max_audio_seconds=args.max_audio_seconds, glossary_path=args.glossary.expanduser().resolve(),
                      glossary_boost=args.glossary_boost,
                      api_key=os.getenv("MIRAI_PARAKEET_API_KEY", "").strip())
    config.home.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(config.home / "cache" / "huggingface"))
    import uvicorn
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="info")


if __name__ == "__main__":
    main()
