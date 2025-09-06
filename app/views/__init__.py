"""ビューレイヤー"""

from __future__ import annotations

from .api import api_bp
from .routes import bp

__all__ = ["bp", "api_bp"]
