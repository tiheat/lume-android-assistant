"""Fixtures sintéticas dos testes (nenhum áudio real/privado)."""
from __future__ import annotations

import hashlib
import io
import json
import math
import random
import struct
import uuid
import zipfile
from pathlib import Path

import validate

SR = 16000
FIXED_ZIP_TIME = (2026, 12, 26, 18, 0, 0)
CONSENT_VERSION = "piloto-2026-12-28-v2"


def det_uuid(label: str) -> str:
    digest = hashlib.sha256(label.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest[:16], version=4))


def pcm_to_wav(samples: list[int]) -> bytes:
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + len(pcm),
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        SR,
        SR * 2,
        2,
        16,
        b"data",
        len(pcm),
    )
    return header + pcm


def pcm_bytes(wav: bytes) -> bytes:
    """PCM16 sem o cabeçalho RIFF de 44 bytes (o que o app hasheia)."""
    return wav[44:]


def pcm_sha256(wav: bytes) -> str:
    return hashlib.sha256(pcm_bytes(wav)).hexdigest()


def speech_samples(duration_ms: int = 700, seed: int = 1, amp: int = 9000) -> list[int]:
    n = duration_ms * SR // 1000
    rng = random.Random(seed)
    start = n * 80 // duration_ms
    end = n * (duration_ms - 120) // duration_ms
    out: list[int] = []
    for i in range(n):
        value = rng.randint(-12, 12)
        if start <= i < end:
            t = i / SR
            # Fala sintética com harmônicos e envelope suave.
            value += int(amp * 0.72 * math.sin(2 * math.pi * 173 * t))
            value += int(amp * 0.28 * math.sin(2 * math.pi * 311 * t))
        out.append(max(-32768, min(32767, value)))
    return out


def ambient_samples(duration_ms: int = 3000, seed: int = 7) -> list[int]:
    n = duration_ms * SR // 1000
    rng = random.Random(seed)
    out: list[int] = []
    for i in range(n):
        # Ruído tipo ambiente/TV, sem rajadas de fala.
        slow = int(120 * math.sin(2 * math.pi * 0.7 * i / SR))
        value = rng.randint(-500, 500) + slow
        out.append(max(-32768, min(32767, value)))
    return out


def wav_speech(duration_ms: int = 700, seed: int = 1, amp: int = 9000) -> bytes:
    return pcm_to_wav(speech_samples(duration_ms, seed, amp))


def wav_ambient(duration_ms: int = 3000, seed: int = 7) -> bytes:
    return pcm_to_wav(ambient_samples(duration_ms, seed))


