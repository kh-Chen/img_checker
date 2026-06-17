"""图片元数据模型"""

from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class ImageInfo:
    """单张图片的元数据"""
    path: str
    filename: str
    size_bytes: int
    width: int
    height: int
    format: str
    phash: str = ""
    dhash: str = ""

    @property
    def size_mb(self) -> float:
        return self.size_bytes / (1024 * 1024)

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "filename": self.filename,
            "size_bytes": self.size_bytes,
            "size_mb": round(self.size_mb, 2),
            "width": self.width,
            "height": self.height,
            "format": self.format,
            "phash": self.phash,
            "dhash": self.dhash,
        }


@dataclass
class SimilarGroup:
    """一组相似图片"""
    group_id: int
    images: list[ImageInfo] = field(default_factory=list)
    ssim_scores: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "group_id": self.group_id,
            "images": [img.to_dict() for img in self.images],
            "ssim_scores": self.ssim_scores,
        }
