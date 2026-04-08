import logging
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler

_LOGGER_INITIALIZED = False

def setup_logging(log_dir: str | None = None) -> None:
    """
    全局日志：stdout + 可选文件（滚动）
    工业级最低要求：时间、级别、logger名、消息、可追踪。
    """
    global _LOGGER_INITIALIZED
    if _LOGGER_INITIALIZED:
        return

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)

    if log_dir:
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(
            filename=str(Path(log_dir) / "app.log"),
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        fh.setFormatter(fmt)
        root.addHandler(fh)

    _LOGGER_INITIALIZED = True


def get_task_logger(task_log_file: Path) -> logging.Logger:
    """
    每个任务一个日志文件（parse.log / extract.log），便于排错与回溯。
    """
    logger = logging.getLogger(f"task.{task_log_file.stem}.{task_log_file.parent.parent.name}")
    logger.setLevel(logging.INFO)
    logger.propagate = True  # 让它也打到 stdout

    # 防重复 handler
    for h in logger.handlers:
        if isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", "") == str(task_log_file):
            return logger

    task_log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    fh = RotatingFileHandler(
        filename=str(task_log_file),
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    return logger
