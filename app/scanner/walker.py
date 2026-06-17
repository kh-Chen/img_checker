"""目录遍历，收集图片文件路径"""

import os
from pathlib import Path
from typing import AsyncIterator

from app.config import settings


async def scan_directory(directory: str) -> AsyncIterator[Path]:
    """
    异步递归遍历目录，yield 所有支持的图片文件路径。
    同时检查目录是否存在、是否可访问。
    """
    root = Path(directory).resolve()

    if not root.exists():
        raise FileNotFoundError(f"路径不存在: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"不是目录: {root}")

    for dirpath, _dirnames, filenames in os.walk(root):
        dir_path = Path(dirpath)
        for fname in filenames:
            file_path = dir_path / fname
            if file_path.suffix.lower() in settings.SUPPORTED_FORMATS:
                yield file_path
