from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse, urlunparse
from git import GitCommandError, Repo
from ..config import settings
from .security import decrypt_secret


@dataclass
class DiffChanges:
    added: list[str]
    modified: list[str]
    deleted: list[str]
    head_sha: str


def _build_authenticated_url(repo_url: str, encrypted_token: str | None) -> str:
    if not encrypted_token:
        return repo_url

    token = decrypt_secret(encrypted_token).strip()
    if not token:
        return repo_url

    parsed = urlparse(repo_url)
    if parsed.scheme in ("http", "https") and parsed.hostname:
        netloc = f"x-access-token:{token}@{parsed.hostname}"
        if parsed.port:
            netloc += f":{parsed.port}"
        return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))

    return repo_url


def clone_or_open_repo(project_id: int, repo_url: str, branch: str, encrypted_token: str | None) -> tuple[Path, Repo]:
    target_dir = settings.REPOS_DIR / f"project_{project_id}"
    auth_url = _build_authenticated_url(repo_url, encrypted_token)

    if (target_dir / ".git").exists():
        repo = Repo(target_dir)
        origin = repo.remotes.origin
        origin.set_url(auth_url)
        origin.fetch(branch)
        repo.git.checkout(branch)
        repo.git.reset("--hard", f"origin/{branch}")
        # Reset origin URL back to clean repo_url after auth operation
        origin.set_url(repo_url)
        return target_dir, repo

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    if target_dir.exists():
        # Clean incomplete/stale directory before cloning
        for item in sorted(target_dir.rglob("*"), reverse=True):
            if item.is_file() or item.is_symlink():
                item.unlink(missing_ok=True)
            elif item.is_dir():
                item.rmdir()

    try:
        repo = Repo.clone_from(auth_url, target_dir, branch=branch)
    except GitCommandError:
        # Fallback if default branch name differs from requested branch
        repo = Repo.clone_from(auth_url, target_dir)

    repo.remotes.origin.set_url(repo_url)
    return target_dir, repo


def compute_git_diff(repo: Repo, previous_sha: str | None) -> DiffChanges:
    head_sha = repo.head.commit.hexsha

    if not previous_sha or previous_sha == head_sha:
        return DiffChanges(added=[], modified=[], deleted=[], head_sha=head_sha)

    try:
        old_commit = repo.commit(previous_sha)
    except Exception:
        # Previous SHA no longer reachable (e.g., force push) -> treat tracked files as modified
        tracked = [item[0] for item in repo.index.entries.keys()]
        return DiffChanges(added=[], modified=tracked, deleted=[], head_sha=head_sha)

    added: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []

    for diff_item in old_commit.diff(repo.head.commit):
        change_type = diff_item.change_type
        if change_type == "A" and diff_item.b_path:
            added.append(diff_item.b_path)
        elif change_type == "D" and diff_item.a_path:
            deleted.append(diff_item.a_path)
        elif change_type in ("M", "C"):
            target = diff_item.b_path or diff_item.a_path
            if target:
                modified.append(target)
        elif change_type == "R":
            if diff_item.a_path:
                deleted.append(diff_item.a_path)
            if diff_item.b_path:
                added.append(diff_item.b_path)

    return DiffChanges(
        added=sorted(set(added)),
        modified=sorted(set(modified)),
        deleted=sorted(set(deleted)),
        head_sha=head_sha,
    )