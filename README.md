# imgchecker

一个网页应用，用于扫描指定目录中的图片，识别相似度较高的图片组，并在网页上展示供用户选择删除或保留。

## 功能

- **两阶段相似度检测**: pHash/dHash 粗筛 + SSIM 精确验证，可单独关闭 SSIM 以加速
- **智能缓存**: 哈希结果按目录缓存，未修改文件自动跳过；扫描记录支持快速加载
- **目录浏览**: 服务端文件浏览器，选择扫描路径更方便，自动过滤敏感系统目录
- **实时进度**: 轮询或 SSE 流式获取扫描进度（扫描中/哈希计算/SSIM 验证）
- **图片预览**: 缩略图懒加载 + 原图预览弹窗，支持键盘/手势导航，双指/滚轮缩放（1x-4x）
- **批量删除**: 逐组选择或全选，二次确认后删除，自动更新结果
- **分组截断**: 超大组自动截断，避免计算爆炸
- **跨平台**: 支持 Windows / Linux，路径自动适配

## 快速开始

### 1. 安装依赖

**Windows:**
```cmd
install.bat
```

**Linux/macOS:**
```bash
bash install.sh
```

或手动创建虚拟环境并安装：
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 启动服务

```bash
python -m app.main
```

带反向代理前缀启动：
```bash
python -m app.main --root-path /imgchecker --port 9000
```

查看所有启动参数：
```bash
python -m app.main --help
```

### 3. 使用

1. 打开浏览器访问 http://localhost:8000
2. 输入要扫描的目录路径，或点击 📁 按钮浏览选择
3. 调整 pHash 阈值（1-30，值越小要求越严格）
4. 调整 SSIM 阈值（0.50-1.00，值越大要求越严格）
5. 可关闭「SSIM 精确验证」以加速扫描（仅使用 pHash 粗筛）
6. 点击"开始扫描"，等待进度完成
7. 在页面下方查看相似图片组，单击选择/取消，双击预览原图
8. 点击"删除已选"确认删除

## API 端点

### 扫描

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/scan` | 启动扫描（可传入 phash_threshold, ssim_threshold, ssim_enabled） |
| POST | `/api/scan/cancel` | 取消正在进行的扫描 |
| GET | `/api/scan/progress` | 查询扫描进度 |
| GET | `/api/scan/progress/stream` | SSE 流式推送进度 |

### 结果与操作

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/results` | 获取扫描结果 |
| POST | `/api/delete` | 删除指定图片 |

### 图片

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/thumbnail?path=xxx&width=300&height=300` | 获取缩略图（Base64 JSON） |
| GET | `/api/thumbnail-b64?path=<base64>` | 获取缩略图（二进制，路径 URL-safe base64 编码） |
| GET | `/api/image-b64?path=<base64>` | 获取原图（二进制，路径 URL-safe base64 编码） |

### 配置

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/config` | 获取当前配置 |
| POST | `/api/config` | 更新配置 |

### 目录浏览

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/browse` | 浏览服务器目录（仅返回子文件夹，过滤敏感路径） |

### 缓存管理

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/cache/list` | 列出所有缓存的扫描记录 |
| POST | `/api/cache/load` | 从缓存加载扫描结果到当前会话 |
| POST | `/api/cache/load-config` | 仅从缓存加载阈值配置 |
| POST | `/api/cache/clear` | 清除缓存（可指定目录或清空全部） |
| POST | `/api/cache/invalidate` | 使缓存失效（删除扫描记录，保留哈希缓存） |

## 配置

配置优先级：**命令行参数 > config.json > 内置默认值**

### 配置文件

编辑根目录的 `config.json`：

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

### 配置项说明

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| host | string | "0.0.0.0" | 监听地址 |
| port | int | 8000 | 监听端口 |
| root_path | string | "" | 反向代理路径前缀 |
| phash_threshold | int | 10 | pHash 汉明距离阈值（1-30，越小越严格） |
| ssim_threshold | float | 0.90 | SSIM 相似度阈值（0.5-1.0，越大越严格） |
| scan_concurrency | int | 4 | 哈希计算并发数 |
| scan_timeout | int | 600 | 扫描超时（秒） |
| supported_formats | list | [".jpg", ...] | 支持的图片格式 |
| thumbnail_size | [int, int] | [300, 300] | 缩略图尺寸 |
| cache_dir | string | ".cache" | 缓存目录（相对于项目根） |
| max_group_size | int | 10 | 粗筛分组最大图片数（超出截断） |
| ssim_enabled | bool | true | 是否启用 SSIM 精确验证 |

### 命令行参数

```bash
python -m app.main --host 0.0.0.0 --port 8000 --root-path /imgchecker \
                   --phash-threshold 12 --ssim-threshold 0.92 \
                   --scan-concurrency 8
```

查看所有选项：`python -m app.main --help`

### 反向代理部署

nginx 配置示例：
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

## 支持的图片格式

`.jpg`, `.jpeg`, `.png`, `.bmp`, `.webp`, `.tiff`, `.tif`, `.gif`

## 技术栈

- Web 框架：FastAPI + uvicorn
- 相似度算法：pHash/dHash（粗筛）+ SSIM（精验）
- 实时通信：SSE (sse-starlette)
- 前端：原生 HTML/CSS/JS
- 图片处理：Pillow + numpy + scipy

## 项目结构

```
imgchecker/
├── app/
│   ├── main.py            # 应用入口，RootPathMiddleware
│   ├── config.py          # 配置管理（CLI > config.json > 默认）
│   ├── api/
│   │   ├── routes.py      # API 路由
│   │   └── schemas.py     # Pydantic 请求/响应模型
│   ├── scanner/
│   │   ├── walker.py      # 目录遍历
│   │   └── hasher.py      # 感知哈希 + 并查集分组
│   ├── comparator/
│   │   └── ssim.py        # SSIM 精确验证
│   ├── cache/
│   │   └── manager.py     # 缓存管理（哈希 + 扫描记录）
│   └── models/
│       └── image.py       # ImageInfo / SimilarGroup 数据模型
├── static/
│   ├── index.html
│   ├── style.css
│   └── app.js
├── config.json
├── requirements.txt
├── install.sh / install.bat
└── CLAUDE.md
```
