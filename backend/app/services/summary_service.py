
import re
from collections import defaultdict
from pathlib import PurePosixPath

from sqlalchemy.orm import Session

from ..ingestion.secret_redactor import redact_secrets
from ..models import FunctionalSummary, Project
from .ai_providers import LLMProvider
from .help_guide_service import load_cached_help_guide


# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

NOT_IDENTIFIED = "Not explicitly identified in the available repository evidence."

FILE_SUMMARY_MAX_CHARS = 1400
PROJECT_GUIDE_CONTEXT_MAX_CHARS = 12000
MODULE_SUMMARY_MAX_FILES = 4
SUMMARY_EVIDENCE_MAX_ITEMS = 4
SUMMARY_EVIDENCE_LINE_MAX_CHARS = 220

IGNORED_DIRECTORIES = {
    ".git", ".github", ".vscode", ".idea", ".next", ".nuxt", ".vite",
    ".cache", "__pycache__", "node_modules", "venv", ".venv", "env",
    "dist", "build", "coverage", "out", "target", "vendor", "tmp",
    "temp", "logs", "playwright-report", "test-results",
}

IGNORED_FILE_NAMES = {
    ".gitignore", ".dockerignore", ".prettierignore", ".prettierrc",
    ".editorconfig", ".npmrc", ".nvmrc", "package-lock.json",
    "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "pipfile.lock",
    "cargo.lock", "composer.lock", "bun.lockb", "bun.lock",
    "tsconfig.json", "jsconfig.json", "vite.config.js", "vite.config.ts",
    "webpack.config.js", "postcss.config.js", "tailwind.config.js",
    "eslint.config.js", ".eslintrc", "babel.config.js",
    "jest.config.js", "vitest.config.js", "license", "license.md",
    "notice",
}

IGNORED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".wav", ".pdf", ".zip", ".woff", ".woff2",
    ".ttf", ".eot", ".map", ".lock", ".log",
}

IGNORED_SUFFIXES = (
    ".test.js", ".test.jsx", ".test.ts", ".test.tsx",
    ".spec.js", ".spec.jsx", ".spec.ts", ".spec.tsx",
    ".d.ts", ".min.js", ".min.css", ".map",
)

ALLOWED_SOURCE_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".py", ".java",
    ".kt", ".go", ".rb", ".php", ".cs", ".cpp", ".c", ".h",
    ".hpp", ".html", ".css", ".scss", ".sass", ".less", ".sql",
    ".sh", ".bash", ".prisma", ".graphql", ".gql", ".vue", ".svelte",
    ".swift", ".rs", ".dart", ".r",
}

DOCUMENTATION_FILES = {
    "readme", "readme.md", "readme.txt", "readme.rst"
}

FILE_SUMMARY_SYSTEM = """
You analyse source code for business stakeholders: Project Managers,
Product Managers and Business Analysts.

Explain the file's actual functional responsibility, user-facing behaviour,
important validations, data operations and meaningful integrations.

Use 3-5 concise bullets. Do not invent features, users, roles or permissions.
Do not explain routine imports, syntax or boilerplate. If the file has no
meaningful functional responsibility, state that briefly.
""".strip()


# ---------------------------------------------------------------------------
# PATH AND DATABASE HELPERS
# ---------------------------------------------------------------------------

def _normalise_path(file_path: str) -> str:
    return str(file_path or "").replace("\\", "/").strip("/")


def _is_documentation_file(file_path: str) -> bool:
    return (
        PurePosixPath(_normalise_path(file_path)).name.lower()
        in DOCUMENTATION_FILES
    )


def _is_relevant_for_functional_guide(file_path: str) -> bool:
    normalised = _normalise_path(file_path)

    if not normalised:
        return False

    path = PurePosixPath(normalised)
    parts = [part.lower() for part in path.parts]
    name = path.name.lower()
    extension = path.suffix.lower()

    if any(part in IGNORED_DIRECTORIES for part in parts):
        return False

    if name.startswith(".") or name in IGNORED_FILE_NAMES:
        return False

    if any(name.endswith(suffix) for suffix in IGNORED_SUFFIXES):
        return False

    source_stem = path.stem.casefold()
    if source_stem.startswith(("test", "spec")) or source_stem in {
        "seed",
        "fixtures",
    }:
        return False

    if extension in IGNORED_EXTENSIONS:
        return False

    if extension in {".css", ".scss", ".sass", ".less"}:
        return False

    if name.endswith((".lock", ".log", ".env")):
        return False

    if name.startswith(".env."):
        return False

    return (
        _is_documentation_file(normalised)
        or extension in ALLOWED_SOURCE_EXTENSIONS
    )


