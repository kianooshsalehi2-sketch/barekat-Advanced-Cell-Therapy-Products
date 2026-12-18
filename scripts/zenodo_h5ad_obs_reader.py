"""Bounded HTTP-range reader for patient metadata in an AnnData H5AD file.

Reads selected columns from the HDF5 /obs group only. It never fetches the full H5AD
and never accesses the expression matrix (normally /X).
"""

from __future__ import annotations

import io
import re
from collections import Counter
import urllib.request
from typing import Any

USER_AGENT = "CellForge-ImmunoCAR-Atlas-Screening/1.0"
DEFAULT_RANGE_BUDGET = 128 * 1024 * 1024
DEFAULT_BLOCK_SIZE = 1024 * 1024
MAX_METADATA_COLUMNS = 32


class HttpRangeFile(io.RawIOBase):
    """Read an uncompressed remote HDF5 file using HTTP byte ranges only."""

    def __init__(
        self,
        url: str,
        size_bytes: int,
        block_size: int = DEFAULT_BLOCK_SIZE,
        max_transferred_bytes: int = DEFAULT_RANGE_BUDGET,
        max_cached_blocks: int = 12,
    ) -> None:
        super().__init__()
        self.url = url
        self.size_bytes = size_bytes
        self.block_size = block_size
        self.max_transferred_bytes = max_transferred_bytes
        self.max_cached_blocks = max_cached_blocks
        self.position = 0
        self.bytes_transferred = 0
        self.range_request_count = 0
        self.cache: dict[int, bytes] = {}
        self.cache_order: list[int] = []

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def writable(self) -> bool:
        return False

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            position = offset
        elif whence == io.SEEK_CUR:
            position = self.position + offset
        elif whence == io.SEEK_END:
            position = self.size_bytes + offset
        else:
            raise ValueError(f"Unsupported seek mode: {whence}")
        if position < 0:
            raise ValueError("Negative seek position")
        self.position = position
        return position

    def _fetch_block(self, block_index: int) -> bytes:
        if block_index in self.cache:
            self.cache_order.remove(block_index)
            self.cache_order.append(block_index)
            return self.cache[block_index]

        start = block_index * self.block_size
        if start >= self.size_bytes:
            return b""
        end = min(start + self.block_size - 1, self.size_bytes - 1)
        expected = end - start + 1
        # Enforce the cumulative transfer budget before issuing the HTTP request.
        # This prevents the final block from overshooting the configured limit.
        if self.bytes_transferred + expected > self.max_transferred_bytes:
            raise RuntimeError(
                f"Metadata byte-range budget exceeded ({self.max_transferred_bytes} bytes); "
                "no additional range request was sent."
            )
        request = urllib.request.Request(
            self.url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Encoding": "identity",
                "Range": f"bytes={start}-{end}",
            },
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            if getattr(response, "status", 200) != 206:
                raise RuntimeError(
                    "HTTP Range unsupported; full H5AD download was not attempted."
                )
            encoding = response.headers.get("Content-Encoding", "").lower()
            if encoding not in {"", "identity"}:
                raise RuntimeError(f"Unexpected range response Content-Encoding: {encoding}")
            content_range = response.headers.get("Content-Range", "")
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", content_range.strip())
            if not match or int(match.group(1)) != start or int(match.group(2)) != end:
                raise RuntimeError(f"Invalid HTTP Content-Range: {content_range!r}")
            if match.group(3) != "*" and int(match.group(3)) != self.size_bytes:
                raise RuntimeError("HTTP Range response did not match the Zenodo file size.")
            payload = response.read(expected)
        if len(payload) != expected:
            raise RuntimeError(f"Incomplete HTTP range block: expected {expected}, got {len(payload)}")
        if self.bytes_transferred + len(payload) > self.max_transferred_bytes:
            raise RuntimeError(
                f"Metadata byte-range budget exceeded ({self.max_transferred_bytes} bytes); "
                "full H5AD download was not attempted."
            )
        self.bytes_transferred += len(payload)
        self.range_request_count += 1
        self.cache[block_index] = payload
        self.cache_order.append(block_index)
        while len(self.cache_order) > self.max_cached_blocks:
            oldest = self.cache_order.pop(0)
            self.cache.pop(oldest, None)
        return payload

    def read(self, size: int = -1) -> bytes:
        if self.closed:
            raise ValueError("I/O operation on closed range reader")
        if size is None or size < 0:
            raise RuntimeError("Unbounded read blocked; whole H5AD retrieval is prohibited.")
        if size == 0 or self.position >= self.size_bytes:
            return b""
        if size > self.max_transferred_bytes:
            raise RuntimeError("Individual HDF5 read exceeds configured metadata budget.")
        remaining = min(size, self.size_bytes - self.position)
        chunks = []
        while remaining:
            block_index = self.position // self.block_size
            block = self._fetch_block(block_index)
            block_start = block_index * self.block_size
            offset = self.position - block_start
            count = min(remaining, len(block) - offset)
            if count <= 0:
                raise RuntimeError("Unable to satisfy requested HDF5 byte range.")
            chunks.append(block[offset:offset + count])
            self.position += count
            remaining -= count
        return b"".join(chunks)

    def readinto(self, buffer: Any) -> int:
        data = self.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if value is None or (isinstance(value, float) and value != value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "<na>"} else text


