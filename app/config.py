"""imgchecker 配置管理

配置优先级：命令行参数 > 配置文件 > 内置默认值
"""

import argparse
import json
import sys
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_ROOT / "config.json"

# 内置默认值
_DEFAULTS = {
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
    "max_group_size": 10,  # 粗筛分组最大图片数，超出则截断
    "ssim_enabled": True,  # SSIM 精确验证开关
}


def _load_config_file() -> dict:
    """从 config.json 加载配置"""
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"警告: 配置文件 {CONFIG_FILE} 读取失败: {e}", file=sys.stderr)
    return {}


def _parse_args() -> dict:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description="imgchecker - 图片相似度检查工具")
    parser.add_argument("--host", type=str, help="监听地址")
    parser.add_argument("--port", type=int, help="监听端口")
    parser.add_argument("--root-path", type=str, help="反向代理路径前缀，如 /imgchecker")
    parser.add_argument("--phash-threshold", type=int, help="pHash 汉明距离阈值")
    parser.add_argument("--ssim-threshold", type=float, help="SSIM 相似度阈值")
    parser.add_argument("--scan-concurrency", type=int, help="哈希计算并发数")
    parser.add_argument("--config", type=str, help="指定配置文件路径")
    # uvicorn reload 参数
    parser.add_argument("--reload", action="store_true", help="启用热重载")
    parser.add_argument("--no-reload", action="store_true", help="禁用热重载")
    args, _ = parser.parse_known_args()

    result = {}
    mapping = {
        "host": args.host,
        "port": args.port,
        "root_path": args.root_path,
        "phash_threshold": args.phash_threshold,
        "ssim_threshold": args.ssim_threshold,
        "scan_concurrency": args.scan_concurrency,
    }
    for key, value in mapping.items():
        if value is not None:
            result[key] = value

    if args.config:
        result["_config_file"] = args.config
    if args.reload:
        result["_reload"] = True
    if args.no_reload:
        result["_reload"] = False

    return result


class Settings:
    """应用配置，合并后的最终配置"""

    def __init__(self):
        # 1. 内置默认值
        for key, value in _DEFAULTS.items():
            if key == "supported_formats":
                setattr(self, "SUPPORTED_FORMATS", set(value))
            elif key == "thumbnail_size":
                setattr(self, "THUMBNAIL_SIZE", tuple(value))
            elif key == "cache_dir":
                # cache_dir 相对于项目根目录
                setattr(self, "CACHE_DIR", str(PROJECT_ROOT / value))
            else:
                setattr(self, key.upper(), value)

        self._reload = True  # 默认启用

        # 2. 配置文件
        cli_args = _parse_args()
        config_path = Path(cli_args.pop("_config_file", None)) if cli_args.get("_config_file") else CONFIG_FILE
        if "config" in cli_args:
            cli_args.pop("config")

        if config_path.exists():
            try:
                with open(config_path, encoding="utf-8") as f:
                    file_cfg = json.load(f)
                self._apply(file_cfg)
            except (json.JSONDecodeError, OSError) as e:
                print(f"警告: 配置文件 {config_path} 读取失败: {e}", file=sys.stderr)

        # 3. 命令行参数（最高优先级）
        reload_val = cli_args.pop("_reload", None)
        if reload_val is not None:
            self._reload = reload_val
        self._apply(cli_args)

    def _apply(self, cfg: dict):
        """将字典中的配置应用到 Settings 实例"""
        key_map = {
            "host": "HOST",
            "port": "PORT",
            "root_path": "ROOT_PATH",
            "phash_threshold": "PHASH_THRESHOLD",
            "ssim_threshold": "SSIM_THRESHOLD",
            "scan_concurrency": "SCAN_CONCURRENCY",
            "scan_timeout": "SCAN_TIMEOUT",
            "supported_formats": "SUPPORTED_FORMATS",
            "thumbnail_size": "THUMBNAIL_SIZE",
            "cache_dir": "CACHE_DIR",
            "max_group_size": "MAX_GROUP_SIZE",
            "ssim_enabled": "SSIM_ENABLED",
        }
        for key, attr in key_map.items():
            if key in cfg:
                value = cfg[key]
                if attr == "SUPPORTED_FORMATS":
                    value = set(value)
                elif attr == "THUMBNAIL_SIZE":
                    value = tuple(value)
                elif attr == "CACHE_DIR":
                    value = str(PROJECT_ROOT / value) if not Path(value).is_absolute() else value
                setattr(self, attr, value)

    def to_dict(self) -> dict:
        """导出当前配置为字典"""
        return {
            "host": self.HOST,
            "port": self.PORT,
            "root_path": self.ROOT_PATH,
            "phash_threshold": self.PHASH_THRESHOLD,
            "ssim_threshold": self.SSIM_THRESHOLD,
            "scan_concurrency": self.SCAN_CONCURRENCY,
            "scan_timeout": self.SCAN_TIMEOUT,
            "supported_formats": sorted(self.SUPPORTED_FORMATS),
            "thumbnail_size": list(self.THUMBNAIL_SIZE),
            "cache_dir": self.CACHE_DIR,
            "max_group_size": self.MAX_GROUP_SIZE,
            "ssim_enabled": self.SSIM_ENABLED,
        }

    def save(self):
        """将当前配置持久化到 config.json"""
        cfg = self.to_dict()
        # cache_dir 存为相对路径（与配置文件格式一致）
        try:
            cfg["cache_dir"] = str(Path(cfg["cache_dir"]).relative_to(PROJECT_ROOT))
        except ValueError:
            pass
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=4, ensure_ascii=False)
        except OSError as e:
            print(f"警告: 配置文件 {CONFIG_FILE} 写入失败: {e}", file=sys.stderr)


settings = Settings()
