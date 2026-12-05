
import json
import logging
import os
import hashlib
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from ..models import Project, CodeSymbol, CallEdge
from ..guide_schemas import FunctionalGuide
from ..ingestion.secret_redactor import redact_secrets
from .ai_providers import get_llm_provider


logger = logging.getLogger(__name__)


# =========================================================
# FUNCTIONAL GUIDE CACHE
# =========================================================

# Bump this value whenever the guide prompt or schema changes.
GUIDE_CACHE_VERSION = "v2"
GUIDE_CACHE_DIR = Path(__file__).resolve().parents[3] / "storage" / "guide_cache"


def _get_guide_cache_path(
    project_id: int,
    commit_sha: str | None,
    module: str | None,
) -> Path:
    """Return a cache path tied to the project version and requested scope."""
    cache_identity = "|".join((
        GUIDE_CACHE_VERSION,
        str(project_id),
        commit_sha or "no-commit",
        module or "full-project",
    ))
    cache_key = hashlib.sha256(
        cache_identity.encode("utf-8")
    ).hexdigest()

    return GUIDE_CACHE_DIR / f"{cache_key}.json"


def _load_cached_guide(cache_path: Path) -> FunctionalGuide | None:
    """Load a previously generated guide, if a valid cache exists."""
    if not cache_path.is_file():
        return None

    try:
        cached_data = cache_path.read_text(encoding="utf-8")
        guide = FunctionalGuide.model_validate_json(cached_data)
        logger.info("Using cached functional guide: %s", cache_path.name)
        return guide
    except Exception as exc:
        logger.warning(
            "Ignoring invalid functional guide cache %s: %s",
            cache_path,
            exc,
        )
        return None


def load_cached_help_guide(
    project_id: int,
    commit_sha: str | None,
    module: str | None = None,
) -> FunctionalGuide | None:
    """Return a cached guide for an exact repository revision, if present."""
    cache_path = _get_guide_cache_path(
        project_id=project_id,
        commit_sha=commit_sha,
        module=module,
    )
    return _load_cached_guide(cache_path)


def _save_cached_guide(
    cache_path: Path,
    guide: FunctionalGuide,
) -> None:
    """Save a guide atomically so PDF and DOCX exports reuse identical data."""
    temporary_path = None

    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".tmp",
            prefix="guide_",
            dir=cache_path.parent,
            delete=False,
        ) as temporary_file:
            temporary_file.write(guide.model_dump_json(indent=2))
            temporary_path = Path(temporary_file.name)

        temporary_path.replace(cache_path)
        logger.info("Cached functional guide: %s", cache_path.name)

    except Exception as exc:
        logger.warning("Could not cache functional guide: %s", exc)

        if temporary_path and temporary_path.exists():
            try:
                temporary_path.unlink()
            except OSError:
                pass


# =========================================================
# CONFIGURATION
# =========================================================

MAX_FILE_SIZE = 30_000
MAX_TOTAL_SOURCE = 80_000
MAX_SOURCE_FILES = 30

SUPPORTED_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx",
    ".html", ".css", ".java", ".go", ".rs",
    ".c", ".cpp", ".cs", ".rb", ".php",
}

DOCUMENTATION_FILES = {
    "readme.md",
    "readme.txt",
    "readme.rst",
    "changelog.md",
    "contributing.md",
}

IGNORED_DIRS = {
    ".git", "node_modules", "venv", ".venv",
    "__pycache__", "dist", "build", "coverage",
    ".next", "vendor", ".idea", ".vscode",
    "storage", ".pytest_cache",
}

LINE_RANGE_PATTERN = re.compile(
    r"\blines?\s+(\d+)\s*[-–]\s*(\d+)\b",
    re.IGNORECASE,
)


# =========================================================
# LLM INSTRUCTIONS
# =========================================================

