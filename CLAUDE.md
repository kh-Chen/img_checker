# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

imgchecker 是一个网页应用，用于扫描指定路径中的图片，识别相似度较高的图片组，并在网页上展示供用户选择删除或保留。支持 Windows 和 Linux。

## 技术栈

- **后端**: Python 3.14 + FastAPI + uvicorn
- **前端**: 原生 HTML/CSS/JS（由 FastAPI 静态文件服务）
- **图片相似度**: 混合方案 — pHash/dHash 粗筛，SSIM 精确验证（可开关）
- **图片处理**: Pillow + numpy + scipy
- **实时通信**: SSE (Server-Sent Events) 进度推送
- **跨平台路径**: pathlib

## 开发命令

```bash
# 激活虚拟环境
# Windows:
.venv\Scripts\activate
# Linux:
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 启动开发服务器
python -m app.main

# 启动生产服务器（带反向代理前缀）
python -m app.main --root-path /imgchecker --no-reload

# 查看所有启动参数
python -m app.main --help
```

## 架构

```
imgchecker/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI 应用入口，RootPathMiddleware，挂载路由与静态文件
│   ├── config.py            # 配置管理（config.json + CLI 参数，优先级：CLI > config.json > 默认）
│   ├── api/
│   │   ├── __init__.py
│   │   ├── routes.py        # API 路由定义
│   │   └── schemas.py       # Pydantic 请求/响应模型（所有 API 模型统一定义）
│   ├── scanner/
│   │   ├── __init__.py
│   │   ├── walker.py        # 目录遍历，收集图片文件路径（跨平台）
│   │   └── hasher.py        # 感知哈希计算（pHash/dHash），并查集粗筛分组
│   ├── comparator/
│   │   ├── __init__.py
│   │   └── ssim.py          # SSIM 精确验证，对粗筛结果二次确认
│   ├── cache/
│   │   ├── __init__.py
│   │   └── manager.py       # 缓存管理（哈希缓存 + 扫描记录，按目录隔离）
│   └── models/
│       ├── __init__.py
│       └── image.py         # ImageInfo / SimilarGroup 数据模型
├── static/                  # 前端静态文件
│   ├── index.html
│   ├── style.css
│   └── app.js               # BASE_PATH 自动检测路径前缀
├── config.json              # 配置文件
├── install.bat              # Windows 一键安装
├── install.sh               # Linux 一键安装
├── requirements.txt
└── README.md
```

### 核心流程

1. **扫描**: 用户输入路径 → `walker.py` 递归遍历目录，收集支持的图片文件（jpg/png/bmp/webp等）
2. **哈希**: `hasher.py` 对每张图计算感知哈希（pHash/dHash），带缓存机制跳过未修改文件
3. **粗筛**: 并查集按汉明距离分组（阈值可配），超限组自动截断
4. **精验**: `ssim.py` 对粗筛分组内的图片对计算 SSIM（可通过 ssim_enabled 开关关闭），过滤假阳性
5. **展示**: 前端展示相似图片组（缩略图 + 文件名/尺寸/路径），用户逐组选择删除或保留
6. **执行**: 用户确认后，后端执行文件删除操作，自动更新结果和缓存

### 缓存机制

- **哈希缓存**: 按目录存储在 `.cache/hashes/` 下，以目录 MD5 前16位为文件名；重新扫描时，mtime 和 size 未变的文件直接复用缓存
- **子目录合并**: 扫描父目录时自动合并子目录已有的哈希缓存，避免重复计算
- **扫描记录**: 存储在 `.cache/scans/` 下，包含相似组结果、阈值配置和时间戳，支持从缓存快速加载历史结果

