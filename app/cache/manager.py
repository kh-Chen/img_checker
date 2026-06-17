"""缓存管理器"""

import hashlib
import json
import time
from pathlib import Path
from typing import TypedDict


class FileHashRecord(TypedDict):
    """文件哈希记录"""
    phash: str
    dhash: str
    width: int
    height: int
    mtime: float
    size: int
    format: str
    timestamp: float


class CacheManager:
    """缓存管理器"""

    def __init__(self, cache_dir: Path | str):
        self.cache_dir = Path(cache_dir).resolve()
        self.hashes_dir = self.cache_dir / "hashes"
        self.scans_dir = self.cache_dir / "scans"
        self.hashes_dir.mkdir(parents=True, exist_ok=True)
        self.scans_dir.mkdir(parents=True, exist_ok=True)

    def _dir_hash(self, dir_path: str) -> str:
        """生成目录标识符"""
        normalized = str(Path(dir_path).resolve()).replace('\\', '/').lower()
        return hashlib.md5(normalized.encode()).hexdigest()[:16]

    def load_dir_hashes(self, dir_path: str) -> dict[str, FileHashRecord]:
        """加载指定目录的哈希缓存，自动合并子目录缓存"""
        merged: dict[str, FileHashRecord] = {}

        # 先加载当前目录自身的缓存
        dir_id = self._dir_hash(dir_path)
        cache_file = self.hashes_dir / f"{dir_id}.json"
        if cache_file.exists():
            try:
                with open(cache_file, encoding='utf-8') as f:
                    merged.update(json.load(f))
            except Exception:
                pass

        # 合并所有子目录的缓存
        scan_dir = str(Path(dir_path).resolve())
        for cache_file in self.hashes_dir.glob("*.json"):
            if cache_file.name == f"{dir_id}.json":
                continue  # 跳过自身
            try:
                with open(cache_file, encoding='utf-8') as f:
                    records: dict[str, FileHashRecord] = json.load(f)
                # 用第一条记录的路径推断该缓存是否属于子目录
                sample_path = next(iter(records), None)
                if sample_path and (
                    sample_path.startswith(scan_dir + "/")
                    or sample_path.startswith(scan_dir + "\\")
                ):
                    merged.update(records)
            except Exception:
                continue

        return merged

    def save_dir_hashes(self, dir_path: str, hashes: dict[str, FileHashRecord]):
        """保存哈希缓存"""
        dir_id = self._dir_hash(dir_path)
        cache_file = self.hashes_dir / f"{dir_id}.json"
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(hashes, f, indent=2, ensure_ascii=False)

    def get_cached_subdir_prefixes(self, dir_path: str) -> list[str]:
        """获取指定目录下已有独立哈希缓存的子目录路径前缀列表"""
        scan_dir = str(Path(dir_path).resolve())
        dir_id = self._dir_hash(dir_path)
        prefixes: list[str] = []

        for cache_file in self.hashes_dir.glob("*.json"):
            if cache_file.name == f"{dir_id}.json":
                continue
            try:
                with open(cache_file, encoding='utf-8') as f:
                    records: dict = json.load(f)
                sample_path = next(iter(records), None)
                if sample_path and (
                    sample_path.startswith(scan_dir + "/")
                    or sample_path.startswith(scan_dir + "\\")
                ):
                    # 提取子目录路径前缀（文件路径去掉文件名部分）
                    prefix = str(Path(sample_path).parent)
                    if prefix not in prefixes:
                        prefixes.append(prefix)
            except Exception:
                continue

        return prefixes

    def get_scan_record(self, dir_path: str) -> dict | None:
        """获取最新扫描记录"""
        dir_id = self._dir_hash(dir_path)
        latest_file = self.scans_dir / f"{dir_id}_latest.json"
        if latest_file.exists():
            try:
                with open(latest_file, encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                return None
        return None

    def save_scan_record(self, dir_path: str, groups: list, phash_threshold: int, ssim_threshold: float):
        """保存扫描结果"""
        dir_id = self._dir_hash(dir_path)
        # groups 是 SimilarGroup 对象列表
        record = {
            "dir_id": dir_id,
            "scan_path": str(Path(dir_path).resolve()),
            "phash_threshold": phash_threshold,
            "ssim_threshold": ssim_threshold,
            "scan_time": time.time(),
            "scan_time_str": time.strftime("%Y-%m-%d %H:%M:%S"),
            "similarity_groups": [g.to_dict() for g in groups],
            "group_count": len(groups),
            "total_images": sum(len(g.images) for g in groups)
        }
        # 保存latest和时间戳版本
        latest_file = self.scans_dir / f"{dir_id}_latest.json"
        timestamped = self.scans_dir / f"{dir_id}_{int(record['scan_time'])}.json"
        for f in [latest_file, timestamped]:
            with open(f, 'w', encoding='utf-8') as fp:
                json.dump(record, fp, indent=2, ensure_ascii=False)
        return record

    def list_cached_dirs(self) -> list[dict]:
        """列出所有缓存的目录"""
        result = []
        for f in self.scans_dir.glob("*_latest.json"):
            try:
                with open(f, encoding='utf-8') as fp:
                    data = json.load(fp)
                    result.append({
                        "dir_id": data.get("dir_id"),
                        "scan_path": data.get("scan_path"),
                        "scan_time": data.get("scan_time"),
                        "scan_time_str": data.get("scan_time_str"),
                        "group_count": data.get("group_count", 0),
                        "total_images": data.get("total_images", 0),
                        "phash_threshold": data.get("phash_threshold"),
                        "ssim_threshold": data.get("ssim_threshold")
                    })
            except Exception:
                pass
        return sorted(result, key=lambda x: x.get("scan_time", 0), reverse=True)

    def clear_cache(self, dir_path: str | None = None):
        """清除缓存"""
        if dir_path:
            dir_id = self._dir_hash(dir_path)
            # 删除该目录的所有缓存文件
            for f in self.scans_dir.glob(f"{dir_id}_*.json"):
                f.unlink(missing_ok=True)
            for f in self.hashes_dir.glob(f"{dir_id}.json"):
                f.unlink(missing_ok=True)
        else:
            # 清空全部
            for f in self.scans_dir.glob("*.json"):
                f.unlink(missing_ok=True)
            for f in self.hashes_dir.glob("*.json"):
                f.unlink(missing_ok=True)

    def invalidate(self, dir_path: str):
        """使指定目录缓存完全失效（删除扫描记录，保留哈希缓存）"""
        dir_id = self._dir_hash(dir_path)
        for f in self.scans_dir.glob(f"{dir_id}_*.json"):
            f.unlink(missing_ok=True)