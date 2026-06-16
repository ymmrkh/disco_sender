# browser-to-discord

ブラウザのタブ内容を監視して、変化があったら自動でDiscordに送信するツールです。  
バックグラウンドで常駐し、コンソールウィンドウは表示されません。

## できること

- 開いているすべてのタブ（または最前面タブのみ）を定期監視
- テキストに差分が出たとき、その差分（または全文）をDiscordへ自動送信
- スクリーンショットを同時送信
- ホットキーで即時手動送信（`Ctrl+Alt+S`）
- ホットキーで停止（`Ctrl+Alt+Q`）
- 起動後に開いた新規タブの初回内容を自動送信

## 必要な環境

- Windows（VBSを使ったバックグラウンド起動のため）
- Python 3.8 以上
- Google Chrome

## セットアップ

### 1. Pythonライブラリのインストール

```bash
pip install playwright requests keyboard pywin32
playwright install chromium
```

> `pywin32` は最前面ウィンドウ検出（`active`モード）に使います。無くても動きますが、`active`モードは機能しません。

### 2. Discord Webhook URLの取得

1. Discordのチャンネル設定 → **連携サービス** → **ウェブフック** → **新しいウェブフック**
   ※この取得はPCのブラウザかソフトからじゃないとできない。スマホアプリからは無理
3. 表示されたURLをコピー

### 3. スクリプトの設定を書き換える

`browser_to_discord.py` の `設定` セクションを編集します。

```python
# ============== 設定 ==============
DISCORD_WEBHOOK_URL = "https://discord.com/api/webhooks/..."  # ←ここに貼り付け
CDP_ENDPOINT        = "http://localhost:9222"                  # 通常変更不要

MONITOR_MODE        = "all"    # "all"=全タブ個別検知 / "active"=最前面タブのみ
URL_INCLUDES        = []       # 例: ["example.com"] で特定サイトのみ監視
URL_EXCLUDES        = []       # 例: ["google.com"] で除外

AUTO_INTERVAL       = 1.0     # 監視間隔（秒）
SEND_MODE           = "diff"  # "diff"=差分のみ / "full"=全文
SEND_NEW_PAGES      = True    # 新規タブの初回内容を送る
SEND_INITIAL        = False   # 起動時点で開いているタブの内容も送る

SEND_IMAGE          = True    # スクリーンショットも送る
FULL_PAGE_SHOT      = False   # True でページ全体（スクロール外も）をキャプチャ

MANUAL_ONLY         = False   # True にすると自動送信なし・手動のみ
HOTKEY              = "ctrl+alt+s"  # 手動即時送信
STOP_HOTKEY         = "ctrl+alt+q" # 停止
# ==================================
```

## 使い方

### 起動

**`start.vbs` をダブルクリック**（推奨）

- Chromeがリモートデバッグ付きで起動していない場合は自動的に起動します
- その後、コンソールウィンドウなしでスクリプトが常駐起動します

または手動で起動する場合:

```powershell
# 1. Chromeをリモートデバッグモードで起動
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome-debug"

# 2. スクリプトを起動（コンソールなし）
pythonw browser_to_discord.py

# または通常コンソール付きで確認しながら動かす場合
python browser_to_discord.py
```

> **注意**: `start.vbs` でChromeを起動した場合、プロファイルは `C:\chrome-debug` に分離されます。既存のChromeプロファイルとは別インスタンスです。

### 停止

| 方法 | 手順 |
|---|---|
| ホットキー | `Ctrl+Alt+Q` を押す（推奨） |
| バッチファイル | `stop.bat` をダブルクリック |
| PowerShell | `taskkill /PID (Get-Content browser_to_discord.pid) /F` |

### 手動送信

`Ctrl+Alt+S` を押すと、その時点の最前面タブの内容を即座にDiscordへ送信します。

## ファイル構成

```
.
├── browser_to_discord.py   # メインスクリプト
├── start.vbs               # 起動スクリプト（Chrome起動 + pythonw で常駐）
├── stop.bat                # 停止バッチ
├── browser_to_discord.pid  # 実行中PID（自動生成・停止時に削除）
└── browser_to_discord.log  # ログファイル（pythonw起動時に自動生成）
```

## 設定オプション詳細

| 設定名 | デフォルト | 説明 |
|---|---|---|
| `MONITOR_MODE` | `"all"` | `"all"`: 全タブを個別監視 / `"active"`: 最前面タブのみ |
| `URL_INCLUDES` | `[]` | 空=全URL対象。指定するとそのURLを含むタブのみ監視 |
| `URL_EXCLUDES` | `[]` | 指定URLを含むタブを除外 |
| `AUTO_INTERVAL` | `1.0` | 自動チェック間隔（秒） |
| `SEND_MODE` | `"diff"` | `"diff"`: 追加行のみ / `"full"`: 全文を毎回送信 |
| `SEND_NEW_PAGES` | `True` | 起動後に開いた新規タブの初回内容を送る |
| `SEND_INITIAL` | `False` | 起動時に既に開いているタブの内容も最初に送る |
| `SEND_IMAGE` | `True` | テキストと一緒にスクリーンショットを送る |
| `FULL_PAGE_SHOT` | `False` | `True` でページ全体（スクロール外も含む）を撮影 |
| `MANUAL_ONLY` | `False` | `True` にすると自動監視なし、ホットキー手動送信のみ |
| `DEBUG` | `True` | 監視状況のログを定期出力 |

## トラブルシューティング

**「Chrome に接続できません」と表示される**  
→ `start.vbs` からではなく手動でChromeを `--remote-debugging-port=9222` 付きで起動しているか確認してください。

**ホットキーが反応しない**  
→ `pip install keyboard` が完了しているか確認。また、`keyboard` ライブラリは管理者権限が必要な場合があります。

**ログを確認したい**  
→ `start.vbs` 経由で起動した場合、同フォルダの `browser_to_discord.log` に出力されます。

**スクリーンショットが送られない**  
→ `SEND_IMAGE = False` になっていないか確認してください。