def _read_obs_column(obs: Any, field: str, h5py: Any) -> list[str]:
    node = obs[field]
    if isinstance(node, h5py.Group) and "codes" in node and "categories" in node:
        codes = node["codes"][:]
        categories_node = node["categories"]
        if h5py.check_string_dtype(categories_node.dtype) is not None:
            categories = categories_node.asstr()[:]
        else:
            categories = categories_node[:]
        return [
            _text(categories[int(code)]) if int(code) >= 0 else ""
            for code in codes
        ]
    if isinstance(node, h5py.Dataset):
        values = (
            node.asstr()[:]
            if h5py.check_string_dtype(node.dtype) is not None
            else node[:]
        )
        return [_text(value) for value in values]
    return []


def select_cell_level_metadata_fields(obs_field_names: list[str]) -> list[str]:
    """Select cell-level product, study and timepoint annotations without patient IDs."""
    normalized = {
        re.sub(r"[^a-z0-9]", "", field.lower()): field
        for field in obs_field_names
    }
    wanted = {"product", "productnorm", "timepoint", "origident"}
    return [
        original_name
        for normalized_name, original_name in normalized.items()
        if normalized_name in wanted
    ]


def read_patient_obs_metadata(file_record: dict[str, Any]) -> dict[str, Any]:
    """Return read metrics and an in-memory patient table for the screening caller.

    The caller must consume and remove the table key before serializing evidence because
    its rows contain the source's pseudonymous patient identifiers.
    """
    result: dict[str, Any] = {
        "status": "not_attempted",
        "source_file": file_record.get("key"),
        "source_file_size_bytes": file_record.get("size"),
        "source_file_checksum": file_record.get("checksum"),
        "data_group_read": "obs only",
        "expression_matrix_read": False,
        "full_h5ad_downloaded": False,
    }
    links = file_record.get("links", {})
    url = links.get("self") or links.get("download")
    if not url:
        result["status"] = "no_download_url"
        return result

    size_bytes = int(file_record.get("size", 0) or 0)
    reader = HttpRangeFile(url, size_bytes=size_bytes)
    try:
        try:
            import h5py
        except Exception as exc:
            result["status"] = "h5py_unavailable"
            result["error"] = f"{type(exc).__name__}: {exc}"
            return result

        with h5py.File(reader, "r") as atlas:
            if "obs" not in atlas:
                result["status"] = "obs_group_missing"
                result["root_groups"] = list(atlas.keys())[:80]
                return result
            obs = atlas["obs"]
            obs_fields = list(obs.keys())
            normalized = {
                re.sub(r"[^a-z0-9]", "", field.lower()): field
                for field in obs_fields
            }
            patient_field = next(
                (
                    normalized[key]
                    for key in (
                        "normpatientname", "patientid", "subjectid",
                        "participantid", "patientidentifier",
                    )
                    if key in normalized
                ),
                None,
            )
            if patient_field is None:
                cell_level_fields = select_cell_level_metadata_fields(obs_fields)
                category_counts = {}
                cell_count = None
                for field in cell_level_fields:
                    values = _read_obs_column(obs, field, h5py)
                    if cell_count is None:
                        cell_count = len(values)
                    elif len(values) != cell_count:
                        raise ValueError(
                            f"AnnData obs column {field!r} has {len(values)} rows; "
                            f"expected {cell_count}."
                        )
                    counts = Counter(value for value in values if value)
                    category_counts[field] = [
                        {"value": value, "count": count}
                        for value, count in counts.most_common(30)
                    ]
                result.update({
                    "range_requests": reader.range_request_count,
                    "range_bytes_transferred": reader.bytes_transferred,
                    "source_file_bytes_not_downloaded": max(
                        0, size_bytes - reader.bytes_transferred
                    ),
                    "range_read_policy": (
                        f"HTTP Range only; maximum {reader.max_transferred_bytes} bytes; "
                        "selected obs metadata columns only; expression matrix X not read."
                    ),
                    "status": "patient_identifier_field_missing",
                    "obs_field_names": obs_fields,
                    "cell_level_metadata_fields": cell_level_fields,
                    "cell_metadata_row_count": cell_count,
                    "cell_level_category_counts": category_counts,
                    "patient_level_rows_available": False,
                })
                return result

            tokens = (
                "patient", "subject", "participant", "time", "point", "visit",
                "status", "response", "icans", "crs", "sex", "age", "scfv",
                "construct", "car", "product", "disease", "antigen", "hla",
                "study", "origident", "sample", "specimen", "toxicity", "maxresponse",
            )
            selected = list(dict.fromkeys(
                field for field in obs_fields
                if field == patient_field
                or any(token in re.sub(r"[^a-z0-9]", "", field.lower()) for token in tokens)
            ))[:MAX_METADATA_COLUMNS]
            columns = {
                field: _read_obs_column(obs, field, h5py)
                for field in selected
            }
            cell_count = len(columns.get(patient_field, []))
            if not cell_count:
                result["status"] = "empty_patient_identifier_column"
                result["obs_field_names"] = obs_fields
                return result
            bad_lengths = {
                field: len(values) for field, values in columns.items()
                if len(values) != cell_count
            }
            if bad_lengths:
                raise ValueError(f"AnnData obs column lengths differ: {bad_lengths}")

            # Raw patient keys remain in memory only; never persist or emit identifiers.
            patients: dict[str, dict[str, set[str]]] = {}
            for row_index, key in enumerate(columns[patient_field]):
                if not key:
                    continue
                values = patients.setdefault(
                    key, {field: set() for field in selected if field != patient_field}
                )
                for field in selected:
                    if field == patient_field:
                        continue
                    value = columns[field][row_index]
                    if value:
                        values[field].add(value)

            patient_rows = []
            conflicts = {field: 0 for field in selected if field != patient_field}
            nonmissing = {field: 0 for field in selected if field != patient_field}
            for patient_index, values in enumerate(patients.values(), start=1):
                # Stable synthetic row key for the in-memory summary only; never emit source IDs.
                row = {"patient_id": f"SCREEN_ROW_{patient_index:08d}"}
                for field, observed in values.items():
                    if len(observed) > 1:
                        conflicts[field] += 1
                        row[field] = ""
                    elif observed:
                        nonmissing[field] += 1
                        row[field] = next(iter(observed))
                    else:
                        row[field] = ""
                patient_rows.append(row)

            metadata_columns = [
                "patient_id", *[field for field in selected if field != patient_field]
            ]
            result.update({
                "status": "success",
                "patient_identifier_source_field": patient_field,
                "cell_metadata_row_count": cell_count,
                "unique_patient_count": len(patients),
                "metadata_fields_extracted": [field for field in selected if field != patient_field],
                "nonmissing_patient_count_by_field": nonmissing,
                "patient_field_conflict_counts": conflicts,
                "patient_field_conflict_total": sum(conflicts.values()),
                "range_requests": reader.range_request_count,
                "range_bytes_transferred": reader.bytes_transferred,
                "source_file_bytes_not_downloaded": max(0, size_bytes - reader.bytes_transferred),
                "range_read_policy": (
                    f"HTTP Range only; maximum {reader.max_transferred_bytes} bytes; "
                    "only AnnData obs metadata columns accessed; expression matrix X not read."
                ),
                "table": {
                    "table_name": f"{file_record.get('key')}::obs patient-level aggregation",
                    "source_url": url,
                    "columns": metadata_columns,
                    "rows": patient_rows,
                },
            })
    except Exception as exc:
        result["status"] = "range_metadata_extraction_failed"
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["range_requests"] = reader.range_request_count
        result["range_bytes_transferred"] = reader.bytes_transferred
        result["source_file_bytes_not_downloaded"] = max(0, size_bytes - reader.bytes_transferred)
    finally:
        result["range_requests"] = reader.range_request_count
        result["range_bytes_transferred"] = reader.bytes_transferred
        result["source_file_bytes_not_downloaded"] = max(
            0, size_bytes - reader.bytes_transferred
        )
        try:
            reader.close()
        except Exception:
            pass
    return result
