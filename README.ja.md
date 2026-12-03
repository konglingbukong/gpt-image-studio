# GPT Image スタジオ

[English](README.md) · [中文](README.zh-CN.md) · **日本語** · [한국어](README.ko.md) · [Русский](README.ru.md)

**ご自身の OpenAI API キーで `gpt-image-2.6-sunburst` を使う画像生成ワークベンチです。AI エージェントに一言頼むだけで画像を生成でき、ローカルの Web ギャラリーで画像・1 枚ごとの費用・残高をリアルタイムに確認できます。**

![GPT Image スタジオ：ギャラリー](docs/screenshot.png)

*エージェントに頼むと、すぐに表示されます：*

![AI エージェントが生成中の様子を Web ギャラリーがリアルタイムで表示](docs/agent-sync.png)

## できること

- **AI エージェントから直接生成**：Claude Code、Codex などコマンドを実行できるエージェントに「2K 16:9 で〇〇の画像を」と頼むだけ。公式 API を呼び出してローカルに保存し、費用も教えてくれます。
- **Web ギャラリーとリアルタイム同期**：エージェントが生成している間はページに「生成中」カードとタイマーが表示され、完成すると結果に切り替わります。ページから直接生成することもできます。
- **すべてのパラメータに対応**：GPT Image 2 · GPT Image 2.5 / 2.6 の sunburst / flare、1K / 2K / 4K の任意のアスペクト比（最大 3840×2160）、品質 low から **xhigh / max** まで、参考画像は最大 16 枚、マスクによる部分再描画。
- **支出の集計。** 各画像のトークン使用量を基に日次・月次・累計の費用を表示し、直近の同期または手入力時の残高からその後の支出を差し引きます。
- **ギャラリー機能**：お気に入り、状態での絞り込み（完了 / 生成中 / 失敗）、検索、設定のワンクリック再利用、結果を参考画像にして続けて編集。削除した画像は `.trash` フォルダに移動し、完全には消えません。
- **どこでも使える**：同じページを GitHub Pages に置けます。ローカルサービスが動いているパソコンで開くと自動で接続し、それ以外の端末では「ブラウザモード」で動作します（キーと画像はそのブラウザ内に保存）。
- **AI に「残高を同期して」と頼む。** MCP を設定し、AI が操作できるブラウザで OpenAI にログインしてください。AI が請求ページの API 利用残高と組織を確認し、ローカルのワークベンチに記録します。定期的な更新には[任意のブラウザ拡張機能](extension/README.md)も使えます。
- **5 言語対応**：English・中文・日本語・한국어・Русский。ブラウザの言語に合わせて表示され、ページ上で切り替えもできます。
- **中継サービス対応**：one-api、new-api などの OpenAI 互換中継サービスに対応。画像 URL の応答、枚数課金、中継サービスの実残高の取得もできます（下の「中継サービス」を参照）。
- **ByteDance Seedream に公式対応**：Seedream 5.5 / 5.0 Pro / 5.0 Flash / 4.0 を Volcano Engine Ark（火山方舟）の公式 API で利用。中継サービスは不要です。同じモデルメニューに並び、5.5 は 4K・透過背景に対応、参照画像は最大 10 枚、料金は人民元で計算します（下の「Seedream」を参照）。
- **依存関係なし**：Python 3.9 以上だけで動きます。`pip install` は不要です。

### v0.5.0 の衣装・ポーズ集

