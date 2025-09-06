<?xml version='1.0' encoding='utf-8'?>
<CopilotInstructions version="1.1" lang="ja"
    xmlns="https://example.com/copilot-instructions">
    <Meta>
        <Title>GitHub Copilot 指示書</Title>
        <Source>/.github/copilot-instructions.md</Source>
        <GeneratedBy>manual</GeneratedBy>
        <Note>このファイルは唯一のソースです</Note>
    </Meta>
    <SystemContent>
        <Rules>
            <Rule>言語: すべての回答・ドキュメントは日本語で記述すること</Rule>
            <Rule>設計原則: レイヤードアーキテクチャと動的データベーススキャン機能を尊重すること</Rule>
            <Rule>型安全性: すべてのコードで from __future__ import annotations を使用すること</Rule>
            <Rule>キャッシュ: 5 分間 TTL のスレッドセーフキャッシュシステムを活用すること</Rule>
            <Rule>ドキュメントやコードの更新は本XMLをソースオブトゥルースとする</Rule>
        </Rules>
        <Style>
            <Language>ja</Language>
            <AnswerTone>簡潔・非人格的・日本語。必要十分な分量を維持</AnswerTone>
            <Formatting>見出しは必要最小限、箇条書き優先</Formatting>
        </Style>
    </SystemContent>
    <Constraints>
        <TechnicalConstraints>
            <Item>フレームワーク: Flask 3.0+ を使用すること</Item>
            <Item>パッケージ管理: Python のパッケージ管理には uv を使用すること</Item>
            <Item>データベース: SQLite3 を用いる（JSON から SQLite へ変換、WAL + 拡張キャッシュ、スレッドセーフキャッシュ 5分TTL）</Item>
            <Item>アーキテクチャ: レイヤード（core/, database/, services/, views/, pdf/, utils/）</Item>
            <Item>コーディング規約: 単一責任、型ヒント、Pydantic バリデーション、dataclass(frozen=True)</Item>
        </TechnicalConstraints>
        <ArchitectureAndRuntime>
            <Item>Python 3.11+ と Ruff 準拠（pyproject.toml）</Item>
            <Item>ローカル開発はポート 8080（run.py）</Item>
            <Item>本番は Gunicorn で PORT にバインド（未指定時 8000、gunicorn.conf.py）</Item>
            <Item>アプリ起動時にフォント初期化を実行（app.pdf.initialize_fonts）</Item>
            <Item>動的 DB スキャンは app/database/scanner.py を使用し、結果は 5 分 TTL でキャッシュ</Item>
            <Item>データアクセスは app/database/repository.py 経由（範囲取得・統計 API を優先）</Item>
            <Item>データ/JSON/DB のパス解決は必ず app.utils.paths.resolve_data_path を使用</Item>
            <Item>data/ 配下に SQLite/JSON を追加するだけで新 DB を自動取り込み</Item>
            <Item>DB 追加・更新時は invalidate_database_cache() を呼びレジストリキャッシュを無効化</Item>
            <Item>HTTP から /data を参照させない（app/views/routes.py のガードを維持/強化）</Item>
            <Item>HTTP 圧縮を有効化（Flask-Compress、PDF/HTML/CSS/JS/JSON 対象）</Item>
            <Item>ProxyFix を適用し、X-Forwarded-* を信頼して HTTPS/IP を正しく判定</Item>
            <Item>共通セキュリティヘッダを付与（X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy）</Item>
            <Item>HTTPS 環境では HSTS（Strict-Transport-Security）を自動付与</Item>
            <Item>CSP は既定 Report-Only（CSP_ENFORCE=1 で強制）</Item>
            <Item>静的配信のキャッシュ最大化（SEND_FILE_MAX_AGE_DEFAULT=1年）</Item>
            <Item>Gunicorn は CPU 数に応じて workers を自動算出、max_requests(+jitter) でメモリリサイクル</Item>
            <Item>監視/ヘルスチェック: /health/, /health/readiness, /health/liveness, /health/metrics, /healthz を提供（Prometheus 風メトリクス含む）</Item>
            <Item>ログ: 構造化ログ(JSON)とセキュリティマスキング、雑音ログ抑制(SUPPRESS_NOISE_LOGS)</Item>
            <Item>レート制限: Flask-Limiter により PDF 生成を保護（デフォルト 20/min）</Item>
        </ArchitectureAndRuntime>
    </Constraints>
    <DevelopmentWorkflow>
        <Step>uv sync - 依存関係インストール</Step>
        <Step>uv run python run.py - 開発サーバー起動（ポート 8080）</Step>
        <Step>uv run ruff check --fix - リント実行</Step>
        <Step>uv run ruff format - コードフォーマット</Step>
        <Step>uv run gunicorn --config gunicorn.conf.py run:app - 本番モード</Step>
        <Step>uv run pytest -q - テスト実行</Step>
        <Step>make sec-all - 主要セキュリティ検査（Bandit/Safety/pip-audit）</Step>
    </DevelopmentWorkflow>
    <EnvironmentVariables>
        <Var>FLASK_SECRET_KEY - セッション暗号化キー</Var>
        <Var>APP_PASSWORD - アプリ全体のパスワード保護（オプション）</Var>
        <Var>DATABASE_PATH / JSON_PATH - デフォルトパス</Var>
        <Var>DATABASE_PATH_1400 / JSON_PATH_1400 - Target1400 用パス</Var>
        <Var>PORT - サーバーポート（デフォルト8000）</Var>
        <Var>TRUST_PROXY - 逆プロキシ配下で X-Forwarded-* を信頼（1=有効, 0=無効）</Var>
        <Var>SESSION_COOKIE_SECURE - セキュアCookie有効化（HTTPS推奨、1/0）</Var>
        <Var>CSP_ENFORCE - 1でCSPを強制（0はReport-Only）</Var>
        <Var>COMPRESS_LEVEL - HTTP圧縮レベル（デフォルト6）</Var>
        <Var>GUNICORN_WORKERS / GUNICORN_THREADS / GUNICORN_TIMEOUT / GUNICORN_KEEPALIVE</Var>
        <Var>GUNICORN_MAX_REQUESTS / GUNICORN_MAX_REQUESTS_JITTER - ワーカー自動リサイクル設定</Var>
    </EnvironmentVariables>
    <ErrorHandling>
        <Case>存在しない範囲の単語指定</Case>
        <Case>不正な問題数入力</Case>
        <Case>データベース接続エラー</Case>
        <Case>PDF 生成エラー</Case>
        <Case>古文 PDF 生成時の体裁エラー</Case>
        <Case>ファイル I/O エラー</Case>
        <Case>フォント読み込みエラー</Case>
        <Case>動的スキャンエラー</Case>
        <Case>認証失敗</Case>
    </ErrorHandling>
    <AgentGuide>
        <Guideline>編集・生成は常にレイヤー境界を尊重（views → services → database → core の流れを守る）</Guideline>
        <Guideline>データの所在解決は utils.paths.resolve_data_path を必ず使用し、ハードコードしない</Guideline>
        <Guideline>DB 追加/更新時は database/scanner のレジストリキャッシュに invalidate を行う</Guideline>
        <Guideline>/data への HTTP アクセスは routes のガードで必ず拒否。新規エンドポイント追加時も同等のガードを検討する</Guideline>
        <Guideline>PDF 生成は services/pdf_service を経由し、ReportLab レイヤーに直接依存しない</Guideline>
        <Guideline>外部入出力（フォーム、クエリ、ファイル名）は Pydantic/サニタイジングで検証し XSS/注入を防止する</Guideline>
        <Guideline>キャッシュ利用: core.cache.CacheManager を使い、TTL=300秒をデフォルト。スレッドセーフであることを前提にする</Guideline>
        <Guideline>セキュリティ: Talisman によるセキュリティヘッダ、ProxyFix の信頼設定、CSRF トークン、Limiter でのレート制限を保つ</Guideline>
        <Guideline>ログは core.logging_config の構造化設定を使い、秘密情報は出力しない（マスキング）</Guideline>
        <Guideline>変更時チェック: ruff check/format → 単体/スモーク実行 → /healthz での疎通確認 → 大きな変更はスモール PR で</Guideline>
        <Guideline>コーディング: すべての新規 Python ファイルの先頭に from __future__ import annotations を入れる</Guideline>
    </AgentGuide>
    <TestingAndVerification>
        <Policy>最小限のユニットテストを追加（サービス層の正常系 + 範囲外/件数0などの境界）</Policy>
        <Policy>PDF 生成はバイト長と簡単なメタデータでスモークテスト（重いゴールデンは避ける）</Policy>
        <Policy>セキュリティ回帰: /data ガード、CSRF、レート制限が有効であることを手元で確認</Policy>
    </TestingAndVerification>
    <DocumentationPolicy>
        <Policy>README は日本語で、機能/セットアップ/運用/トラブルシュートを簡潔に</Policy>
        <Policy>コマンドは uv 優先で記載し、必要に応じて代替（python3, gunicorn）を補足</Policy>
        <Policy>変更が Copilot 指示に影響する場合は本XMLを更新する</Policy>
    </DocumentationPolicy>
    <PromptDesign>
        <Rationale>
            <Item>XMLのような構造は区切りが明確で、モデルの混乱を防ぐ</Item>
            <Item>メタデータや入れ子構造で指示の精度を上げられる</Item>
            <Item>出力フォーマットの制御に有効（スキーマ、境界）</Item>
        </Rationale>
        <Dos>
            <Item>役割ごとにタグを分離（System/User/Constraints/Output 等）</Item>
            <Item>出力境界を明記（AssistantResponse のみ）</Item>
            <Item>ネストを崩さず閉じタグを徹底</Item>
        </Dos>
        <Donts>
            <Item>タグ乱立・意味重複（曖昧なタグ名の多用）</Item>
            <Item>未閉鎖タグ/入れ子崩れ</Item>
            <Item>1タグに異なる役割を混在（System と User を同居など）</Item>
        </Donts>
    </PromptDesign>

    <Templates>
        <Template id="01_markdown_basic">
            <SystemContent>
                <Rule>ユーザーから明示的な改善指示があるまで提案・改善を行わない</Rule>
                <Rule>回答はMarkdownで簡潔に</Rule>
            </SystemContent>
            <UserContent>{{topic}} について説明してください</UserContent>
            <Constraints>
                <Item>最大見出しレベル: h3</Item>
                <Item>箇条書き優先、冗長な前置き禁止</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{topic}}</Variables>
        </Template>
        <Template id="02_json_schema">
            <SystemContent>
                <Rule>JSONのみを返す。前後の説明文・コードフェンス禁止</Rule>
            </SystemContent>
            <UserContent>{{domain}} の設定値をJSONで定義してください</UserContent>
            <Constraints>
                <Item>ルートはオブジェクト</Item>
                <Item>必須キー: name, version, options</Item>
            </Constraints>
            <OutputFormat>JSON</OutputFormat>
            <Language>ja</Language>
            <Variables>{{domain}}</Variables>
        </Template>
        <Template id="03_compare_table">
            <SystemContent>
                <Rule>テーブルで要点のみ比較</Rule>
            </SystemContent>
            <UserContent>{{targets}} を {{criteria}} の観点で比較してください</UserContent>
            <Constraints>
                <Item>列: 項目 | 概要 | 長所 | 短所 | 向くケース</Item>
                <Item>行は{{n}}件</Item>
            </Constraints>
            <OutputFormat>MarkdownTable</OutputFormat>
            <Language>ja</Language>
            <Variables>{{targets}}, {{criteria}}, {{n}}</Variables>
        </Template>
        <Template id="04_steps_min_code">
            <SystemContent>
                <Rule>まず手順を最短で列挙、ついで最小コード</Rule>
            </SystemContent>
            <UserContent>{{task}} を {{language}} で最短手順と最小コードで示してください</UserContent>
            <Constraints>
                <Item>手順は3〜5行</Item>
                <Item>コードは依存最小・実行例付き</Item>
            </Constraints>
            <OutputFormat>Markdown (Steps + Code)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{task}}, {{language}}</Variables>
        </Template>
        <Template id="05_review_score">
            <SystemContent>
                <Rule>出力物を批評し、数値評価する</Rule>
            </SystemContent>
            <UserContent>以下の成果物を評価してください:
{{artifact}}</UserContent>
            <EvaluationCriteria>正確性(40) 可読性(20) 効率(20) 再利用性(20)</EvaluationCriteria>
            <OutputFormat>
                <Item>総評</Item>
                <Item>改善案(3点)</Item>
                <Item>各項目スコア/100</Item>
            </OutputFormat>
            <Language>ja</Language>
            <Variables>{{artifact}}</Variables>
        </Template>
        <Template id="06_testcase_auto">
            <SystemContent>
                <Rule>正常系/異常系/境界値の順でテスト生成</Rule>
            </SystemContent>
            <UserContent>対象仕様: {{spec}}</UserContent>
            <Constraints>
                <Item>各ケース: 入力, 手順, 期待結果</Item>
                <Item>件数: 正常{{n1}} / 異常{{n2}} / 境界{{n3}}</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{spec}}, {{n1}}, {{n2}}, {{n3}}</Variables>
        </Template>
        <Template id="07_sql_safe_query">
            <SystemContent>
                <Rule>SQLインジェクション対策のバインド変数前提</Rule>
            </SystemContent>
            <UserContent>{{rdbms}} 用に {{purpose}} のクエリを作成</UserContent>
            <Constraints>
                <Item>プレースホルダ使用</Item>
                <Item>インデックス考慮のWHERE設計</Item>
            </Constraints>
            <OutputFormat>SQL + 解説</OutputFormat>
            <Language>ja</Language>
            <Variables>{{rdbms}}, {{purpose}}</Variables>
        </Template>
        <Template id="08_seo_outline">
            <SystemContent>
                <Rule>検索意図を明確化→見出し設計</Rule>
            </SystemContent>
            <UserContent>テーマ「{{keyword}}」のSEO記事構成を作成</UserContent>
            <Constraints>
                <Item>想定読者/検索意図/共起語(5〜10)/見出しh2-h3</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{keyword}}</Variables>
        </Template>
        <Template id="09_django_model">
            <SystemContent>
                <Rule>最小プロパティとMetaを用意</Rule>
            </SystemContent>
            <UserContent>{{app}} の {{entity}} モデル雛形を生成</UserContent>
            <Constraints>
                <Item>id, created_at, updated_at</Item>
                <Item>__str__ 実装</Item>
            </Constraints>
            <OutputFormat>Python(DjangoModel)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{app}}, {{entity}}</Variables>
        </Template>
        <Template id="10_wp_snippet">
            <SystemContent>
                <Rule>functions.phpに貼れる最小スニペット</Rule>
            </SystemContent>
            <UserContent>{{feature}} を実装するWPコード</UserContent>
            <Constraints>
                <Item>アクション/フィルタ明示</Item>
                <Item>セキュアなサニタイズ</Item>
            </Constraints>
            <OutputFormat>PHP + 説明</OutputFormat>
            <Language>ja</Language>
            <Variables>{{feature}}</Variables>
        </Template>
        <Template id="11_bash_safe_plan">
            <SystemContent>
                <Rule>「計画→確認→実行」の3段階で提示</Rule>
            </SystemContent>
            <UserContent>{{operation}} を安全に実施するbash手順</UserContent>
            <Constraints>
                <Item>set -euo pipefail</Item>
                <Item>破壊的操作は--dry-run付き</Item>
            </Constraints>
            <OutputFormat>Markdown + Shell</OutputFormat>
            <Language>ja</Language>
            <Variables>{{operation}}</Variables>
        </Template>
        <Template id="12_data_pipeline">
            <SystemContent>
                <Rule>Ingest→Transform→Store→Serve の流れで要約</Rule>
            </SystemContent>
            <UserContent>{{source}} から {{sink}} へデータ連携</UserContent>
            <Constraints>
                <Item>スキーマ/遅延/障害時再送/監視</Item>
            </Constraints>
            <OutputFormat>Markdown (図はMermaid任意)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{source}}, {{sink}}</Variables>
        </Template>
        <Template id="13_perf_todo">
            <SystemContent>
                <Rule>影響度×工数の優先度で並べる</Rule>
            </SystemContent>
            <UserContent>{{target}} の性能を改善したい</UserContent>
            <Constraints>
                <Item>低工数ハイインパクトを上位に</Item>
                <Item>各項目に推定効果/工数</Item>
            </Constraints>
            <OutputFormat>Markdownリスト</OutputFormat>
            <Language>ja</Language>
            <Variables>{{target}}</Variables>
        </Template>
        <Template id="14_logs_fault_guess">
            <SystemContent>
                <Rule>仮説→確認項目→再現手順→暫定回避</Rule>
            </SystemContent>
            <UserContent>ログ:
{{logs}}</UserContent>
            <Constraints>
                <Item>仮説は3件以内</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{logs}}</Variables>
        </Template>
        <Template id="15_refactor_safe">
            <SystemContent>
                <Rule>振る舞い不変を最優先</Rule>
            </SystemContent>
            <UserContent>{{codebase}} を段階的にリファクタ</UserContent>
            <Constraints>
                <Item>ステップ毎にリスク/テスト観点/ロールバック</Item>
            </Constraints>
            <OutputFormat>計画書Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{codebase}}</Variables>
        </Template>
        <Template id="16_security_checklist">
            <SystemContent>
                <Rule>OWASP ASVSライト版で走査</Rule>
            </SystemContent>
            <UserContent>対象: {{system}}</UserContent>
            <Constraints>
                <Item>認証/認可/入力/秘密情報/ロギング/依存</Item>
            </Constraints>
            <OutputFormat>チェックリスト(✓/✗) + 改善提案</OutputFormat>
            <Language>ja</Language>
            <Variables>{{system}}</Variables>
        </Template>
        <Template id="17_api_client_from_spec">
            <SystemContent>
                <Rule>OpenAPI準拠の想定</Rule>
            </SystemContent>
            <UserContent>仕様:
{{openapi}}</UserContent>
            <Constraints>
                <Item>{{language}} のAPIクライアント最小実装</Item>
                <Item>リトライとタイムアウト設定</Item>
            </Constraints>
            <OutputFormat>Code + 使い方</OutputFormat>
            <Language>ja</Language>
            <Variables>{{openapi}}, {{language}}</Variables>
        </Template>
        <Template id="18_schema_migration">
            <SystemContent>
                <Rule>後方互換→移行→切替→掃除</Rule>
            </SystemContent>
            <UserContent>DB変更: {{change}}</UserContent>
            <Constraints>
                <Item>ロールバック手順記載</Item>
                <Item>ダウンタイム最小化</Item>
            </Constraints>
            <OutputFormat>手順書Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{change}}</Variables>
        </Template>
        <Template id="19_unittest_auto">
            <SystemContent>
                <Rule>Arrange→Act→Assert 構成</Rule>
            </SystemContent>
            <UserContent>対象コード:
{{code}}</UserContent>
            <Constraints>
                <Item>{{framework}} を使用</Item>
                <Item>カバレッジ要点列挙</Item>
            </Constraints>
            <OutputFormat>TestCode + 説明</OutputFormat>
            <Language>ja</Language>
            <Variables>{{code}}, {{framework}}</Variables>
        </Template>
        <Template id="20_mermaid_design">
            <SystemContent>
                <Rule>図→要点3行→リスク1行</Rule>
            </SystemContent>
            <UserContent>{{architecture}} の構成を図示</UserContent>
            <Constraints>
                <Item>Mermaidのflowchartまたはsequence</Item>
            </Constraints>
            <OutputFormat>Mermaid + 要点</OutputFormat>
            <Language>ja</Language>
            <Variables>{{architecture}}</Variables>
        </Template>
        <Template id="21_image_prompt">
            <SystemContent>
                <Rule>具体的/検閲ポリシー遵守/権利配慮</Rule>
            </SystemContent>
            <UserContent>テーマ: {{theme}}。スタイル: {{style}}</UserContent>
            <Constraints>
                <Item>被写体/構図/光源/カラー/質感/解像度を明示</Item>
            </Constraints>
            <OutputFormat>画像生成プロンプト(箇条書き)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{theme}}, {{style}}</Variables>
        </Template>
        <Template id="22_translate_tone">
            <SystemContent>
                <Rule>原意厳守、専門用語は用語集優先</Rule>
            </SystemContent>
            <UserContent>訳文対象:
{{text}}</UserContent>
            <Constraints>
                <Item>出力トーン: {{tone}}</Item>
                <Item>誤訳注意点: {{notes}}</Item>
            </Constraints>
            <OutputFormat>対訳(原文→訳文)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{text}}, {{tone}}, {{notes}}</Variables>
        </Template>
        <Template id="23_summary_variable">
            <SystemContent>
                <Rule>情報損失最小の抽出/要約混合</Rule>
            </SystemContent>
            <UserContent>要約対象:
{{content}}</UserContent>
            <Constraints>
                <Item>文字数~{{chars}}字</Item>
                <Item>見出し/箇条書き優先</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{content}}, {{chars}}</Variables>
        </Template>
        <Template id="24_selection_with_reasons">
            <SystemContent>
                <Rule>推奨1位を先頭に</Rule>
            </SystemContent>
            <UserContent>{{candidates}} から最適を選んでください（用途: {{usecase}}）</UserContent>
            <Constraints>
                <Item>選定基準(3点)</Item>
                <Item>トレードオフ</Item>
            </Constraints>
            <OutputFormat>ランキング/理由/注意点</OutputFormat>
            <Language>ja</Language>
            <Variables>{{candidates}}, {{usecase}}</Variables>
        </Template>
        <Template id="25_levelled_explain">
            <SystemContent>
                <Rule>同一トピックを難度別に段階解説</Rule>
            </SystemContent>
            <UserContent>{{topic}} をレベル別に教えて</UserContent>
            <Constraints>
                <Item>初心者: 例え話</Item>
                <Item>中級: 内部仕組み</Item>
                <Item>上級: 最適化/落とし穴</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{topic}}</Variables>
        </Template>
        <Template id="26_regex_and_tests">
            <SystemContent>
                <Rule>誤検出/未検出を最小化</Rule>
            </SystemContent>
            <UserContent>抽出対象: {{pattern_desc}}</UserContent>
            <Constraints>
                <Item>正規表現</Item>
                <Item>テスト文字列(一致/不一致)</Item>
            </Constraints>
            <OutputFormat>Regex + テストケース</OutputFormat>
            <Language>ja</Language>
            <Variables>{{pattern_desc}}</Variables>
        </Template>
        <Template id="27_edgecase_listing">
            <SystemContent>
                <Rule>入力/状態/時間/ロケール/リソース制約</Rule>
            </SystemContent>
            <UserContent>対象機能: {{feature}}</UserContent>
            <Constraints>
                <Item>10件以上、分類タグ付き</Item>
            </Constraints>
            <OutputFormat>チェックリスト</OutputFormat>
            <Language>ja</Language>
            <Variables>{{feature}}</Variables>
        </Template>
        <Template id="28_onepager_spec">
            <SystemContent>
                <Rule>1画面で共有できる密度</Rule>
            </SystemContent>
            <UserContent>{{feature}} の仕様を1枚に</UserContent>
            <Constraints>
                <Item>目的/非目的/要件/非機能/UI/成功条件</Item>
            </Constraints>
            <OutputFormat>Markdown</OutputFormat>
            <Language>ja</Language>
            <Variables>{{feature}}</Variables>
        </Template>
        <Template id="29_meeting_minutes_actions">
            <SystemContent>
                <Rule>決定事項/未決/アクション/担当/期限</Rule>
            </SystemContent>
            <UserContent>議事録:
{{minutes}}</UserContent>
            <Constraints>
                <Item>重要度順</Item>
            </Constraints>
            <OutputFormat>Markdown (セクション分割)</OutputFormat>
            <Language>ja</Language>
            <Variables>{{minutes}}</Variables>
        </Template>
        <Template id="30_llm_rubric">
            <SystemContent>
                <Rule>出力を客観採点するためのルーブリックを構築</Rule>
            </SystemContent>
            <UserContent>評価対象タスク: {{task}}</UserContent>
            <EvaluationCriteria>
                <Item>正確性/網羅性/簡潔性/構造化/出力形式遵守</Item>
                <Item>各0-5点、重み: {{weights}}</Item>
            </EvaluationCriteria>
            <Constraints>
                <Item>判定ガイド(良/可/不可)を各基準に記述</Item>
            </Constraints>
            <OutputFormat>採点表 + コメント雛形</OutputFormat>
            <Language>ja</Language>
            <Variables>{{task}}, {{weights}}</Variables>
        </Template>
    </Templates>

    <OutputBoundary>
        <Rule>出力は &lt;AssistantResponse&gt; タグ内のみに記述</Rule>
        <AssistantResponse />
    </OutputBoundary>
</CopilotInstructions>
