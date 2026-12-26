import copy
import sys
import unittest
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import helpers  # noqa: E402
import validate  # noqa: E402


class ValidateTests(unittest.TestCase):
    def assert_code(self, expected, fn, reason_prefix=None):
        with self.assertRaises(validate.ValidationError) as ctx:
            fn()
        self.assertEqual(ctx.exception.code, expected, str(ctx.exception))
        if reason_prefix is not None:
            self.assertTrue(
                ctx.exception.reason.startswith(reason_prefix),
                f"{ctx.exception.reason!r} não começa com {reason_prefix!r}",
            )
        return ctx.exception

    def test_valid_batch_with_and_without_ambient(self):
        for include_ambient in (False, True):
            with self.subTest(ambient=include_ambient):
                data = helpers.make_valid_batch(key=f"ok-{include_ambient}", include_ambient=include_ambient)
                result = validate.validate_zip_bytes(data)
                manifest = result["manifest"]
                self.assertEqual(manifest["batch_id"], helpers.det_uuid(f"batch:ok-{include_ambient}"))
                self.assertEqual([c["id"] for c in result["clips"]], [s["id"] for s in validate.CLIP_SPECS])
                self.assertEqual([c["phrase_id"] for c in result["clips"]], [
                    "oi_lume", "oi_lume", "oi_lume", "oi_lume", "oi_lume",
                    "lume", "volume", "oi_luma", "oi_tudo_bem", "liga_a_luz",
                ])
                self.assertEqual(result["ambient"] is not None, include_ambient)
                self.assertEqual(result["zip_sha256"], __import__("hashlib").sha256(data).hexdigest())
                self.assertGreater(result["uncompressed_size"], 200_000)
                # leitura leve usada pelo POST
                self.assertEqual(validate.read_manifest_from_zip(data), manifest)

    def test_manifest_rejects_closed_schema_and_duplicate_keys(self):
        manifest, files = helpers.make_batch_parts(key="schema")
        cases = []

        m = copy.deepcopy(manifest); m["extra"] = 1; cases.append(("BAD_MANIFEST", "manifest_fields", m))
        m = copy.deepcopy(manifest); m["consent"]["extra"] = 1; cases.append(("BAD_MANIFEST", "consent_fields", m))
        m = copy.deepcopy(manifest); m["schema_version"] = 2; cases.append(("BAD_MANIFEST", "schema_version", m))
        m = copy.deepcopy(manifest); m["consent"]["version"] = "outra"; cases.append(("CONSENT_VERSION", "consent_version", m))
        m = copy.deepcopy(manifest); m["consent"]["license"] = "CC-BY-4.0"; cases.append(("BAD_MANIFEST", "consent_license", m))
        m = copy.deepcopy(manifest); m["consent"]["raw_audio"] = "public"; cases.append(("BAD_MANIFEST", "consent_raw_audio", m))
        m = copy.deepcopy(manifest); m["batch_id"] = str(uuid.uuid1()); cases.append(("BAD_MANIFEST", "batch_id", m))
        m = copy.deepcopy(manifest); m["capture"]["path"] = "other"; cases.append(("BAD_MANIFEST", "capture_enum", m))
        m = copy.deepcopy(manifest); m["wake_model"]["name"] = "outro_modelo"; cases.append(("BAD_MANIFEST", "wake_model", m))
        m = copy.deepcopy(manifest); m["wake_model"]["sha256"] = "0" * 64; cases.append(("BAD_MANIFEST", "wake_model", m))
        m = copy.deepcopy(manifest); m["clips"][0]["condition"] = "1m"; cases.append(("BAD_MANIFEST", "clip_enum", m))
        m = copy.deepcopy(manifest); m["clips"][0], m["clips"][1] = m["clips"][1], m["clips"][0]
        cases.append(("BAD_MANIFEST", "clip_id", m))
        m = copy.deepcopy(manifest); m["clips"][0]["duration_ms"] = 5200; cases.append(("BAD_MANIFEST", "clip_duration", m))
        m = copy.deepcopy(manifest); m["clips"][1]["sha256"] = m["clips"][0]["sha256"]
        cases.append(("DUPLICATE", "duplicate_clip", m))
        for code, reason, mutated in cases:
            with self.subTest(reason=reason):
                data = helpers.build_zip(mutated, files)
                self.assert_code(code, lambda d=data: validate.validate_zip_bytes(d), reason)

        raw_dup = b'{"schema_version":1,"schema_version":1}'
        data = helpers.build_zip(None, files, manifest_raw=raw_dup)
        self.assert_code("BAD_MANIFEST", lambda: validate.validate_zip_bytes(data), "invalid_json")
        raw_nan = b'{"schema_version":NaN}'
        data = helpers.build_zip(None, files, manifest_raw=raw_nan)
        self.assert_code("BAD_MANIFEST", lambda: validate.validate_zip_bytes(data), "invalid_json")
        huge = b" " * (64 * 1024 + 1)
        data = helpers.build_zip(None, files, manifest_raw=huge, manifest_compression=zipfile.ZIP_STORED)
        self.assert_code("BAD_MANIFEST", lambda: validate.validate_zip_bytes(data), "manifest_too_large")

    def test_zip_structure_security_and_limits(self):
        manifest, files = helpers.make_batch_parts(key="zipsec")

        data = helpers.build_zip(manifest, files, extra_entries={"notas.txt": b"oi"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "entries_mismatch")

        data = helpers.build_zip(manifest, files, omit_manifest=True)
        self.assert_code("BAD_MANIFEST", lambda: validate.validate_zip_bytes(data), "manifest_missing")

        data = helpers.build_zip(manifest, files, extra_entries={"manifest.json": b"{}"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "duplicate_entry")

        data = helpers.build_zip(manifest, files, extra_entries={"clips/../evil.wav": b"x"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "unsafe_path")

        data = helpers.build_zip(manifest, files, extra_entries={"/etc/passwd": b"x"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "unsafe_name")

        data = helpers.build_zip(manifest, files, extra_entries={"clips\\evil.wav": b"x"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "unsafe_name")

        symlink_attr = (0o120777) << 16
        data = helpers.build_zip(
            manifest,
            files,
            extra_infos=[("clips/link.wav", b"target", zipfile.ZIP_STORED, symlink_attr, 0)],
        )
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "symlink_or_special_file")

        # Marca o bit de criptografia no cabeçalho local e no diretório central.
        data = bytearray(helpers.build_zip(manifest, files, extra_entries={"extra.txt": b"x"}))
        name = b"extra.txt"
        pos = data.find(b"PK\x03\x04")
        while pos != -1:
            fnlen = int.from_bytes(data[pos + 26 : pos + 28], "little")
            if bytes(data[pos + 30 : pos + 30 + fnlen]) == name:
                data[pos + 6] |= 1
            pos = data.find(b"PK\x03\x04", pos + 1)
        pos = data.find(b"PK\x01\x02")
        while pos != -1:
            fnlen = int.from_bytes(data[pos + 28 : pos + 30], "little")
            if bytes(data[pos + 46 : pos + 46 + fnlen]) == name:
                data[pos + 8] |= 1
            pos = data.find(b"PK\x01\x02", pos + 1)
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(bytes(data)), "encrypted")

        data = helpers.build_zip(manifest, files, extra_entries={"a.txt": b"a", "b.txt": b"b"})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "too_many_entries")

        bomb = helpers.build_zip(manifest, files, extra_entries={"bomb.bin": b"\x00" * 500_000})
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(bomb), "zip_bomb")

        # ZIP maior que 8 MiB é recusado antes de abrir.
        self.assert_code("TOO_LARGE", lambda: validate.validate_zip_bytes(b"x" * (8 * 1024 * 1024 + 1)), "zip")

    def test_wav_format_and_audio_quality_rejections(self):
        # WAV com bytes extras no fim (cabeçalho deixa de casar)
        manifest, files = helpers.make_batch_parts(key="wav-extra")
        mutated = dict(files)
        mutated["clips/p1_near.wav"] = mutated["clips/p1_near.wav"] + b"\x00\x00"
        import hashlib

        manifest["clips"][0]["sha256"] = hashlib.sha256(mutated["clips/p1_near.wav"]).hexdigest()
        data = helpers.build_zip(manifest, mutated)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "wav_format")

        # WAV com hash divergente do manifesto
        manifest, files = helpers.make_batch_parts(key="wav-sha")
        mutated = dict(files)
        mutated["clips/p1_near.wav"] = mutated["clips/p1_near.wav"][:-2] + b"\x01\x02"
        data = helpers.build_zip(manifest, mutated)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "wav_sha_mismatch")

        overrides = [
            ("clipped", helpers.wav_clipped(), None, "BAD_AUDIO", "clipped"),
            ("quiet", helpers.wav_quiet(), None, "BAD_AUDIO", "too_quiet"),
            ("noise", helpers.wav_noise(), None, "BAD_AUDIO", "no_speech"),
        ]
        for name, wav, _, code, reason in overrides:
            with self.subTest(name=name):
                manifest, files = helpers.make_batch_parts(key=f"audio-{name}", wav_overrides={"p1_near": wav})
                data = helpers.build_zip(manifest, files)
                self.assert_code(code, lambda d=data: validate.validate_zip_bytes(d), reason)

        # Duração real além de 5 s, com manifesto ainda dentro do schema.
        manifest, files = helpers.make_batch_parts(key="too-long")
        long_wav = helpers.wav_speech(duration_ms=5200, seed=9)
        files["clips/p1_near.wav"] = long_wav
        import hashlib

        manifest["clips"][0]["sha256"] = hashlib.sha256(long_wav).hexdigest()
        data = helpers.build_zip(manifest, files)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "duration_out_of_range")

    def test_ambient_checks(self):
        # Fala predominante no ambiente -> rejeita
        manifest, files = helpers.make_batch_parts(
            key="amb-speech", include_ambient=True, ambient_override=helpers.wav_speech_ambient()
        )
        data = helpers.build_zip(manifest, files)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "ambient_speech_predominant")

        # Silêncio digital no ambiente -> rejeita (STORED para não disparar zip bomb)
        zero = helpers.pcm_to_wav([0] * (3000 * 16))
        manifest, files = helpers.make_batch_parts(key="amb-silence", include_ambient=True, ambient_override=zero)
        data = helpers.build_zip(manifest, files, compression=zipfile.ZIP_STORED)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "ambient_silence")

    def test_recalculated_metric_tolerances(self):
        manifest, files = helpers.make_batch_parts(key="tol")
        cases = [
            ("duration_mismatch", lambda m: m["clips"][0].__setitem__("duration_ms", m["clips"][0]["duration_ms"] + 101)),
            ("peak_mismatch", lambda m: m["clips"][0].__setitem__("peak_dbfs", min(0.0, m["clips"][0]["peak_dbfs"] + 1.2))),
            ("rms_mismatch", lambda m: m["clips"][0].__setitem__("rms_dbfs", m["clips"][0]["rms_dbfs"] + 1.2)),
            ("vad_mismatch", lambda m: m["clips"][0].__setitem__("vad_speech_ms", m["clips"][0]["vad_speech_ms"] + 101)),
        ]
        for reason, mutate in cases:
            with self.subTest(reason=reason):
                m = copy.deepcopy(manifest)
                mutate(m)
                data = helpers.build_zip(m, files)
                self.assert_code("BAD_AUDIO", lambda d=data: validate.validate_zip_bytes(d), reason)

        m = copy.deepcopy(manifest)
        m["clips"][0]["clipped_ratio"] = 0.02
        data = helpers.build_zip(m, files)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "clipped_mismatch")

    def test_validate_zip_file(self):
        import tempfile

        data = helpers.make_valid_batch(key="file")
        with tempfile.NamedTemporaryFile(suffix=".zip") as tmp:
            tmp.write(data)
            tmp.flush()
            result = validate.validate_zip_file(Path(tmp.name))
        self.assertEqual(result["zip_size"], len(data))
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_file(Path("/nao/existe.zip")), "unreadable")


if __name__ == "__main__":
    unittest.main()
