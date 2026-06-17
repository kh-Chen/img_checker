#!/bin/bash
# imgchecker 进程管理脚本（Linux）
#
# 用法:
#   ./imgchecker.sh start   [应用参数...]   启动服务（后台运行）
#   ./imgchecker.sh stop                    停止服务
#   ./imgchecker.sh restart [应用参数...]   重启服务
#   ./imgchecker.sh status                  查看运行状态
#   ./imgchecker.sh logs                    查看日志（tail -f）
#
# 环境变量:
#   IMGCHK_EXTRA_ARGS   追加到启动命令的默认参数（如 --root-path /imgchecker）
#
# 示例:
#   ./imgchecker.sh start
#   ./imgchecker.sh start --root-path /imgchecker --port 9000
#   IMGCHK_EXTRA_ARGS="--root-path /imgchecker" ./imgchecker.sh start

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

APP_NAME="imgchecker"
RUN_DIR="$SCRIPT_DIR/.run"
PID_FILE="$RUN_DIR/${APP_NAME}.pid"
LOG_FILE="$RUN_DIR/${APP_NAME}.log"
RUNTIME_FILE="$RUN_DIR/${APP_NAME}.runtime"
VENV_DIR="$SCRIPT_DIR/.venv"
STOP_TIMEOUT=15

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

die() {
    log "错误: $*"
    exit 1
}

ensure_run_dir() {
    mkdir -p "$RUN_DIR"
}

resolve_python() {
    if [ -x "$VENV_DIR/bin/python" ]; then
        echo "$VENV_DIR/bin/python"
        return
    fi
    if command -v python3 &>/dev/null; then
        command -v python3
        return
    fi
    if command -v python &>/dev/null; then
        command -v python
        return
    fi
    die "未找到 Python，请先运行 bash install.sh"
}

read_config_port() {
    local py
    py="$(resolve_python)"
    "$py" -c "
import json
from pathlib import Path
cfg = Path('config.json')
if cfg.exists():
    print(json.load(cfg.open(encoding='utf-8')).get('port', 8000))
else:
    print(8000)
" 2>/dev/null || echo 8000
}

get_effective_port() {
    local pid port

    port="$(read_runtime_value port || true)"
    if [ -n "$port" ]; then
        echo "$port"
        return
    fi

    pid="$(get_pid 2>/dev/null || true)"
    port="$(read_cmdline_arg "$pid" "port" || true)"
    if [ -n "$port" ]; then
        echo "$port"
        return
    fi
    read_config_port
}

read_config_root_path() {
    local py
    py="$(resolve_python)"
    "$py" -c "
import json
from pathlib import Path
cfg = Path('config.json')
if cfg.exists():
    print(json.load(cfg.open(encoding='utf-8')).get('root_path', '') or '')
else:
    print('')
" 2>/dev/null || echo ""
}

get_effective_root_path() {
    local pid root_path

    root_path="$(read_runtime_value root_path || true)"
    if [ -n "$root_path" ]; then
        printf '%s' "$root_path"
        return
    fi

    pid="$(get_pid 2>/dev/null || true)"
    root_path="$(read_cmdline_arg "$pid" "root-path" || true)"
    if [ -n "$root_path" ]; then
        printf '%s' "$root_path"
        return
    fi
    read_config_root_path
}

read_cmdline_arg() {
    local pid="$1"
    local opt_name="$2"
    local cmdline value

    if [ -z "$pid" ] || [ ! -r "/proc/$pid/cmdline" ]; then
        return 1
    fi
    cmdline="$(tr '\0' ' ' <"/proc/$pid/cmdline")"
    value="$(printf '%s' "$cmdline" | sed -n "s/.*--${opt_name}[= ]\\([^ ]*\\).*/\\1/p")"
    if [ -n "$value" ]; then
        printf '%s' "$value"
        return 0
    fi
    return 1
}

read_config_host() {
    local py
    py="$(resolve_python)"
    "$py" -c "
import json
from pathlib import Path
cfg = Path('config.json')
if cfg.exists():
    print(json.load(cfg.open(encoding='utf-8')).get('host', '127.0.0.1'))
else:
    print('127.0.0.1')
" 2>/dev/null || echo "127.0.0.1"
}

build_app_url() {
    local host port root_path
    host="$(read_config_host)"
    if [ "$host" = "0.0.0.0" ] || [ "$host" = "::" ]; then
        host="127.0.0.1"
    fi
    port="$(get_effective_port)"
    root_path="$(get_effective_root_path)"
    root_path="${root_path%/}"
    if [ -n "$root_path" ]; then
        printf 'http://%s:%s%s/' "$host" "$port" "$root_path"
    else
        printf 'http://%s:%s/' "$host" "$port"
    fi
}

read_launch_arg() {
    local name="$1"
    shift
    local arg prev=""

    for arg in "$@"; do
        if [ "$prev" = "--$name" ]; then
            printf '%s' "$arg"
            return 0
        fi
        case "$arg" in
            --"$name"=*)
                printf '%s' "${arg#*=}"
                return 0
                ;;
        esac
        prev="$arg"
    done
    return 1
}

read_runtime_value() {
    local key="$1"
    local line
    if [ ! -f "$RUNTIME_FILE" ]; then
        return 1
    fi
    line="$(grep -m1 "^${key}=" "$RUNTIME_FILE" 2>/dev/null || true)"
    if [ -n "$line" ]; then
        printf '%s' "${line#*=}"
        return 0
    fi
    return 1
}

