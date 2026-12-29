#!/usr/bin/env python3
"""Validação do lote ZIP, manifesto e WAVs do piloto de voz (ADR 0035 §§7–9).

O `manifest.json` validado aqui é um manifesto técnico pseudonimizado, sem dados
pessoais diretos (nome, e-mail, conta, localização, IP). Somente biblioteca padrão.
Recebe bytes/arquivos já limitados e devolve códigos curtos de erro; nunca registra
áudio, transcrições ou strings do manifesto.
"""
from __future__ import annotations

import array
import hashlib
import io
import json
import math
import re
import stat
import struct
import sys
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

# Limites do contrato (ADR 0035 §7 / ContributionPolicy do app), em bytes.
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
MAX_WAV_BYTES = 1_500_000
MAX_MANIFEST_BYTES = 64 * 1024
MAX_ENTRIES = 20
MAX_COMPRESSION_RATIO = 50.0

SAMPLE_RATE_HZ = 16000
CHANNELS = 1
BITS_PER_SAMPLE = 16
BYTES_PER_SAMPLE = 2
FRAME_MS = 20
VAD_FRAME_SAMPLES = SAMPLE_RATE_HZ * FRAME_MS // 1000  # 320
CLIP_SAMPLE = 32112  # 0.98 * 32767, igual ao ContributionAnalyzer do app

CONSENT_VERSION = "piloto-2026-12-28-v3"
ACCEPTED_CONSENT_VERSIONS = frozenset({CONSENT_VERSION})
ACCEPTED_LICENSES = frozenset({"CC0-1.0"})
ACCEPTED_RAW_AUDIO = frozenset({"private"})
# Modelo empacotado no app durante o piloto (MicroWakeWordModel.SHA256).
ACCEPTED_WAKE_MODELS = {
    "oi_lume_v3": "d54134d4b0667eb02ce2842b981059c737439cde251ae07d56b6a9bc71336706",
}

MAX_PHRASE_MS = 5000
MIN_PHRASE_MS = 300
MIN_AMBIENT_MS = 2500
MAX_AMBIENT_MS = 3500
MIN_VAD_SPEECH_MS = 200
MAX_CLIPPED_RATIO = 0.01
SPEECH_MIN_PEAK_DBFS = -40.0
SPEECH_MIN_RMS_DBFS = -50.0
SPEECH_SILENCE_DBFS = -60.0
AMBIENT_MIN_RMS_DBFS = -60.0
AMBIENT_MAX_SPEECH_PERCENT = 80
SILENCE_DBFS = -120.0
TOL_DURATION_MS = 100.0
TOL_DBFS = 1.0
TOL_CLIPPED_RATIO = 0.0001
TOL_VAD_MS = 100.0

# Roteiro fixo (ADR 0035 §6), idêntico ao ContributionScript do app:
# 5 positivos (3 perto, 2 a ~1 m), 13 negativas hard-negative agrupadas por família
# fonética e ambiente opcional no campo top-level.
CLIP_SPECS: tuple[dict[str, str], ...] = (
    {"id": "p1_near", "kind": "positive", "phrase_id": "oi_lume", "condition": "near"},
    {"id": "p2_near", "kind": "positive", "phrase_id": "oi_lume", "condition": "near"},
    {"id": "p3_near", "kind": "positive", "phrase_id": "oi_lume", "condition": "near"},
    {"id": "p4_meter", "kind": "positive", "phrase_id": "oi_lume", "condition": "one_meter"},
    {"id": "p5_meter", "kind": "positive", "phrase_id": "oi_lume", "condition": "one_meter"},
    {"id": "n1_lume", "kind": "negative", "phrase_id": "lume", "condition": "near"},
    {"id": "n6_olume", "kind": "negative", "phrase_id": "o_lume", "condition": "near"},
    {"id": "n7_eilume", "kind": "negative", "phrase_id": "ei_lume", "condition": "near"},
    {"id": "n2_volume", "kind": "negative", "phrase_id": "volume", "condition": "near"},
    {"id": "n8_ovolume", "kind": "negative", "phrase_id": "o_volume", "condition": "near"},
    {"id": "n3_luma", "kind": "negative", "phrase_id": "oi_luma", "condition": "near"},
    {"id": "n9_lula", "kind": "negative", "phrase_id": "oi_lula", "condition": "near"},
    {"id": "n10_lucas", "kind": "negative", "phrase_id": "oi_lucas", "condition": "near"},
    {"id": "n11_luana", "kind": "negative", "phrase_id": "oi_luana", "condition": "near"},
    {"id": "n12_ilumina", "kind": "negative", "phrase_id": "oi_ilumina", "condition": "near"},
    {"id": "n5_ligaluz", "kind": "negative", "phrase_id": "liga_a_luz", "condition": "near"},
    {"id": "n13_apagaluz", "kind": "negative", "phrase_id": "apaga_a_luz", "condition": "near"},
    {"id": "n4_tudobem", "kind": "negative", "phrase_id": "oi_tudo_bem", "condition": "near"},
)
AMBIENT_SPEC: dict[str, str] = {
    "id": "ambient",
    "kind": "ambient",
    "phrase_id": "ambient",
    "condition": "ambient",
}
ALL_SPECS = CLIP_SPECS + (AMBIENT_SPEC,)