### API 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/scan` | 启动扫描 |
| POST | `/api/scan/cancel` | 取消扫描 |
| GET | `/api/scan/progress` | 查询扫描进度 |
| GET | `/api/scan/progress/stream` | SSE 流式推送进度 |
| GET | `/api/results` | 获取扫描结果 |
| POST | `/api/delete` | 删除图片 |
| GET | `/api/thumbnail` | 获取缩略图（Base64 JSON） |
| GET | `/api/thumbnail-b64` | 获取缩略图（二进制，路径 base64 编码） |
| GET | `/api/image-b64` | 获取原图（二进制，路径 base64 编码） |
| GET/POST | `/api/config` | 读取/更新配置 |
| POST | `/api/browse` | 浏览服务器目录 |
| GET | `/api/cache/list` | 列出缓存记录 |
| POST | `/api/cache/load` | 从缓存加载扫描结果 |
| POST | `/api/cache/load-config` | 仅从缓存加载阈值配置 |
| POST | `/api/cache/clear` | 清除缓存 |
| POST | `/api/cache/invalidate` | 使缓存失效（删记录保留哈希） |

### 关键设计决策

- **两阶段相似度检测**: pHash 计算快（O(n)哈希 + O(n²)汉明距离比较），用于缩小候选集；SSIM 精确但慢，仅对候选集内图片对计算
- **SSIM 开关**: `ssim_enabled` 控制是否执行 SSIM 精确验证；关闭后仅使用 pHash 粗筛，速度更快但可能有误判
- **分组截断**: `max_group_size` 限制粗筛分组最大图片数，避免 SSIM 计算爆炸（n² 对比对）
- **RootPathMiddleware**: 当 `root_path` 非空时，ASGI 中间件在路由前剥离请求路径前缀（如 `/imgchecker/api/scan` → `/api/scan`），使路由定义无需感知前缀
- **前端路径自适应**: `app.js` 中的 `BASE_PATH` 从 `window.location.pathname` 自动推导前缀，所有 API 请求和缩略图 URL 均拼接此前缀
- **进度推送双模式**: 前端通过轮询 `/api/scan/progress` 或 SSE 流 `/api/scan/progress/stream` 获取进度
- **目录浏览安全**: 服务端文件浏览器过滤敏感系统目录（Windows: C:\Windows, Program Files 等；Linux: /etc, /usr, /proc 等）
- **缓存分层**: 哈希缓存按目录隔离，支持子目录合并；扫描记录保留最新版和时间戳版本
- **文件删除安全**: 删除操作需要用户二次确认弹窗（CSS `.modal.active` 控制显隐），后端记录操作日志，删除后自动更新结果和缓存
- **图片预览缩放**: 双击打开大图后，支持双指缩放（触屏）和滚轮缩放（桌面），缩放范围 1x-4x，以屏幕中心为原点，图片可平移浏览
- **缩略图路径编码**: 图片路径通过 URL-safe base64 编码传递，避免特殊字符和中文路径问题

## 配置

配置优先级：**命令行参数 > config.json > 内置默认值**

### config.json（项目根目录）

```json
{
    "host": "0.0.0.0",
    "port": 8000,
    "root_path": "",
    "phash_threshold": 10,
    "ssim_threshold": 0.90,
    "scan_concurrency": 4,
    "scan_timeout": 600,
    "supported_formats": [".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tiff", ".tif", ".gif"],
    "thumbnail_size": [300, 300],
    "cache_dir": ".cache",
    "max_group_size": 10,
    "ssim_enabled": true
}
```

### 命令行参数

```bash
python -m app.main --host 0.0.0.0 --port 8000 --root-path /imgchecker \
                   --phash-threshold 12 --ssim-threshold 0.92 --no-reload
```

所有选项：`python -m app.main --help`

### 反向代理部署

nginx 保留前缀转发，应用内 `RootPathMiddleware` 自动剥离：

```nginx
location /imgchecker/ {
    proxy_pass http://127.0.0.1:8000/imgchecker/;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

启动命令：
```bash
python -m app.main --root-path /imgchecker --no-reload
```

前端通过 `BASE_PATH` 自动检测路径前缀，无需额外配置。