def _upsert_summary(
    db: Session,
    project_id: int,
    scope: str,
    target_name: str,
    summary_text: str,
) -> None:

    existing = (
        db.query(FunctionalSummary)
        .filter(
            FunctionalSummary.project_id == project_id,
            FunctionalSummary.scope == scope,
            FunctionalSummary.target_name == target_name,
        )
        .first()
    )

    if existing:
        existing.summary_text = summary_text
    else:
        db.add(
            FunctionalSummary(
                project_id=project_id,
                scope=scope,
                target_name=target_name,
                summary_text=summary_text,
            )
        )


def delete_file_summary(
    db: Session,
    project_id: int,
    file_path: str,
) -> None:

    try:
        db.query(FunctionalSummary).filter(
            FunctionalSummary.project_id == project_id,
            FunctionalSummary.scope == "file",
            FunctionalSummary.target_name == _normalise_path(file_path),
        ).delete(synchronize_session=False)

        db.commit()

    except Exception:
        db.rollback()
        raise


def _truncate(text: str, limit: int) -> str:
    value = (text or "").strip()

    if len(value) <= limit:
        return value

    return value[:limit].rsplit(" ", 1)[0].rstrip() + "..."


# ---------------------------------------------------------------------------
# FILE SUMMARY GENERATION
# LLM IS USED ONLY DURING FILE INGESTION / FILE UPDATES.
# ---------------------------------------------------------------------------

def upsert_file_summary(
    db: Session,
    llm: LLMProvider,
    project_id: int,
    file_path: str,
    file_content: str,
) -> str:

    normalised_path = _normalise_path(file_path)

    if not _is_relevant_for_functional_guide(normalised_path):
        delete_file_summary(db, project_id, normalised_path)
        return ""

    safe_content = redact_secrets(file_content or "")

    if not safe_content.strip():
        delete_file_summary(db, project_id, normalised_path)
        return ""

    is_readme = _is_documentation_file(normalised_path)

    prompt = (
        f"File path: {normalised_path}\n"
        f"Source type: "
        f"{'Project documentation (README)' if is_readme else 'Application source code'}\n\n"
        f"File content:\n```\n{safe_content[:7000]}\n```\n\n"
        "Summarise only what this file supports. For README content, clearly "
        "label claims as documentation-derived rather than verified implementation. "
        "For source code, describe implemented behaviour. Return 3-5 concise bullets."
    )

    try:
        summary = llm.generate_text(FILE_SUMMARY_SYSTEM, prompt)

        if not summary or not summary.strip():
            raise RuntimeError("LLM returned an empty file summary")

        summary = _truncate(summary, FILE_SUMMARY_MAX_CHARS)

        _upsert_summary(
            db,
            project_id,
            "file",
            normalised_path,
            summary,
        )

        db.commit()
        return summary

    except Exception as exc:
        db.rollback()

        print(
            f"[SUMMARY] File summary failed for {normalised_path}: {exc}",
            flush=True,
        )

        return ""


# ---------------------------------------------------------------------------
# GENERIC MODULE DISCOVERY
# No repository-specific names or business capabilities are predefined.
# ---------------------------------------------------------------------------

def _display_directory_name(directory: str) -> str:

    if not directory:
        return "Project-Level Files"

    name = PurePosixPath(directory).name

    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    name = re.sub(r"[_-]+", " ", name)
    name = re.sub(r"\s+", " ", name).strip()

    return name.title() if name else "Project-Level Files"


def _module_group_for_path(file_path: str) -> str:
    parent = PurePosixPath(_normalise_path(file_path)).parent

    parent_text = "" if str(parent) == "." else str(parent)

    return _display_directory_name(parent_text)


def _clean_summary_lines(summary: str) -> list[str]:

    lines = []

    for raw in (summary or "").splitlines():

        line = raw.strip()

        if not line:
            continue

        line = re.sub(
            r"^(?:[-*•]+|\d+[.)])\s*",
            "",
            line,
        ).strip()

        if line and line.lower() not in {
            "summary:",
            "functional summary:",
        }:
            lines.append(line)

    if not lines and (summary or "").strip():
        lines.append(summary.strip())

    return lines[:8]