# Textos apenas para o sinalizador opcional de ASR local (não vão ao manifesto).
PHRASE_TEXT = {
    "oi_lume": "oi lume",
    "lume": "lume",
    "o_lume": "o lume",
    "ei_lume": "ei lume",
    "volume": "volume",
    "o_volume": "o volume",
    "oi_luma": "oi luma",
    "oi_lula": "oi lula",
    "oi_lucas": "oi lucas",
    "oi_luana": "oi luana",
    "oi_ilumina": "oi ilumina",
    "liga_a_luz": "liga a luz",
    "apaga_a_luz": "apaga a luz",
    "oi_tudo_bem": "oi tudo bem",
}

_MANIFEST_KEYS = frozenset(
    {
        "schema_version",
        "batch_id",
        "session_id",
        "install_id",
        "consent",
        "app",
        "wake_model",
        "device",
        "capture",
        "clips",
        "ambient",
    }
)
_CONSENT_KEYS = frozenset({"version", "license", "raw_audio", "accepted_at"})
_APP_KEYS = frozenset({"version_name", "version_code"})
_MODEL_KEYS = frozenset({"name", "sha256"})
_DEVICE_KEYS = frozenset({"model", "android_api"})
_CAPTURE_KEYS = frozenset({"sample_rate_hz", "channels", "encoding", "source", "path"})
_CLIP_KEYS = frozenset(
    {
        "id",
        "kind",
        "phrase_id",
        "condition",
        "file",
        "duration_ms",
        "peak_dbfs",
        "rms_dbfs",
        "clipped_ratio",
        "vad_speech_ms",
        "sha256",
    }
)
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UTC_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_UUID4 = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
_VERSION_NAME = re.compile(r"^[0-9A-Za-z._+-]{1,32}$")
_MODEL_NAME = re.compile(r"^[a-z0-9_]{1,32}$")
_DEVICE_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$")
_PATH_SAFE = re.compile(r"^[A-Za-z0-9._/-]+$")


class ValidationError(Exception):
    """Erro curto de validação (code é o contrato HTTP; reason é slug interno)."""

    def __init__(self, code: str, reason: str):
        super().__init__(f"{code}:{reason}")
        self.code = code
        self.reason = reason


def _fail(code: str, reason: str) -> None:
    raise ValidationError(code, reason)


def _is_int(value: Any) -> bool:
    return type(value) is int


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _check_keys(obj: Any, expected: frozenset[str], code: str, reason: str) -> dict[str, Any]:
    if not isinstance(obj, dict) or set(obj.keys()) != expected:
        _fail(code, reason)
    return obj