write_runtime_config() {
    local -a args=("$@")
    local port root_path

    port="$(read_launch_arg port "${args[@]}" || true)"
    root_path="$(read_launch_arg root-path "${args[@]}" || true)"
    if [ -z "$port" ]; then
        port="$(read_config_port)"
    fi
    if [ -z "$root_path" ]; then
        root_path="$(read_config_root_path)"
    fi

    ensure_run_dir
    {
        echo "port=${port}"
        echo "root_path=${root_path}"
    } >"$RUNTIME_FILE"
}

is_running() {
    local pid
    if [ ! -f "$PID_FILE" ]; then
        return 1
    fi
    pid="$(cat "$PID_FILE")"
    if [ -z "$pid" ]; then
        return 1
    fi
    kill -0 "$pid" 2>/dev/null
}

get_pid() {
    if [ -f "$PID_FILE" ]; then
        cat "$PID_FILE"
    fi
}

cleanup_stale_pid() {
    if [ -f "$PID_FILE" ] && ! is_running; then
        rm -f "$PID_FILE"
    fi
}

launch_daemon() {
    local py="$1"
    shift
    local -a extra_args=("$@")

    nohup "$py" -m app.main "${extra_args[@]}" >>"$LOG_FILE" 2>&1 </dev/null &
    LAUNCH_PID=$!
}

start_app() {
    local py pid extra_args

    cleanup_stale_pid

    if is_running; then
        log "${APP_NAME} 已在运行 (PID: $(get_pid))"
        return 0
    fi

    py="$(resolve_python)"
    ensure_run_dir

    extra_args=(--no-reload)
    if [ -n "${IMGCHK_EXTRA_ARGS:-}" ]; then
        # shellcheck disable=SC2206
        extra_args+=($IMGCHK_EXTRA_ARGS)
    fi
    if [ "$#" -gt 0 ]; then
        extra_args+=("$@")
    fi

    log "启动 ${APP_NAME}..."
    log "命令: $py -m app.main ${extra_args[*]}"
    log "日志: $LOG_FILE"

    write_runtime_config "${extra_args[@]}"

    launch_daemon "$py" "${extra_args[@]}"
    pid=$LAUNCH_PID
    disown "$pid" 2>/dev/null || disown 2>/dev/null || true
    echo "$pid" >"$PID_FILE"

    sleep 1
    if ! kill -0 "$pid" 2>/dev/null; then
        rm -f "$PID_FILE"
        die "启动失败，请查看日志: $LOG_FILE"
    fi

    log "${APP_NAME} 启动成功 (PID: $pid, 地址: $(build_app_url))"
}

stop_app() {
    local pid waited

    cleanup_stale_pid

    if ! is_running; then
        log "${APP_NAME} 未在运行"
        rm -f "$PID_FILE"
        return 0
    fi

    pid="$(get_pid)"
    log "停止 ${APP_NAME} (PID: $pid)..."

    kill -TERM "$pid" 2>/dev/null || true

    waited=0
    while kill -0 "$pid" 2>/dev/null; do
        if [ "$waited" -ge "$STOP_TIMEOUT" ]; then
            log "等待超时，强制结束进程..."
            kill -KILL "$pid" 2>/dev/null || true
            break
        fi
        sleep 1
        waited=$((waited + 1))
    done

    rm -f "$PID_FILE"
    rm -f "$RUNTIME_FILE"
    log "${APP_NAME} 已停止"
}

restart_app() {
    stop_app
    start_app "$@"
}

show_status() {
    local pid

    cleanup_stale_pid

    if is_running; then
        pid="$(get_pid)"
        echo "${APP_NAME}: 运行中"
        echo "  PID:  $pid"
        echo "  地址: $(build_app_url)"
        echo "  日志: $LOG_FILE"
    else
        echo "${APP_NAME}: 未运行"
        echo "  配置端口: $(read_config_port)"
        echo "  日志: $LOG_FILE"
    fi
}

show_logs() {
    ensure_run_dir
    if [ ! -f "$LOG_FILE" ]; then
        touch "$LOG_FILE"
    fi
    if command -v tail &>/dev/null; then
        tail -n 100 -f "$LOG_FILE"
    else
        cat "$LOG_FILE"
    fi
}

usage() {
    cat <<EOF
用法: $0 {start|stop|restart|status|logs} [应用参数...]

  start    后台启动服务（默认 --no-reload）
  stop     停止服务（先 SIGTERM，超时后 SIGKILL）
  restart  重启服务
  status   查看运行状态
  logs     跟踪日志输出

应用参数会传给 python -m app.main，例如:
  $0 start --root-path /imgchecker --port 9000

也可通过环境变量设置默认参数:
  IMGCHK_EXTRA_ARGS="--root-path /imgchecker" $0 start
EOF
}

main() {
    local cmd

    if [ "$#" -lt 1 ]; then
        usage
        exit 1
    fi

    cmd="$1"
    shift

    case "$cmd" in
        start)
            start_app "$@"
            ;;
        stop)
            stop_app
            ;;
        restart)
            restart_app "$@"
            ;;
        status)
            show_status
            ;;
        logs)
            show_logs
            ;;
        -h|--help|help)
            usage
            ;;
        *)
            usage
            exit 1
            ;;
    esac
}

main "$@"
