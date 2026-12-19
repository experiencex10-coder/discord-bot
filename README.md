# Discord サーバー管理 & 一時部屋作成 Bot

Python (`discord.py`) で作成した、以下の機能を備えた Discord Bot です。

## 搭載機能

1. **ボタン選択による一時VC作成（通常VC / 仮メンバー用VC / 個室対応）**
   - `/room_panel`: 2種類のパネルから選んで設置でき、ボタンを押すだけで即座に一時VCを作成できます。
     - **通常VCパネル**: **「3人部屋」「4人部屋」「5人部屋」「フリールーム」「個室（赤）」**
     - **仮メンバー用VCパネル**: **「3人部屋」「4人部屋」「5人部屋」「大部屋」**
   - **個室（プライベートVC）**: 作成者本人だけが見えるプライベートVCを作成し、部屋内の **「➕ メンバーを招待」「➖ 許可を取消」** ボタンから入室できるメンバーを自由に管理できます。
   - パネルごとに **タイトル・説明文・作成先カテゴリー・利用可能ロール（最大3つ）** を設定できます。
   - `/room_create`: スラッシュコマンドから任意の部屋名でテキスト部屋・ボイス部屋を作成することもできます。
   - `/room_delete` または部屋内の **「🗑️ 部屋を削除」ボタン**: 作成者・管理者が手動で部屋を削除できます。
   - **自動削除**: 一時ボイス部屋は、全員が退出すると自動で削除されます。
2. **ボタン操作でのロール付与（各種ロールパネル）**
   - `/role_panel`: 最大5つのロールを選択し、ボタンを押すだけでロールの付与・解除（トグル）ができるパネルを設置します。
   - `/purpose_panel`: **「💎 参加目的を選択してください（💕 恋愛 / ☕ ノンプレ）」** パネルを設置します（排他切り替え式）。
   - `/notify_role_panel`: **「💬 雑談通知ロール」** パネル（緑ボタン・グレーボタンのトグル式）を設置します。
   - `/multi_role_panel`: **「その他ロール」** パネル（最大10ロールを複数選択プルダウンでまとめて選択・変更）を設置します。
   - いずれも Bot 再起動後もボタンがそのまま動作します。
3. **入退室通知（ウェルカムメッセージ・退出ログ）**
   - `/welcome_set` / `/welcome_test`: 新メンバー参加時に `🌙{サーバー名}へようこそ！ 🌙` の案内メッセージ（メンション付き）を自動送信します。`/welcome_test` で表示確認も可能です。
   - `/leave_set` / `/notify_status` / `/notify_off`: 退出ログの設定・確認・オフ切り替えができます。
4. **ルール同意 & 仮メンバー登録パネル（性別選択＋プロフィール記入）**
   - `/rule_panel`: **『✅ ルールに同意する』** ボタン付きパネルを設置し、同意ロールの付与と次の登録チャンネルへの案内を行います。
   - `/register_panel`: **「🌱 仮メンバー登録」** パネル（緑の「仮メンバーとして登録」ボタン）を設置します。
   - ボタンを押すと **性別選択（男性 / 女性 / その他・非公開）** → **プロフィール入力モーダル** が開き、送信すると仮メンバーロール（および任意で性別ロール）の付与と自己紹介チャンネルへのプロフィール自動投稿を行います。
5. **運営への相談（専用相談部屋 / チケット機能）**
   - `/ticket_panel`: **「📩 運営への相談」** パネル（青い「運営に相談する」ボタン）を設置します。
   - ボタンを押すと相談者と運営ロールだけが閲覧できるプライベートテキストチャンネルを作成し、相談完了後は確認付きで閉じられます。

---

## セットアップ手順

### 1. Python のインストール（未インストールの場合）