def _check_str(value: Any, pattern: re.Pattern[str], code: str, reason: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        _fail(code, reason)
    return value


def _check_uuid4(value: Any, code: str, reason: str) -> str:
    return _check_str(value, _UUID4, code, reason)


def _check_sha256(value: Any, code: str, reason: str) -> str:
    return _check_str(value, _HEX64, code, reason)


def _check_int(value: Any, lo: int, hi: int, code: str, reason: str) -> int:
    if not _is_int(value) or not (lo <= value <= hi):
        _fail(code, reason)
    return value


def _check_dbfs(value: Any, code: str, reason: str) -> float:
    if not _is_number(value):
        _fail(code, reason)
    value = float(value)
    if not math.isfinite(value) or not (-120.0 <= value <= 0.0):
        _fail(code, reason)
    return value


def _check_ratio(value: Any, code: str, reason: str) -> float:
    if not _is_number(value):
        _fail(code, reason)
    value = float(value)
    if not math.isfinite(value) or not (0.0 <= value <= 1.0):
        _fail(code, reason)
    return value


def _parse_utc(value: Any, code: str, reason: str) -> str:
    if not isinstance(value, str) or _UTC_Z.fullmatch(value) is None:
        _fail(code, reason)
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        _fail(code, reason)
    return value


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> None:
    raise ValueError(f"nonfinite:{value}")


def parse_json_strict(raw: bytes) -> Any:
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > MAX_MANIFEST_BYTES:
        _fail("BAD_MANIFEST", "manifest_too_large")
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        _fail("BAD_MANIFEST", "manifest_not_utf8")
    try:
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite,
        )
    except (ValueError, RecursionError):
        _fail("BAD_MANIFEST", "invalid_json")


def _validate_clip_record(record: Any, spec: dict[str, str]) -> dict[str, Any]:
    code = "BAD_MANIFEST"
    rec = _check_keys(record, _CLIP_KEYS, code, "clip_fields")
    if rec["id"] != spec["id"]:
        _fail(code, "clip_id")
    if rec["kind"] != spec["kind"] or rec["phrase_id"] != spec["phrase_id"] or rec["condition"] != spec["condition"]:
        _fail(code, "clip_enum")
    if rec["file"] != f"clips/{spec['id']}.wav":
        _fail(code, "clip_file")
    ambient = spec["kind"] == "ambient"
    lo_ms, hi_ms = (MIN_AMBIENT_MS, MAX_AMBIENT_MS) if ambient else (MIN_PHRASE_MS, MAX_PHRASE_MS)
    duration_ms = _check_int(rec["duration_ms"], lo_ms, hi_ms, code, "clip_duration")
    peak = _check_dbfs(rec["peak_dbfs"], code, "clip_peak")
    rms = _check_dbfs(rec["rms_dbfs"], code, "clip_rms")
    clipped = _check_ratio(rec["clipped_ratio"], code, "clip_clipped")
    vad = _check_int(rec["vad_speech_ms"], 0, max(MAX_PHRASE_MS, MAX_AMBIENT_MS), code, "clip_vad")
    if vad > duration_ms:
        _fail(code, "clip_vad")
    sha = _check_sha256(rec["sha256"], code, "clip_sha256")
    return {
        "id": spec["id"],
        "kind": spec["kind"],
        "phrase_id": spec["phrase_id"],
        "condition": spec["condition"],
        "file": rec["file"],
        "duration_ms": duration_ms,
        "peak_dbfs": peak,
        "rms_dbfs": rms,
        "clipped_ratio": clipped,
        "vad_speech_ms": vad,
        "sha256": sha,
    }


