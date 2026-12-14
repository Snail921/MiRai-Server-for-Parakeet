# 利用ガイド

このガイドはリポジトリのルートフォルダで操作することを前提にしています。API は日本語専用です。インストールの詳しい要件と構成は [README](../README.md) を参照してください。

## 1. 環境を導入する

### 既存の Windows Python を使う

1. `install_parakeet_existing.bat` をダブルクリックします。
2. 使用可能な Python 3.12 / 3.13 x64 が表示されます。ない場合は表示された公式サイトまたは winget コマンドで Python を導入し、バッチを再実行します。
3. 再利用できる PyTorch がなければ、CPU 版の `1` または GPU 版の `2` を選択します。GPU 版は CUDA 12.9 対応の PyTorch を取得します。システムの CUDA Toolkit を更新する操作ではありません。
4. モデルのダウンロードと無音推論テストが終了し、`SUCCESS` が表示されるまで待ちます。

Python を明示する場合や、導入前に環境を調べる場合は以下を使用します。

```powershell
.\install_parakeet_existing.bat -PythonPath "C:\path\to\python.exe"
.\install_parakeet_existing.bat -CheckOnly
```

NeMo などを追加する場所は `.runtime-native/venv/` です。選択した Python の既存パッケージも参照するため、元の Python 環境を削除・更新した場合は影響を受けます。すべての既存 Python 環境での動作を保証するものではありません。

### 専用 WSL2 環境を使う

`install_parakeet.bat` をダブルクリックします。WSL が未導入なら Windows の管理者承認が必要です。案内が出たら Windows を再起動し、同じバッチを再実行してください。既存の Ubuntu は使わず、クローン先専用の環境を `.runtime/wsl/` に作ります。

WSL の通常の NAT 構成では、Windows の localhost から接続できても、MiRAI Head など LAN 上の別端末からは接続できない場合があります。LAN 利用には WSL のミラーネットワークまたは Windows のポート転送設定が必要です。バッチはこれらの設定を自動変更しません。Windows ネイティブ版ではこの WSL 特有の設定は不要です。

## 2. サーバーを起動する

`start_mirai_parakeet_server.bat` をダブルクリックします。初回は HTTP サーバー用パッケージを追加します。モデルの準備が完了すると、接続先が表示されます。

```text
MiRAI Head connection URL(s):
  http://192.168.1.100:8000
```

MiRAI Head には、同じネットワーク内の実際の接続先 URL を設定してください。別端末から接続する場合、`127.0.0.1` や `0.0.0.0` は接続先として使いません。複数の URL が出た場合は、MiRAI Head と同じ LAN のアドレスを選択します。

起動後の停止はサーバー画面の `Ctrl+C` です。Windows Firewall の確認が出たら、使用するプライベートネットワークで Python の受信を許可してください。既定では API キーを要求しません。信頼できる LAN で使用し、インターネットへ直接公開しないでください。

```bat
start_mirai_parakeet_server.bat --port 8080
start_mirai_parakeet_server.bat --device cpu
start_mirai_parakeet_server.bat --host 127.0.0.1
```

Whisper サーバーと同時起動する場合は、片方のポートを変更します。設定例はコマンドプロンプト用です。

```bat
set "MIRAI_PARAKEET_PYTHON=C:\path\to\venv\Scripts\python.exe"
start_mirai_parakeet_server.bat
```

Windows 版と WSL 版の両方がある場合、既定では Windows 版を優先します。WSL 版を選ぶ場合は以下を指定します。

```bat
set "MIRAI_PARAKEET_RUNTIME=wsl"
start_mirai_parakeet_server.bat
```

## 3. HTTP API を確認する

同じ PC からヘルスチェックします。

```bat
curl.exe --fail-with-body http://127.0.0.1:8000/health
```

成功例です。辞書の語数やファイル名は使用状況で変わります。

```json
{
  "status": "ok",
  "model": "parakeet-tdt_ctc-0.6b-ja-dialogue",
  "device": "cuda",
  "glossary_terms": 0,
  "glossary_file": "",
  "glossary_boost": 1.0
}
```

WAV などの音声を送信する例です。音声はサーバー側で16 kHz モノラルへ変換します。

```bat
curl.exe --fail-with-body http://127.0.0.1:8000/v1/audio/transcriptions -F "file=@C:\path\speech.wav" -F "model=whisper-1" -F "language=ja" -F "response_format=json"
```