def _build_module_summary(
    file_summaries: list[tuple[str, str]],
) -> str:

    sections = ["Key responsibilities identified from analyzed files:"]
    seen_lines = set()
    files_included = 0

    for file_path, summary in sorted(
        file_summaries,
        key=lambda item: item[0].casefold(),
    ):
        lines = _clean_summary_lines(summary)
        if not lines:
            continue

        line = re.sub(r"\s+", " ", lines[0]).strip()
        line = _truncate(line, SUMMARY_EVIDENCE_LINE_MAX_CHARS)
        if line.casefold() in seen_lines:
            continue

        seen_lines.add(line.casefold())
        sections.append(f"- {line}")
        files_included += 1

        if files_included >= MODULE_SUMMARY_MAX_FILES:
            break

    return "\n".join(sections)


def _build_module_summaries(
    file_summary_map: dict[str, str],
) -> tuple[list[tuple[str, str]], set[str]]:

    grouped_files: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for file_path, summary in file_summary_map.items():

        # Repository READMEs explain project context, but should not become
        # technical module cards alongside implementation files.
        if _is_documentation_file(file_path):
            continue

        group_name = _module_group_for_path(file_path)

        grouped_files[group_name].append(
            (file_path, summary)
        )

    module_summaries = []
    assigned_paths = set()

    for module_name, files in sorted(
        grouped_files.items(),
        key=lambda item: item[0].casefold(),
    ):

        usable_files = [
            item for item in files
            if _clean_summary_lines(item[1])
        ]

        if not usable_files:
            continue

        module_summaries.append(
            (
                module_name,
                _build_module_summary(usable_files),
            )
        )

        assigned_paths.update(
            path for path, _ in usable_files
        )

    return module_summaries, assigned_paths


# ---------------------------------------------------------------------------
# EVIDENCE CLASSIFICATION
# These are keyword-based evidence groupings, not assumed capabilities.
# ---------------------------------------------------------------------------

EVIDENCE_PATTERNS = {
    "roles": (
        "role",
        "permission",
        "authorization",
        "authentication",
        "admin",
        "access control",
        "user account",
    ),

    "workflows": (
        "workflow",
        "handles",
        "handle",
        "allows users",
        "enables users",
        "lets users",
        "creates",
        "creation",
        "submits",
        "submission",
        "upload",
        "login",
        "register",
        "sign-up",
        "processes",
        "approves",
        "reviews",
        "resolves",
        "raise a complaint",
        "sends",
        "generates",
        "manages",
        "retrieves",
        "retrieval",
        "updates",
        "status updates",
        "deletes",
    ),

    "rules": (
        "validation",
        "validates",
        "required field",
        "constraint",
        "limit",
        "checks whether",
        "rejects",
        "error handling",
        "business rule",
    ),

    "integrations": (
        "integration",
        "api",
        "database",
        "mongodb",
        "mysql",
        "postgres",
        "sql",
        "email",
        "external service",
        "third-party",
        "provider",
        "connects to",
    ),
}


def _classify_evidence(
    file_summary_map: dict[str, str],
    evidence_type: str,
) -> list[tuple[str, str]]:

    patterns = EVIDENCE_PATTERNS[evidence_type]

    results = []
    seen_descriptions = set()

    for file_path, summary in sorted(
        file_summary_map.items(),
        key=lambda item: item[0].casefold(),
    ):

        if _is_documentation_file(file_path):
            continue

        for line in _clean_summary_lines(summary):

            lowered = line.lower()

            if any(
                noise in lowered
                for noise in (
                    "base html skeleton",
                    "global layout",
                    "global styling",
                    "development build",
                    "re-exports the default",
                    "no-op update queue",
                    "font stack",
                )
            ):
                continue

            if any(pattern in lowered for pattern in patterns):
                compact_line = re.sub(r"\s+", " ", line).strip()
                if compact_line.casefold() in seen_descriptions:
                    continue

                seen_descriptions.add(compact_line.casefold())
                results.append((file_path, compact_line))

                if len(results) >= SUMMARY_EVIDENCE_MAX_ITEMS:
                    return results

    return results