def validate_manifest(manifest: Any) -> dict[str, Any]:
    """Valida schema/versão/enums/limites fechados do manifesto (sem campos extras)."""
    code = "BAD_MANIFEST"
    obj = _check_keys(manifest, _MANIFEST_KEYS, code, "manifest_fields")
    if not _is_int(obj["schema_version"]) or obj["schema_version"] != 1:
        _fail(code, "schema_version")
    batch_id = _check_uuid4(obj["batch_id"], code, "batch_id")
    session_id = _check_uuid4(obj["session_id"], code, "session_id")
    install_id = _check_uuid4(obj["install_id"], code, "install_id")

    consent = _check_keys(obj["consent"], _CONSENT_KEYS, code, "consent_fields")
    if not isinstance(consent["version"], str) or consent["version"] not in ACCEPTED_CONSENT_VERSIONS:
        _fail("CONSENT_VERSION", "consent_version")
    if not isinstance(consent["license"], str) or consent["license"] not in ACCEPTED_LICENSES:
        _fail(code, "consent_license")
    if not isinstance(consent["raw_audio"], str) or consent["raw_audio"] not in ACCEPTED_RAW_AUDIO:
        _fail(code, "consent_raw_audio")
    accepted_at = _parse_utc(consent["accepted_at"], code, "consent_accepted_at")

    app = _check_keys(obj["app"], _APP_KEYS, code, "app_fields")
    version_name = _check_str(app["version_name"], _VERSION_NAME, code, "app_version_name")
    version_code = _check_int(app["version_code"], 1, 10_000_000, code, "app_version_code")

    model = _check_keys(obj["wake_model"], _MODEL_KEYS, code, "model_fields")
    model_name = _check_str(model["name"], _MODEL_NAME, code, "wake_model_name")
    model_sha = _check_sha256(model["sha256"], code, "wake_model_sha256")
    if ACCEPTED_WAKE_MODELS.get(model_name) != model_sha:
        _fail(code, "wake_model")

    device = _check_keys(obj["device"], _DEVICE_KEYS, code, "device_fields")
    device_model = _check_str(device["model"], _DEVICE_MODEL, code, "device_model")
    android_api = _check_int(device["android_api"], 21, 100, code, "android_api")

    capture = _check_keys(obj["capture"], _CAPTURE_KEYS, code, "capture_fields")
    if not _is_int(capture["sample_rate_hz"]) or capture["sample_rate_hz"] != SAMPLE_RATE_HZ:
        _fail(code, "capture_sample_rate")
    if not _is_int(capture["channels"]) or capture["channels"] != CHANNELS:
        _fail(code, "capture_channels")
    if capture["encoding"] != "pcm_s16le" or capture["source"] != "AudioRecord" or capture["path"] != "kws_fanout":
        _fail(code, "capture_enum")

    raw_clips = obj["clips"]
    if not isinstance(raw_clips, list) or len(raw_clips) != len(CLIP_SPECS):
        _fail(code, "clips_count")
    clips: list[dict[str, Any]] = []
    for item, spec in zip(raw_clips, CLIP_SPECS):
        clips.append(_validate_clip_record(item, spec))

    ambient_raw = obj["ambient"]
    ambient = None if ambient_raw is None else _validate_clip_record(ambient_raw, AMBIENT_SPEC)

    seen: set[str] = set()
    for clip in clips + ([ambient] if ambient is not None else []):
        if clip["sha256"] in seen:
            _fail("DUPLICATE", "duplicate_clip")
        seen.add(clip["sha256"])

    return {
        "schema_version": 1,
        "batch_id": batch_id,
        "session_id": session_id,
        "install_id": install_id,
        "consent": {
            "version": consent["version"],
            "license": consent["license"],
            "raw_audio": consent["raw_audio"],
            "accepted_at": accepted_at,
        },
        "app": {"version_name": version_name, "version_code": version_code},
        "wake_model": {"name": model_name, "sha256": model_sha},
        "device": {"model": device_model, "android_api": android_api},
        "capture": {
            "sample_rate_hz": SAMPLE_RATE_HZ,
            "channels": CHANNELS,
            "encoding": "pcm_s16le",
            "source": "AudioRecord",
            "path": "kws_fanout",
        },
        "clips": clips,
        "ambient": ambient,
    }


def _check_safe_zip_name(name: str) -> None:
    if (
        not name
        or name.startswith("/")
        or name.endswith("/")
        or "\\" in name
        or "\x00" in name
        or _PATH_SAFE.fullmatch(name) is None
    ):
        _fail("BAD_ZIP", "unsafe_name")
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        _fail("BAD_ZIP", "unsafe_path")


