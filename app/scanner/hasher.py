"""感知哈希计算与相似度粗筛"""

import asyncio
import time
from pathlib import Path
from collections import defaultdict
from typing import Callable

import imagehash
from PIL import Image

from app.config import settings
from app.cache.manager import CacheManager
from app.models.image import ImageInfo


def compute_image_info(file_path: Path) -> ImageInfo | None:
    """读取图片并构建 ImageInfo，包含感知哈希值

    优化: 提前转为灰度图并释放 RGB/RGBA 原图，峰值内存从 ~48 MB/张降至 ~12 MB/张。
    imagehash 内部第一步就是 convert("L")，提前转换不改变哈希结果。
    """
    try:
        img = Image.open(file_path)
        w, h = img.size  # 从文件头读取，无需加载像素数据
        info = ImageInfo(
            path=str(file_path),
            filename=file_path.name,
            size_bytes=file_path.stat().st_size,
            width=w,
            height=h,
            format=img.format or file_path.suffix.lstrip("."),
        )
        # 转为灰度图: imagehash.phash/dhash 内部第一步即 convert("L")
        # 提前转换可立即释放 RGB/RGBA 原图（峰值从 w*h*4 降至 w*h*1 字节）
        gray = img.convert("L")
        img.close()
        # 计算感知哈希
        info.phash = str(imagehash.phash(gray))
        info.dhash = str(imagehash.dhash(gray))
        gray.close()
        return info
    except Exception:
        return None


async def compute_hashes(
    file_paths: list[Path],
    progress_callback: Callable[[int, int], None] | None = None,
) -> list[ImageInfo]:
    """
    并发计算图片哈希（无缓存）。
    progress_callback(done, total) 可用于进度上报。

    注意：推荐使用 compute_hashes_with_cache 替代，该函数支持哈希缓存，可大幅减少重复计算。
    """
    total = len(file_paths)
    results: list[ImageInfo] = []
    semaphore = asyncio.Semaphore(settings.SCAN_CONCURRENCY)
    done_count = 0

    async def _process(path: Path) -> ImageInfo | None:
        nonlocal done_count
        async with semaphore:
            result = await asyncio.to_thread(compute_image_info, path)
            done_count += 1
            if progress_callback:
                progress_callback(done_count, total)
            return result

    tasks = [_process(p) for p in file_paths]
    completed = await asyncio.gather(*tasks)

    for r in completed:
        if r is not None:
            results.append(r)

    return results


def group_by_phash(
    images: list[ImageInfo],
    threshold: int | None = None,
    max_group_size: int | None = None,
) -> tuple[list[list[ImageInfo]], int]:
    """
    基于感知哈希的汉明距离进行粗筛分组。
    使用并查集（Union-Find）将距离小于阈值的图片归为同一组。
    返回包含 2 张及以上图片的组。

    Args:
        images: 图片列表
        threshold: pHash 汉明距离阈值
        max_group_size: 分组最大图片数，超出则截断保留前 max_group_size 张

    Returns:
        tuple: (有效组列表, 被截断的超限组数量)
    """
    if threshold is None:
        threshold = settings.PHASH_THRESHOLD
    if max_group_size is None:
        max_group_size = settings.MAX_GROUP_SIZE

    if not images:
        return [], 0

    # 并查集
    parent = list(range(len(images)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # 比较所有图片对的哈希距离
    hashes = [imagehash.hex_to_hash(img.phash) for img in images]

    for i in range(len(images)):
        for j in range(i + 1, len(images)):
            distance = hashes[i] - hashes[j]
            if distance <= threshold:
                union(i, j)

    # 按根节点分组
    groups: dict[int, list[ImageInfo]] = defaultdict(list)
    for i, img in enumerate(images):
        groups[find(i)].append(img)

    # 只返回 >= 2 张图片的组，对超大组进行截断
    result_groups = []
    oversize_groups_count = 0
    for imgs in groups.values():
        if len(imgs) < 2:
            continue
        if len(imgs) > max_group_size:
            oversize_groups_count += 1
            # 保留前 max_group_size 张，避免SSIM计算爆炸
            result_groups.append(imgs[:max_group_size])
        else:
            result_groups.append(imgs)

    return result_groups, oversize_groups_count


async def compute_hashes_with_cache(
    file_paths: list[Path],
    cache_manager: CacheManager,
    base_dir: str,
    progress_callback: Callable[[int, int], None] | None = None,
) -> list[ImageInfo]:
    """
    带缓存的并发哈希计算。
    如果文件在缓存中存在且mtime和size未变，则跳过哈希计算。
    """
    # 加载现有缓存
    cached_hashes = cache_manager.load_dir_hashes(base_dir)
    cache_hits = 0

    total = len(file_paths)
    results: list[ImageInfo] = []
    semaphore = asyncio.Semaphore(settings.SCAN_CONCURRENCY)
    done_count = 0

    async def _process(path: Path) -> ImageInfo | None:
        nonlocal done_count, cache_hits
        path_str = str(path)

        # 检查缓存是否有效
        if path_str in cached_hashes:
            record = cached_hashes[path_str]
            try:
                stat = path.stat()
                if stat.st_mtime == record["mtime"] and stat.st_size == record["size"]:
                    # 缓存命中，直接构建ImageInfo
                    info = ImageInfo(
                        path=path_str,
                        filename=path.name,
                        size_bytes=stat.st_size,
                        width=record.get("width", 0),
                        height=record.get("height", 0),
                        format=record.get("format", path.suffix.lstrip(".")),
                        phash=record["phash"],
                        dhash=record["dhash"],
                    )
                    # 如果缓存中没有宽高信息，需要读取图片获取
                    if info.width == 0 or info.height == 0:
                        try:
                            img = Image.open(path)
                            info.width, info.height = img.size
                            info.format = img.format or path.suffix.lstrip(".")
                            img.close()
                        except Exception:
                            pass
                    cache_hits += 1
                    done_count += 1
                    if progress_callback:
                        progress_callback(done_count, total)
                    return info
            except Exception:
                pass  # 缓存失效，重新计算

        # 缓存未命中或失效，执行哈希计算
        async with semaphore:
            result = await asyncio.to_thread(compute_image_info, path)
            done_count += 1
            if progress_callback:
                progress_callback(done_count, total)
            if result:
                # 更新缓存
                try:
                    stat = path.stat()
                    cached_hashes[path_str] = {
                        "phash": result.phash,
                        "dhash": result.dhash,
                        "width": result.width,
                        "height": result.height,
                        "mtime": stat.st_mtime,
                        "size": result.size_bytes,
                        "format": result.format,
                        "timestamp": time.time(),
                    }
                except Exception:
                    pass
            return result

    tasks = [_process(p) for p in file_paths]
    completed = await asyncio.gather(*tasks)

    for r in completed:
        if r is not None:
            results.append(r)

    # 只保存不属于任何已有子目录缓存的文件记录，避免重复存储
    current_paths = set(str(p) for p in file_paths)
    subdir_prefixes = cache_manager.get_cached_subdir_prefixes(base_dir)
    own_hashes: dict = {}
    for key, record in cached_hashes.items():
        if key in current_paths:
            # 跳过属于已有子目录缓存的文件
            if any(key.startswith(p + "/") or key.startswith(p + "\\") for p in subdir_prefixes):
                continue
            own_hashes[key] = record

    cache_manager.save_dir_hashes(base_dir, own_hashes)

    return results