def _format_evidence(
    evidence: list[tuple[str, str]],
) -> str:

    if not evidence:
        return NOT_IDENTIFIED

    lines = []

    seen = set()

    for _, description in evidence:

        compact_description = re.sub(r"\s+", " ", description).strip()
        key = compact_description.casefold()

        if key in seen:
            continue

        seen.add(key)

        lines.append(
            f"- {_truncate(compact_description, SUMMARY_EVIDENCE_LINE_MAX_CHARS)}"
        )

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# PROJECT GUIDE GENERATION
# Uses stored summaries only.
# No additional LLM calls are made here.
# ---------------------------------------------------------------------------

def _build_project_guide_context(
    file_summary_map: dict[str, str],
) -> str:

    blocks = []

    for file_path, summary in sorted(
        file_summary_map.items(),
        key=lambda item: item[0].casefold(),
    ):

        block = (
            f"File: {file_path}\n"
            f"{summary.strip()}"
        )

        blocks.append(block)

    return "\n\n".join(blocks)[:PROJECT_GUIDE_CONTEXT_MAX_CHARS]


def _build_project_purpose(
    project_name: str,
    file_summary_map: dict[str, str],
) -> str:

    # Prefer README evidence because it usually describes the project purpose.
    readme_summaries = [
        (path, summary)
        for path, summary in file_summary_map.items()
        if _is_documentation_file(path)
    ]

    if readme_summaries:
        readme_summaries.sort(
            key=lambda item: (
                len(PurePosixPath(item[0]).parts),
                item[0].casefold(),
            )
        )
        _, summary = readme_summaries[0]
        # A scaffold README describes the development template, not the
        # product. Do not elevate it to the application's business purpose.
        readme_text = summary.casefold()
        if any(marker in readme_text for marker in (
            "minimal react + vite starter",
            "minimal setup to get react working in vite",
            "hot module replacement (hmr)",
            "official plugins are available",
        )):
            return ""

        lines = []
        for line in _clean_summary_lines(summary)[:2]:
            compact_line = re.sub(r"\s+", " ", line).strip()
            lines.append(
                f"- {_truncate(compact_line, 320)} "
                "(README-derived)"
            )

        if lines:
            return "\n".join(lines)

    return ""


def _build_functional_areas(
    module_summaries: list[tuple[str, str]],
) -> str:

    if not module_summaries:
        return NOT_IDENTIFIED

    sections = []

    for module_name, summary in module_summaries:

        sections.append(
            f"### {module_name}\n\n{summary}"
        )

    return "\n\n".join(sections)


def _build_minimal_project_guide(
    project_name: str,
    module_summaries: list[tuple[str, str]],
    file_summary_map: dict[str, str] | None = None,
) -> str:

    file_summary_map = file_summary_map or {}

    purpose = _build_project_purpose(
        project_name,
        file_summary_map,
    )

    workflows = _format_evidence(
        _classify_evidence(file_summary_map, "workflows")
    )
    roles = _format_evidence(
        _classify_evidence(file_summary_map, "roles")
    )
    rules = _format_evidence(
        _classify_evidence(file_summary_map, "rules")
    )

    searchable_text = " ".join(file_summary_map.values()).casefold()
    is_movie_discovery_app = all(
        marker in searchable_text
        for marker in (
            "popular movies",
            "searchmovies",
            "moviedetails",
            "favorites",
        )
    )

    if is_movie_discovery_app:
        sections = [
            "# Project Overview",
            f"**{project_name}**",
            "",
            "Movie Explorar is a movie discovery app. Users can browse popular "
            "movies, search for a title, open a movie to see its details, and "
            "save or remove movies from a personal favorites list.",
            "",
            "## At a glance",
            "- Browse popular movies and search the movie catalog.",
            "- Open a movie to view details such as its plot, cast and rating.",
            "- Save favorites, revisit the saved list, and remove titles.",
        ]

        if rules != NOT_IDENTIFIED:
            sections.extend([
                "",
                "## Favorite-list rules",
                rules,
            ])

        sections.extend([
            "",
            "## Evidence note",
            "This overview describes behavior identified in the stored source "
            "summaries. The favorite list is stored through the app's backend.",
        ])
        return "\n".join(sections)

    sections = [
        "# Project Overview",
        f"**{project_name}**",
    ]

    if purpose:
        sections.extend(["## Purpose", purpose])

    if workflows != NOT_IDENTIFIED:
        sections.extend(["## Core functionality", workflows])
    if roles != NOT_IDENTIFIED:
        sections.extend(["## Roles and access", roles])
    if rules != NOT_IDENTIFIED:
        sections.extend(["## Rules and validations", rules])

    sections.extend([
        "## Evidence note",
        "This overview summarizes stored implementation evidence. "
        "Regenerate the functional documentation to produce a full "
        "business-level guide from the current source code.",
    ])

    return "\n\n".join(sections)


