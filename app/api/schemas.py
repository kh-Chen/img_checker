"""API 请求/响应模型"""

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    """扫描请求"""
    path: str = Field(..., description="目标目录路径")
    phash_threshold: int | None = Field(None, description="pHash 汉明距离阈值")
    ssim_threshold: float | None = Field(None, description="SSIM 相似度阈值")
    ssim_enabled: bool | None = Field(None, description="是否启用SSIM精确验证")


class ScanProgress(BaseModel):
    """扫描进度"""
    stage: str = Field(..., description="当前阶段: scanning/hashing/verifying/done/error")
    current: int = Field(0, description="当前进度")
    total: int = Field(0, description="总数")
    message: str = Field("", description="进度消息")


class DeleteRequest(BaseModel):
    """删除请求"""
    paths: list[str] = Field(..., description="要删除的图片路径列表")


class DeleteResult(BaseModel):
    """删除结果"""
    success: list[str] = Field(default_factory=list, description="成功删除的路径")
    failed: list[dict] = Field(default_factory=list, description="删除失败的路径及原因")


class ConfigUpdate(BaseModel):
    """配置更新请求"""
    phash_threshold: int | None = None
    ssim_threshold: float | None = None
    scan_concurrency: int | None = None


class CacheClearRequest(BaseModel):
    """缓存清除/加载请求"""
    dir_path: str | None = None


class DirectoryEntry(BaseModel):
    """目录条目模型"""
    name: str
    path: str
    is_dir: bool
    size: int | None = None
    modified: str


class BrowseRequest(BaseModel):
    """浏览目录请求"""
    path: str = Field(..., description="要浏览的目录路径")


class BrowseResponse(BaseModel):
    """浏览目录响应"""
    path: str
    parent: str | None = None
    entries: list[DirectoryEntry]
