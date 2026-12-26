package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.audio.wake.MicroWakeWordModel
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.ZipInputStream
import kotlin.math.PI
import kotlin.math.sin

/**
 * Contrato cruzado do ZIP/manifesto consumido por `tools/voice-pilot` (PR #104): os fixtures
 * gerados pelo app precisam passar nas regras do servidor (IDs canônicos, regex do modelo,
 * WAV PCM16 16 kHz mono, SHA-256 sobre PCM16 LE, métricas/VAD do ContributionAnalyzer, sem PII e
 * limites do lote). O teste é JVM puro e não grava áudio privado.
 */
class ContributionContractTest {
    private fun pcm(durationMs: Int, amplitude: Double = 0.25): ShortArray {
        val n = 16_000 * durationMs / 1000
        return ShortArray(n) { i -> (sin(2 * PI * 180.0 * i / 16_000) * amplitude * 32767).toInt().toShort() }
    }

    private fun noise(durationMs: Int, amplitude: Double = 0.01): ShortArray {
        val r = java.util.Random(7)
        val n = 16_000 * durationMs / 1000
        return ShortArray(n) { i -> ((r.nextDouble() * 2 - 1) * amplitude * 32767).toInt().toShort() }
    }

    private fun record(spec: ContributionClipSpec, samples: ShortArray): RecordedClip =
        RecordedClip(spec, samples, ContributionAnalyzer.stats(samples))

    @Test
    fun `modelo do aparelho e sanitizado para a regex do servidor`() {
        val cases = mapOf(
            "SM-A325M" to "SM-A325M",
            "moto g(7) play" to "moto g7 play",
            "Pixel 10 Pro XL" to "Pixel 10 Pro XL",
            "  Moto  G(7)  Play!! " to "Moto G7 Play",
            "SM-A325M/DS" to "SM-A325MDS",
            "Galaxy A32 5G (SM-A326B)" to "Galaxy A32 5G SM-A326B",
            ".foo" to "foo",
            "_x" to "x",
            "+a" to "a",
            "-" to "unknown",
            " ._-+ " to "unknown",
            " .--Moto G7" to "Moto G7",
            "😀 çã" to "unknown",
            "" to "unknown",
            "   " to "unknown",
        )
        for ((raw, expected) in cases) {
            val sanitized = ContributionDeviceInfo.sanitizeModel(raw)
            assertEquals(raw, expected, sanitized)
            assertTrue("modelo fora da regex: '$sanitized'", ContributionDeviceInfo.isValidModel(sanitized))
        }
        val long = "A".repeat(80)
        val truncated = ContributionDeviceInfo.sanitizeModel(long)
        assertEquals(63, truncated.length)
        assertTrue(ContributionDeviceInfo.isValidModel(truncated))
        assertNotNull(ContributionDeviceInfo.sanitizeModel(null))
        assertEquals("unknown", ContributionDeviceInfo.sanitizeModel(null))
    }

    @Test
    fun `zip e manifesto do app seguem o contrato do backend sem PII`() {
        val required = ContributionScript.required.mapIndexed { index, spec ->
            record(spec, pcm(800 + index * 30, if (spec.kind == ClipKind.POSITIVE) 0.25 else 0.22))
        }
        val ambient = record(ContributionScript.ambient, noise(3000))
        val manifest = ContributionManifest.build(
            ContributionManifestInput(
                batchId = "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b",
                sessionId = "c0a8012e-1b2c-4d3e-8f4a-5b6c7d8e9f00",
                installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
                consentVersion = ContributionPolicy.CONSENT_VERSION,
                acceptedAt = "2026-12-26T18:00:00Z",
                app = ContributionAppInfo("0.1.7", 107),
                device = ContributionDeviceInfo("moto g(7) play", 33),
                clips = required,
                ambient = ambient,
            ),
        )
        val zip = ContributionZip.build(manifest, required, ambient)
        assertTrue(zip.size <= ContributionPolicy.MAX_ZIP_BYTES)
        val entries = linkedMapOf<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(zip)).use { zis ->
            var e = zis.nextEntry
            while (e != null) {
                entries[e.name] = zis.readBytes()
                e = zis.nextEntry
            }
        }
        val expectedNames = listOf("manifest.json") + ContributionScript.required.map { "clips/${it.id}.wav" } + "clips/ambient.wav"
        assertEquals(expectedNames, entries.keys.toList())
        assertTrue(entries.size <= ContributionPolicy.MAX_ENTRIES)

        val root = Json.parseToJsonElement(entries.getValue("manifest.json").toString(Charsets.UTF_8)).jsonObject
        val expectedRootKeys = setOf(
            "schema_version", "batch_id", "session_id", "install_id", "consent", "app",
            "wake_model", "device", "capture", "clips", "ambient",
        )
        assertEquals(expectedRootKeys, root.keys)
        assertEquals("1", root["schema_version"]!!.jsonPrimitive.content)
        assertEquals(MicroWakeWordModel.SHA256, root["wake_model"]!!.jsonObject["sha256"]!!.jsonPrimitive.content)
        assertEquals("oi_lume_v3", root["wake_model"]!!.jsonObject["name"]!!.jsonPrimitive.content)
        val deviceModel = root["device"]!!.jsonObject["model"]!!.jsonPrimitive.content
        assertEquals("moto g7 play", deviceModel)
        assertTrue(ContributionDeviceInfo.isValidModel(deviceModel))
        assertEquals("33", root["device"]!!.jsonObject["android_api"]!!.jsonPrimitive.content)
        assertEquals("CC0-1.0", root["consent"]!!.jsonObject["license"]!!.jsonPrimitive.content)
        assertEquals("private", root["consent"]!!.jsonObject["raw_audio"]!!.jsonPrimitive.content)

