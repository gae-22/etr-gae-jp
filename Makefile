# Makefile for vocabulary-quiz
# 使い方: `make help` で一覧表示

# ツール/変数
SHELL := bash
.ONESHELL:
UV := uv
PY := $(UV) run python
RUFF := $(UV) run ruff
GUNICORN := $(PY) -m gunicorn

# Python モジュール解決のためのパス（app/ を見せる）
export PYTHONPATH := $(CURDIR)

# ポート設定（本番時に使用）
PORT ?= 8000

.DEFAULT_GOAL := help

.PHONY: help
help: ## このヘルプを表示
	@echo "Available targets:"
	@grep -E '^[a-zA-Z0-9_.-]+:.*?## ' $(MAKEFILE_LIST) | sed -e 's/:.*## /: /'

# ------------------------------------------------------------
# セットアップ/ユーティリティ
# ------------------------------------------------------------
.PHONY: sync
sync: ## 依存関係を同期 (uv sync)
	$(UV) sync

.PHONY: prepare
prepare: sync hooks ## 初期準備（依存同期 + Git hooks 設定）

.PHONY: hooks
hooks: ## Git フックをインストール（pre-commit など）
	bash scripts/install_git_hooks.sh

# Copilot 指示は XML(.github/copilot-instructions.md) をソースとし、手動で編集する方針に変更

# ------------------------------------------------------------
# 実行
# ------------------------------------------------------------
.PHONY: run
run: ## 開発サーバーを起動（デフォルト: ポート 8080, run.py）
	$(PY) run.py

.PHONY: run-https
run-https: ## 開発サーバーを HTTPS で起動（自己署名, DEV_SSL=1）
	DEV_SSL=1 $(PY) run.py

.PHONY: prod
prod: ## 本番サーバーを起動（Gunicorn, PORT 可変）
	PORT=$(PORT) $(GUNICORN) --config gunicorn.conf.py run:app

.PHONY: prod-check
prod-check: ## 本番設定の起動確認のみ（--check-config で即時終了）
	PORT=$(PORT) $(GUNICORN) --config gunicorn.conf.py run:app --check-config

.PHONY: port-ps
port-ps: ## 指定ポートを LISTEN 中のプロセスを表示（PORT=8000 などで指定）
	lsof -nP -iTCP:$(PORT) -sTCP:LISTEN | cat || true

.PHONY: port-kill
port-kill: ## 指定ポートを LISTEN 中のプロセスを強制終了（要注意）
	lsof -t -iTCP:$(PORT) -sTCP:LISTEN | xargs -r kill -9 || true

# ------------------------------------------------------------
# 品質（Lint/Format/Check）
# ------------------------------------------------------------

.PHONY: ruff
ruff: ## Ruff でコード静的解析. 自動修正とフォーマット
	$(RUFF) check --fix && $(RUFF) format

.PHONY: lint
lint: ## Ruff で自動修正付きチェック
	$(RUFF) check --fix

.PHONY: format
format: ## Ruff でコード整形
	$(RUFF) format

.PHONY: check
check: ## Ruff で静的チェックのみ
	$(RUFF) check

# ------------------------------------------------------------
# テスト
# ------------------------------------------------------------
.PHONY: test
test: ## テストは無効化（pytest を削除済み）
	@echo "No tests: pytest removed."

# ------------------------------------------------------------
# セキュリティ（依存脆弱性/静的解析）
# ------------------------------------------------------------
.PHONY: sec-bandit
sec-bandit: ## Bandit で静的セキュリティ検査
	$(UV) run bandit -q -r app -x app/pdf/fonts

.PHONY: sec-safety
sec-safety: ## Safety で依存関係の既知脆弱性チェック
	$(UV) run safety check -q || true

.PHONY: sec-audit
sec-audit: ## pip-audit で依存関係の脆弱性監査
	$(UV) run pip-audit || true

.PHONY: sec-all
sec-all: sec-bandit sec-safety sec-audit ## 主要セキュリティ検査をまとめて実行

# ------------------------------------------------------------
# クリーンアップ
# ------------------------------------------------------------
.PHONY: clean
clean: ## キャッシュやビルド成果物を削除
	rm -rf .ruff_cache build dist
	find . -name '.DS_Store' -type f -exec rm -f {} +
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +

# ------------------------------------------------------------
# DB ユーティリティ
# ------------------------------------------------------------
.PHONY: db-scan
db-scan: ## data/ をスキャンして利用可能な DB 一覧を表示
	$(PY) scripts/db_scan.py

.PHONY: db-invalidate-cache
db-invalidate-cache: ## DB レジストリキャッシュを無効化
	$(PY) scripts/db_invalidate_cache.py

.PHONY: db-clean
db-clean: ## DB をクリーンアップ
	rm -rf data/*.sqlite3 data/*.sqlite3-shm data/*.sqlite3-wal