def _inspect_archive(data: bytes) -> tuple[zipfile.ZipFile, dict[str, zipfile.ZipInfo]]:
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        _fail("BAD_ZIP", "empty")
    if len(data) > MAX_ZIP_BYTES:
        _fail("TOO_LARGE", "zip")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, OSError):
        _fail("BAD_ZIP", "invalid_zip")
    try:
        infos = zf.infolist()
        if not infos:
            _fail("BAD_ZIP", "empty_zip")
        if len(infos) > MAX_ENTRIES:
            _fail("BAD_ZIP", "too_many_entries")
        by_name: dict[str, zipfile.ZipInfo] = {}
        total_uncompressed = 0
        total_compressed = 0
        for info in infos:
            name = info.filename
            _check_safe_zip_name(name)
            if name in by_name:
                _fail("BAD_ZIP", "duplicate_entry")
            by_name[name] = info
            # Bits 0 (criptografia tradicional) e 6 (strong encryption).
            if info.flag_bits & 0x41:
                _fail("BAD_ZIP", "encrypted")
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                _fail("BAD_ZIP", "unsupported_compression")
            mode = (info.external_attr >> 16) & 0xFFFF
            file_type = stat.S_IFMT(mode)
            if file_type not in (0, stat.S_IFREG):
                _fail("BAD_ZIP", "symlink_or_special_file")
            if info.file_size < 0 or info.compress_size < 0:
                _fail("BAD_ZIP", "bad_sizes")
            if info.file_size > MAX_WAV_BYTES:
                _fail("TOO_LARGE", "entry")
            total_uncompressed += info.file_size
            total_compressed += info.compress_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                _fail("TOO_LARGE", "uncompressed")
            if info.file_size > 0:
                if info.compress_size == 0:
                    _fail("BAD_ZIP", "zip_bomb")
                if info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
                    _fail("BAD_ZIP", "zip_bomb")
        if total_uncompressed > 0:
            if total_compressed == 0 or total_uncompressed / total_compressed > MAX_COMPRESSION_RATIO:
                _fail("BAD_ZIP", "zip_bomb")
        return zf, by_name
    except Exception:
        zf.close()
        raise


def _read_entry(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int, code: str, reason: str) -> bytes:
    if info.file_size > limit:
        _fail(code, reason)
    try:
        raw = zf.read(info)
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, OSError, NotImplementedError):
        _fail("BAD_ZIP", "corrupt_entry")
    if len(raw) != info.file_size or len(raw) > limit:
        _fail("BAD_ZIP", "size_mismatch")
    return raw


def _manifest_from_open_zip(zf: zipfile.ZipFile, by_name: dict[str, zipfile.ZipInfo]) -> dict[str, Any]:
    if "manifest.json" not in by_name:
        _fail("BAD_MANIFEST", "manifest_missing")
    info = by_name["manifest.json"]
    if info.file_size > MAX_MANIFEST_BYTES:
        _fail("BAD_MANIFEST", "manifest_too_large")
    raw = _read_entry(zf, info, MAX_MANIFEST_BYTES, "BAD_MANIFEST", "manifest_too_large")
    manifest = validate_manifest(parse_json_strict(raw))
    expected = {"manifest.json"} | {f"clips/{spec['id']}.wav" for spec in CLIP_SPECS}
    if manifest["ambient"] is not None:
        expected.add("clips/ambient.wav")
    if set(by_name.keys()) != expected:
        _fail("BAD_ZIP", "entries_mismatch")
    return manifest


def read_manifest_from_zip(data: bytes) -> dict[str, Any]:
    """Leitura segura e limitada do manifesto (para rate limit/dedupe no POST)."""
    zf, by_name = _inspect_archive(data)
    try:
        return _manifest_from_open_zip(zf, by_name)
    finally:
        zf.close()


def _decode_wav(data: bytes) -> array.array:
    if not isinstance(data, (bytes, bytearray)):
        _fail("BAD_AUDIO", "not_bytes")
    if len(data) > MAX_WAV_BYTES:
        _fail("TOO_LARGE", "wav")
    if len(data) < 44:
        _fail("BAD_AUDIO", "wav_short")
    try:
        (
            riff,
            riff_size,
            wave,
            fmt,
            fmt_size,
            audio_format,
            channels,
            sample_rate,
            byte_rate,
            block_align,
            bits,
            data_mark,
            data_size,
        ) = struct.unpack_from("<4sI4s4sIHHIIHH4sI", data, 0)
    except struct.error:
        _fail("BAD_AUDIO", "wav_header")
    if (
        riff != b"RIFF"
        or wave != b"WAVE"
        or fmt != b"fmt "
        or fmt_size != 16
        or data_mark != b"data"
        or audio_format != 1
        or channels != CHANNELS
        or sample_rate != SAMPLE_RATE_HZ
        or byte_rate != SAMPLE_RATE_HZ * CHANNELS * BYTES_PER_SAMPLE
        or block_align != CHANNELS * BYTES_PER_SAMPLE
        or bits != BITS_PER_SAMPLE
        or riff_size != len(data) - 8
        or data_size != len(data) - 44
        or data_size == 0
        or data_size % BYTES_PER_SAMPLE != 0
    ):
        _fail("BAD_AUDIO", "wav_format")
    samples = array.array("h")
    samples.frombytes(bytes(data[44:]))
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def _round1(value: float) -> float:
    return round(value * 10.0) / 10.0