        val clips = root["clips"]!!.jsonArray.map { it.jsonObject }
        assertEquals(ContributionScript.required.map { it.id }, clips.map { it["id"]!!.jsonPrimitive.content })
        assertEquals(ContributionScript.required.map { it.condition.key }, clips.map { it["condition"]!!.jsonPrimitive.content })
        val expectedClipKeys = setOf(
            "id", "kind", "phrase_id", "condition", "file", "duration_ms", "peak_dbfs",
            "rms_dbfs", "clipped_ratio", "vad_speech_ms", "sha256",
        )
        for (clip in clips) {
            assertEquals(expectedClipKeys, clip.keys)
            val file = entries.getValue(clip["file"]!!.jsonPrimitive.content)
            val pcm = decodePcm16Wav(file)
            val stats = ContributionAnalyzer.stats(pcm)
            assertEquals(stats.durationMs.toString(), clip["duration_ms"]!!.jsonPrimitive.content)
            assertEquals(stats.peakDbfs.toString(), clip["peak_dbfs"]!!.jsonPrimitive.content)
            assertEquals(stats.rmsDbfs.toString(), clip["rms_dbfs"]!!.jsonPrimitive.content)
            assertEquals(stats.clippedRatio.toString(), clip["clipped_ratio"]!!.jsonPrimitive.content)
            assertEquals(stats.vadSpeechMs.toString(), clip["vad_speech_ms"]!!.jsonPrimitive.content)
            assertEquals(stats.sha256, clip["sha256"]!!.jsonPrimitive.content)
            assertTrue(stats.durationMs in 300..5000)
        }
        val amb = root["ambient"]!!.jsonObject
        assertEquals(expectedClipKeys, amb.keys)
        assertEquals("ambient", amb["id"]!!.jsonPrimitive.content)
        assertEquals("clips/ambient.wav", amb["file"]!!.jsonPrimitive.content)
        val ambPcm = decodePcm16Wav(entries.getValue("clips/ambient.wav"))
        val ambStats = ContributionAnalyzer.stats(ambPcm)
        assertEquals(ambStats.sha256, amb["sha256"]!!.jsonPrimitive.content)
        assertEquals("3000", amb["duration_ms"]!!.jsonPrimitive.content)
        assertTrue(ContributionAnalyzer.analyze(ambPcm, ContributionScript.ambient).ok)

        // Sem PII/texto livre: só os campos técnicos enumerados; nenhum e-mail ou chave.
        val raw = String(entries.getValue("manifest.json"), Charsets.UTF_8)
        assertTrue(!raw.contains("@"))
        assertTrue(!raw.contains("email"))
        assertTrue(!raw.contains("user_name"))
    }

    @Test
    fun `token de exclusao gerado no app tem 128 bits em hex`() {
        val a = ContributionTokens.newDeleteToken()
        val b = ContributionTokens.newDeleteToken()
        assertTrue(a.matches(Regex("[0-9a-f]{32}")))
        assertTrue(b.matches(Regex("[0-9a-f]{32}")))
        assertTrue(a != b)
    }

    private fun decodePcm16Wav(wav: ByteArray): ShortArray {
        assertTrue(wav.size > 44)
        assertEquals("RIFF", String(wav, 0, 4, Charsets.US_ASCII))
        assertEquals("WAVE", String(wav, 8, 4, Charsets.US_ASCII))
        val fmtSize = ByteBuffer.wrap(wav, 16, 4).order(ByteOrder.LITTLE_ENDIAN).int
        assertEquals(16, fmtSize)
        val format = ByteBuffer.wrap(wav, 20, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt()
        val channels = ByteBuffer.wrap(wav, 22, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt()
        val sampleRate = ByteBuffer.wrap(wav, 24, 4).order(ByteOrder.LITTLE_ENDIAN).int
        val bits = ByteBuffer.wrap(wav, 34, 2).order(ByteOrder.LITTLE_ENDIAN).short.toInt()
        assertEquals(1, format)
        assertEquals(1, channels)
        assertEquals(16_000, sampleRate)
        assertEquals(16, bits)
        val dataSize = ByteBuffer.wrap(wav, 40, 4).order(ByteOrder.LITTLE_ENDIAN).int
        assertEquals(44 + dataSize, wav.size)
        val pcm = ShortArray(dataSize / 2)
        val buf = ByteBuffer.wrap(wav, 44, dataSize).order(ByteOrder.LITTLE_ENDIAN)
        for (i in pcm.indices) pcm[i] = buf.short
        return pcm
    }
}