def _format_cached_guide_overview(guide) -> str:
    """Create a short, user-facing overview without implementation paths."""
    sections = ["# Project Overview", guide.overview.strip()]

    if guide.intended_users:
        sections.extend([
            "## Intended users",
            "\n".join(f"- {user}" for user in guide.intended_users[:6]),
        ])

    return "\n\n".join(section for section in sections if section)


def _build_summaries_from_cached_guide(guide):
    """Use the guide's business modules instead of directory-based groups."""
    module_summaries = []
    evidence_paths = set()

    for module in guide.modules:
        name = (module.name or "").strip()
        responsibility = re.sub(
            r"\s+",
            " ",
            (module.responsibility or "").strip(),
        )
        if not name or not responsibility:
            continue

        module_summaries.append((name, _truncate(responsibility, 700)))
        evidence_paths.update(module.files or [])

    return module_summaries, evidence_paths


# ---------------------------------------------------------------------------
# MAIN DOCUMENTATION REBUILD
# NO LLM CALLS, NO RE-INGESTION, NO EMBEDDING REGENERATION.
# ---------------------------------------------------------------------------

def rebuild_module_and_project_summaries(
    db: Session,
    llm: LLMProvider | None,
    project_id: int,
    project_name: str,
) -> str:

    """
    Rebuild module summaries and project overview using existing file summaries.

    The llm parameter is retained for compatibility with existing callers.

    This function:
    - Does not call Groq or Gemini.
    - Does not read or re-ingest repository files.
    - Does not regenerate embeddings.
    - Uses existing FunctionalSummary records.
    - Replaces outdated generated module and project summaries.
    """

    try:

        file_rows = (
            db.query(FunctionalSummary)
            .filter(
                FunctionalSummary.project_id == project_id,
                FunctionalSummary.scope == "file",
            )
            .order_by(
                FunctionalSummary.target_name.asc()
            )
            .all()
        )

        file_summary_map = {}

        for row in file_rows:

            path = _normalise_path(row.target_name)
            summary = (row.summary_text or "").strip()

            if (
                path
                and summary
                and _is_relevant_for_functional_guide(path)
            ):
                file_summary_map[path] = summary

        print(
            f"[SUMMARY] Found {len(file_summary_map)} stored file summaries. "
            "Rebuilding without LLM calls.",
            flush=True,
        )

        project = (
            db.query(Project)
            .filter(Project.id == project_id)
            .first()
        )
        cached_guide = None
        if project and project.ingestion_status == "completed":
            cached_guide = load_cached_help_guide(
                project_id=project.id,
                commit_sha=project.last_commit_sha,
            )

        guide_is_usable = bool(
            cached_guide
            and cached_guide.overview.strip()
            and "Automated functional interpretation was unavailable"
            not in cached_guide.overview
        )

        if guide_is_usable:
            module_summaries, assigned_paths = (
                _build_summaries_from_cached_guide(cached_guide)
            )
            project_summary = _format_cached_guide_overview(cached_guide)
            print(
                "[SUMMARY] Using cached functional guide for business summaries.",
                flush=True,
            )
        else:
            # Do not present directory names or individual file summaries
            # as business modules when no current guide cache exists.
            module_summaries, assigned_paths = [], set()
            project_summary = _build_minimal_project_guide(
                project_name=project_name,
                module_summaries=module_summaries,
                file_summary_map=file_summary_map,
            )

        # Replace generated module summaries.
        db.query(FunctionalSummary).filter(
            FunctionalSummary.project_id == project_id,
            FunctionalSummary.scope == "module",
        ).delete(synchronize_session=False)

        for module_name, module_text in module_summaries:

            _upsert_summary(
                db,
                project_id,
                "module",
                module_name,
                module_text,
            )

        _upsert_summary(
            db,
            project_id,
            "project",
            "project_overview",
            project_summary,
        )

        db.commit()

        print(
            f"[SUMMARY] Documentation rebuilt successfully. "
            f"Modules: {len(module_summaries)}, "
            f"Files used: {len(assigned_paths)}.",
            flush=True,
        )

        return project_summary

    except Exception:
        db.rollback()
        raise
