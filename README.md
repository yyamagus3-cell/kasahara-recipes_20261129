# 笠原流レシピ帳（賛否両論・YouTube全動画自動連携版）

YouTubeチャンネル「【賛否両論】笠原将弘の料理のほそ道」（`https://www.youtube.com/@sanpiryoron`）の全動画から概要欄レシピを自動収集し、スマホで見やすく検索・調理できるWebアプリです。

## セットアップ手順（無料）

### 1. YouTube Data API v3 のAPIキーを取得
1. [Google Cloud Console](https://console.cloud.google.com/) で新しいプロジェクトを作成します。
2. 「APIとサービス」＞「ライブラリ」から **YouTube Data API v3** を有効にします。
3. 「認証情報」＞「認証情報を作成」＞「APIキー」をクリックし、発行されたAPIキーを控えます。

### 2. GitHubリポジトリを作成してファイルを配置
1. GitHubで新しいリポジトリ（例：`kasahara-recipes`）を作成します（Public推奨）。
2. このZIP内の全ファイル（`index.html`, `scripts/fetch_recipes.py`, `.github/workflows/update_recipes.yml`）をリポジトリにアップロードします。

### 3. APIキーをGitHub Secretsに登録
1. リポジトリの `Settings` ＞ `Secrets and variables` ＞ `Actions` を開きます。
2. `New repository secret` をクリックし、以下を登録します。
   - Name: `YOUTUBE_API_KEY`
   - Secret: 手順1で取得したAPIキー

### 4. 初回のレシピ全件取得を実行
1. リポジトリの `Actions` タブ ＞ `Update Kasahara Recipes` を開きます。
2. `Run workflow` をクリックして実行すると、チャンネル内の全レシピが `recipes.json` に自動保存されます。
   （※以降は毎週水曜・土曜の20時に自動更新されます）

### 5. GitHub Pagesで本番公開
1. リポジトリの `Settings` ＞ `Pages` を開きます。
2. `Source` を `Deploy from a branch`、Branchを `main`（`/ (root)`）に設定して保存します。
3. 数分後に表示される `https://ユーザー名.github.io/リポジトリ名/` をスマホで開き、「ホーム画面に追加」すれば実用完了です。