def _round4(value: float) -> float:
    return round(value * 10_000.0) / 10_000.0


def _dbfs(linear: float) -> float:
    return SILENCE_DBFS if linear <= 1e-6 else 20.0 * math.log10(linear)


def _vad_speech_ms(samples: array.array) -> int:
    """VAD por energia idêntico ao ContributionAnalyzer.speechMs do app.

    Quadros de 20 ms (320 amostras); frames = size // 320; piso no índice
    int(frames * 0.1) da lista ordenada; threshold = min(max(piso + 8, -55), pico - 10)
    limitado a >= -70; conta quadros com db >= threshold E db > -40 dBFS.
    """
    n = len(samples)
    if n < VAD_FRAME_SAMPLES:
        return 0
    frames = n // VAD_FRAME_SAMPLES
    dbs: list[float] = []
    peak = -120.0
    for i in range(frames):
        start = i * VAD_FRAME_SAMPLES
        total = 0.0
        for j in range(start, start + VAD_FRAME_SAMPLES):
            f = samples[j] / 32768.0
            total += f * f
        db = _dbfs(math.sqrt(total / VAD_FRAME_SAMPLES))
        dbs.append(db)
        if db > peak:
            peak = db
    ordered = sorted(dbs)
    floor_index = int(frames * 0.1)
    floor_index = max(0, min(floor_index, frames - 1))
    floor = ordered[floor_index]
    threshold = min(max(floor + 8.0, -55.0), peak - 10.0)
    threshold = max(threshold, -70.0)
    speech_frames = 0
    for db in dbs:
        if db >= threshold and db > -40.0:
            speech_frames += 1
    return speech_frames * FRAME_MS


def _app_stats(samples: array.array) -> dict[str, Any]:
    """Métricas arredondadas exatamente como ContributionAnalyzer.stats do app."""
    n = len(samples)
    duration_ms = (n * 1000) // SAMPLE_RATE_HZ
    peak = 0
    clipped = 0
    sum_sq = 0.0
    for s in samples:
        a = -s if s < 0 else s
        if a > peak:
            peak = a
        if a >= CLIP_SAMPLE:
            clipped += 1
        f = s / 32768.0
        sum_sq += f * f
    peak_linear = peak / 32768.0
    rms_linear = math.sqrt(sum_sq / n) if n else 0.0
    return {
        "duration_ms": duration_ms,
        "peak_dbfs": _round1(_dbfs(peak_linear)),
        "rms_dbfs": _round1(_dbfs(rms_linear)),
        "clipped_ratio": _round4(clipped / n if n else 0.0),
        "vad_speech_ms": _vad_speech_ms(samples),
    }


def analyze_wav(data: bytes) -> dict[str, Any]:
    """Decodifica/mede um WAV PCM16 16 kHz mono com as métricas do app."""
    return _app_stats(_decode_wav(data))


