"""API 路由定义"""

import asyncio
import json
import logging
import platform
from pathlib import Path

from fastapi import APIRouter, HTTPException
from sse_starlette.sse import EventSourceResponse

from app.api.schemas import (
    ScanRequest, ScanProgress, DeleteRequest, DeleteResult, ConfigUpdate,
    CacheClearRequest, BrowseRequest, BrowseResponse,
)
from app.config import settings
from app.cache.manager import CacheManager
from app.models.image import SimilarGroup
from app.scanner.walker import scan_directory
from app.scanner.hasher import compute_hashes_with_cache, group_by_phash
from app.comparator.ssim import verify_groups, ScanCancelled
from app.models.image import ImageInfo

logger = logging.getLogger(__name__)

router = APIRouter()

# 缓存管理器（延迟初始化）
_cache_manager: CacheManager | None = None

def get_cache_manager() -> CacheManager:
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager(settings.CACHE_DIR)
    return _cache_manager

# 全局状态：当前扫描结果
_scan_results: list[SimilarGroup] = []
_scan_task: asyncio.Task | None = None
_scan_progress: ScanProgress = ScanProgress(stage="idle", current=0, total=0, message="就绪")
_cancel_event: asyncio.Event | None = None
_current_scan_path: str = ""


def _set_progress(stage: str, current: int, total: int, message: str = ""):
    global _scan_progress
    _scan_progress = ScanProgress(stage=stage, current=current, total=total, message=message)


@router.post("/scan", response_model=dict)
async def start_scan(req: ScanRequest):
    """启动图片扫描"""
    global _scan_results, _scan_task, _cancel_event, _current_scan_path

    if _scan_task and not _scan_task.done():
        raise HTTPException(status_code=409, detail="扫描正在进行中")

    # 更新配置
    if req.phash_threshold is not None:
        settings.PHASH_THRESHOLD = req.phash_threshold
    if req.ssim_threshold is not None:
        settings.SSIM_THRESHOLD = req.ssim_threshold
    if req.ssim_enabled is not None:
        settings.SSIM_ENABLED = req.ssim_enabled
    settings.save()

    target = Path(req.path).resolve()
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"路径不存在: {target}")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail=f"不是目录: {target}")

    _scan_results = []
    _current_scan_path = str(target)
    _cancel_event = asyncio.Event()

    async def _run_scan():
        try:
            cache = get_cache_manager()

            # 阶段1: 扫描目录
            _set_progress("scanning", 0, 0, "正在扫描目录...")
            file_paths: list[Path] = []
            async for fp in scan_directory(str(target)):
                file_paths.append(fp)
                _set_progress("scanning", len(file_paths), 0, f"已发现 {len(file_paths)} 张图片")

            if not file_paths:
                _set_progress("done", 0, 0, "未发现图片文件")
                return

            # 阶段2: 带缓存的哈希计算
            _set_progress("hashing", 0, len(file_paths), "正在计算图片哈希...")

            def on_hash_progress(done: int, total: int):
                _set_progress("hashing", done, total, f"哈希计算: {done}/{total}")

            images = await compute_hashes_with_cache(
                file_paths, cache, str(target), on_hash_progress
            )

            # 阶段3: pHash 粗筛
            _set_progress("verifying", 0, 0, "正在粗筛相似图片...")
            groups, oversize_groups_count = group_by_phash(
                images,
                settings.PHASH_THRESHOLD,
                settings.MAX_GROUP_SIZE
            )

            if not groups:
                _set_progress("done", 0, 0, "未发现相似图片")
                return

            # 超限提示
            if oversize_groups_count > 0:
                _set_progress("verifying", len(groups), len(groups),
                            f"粗筛完成：发现 {len(groups)} 组，其中 {oversize_groups_count} 组超过 {settings.MAX_GROUP_SIZE} 张图片，已截断")

            # 阶段4: SSIM 精确验证
            _set_progress("verifying", 0, len(groups), "正在进行 SSIM 精确验证...")
            global _scan_results
            _scan_results = await verify_groups(
                groups,
                settings.SSIM_THRESHOLD,
                settings.SSIM_ENABLED,
                progress_callback=lambda done, total, msg: _set_progress("verifying", done, total, msg),
                cancel_event=_cancel_event
            )

            total_similar = sum(len(g.images) for g in _scan_results)
            _set_progress("done", len(_scan_results), total_similar,
                          f"完成：发现 {len(_scan_results)} 组相似图片，共 {total_similar} 张")

            # 保存扫描记录到缓存
            cache.save_scan_record(
                str(target), _scan_results,
                settings.PHASH_THRESHOLD, settings.SSIM_THRESHOLD
            )

        except ScanCancelled:
            _set_progress("idle", 0, 0, "扫描已被取消")
        except Exception as e:
            logger.exception("扫描出错")
            _set_progress("error", 0, 0, f"扫描出错: {str(e)}")

    _scan_task = asyncio.create_task(_run_scan())
    return {"status": "started", "path": str(target)}