```json
{"text":"こんにちは。"}
```

`model=whisper-1` や `large-v3-turbo` は互換用の別名で、起動時に設定した Parakeet モデルを使います。`language=auto` も日本語として処理します。英語などの言語指定はエラーです。

`response_format=text` ならプレーンテキスト、`verbose_json` なら辞書誘導の適用状態、無音抑制の理由、音声長なども返します。`prompt` と `temperature` は互換用に受け付けますが、推論へ反映しません。音声が短すぎる、低音量、非音声と判定された場合は、成功応答でも `text` は空になります。

## 4. 固有名詞を辞書で誘導する

`glossary.example.txt` を `glossary.ja.txt` としてコピーし、UTF-8 で1行に1語記載します。

```text
MiRAI Head
Parakeet
固有名詞
```

登録語は認識中の候補スコアを調整する Phrase Boosting に使います。`glossary.ja.txt` がなければ `glossary.txt` を使います。辞書の編集は次の認識から反映され、再起動は不要です。辞書を空にすると通常のデコーダーへ戻ります。

既定の強さは1.0です。登録語が十分に反映されない場合は少しずつ調整します。大きな値では、発話していない語が挿入されるなどの誤認識が増える場合があります。

```bat
start_mirai_parakeet_server.bat --glossary-boost 1.5
start_mirai_parakeet_server.bat --glossary-boost 0
```

認識後の表記補正も併用できます。以下の左右は空白ではなく **タブ1文字** で区切ります。右側の表記は認識時にも誘導します。

```text
未来ヘッド	MiRAI Head
パラキート	Parakeet
```

辞書で必ず正しく認識できるわけではありません。辞書を有効にすると CUDA Graph デコーダーを無効にするため、処理が遅くなる場合があります。個人用の `glossary.txt` / `glossary.*.txt` は Git の管理対象から除外しています。配布用の例だけを追跡します。

## 5. API キーを使う

コマンドプロンプトで設定してから起動します。

```bat
set "MIRAI_PARAKEET_API_KEY=your-own-secret"
start_mirai_parakeet_server.bat
```

クライアントは `Authorization: Bearer your-own-secret` を付けます。`/health` は認証不要です。MiRAI Head 側でも認証ヘッダーを設定できることを確認してから有効にしてください。

## 困ったとき

| 症状 | 確認すること |
| --- | --- |
| Python が見つからない | Python 3.12 / 3.13 x64 を導入するか、インストーラーの `-PythonPath` で指定してください。 |
| `No matching distribution` | 表示された Python とパッケージ版を確認してください。Windows 版は torch / torchaudio 2.8.0 の配布を導入前にチェックします。 |
| 読み込み時に `0xC0000005` | Windows 用インストーラーを再実行し、kaldialign 0.9.1 の固定を適用してください。改善しない場合は `logs/install-existing.log` の直前の表示も確認します。 |
| CUDA が使えない | 対応した Windows NVIDIA ドライバーと CUDA 対応 PyTorch が必要です。Toolkit を入れるだけでは解決しません。CPU なら `--device cpu` を指定します。 |
| ポート8000を使用できない | Whisper など別サーバーを停止するか、`--port 8080` で変更してください。 |
| 同じ PC からは使えるが別端末から使えない | LAN アドレス、Windows Firewall、Wi-Fi の端末間通信制限を確認します。WSL の場合はミラーネットワークまたはポート転送も確認します。 |
| 結果が空になる | 音声の長さ、音量、雑音を確認してください。`verbose_json` の `suppressed_reason` に判定理由が出ます。 |
| 辞書が効かない | UTF-8、ファイル名、`/health` の語数・強度、認識対象の表記を確認します。強度0では認識時の誘導は無効です。 |
| `expandable_segments not supported` の警告 | 検証環境でも表示されました。モデル準備と推論が成功していれば、この警告だけで停止する必要はありません。 |

インストール途中で止まった場合は原因を修正して同じバッチを再実行できます。通常の失敗で作業フォルダ全体を削除する必要はありません。導入後に実行環境やクローン先を移動しないでください。

コンソールには認識テキストが表示されます。ログやスクリーンショットを共有する場合は、認証情報や音声内容、個人情報を必要に応じて伏せてください。
