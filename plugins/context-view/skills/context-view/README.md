# Context View — Claude Code が今見ているものを可視化する

Claude Code は、あなたが話しかける前に、パソコンの中にある何本かの指示書を自動で読み込んでいます。
**その「読み込んだ中身」を人間が目で確かめるための** Claude Code スキルです。

生成されるのは外部通信のない単一HTMLファイル1つ。ブラウザで開くだけで見られます。

![対象](https://img.shields.io/badge/Claude%20Code-skill-blue) 依存ライブラリなし / Python 3.8+

## 何が見えるか

読み込まれる順に、**実際の本文つき**で並びます。

1. 設定ファイル（`settings.json` 群、上書き順）
2. AI 本体の指示文 ＋ ツール定義 — *取得不可・網掛け表示*
3. メモリ（`MEMORY.md`）
4. 作業環境の情報 — *取得不可・網掛け表示*
5. MCP サーバーの説明文とツール名
6. スキル・サブエージェントの説明文
7. `CLAUDE.md` 群
8. ルール（`.claude/rules/`）
9. 開始時などのフックの定義（実行結果は表示しません）

各項目はクリックで全文が開きます。名前・説明・本文を横断する絞り込み検索つき。
IT に詳しくない人向けに、冒頭に用語集（コンテキスト／トークン／フック／MCP 等）を用意しています。

## インストール

プラグインとして使う場合は、[リポジトリの導入手順](https://github.com/jackasser/claude-context-view#インストール)に従ってください。
以下はスキルだけをコピーする場合の手順です。リポジトリをダウンロードし、その直下で実行します。

### 個人用（すべてのプロジェクトで使う）

```bash
mkdir -p ~/.claude/skills
cp -r plugins/context-view/skills/context-view ~/.claude/skills/
```

Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force -Path "$HOME\.claude\skills" | Out-Null
Copy-Item -Recurse .\plugins\context-view\skills\context-view "$HOME\.claude\skills\"
```

### プロジェクト用（チームで共有する）

`plugins/context-view/skills/context-view/` をフォルダごと共有先の `.claude/skills/` にコピーします。
共有先で `.claude/skills/context-view/SKILL.md` があることを確認し、フォルダごとコミットします。

### 確認

Claude Code を再起動し、`/context-view` が候補に出れば導入できています。
「Claudeが何を読み込んでるか見たい」と話しかけても起動します。

## 使い方

Claude Code に頼む場合はそのまま日本語で伝えれば動きます。
個人用にコピーしたスキルを Bash から直接実行する例です。

```bash
python ~/.claude/skills/context-view/scripts/context_view.py
# 対象を指定する
python ~/.claude/skills/context-view/scripts/context_view.py /path/to/project
# 出力先を指定する
python ~/.claude/skills/context-view/scripts/context_view.py --out ./context-view.html
```

標準出力の1行目が生成されたHTMLのパスです。ブラウザで開いてください。

## 制約

- **トークン数はすべて概算**です。英数字は約4文字で1トークン、日本語などは1文字あたり約0.9トークンとして見積もっています。正確な値は Claude Code で `/context` と入力してください
- **システムプロンプトとツール定義スキーマは表示できません**。これらは毎回その場で組み立てられ、パソコンには保存されないためです（網掛けで「見られない」と明示しています）
- **MCP の説明文とツール名**は直近のセッション記録から復元します。記録がなくても、設定に登録したサーバー名は表示されます。名前だけでは接続の成否は分かりません。
- **Windows / macOS / Linux** で動きますが、動作確認は Windows 11 で行っています

## 共有するときの注意

メモリと MCP のセッション記録は別々に探します。プロジェクトのパスを指定しても、対応する保存フォルダがない場合は、同名や似た名前の別のプロジェクトの記録が混じることがあります。
メモリの参照元は各項目のファイルパスで、MCP の説明文とツール名の参照元はページ末尾のセッション記録のパスで確認できます。

生成されるHTMLには **`CLAUDE.md`・メモリ・設定ファイルの中身がそのまま入ります**。
設定とフックの定義では、キー名に `key` / `token` / `secret` / `password` / `passwd` / `credential` / `auth` を含む項目の文字列を
`********` に置き換えます。本文や配列内の文字列などはそのまま残ることがあります。
**人に渡す前に必ず中身を確認してください。**

## ライセンス

MIT。配色に [GitHub Primer Primitives](https://github.com/primer/primitives)（MIT）のトークンを使用しています。
