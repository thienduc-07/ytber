"""Local, content-verified prefab store; draft assets are never returned as runtime assets."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from backend.director_v7.asset_manifest import AssetManifest, AssetStatus

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


class PrefabStore:
    def __init__(self, root: Optional[str | Path] = None) -> None:
        configured = root or os.environ.get("V7_PREFAB_STORE_DIR") or "artifacts/v7_prefabs"
        self.root = Path(configured).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.root = self.root.resolve()

    def _asset_dir(self, asset_id: str) -> Path:
        if not isinstance(asset_id, str) or not _SLUG_RE.fullmatch(asset_id):
            raise ValueError("asset_id must be a safe lowercase slug")
        candidate = (self.root / asset_id).resolve()
        if not candidate.is_relative_to(self.root):
            raise ValueError("asset_id escaped prefab store root")
        return candidate

    @staticmethod
    def _atomic_write(path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        finally:
            try:
                os.unlink(temp_path)
            except FileNotFoundError:
                pass

    @staticmethod
    def _manifest_json(manifest: AssetManifest) -> bytes:
        return json.dumps(
            manifest.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, indent=2
        ).encode("utf-8")

    def _manifest_path(self, asset_id: str) -> Path:
        return self._asset_dir(asset_id) / "manifest.json"

    def _read_manifest(self, asset_id: str) -> AssetManifest:
        path = self._manifest_path(asset_id)
        return AssetManifest.model_validate_json(path.read_text(encoding="utf-8"))

    def _payload_path(self, manifest: AssetManifest) -> Path:
        relative = manifest.relative_asset_path
        if not relative:
            raise ValueError("manifest has no relative_asset_path")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("relative_asset_path escaped prefab store root")
        return path

    def save_draft(self, manifest: AssetManifest, payload_bytes: bytes) -> AssetManifest:
        if not isinstance(manifest, AssetManifest):
            manifest = AssetManifest.model_validate(manifest)
        if not isinstance(payload_bytes, bytes):
            raise TypeError("payload_bytes must be bytes")
        asset_dir = self._asset_dir(manifest.id)
        relative_path = f"{manifest.id}/payload.bin"
        digest = hashlib.sha256(payload_bytes).hexdigest()
        draft = manifest.model_copy(update={
            "status": AssetStatus.DRAFT,
            "relative_asset_path": relative_path,
            "content_hash": digest,
        })
        self._atomic_write(asset_dir / "payload.bin", payload_bytes)
        self._atomic_write(asset_dir / "manifest.json", self._manifest_json(draft))
        return draft

    @staticmethod
    def _qa_passed(math_qa: Any) -> bool:
        if isinstance(math_qa, Mapping):
            return math_qa.get("passed") is True
        return getattr(math_qa, "passed", False) is True

    @staticmethod
    def _qa_dict(math_qa: Any) -> dict[str, Any]:
        if isinstance(math_qa, Mapping):
            return dict(math_qa)
        return {
            "passed": bool(getattr(math_qa, "passed", False)),
            "errors": list(getattr(math_qa, "errors", []) or []),
            "warnings": list(getattr(math_qa, "warnings", []) or []),
            "metrics": dict(getattr(math_qa, "metrics", {}) or {}),
        }

    def promote_to_verified(
        self,
        asset_id: str,
        math_qa: Any,
        visual_qa_passed: Optional[bool] = None,
        require_visual_qa: bool = True,
    ) -> AssetManifest:
        if not self._qa_passed(math_qa):
            raise ValueError("cannot promote prefab: math QA failed")
        if require_visual_qa and visual_qa_passed is not True:
            raise ValueError("cannot promote prefab: visual QA has not passed")
        manifest = self._read_manifest(asset_id)
        if manifest.status == AssetStatus.REJECTED:
            raise ValueError("cannot promote a rejected prefab")
        payload_path = self._payload_path(manifest)
        if not payload_path.is_file() or not manifest.content_hash:
            raise ValueError("cannot promote prefab: payload or content hash is missing")
        digest = hashlib.sha256(payload_path.read_bytes()).hexdigest()
        if digest != manifest.content_hash:
            raise ValueError("cannot promote prefab: payload content hash mismatch")
        qa = dict(manifest.qa_report or {})
        qa["math"] = self._qa_dict(math_qa)
        qa["visual_qa_passed"] = visual_qa_passed
        verified = manifest.model_copy(update={"status": AssetStatus.VERIFIED, "qa_report": qa})
        self._atomic_write(self._manifest_path(asset_id), self._manifest_json(verified))
        return verified

    def reject(self, asset_id: str, reason: str) -> AssetManifest:
        manifest = self._read_manifest(asset_id)
        qa = dict(manifest.qa_report or {})
        qa["rejection_reason"] = str(reason)
        rejected = manifest.model_copy(update={"status": AssetStatus.REJECTED, "qa_report": qa})
        self._atomic_write(self._manifest_path(asset_id), self._manifest_json(rejected))
        return rejected

    def get_verified(self, asset_id: str) -> Optional[tuple[AssetManifest, Path]]:
        try:
            manifest = self._read_manifest(asset_id)
            if manifest.status != AssetStatus.VERIFIED:
                return None
            payload_path = self._payload_path(manifest)
            if not payload_path.is_file() or not manifest.content_hash:
                return None
            digest = hashlib.sha256(payload_path.read_bytes()).hexdigest()
            if digest != manifest.content_hash:
                return None
            return manifest, payload_path
        except (OSError, ValueError, RuntimeError):
            return None

    def list_missing(self, required_ids: Iterable[str]) -> list[str]:
        return [asset_id for asset_id in required_ids if self.get_verified(asset_id) is None]