@router.post("/scan/cancel")
async def cancel_scan():
    """取消正在进行的扫描"""
    global _cancel_event
    if _cancel_event and not _cancel_event.is_set():
        _cancel_event.set()
        return {"status": "cancelled"}
    return {"status": "no_active_scan"}


@router.get("/scan/progress")
async def get_scan_progress():
    """获取扫描进度"""
    return _scan_progress


@router.get("/scan/progress/stream")
async def stream_scan_progress():
    """SSE 流式推送扫描进度"""
    async def event_generator():
        while True:
            data = _scan_progress.model_dump()
            yield {"event": "progress", "data": json.dumps(data)}
            if _scan_progress.stage in ("done", "error", "idle"):
                break
            await asyncio.sleep(0.5)

    return EventSourceResponse(event_generator())


@router.get("/results", response_model=list)
async def get_results():
    """获取扫描结果"""
    return [g.to_dict() for g in _scan_results]


@router.post("/delete", response_model=DeleteResult)
async def delete_images(req: DeleteRequest):
    """删除指定图片"""
    global _scan_results
    result = DeleteResult()
    deleted_set: set[str] = set()

    for path_str in req.paths:
        try:
            p = Path(path_str)
            if not p.exists():
                result.failed.append({"path": path_str, "reason": "文件不存在"})
                continue
            p.unlink()
            result.success.append(path_str)
            deleted_set.add(path_str)
            logger.info(f"已删除: {path_str}")
        except PermissionError:
            result.failed.append({"path": path_str, "reason": "权限不足"})
        except Exception as e:
            result.failed.append({"path": path_str, "reason": str(e)})

    # 从扫描结果中移除已删除的图片，清理空组，更新缓存
    if deleted_set and _scan_results:
        _scan_results = _remove_deleted_from_results(_scan_results, deleted_set)

    return result


def _remove_deleted_from_results(
    results: list[SimilarGroup], deleted_paths: set[str]
) -> list[SimilarGroup]:
    """从扫描结果中移除已删除的图片和空组，并更新缓存"""
    updated: list[SimilarGroup] = []
    for group in results:
        remaining = [img for img in group.images if img.path not in deleted_paths]
        if len(remaining) < 2:
            # 不足2张图片不成组
            continue
        group.images = remaining
        # 清理涉及已删除图片的 ssim_scores
        group.ssim_scores = {
            k: v for k, v in group.ssim_scores.items()
            if not any(p in k for p in deleted_paths)
        }
        updated.append(group)

    # 重新编号
    for i, group in enumerate(updated, 1):
        group.group_id = i

    # 更新缓存：无论是否还有相似组，都保存扫描记录以保留哈希缓存
    try:
        cache = get_cache_manager()
        if _current_scan_path:
            cache.save_scan_record(
                _current_scan_path, updated,
                settings.PHASH_THRESHOLD, settings.SSIM_THRESHOLD
            )
    except Exception:
        logger.debug("更新缓存失败", exc_info=True)

    return updated


@router.get("/thumbnail")
async def get_thumbnail(path: str, width: int = 300, height: int = 300):
    """获取图片缩略图（Base64）"""
    import base64
    import io

    p = Path(path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="图片不存在")

    try:
        from PIL import Image as PILImage
        img = PILImage.open(p)
        img.thumbnail((width, height))
        buf = io.BytesIO()
        fmt = img.format or "JPEG"
        if fmt == "PNG" and img.mode in ("RGBA", "LA", "P"):
            img.save(buf, format="PNG")
            mime = "image/png"
        else:
            img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=85)
            mime = "image/jpeg"
        b64 = base64.b64encode(buf.getvalue()).decode()
        return {"data": f"data:{mime};base64,{b64}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取图片失败: {str(e)}")