def validate_clip_audio(
    data: bytes, spec: dict[str, str], claimed: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Valida cabeçalho/duração/qualidade/VAD do app e confere o manifesto."""
    stats = analyze_wav(data)
    duration_ms = stats["duration_ms"]
    peak = stats["peak_dbfs"]
    rms = stats["rms_dbfs"]
    clipped = stats["clipped_ratio"]
    vad = stats["vad_speech_ms"]

    if spec["kind"] == "ambient":
        if duration_ms < MIN_AMBIENT_MS or duration_ms > MAX_AMBIENT_MS:
            _fail("BAD_AUDIO", "ambient_duration")
    else:
        if duration_ms < MIN_PHRASE_MS or duration_ms > MAX_PHRASE_MS:
            _fail("BAD_AUDIO", "duration_out_of_range")
    if clipped >= MAX_CLIPPED_RATIO:
        _fail("BAD_AUDIO", "clipped")

    if spec["kind"] == "ambient":
        if rms <= AMBIENT_MIN_RMS_DBFS:
            _fail("BAD_AUDIO", "ambient_silence")
        if duration_ms > 0 and vad * 100 > duration_ms * AMBIENT_MAX_SPEECH_PERCENT:
            _fail("BAD_AUDIO", "ambient_speech_predominant")
    else:
        if peak <= SPEECH_SILENCE_DBFS or rms <= SPEECH_SILENCE_DBFS:
            _fail("BAD_AUDIO", "silence")
        if peak < SPEECH_MIN_PEAK_DBFS or rms < SPEECH_MIN_RMS_DBFS:
            _fail("BAD_AUDIO", "too_quiet")
        if vad < MIN_VAD_SPEECH_MS:
            _fail("BAD_AUDIO", "no_speech")

    if claimed is not None:
        if abs(float(claimed["duration_ms"]) - duration_ms) > TOL_DURATION_MS:
            _fail("BAD_AUDIO", "duration_mismatch")
        if abs(float(claimed["peak_dbfs"]) - peak) > TOL_DBFS:
            _fail("BAD_AUDIO", "peak_mismatch")
        if abs(float(claimed["rms_dbfs"]) - rms) > TOL_DBFS:
            _fail("BAD_AUDIO", "rms_mismatch")
        if abs(float(claimed["clipped_ratio"]) - clipped) > TOL_CLIPPED_RATIO:
            _fail("BAD_AUDIO", "clipped_mismatch")
        if abs(float(claimed["vad_speech_ms"]) - vad) > TOL_VAD_MS:
            _fail("BAD_AUDIO", "vad_mismatch")

    return dict(stats)


def validate_zip_bytes(data: bytes) -> dict[str, Any]:
    """Validação estrutural completa: ZIP + manifesto + WAVs/hashes/métricas."""
    zip_sha = hashlib.sha256(bytes(data)).hexdigest()
    zf, by_name = _inspect_archive(data)
    try:
        manifest = _manifest_from_open_zip(zf, by_name)
        clips_out: list[dict[str, Any]] = []
        ambient_out: dict[str, Any] | None = None
        for record, spec in [(c, s) for c, s in zip(manifest["clips"], CLIP_SPECS)] + (
            [(manifest["ambient"], AMBIENT_SPEC)] if manifest["ambient"] is not None else []
        ):
            file_path = f"clips/{spec['id']}.wav"
            raw = _read_entry(zf, by_name[file_path], MAX_WAV_BYTES, "BAD_AUDIO", "wav_too_large")
            metrics = validate_clip_audio(raw, spec, record)
            # O app calcula SHA-256 sobre o PCM16 (sem o cabeçalho RIFF de 44 bytes).
            # O hash do WAV inteiro também é aceito por compatibilidade com o texto do ADR,
            # mas o índice/hashes canônicos guardam o SHA do PCM.
            pcm_sha = hashlib.sha256(raw[44:]).hexdigest()
            wav_sha = hashlib.sha256(raw).hexdigest()
            if record["sha256"] not in (pcm_sha, wav_sha):
                _fail("BAD_AUDIO", "wav_sha_mismatch")
            out = {
                "id": spec["id"],
                "kind": spec["kind"],
                "phrase_id": spec["phrase_id"],
                "condition": spec["condition"],
                "file": file_path,
                "sha256": pcm_sha,
                **metrics,
            }
            if spec["kind"] == "ambient":
                ambient_out = out
            else:
                clips_out.append(out)
    finally:
        zf.close()
    total_uncompressed = sum(info.file_size for info in by_name.values())
    return {
        "manifest": manifest,
        "clips": clips_out,
        "ambient": ambient_out,
        "zip_sha256": zip_sha,
        "zip_size": len(data),
        "uncompressed_size": total_uncompressed,
    }


def validate_zip_file(path: Path) -> dict[str, Any]:
    try:
        size = path.stat().st_size
    except OSError:
        _fail("BAD_ZIP", "unreadable")
    if size > MAX_ZIP_BYTES:
        _fail("TOO_LARGE", "zip")
    try:
        data = path.read_bytes()
    except OSError:
        _fail("BAD_ZIP", "unreadable")
    return validate_zip_bytes(data)
