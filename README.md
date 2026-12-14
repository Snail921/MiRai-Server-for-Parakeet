# MiRAI Parakeet サーバー

DeNA の日本語会話用 Parakeet を、[MiRAI Server for Whisper](https://github.com/Snail921/MiRai-Server-for-Whisper) と互換の HTTP API として動かします。

日本語の文字起こし、CUDA による GPU 推論、無音・反復結果の抑制、認識中に固有名詞を誘導する辞書に対応しています。Windows x64 向けに、既存環境を利用するインストーラーと、専用 WSL2 環境を作るインストーラーを同梱しています。

## はじめて使う場合

1. [ZIP をダウンロード](https://github.com/Snail921/MiRai-Server-for-Parakeet/archive/refs/heads/main.zip) してローカルドライブへ展開します。Git を使う場合は以下のコマンドでも取得できます。
2. 下の表からインストーラーを1つ選び、ダブルクリックします。バッチ単体を別の場所へ移さず、`scripts` フォルダなどを含む構成を維持してください。
3. インストール成功後、`start_mirai_parakeet_server.bat` をダブルクリックします。
4. モデルの準備完了後、画面の `MiRAI Head connection URL(s)` に表示される LAN アドレスを MiRAI Head に設定します。

```powershell
git clone https://github.com/Snail921/MiRai-Server-for-Parakeet.git
cd MiRai-Server-for-Parakeet
```

| インストーラー | 選び方 |
| --- | --- |
| `install_parakeet_existing.bat` | Windows の既存 Python を利用。Python 3.12 / 3.13 x64 が必要です。不足時は導入先を案内します。Windows / RTX 4060 Ti で検証済みの方式です。 |
| `install_parakeet.bat` | Windows 側の Python を使わず専用 WSL2 環境を構築。初回は管理者承認・再起動が必要な場合があります。WSL2 版の新規導入・起動は実機未検証です。 |

初回は依存パッケージとモデルのダウンロードに時間がかかります。GPU を使う場合は対応した NVIDIA ドライバーが必要です。Windows の既存 CUDA Toolkit は必須ではなく、通常の推論では PyTorch の CUDA ランタイムを使います。モデル・実行環境はリポジトリに含まず、インストール時に取得します。

操作例とエラーへの対処は [利用ガイド](docs/USAGE.md)、モデルの出典は [第三者ソフトウェアとモデルの案内](THIRD_PARTY_NOTICES.md) を参照してください。

## サーバーの起動

環境導入済みなら **`start_mirai_parakeet_server.bat` をダブルクリック**してください。今回の `.runtime-native/venv`、一般的な `env` / `.venv` / `venv`、PATH 上の Python の順に、NeMo を読み込める環境を探します。`MIRAI_PARAKEET_PYTHON` または `PARAKEET_ASR_PYTHON` に Python のパスを指定することもできます。明示した `MIRAI_PARAKEET_PYTHON` が利用できなければ停止します。

サーバー用パッケージは不足時に自動導入します。モデルはインストーラーが保存した `model.json` とキャッシュを再利用します。ファイルがない場合は取得を試みます。既定は GPU 自動選択、`0.0.0.0:8000` での待受です。モデルが使えるようになると、画面に次のように表示します。

```text
Parakeet model 'parakeet-tdt_ctc-0.6b-ja-dialogue' is ready.
MiRAI Head connection URL(s):
  http://192.168.0.15:8000
```

表示された LAN アドレスを MiRAI Head のWhisper用サーバー URL に設定します。Whisper サーバーと同じポートでの同時起動は出来ませんが、基本的に同アドレス、同ポートを設定しWhisperまたはParakeetのどちらかを起動しMiRaiHeadから接続して利用してください。停止は `Ctrl+C` です。Windows Firewall の確認が出たら、使用するプライベートネットワークで受信を許可してください。初期設定では認証がないため、家庭内などの信頼できる LAN で使用してください。

```bat
start_mirai_parakeet_server.bat --port 8080 --device cpu
start_mirai_parakeet_server.bat --host 127.0.0.1 --port 8000
start_mirai_parakeet_server.bat --help
```

主なオプションは `--host`、`--port`、`--model`、`--model-dir`、`--device auto|cuda|cpu`、`--max-upload-mib`（既定25）、`--max-audio-seconds`（既定300）、`--glossary`、`--glossary-boost`（既定1.0）です。既定モデル以外のローカル `.nemo` を使う場合は `--model-dir` 内に配置し、`--model 名前` を指定します。API の model 項目から任意の外部ファイルや Hugging Face リポジトリは読み込めません。

環境変数 `MIRAI_PARAKEET_HOST`、`MIRAI_PARAKEET_PORT`、`MIRAI_PARAKEET_MODEL`、`MIRAI_PARAKEET_MODEL_DIR`、`MIRAI_PARAKEET_DEVICE`、`MIRAI_PARAKEET_MAX_UPLOAD_MIB`、`MIRAI_PARAKEET_GLOSSARY`、`MIRAI_PARAKEET_GLOSSARY_BOOST` でも既定値を設定できます。API キーが必要なら起動前に `MIRAI_PARAKEET_API_KEY` を設定し、リクエストに `Authorization: Bearer <キー>` を付けます。`/health` は元サーバーと同様に認証不要です。

WSL2 版だけ導入されている場合は、自動でその環境を使用します。両方ある場合に WSL を選ぶには `MIRAI_PARAKEET_RUNTIME=wsl`、Windows 版だけに限定するなら `native` を設定します。WSL2 の通常の NAT 構成では Windows の localhost への接続と LAN からの接続は別です。LAN 利用には WSL のミラーネットワークまたは Windows 側のポート転送・ファイアウォール設定が必要です。起動バッチはネットワーク設定を変更しません。CLI で渡すモデル・辞書のパスは選択した環境側のパスを指定してください。

## 互換 API

| エンドポイント | 内容 |
| --- | --- |
| `GET /health` | `status`、`model`、`device`、`glossary_terms`、`glossary_file` |
| `GET /v1/models` | OpenAI 形式のモデル一覧 |
| `POST /v1/audio/transcriptions` | multipart 音声ファイルの文字起こし |

```bat
curl.exe --fail-with-body http://127.0.0.1:8000/health
curl.exe --fail-with-body http://127.0.0.1:8000/v1/audio/transcriptions -F "file=@C:\path\speech.wav" -F "model=whisper-1" -F "language=ja" -F "response_format=json"
```

成功時は `{"text":"認識された文章"}` を返します。`response_format=text` はプレーンテキスト、`verbose_json` は抑制理由・音声長・VAD 診断なども返します。空ファイルや不正な音声は400、サイズ超過は413、認証エラーは401、推論障害は500です。

音声は16 kHz モノラルへ変換し、短すぎる音声、低音量、WebRTC VAD が非音声と判断した入力を抑制します。極端な反復出力も空文字にします。WAV/FLAC などは libsndfile、その他の形式は同梱 FFmpeg で変換するため、サーバー用にシステムの FFmpeg を手動導入する必要はありません。処理時間と認識テキストはコンソールに表示されます。一時音声は成功・失敗とも削除されます。

### Whisper との違い

- **日本語専用です。** `language` の省略・`auto`・`ja` は日本語として処理し、英語などの指定は400を返します。言語自動判定は行いません。
- クライアント互換のため `model=whisper-1`、`large-v3-turbo` などの標準 Whisper モデル名は、起動時に指定した Parakeet モデルへ割り当てます。Whisper 自体を読み込むことはありません。
- `prompt` と `temperature` は受け付けますが、Parakeet の TDT 推論には反映しません。指定された場合は `verbose_json.ignored_parameters` に表示します。
- `verbose_json.segments` は空配列です。Whisper 固有の単語・区間時刻、対数確率、無音確率を作りません。品質再試行は行わず `retry_used=false` です。
- 辞書は Whisper の初期プロンプトではなく、NeMo の Phrase Boosting でデコード中の候補スコアを調整します。認識後の表記補正も併用できます。

## 固有名詞を認識時に誘導する辞書

作業フォルダに UTF-8 の `glossary.ja.txt` を作成し、正しく認識してほしい表記を1行に1語ずつ記載します。[glossary.example.txt](glossary.example.txt) をコピーして編集しても構いません。`glossary.ja.txt` がなければ `glossary.txt` を使用します。空行と `#` で始まるコメントは無視します。

```text
MiRAI Head
Parakeet
固有名詞
```

これらの語が、TDT の認識候補を選ぶ段階で加点されます。モデルの再学習や、追加の言語モデルのダウンロードは不要です。日本語の先頭に独立した SentencePiece の空白トークンが付く場合は、辞書ツリーを作る際だけそれを除き、文中の語も候補に入るようにしています。通常の音声・テキストのトークン化は変更しません。

辞書の編集は次の音声認識から反映され、再起動は不要です。同じ語のリストではツリーを再構築しません。全語を削除すると元のデコーダー設定へ戻ります。複数リクエストの推論・辞書切り替えは順番に処理し、別リクエストの設定が混ざらないようにしています。

誘導の強さは既定1.0です。まず既定値を試し、必要な場合に少しずつ調整してください。大きすぎる値は、発話していない語の挿入や別の語の誤認識につながります。登録語の出力を保証する機能ではありません。

```bat
start_mirai_parakeet_server.bat --glossary-boost 1.5
start_mirai_parakeet_server.bat --glossary-boost 0
```

0 は認識時の誘導だけを無効にします。明示的な表記補正を併用する場合は、従来どおり `認識表記<TAB>置換後の表記` を記入します。補正行では置換後の表記を認識時にも誘導し、認識後には置換を1回だけ適用します。

`/health` で現在の辞書ファイル・語数・設定強度を確認できます。`verbose_json.word_boosting` は、そのリクエストで誘導を適用したか、語数と強度を示します（その語が出力されたことを保証する指標ではありません）。無音判定で推論しなかった場合は適用されません。

Windows での動作に合わせ、ツリーのスコア計算には Triton ではなく PyTorch を使用します。辞書が有効な間は CUDA Graph デコーダーを無効にするため、通常の認識より遅くなる場合があります。

方式の詳細は [NVIDIA の Word Boosting ドキュメント](https://docs.nvidia.com/nemo-framework/user-guide/26.02/nemotoolkit/asr/asr_customization/word_boosting.html) を参照してください。

## 実行環境のインストール

`install_parakeet.bat` をダブルクリックすると、このクローン専用の WSL2 / Ubuntu 24.04 環境を作り、Python・PyTorch・NeMo と DeNA の日本語 Parakeet モデルをインストールします。Windows 側の Python・Git・CUDA Toolkit の事前導入は不要です。

## 必要条件と使い方

- Windows 11 x64 を推奨。WSL2 を利用できる Windows 10 x64 にも対応する設計です。BIOS/UEFI の仮想化が必要です。
- インターネット接続と、目安として 30 GB 以上の空き容量を用意してください。CPU 推論でも十分なメモリが必要です。実際の使用量は依存パッケージや音声長によります。
- クローン先はローカルドライブにしてください。ネットワーク共有、移動式ドライブ、クラウド同期フォルダは避けてください。
- バッチを実行し、完了表示を待ちます。WSL 未導入時には管理者承認を求めます。Windows を再起動して、同じバッチを再実行してください。自動再起動はしません。
- NVIDIA GPU が WSL 内の PyTorch から利用可能なら GPU、利用できなければ CPU で検証します。GPU 利用には CUDA 12.9 に対応した Windows 用 NVIDIA ドライバーが必要です。ドライバーは自動インストールしません。

インストール後、モデルを実際に読み込み、16 kHz モノラル無音音声で推論します。この検証に成功した場合だけ完了を表示します。これはインストールの動作確認で、音声認識精度を測定するものではありません。

## 既存 Windows 環境を利用する別バッチ（検証用）

`install_parakeet_existing.bat` は WSL を使わず、既存の Windows 用 Python を調べて利用する別ルートです。元の `install_parakeet.bat` はそのまま残しています。Windows 直接実行版は実験的な構成で、NeMo の依存ライブラリが Windows 上で導入・実行できない場合は停止します。動作保証済みの Windows 配布版ではありません。

1. 実行中の venv / Conda、PATH、Python Launcher (`py -0p`) から Python を探します。このバッチでは Python 3.12 / 3.13 x64 を対象にします。見つからなければ公式ダウンロード URL と winget コマンドを案内して停止します。既存 Python の上書き更新はしません。
2. CUDA Toolkit (`nvcc`) と NVIDIA ドライバー情報を表示し、Python 内の PyTorch / torchaudio が実際に計算できるか調べます。Toolkit のバージョンだけで GPU 対応を判断しません。
3. `.runtime-native/venv/` を作り、選択した Python のパッケージを参照します。利用できる PyTorch 2.7 以上と同じバージョンの torchaudio があれば再利用します。インポートや計算に失敗するペアは再利用しません。
4. 再利用できなければ CPU 版 / CUDA 12.9 版 PyTorch 2.8 のダウンロードを選択できます。選択した Python に対応する Windows 用 torch / torchaudio の両方が配布先にあることを、大容量ダウンロード前に確認します。GPU を指定した直後に GPU 計算できなければ、ドライバー更新先を表示して停止します。
5. NeMo などの不足分をローカル venv に導入し、モデルを取得して推論を確認します。インストール先の切り替えで元の Python に追加・更新することはしません。ただし既存パッケージの参照に依存するため、元の環境を後から変更すると影響を受けます。

Python の場所を指定したい場合、またはインストールせずに診断したい場合は PowerShell で以下を実行できます。

```powershell
.\install_parakeet_existing.bat -PythonPath "C:\path\to\python.exe"
.\install_parakeet_existing.bat -CheckOnly
```

CUDA Toolkit 一式は通常の PyTorch 推論には不要なので、このバッチは Toolkit の自動ダウンロードや更新をしません。CUDA 対応 PyTorch が必要なランタイムを提供します。既存 PyTorch を再利用できれば、その分の重複ダウンロードを避けられます。Windows 用パッケージを WSL 用パッケージとして再利用することはできません。

依存パッケージのビルドで失敗した場合は Visual C++ Build Tools 等の導入先を表示しますが、コンパイラーを導入すればすべての Windows 非対応依存が解消するわけではありません。その場合は WSL2 版を利用してください。モデルとキャッシュは `.runtime-native/`、ログは `logs/install-existing.log`、成功時のパッケージ一覧は `logs/installed-packages-existing.txt` に保存します。

Windows / Python 3.12.2 の検証で `kaldialign` 0.10.0・0.11.0・0.12.0 のネイティブ拡張の読み込みがアクセス違反で終了したため、Windows 版では単体計算を確認した `0.9.1` に固定しています。この固定は WSL2 版には適用しません。再実行するとローカル venv 内の該当パッケージを変更します。

## 保存先・再実行

- `.runtime/wsl/`: 専用 Linux 環境の仮想ディスク。Python 環境、モデル、キャッシュもこのディスク内の `/opt/mirai-parakeet/` に保存します。
- `.runtime/distro.txt`: WSL 登録名。クローン先パスから生成するため、他の Ubuntu 環境を利用しません。
- `logs/install.log`: Windows 側の進行ログ。Linux の詳細は実行ウィンドウも参照してください。
- `logs/installed-packages.txt`: 成功時のパッケージ一覧。

失敗時は原因を修正して同じバッチを再実行できます。主要パッケージはバージョン固定、Ubuntu イメージは SHA256 検証済みのものだけを取り込みます。間接依存・Ubuntu 更新パッケージは完全固定していないため、将来も同一バイト列の環境を保証するロックファイルではありません。モデルは初回に取得したリビジョンを `model.json` に記録して再利用します。

WSL の登録は Windows ユーザー単位で管理されます。導入後にクローン先を移動・改名しないでください。削除する場合は、必要なデータを退避してから `.runtime/distro.txt` にある名前を指定して `wsl --unregister <名前>` を実行します。この操作はモデルを含む Linux 環境全体を削除します。その後、作業フォルダを削除できます。

## 検証状況

Windows 版では Python 3.12.2、PyTorch 2.8.0+cu129、RTX 4060 Ti の環境でモデルの復元と推論、日本語音声の HTTP 文字起こし、認識時の辞書誘導・更新・解除を確認しています。API・辞書設定などの自動テスト20件も通過しています。WSL の新規導入・起動と MiRAI Head 実機からの接続は未検証です。

```bat
.runtime-native\venv\Scripts\python.exe -m unittest discover -s tests -v
.runtime-native\venv\Scripts\python.exe tests\smoke_live_server.py --speech C:\path\japanese-speech.wav
```

後者は実際のモデルを読み込むローカル HTTP テストで、終了時にテストサーバーを停止します。`httpx` が必要です（現在の NeMo 環境には導入済み）。通常の利用にはテストスクリプトは不要です。

## 参照・ライセンス

- [対象モデルと利用例](https://huggingface.co/dena-ai/parakeet-tdt_ctc-0.6b-ja-dialogue): DeNA が NVIDIA の日本語 Parakeet を追加学習したモデル。モデルライセンスは CC BY 4.0 です。
- [NeMo Speech](https://github.com/NVIDIA-NeMo/Speech): WSL2 版は NeMo 3.0、Python 3.12、PyTorch 2.11 / CUDA 12.9、Windows 版の新規導入は PyTorch / torchaudio 2.8 を使用します。
- [Windows 用 torch 配布一覧](https://download.pytorch.org/whl/cu129/torch/) / [torchaudio 配布一覧](https://download.pytorch.org/whl/cu129/torchaudio/): Linux と Windows では取得可能なバージョンが異なります。
- [WSL コマンド](https://learn.microsoft.com/windows/wsl/basic-commands)
- [API 互換先の Whisper サーバー](https://github.com/Snail921/MiRai-Server-for-Whisper)