1. [Python 公式サイト](https://www.python.org/downloads/) から **Python 3.11 以上** をダウンロードします。
2. インストーラー起動時、画面下部にある **「Add python.exe to PATH」に必ずチェック** を入れてインストールしてください。
3. PowerShell を開き直して以下を実行し、バージョンが表示されれば完了です。
   ```powershell
   python --version
   ```

### 2. Discord Developer Portal で Bot を作成・トークンを取得

1. [Discord Developer Portal](https://discord.com/developers/applications) にアクセスしてログインします。
2. 右上の **「New Application」** をクリックし、Bot の名前を入力して作成します。
3. 左メニューの **「Bot」** を開きます。
4. **「Reset Token」**（または「View Token」）をクリックしてトークンをコピーします。
   > **注意**: トークンはパスワードと同じなので、他人に公開しないでください。
5. 同じ「Bot」ページを下へスクロールし、**「Privileged Gateway Intents」** の中にある以下を **ON** にして **「Save Changes」** を押します。
   - ✅ **SERVER MEMBERS INTENT**（入退室通知に必須）

### 3. Bot をサーバーに招待する

1. 左メニューの **「OAuth2」→「URL Generator」** を開きます。
2. **SCOPES** で以下にチェックを入れます：
   - ✅ `bot`
   - ✅ `applications.commands`
3. **BOT PERMISSIONS** で以下にチェックを入れます：
   - ✅ `Manage Roles`（ロールの管理）
   - ✅ `Manage Channels`（チャンネルの管理）
   - ✅ `View Channels`（チャンネルを見る）
   - ✅ `Send Messages`（メッセージを送信）
   - ✅ `Embed Links`（埋め込みリンク）
4. ページ最下部に生成された **Generated URL** をコピーしてブラウザで開き、導入したいサーバーを選択して認証します。

### 4. ライブラリのインストールと `.env` の設定

このフォルダで PowerShell を開き、以下を順番に実行します。

```powershell
# 仮想環境を作成して有効化
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 必要なライブラリをインストール
pip install -r requirements.txt

# 設定ファイルを作成
Copy-Item .env.example .env
```

作成された `.env` ファイルを開き、`DISCORD_TOKEN=` の後に手順2でコピーしたトークンを貼り付けて保存します。

```env
DISCORD_TOKEN=ここにコピーしたトークンを貼り付け
GUILD_ID=
```

> **ヒント**: 特定のサーバーですぐにスラッシュコマンドを反映したい場合は、Discord の開発者モードをオンにしてサーバーを右クリック →「サーバーIDをコピー」し、`GUILD_ID=` に貼り付けてください。

### 5. Bot を起動する

```powershell
python bot.py
```

`ログイン完了: ...` と表示されれば起動成功です！

### Cursor / VSCode から開いて起動する方法

このフォルダには VSCode / Cursor 用の設定ファイル（`.vscode/` および `discord-bot.code-workspace`）が含まれています。

1. Cursor（または VSCode）で **`discord-bot.code-workspace`** を開く（またはこのフォルダを直接開く）。
2. 初回のみ右下に「推奨拡張機能（Python / Python Debugger）」の案内が出たらインストールします。
3. 以下のいずれかで起動できます：
   - **デバッグ起動**: `F5` キー（または左メニュー「実行とデバッグ」→ **`Discord Bot を起動 (bot.py)`**）
   - **タスク起動**: `Ctrl + Shift + B`（または `Ctrl + Shift + P` → `Tasks: Run Task` → **`Discord Bot を起動`**）
   - 停止するときはターミナル上で `Ctrl + C`（デバッグ起動時は上部の赤い四角ボタン）を押します。

---

## コマンド一覧

| コマンド | 権限 | 説明 |
| :--- | :--- | :--- |
| `/room_panel [panel_type] [title] [description] [category] [allowed_role1..3]` | チャンネル管理 | ボタン選択式のVC作成パネル（通常VC / 仮メンバー用VC）を設置します |
| `/room_create <room_type> <name> [category] [user_limit]` | 全員 | 一時テキスト / ボイス部屋を作成します |
| `/room_delete [channel]` | 作成者 / 管理者 | 一時部屋を削除します |
| `/role_panel <title> <description> <role1> [role2..5]` | ロール管理 | ロール付与・解除ボタン付きパネルを設置します |
| `/purpose_panel <love_role> <nonplay_role> [title] [description]` | ロール管理 | 「💎 参加目的を選択してください（💕 恋愛 / ☕ ノンプレ）」パネルを設置します |
| `/notify_role_panel <role1> [role2] [title] [description]` | ロール管理 | 「💬 雑談通知ロール」パネル（緑・グレーのトグルボタン）を設置します |
| `/multi_role_panel <role1> [role2..10] [title] [description]` | ロール管理 | 「その他ロール」パネル（複数選択プルダウン付き）を設置します |
| `/register_panel <temp_role> <profile_channel> [male_role] [female_role] [other_role] [title] [description]` | ロール管理 | 「🌱 仮メンバー登録」パネルを設置します |
| `/rule_panel <agreed_role> [next_channel] [title] [description]` | ロール管理 | 『✅ ルールに同意する』ボタン付きパネルを設置します |
| `/ticket_panel <staff_role> [category] [title] [description]` | チャンネル管理 | 「📩 運営への相談」パネル（専用相談部屋作成）を設置します |
| `/welcome_set <channel> [message]` | サーバー管理 | 入室通知チャンネルとメッセージを設定します |
| `/welcome_test` | サーバー管理 | 設定中のウェルカムメッセージをテスト送信します |
| `/leave_set <channel> [message]` | サーバー管理 | 退出通知チャンネルとメッセージを設定します |
| `/notify_status` | サーバー管理 | 入退室通知の現在の設定を表示します |
| `/notify_off <target>` | サーバー管理 | 入室 / 退出通知をオフにします |

### 入退室メッセージで使える変数

- `{mention}`: メンバーへのメンション（例: `@ユーザー`）
- `{user}`: メンバーの表示名
- `{server}`: サーバー名
- `{count}`: 現在のサーバーメンバー数

---

## よくあるトラブル

- **ロール付与ボタンを押してもエラーになる**
  - Discord の「サーバー設定」→「ロール」で、**Bot のロールを付与したいロールより上にドラッグして移動**してください。
- **入退室通知が反応しない**
  - Discord Developer Portal の「Bot」画面で **SERVER MEMBERS INTENT** がオンになっているか確認してください。
- **スラッシュコマンドが表示されない**
  - グローバル同期は反映に数分〜最大1時間ほどかかることがあります。すぐに反映したい場合は `.env` に `GUILD_ID` を設定して再起動してください。
