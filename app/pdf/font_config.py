"""
フォント設定モジュール

環境に依存しないフォント設定を提供します。
プロジェクト内にフォントファイルを格納し、一貫したデザインを保証します。
フォントが存在しない場合は、自動的にダウンロードします。
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

logger = logging.getLogger(__name__)

# フォントディレクトリのパス
FONTS_DIR = Path(__file__).parent / "fonts"

# フォント設定定数
FONT_CONFIGS = {
    "regular": {"name": "NotoSansJP-Regular", "filename": "NotoSansJP-Regular.ttf"},
    "bold": {"name": "NotoSansJP-Bold", "filename": "NotoSansJP-Bold.ttf"},
}

# フォールバック設定
FALLBACK_FONTS = {
    "regular": {"filename": "DejaVuSans.ttf", "name": "DejaVuSans"},
    "bold": {"filename": "DejaVuSans-Bold.ttf", "name": "DejaVuSans-Bold"},
}

# スレッドセーフな登録済みフォント名を保持
_registered_fonts: dict[str, str] = {}
_font_lock = threading.RLock()

# ネットワーク設定
DOWNLOAD_TIMEOUT = 30  # 秒
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB


def _get_font_config(style: str, use_fallback: bool = False) -> dict[str, str]:
    """指定されたスタイルのフォント設定を取得."""
    if style not in FONT_CONFIGS:
        logger.warning(f"Unknown font style: {style}, using 'regular'")
        style = "regular"

    return FALLBACK_FONTS[style] if use_fallback else FONT_CONFIGS[style]


def _register_font_from_path(font_name: str, font_path: Path, cache_key: str) -> str:
    """フォントファイルからフォントを登録（スレッドセーフ）."""
    with _font_lock:
        # 二重チェック（別スレッドで既に登録済みかもしれない）
        if cache_key in _registered_fonts:
            return _registered_fonts[cache_key]

        try:
            # フォントファイルが実際に存在し読み込み可能かチェック
            if not font_path.exists():
                raise FileNotFoundError(f"Font file not found: {font_path}")

            if font_path.stat().st_size == 0:
                raise ValueError(f"Font file is empty: {font_path}")

            # ReportLabフォント登録（例外が発生する可能性あり）
            ttf = TTFont(font_name, str(font_path))
            pdfmetrics.registerFont(ttf)

            _registered_fonts[cache_key] = font_name
            logger.info(f"Successfully registered font: {font_name} from {font_path}")
            return font_name

        except Exception as e:
            error_msg = f"Failed to register font {font_path}: {e}"
            logger.error(error_msg)
            raise RuntimeError(error_msg) from e


def _get_fallback_font(style: str) -> str:
    """フォールバックフォント（DejaVu Sans）を取得（スレッドセーフ）."""
    fallback_key = f"fallback-{style}"

    with _font_lock:
        # 既に登録済みの場合はその名前を返す
        if fallback_key in _registered_fonts:
            return _registered_fonts[fallback_key]

    font_config = _get_font_config(style, use_fallback=True)
    font_path = FONTS_DIR / font_config["filename"]

    if not font_path.exists():
        error_msg = (
            f"Critical error: Fallback font not available: {font_path}. "
            "Please ensure DejaVu fonts are in the fonts directory."
        )
        logger.critical(error_msg)
        raise RuntimeError(error_msg)

    try:
        return _register_font_from_path(font_config["name"], font_path, fallback_key)
    except RuntimeError as e:
        # フォールバックフォントの登録に失敗した場合は致命的エラー
        error_msg = f"Critical error: Cannot register fallback font {font_path}"
        logger.critical(error_msg)
        raise RuntimeError(error_msg) from e


def get_font_name(style: str = "regular") -> str:
    """指定されたスタイルのフォント名を取得（日本語対応優先、フォールバック対応、スレッドセーフ）."""
    config = _get_font_config(style)

    with _font_lock:
        # 既に登録済みの場合はその名前を返す
        if style in _registered_fonts:
            return _registered_fonts[style]

    # プロジェクト内フォント（TTF/OTF）のみを使用
    font_path = FONTS_DIR / config["filename"]

    if not font_path.exists():
        logger.info(f"Font file not found: {font_path}, attempting to download...")

        # フォントのダウンロードを試行
        download_success = False
        try:
            fonts_config = _load_fonts_config()
            for font_info in fonts_config.get("fonts", []):
                if font_info.get("filename") == config["filename"]:
                    url = font_info.get("url")
                    if url and _download_font(url, config["filename"]):
                        logger.info(f"Successfully downloaded font: {config['filename']}")
                        download_success = True
                        break
        except Exception as e:
            logger.warning(f"Failed to download font {config['filename']}: {e}")

        # ダウンロード後に再チェック
        if not download_success or not font_path.exists():
            logger.warning(
                f"Font file still not found after download attempt: {font_path}, "
                "falling back to DejaVu"
            )
            return _get_fallback_font(style)

    try:
        return _register_font_from_path(config["name"], font_path, style)
    except RuntimeError as e:
        logger.warning(f"Failed to register font {font_path}: {e}, falling back to DejaVu")
        return _get_fallback_font(style)


def _load_fonts_config() -> dict[str, Any]:
    """
    fonts.json から設定を読み込みます。

    Returns:
        フォント設定辞書

    Raises:
        RuntimeError: 設定ファイルが見つからない場合
    """
    config_path = FONTS_DIR / "fonts.json"
    if not config_path.exists():
        raise RuntimeError(f"Fonts configuration file not found: {config_path}")

    try:
        with config_path.open(encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        raise RuntimeError(f"Failed to load fonts configuration: {e}") from e


def _download_font(url: str, filename: str) -> bool:
    """
    指定されたURLからフォントファイルをダウンロード（安全化版）。

    Args:
        url: ダウンロード元URL（'direct:' プレフィックスで直接ダウンロード可能）
        filename: 保存先ファイル名

    Returns:
        ダウンロード成功フラグ
    """
    try:
        logger.info(f"Downloading font from {url}...")

        # URLの安全性チェック
        if not url.startswith(("https://", "http://", "direct:https://", "direct:http://")):
            logger.error(f"Invalid URL scheme for font download: {url}")
            return False

        # URLが 'direct:' プレフィックスを持つ場合は直接ダウンロード
        if url.startswith("direct:"):
            actual_url = url[7:]  # 'direct:' を削除
            return _download_direct_font(actual_url, filename)
        else:
            return _download_zip_font(url, filename)

    except Exception as e:
        logger.error(f"Failed to download font {filename}: {e}")
        return False


def _download_direct_font(url: str, filename: str) -> bool:
    """
    フォントファイルを直接ダウンロード。

    Args:
        url: ダウンロード元URL
        filename: 保存先ファイル名

    Returns:
        ダウンロード成功フラグ
    """
    try:
        # Validate URL scheme for security
        if not url.startswith(("https://", "http://")):
            logger.error(f"Invalid URL scheme for font download: {url}")
            return False

        # フォントディレクトリ作成
        FONTS_DIR.mkdir(parents=True, exist_ok=True)
        target_path = FONTS_DIR / filename

        # 一時ファイルに安全にダウンロード
        with tempfile.NamedTemporaryFile(delete=False, suffix=".tmp") as temp_file:
            temp_path = Path(temp_file.name)

        try:
            # タイムアウト設定でダウンロード
            request = urllib.request.Request(url)
            request.add_header("User-Agent", "QuizApp/1.0")

            with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:  # nosec - URL scheme validated above
                # ファイルサイズチェック
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > MAX_FILE_SIZE:
                    logger.error(
                        f"Font file too large: {content_length} bytes (max: {MAX_FILE_SIZE})"
                    )
                    return False

                # チャンクごとにダウンロード（メモリ効率化）
                with temp_path.open("wb") as temp_file:
                    downloaded = 0
                    while True:
                        chunk = response.read(8192)  # 8KB chunks
                        if not chunk:
                            break
                        temp_file.write(chunk)
                        downloaded += len(chunk)

                        # サイズ制限チェック
                        if downloaded > MAX_FILE_SIZE:
                            logger.error(f"Font download exceeded size limit: {downloaded}")
                            return False

            # ダウンロード成功時のみ移動
            if temp_path.exists() and temp_path.stat().st_size > 0:
                shutil.move(str(temp_path), target_path)
                logger.info(f"Successfully downloaded font: {filename}")
                return True
            else:
                logger.error(f"Downloaded file is empty or corrupted: {filename}")
                return False

        finally:
            # 一時ファイルのクリーンアップ
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)

    except Exception as e:
        logger.error(f"Failed to download font {filename} directly: {e}")
        return False


def _download_zip_font(url: str, filename: str) -> bool:
    """
    ZIPアーカイブからフォントファイルをダウンロード。

    Args:
        url: ZIPファイルのダウンロード元URL
        filename: 保存先ファイル名

    Returns:
        ダウンロード成功フラグ
    """
    try:
        # Validate URL scheme for security
        if not url.startswith(("https://", "http://")):
            logger.error(f"Invalid URL scheme for ZIP download: {url}")
            return False

        with tempfile.TemporaryDirectory() as temp_dir:
            temp_path = Path(temp_dir)

            # ZIPファイルを安全にダウンロード
            zip_path = temp_path / "fonts.zip"
            request = urllib.request.Request(url)
            request.add_header("User-Agent", "QuizApp/1.0")

            with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:  # nosec - URL scheme validated above
                # ファイルサイズチェック
                content_length = response.headers.get("Content-Length")
                if content_length and int(content_length) > MAX_FILE_SIZE:
                    logger.error(f"ZIP file too large: {content_length} bytes")
                    return False

                with zip_path.open("wb") as zip_file:
                    downloaded = 0
                    while True:
                        chunk = response.read(8192)
                        if not chunk:
                            break
                        zip_file.write(chunk)
                        downloaded += len(chunk)

                        if downloaded > MAX_FILE_SIZE:
                            logger.error(f"ZIP download exceeded size limit: {downloaded}")
                            return False

            # ZIPファイルを安全に展開
            if not zip_path.exists() or zip_path.stat().st_size == 0:
                logger.error("Downloaded ZIP file is empty or corrupted")
                return False

            with zipfile.ZipFile(zip_path, "r") as zip_file:
                # ZIP爆弾攻撃を防ぐため、展開サイズをチェック
                total_size = sum(info.file_size for info in zip_file.infolist())
                if total_size > MAX_FILE_SIZE * 2:
                    logger.error(f"ZIP contents too large: {total_size} bytes")
                    return False

                zip_file.extractall(temp_path)

            # 必要なフォントファイルを探す
            font_file = None
            for extracted_path in temp_path.rglob("*"):
                if extracted_path.is_file() and extracted_path.name == filename:
                    font_file = extracted_path
                    break

            if font_file and font_file.exists() and font_file.stat().st_size > 0:
                # フォントディレクトリにコピー
                FONTS_DIR.mkdir(parents=True, exist_ok=True)
                target_path = FONTS_DIR / filename
                shutil.copy2(font_file, target_path)
                logger.info(f"Successfully downloaded font from ZIP: {filename}")
                return True
            else:
                logger.error(f"Font file {filename} not found or empty in downloaded archive")
                return False

    except Exception as e:
        logger.error(f"Failed to download ZIP font {filename}: {e}")
        return False


def _ensure_fonts_available() -> None:
    """
    必要なフォントが利用可能かチェックし、存在しない場合はダウンロード（改良版）。
    """
    try:
        config = _load_fonts_config()
        fonts = config.get("fonts", [])

        required_fonts = [font for font in fonts if font.get("required", True)]

        if not required_fonts:
            logger.warning("No required fonts found in configuration")
            return

        for font_info in required_fonts:
            filename = font_info.get("filename")
            if not filename:
                logger.warning("Font entry missing filename")
                continue

            font_path = FONTS_DIR / filename

            if font_path.exists() and font_path.stat().st_size > 0:
                logger.debug(f"Font {filename} already exists")
                continue

            # copy_from が指定されている場合は、既存ファイルからコピー
            copy_from = font_info.get("copy_from")
            if copy_from:
                source_path = FONTS_DIR / copy_from
                if source_path.exists() and source_path.stat().st_size > 0:
                    logger.info(f"Copying font from {copy_from} to {filename}...")
                    try:
                        shutil.copy2(source_path, font_path)
                        logger.info(f"Successfully copied font: {filename}")
                        continue
                    except Exception as e:
                        logger.warning(f"Failed to copy font {copy_from} to {filename}: {e}")
                else:
                    logger.warning(
                        f"Source font {copy_from} not found or empty for copying to {filename}"
                    )

            # ダウンロードを試行
            logger.info(f"Font {filename} not found, attempting to download...")
            url = font_info.get("url")
            if url:
                success = _download_font(url, filename)
                if not success:
                    logger.warning(f"Failed to download font {filename}")
            else:
                logger.warning(f"No download URL provided for font {filename}")

    except Exception as e:
        logger.error(f"Error ensuring fonts availability: {e}")


def initialize_fonts() -> None:
    """
    フォントを初期化（改良版）。
    アプリケーション起動時に呼び出してください。
    必要なフォントが存在しない場合は自動的にダウンロードします。

    スレッドセーフで、重複初期化を防ぎます。
    """
    with _font_lock:
        # 既に初期化済みの場合は何もしない
        if _registered_fonts:
            logger.debug("Fonts already initialized")
            return

    logger.info("Initializing fonts...")

    try:
        # フォントの利用可能性をチェックし、必要に応じてダウンロード
        _ensure_fonts_available()

        # 各スタイルのフォントを事前に登録
        initialization_errors = []

        for style in FONT_CONFIGS:
            try:
                font_name = get_font_name(style)
                logger.info(f"Successfully initialized {style} font: {font_name}")
            except Exception as e:
                error_msg = f"Failed to initialize font {style}: {e}"
                logger.error(error_msg)
                initialization_errors.append(error_msg)
                # 個別のフォント初期化に失敗してもアプリケーション全体を停止しない

        if initialization_errors:
            logger.warning(
                f"Font initialization completed with {len(initialization_errors)} errors"
            )
        else:
            logger.info("Font initialization completed successfully")

    except Exception as e:
        logger.error(f"Critical error during font initialization: {e}")
        # 重大なエラーでもアプリケーションを停止させない


def get_fonts_status() -> dict[str, dict[str, str]]:
    """
    フォントの状態を取得します（デバッグ用）

    Returns:
        フォント状態の辞書
    """
    status = {}

    for style, config in FONT_CONFIGS.items():
        font_path = FONTS_DIR / config["filename"]
        status[style] = {
            "config_name": config["name"],
            "filename": config["filename"],
            "path": str(font_path),
            "exists": font_path.exists(),
            "registered_name": _registered_fonts.get(style, "Not registered"),
        }

    return status


def get_latin_font_name(style: str = "regular") -> str:
    """ラテン文字（英数字）用のフォント名を返す（DejaVu Sans優先、スレッドセーフ）."""
    # すでに登録済みならそれを返す（キーは衝突を避けるために接頭辞を付ける）
    reg_key = f"latin-{style}"

    with _font_lock:
        if reg_key in _registered_fonts:
            return _registered_fonts[reg_key]

    font_config = _get_font_config(style, use_fallback=True)
    font_path = FONTS_DIR / font_config["filename"]

    if not font_path.exists() or font_path.stat().st_size == 0:
        error_msg = (
            f"Required DejaVu font not available or corrupted: {font_path}. "
            "Please ensure fonts are in the fonts directory."
        )
        logger.critical(error_msg)
        raise RuntimeError(error_msg)

    # 登録を試みる
    try:
        return _register_font_from_path(font_config["name"], font_path, reg_key)
    except RuntimeError as e:
        error_msg = f"Critical error: Cannot register latin font {font_path}"
        logger.critical(error_msg)
        raise RuntimeError(error_msg) from e
