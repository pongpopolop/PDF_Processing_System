from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple, Type

from pathlib import Path

from crewai.tools import BaseTool
from pydantic import BaseModel, Field


class ProcedureStoreArgs(BaseModel):
    action: Literal[
        "load",
        "save",
        "load_current",
        "save_new_version",
        "list_versions",
        "rollback_to",
    ] = Field(..., description="Operation to perform on the procedure store")
    key: str = Field(..., description="Stable procedure key (no extension)")
    content: Optional[str] = Field(
        default=None,
        description="Procedure content to save (markdown or plain text). Required for save/save_new_version.",
    )
    version: Optional[str] = Field(
        default=None,
        description="Target version like 'v001' for rollback_to, or explicit save target (rare).",
    )


class ProcedureStoreTool(BaseTool):
    name: str = "procedure_store"
    description: str = (
        "Load or save a textual procedure under knowledge/procedures using a stable key. "
        "Use action=load to retrieve existing content, or action=save to persist new content."
    )
    args_schema: Type[BaseModel] = ProcedureStoreArgs

    def _run(self, action: str, key: str, content: Optional[str] = None) -> Dict[str, Any]:
        base_dir = (
            Path(__file__).resolve().parents[3]
            / "test_craw"
            / "knowledge"
            / "procedures"
        )
        base_dir.mkdir(parents=True, exist_ok=True)
        legacy_path = base_dir / f"{key}.md"

        key_dir = base_dir / key
        current_marker = key_dir / "current.txt"
        key_dir.mkdir(parents=True, exist_ok=True)

        def _list_versions() -> List[str]:
            versions = []
            if key_dir.exists():
                for p in sorted(key_dir.glob("v*.md")):
                    versions.append(p.stem)
            return versions

        def _read_current() -> Optional[str]:
            try:
                return current_marker.read_text(encoding="utf-8").strip()
            except Exception:
                return None

        def _write_current(ver: str) -> None:
            current_marker.write_text(ver, encoding="utf-8")

        def _next_version_name() -> str:
            versions = _list_versions()
            if not versions:
                return "v001"
            try:
                last = versions[-1]
                num = int(last.lstrip("v"))
                return f"v{num+1:03d}"
            except Exception:
                return "v001"

        if action == "load":
            if legacy_path.exists():
                text = legacy_path.read_text(encoding="utf-8")
                return {"found": True, "key": key, "path": str(legacy_path), "content": text, "mode": "legacy"}
            cur = _read_current()
            if cur and (key_dir / f"{cur}.md").exists():
                text = (key_dir / f"{cur}.md").read_text(encoding="utf-8")
                return {"found": True, "key": key, "path": str(key_dir / f"{cur}.md"), "version": cur, "content": text}
            return {"found": False, "key": key, "path": str(legacy_path), "version": _read_current()}

        if action == "save":
            if not content:
                raise ValueError("content is required when action=save")
            legacy_path.write_text(content, encoding="utf-8")
            # bootstrap versioned store if empty
            if not _list_versions():
                ver = "v001"
                (key_dir / f"{ver}.md").write_text(content, encoding="utf-8")
                _write_current(ver)
            return {"saved": True, "key": key, "path": str(legacy_path), "bytes": len(content.encode("utf-8")), "mode": "legacy+bootstrap"}

        if action == "load_current":
            cur = _read_current()
            if cur and (key_dir / f"{cur}.md").exists():
                text = (key_dir / f"{cur}.md").read_text(encoding="utf-8")
                return {"found": True, "key": key, "path": str(key_dir / f"{cur}.md"), "version": cur, "content": text}
            # fallback to legacy
            if legacy_path.exists():
                text = legacy_path.read_text(encoding="utf-8")
                return {"found": True, "key": key, "path": str(legacy_path), "mode": "legacy"}
            return {"found": False, "key": key}

        if action == "save_new_version":
            if not content:
                raise ValueError("content is required when action=save_new_version")
            ver = _next_version_name()
            out = key_dir / f"{ver}.md"
            out.write_text(content, encoding="utf-8")
            _write_current(ver)
            return {"saved": True, "key": key, "version": ver, "path": str(out)}

        if action == "list_versions":
            versions = _list_versions()
            cur = _read_current()
            return {"key": key, "versions": versions, "current": cur}

        if action == "rollback_to":
            if not self.args_schema.model_fields.get("version"):
                pass
            # version is passed to _run but Pydantic already validated presence
            # We read it again from kwargs through locals
            target_version = locals().get("version")
            if not target_version:
                raise ValueError("version is required when action=rollback_to (e.g., v002)")
            candidate = key_dir / f"{target_version}.md"
            if not candidate.exists():
                raise ValueError(f"Version not found: {target_version}")
            _write_current(target_version)
            return {"rolled_back": True, "key": key, "version": target_version, "path": str(candidate)}

        raise ValueError(f"Unsupported action: {action}")