ローカルのスタジオで、プロンプト入力欄の下にある **「衣装とポーズ」** を開きます。初回の準備は[ライブラリのダウンロード](#ライブラリのダウンロード)をご覧ください。

**1. 衣装を選ぶ。** 夏のミニワンピースから `SUM-0039` を選ぶと、コーラル色のドレス、かごバッグ、サンダルをまとめて確認できます。「参照画像に追加」を押します。

![夏のワンピース一覧と、選択したコーラル色の衣装 SUM-0039 のプレビュー](docs/library-outfits-ja.webp)

**2. 同じポーズを別の角度から見る。** 片脚を後ろに上げた `P024` のプレビューを、左から正面・側面・俯瞰の順に並べました。今回は俯瞰を2枚目に追加します。

![P024 の正面、側面、俯瞰のプレビュー。それぞれ選択中の角度がオレンジ色で示されている](docs/library-pose-angles-ja.webp)

**3. 画像の役割を指定する。** 参照画像には追加順に番号が付きます。ここでは画像1で衣装、画像2でポーズとカメラの角度を指定し、縦長9:16の夏のスナップ写真を指示しています。

![2枚の参照画像と、衣装・ポーズ・カメラの角度を番号で指定したプロンプト](docs/library-composer-ja.webp)

*スクリーンショット内の衣装・ポーズ素材の原作者は [@giaaibusi](https://x.com/giaaibusi) です。*

#### ライブラリのダウンロード

ローカル版の初回起動時、選択肢が画面に20秒間表示されると、衣装1,407点とポーズ288組（1,439画像）のダウンロードが始まります。合計約820 MB、インストール時の空き容量の目安は1.7 GBです。「ダウンロードしない」の選択は保存されます。後から「衣装とポーズ」で開始でき、ダウンロード中も停止できます。ポーズ素材は非商用に限られます。[保存先・設定と出典](README.md#local-outfit-and-pose-libraries)

## インストール

### Claude Code のスキルとして（おすすめ）

```bash
git clone https://github.com/konglingbukong/gpt-image-studio ~/.claude/skills/gpt-image
```

1. `start.bat`（Windows）または `sh start.sh`（macOS / Linux）を実行すると、ブラウザで `http://127.0.0.1:8765` が開きます。
2. 設定 → API で OpenAI API キーを入力し、「接続テスト」（無料）をクリックします。
3. Claude Code に画像の生成を頼みます。

キーは環境変数 `OPENAI_API_KEY` や `config.json` でも指定できます（`config.example.json` を参照。`config.json` は git の管理対象外です）。

### Web ページだけ使う（インストール不要）

**https://konglingbukong.github.io/gpt-image-studio/** を開き、設定でキーを入力すれば生成できます。この場合はブラウザモードで動作します。キーと画像はブラウザ内だけに保存され、ブラウザが OpenAI と直接通信するため、第三者のサーバーは経由しません。

### その他のエージェント（Codex・Cursor・Gemini・Antigravity・WorkBuddy など）

エージェントが対応している方法を選んでください。

**① MCP。** `scripts/mcp_server.py` を登録すると、`generate_image`、`check_connection`、`get_spending`、`sync_balance` が使えます。更新後は MCP サーバーに再接続してください。`<path>` はクローン先のフォルダです。

- **Claude Code**：`claude mcp add gpt-image -- python <path>/scripts/mcp_server.py`
- **Codex**（`~/.codex/config.toml`）：
  ```toml
  [mcp_servers.gpt-image]
  command = "python"
  args = ["<path>/scripts/mcp_server.py"]
  ```
- **Cursor / Gemini CLI / JSON で設定するその他のクライアント**（`mcpServers`）：
  ```json
  { "mcpServers": { "gpt-image": { "command": "python", "args": ["<path>/scripts/mcp_server.py"] } } }
  ```

**② スキルフォルダ**：`SKILL.md` 形式に対応したエージェント（Codex、WorkBuddy など）は、このフォルダをスキルディレクトリに置くだけで使えます。

**③ 説明ファイル**：コマンドを実行できるその他のエージェントには、[AGENTS.md](AGENTS.md) を読ませてください。

どの方法でも、画像は同じフォルダに保存され、Web ワークベンチにリアルタイムで表示されます。

**動作確認済み**：Claude Code、Codex（ChatGPT デスクトップ版を含む）、WorkBuddy、Antigravity、DeepSeek Harness（dsh）。対応状況の一覧、エージェントごとの設定方法、インターフェース仕様、新しいエージェントの追加手順は **[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md)** にあります。お使いのエージェントが未対応の場合は、Issues で「対応リクエスト」を作成するか、[CONTRIBUTING.md](CONTRIBUTING.md) を参考に接続して PR を送ってください。

## 中継サービス（OpenAI 互換プロキシ）

OpenAI に直接つなぐのではなく、中継サービス（one-api、new-api など）経由で gpt-image を使う人も多くいます。これらにも対応しています。

- **設定方法**：設定 → API の API URL に中継サービスのアドレス（通常 `/v1` で終わる）、API Key にそのキーを入力します。モデル名が異なる場合（例：`gpt-image-2.5`）は、モデルメニューに直接入力してください。
- **画像 URL**：base64 データの代わりに画像のリンクを返す中継サービスにも対応しています。画像は自動でダウンロードして保存します。
- **厳格な中継サービス**：公式 API 専用のパラメータ（`moderation`、`output_format`、`background`）を拒否される場合は、「**基本パラメータのみ送信**」をオンにしてください。該当するエラーが出たときは、メッセージでもこの設定を案内します。
- **枚数課金**：多くの中継サービスは 1 枚ごとの課金です。「料金 → 1 枚あたりの料金」を入力すると、トークンではなく枚数で費用を計算します。
- **実際の残高**：one-api / new-api 形式の請求エンドポイントに対応していれば、中継サービスの実際の残高を自動で取得します。補正は不要です。
- **接続テスト**：`GET /models` しか実装していない中継サービスでも使えます。

コマンドラインでは `config.json` の `"api_url"`、`"api_key"`、`"model"`、`"minimal_params": true`、`"rates": {"per_image": 0.04}`、`"balance_source": "auto" | "relay" | "manual"` で設定します。

## Seedream（ByteDance、Volcano Engine Ark）

Seedream モデルは GPT Image と同じモデルメニューに並びます。選ぶとリクエストは専用のキーで Volcano Engine Ark（火山方舟）の公式 API に直接送られ、中継サービスは通りません。

- **準備**：Volcano Engine Ark のコンソールで使う Seedream モデルを有効にし、チャージして API キーを作成します。キーは 設定 → API → **Seedream（Volcano Engine Ark）** に入力するか、環境変数 `ARK_API_KEY` に設定します。「**Seedream の接続テスト**」で無料で確認できます。
- **モデル**：Seedream 5.5（最大 4K、透過背景）、5.0 Pro（最大 2K、顔の品質が最も高い）、5.0 Flash（最安）、4.0。サイズは 1K / 1.5K / 2K / 4K の段階で、縦横比は 16:1 まで自由。参照画像は最大 10 枚（4.0 は 14 枚）。
- **料金**：Volcano Engine のアカウントから人民元で引き落とされ、1 枚あたり約 ¥0.12〜0.60（5.5 の 4K は ¥0.52）。USD の支出とは別に集計します。Ark のキーでは残高を取得できないため、設定 → 残高 → Volcano Engine で一度残高を入力し、チャージしたら記録してください。以降はこのツールの支出を差し引きます。
- **GPT Image との違い**：品質の設定とマスクによる部分修正はありません（変更内容はプロンプトに書きます）。AI 透かしは既定でオフ。「プロンプト書き換え」でモデルがプロンプトを書き換える度合い（標準 / 高速）を選べます。
- **海外アカウント（BytePlus ModelArk）**：Seedream の API URL を `https://ark.ap-southeast.bytepluses.com/api/v3` にし、モデル名は `dola-seedream-…` を使います。

コマンドライン：`python scripts/gen.py --prompt-file p.txt --model doubao-seedream-5-5-261028 --size "4K 9:16"`。`config.json` の項目：`"ark_api_key"`、`"ark_api_url"`、`"ark_watermark"`、`"ark_optimize"`、`"ark_low_balance_warn"`、`"ark_prices"`。

## コマンドライン

```bash
python scripts/gen.py --prompt-file prompt.txt --size "2K 16:9" --quality high --name cover
python scripts/gen.py --prompt "an orange cat" --size 1024x1024 --quality low
python scripts/gen.py --prompt-file p.txt --ref face.png --ref outfit.png --size "4K 9:16"
python scripts/gen.py --check          # キーとネットワークのテスト（無料）
python scripts/gen.py ... --json       # 1 行の JSON を出力（スクリプト・連携用）
```

すべてのパラメータは [SKILL.md](SKILL.md) に記載しています。コマンドラインのメッセージは英語が既定です（`config.json` に `"lang": "zh"` を書くと中国語になります）。

## 個人設定

スキルフォルダに `rules.local.md` を作成し、既定の仕様やプロンプトの書き方など、ご自身の好みを書いておくと、エージェントは生成前にそれを読みます。このファイルは git の管理対象外です。

## セキュリティ

- ローカルサービスは `127.0.0.1` のみで待ち受け、`Host` と `Origin` の両方を確認します。ローカルのページと、`config.json` の `allowed_origins` に記載したサイトからのリクエストだけを受け付けるため、他の Web ページに悪用されてお金を使われることはありません。
- キーは設定した API URL（既定は OpenAI 公式）にのみ送信されます。

## 料金について

費用は `config.json` の `rates`（USD / 100 万トークン）で計算します。既定値は執筆時点の gpt-image-2.5 の価格です（テキスト入力 5、画像入力 8、画像出力 30）。**OpenAI が価格を改定したら、設定 → 料金 で更新してください。** 表示される残高は推定値で、正確な金額は OpenAI のダッシュボードで確認してください。

## クレジット

UI のレイアウトは [CookSleep/gpt_image_playground](https://github.com/CookSleep/gpt_image_playground)（MIT）を参考にしています。コードは独自に作成しました。

## ライセンス

[MIT](LICENSE)
