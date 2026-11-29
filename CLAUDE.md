# CLAUDE.md

ぴよログ育児記録 → BigQuery データ基盤プロジェクト。個人家庭内用途。

---

## 一般的原則

- 日本語で作業すること。
- サンプルやドキュメントに実在しそうな子供の名前を記入しないこと。

---

## 開発環境

パッケージ管理は `uv`。

```bash
uv sync                      # 依存インストール (dev グループ込み)
uv run ruff check .          # lint (Python)
uv run ruff format .         # フォーマット (Python)
uv run sqlfluff lint dbt/models dbt/tests sql/analysis  # lint (SQL)
uv run sqlfluff fix dbt/models dbt/tests sql/analysis   # 自動修正 (SQL)
uv run pytest --tb=short     # テスト
uv run pytest tests/test_drive.py::test_xxx -v  # 単一テスト
uv run python -m piyolog.main  # ジョブ実行(要環境変数)
uv run --no-project --python 3.11 --with pytest pytest tests/test_parse.py  # UDF テスト (BigQuery ランタイム)
```

dev 依存 (pytest / ruff / dbt / sqlfluff) は `[dependency-groups] dev` にあり、`uv sync` / `uv run`
で既定で入る。`dbt` は PATH に無いので `uv run dbt ...` で呼ぶ。

SQL lint は sqlfluff の jinja テンプレータ(`apply_dbt_builtins`)を使い、BigQuery 認証情報
なしで実行できる(`.sqlfluff` 参照)。CI (`ci.yml`) は `ruff check` / `ruff format --check` /
`sqlfluff lint` / `pytest` / UDF テスト (Python 3.11) の5点を毎回実行する。dbt モデル・UDF・SQL分析スクリプトを追加/変更
した際は、コミット前にローカルで `uv run sqlfluff lint dbt/models dbt/tests sql/analysis` を
通しておくこと。

Docker イメージビルド:

```bash
docker build -t piyolog .                       # 取り込みジョブ
docker build -f Dockerfile.dbt -t piyolog-dbt .  # dbt ジョブ ([dependency-groups] dbt のみ)
```

BigQuery のジョブには請求の分類用に `app=piyolog` ラベルを付ける (lofilab プロジェクトは他アプリと
共用)。importer は `bq.build_client()`、dbt は `dbt_project.yml` の `query-comment` で自動的に付く。
手動で `bq query` を実行するときは `--label=app:piyolog --label=component:analysis` を付けること。

インフラは OpenTofu (`tf/`) で管理し、apply はローカルから手動で行う (CI では apply しない)。
イメージの build/push と Cloud Run job の再デプロイは `deploy.yml` が main への push で行う。

---

## 必須環境変数 (ジョブ実行時)

| 変数 | 内容 |
|---|---|
| `BQ_PROJECT_ID` | Google Cloud プロジェクト ID |
| `BQ_DATASET_ID` | BigQuery データセット ID (default: `piyolog_raw`) |
| `BQ_TABLE_ID` | BigQuery テーブル ID (default: `export_files`) |
| `DRIVE_CHILD_FOLDERS` | `{"child_name": "folder_id"}` の JSON |
| `LOG_LEVEL` | ログレベル (default: `INFO`) |
| `GOOGLE_APPLICATION_CREDENTIALS` | サービスアカウント JSON パス (GCP上では不要) |

---

## アーキテクチャ

```
[スマホ] ぴよログ月次エクスポート → Google Drive (子供別フォルダ)
   ↓ Drive API
[Cloud Scheduler] → [Workflows piyolog-daily] → ① importer → ② dbt (ADR-0010)
[Cloud Run job: piyolog-importer] Python バッチ (src/piyolog/, Dockerfile)
   ↓
[BigQuery: raw]   export_files テーブル (1ファイル1レコード)
   ↓ [Cloud Run job: piyolog-dbt] dbt build (dbt/, Dockerfile.dbt)
[BigQuery: staging / intermediate / marts]
```

詳細は `docs/overview.md` を参照。設計判断の根拠は `docs/adr/` に個別 ADR として記録している。

---

## コーディング規約

- **言語**: Python 3.12+
- **Lint/Format**: ruff (line-length=100, rules: E/F/I)
- **型ヒント**: 関数シグネチャには必ず付ける
- **ログ**: `logging` モジュール + JSON フォーマッタ。`extra={}` で構造化フィールドを渡す。`print()` は使わない
- **テスト**: pytest。外部 API (Drive/BQ) は `pytest-mock` でモックする
---

## Python設計ガイド

- 関数型プログラミングの原則に従う
    - I/O や副作用と伴う手続きとビジネスロジックの純粋関数をレイヤとして分離する
    - ビジネスロジックはイミュータブルなデータモデルと関数 (または静的メソッド) で構成する
    - ビジネスロジックは純粋関数であるためモックを使わずにユニットテストを記述する

---

## Git ワークフロー

- 作業はフィーチャーブランチ → Pull Request → レビュー → main へマージ
- レビューコメントには追加コミットで対応する (force-push での書き直しはしない)

---

## 設計原則

1. **raw 層に全文保持**: Drive ファイルのテキストをそのまま BQ に入れる。パースロジック改善時は Drive に再アクセスせず raw から再パースできる (ADR-0003)。
2. **洗い替え単位は `(child_name, source_year_month)`**: 月次ファイルの再エクスポート・訂正に対応。job 再実行は常に安全 (冪等)。
3. **子供の区別は Drive フォルダで行う**: ファイル名に子供名は含まれないため、フォルダ階層で分離 (ADR-0007)。
4. **パースは Python**: BQ SQL 完結は困難なため、状態機械パースは Python で実施 (ADR-0005)。
5. **未知種別は警告で検知**: 既知種別を固定定義し、アプリ更新で記録項目が増えた場合に気づける品質ゲートを設ける (方針P)。
6. **日次集計フッターは BQ に保存しない**: `母乳合計` 〜 `うんち合計` の集計ブロックは読み飛ばし、都度 SQL で集計する (ADR-0006)。
7. **データ量は小さい**: 数年分でも数 MB 規模。過度な最適化より可読性と反復しやすさを優先する。
8. **個人名を使わない**: コード・テスト・ドキュメント・設定例には子供の実名を書かない。`child_a` / `child_b` 等の汎用識別子で代替する。Drive フォルダ ID やサンプルデータも実在の値を避ける。

---

## ドキュメント

| ファイル | 内容 |
|---|---|
| `docs/overview.md` | 全体設計・レイヤー構成・ロードマップ |
| `docs/piyolog_raw_layer_spec.md` | raw 層の実装仕様 |
| `docs/piyolog_intermediate_layer_spec.md` | intermediate 層 (種別ごとモデル) の仕様 |
| `docs/adr/` | 設計判断の ADR |
| `TODO.md` | 実装タスク一覧 |
