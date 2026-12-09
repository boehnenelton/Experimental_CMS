"""
Library:        lib_bejson_ExpCMS_media_writer.py
Family:         ExpCMS
Description:    Owning Writer module for MediaAsset entity adhering to Policy §10.1, §10.3, §10.4, and §6.2.
Version:        2.1.0
Author:         Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
Date:           2026-12-08
RELATIONAL_ID:  c54b0db2-40a9-4cfb-aaec-aff76717b904
"""
import os
import threading
import uuid
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import lib_bejson_Core_bejson_core as BEJSONCore
import lib_bejson_Core_mfdb_core as MFDBCore
from lib_bejson_Core_bejson_path_guard import bejson_safe_join

_WRITER_LOCK = threading.RLock()
logger = logging.getLogger("MediaWriter")


def get_utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_cell(val: Any) -> Any:
    return val.strip() if isinstance(val, str) else val


class MediaOwningWriter:
    """Designated Single Write-Owner for MediaAsset entity records."""

    def __init__(self, global_manifest_path: str, assets_dir: str):
        self.manifest_path = global_manifest_path
        self.assets_dir = assets_dir
        self._cached_asset_file: Optional[str] = None
        self._cached_fmap: Optional[Dict[str, int]] = None

    def _resolve_asset_file(self) -> str:
        if self._cached_asset_file and os.path.exists(self._cached_asset_file):
            return self._cached_asset_file
        entry = MFDBCore._get_manifest_entry(self.manifest_path, "MediaAsset")
        manifest_dir = os.path.dirname(os.path.abspath(self.manifest_path))
        self._cached_asset_file = os.path.normpath(os.path.join(manifest_dir, entry["file_path"]))
        return self._cached_asset_file

    def _get_field_map(self, doc: Dict[str, Any]) -> Dict[str, int]:
        if self._cached_fmap is not None:
            return self._cached_fmap
        self._cached_fmap = {f["name"].strip(): i for i, f in enumerate(doc.get("Fields", []))}
        return self._cached_fmap

    def get_all_assets(self) -> List[Dict[str, Any]]:
        asset_file = self._resolve_asset_file()
        doc = MFDBCore.bejson_core_load_file(asset_file)
        f_map = self._get_field_map(doc)
        results = []
        for row in doc.get("Values", []):
            rec = {col: _sanitize_cell(row[idx]) for col, idx in f_map.items() if idx < len(row)}
            # Backwards compatibility aliases across both asset_uuid and filename schemas
            rec["filename"] = rec.get("asset_filename") or rec.get("filename")
            rec["original_name"] = rec.get("asset_original_name") or rec.get("original_name")
            rec["mime_type"] = rec.get("asset_mime_type") or rec.get("mime_type")
            rec["size_bytes"] = rec.get("asset_size_bytes") if rec.get("asset_size_bytes") is not None else (
                rec.get("size_bytes") if rec.get("size_bytes") is not None else rec.get("file_size")
            )
            rec["uploaded_at"] = rec.get("asset_uploaded_at") or rec.get("uploaded_at")
            rec["folder"] = rec.get("asset_folder") or rec.get("folder") or ""
            results.append(rec)
        return results

    def add_media_asset(self, filename: str, original_name: str, mime_type: str, size: int, folder: str = "", file_hash: str = "") -> str:
        with _WRITER_LOCK:
            return self._add_media_asset_unlocked(filename, original_name, mime_type, size, folder, file_hash)

    def _add_media_asset_unlocked(self, filename: str, original_name: str, mime_type: str, size: int, folder: str = "", file_hash: str = "") -> str:
        asset_uuid = str(uuid.uuid4())
        now_iso = get_utc_now()
        clean_file = filename.strip()
        clean_orig = original_name.strip()
        clean_mime = mime_type.strip()
        clean_folder = folder.strip()
        clean_hash = file_hash.strip()

        asset_file = self._resolve_asset_file()
        doc = MFDBCore.bejson_core_load_file(asset_file)
        f_map = self._get_field_map(doc)

        new_row = [None] * len(f_map)
        if "asset_uuid" in f_map:
            new_row[f_map["asset_uuid"]] = asset_uuid
        for key in ("asset_filename", "filename"):
            if key in f_map:
                new_row[f_map[key]] = clean_file
                break
        for key in ("asset_original_name", "original_name"):
            if key in f_map:
                new_row[f_map[key]] = clean_orig
                break
        if "file_hash" in f_map:
            new_row[f_map["file_hash"]] = clean_hash
        for key in ("asset_size_bytes", "size_bytes", "file_size"):
            if key in f_map:
                new_row[f_map[key]] = int(size)
                break
        for key in ("asset_mime_type", "mime_type"):
            if key in f_map:
                new_row[f_map[key]] = clean_mime
                break
        for key in ("asset_uploaded_at", "uploaded_at"):
            if key in f_map:
                new_row[f_map[key]] = now_iso
                break
        for key in ("asset_folder", "folder"):
            if key in f_map:
                new_row[f_map[key]] = clean_folder
                break

        doc.setdefault("Values", []).append(new_row)
        BEJSONCore.bejson_core_atomic_write(asset_file, doc)
        MFDBCore._update_manifest_record_count(self.manifest_path, "MediaAsset", len(doc["Values"]))

        returned_id = asset_uuid if "asset_uuid" in f_map else clean_file
        logger.info("Created MediaAsset: %s (ID: %s)", clean_file, returned_id)
        return returned_id

    def delete_media_asset(self, identifier: str) -> bool:
        with _WRITER_LOCK:
            return self._delete_media_asset_unlocked(identifier)

    def _delete_media_asset_unlocked(self, identifier: str) -> bool:
        clean_id = identifier.strip()
        asset_file = self._resolve_asset_file()
        doc = MFDBCore.bejson_core_load_file(asset_file)
        f_map = self._get_field_map(doc)

        uuid_idx = f_map.get("asset_uuid")
        fn_idx = f_map.get("asset_filename", f_map.get("filename"))

        target_idx = None
        target_filename = None
        for i, row in enumerate(doc.get("Values", [])):
            row_uuid = str(row[uuid_idx]).strip() if uuid_idx is not None and uuid_idx < len(row) else ""
            row_filename = str(row[fn_idx]).strip() if fn_idx is not None and fn_idx < len(row) else ""
            if (row_uuid and row_uuid == clean_id) or (row_filename and row_filename == clean_id):
                target_idx = i
                target_filename = row_filename
                break

        if target_idx is None:
            return False

        # Remove physical file if on disk (bounded strictly inside assets_dir)
        if target_filename:
            try:
                phys_path = bejson_safe_join(self.assets_dir, target_filename)
                if os.path.isfile(phys_path):
                    os.remove(phys_path)
                    logger.info("Removed physical asset file: %s", phys_path)
            except Exception as exc:
                logger.warning("Could not remove physical file %r: %s", target_filename, exc)

        doc["Values"].pop(target_idx)
        BEJSONCore.bejson_core_atomic_write(asset_file, doc)
        MFDBCore._update_manifest_record_count(self.manifest_path, "MediaAsset", len(doc["Values"]))
        logger.info("Deleted MediaAsset: %s", clean_id)
        return True