@router.get("/thumbnail-b64")
async def get_thumbnail_b64(path: str, width: int = 300, height: int = 300):
    """获取图片缩略图（直接返回图片二进制，路径使用base64编码）"""
    import base64 as b64mod
    import io

    from fastapi.responses import Response

    try:
        # 还原 URL-safe base64: - → +, _ → /
        padded = path.replace("-", "+").replace("_", "/")
        padded += "=" * (4 - len(padded) % 4) if len(padded) % 4 else ""
        decoded_path = b64mod.b64decode(padded).decode("utf-8")
    except Exception:
        raise HTTPException(status_code=400, detail="路径编码无效")

    p = Path(decoded_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="图片不存在")

    try:
        from PIL import Image as PILImage
        img = PILImage.open(p)
        img.thumbnail((width, height))
        buf = io.BytesIO()
        fmt = img.format or "JPEG"
        if fmt == "PNG" and img.mode in ("RGBA", "LA", "P"):
            img.save(buf, format="PNG")
            mime = "image/png"
        else:
            img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=85)
            mime = "image/jpeg"
        return Response(content=buf.getvalue(), media_type=mime)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取图片失败: {str(e)}")


@router.get("/image-b64")
async def get_image_b64(path: str):
    """获取原图（直接返回图片二进制，路径使用base64编码）"""
    import base64 as b64mod
    import io

    from fastapi.responses import Response

    try:
        # 还原 URL-safe base64: - → +, _ → /
        padded = path.replace("-", "+").replace("_", "/")
        padded += "=" * (4 - len(padded) % 4) if len(padded) % 4 else ""
        decoded_path = b64mod.b64decode(padded).decode("utf-8")
    except Exception:
        raise HTTPException(status_code=400, detail="路径编码无效")

    p = Path(decoded_path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="图片不存在")

    try:
        from PIL import Image as PILImage
        img = PILImage.open(p)
        buf = io.BytesIO()
        fmt = img.format or "JPEG"
        if fmt == "PNG" and img.mode in ("RGBA", "LA", "P"):
            img.save(buf, format="PNG")
            mime = "image/png"
        else:
            img = img.convert("RGB")
            img.save(buf, format="JPEG", quality=95)
            mime = "image/jpeg"
        return Response(content=buf.getvalue(), media_type=mime)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取图片失败: {str(e)}")


@router.get("/config")
async def get_config():
    """获取当前配置"""
    return {
        "phash_threshold": settings.PHASH_THRESHOLD,
        "ssim_threshold": settings.SSIM_THRESHOLD,
        "scan_concurrency": settings.SCAN_CONCURRENCY,
        "supported_formats": list(settings.SUPPORTED_FORMATS),
        "max_group_size": settings.MAX_GROUP_SIZE,
        "ssim_enabled": settings.SSIM_ENABLED,
    }


@router.post("/config")
async def update_config(req: ConfigUpdate):
    """更新配置"""
    if req.phash_threshold is not None:
        settings.PHASH_THRESHOLD = req.phash_threshold
    if req.ssim_threshold is not None:
        settings.SSIM_THRESHOLD = req.ssim_threshold
    if req.scan_concurrency is not None:
        settings.SCAN_CONCURRENCY = req.scan_concurrency
    settings.save()
    return {"status": "updated"}


@router.get("/cache/list")
async def list_cache():
    """列出所有缓存的扫描记录"""
    cache = get_cache_manager()
    return cache.list_cached_dirs()


@router.post("/cache/load")
async def load_cache_result(req: CacheClearRequest):
    """从缓存加载扫描结果到当前会话"""
    global _scan_results, _current_scan_path

    if not req.dir_path:
        raise HTTPException(status_code=400, detail="必须指定 dir_path")

    cache = get_cache_manager()
    record = cache.get_scan_record(req.dir_path)
    if not record:
        raise HTTPException(status_code=404, detail="缓存不存在")

    groups_data = record.get("similarity_groups", [])
    _scan_results = []
    _current_scan_path = record.get("scan_path", req.dir_path)
    for g in groups_data:
        images = []
        for img_data in g.get("images", []):
            images.append(ImageInfo(
                path=img_data["path"],
                filename=img_data["filename"],
                size_bytes=img_data["size_bytes"],
                width=img_data["width"],
                height=img_data["height"],
                format=img_data["format"],
                phash=img_data.get("phash", ""),
                dhash=img_data.get("dhash", ""),
            ))
        _scan_results.append(SimilarGroup(
            group_id=g["group_id"],
            images=images,
            ssim_scores=g.get("ssim_scores", {}),
        ))

    total_groups = len(_scan_results)
    total_images = sum(len(g.images) for g in _scan_results)
    _set_progress("done", total_groups, total_images,
                  f"从缓存加载：发现 {total_groups} 组相似图片，共 {total_images} 张")

    return {
        "status": "loaded",
        "group_count": total_groups,
        "total_images": total_images,
        "scan_path": record.get("scan_path", req.dir_path),
    }


