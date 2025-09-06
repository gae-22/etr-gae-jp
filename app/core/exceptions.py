"""アプリケーション例外クラスの定義。

ビジネスロジック、データアクセス、PDF生成等の各層で発生する
例外を型安全に処理するための例外階層を提供する。
"""

from __future__ import annotations

from typing import Any


class QuizAppError(Exception):
    """アプリケーション全体の基底例外クラス。

    すべてのカスタム例外はこのクラスから継承し、
    統一されたエラーハンドリングを可能にする。
    """

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        """例外情報を辞書形式で返す（ログ出力用）。"""
        return {
            "type": self.__class__.__name__,
            "message": self.message,
            "details": self.details,
        }


class ValidationError(QuizAppError):
    """バリデーション関連の例外。

    ユーザー入力の検証、パラメータチェック等で使用。
    """


class DatabaseError(QuizAppError):
    """データベース関連の例外。

    DB接続エラー、クエリ実行エラー、データ整合性エラー等で使用。
    """


class PDFGenerationError(QuizAppError):
    """PDF生成関連の例外。

    テンプレート処理、フォント読み込み、レンダリングエラー等で使用。
    """


class CacheError(QuizAppError):
    """キャッシュ関連の例外。

    キャッシュアクセス、無効化処理等で使用。
    """


class ConfigurationError(QuizAppError):
    """設定関連の例外。

    環境変数、設定ファイルの読み込みエラー等で使用。
    """


class SecurityError(QuizAppError):
    """セキュリティ関連の例外。

    認証失敗、CSRF検証エラー、不正アクセス等で使用。
    """


class ExternalServiceError(QuizAppError):
    """外部サービス関連の例外。

    フォント読み込み、ファイルI/O等で使用。
    """


def handle_exception_with_logging(
    exception: Exception,
    logger_func: callable,
    context: dict[str, Any] | None = None,
) -> None:
    """例外をログに記録する標準処理。

    Args:
        exception: 発生した例外
        logger_func: ログ出力関数（logger.error等）
        context: 追加のコンテキスト情報
    """
    context = context or {}

    if isinstance(exception, QuizAppError):
        # カスタム例外は詳細情報も含めて記録
        error_info = exception.to_dict()
        error_info.update(context)
        logger_func("Application error: %s", error_info)
    else:
        # 標準例外は基本情報のみ記録
        logger_func(
            "Unexpected error: %s - %s. Context: %s",
            type(exception).__name__,
            str(exception),
            context,
        )


class ErrorContext:
    """エラーコンテキストマネージャー。

    with文でエラー処理を簡潔に記述できる。
    """

    def __init__(
        self,
        logger_func: callable,
        context: dict[str, Any] | None = None,
        reraise: bool = True,
    ) -> None:
        self.logger_func = logger_func
        self.context = context or {}
        self.reraise = reraise

    def __enter__(self) -> ErrorContext:
        return self

    def __exit__(self, exc_type: type, exc_val: Exception, exc_tb: Any) -> bool:
        if exc_type is None:
            return False

        handle_exception_with_logging(exc_val, self.logger_func, self.context)

        # 例外を抑制するかどうかを返す（reraiseの逆）
        return not self.reraise


# 後方互換性のためのエイリアス
AppError = QuizAppError
