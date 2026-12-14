import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mirai_parakeet_server import (Glossary, JapanesePhraseTokenizer, MODEL_NAME, ParakeetModels, Settings,
                                   create_app, decode_audio, repetitive)


def wav(samples=None, rate=16000):
    stream = io.BytesIO()
    sf.write(stream, np.zeros(rate) if samples is None else samples, rate, format="WAV")
    return stream.getvalue()


class FakeEngine:
    loaded = True
    model_id = MODEL_NAME
    device = "cpu"

    def __init__(self, config):
        self.resolver = ParakeetModels(config)
        self.calls = 0
        self.result = "こんにちは"
        self.files = []

    def load(self, model):
        pass

    def resolve(self, model):
        return self.resolver.resolve(model)

    def transcribe(self, path, model, terms=None):
        self.calls += 1
        self.terms = terms
        self.files.append(path)
        self.asserted_audio = sf.info(path)
        return self.result, self.model_id


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.config = Settings(model_dir=self.base / "models", home=self.base,
                               glossary_path=self.base / "glossary.txt")
        self.engine = FakeEngine(self.config)
        self.client = TestClient(create_app(self.config, self.engine))

    def tearDown(self):
        self.client.close()
        self.folder.cleanup()

    def post(self, data=None, payload=None, **kwargs):
        return self.client.post("/v1/audio/transcriptions", data=data or {},
                                files={"file": ("speech.wav", wav() if payload is None else payload, "audio/wav")}, **kwargs)

    def test_health_and_model_list(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        result = self.client.get("/v1/models").json()
        self.assertEqual(result["object"], "list")
        self.assertIn(MODEL_NAME, [item["id"] for item in result["data"]])

    def test_silence_skips_model_and_preserves_schema(self):
        result = self.post({"response_format": "verbose_json", "model": "large-v3-turbo"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["text"], "")
        self.assertEqual(result.json()["suppressed_reason"], "low_energy")
        self.assertEqual(result.json()["segments"], [])
        self.assertEqual(self.engine.calls, 0)

    def test_formats_and_normalization(self):
        samples = np.zeros((44100, 2), dtype=np.float32)
        with patch("mirai_parakeet_server.speech_gate", return_value=(True, {"duration": 1.0})):
            self.assertEqual(self.post({"response_format": "json"}, wav(samples, 44100)).json(), {"text": "こんにちは"})
            result = self.post({"response_format": "text"})
            self.assertEqual(result.text, "こんにちは")
            self.assertTrue(result.headers["content-type"].startswith("text/plain"))
        self.assertEqual(self.engine.asserted_audio.samplerate, 16000)
        self.assertEqual(self.engine.asserted_audio.channels, 1)
        self.assertTrue(all(not path.exists() for path in self.engine.files))

    def test_repetition_is_suppressed(self):
        self.engine.result = "ありがとう" * 8
        with patch("mirai_parakeet_server.speech_gate", return_value=(True, {"duration": 1.0})):
            result = self.post({"response_format": "verbose_json"}).json()
        self.assertEqual(result["text"], "")
        self.assertEqual(result["suppressed_reason"], "repetition")

    def test_unsupported_inputs_and_model_path_traversal(self):
        for data in [{"response_format": "srt"}, {"temperature": "2"}, {"temperature": "nan"},
                     {"language": "en"}, {"model": "../private.nemo"}, {"model": "missing"}]:
            with self.subTest(data=data):
                self.assertEqual(self.post(data).status_code, 400)
        self.assertEqual(self.post(payload=b"").status_code, 400)
        self.assertEqual(self.post(payload=b"invalid audio data").status_code, 400)
        self.assertEqual(self.client.post("/v1/audio/transcriptions").status_code, 422)

    def test_bearer_auth(self):
        self.config.api_key = "secret"
        self.assertEqual(self.client.get("/v1/models").status_code, 401)
        self.assertEqual(self.post().status_code, 401)
        headers = {"Authorization": "Bearer secret"}
        self.assertEqual(self.post(headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_file_limit_and_duration_limit(self):
        self.config.max_upload_bytes = 10
        self.assertEqual(self.post().status_code, 413)
        self.config.max_upload_bytes = 1024 * 1024
        self.config.max_audio_seconds = 0.5
        self.assertEqual(self.post().status_code, 400)

    def test_request_limit_checks_chunked_uploads(self):
        app = create_app(Settings(max_upload_bytes=10), self.engine)
        with TestClient(app) as client:
            response = client.post("/v1/audio/transcriptions", content=iter([b"x" * (1024 * 1024 + 20)]),
                                   headers={"Content-Type": "multipart/form-data; boundary=test"})
        self.assertEqual(response.status_code, 413)

    def test_glossary_reload_and_ignored_whisper_parameters(self):
        (self.base / "glossary.ja.txt").write_text("こんにちは\t今日は\nMiRAI\n", encoding="utf-8")
        with patch("mirai_parakeet_server.speech_gate", return_value=(True, {"duration": 1.0})):
            data = {"response_format": "verbose_json", "prompt": "MiRAI", "temperature": "0.4"}
            result = self.post(data).json()
            self.assertEqual(result["text"], "今日は")
            self.assertEqual(result["glossary_terms"], 2)
            self.assertEqual(result["ignored_parameters"], ["prompt", "temperature"])
            self.assertEqual(self.engine.terms, ["今日は", "MiRAI"])
            self.assertTrue(result["word_boosting"]["applied"])
            (self.base / "glossary.ja.txt").write_text("こんにちは\t今晩は", encoding="utf-8")
            self.assertEqual(self.post().json()["text"], "今晩は")

    def test_model_failure_cleans_up_and_returns_500(self):
        files = []
        def fail(path, model, terms=None):
            files.append(path)
            raise RuntimeError("test inference failure")
        self.engine.transcribe = fail
        with patch("mirai_parakeet_server.speech_gate", return_value=(True, {"duration": 1.0})):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertTrue(all(not path.exists() for path in files))

    def test_local_model_and_alias(self):
        self.config.model_dir.mkdir()
        (self.config.model_dir / "custom.nemo").touch()
        self.config.model = "custom"
        self.assertEqual(self.engine.resolve("whisper-1")[1], "custom")
        self.assertEqual(self.engine.resolve("large-v3-turbo")[1], "custom")

    def test_glossary_single_pass(self):
        self.assertEqual(Glossary.apply("AB A", [("A", "AB"), ("AB", "C")]), "C AB")
        self.assertFalse(repetitive("今日はいい天気です"))

    def test_plain_dictionary_is_passed_to_decoder_and_can_be_disabled(self):
        (self.base / "glossary.ja.txt").write_text("MiRAI Head\nParakeet\nMiRAI Head\n", encoding="utf-8")
        self.assertEqual(self.client.get("/health").json()["glossary_terms"], 2)
        self.assertEqual(self.client.get("/health").json()["glossary_file"], "glossary.ja.txt")
        with patch("mirai_parakeet_server.speech_gate", return_value=(True, {"duration": 1.0})):
            result = self.post({"response_format": "verbose_json"}).json()
            self.assertEqual(self.engine.terms, ["MiRAI Head", "Parakeet"])
            self.assertTrue(result["word_boosting"]["applied"])
            self.config.glossary_boost = 0
            self.assertFalse(self.post({"response_format": "verbose_json"}).json()["word_boosting"]["applied"])
            (self.base / "glossary.ja.txt").unlink()
            self.post()
            self.assertEqual(self.engine.terms, [])


class BoostingConfigurationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Exercise the real NeMo/OmegaConf config schema without loading weights.
        from omegaconf import OmegaConf
        cls.OmegaConf = OmegaConf

    def setUp(self):
        import copy
        from types import SimpleNamespace
        self.manager = ParakeetModels(Settings())
        original = self.OmegaConf.create({"strategy": "greedy_batch", "greedy": {"use_cuda_graph_decoder": True}})
        self.manager.model = SimpleNamespace(cfg=SimpleNamespace(decoding=original), tokenizer=object(), decoding=SimpleNamespace())
        self.manager._base_decoding = copy.deepcopy(original)
        self.calls = []

        def change(cfg, verbose=False):
            self.calls.append(cfg)
            self.manager.model.cfg.decoding = cfg
        self.manager.model.change_decoding_strategy = change

    def test_tree_cache_refresh_and_reset(self):
        self.manager.configure_boosting([])
        self.assertEqual(len(self.calls), 0)
        self.manager.configure_boosting(["MiRAI", "MiRAI"])
        cfg = self.calls[-1]
        self.assertEqual(list(cfg.greedy.boosting_tree.key_phrases_list), ["MiRAI"])
        self.assertFalse(cfg.greedy.boosting_tree.use_triton)
        self.assertFalse(cfg.greedy.use_cuda_graph_decoder)
        self.manager.configure_boosting(["MiRAI"])
        self.assertEqual(len(self.calls), 1)
        self.manager.configure_boosting(["Parakeet"])
        self.assertEqual(len(self.calls), 2)
        self.manager.configure_boosting([])
        self.assertTrue(self.calls[-1].greedy.use_cuda_graph_decoder)
        self.assertNotIn("boosting_tree", self.calls[-1].greedy)

    def test_zero_strength_restores_original_decoder(self):
        self.manager.configure_boosting(["MiRAI"])
        self.manager.config.glossary_boost = 0
        self.manager.configure_boosting(["MiRAI"])
        self.assertNotIn("boosting_tree", self.calls[-1].greedy)

    def test_tree_is_built_outside_inference_mode(self):
        import torch
        observed = []
        original_change = self.manager.model.change_decoding_strategy
        def change(config, verbose=False):
            observed.append(torch.is_inference_mode_enabled())
            original_change(config, verbose)
        self.manager.model.change_decoding_strategy = change
        self.manager.load = lambda requested: None
        def infer(*args, **kwargs):
            self.assertTrue(torch.is_inference_mode_enabled())
            return ["認識結果"]
        self.manager.model.transcribe = infer
        self.manager.transcribe(Path("unused.wav"), None, terms=["MiRAI"])
        self.assertEqual(observed, [False])

    def test_japanese_phrases_match_without_sentence_start_token(self):
        from types import SimpleNamespace
        tokenizer = SimpleNamespace(text_to_ids=lambda text: [1, 2, 3], ids_to_tokens=lambda ids: ["▁"])
        adapted = JapanesePhraseTokenizer(tokenizer)
        self.assertEqual(adapted.text_to_ids("転機"), [2, 3])
        self.assertEqual(adapted.text_to_ids("MiRAI"), [2, 3])
        self.assertEqual(tokenizer.text_to_ids("転機"), [1, 2, 3])
        tokenizer.ids_to_tokens = lambda ids: ["▁Mi"]
        self.assertEqual(adapted.text_to_ids("MiRAI"), [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
