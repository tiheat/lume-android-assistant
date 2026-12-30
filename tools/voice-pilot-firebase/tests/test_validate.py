import copy
import hashlib
import json
import sys
import unittest
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "functions"))
sys.path.insert(0, str(ROOT / "tests"))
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
                    "lume", "o_lume", "ei_lume", "volume", "o_volume",
                    "oi_luma", "oi_lula", "oi_lucas", "oi_luana", "oi_ilumina",
                    "liga_a_luz", "apaga_a_luz", "oi_tudo_bem",
                ])
                self.assertEqual(len(result["clips"]), 18)
                if include_ambient:
                    self.assertEqual(len(result["manifest"]["clips"]) + 1, 19)
                else:
                    self.assertEqual(len(result["manifest"]["clips"]), 18)
                self.assertEqual(result["ambient"] is not None, include_ambient)
                self.assertEqual(result["zip_sha256"], __import__("hashlib").sha256(data).hexdigest())
                self.assertGreater(result["uncompressed_size"], 360_000)
                # leitura leve usada pelo POST
                self.assertEqual(validate.read_manifest_from_zip(data), manifest)

    def test_manifest_rejects_closed_schema_and_duplicate_keys(self):
        manifest, files = helpers.make_batch_parts(key="schema")
        cases = []

        m = copy.deepcopy(manifest); m["extra"] = 1; cases.append(("BAD_MANIFEST", "manifest_fields", m))
        m = copy.deepcopy(manifest); m["consent"]["extra"] = 1; cases.append(("BAD_MANIFEST", "consent_fields", m))
        m = copy.deepcopy(manifest); m["schema_version"] = 2; cases.append(("BAD_MANIFEST", "schema_version", m))
        m = copy.deepcopy(manifest); m["consent"]["version"] = "outra"; cases.append(("CONSENT_VERSION", "consent_version", m))
        m = copy.deepcopy(manifest); m["consent"]["version"] = "piloto-2026-12-28-v2"; cases.append(("CONSENT_VERSION", "consent_version", m))
        m = copy.deepcopy(manifest); m["consent"]["license"] = "CC-BY-4.0"; cases.append(("BAD_MANIFEST", "consent_license", m))
        m = copy.deepcopy(manifest); m["consent"]["raw_audio"] = "public"; cases.append(("BAD_MANIFEST", "consent_raw_audio", m))
        m = copy.deepcopy(manifest); m["batch_id"] = str(uuid.uuid1()); cases.append(("BAD_MANIFEST", "batch_id", m))
        m = copy.deepcopy(manifest); m["capture"]["path"] = "other"; cases.append(("BAD_MANIFEST", "capture_enum", m))
        m = copy.deepcopy(manifest); m["wake_model"]["name"] = "outro_modelo"; cases.append(("BAD_MANIFEST", "wake_model", m))
        m = copy.deepcopy(manifest); m["wake_model"]["sha256"] = "0" * 64; cases.append(("BAD_MANIFEST", "wake_model", m))
        m = copy.deepcopy(manifest); m["clips"][0]["condition"] = "far"; cases.append(("BAD_MANIFEST", "clip_enum", m))
        m = copy.deepcopy(manifest); m["clips"][0], m["clips"][1] = m["clips"][1], m["clips"][0]
        cases.append(("BAD_MANIFEST", "clip_id", m))
        m = copy.deepcopy(manifest); m["clips"][5]["phrase_id"] = "oi_lumi"
        cases.append(("BAD_MANIFEST", "clip_enum", m))
        m = copy.deepcopy(manifest); m["clips"][6]["phrase_id"] = "lume"
        cases.append(("BAD_MANIFEST", "clip_enum", m))
        m = copy.deepcopy(manifest); m["clips"] = m["clips"][:-1]
        cases.append(("BAD_MANIFEST", "clips_count", m))
        m = copy.deepcopy(manifest); m["clips"].append(copy.deepcopy(m["clips"][-1]))
        cases.append(("BAD_MANIFEST", "clips_count", m))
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

        missing = dict(files)
        missing.pop("clips/n13_apagaluz.wav")
        data = helpers.build_zip(manifest, missing)
        self.assert_code("BAD_ZIP", lambda: validate.validate_zip_bytes(data), "entries_mismatch")

        extra_clip = dict(files)
        extra_clip["clips/n14_extra.wav"] = helpers.wav_speech(seed=99)
        data = helpers.build_zip(manifest, extra_clip)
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

        def vad_out_of_tolerance(m):
            clip = m["clips"][0]
            actual = clip["vad_speech_ms"]
            dropdown = actual - 101 if actual >= 101 else actual + 101
            if dropdown > clip["duration_ms"]:
                raise AssertionError("fixture sem espaço para +101ms de VAD")
            clip["vad_speech_ms"] = dropdown

        cases = [
            ("duration_mismatch", lambda m: m["clips"][0].__setitem__("duration_ms", m["clips"][0]["duration_ms"] + 101)),
            ("peak_mismatch", lambda m: m["clips"][0].__setitem__("peak_dbfs", min(0.0, m["clips"][0]["peak_dbfs"] + 1.2))),
            ("rms_mismatch", lambda m: m["clips"][0].__setitem__("rms_dbfs", m["clips"][0]["rms_dbfs"] + 1.2)),
            ("vad_mismatch", vad_out_of_tolerance),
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

        # Tolerância só de arredondamento: 0,0001 no clipped_ratio é aceito; 0,001 não.
        m = copy.deepcopy(manifest)
        m["clips"][0]["clipped_ratio"] = 0.0001
        self.assertEqual(
            validate.validate_zip_bytes(helpers.build_zip(m, files))["clips"][0]["clipped_ratio"],
            0.0,
        )
        m = copy.deepcopy(manifest)
        m["clips"][0]["clipped_ratio"] = 0.001
        data = helpers.build_zip(m, files)
        self.assert_code("BAD_AUDIO", lambda: validate.validate_zip_bytes(data), "clipped_mismatch")

    def test_app_vad_20ms_frames_and_ambient_80_percent_rule(self):
        # 150 quadros de 20 ms = 3000 ms. Cada quadro de tom conta como fala no VAD do app.
        for speech_frames in (100, 120, 121):
            with self.subTest(speech_frames=speech_frames):
                wav = helpers.framed_wav(speech_frames, total_frames=150)
                stats = validate.analyze_wav(wav)
                self.assertEqual(stats["duration_ms"], 3000)
                self.assertEqual(stats["vad_speech_ms"], speech_frames * 20)
                self.assertEqual(stats["clipped_ratio"], 0.0)
                self.assertGreater(stats["rms_dbfs"], -60.0)
                if speech_frames <= 120:
                    # 80% exatos ainda é aceito (vad*100 > duration*80 é estrito).
                    metrics = validate.validate_clip_audio(wav, validate.AMBIENT_SPEC)
                    self.assertEqual(metrics["vad_speech_ms"], speech_frames * 20)
                else:
                    self.assert_code(
                        "BAD_AUDIO",
                        lambda w=wav: validate.validate_clip_audio(w, validate.AMBIENT_SPEC),
                        "ambient_speech_predominant",
                    )

        # <= -60 dBFS RMS no ambiente rejeita (inclusive exatamente -60.0).
        silent = helpers.pcm_to_wav([0] * (3000 * 16))
        self.assert_code(
            "BAD_AUDIO",
            lambda: validate.validate_clip_audio(silent, validate.AMBIENT_SPEC),
            "ambient_silence",
        )

    def test_app_stats_rounding_clipping_and_truncated_duration(self):
        # clipping usa |x| >= 32112 (não 32113) e ratio arredondada a 4 casas.
        n = 320 * 150  # 3000 ms
        base = [0] * n
        # 48 amostras >= 32112 em 48000 = 0.0010; 32111 não conta.
        for i in range(20):
            base[i] = 32112
            base[100 + i] = -32112
        for i in range(100):
            base[200 + i] = 32111
        stats = validate.analyze_wav(helpers.pcm_to_wav(base))
        self.assertEqual(stats["clipped_ratio"], 0.0008)  # 40/48000 = 0.000833 -> 0.0008
        self.assertEqual(stats["duration_ms"], 3000)
        # Duração truncada em ms: 4801 amostras => 300 ms (e não 300.0625).
        short = helpers.pcm_to_wav([0] * 4801)
        self.assertEqual(validate.analyze_wav(short)["duration_ms"], 300)
        # peak/rms arredondados a 1 casa.
        tone = helpers.wav_speech(duration_ms=700, seed=3)
        stats2 = validate.analyze_wav(tone)
        self.assertEqual(stats2["peak_dbfs"], round(stats2["peak_dbfs"], 1))
        self.assertEqual(stats2["rms_dbfs"], round(stats2["rms_dbfs"], 1))
        self.assertEqual(stats2["clipped_ratio"], round(stats2["clipped_ratio"], 4))

    def test_golden_fixed_wav_vector_matches_app_expected(self):
        golden = helpers.golden_wav()
        self.assertEqual(len(golden), helpers.GOLDEN_WAV_BYTES)
        self.assertEqual(
            hashlib.sha256(golden[44:]).hexdigest(), helpers.GOLDEN_PCM_SHA256
        )
        self.assertEqual(validate.analyze_wav(golden), helpers.GOLDEN_STATS)
        self.assertEqual(
            validate.validate_clip_audio(golden, validate.CLIP_SPECS[0]),
            helpers.GOLDEN_STATS,
        )

    def test_app_exact_manifest_and_wav_compatibility(self):
        # Fixture no formato exato do app: IDs/condições canônicos, VAD 20ms,
        # peak/rms 1 casa, clipped 4 casas e SHA-256 do PCM (sem RIFF).
        manifest, files = helpers.make_batch_parts(key="app-exact", seed=21, include_ambient=True)
        # p1_near usa o vetor golden fixo (WAV + stats/SHA hardcoded), não analyze_wav.
        golden = helpers.golden_wav()
        files["clips/p1_near.wav"] = golden
        manifest["clips"][0] = {
            **manifest["clips"][0],
            **helpers.GOLDEN_STATS,
            "sha256": helpers.GOLDEN_PCM_SHA256,
        }
        for key, expected in {
            "p1_near": ("positive", "oi_lume", "near"),
            "p4_meter": ("positive", "oi_lume", "one_meter"),
            "p5_meter": ("positive", "oi_lume", "one_meter"),
            "n3_luma": ("negative", "oi_luma", "near"),
            "n4_tudobem": ("negative", "oi_tudo_bem", "near"),
            "n5_ligaluz": ("negative", "liga_a_luz", "near"),
        }.items():
            clip = next(c for c in manifest["clips"] if c["id"] == key)
            self.assertEqual((clip["kind"], clip["phrase_id"], clip["condition"]), expected)
        self.assertEqual(manifest["ambient"]["id"], "ambient")
        self.assertEqual(manifest["ambient"]["condition"], "ambient")
        for clip in manifest["clips"] + [manifest["ambient"]]:
            wav = files[clip["file"]]
            self.assertEqual(clip["sha256"], hashlib.sha256(wav[44:]).hexdigest())
            self.assertEqual(clip["sha256"], helpers.pcm_sha256(wav))
            stats = validate.analyze_wav(wav)
            for metric in ("duration_ms", "peak_dbfs", "rms_dbfs", "clipped_ratio", "vad_speech_ms"):
                self.assertEqual(clip[metric], stats[metric], f"{clip['id']} {metric}")

        # Serialização com a mesma ordem de chaves do ContributionManifest do app.
        raw = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        data = helpers.build_zip(None, files, manifest_raw=raw)
        result = validate.validate_zip_bytes(data)
        self.assertEqual(result["manifest"]["wake_model"]["name"], "oi_lume_v3")
        self.assertEqual(result["manifest"]["consent"]["license"], "CC0-1.0")
        self.assertEqual(result["manifest"]["capture"]["path"], "kws_fanout")
        self.assertEqual(result["clips"][0]["id"], "p1_near")
        self.assertEqual(result["clips"][3]["condition"], "one_meter")
        self.assertEqual(result["ambient"]["id"], "ambient")
        self.assertEqual(result["clips"][0]["sha256"], helpers.GOLDEN_PCM_SHA256)
        self.assertEqual(
            {k: result["clips"][0][k] for k in helpers.GOLDEN_STATS},
            helpers.GOLDEN_STATS,
        )

    def test_silence_and_too_quiet_are_rejected(self):
        zero = helpers.pcm_to_wav([0] * 11200)
        self.assert_code(
            "BAD_AUDIO",
            lambda: validate.validate_clip_audio(zero, validate.CLIP_SPECS[0]),
            "silence",
        )
        self.assert_code(
            "BAD_AUDIO",
            lambda: validate.validate_clip_audio(helpers.wav_quiet(), validate.CLIP_SPECS[0]),
            "too_quiet",
        )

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
