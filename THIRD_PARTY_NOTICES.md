# 第三者ソフトウェアとモデル

このリポジトリは HTTP サーバー、起動・導入スクリプト、テストとドキュメントを配布します。モデルの重み、Python 実行環境、Ubuntu イメージ、CUDA ランタイムなどは同梱せず、必要に応じて各配布元から取得します。それぞれのライセンスと利用条件が適用されます。

## 日本語音声認識モデル

- モデル: [dena-ai/parakeet-tdt_ctc-0.6b-ja-dialogue](https://huggingface.co/dena-ai/parakeet-tdt_ctc-0.6b-ja-dialogue)
- 提供・追加学習: DeNA AI
- ベースモデル: NVIDIA の [nvidia/parakeet-tdt_ctc-0.6b-ja](https://huggingface.co/nvidia/parakeet-tdt_ctc-0.6b-ja)
- モデルライセンス: [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)

DeNA が公開した日本語会話向けの追加学習済みモデルを利用します。本サーバーはモデルの重みを再学習・変更せず、辞書誘導はデコード時に適用します。モデルを別途再配布する場合も、モデルカードと CC BY 4.0 の表示条件を確認してください。

## 主な実行時依存

- [NVIDIA NeMo Speech](https://github.com/NVIDIA-NeMo/Speech)
- [PyTorch](https://pytorch.org/) / [torchaudio](https://github.com/pytorch/audio)
- [Hugging Face Hub](https://github.com/huggingface/huggingface_hub)
- [FastAPI](https://github.com/fastapi/fastapi) / [Uvicorn](https://github.com/encode/uvicorn)
- [python-multipart](https://github.com/Kludex/python-multipart)
- [webrtcvad-wheels](https://pypi.org/project/webrtcvad-wheels/)
- [SoundFile](https://python-soundfile.readthedocs.io/) / [NumPy](https://numpy.org/) / [SciPy](https://scipy.org/)
- [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) と、同パッケージが提供する FFmpeg バイナリ

依存パッケージのソース・バイナリには、それぞれのライセンス、著作権表示、再配布条件があります。パッケージや環境を再配布する場合は、導入済みの版に付属するライセンス情報も確認してください。WSL2 方式では [Ubuntu](https://ubuntu.com/legal) のルートファイルシステムを公式配布元から取得します。

## API 互換先

[Snail921/MiRai-Server-for-Whisper](https://github.com/Snail921/MiRai-Server-for-Whisper) の公開 API と起動動作を参照して互換インターフェースを実装しています。Whisper 本体や Whisper のモデル重みは使用しません。
