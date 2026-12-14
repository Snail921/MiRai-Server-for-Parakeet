"""Exercise NeMo phrase boosting on an installed model and a Japanese WAV."""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MIRAI_PARAKEET_HOME", str(ROOT / ".runtime-native"))
os.environ.setdefault("HF_HOME", str(ROOT / ".runtime-native/cache/huggingface"))

from mirai_parakeet_server import ParakeetModels, Settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--speech", type=Path, required=True)
    parser.add_argument("--phrase", default="転機")
    args = parser.parse_args()
    models = ParakeetModels(Settings())
    models.load()
    baseline = models.transcribe(args.speech, None)[0]
    print("BASELINE", baseline, flush=True)
    print("PHRASE TOKENS", models.model.tokenizer.ids_to_tokens(models.model.tokenizer.text_to_ids(args.phrase)), flush=True)
    for strength in (1.0, 3.0, 8.0, 20.0):
        models.config.glossary_boost = strength
        text, _ = models.transcribe(args.speech, None, terms=[args.phrase])
        assert list(models.model.cfg.decoding.greedy.boosting_tree.key_phrases_list) == [args.phrase]
        assert models.model.cfg.decoding.greedy.boosting_tree_alpha == strength
        print("BOOSTED", strength, text, flush=True)
    restored = models.transcribe(args.speech, None, terms=[])[0]
    assert restored == baseline
    print("DICTIONARY RESET OK", restored, flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
