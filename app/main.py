"""FastAPI 应用主入口"""

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


class NoCacheStaticFiles(StaticFiles):
    """禁止浏览器缓存的静态文件服务"""

    async def __call__(self, scope, receive, send):
        async def send_with_no_cache(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"cache-control", b"no-cache, no-store, must-revalidate"))
                headers.append((b"pragma", b"no-cache"))
                headers.append((b"expires", b"0"))
                message = dict(message)
                message["headers"] = headers
            await send(message)
        await super().__call__(scope, receive, send_with_no_cache)

from app.api.routes import router
from app.config import settings

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 确保缓存目录存在
Path(settings.CACHE_DIR).mkdir(parents=True, exist_ok=True)


class RootPathMiddleware:
    """ASGI 中间件：当设置了 root_path 时，剥离请求路径中的前缀"""

    def __init__(self, app, root_path: str):
        self.app = app
        self.root_path = root_path.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if self.root_path and path.startswith(self.root_path):
                new_path = path[len(self.root_path):] or "/"
                scope = dict(scope)
                scope["path"] = new_path
                scope["raw_path"] = new_path.encode("utf-8")
                scope["root_path"] = self.root_path
        await self.app(scope, receive, send)


app = FastAPI(
    title="imgchecker",
    description="图片相似度检查工具",
)

# 挂载 API 路由
app.include_router(router, prefix="/api")

# 挂载静态文件
static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/", NoCacheStaticFiles(directory=str(static_dir), html=True), name="static")
else:
    logger.warning(f"静态目录不存在: {static_dir}")


@app.get("/health")
async def health():
    return {"status": "ok"}


# 如果有 ROOT_PATH，包裹 ASGI 中间件
if settings.ROOT_PATH:
    app = RootPathMiddleware(app, settings.ROOT_PATH)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=getattr(settings, "_reload", True),
        workers=1,
    )