SYSTEM_PROMPT = """
You are an experienced software business analyst.

Your task is to generate a functional application guide
using only the supplied repository evidence.

Do not assume or invent the application's intended users.
If the repository does not identify them, return an empty
intended_users list.

You will receive:
1. Actual repository source code with line numbers.
2. Extracted functions, classes and methods.
3. Extracted call relationships.
4. Repository documentation, when available.
5. The expected Pydantic JSON schema.

SOURCE PRIORITY:

1. Actual implementation source code is the primary evidence.
2. README and documentation are supplementary evidence.
3. Never treat documentation as proof that a feature is implemented.
4. Do not use stored summaries as evidence.

STRICT ACCURACY RULES:

1. Never invent modules, roles, permissions, workflows,
   business rules, integrations, APIs or validations.

2. Do not assume a function name proves its business behaviour.

3. Do not assume a call relationship proves a complete workflow.

4. Do not claim a feature is absent just because it was not
   found in the supplied excerpts.

5. Do not describe proposed enhancements as existing features.

6. Do not copy README paragraphs into the functional overview.

7. Explain actual application behaviour in simple business language.

8. Do not invent user roles such as Admin, Developer or Manager
   unless actual implementation evidence supports them.

9. If role and permission behaviour cannot be identified,
   return an empty roles_and_permissions array.

10. Do not invent integrations or dependencies.

11. Do not invent frameworks, deployment platforms or technologies.

12. Do not create artificial modules for a small application.
    A single-module application is acceptable.

13. Name modules as user-understandable business capabilities when
    the implementation evidence supports that interpretation. Do not use
    directory names, filenames, class names, or technical layer names as
    module names unless they are genuinely the capability name. Group files
    across directories when the code demonstrates that they implement the
    same capability. If the evidence does not support a business capability,
    use a neutral descriptive name and lower confidence rather than guessing.

14. Keep source paths and line references in files/evidence fields. Do not
    place raw source paths in module names, responsibilities, or the overview.

15. Describe workflows in the actual execution order.

14. Keep implemented behaviour separate from documented behaviour.

EVIDENCE RULES:

15. Every evidence reference must use an exact supplied file path.

16. Evidence descriptions must use this exact format:
    "Lines 10-15: Explanation of the relevant implementation."

17. Use line numbers from the numbered source excerpts.
    Do not invent line numbers.

18. Only use confidence "verified" for behaviour directly
    supported by implementation source.

19. Use "documentation-derived" for claims supported only
    by repository documentation.

20. Use "inferred" when the interpretation is reasonable
    but not directly demonstrated.

21. Use "not-identified" when sufficient evidence is unavailable.

22. Do not cite a file unless it was actually supplied.

23. A file reference must support the specific claim being made.

FUNCTIONAL GUIDE CONTENT:

- Overview: Explain what the application actually does.
- Modules: Identify meaningful functional responsibilities.
- Roles: Include only implemented roles and permissions.
- Workflows: Describe user actions and resulting application behaviour.
- Business rules: Include actual conditions, calculations,
  validations and constraints found in code.
- Dependencies: Include actual external services or integrations.
- Traceability: Connect functional behaviour to implementation files.
- Developer notes: Identify limitations or items requiring confirmation.

If a section has insufficient evidence, return an empty list.
Do not fill sections merely to make the guide look complete.

Return ONLY a valid JSON object matching the supplied schema.
Do not return Markdown fences or additional commentary.
"""


# =========================================================
# REPOSITORY FILE COLLECTION
# =========================================================

def _is_ignored(relative_path: Path) -> bool:
    return any(
        part.lower() in IGNORED_DIRS
        for part in relative_path.parts
    )


def _matches_module(file_path: str, module: str | None) -> bool:
    if not module:
        return True

    normalized_module = module.replace("\\", "/").strip("/")
    normalized_path = file_path.replace("\\", "/").strip("/")

    # Root means root-level files.
    if normalized_module.lower() == "root":
        return "/" not in normalized_path

    return (
        normalized_path == normalized_module
        or normalized_path.startswith(normalized_module + "/")
    )


