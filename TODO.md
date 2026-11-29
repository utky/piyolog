# TODO

ロードマップと設計ドキュメント (`docs/overview.md`) に基づくタスク一覧。

---

## フェーズ1: raw 層 ✅ 完了

- [x] Drive API 読み取り + BQ raw テーブル (Cloud Run job, Python)
- [x] 同一 `(child_name, source_year_month)` に複数ファイルがある月は取り込まず ERROR + job 失敗、Drive から消えた月は WARNING (`src/piyolog/selection.py`。2026-11 に誤配置ファイル由来の raw 重複を検知したことによる対策)

---

## デプロイ: raw 層 (Terraform IaC)

参考実装: [utky/preschool-agent tf/](https://github.com/utky/preschool-agent/tree/18faa675a85f3271fa7307d52d98ba8392fd4c75/tf)
(モジュール構成: `tf/modules/<concern>/` + `tf/environments/<env>/`、GCS バックエンドで state 管理)

### 設計 (確定)

- GCP プロジェクト: [utky/lofilab](https://github.com/utky/lofilab) が管理する既存プロジェクト `lofilab` を再利用する。`preschool-agent` も同プロジェクトを使っている。lofilab の `modules/service_api` には bigquery/run/cloudscheduler/iam を含む API 一覧が定義されているが、実際に `terraform apply` 済みかは lofilab 側のリポジトリ外からは確認できないため、`terraform apply` 時に API 未有効化エラーが出た場合は lofilab 側で `service_api` を適用し直す (このリポジトリの tf では API 有効化を行わない)
- コンテナイメージ: lofilab 共有 Artifact Registry `utky-applications` を再利用 (`asia-northeast1-docker.pkg.dev/lofilab/utky-applications/piyolog-importer`)。専用リポジトリは作らない
- ビルド/push: GitHub Actions CI (`.github/workflows/deploy.yml`) で WIF 経由で自動 build/push する。Cloud Run Jobs は `:latest` push だけでは新イメージを再取得しないため、CI内で `gcloud run jobs update --image` による明示的な再デプロイも行う (Terraform apply は経由しない。Job自体の作成は最初の `terraform apply` が前提)
  - lofilab 側の対応は完了済み: [utky/lofilab@b3961f1](https://github.com/utky/lofilab/commit/b3961f17ba0847dc2024d04e0be7c567b30d3364) (main ブランチ) で `github_repos` 変数の default に `"utky/piyolog"` が追加され、`tfvars` 運用自体も廃止された (secret を含まない値はコード管理に統一)。残作業はこのコードを lofilab 側で `terraform apply` して WIF provider/SA を実体化し、その出力値を piyolog 側の GitHub Actions repository variables に設定するだけ (下記「残りの作業」参照)
- Terraform ディレクトリ構成: `tf/modules/{bigquery,cloud_run_job,scheduler}/` + `tf/environments/production/` (実装済み)
- tfstate バックエンド: GCS バケット `lofilab-piyolog-tfstate` (preschool-agent の命名規則 `lofilab-<app>-tfstate` を踏襲)。バケット自体は Terraform 管理外、手動 bootstrap が前提 (参考実装と同様)
- raw 層ジョブ用 SA の権限: `roles/bigquery.dataEditor` + `roles/bigquery.jobUser` (preschool-agent の dbt SA 構成を踏襲)。Drive アクセスは IAM では付与できないため、SA のメールアドレスを Drive フォルダ側で手動共有する運用とする
- 環境変数: `BQ_PROJECT_ID` / `BQ_DATASET_ID` / `BQ_TABLE_ID` / `DRIVE_CHILD_FOLDERS` / `LOG_LEVEL` を `google_cloud_run_v2_job` に渡す。`DRIVE_CHILD_FOLDERS` は JSON 文字列の `sensitive` 変数として tfvars で管理 (リポジトリにはコミットしない。`terraform.tfvars.example` を参照用に用意)
- BigQuery データセット/テーブル: Terraform (`tf/modules/bigquery/`) で事前 provision する。job 側 (`bq.py`) はテーブル存在確認のみで作成は行わない
- 定期実行: 日次1回 (`0 6 * * * Asia/Tokyo`) の Cloud Scheduler → Cloud Run Jobs API (`:run` エンドポイント) 直接呼び出し。単一ジョブで引数オーバーライドが不要なため Cloud Workflows は使わず、Scheduler 専用 SA に `roles/run.invoker` を付与するだけで足りる
  - → dbt ジョブ追加に伴い Scheduler → Workflows (importer → dbt) に変更 ([ADR-0010](docs/adr/0010-dbt-cloud-run-job-workflows.md))。単一ジョブという前提が崩れたため

### 実装 (完了)

- [x] `tf/environments/production/{main,variables,outputs}.tf` + `terraform.tfvars.example`
- [x] `tf/modules/bigquery/` (データセット + `export_files` テーブル定義。`bq.py` の `SCHEMA` と一致確認済み)
- [x] `tf/modules/cloud_run_job/` (サービスアカウント, IAM, `google_cloud_run_v2_job`)
- [x] `tf/modules/scheduler/` (日次 Cloud Scheduler → Cloud Run Jobs API 直接呼び出し用 SA と IAM)
- [x] `.github/workflows/deploy.yml` (WIF 経由でイメージを build/push する CI)

### 残りの作業 (適用・運用)

- [x] (ユーザー作業) GCS バケット `lofilab-piyolog-tfstate` を手動作成する
- [x] (ユーザー作業) lofilab を `terraform apply` し、`github_repos` の default 値 (`"utky/piyolog"` 追加済み, [b3961f1](https://github.com/utky/lofilab/commit/b3961f17ba0847dc2024d04e0be7c567b30d3364)) を反映させて WIF provider/SA を実体化する
- [x] (ユーザー作業) lofilab apply 後の出力 (`workload_identity_provider` / `service_account_email`) を、この piyolog リポジトリの GitHub Actions repository variables (`WORKLOAD_IDENTITY_PROVIDER` / `GCP_SERVICE_ACCOUNT_EMAIL`) に設定する
- [x] (ユーザー作業) `tf/environments/production/terraform.tfvars` を `terraform.tfvars.example` を参考に作成する (`drive_child_folders` を含む。コミットしない)
- [x] `terraform init` → `terraform plan` → `terraform apply` を実行し、BQ データセット/テーブル・Cloud Run job・Scheduler を作成する
- [x] CI を1回実行してイメージを push する (または手動 `docker build && push`) (`Build and Push Image` run #28609790903, `asia-northeast1-docker.pkg.dev/lofilab/utky-applications/piyolog-importer` に push 済み)
- [x] (ユーザー作業) 取り込みジョブ用 SA (`importer_service_account_email` output) を Drive の子供別フォルダに共有設定する (親フォルダ経由で共有)
- [x] Cloud Scheduler を手動トリガーし、Cloud Run job が実際に raw 層への取り込みを完走することを確認する (2026-07-02, execution `piyolog-importer-kcggq`, child_a 55件/child_b 12件を `piyolog_raw.export_files` に取り込み完了。なお lofilab 側で Drive API が無効化されていたため一度失敗し、有効化後に再実行して成功)
- [ ] 上記構成をもとに Google Cloud の費用を見積もる (Cloud Run job 実行時間課金, BigQuery ストレージ/クエリ, Artifact Registry ストレージ, Cloud Scheduler 等)
  - 保留: 実際の billing console にデータが蓄積されてから見積もる
  - lofilab は他アプリと共用のため、BigQuery のジョブに `app=piyolog` / `component=importer|dbt` ラベルを付け、請求レポートで分類できるようにした (dbt: `query-comment` の `job-label`、importer: `bq.build_client()` の既定ジョブ設定)。ストレージはデータセットの Terraform `default_labels` で分類済み
  - [ ] ラベル付与のデプロイ後、請求レポート (または billing export) で `app=piyolog` によりクエリ料金を分けられること、Python UDF の実行料金 (`MANAGED_ROUTINE_EXECUTION`) にもラベルが付くことを確認する
  - dbt seed のロードジョブにはラベルが付かない (dbt-bigquery がジョブラベルを渡さない)。ロードジョブは無料なので請求の分類には影響しない

---

## 事前準備 (ユーザー作業) ✅ 完了

- [x] Drive 上のぴよログファイルを子供別サブフォルダへ移動

---

## フェーズ2: 種別棚卸し ✅ 完了(2026-07-03)

- [x] BQ の `raw_content` から全期間・全子供の種別を抽出するクエリ/スクリプトを書く (`sql/analysis/extract_event_types.sql`)
- [x] 抽出した種別の和集合を確定し、既知種別リスト (`docs/known_event_types.md`) として文書化する
- [x] `overview.md` §5.3 の暫定種別グループを確定版で更新する
- [x] (副産物) イベント開始行の区切り文字がドキュメント記載のタブ (`\t`) ではなく半角スペースだったことが判明したため、関連ドキュメント (`overview.md`, `piyolog_raw_layer_spec.md`, dbt SKILL.md) を実データに合わせて修正

---

## フェーズ3: staging ✅ 実装完了(BigQuery Python UDF方式)

目標モデル: `stg_piyolog__daily_headers` / `stg_piyolog__events` / `stg_piyolog__daily_notes`。
パースは Cloud Run job ではなく BigQuery Python UDF (`parse_piyolog_export`) で行い、
dbt/BigQuery に完結させる方式に変更した ([ADR-0009](docs/adr/0009-bq-python-udf-parsing.md)、
仕様は `docs/piyolog_staging_layer_spec.md`)。

- [x] dbt プロジェクトを初期化する (`dbt/` 配下)
- [x] `piyolog_staging` / `piyolog_intermediate` / `piyolog_marts` データセットの Terraform コードを実装する (`tf/modules/bigquery/`)
- [x] (ユーザー作業) 上記 `terraform apply` を実行し、`piyolog_staging` / `piyolog_intermediate` / `piyolog_marts` データセットを実際に作成する (2026-07-11, `bq ls --project_id=lofilab` で3データセットの存在を確認済み。中身は空、dbt build 未実施)
- [x] ADR-0009 を作成する (BigQuery Python UDF によるパースの dbt/BigQuery 完結化。PR #10 の設計検討(選択肢比較・GA確認・reducer+fold)を統合)
- [x] `dbt/functions/parse_piyolog_export.py` / `.yml` を実装する (状態機械パース、STRUCT戻り値)
  - reducer + fold パターンで構成: `classify_line(line) -> LineToken` → `step(state, token) -> ParseState` → `functools.reduce` によるファイル単位の畳み込み (`EndOfFile` 番兵トークンで最終セクションを確定)
  - `runtime_version: "3.11"` (BigQuery Python UDF が対応するのは `python-3.11` のみ。UDF 本体は 3.11 互換の構文で書く)
- [x] `tests/test_parse.py` を実装する (モックなしユニットテスト。`classify_line` / `step` はテーブル駆動、`parse_export_content` は少数の結合テスト)。CI では BigQuery のランタイムに合わせ Python 3.11 でも実行する
- [x] `stg_piyolog__daily_headers` / `stg_piyolog__events` / `stg_piyolog__daily_notes` モデルを実装する (UDF呼び出し + UNNEST)
- [x] `daily_header_id` (サロゲートキー) のユニーク制約テスト、`events` の `(daily_header_id, event_seq)` 複合一意性テストを追加する
- [x] 未知種別が出た場合に警告で検知する仕組みを実装する (方針P。`event_type_raw` への `accepted_values` テスト、severity: warn)
- [x] `docs/overview.md` / `docs/piyolog_staging_layer_spec.md` / `.claude/skills/dbt/SKILL.md` を更新する
- [x] `uv run dbt build` を実行し、UDF のデプロイと3モデルのビルド・テストが通ることを確認する (2026-11, ローカルから ADC で実行)
  - 素の Python UDF に Cloud Resource Connection は不要だった
  - 一意性テストの失敗で raw に誤配置ファイル由来の重複行(child_b に child_a の同月ファイル2件)を検知。Drive 側のファイル削除 + raw から該当2行を DELETE して解消
  - accepted_values の警告で未知種別 `胸囲` / `メモ` を検知し、既知種別に追加 (計35種別)

---

## dbt 実行環境 (ADR-0010)

- [x] dbt 用 dependency group (`[dependency-groups] dbt`) と `Dockerfile.dbt` を追加する
- [x] `tf/modules/dbt_job/` (dbt 用 SA・データセット単位の IAM・`piyolog-dbt` Cloud Run job) を実装する
- [x] `tf/modules/orchestration/` (Workflow `piyolog-daily` + Scheduler) を実装し、旧 `tf/modules/scheduler/` を置き換える
- [x] `deploy.yml` で `piyolog-dbt` イメージも build/push/再デプロイする
- [x] (マージ後) CI で `piyolog-dbt` イメージが push されたことを確認する (`Build and Push Image` run 46063365430、importer/dbt の2イメージとも成功)
- [x] (ローカル) `tofu plan` で差分を確認し `tofu apply` する (2026-11-27、15 added / 2 destroyed。Scheduler ジョブは `piyolog-daily` として再作成、Scheduler SA は `moved` で引き継ぎ)
- [x] Workflow `piyolog-daily` を手動実行し、importer → dbt が完走することを確認する (2026-11-27、Scheduler を手動トリガーして SUCCEEDED。importer `piyolog-importer-kwm58` → dbt `piyolog-dbt-jjbvw` の順に実行、dbt は PASS=17 / WARN=0 / ERROR=0)
  - Workflow SA は `run.invoker` (job 単位) + `run.viewer` で完了待ちまで動作し、`run.admin` は不要だった
  - dbt SA は dataset 単位の `dataEditor` で Python UDF の `CREATE OR REPLACE` を含めて build できた
  - apply 直後の初回トリガーは Scheduler SA の `workflows.invoker` が IAM 未反映で 403。約10分後の再トリガーで成功(apply 直後の動作確認は IAM 反映待ちが必要)

---

## フェーズ4: intermediate - 種別ごとテーブル ✅ 実装完了(本番 build 待ち)

設計は [ADR-0011](docs/adr/0011-intermediate-event-type-models.md)、仕様は `docs/piyolog_intermediate_layer_spec.md`。

- [x] 確定した種別リスト (`docs/known_event_types.md`) をもとに種別ごとテーブルのスキーマを設計する
  - 既知種別を seed `known_event_types` (event_type → is_structured) に一元化し、staging の未知種別検知も seed 参照の relationships テストに置き換え
  - 構造化できる15種別 (数値/量型・状態型・授乳型・トレーニング型) は個別モデル、構造化しない20種別 (自由記述型・ルーティン型・発達記録型) は `int_piyolog__events_free_text` に集約
  - `白湯` は実データ上ほぼ空欄のため数値/量型ではなく自由記述型 (free_text) に分類
- [x] `stg_piyolog__events` から種別ごとに分割する dbt モデルを実装する (土台 `int_piyolog__events` (table) + 16モデル)
- [x] 実データに対して各モデルの SELECT を検証する (2026-11-28、BigQuery スクリプトの一時テーブルで実施。66,756件で件数一致、数値列のパース漏れは既知例外 `母乳` 5件 / `( ! )` 4件のみ)
- [x] マージ後、日次 Workflow (または手動実行) の `dbt build` で seed・intermediate モデルが作成され、テストが通る (warn は上記既知例外のみ) ことを確認する (2026-11-29、`piyolog-dbt` を手動実行 (execution `piyolog-dbt-lthzr`)。PASS=91 / WARN=2 / ERROR=0、WARN は既知例外の2テストのみ。課金 750 MiB/回で無料枠内)
- [ ] (ユーザー確認) 母乳の記号 `▶` / `◀` とマイオブレースの記号 `🔴` / `△` / `▲` / `❌` の意味をアプリ仕様で確認し、必要なら意味づけした列を追加する

## フェーズ5: intermediate - 区間データ・enrich (設計 TODO)

- [ ] `sleep_intervals` モデルを設計・実装する
  - `寝る` → `起きる` のペアリングで睡眠区間を構築 (方針Y: `起きる` の継続時間を duration として採用)
- [ ] enrich モデルを設計する
  - 年齢の構造化 (child_age_raw → 歳/か月/日の数値)
  - 曜日・時間帯の付与

---

## フェーズ6: marts (用途確定後)

- [ ] 用途を確定する (候補: 月次レポート生成 / 健康記録ダッシュボード / Obsidian 日次ノート連携)
- [ ] 用途特化マートを実装する

---

## フェーズ7: dbt 整備 (並行)

- [ ] dbt プロジェクト構成・命名規則を決める (`docs/dbt_convention.md` 等)
- [ ] 各モデルに dbt テストを追加する (not_null, unique, accepted_values)
- [ ] CI でテストを自動実行する仕組みを整備する

---

## 将来検討 (バックログ)

- [ ] `daily_notes` の全文検索: データ量増加時に BQ SEARCH INDEX の採用を再検討する
- [ ] 病院記録やイベント詳細を含めた横断検索の要否を評価する
