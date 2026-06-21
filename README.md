# 予定リマインダー Discord Bot (takabot_v2)

スラッシュコマンドで予定を登録すると、当日が近づくにつれて自動でメンション通知する Discord Bot です。

- イベントの **n日前まで** は **interval 日おき（既定3日）** に通知
- **n日前以降** は **毎日** 通知し、残り日数をお知らせ
- `n`（毎日通知の開始日数）・通知時刻・メンション対象などを予定ごとに設定／編集可能
- **DM** でも作成・通知に対応

## コマンド

| コマンド | 説明 |
| --- | --- |
| `/schedule_add` | 予定を追加（`title`, `date` 必須。`time`/`daily_start`/`interval`/`mention_role`/`mention_user`/`mention_everyone`/`channel` は任意） |
| `/schedule_list` | 登録済みの予定をID付きで一覧表示 |
| `/schedule_delete` | `id` を指定して削除（作成者または管理者のみ） |
| `/schedule_edit` | `id` と変更したい項目を指定して編集（指定項目のみ変更） |
| `/help` | 使い方を表示 |

- 日付フォーマット: `YYYY-MM-DD`、時刻: `HH:MM`（24時間・日本時間 JST）
- 既定値: 通知時刻 `09:00`、毎日通知開始 `7日前`、間隔 `3日`

## 通知の仕組み

残り日数 `R`、毎日通知開始 `n`、間隔 `i` のとき:

- `R > n`: `R % i == 0` の日のみ通知（イベント日基準で i 日おき）
- `0 < R <= n`: 毎日通知
- `R == 0`: 当日メッセージ
- `R < 0`: 予定を自動削除

同じ日に二重送信されないよう `last_notified_date` で管理しています。

## セットアップ（ローカル）

1. [Discord Developer Portal](https://discord.com/developers/applications) で Bot を作成しトークンを取得
   - Bot の招待時に `applications.commands` と `bot` スコープを付与
   - メッセージ内容 Intent は不要
2. 依存をインストール

   ```bash
   python -m venv .venv
   source .venv/bin/activate    # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. トークンを設定して起動

   ```bash
   export DISCORD_TOKEN=xxxxx   # Windows(PowerShell): $env:DISCORD_TOKEN="xxxxx"
   python bot.py
   ```

起動するとスラッシュコマンドが自動同期されます（反映に数分かかる場合があります）。

## Docker で起動

```bash
docker build -t takabot .
docker run -d --name takabot \
  -e DISCORD_TOKEN=xxxxx \
  -v "$PWD/data:/data" \
  takabot
```

`-v` で `/data` をマウントすることで、コンテナを再起動しても予定データ（JSON）が保持されます。

## ファイル構成

| ファイル | 役割 |
| --- | --- |
| `bot.py` | エントリポイント。Client/Tree 初期化、通知ループ起動 |
| `commands.py` | スラッシュコマンド定義 |
| `scheduler.py` | 通知判定ロジックと定期チェックループ |
| `storage.py` | JSON の読み書きと予定 CRUD |