def _read_repository_files(
    local_path: str,
    module: str | None = None,
):
    """
    Collect bounded implementation and documentation files.

    Secrets are redacted before source is passed to the LLM.
    Ignored directories are pruned before traversal.
    """

    root = Path(local_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError(
            f"Repository directory does not exist: {root}"
        )

    code_files = []
    documentation_files = []
    total_chars = 0

    for current_root, directories, filenames in os.walk(root):

        current_path = Path(current_root)

        # Prune ignored directories before descending into them.
        directories[:] = sorted(
            directory
            for directory in directories
            if directory.lower() not in IGNORED_DIRS
        )

        for filename in sorted(filenames):

            path = current_path / filename

            try:
                relative = path.relative_to(root)
            except ValueError:
                continue

            if _is_ignored(relative):
                continue

            relative_name = relative.as_posix()

            if not _matches_module(relative_name, module):
                continue

            extension = path.suffix.lower()
            lower_filename = path.name.lower()

            is_code = extension in SUPPORTED_EXTENSIONS
            is_documentation = lower_filename in DOCUMENTATION_FILES

            if not is_code and not is_documentation:
                continue

            if len(code_files) + len(documentation_files) >= MAX_SOURCE_FILES:
                break

            if total_chars >= MAX_TOTAL_SOURCE:
                break

            try:
                size = path.stat().st_size

                if size > MAX_FILE_SIZE:
                    continue

                content = path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )

                if not content.strip():
                    continue

                # IMPORTANT: redact secrets before LLM processing.
                content = redact_secrets(content)

                remaining = MAX_TOTAL_SOURCE - total_chars
                content = content[:remaining]

                if not content.strip():
                    continue

                record = {
                    "file_path": relative_name,
                    "content": content,
                    "source_type": (
                        "implementation"
                        if is_code
                        else "documentation"
                    ),
                }

                if is_code:
                    code_files.append(record)
                else:
                    documentation_files.append(record)

                total_chars += len(content)

            except (OSError, UnicodeError) as exc:
                logger.warning(
                    "Could not read repository file %s: %s",
                    relative_name,
                    exc,
                )

        if (
            len(code_files) + len(documentation_files) >= MAX_SOURCE_FILES
            or total_chars >= MAX_TOTAL_SOURCE
        ):
            break

    return code_files, documentation_files


# =========================================================
# DATABASE EVIDENCE
# =========================================================

def _get_symbols(
    db: Session,
    project_id: int,
    module: str | None = None,
):
    query = db.query(CodeSymbol).filter(
        CodeSymbol.project_id == project_id
    )

    if module:
        normalized = module.replace("\\", "/").strip("/")

        if normalized.lower() == "root":
            query = query.filter(
                ~CodeSymbol.file_path.contains("/")
            )
        else:
            query = query.filter(
                CodeSymbol.file_path.like(normalized + "/%")
            )

    return query.limit(500).all()


def _get_call_edges(
    db: Session,
    project_id: int,
    module: str | None = None,
):
    query = db.query(CallEdge).filter(
        CallEdge.project_id == project_id
    )

    if module:
        normalized = module.replace("\\", "/").strip("/")

        if normalized.lower() == "root":
            query = query.filter(
                ~CallEdge.caller_file.contains("/")
            )
        else:
            query = query.filter(
                CallEdge.caller_file.like(normalized + "/%")
            )

    return query.limit(500).all()


# =========================================================
# EVIDENCE FORMATTING
# =========================================================

def _format_source_files(files: list[dict]) -> list[dict]:
    formatted = []

    for item in files:
        numbered_lines = []

        for number, line in enumerate(
            item["content"].splitlines(),
            start=1,
        ):
            numbered_lines.append(f"{number}: {line}")

        formatted.append({
            "file_path": item["file_path"],
            "source_type": item["source_type"],
            "numbered_source": "\n".join(numbered_lines),
        })

    return formatted


def _format_symbols(symbols: list[CodeSymbol]) -> list[dict]:
    return [
        {
            "file_path": item.file_path,
            "symbol_name": item.symbol_name,
            "symbol_type": item.symbol_type,
            "start_line": item.start_line,
            "end_line": item.end_line,
        }
        for item in symbols
    ]


def _format_edges(edges: list[CallEdge]) -> list[dict]:
    return [
        {
            "caller_file": item.caller_file,
            "caller_symbol": item.caller_symbol,
            "callee_name": item.callee_name,
            "edge_type": item.edge_type,
        }
        for item in edges
    ]


# =========================================================
# LLM GENERATION
# =========================================================

def _call_provider(context: str) -> dict:
    provider = get_llm_provider()

    result = provider.generate_json(
        SYSTEM_PROMPT,
        context,
    )

    if not isinstance(result, dict):
        raise ValueError("LLM did not return a JSON object")

    if "raw_text" in result:
        raise ValueError("LLM returned invalid JSON")

    return result


# =========================================================
# EVIDENCE VALIDATION
# =========================================================