def wav_clipped(duration_ms: int = 700, seed: int = 1) -> bytes:
    samples = speech_samples(duration_ms, seed, amp=9000)
    # Força clipping em >1% das amostras.
    step = max(1, len(samples) // 100)
    for i in range(0, len(samples), step):
        samples[i] = 32600
        if i + 1 < len(samples):
            samples[i + 1] = -32600
    return pcm_to_wav(samples)


def wav_quiet(duration_ms: int = 700, seed: int = 1) -> bytes:
    # Pico ~-50 dBFS e RMS ~-53 dBFS: acima do silêncio (-60), mas "muito baixo".
    n = duration_ms * SR // 1000
    samples = [
        int(100 * math.sin(2 * math.pi * 180.0 * i / SR)) for i in range(n)
    ]
    return pcm_to_wav(samples)


def wav_noise(duration_ms: int = 700, seed: int = 1) -> bytes:
    rng = random.Random(seed)
    return pcm_to_wav([rng.randint(-500, 500) for _ in range(duration_ms * SR // 1000)])


def wav_speech_ambient(seed: int = 1) -> bytes:
    # 3 s com fala predominante (para rejeitar ambiente com fala).
    samples = speech_samples(duration_ms=3000, seed=seed, amp=9000)
    return pcm_to_wav(samples)


# Vetor golden fixo do app (500 ms: 5 quadros silêncio + 15 quadros de tom 180 Hz
# amplitude 9000 + 5 silêncio; PCM16 16 kHz mono). Valores esperados hardcoded,
# calculados conforme ContributionAnalyzer (não via validate.analyze_wav).
GOLDEN_WAV_BYTES = 16044
GOLDEN_PCM_SHA256 = "d90cbbabe43d5a16ce06fb12e46159d83fcc38717f5dc9e7b1317f68039fb22c"
GOLDEN_STATS = {
    "duration_ms": 500,
    "peak_dbfs": -11.2,
    "rms_dbfs": -16.5,
    "clipped_ratio": 0.0,
    "vad_speech_ms": 300,
}


def golden_wav() -> bytes:
    frame = 320
    tone = [
        int(9000 * math.sin(2 * math.pi * 180.0 * i / SR))
        for i in range(frame * 15)
    ]
    pcm = [0] * (frame * 5) + tone + [0] * (frame * 5)
    return pcm_to_wav(pcm)


def framed_wav(speech_frames: int, total_frames: int = 150, amp: int = 8000) -> bytes:
    """150 quadros de 20 ms (3 s): silêncio + N quadros de tom + silêncio.

    O VAD do app conta exatamente os N quadros de tom (db > -40 e >= threshold):
    speech_frames=120 => 2400 ms (80% de 3000 ms).
    """
    if speech_frames > total_frames:
        raise ValueError("speech_frames > total_frames")
    frame_samples = SR * 20 // 1000  # 320
    silent = total_frames - speech_frames
    lead = min(20, silent)
    tone = [
        int(amp * math.sin(2 * math.pi * 180.0 * i / SR))
        for i in range(speech_frames * frame_samples)
    ]
    samples = [0] * (lead * frame_samples) + tone + [0] * ((silent - lead) * frame_samples)
    return pcm_to_wav(samples)


def make_batch_parts(
    *,
    key: str = "default",
    install_id: str | None = None,
    session_id: str | None = None,
    batch_id: str | None = None,
    seed: int = 1,
    include_ambient: bool = False,
    clip_duration_ms: int = 700,
    wav_overrides: dict[str, bytes] | None = None,
    ambient_override: bytes | None = None,
) -> tuple[dict, dict[str, bytes]]:
    overrides = wav_overrides or {}
    install_id = install_id or det_uuid(f"install:{key}")
    session_id = session_id or det_uuid(f"session:{key}")
    batch_id = batch_id or det_uuid(f"batch:{key}")
    files: dict[str, bytes] = {}
    clips = []
    for idx, spec in enumerate(validate.CLIP_SPECS):
        path = f"clips/{spec['id']}.wav"
        wav = overrides.get(spec["id"])
        if wav is None:
            wav = wav_speech(duration_ms=clip_duration_ms, seed=seed * 100 + idx)
        files[path] = wav
        metrics = validate.analyze_wav(wav)
        clips.append(
            {
                "id": spec["id"],
                "kind": spec["kind"],
                "phrase_id": spec["phrase_id"],
                "condition": spec["condition"],
                "file": path,
                "duration_ms": metrics["duration_ms"],
                "peak_dbfs": metrics["peak_dbfs"],
                "rms_dbfs": metrics["rms_dbfs"],
                "clipped_ratio": metrics["clipped_ratio"],
                "vad_speech_ms": metrics["vad_speech_ms"],
                "sha256": pcm_sha256(wav),
            }
        )
    ambient = None
    if include_ambient:
        path = "clips/ambient.wav"
        wav = ambient_override if ambient_override is not None else wav_ambient(seed=seed * 97)
        files[path] = wav
        metrics = validate.analyze_wav(wav)
        ambient = {
            "id": "ambient",
            "kind": "ambient",
            "phrase_id": "ambient",
            "condition": "ambient",
            "file": path,
            "duration_ms": metrics["duration_ms"],
            "peak_dbfs": metrics["peak_dbfs"],
            "rms_dbfs": metrics["rms_dbfs"],
            "clipped_ratio": metrics["clipped_ratio"],
            "vad_speech_ms": metrics["vad_speech_ms"],
            "sha256": pcm_sha256(wav),
        }
    manifest = {
        "schema_version": 1,
        "batch_id": batch_id,
        "session_id": session_id,
        "install_id": install_id,
        "consent": {
            "version": CONSENT_VERSION,
            "license": "CC0-1.0",
            "raw_audio": "private",
            "accepted_at": "2026-12-26T18:00:00Z",
        },
        "app": {"version_name": "0.1.7", "version_code": 107},
        "wake_model": {
            "name": "oi_lume_v3",
            "sha256": "d54134d4b0667eb02ce2842b981059c737439cde251ae07d56b6a9bc71336706",
        },
        "device": {"model": "SM-A325M", "android_api": 33},
        "capture": {
            "sample_rate_hz": 16000,
            "channels": 1,
            "encoding": "pcm_s16le",
            "source": "AudioRecord",
            "path": "kws_fanout",
        },
        "clips": clips,
        "ambient": ambient,
    }
    return manifest, files


def _zip_write(zf: zipfile.ZipFile, name: str, data: bytes, compression: int, *, external_attr: int = 0o600 << 16, flag_bits: int = 0) -> None:
    info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
    info.compress_type = compression
    info.external_attr = external_attr
    info.create_system = 3
    info.flag_bits = flag_bits
    zf.writestr(info, data)


def build_zip(
    manifest: dict | None,
    files: dict[str, bytes],
    *,
    compression: int = zipfile.ZIP_DEFLATED,
    manifest_raw: bytes | None = None,
    extra_entries: dict[str, bytes] | None = None,
    extra_infos: list[tuple[str, bytes, int, int, int]] | None = None,
    omit_manifest: bool = False,
    manifest_compression: int | None = None,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        if not omit_manifest:
            if manifest_raw is not None:
                raw = manifest_raw
            else:
                raw = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
            _zip_write(
                zf,
                "manifest.json",
                raw,
                manifest_compression if manifest_compression is not None else compression,
            )
        for name, data in files.items():
            _zip_write(zf, name, data, compression)
        for name, data in (extra_entries or {}).items():
            _zip_write(zf, name, data, compression)
        for name, data, comp, ext_attr, flags in (extra_infos or []):
            _zip_write(zf, name, data, comp, external_attr=ext_attr, flag_bits=flags)
    return buf.getvalue()


def make_valid_batch(
    *,
    key: str = "default",
    install_id: str | None = None,
    session_id: str | None = None,
    batch_id: str | None = None,
    seed: int = 1,
    include_ambient: bool = False,
    compression: int = zipfile.ZIP_DEFLATED,
) -> bytes:
    manifest, files = make_batch_parts(
        key=key,
        install_id=install_id,
        session_id=session_id,
        batch_id=batch_id,
        seed=seed,
        include_ambient=include_ambient,
    )
    return build_zip(manifest, files, compression=compression)


def temp_data_dir(testcase) -> Path:
    import tempfile

    td = tempfile.TemporaryDirectory(prefix="lume-voice-test-")
    testcase.addCleanup(td.cleanup)
    return Path(td.name)
