from pathlib import Path
from ..config import settings

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "dist",
    "build",
    ".next",
    ".nuxt",
    "target",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    "storage",
}

IGNORED_FILENAMES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "poetry.lock",
    "Pipfile.lock",
    "Cargo.lock",
    "composer.lock",
    "Gemfile.lock",
    ".DS_Store",
}

IGNORED_EXTENSIONS = {
    # Binaries, archives, media, fonts, compiled objects
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".svg",
    ".mp4",
    ".mp3",
    ".wav",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".class",
    ".jar",
    ".pyc",
    ".pyo",
    ".db",
    ".sqlite",
    ".sqlite3",
}


def is_minified_file(file_path: Path) -> bool:
    name_lower = file_path.name.lower()
    return name_lower.endswith(".min.js") or name_lower.endswith(".min.css") or name_lower.endswith(".bundle.js")


def is_binary_content(raw_bytes: bytes) -> bool:
    return b"\x00" in raw_bytes[:4096]


def should_skip_path(rel_path: Path) -> bool:
    for part in rel_path.parts:
        if part in IGNORED_DIRS:
            return True

    if rel_path.name in IGNORED_FILENAMES:
        return True

    if rel_path.suffix.lower() in IGNORED_EXTENSIONS:
        return True

    if is_minified_file(rel_path):
        return True

    return False


def collect_indexable_files(repo_root: Path) -> list[Path]:
    """Returns relative paths of eligible source/config/doc files within size & count limits."""
    selected: list[Path] = []

    for abs_path in sorted(repo_root.rglob("*")):
        if not abs_path.is_file():
            continue

        rel_path = abs_path.relative_to(repo_root)
        if should_skip_path(rel_path):
            continue

        try:
            size = abs_path.stat().st_size
            if size == 0 or size > settings.MAX_FILE_SIZE_BYTES:
                continue

            raw_bytes = abs_path.read_bytes()
            if is_binary_content(raw_bytes):
                continue
        except OSError:
            continue

        selected.append(rel_path)
        if len(selected) >= settings.MAX_FILES_PER_REPO:
            break

    return selected


def safe_read_text(file_path: Path) -> str | None:
    try:
        if not file_path.is_file():
            return None
        if file_path.stat().st_size > settings.MAX_FILE_SIZE_BYTES:
            return None
        raw = file_path.read_bytes()
        if is_binary_content(raw):
            return None
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return None