def _validate_one_evidence(
    evidence: dict,
    code_lines: dict[str, int],
    documentation_lines: dict[str, int],
):
    """
    Check that the cited file exists and the cited line range
    is valid within the collected file.

    This validates citation references, not semantic entailment.
    """

    path = evidence.get("file_path", "")
    normalized_path = path.replace("\\", "/")

    description = evidence.get("description", "")

    match = LINE_RANGE_PATTERN.search(description)

    if normalized_path in code_lines:
        if not match:
            return None

        start_line = int(match.group(1))
        end_line = int(match.group(2))

        if (
            start_line < 1
            or end_line < start_line
            or end_line > code_lines[normalized_path]
        ):
            return None

        # A valid path and line range confirm that the citation exists;
        # they do not prove that the cited lines semantically support the claim.
        allowed_confidence = {
            "verified",
            "documentation-derived",
            "inferred",
            "not-identified",
        }
        if evidence.get("confidence") not in allowed_confidence:
            evidence["confidence"] = "inferred"

        return evidence

    if normalized_path in documentation_lines:
        if not match:
            return None

        start_line = int(match.group(1))
        end_line = int(match.group(2))

        if (
            start_line < 1
            or end_line < start_line
            or end_line > documentation_lines[normalized_path]
        ):
            return None

        # Documentation can support a documented claim, but does not
        # independently verify that the behaviour exists in the implementation.
        evidence["confidence"] = "documentation-derived"
        return evidence

    return None


def _validate_evidence(
    guide_data: dict,
    code_files: list[dict],
    documentation_files: list[dict],
):
    code_lines = {
        item["file_path"]: len(item["content"].splitlines())
        for item in code_files
    }

    documentation_lines = {
        item["file_path"]: len(item["content"].splitlines())
        for item in documentation_files
    }

    def validate_collection(collection_name: str):
        for item in guide_data.get(collection_name, []):
            valid_evidence = []

            for evidence in item.get("evidence", []):
                if not isinstance(evidence, dict):
                    continue

                validated = _validate_one_evidence(
                    evidence,
                    code_lines,
                    documentation_lines,
                )

                if validated:
                    valid_evidence.append(validated)

            item["evidence"] = valid_evidence

            if not valid_evidence:
                item["confidence"] = "inferred"

    for collection_name in (
        "modules",
        "roles_and_permissions",
        "business_rules",
        "dependencies_and_integrations",
    ):
        validate_collection(collection_name)

    # Validate workflow-level evidence.
    for workflow in guide_data.get("workflows", []):
        for step in workflow.get("steps", []):
            valid_evidence = []

            for evidence in step.get("evidence", []):
                if not isinstance(evidence, dict):
                    continue

                validated = _validate_one_evidence(
                    evidence,
                    code_lines,
                    documentation_lines,
                )

                if validated:
                    valid_evidence.append(validated)

            step["evidence"] = valid_evidence

        steps = workflow.get("steps", [])

        # A workflow is only verified when every step has valid
        # implementation evidence. One cited step is not enough to
        # verify the complete workflow.
        if not steps or not all(step.get("evidence") for step in steps):
            workflow["confidence"] = "inferred"
        else:
            evidence_confidences = [
                evidence.get("confidence")
                for step in steps
                for evidence in step.get("evidence", [])
            ]

            if evidence_confidences and all(
                confidence == "verified"
                for confidence in evidence_confidences
            ):
                workflow["confidence"] = "verified"
            elif evidence_confidences and all(
                confidence == "documentation-derived"
                for confidence in evidence_confidences
            ):
                workflow["confidence"] = "documentation-derived"
            else:
                workflow["confidence"] = "inferred"

    # Validate traceability evidence.
    for item in guide_data.get("traceability", []):
        valid_evidence = []

        for evidence in item.get("evidence", []):
            if not isinstance(evidence, dict):
                continue

            validated = _validate_one_evidence(
                evidence,
                code_lines,
                documentation_lines,
            )

            if validated:
                valid_evidence.append(validated)

        item["evidence"] = valid_evidence

    return guide_data


# =========================================================
# FALLBACK GUIDE
# =========================================================

