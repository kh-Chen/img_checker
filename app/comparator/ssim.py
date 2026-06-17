"""SSIM 精确验证模块"""

import asyncio
import math
from pathlib import Path

import numpy as np
from PIL import Image

from app.config import settings
from app.models.image import ImageInfo, SimilarGroup

# SSIM 常量
_C1 = (0.01 * 255) ** 2
_C2 = (0.03 * 255) ** 2


class ScanCancelled(Exception):
    """扫描被用户取消"""
    pass


def _to_grayscale_array(img_path: str, size: tuple[int, int] = (256, 256)) -> np.ndarray:
    """将图片转为灰度 numpy 数组，统一尺寸"""
    img = Image.open(img_path).convert("L").resize(size, Image.LANCZOS)
    return np.array(img, dtype=np.float64)


def _compute_ssim_sync(img1_path: str, img2_path: str) -> float:
    """同步计算两张图片的 SSIM 值"""
    arr1 = _to_grayscale_array(img1_path)
    arr2 = _to_grayscale_array(img2_path)

    kernel_size = 11

    from scipy.ndimage import uniform_filter

    def _filter(img: np.ndarray) -> np.ndarray:
        return uniform_filter(img, size=kernel_size, mode="constant")

    mu1 = _filter(arr1)
    mu2 = _filter(arr2)

    mu1_sq = mu1 ** 2
    mu2_sq = mu2 ** 2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = _filter(arr1 ** 2) - mu1_sq
    sigma2_sq = _filter(arr2 ** 2) - mu2_sq
    sigma12 = _filter(arr1 * arr2) - mu1_mu2

    ssim_map = ((2 * mu1_mu2 + _C1) * (2 * sigma12 + _C2)) / \
               ((mu1_sq + mu2_sq + _C1) * (sigma1_sq + sigma2_sq + _C2))

    return float(ssim_map.mean())


async def compute_ssim(img1_path: str, img2_path: str) -> float:
    """异步计算两张图片的 SSIM 值"""
    return await asyncio.to_thread(_compute_ssim_sync, img1_path, img2_path)


async def verify_groups(
    groups: list[list[ImageInfo]],
    ssim_threshold: float | None = None,
    ssim_enabled: bool | None = None,
    progress_callback=None,
    cancel_event: asyncio.Event | None = None,
) -> list[SimilarGroup]:
    """
    对粗筛分组进行 SSIM 精确验证。

    Args:
        groups: 粗筛分组列表
        ssim_threshold: SSIM 阈值
        ssim_enabled: 是否启用 SSIM 验证（关闭则直接返回粗筛结果）
        progress_callback: 进度回调 (done_pairs, total_pairs, message)
        cancel_event: 取消事件，设置后抛出 ScanCancelled

    Returns:
        最终相似组列表

    Raises:
        ScanCancelled: 当 cancel_event 被设置时
    """
    if ssim_threshold is None:
        ssim_threshold = settings.SSIM_THRESHOLD
    if ssim_enabled is None:
        ssim_enabled = settings.SSIM_ENABLED

    # SSIM 关闭时直接返回粗筛结果
    if not ssim_enabled:
        result = []
        for group in groups:
            if len(group) < 2:
                continue
            result.append(SimilarGroup(
                group_id=len(result),
                images=group,
                ssim_scores={},
            ))
        return result

    # 计算总对比对数，用于进度
    total_pairs = sum(len(g) * (len(g) - 1) // 2 for g in groups if len(g) >= 2)
    done_pairs = 0

    result: list[SimilarGroup] = []

    for group_idx, group in enumerate(groups):
        if len(group) < 2:
            continue

        # 检查取消
        if cancel_event and cancel_event.is_set():
            raise ScanCancelled("扫描已取消")

        # 计算组内所有图片对的 SSIM
        ssim_matrix: dict[tuple[int, int], float] = {}
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                # 每次对比前检查取消
                if cancel_event and cancel_event.is_set():
                    raise ScanCancelled("扫描已取消")

                try:
                    score = await compute_ssim(group[i].path, group[j].path)
                    ssim_matrix[(i, j)] = score
                except Exception:
                    ssim_matrix[(i, j)] = 0.0

                done_pairs += 1
                if progress_callback:
                    progress_callback(done_pairs, total_pairs,
                                      f"SSIM 验证: {done_pairs}/{total_pairs} 对")

        # 使用并查集：SSIM >= 阈值的图片对归为一组
        parent = list(range(len(group)))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb

        for (i, j), score in ssim_matrix.items():
            if score >= ssim_threshold:
                union(i, j)

        # 按根节点重新分组
        sub_groups: dict[int, list[int]] = {}
        for i in range(len(group)):
            root = find(i)
            sub_groups.setdefault(root, []).append(i)

        # 构建结果，记录 SSIM 分数
        for indices in sub_groups.values():
            if len(indices) < 2:
                continue
            images = [group[i] for i in indices]
            scores: dict[str, float] = {}
            for (i, j), score in ssim_matrix.items():
                if i in indices and j in indices:
                    key = f"{group[i].path}|{group[j].path}"
                    scores[key] = round(score, 4)

            result.append(SimilarGroup(
                group_id=len(result),
                images=images,
                ssim_scores=scores,
            ))

    return result