@router.post("/cache/clear")
async def clear_cache(req: CacheClearRequest):
    """清除缓存"""
    cache = get_cache_manager()
    cache.clear_cache(req.dir_path)
    return {"status": "cleared", "dir": req.dir_path if req.dir_path else "all"}


@router.post("/cache/load-config")
async def load_cache_config(req: CacheClearRequest):
    """仅从缓存加载阈值配置，不加载扫描结果"""
    if not req.dir_path:
        raise HTTPException(status_code=400, detail="必须指定 dir_path")

    cache = get_cache_manager()
    record = cache.get_scan_record(req.dir_path)
    if not record:
        raise HTTPException(status_code=404, detail="缓存不存在")

    loaded: dict[str, int | float | str] = {}
    loaded["scan_path"] = record.get("scan_path", req.dir_path)
    phash = record.get("phash_threshold")
    ssim = record.get("ssim_threshold")
    if phash is not None:
        settings.PHASH_THRESHOLD = phash
        loaded["phash_threshold"] = phash
    if ssim is not None:
        settings.SSIM_THRESHOLD = ssim
        loaded["ssim_threshold"] = ssim
    if phash is not None or ssim is not None:
        settings.save()

    return {"status": "loaded", **loaded}


@router.post("/cache/invalidate")
async def invalidate_cache(dir_path: str):
    """使指定目录缓存失效（删除扫描记录，保留哈希）"""
    cache = get_cache_manager()
    cache.invalidate(dir_path)
    return {"status": "invalidated", "dir": dir_path}


# === 目录浏览 ===

BLOCKED_LINUX = frozenset({
    "/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64",
    "/boot", "/dev", "/proc", "/sys", "/run", "/snap",
    "/var", "/root", "/lost+found",
})

BLOCKED_WINDOWS = frozenset({
    "C:\\Windows", "C:\\Program Files", "C:\\Program Files (x86)",
    "C:\\ProgramData",
})


def _is_path_blocked(p: Path) -> bool:
    """检查路径是否在敏感目录中"""
    blocked = BLOCKED_WINDOWS if platform.system() == "Windows" else BLOCKED_LINUX
    for b in blocked:
        try:
            p.relative_to(Path(b).resolve())
            return True
        except ValueError:
            continue
    return False


@router.post("/browse", response_model=BrowseResponse)
async def browse_directory(req: BrowseRequest):
    """浏览服务器目录，仅返回子文件夹"""
    try:
        p = Path(req.path).resolve()
    except Exception:
        raise HTTPException(status_code=400, detail="路径格式无效")

    if not p.exists():
        raise HTTPException(status_code=404, detail="路径不存在")
    if not p.is_dir():
        raise HTTPException(status_code=400, detail="不是目录")
    if _is_path_blocked(p):
        raise HTTPException(status_code=403, detail="禁止访问该目录")

    entries: list[dict] = []
    try:
        for child in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
            if not child.is_dir():
                continue
            if child.name.startswith("."):
                continue
            child_resolved = child.resolve()
            if _is_path_blocked(child_resolved):
                continue
            try:
                stat = child.stat()
                from datetime import datetime, timezone
                modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            except OSError:
                modified = ""
            entries.append({
                "name": child.name,
                "path": str(child_resolved),
                "is_dir": True,
                "modified": modified,
            })
    except PermissionError:
        raise HTTPException(status_code=403, detail="权限不足，无法读取目录")

    parent = str(p.parent) if str(p) != str(p.parent) else None

    return {
        "path": str(p),
        "parent": parent,
        "entries": entries,
    }