def _fallback_guide(
    project_name: str,
    repository_url: str | None,
    commit_sha: str | None,
    code_files: list[dict],
    documentation_files: list[dict],
    module: str | None,
) -> FunctionalGuide:

    traceability = []

    for item in code_files:
        traceability.append({
            "component": item["file_path"],
            "explanation": (
                "Implementation source was collected from this file. "
                "Automated functional interpretation was unavailable."
            ),
            "evidence": [{
                "file_path": item["file_path"],
                "description": (
                    f"Lines 1-{max(1, len(item['content'].splitlines()))}: "
                    "Collected implementation source."
                ),
                "confidence": "verified",
            }],
        })

    for item in documentation_files:
        traceability.append({
            "component": item["file_path"],
            "explanation": (
                "Repository documentation was collected. "
                "Its claims have not been independently verified."
            ),
            "evidence": [{
                "file_path": item["file_path"],
                "description": (
                    f"Lines 1-{max(1, len(item['content'].splitlines()))}: "
                    "Collected repository documentation."
                ),
                "confidence": "documentation-derived",
            }],
        })

    return FunctionalGuide(
        title=f"{project_name} - Functional Application Guide",
        project_name=project_name,
        scope=f"Module: {module}" if module else "Full project",
        generated_at=datetime.now(timezone.utc),
        repository_url=repository_url,
        commit_sha=commit_sha,
        overview=(
            "Automated functional interpretation was unavailable. "
            "This guide contains collected repository evidence only."
        ),
        intended_users=[],
        modules=[],
        roles_and_permissions=[],
        workflows=[],
        business_rules=[],
        dependencies_and_integrations=[],
        traceability=traceability,
        developer_validation_notes=[
            "The language model was unavailable or returned invalid output.",
            "The guide contains source references, not a complete functional analysis.",
            "Review the implementation before relying on functional conclusions.",
        ],
    )


# =========================================================
# MAIN GUIDE GENERATION
# =========================================================

def generate_help_guide(
    db: Session,
    project_id: int,
    project_name: str,
    repository_url: str | None = None,
    commit_sha: str | None = None,
    module: str | None = None,
) -> FunctionalGuide:

    project = (
        db.query(Project)
        .filter(Project.id == project_id)
        .first()
    )

    if not project:
        raise ValueError("Project not found")

    if not project.local_path:
        raise ValueError(
            "Project has no local repository path. "
            "Ingest the repository first."
        )

    if project.ingestion_status != "completed":
        raise ValueError(
            "Repository ingestion is not completed. "
            f"Current status: {project.ingestion_status}"
        )

    effective_commit_sha = commit_sha or project.last_commit_sha
    cache_path = _get_guide_cache_path(
        project_id=project_id,
        commit_sha=effective_commit_sha,
        module=module,
    )

    cached_guide = _load_cached_guide(cache_path)
    if (
        cached_guide is not None
        and "Automated functional interpretation was unavailable"
        not in cached_guide.overview
    ):
        return cached_guide

    logger.info(
        "Collecting source evidence for project %s",
        project_id,
    )

    # Collect source and documentation.
    code_files, documentation_files = _read_repository_files(
        project.local_path,
        module,
    )

    if not code_files and not documentation_files:
        raise ValueError(
            "No readable source files or documentation were found."
        )

    # Retrieve parser evidence.
    symbols = _get_symbols(db, project_id, module)
    edges = _get_call_edges(db, project_id, module)

    code_paths = {
        item["file_path"]
        for item in code_files
    }

    documentation_paths = {
        item["file_path"]
        for item in documentation_files
    }

    # Build context using actual implementation evidence.
    context_data = {
        "project": {
            "name": project_name,
            "repository_url": repository_url,
            "commit_sha": effective_commit_sha,
            "requested_scope": module or "Full project",
        },
        "expected_json_schema": FunctionalGuide.model_json_schema(),
        "implementation_source_files": _format_source_files(code_files),
        "documentation_files": _format_source_files(
            documentation_files
        ),
        "extracted_symbols": _format_symbols(symbols),
        "extracted_call_relationships": _format_edges(edges),
        "allowed_implementation_evidence_files": sorted(code_paths),
        "allowed_documentation_evidence_files": sorted(
            documentation_paths
        ),
    }

    context = json.dumps(
        context_data,
        ensure_ascii=False,
    )

    logger.info(
        "Guide evidence collected: %s code files, "
        "%s documentation files, %s symbols, %s call edges",
        len(code_files),
        len(documentation_files),
        len(symbols),
        len(edges),
    )

    try:
        logger.info(
            "Generating functional guide for project %s",
            project_id,
        )

        result = _call_provider(context)

        result = _validate_evidence(
            result,
            code_files,
            documentation_files,
        )

        guide = FunctionalGuide.model_validate(result)

        logger.info(
            "Functional guide generated successfully for project %s",
            project_id,
        )

        _save_cached_guide(cache_path, guide)
        return guide

    except Exception as exc:
        logger.exception(
            "Functional guide generation failed: %s",
            exc,
        )

        fallback_guide = _fallback_guide(
            project_name=project_name,
            repository_url=repository_url,
            commit_sha=effective_commit_sha,
            code_files=code_files,
            documentation_files=documentation_files,
            module=module,
        )
        _save_cached_guide(cache_path, fallback_guide)
        return fallback_guide
