package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.audio.wake.MicroWakeWordModel
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class ContributionManifestTest {
    private fun pcm(durationMs: Int, amplitude: Double = 0.25): ShortArray {
        val n = 16_000 * durationMs / 1000
        return ShortArray(n) { i -> (sin(2 * PI * 180.0 * i / 16_000) * amplitude * 32767).toInt().toShort() }
    }

    private fun clip(spec: ContributionClipSpec, durationMs: Int = 1000): RecordedClip {
        val p = pcm(durationMs)
        return RecordedClip(spec, p, ContributionAnalyzer.stats(p))
    }

    private fun input(ambient: RecordedClip? = null) = ContributionManifestInput(
        batchId = "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b",
        sessionId = "c0a8012e-1b2c-4d3e-8f4a-5b6c7d8e9f00",
        installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
        consentVersion = ContributionPolicy.CONSENT_VERSION,
        acceptedAt = "2026-12-26T18:00:00Z",
        app = ContributionAppInfo("0.1.7", 107),
        device = ContributionDeviceInfo("SM-A325M", 33),
        clips = ContributionScript.required.map { clip(it) },
        ambient = ambient,
    )

    @Test
    fun `manifesto segue o contrato sem PII e com defaults CC0 privado`() {
        val json = Json.parseToJsonElement(ContributionManifest.build(input())).jsonObject
        assertEquals("1", json["schema_version"]!!.jsonPrimitive.content)
        assertEquals("6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b", json["batch_id"]!!.jsonPrimitive.content)
        val consent = json["consent"]!!.jsonObject
        assertEquals("piloto-2026-12-31-v4", consent["version"]!!.jsonPrimitive.content)
        assertEquals("CC0-1.0", consent["license"]!!.jsonPrimitive.content)
        assertEquals("private", consent["raw_audio"]!!.jsonPrimitive.content)
        assertEquals("2026-12-26T18:00:00Z", consent["accepted_at"]!!.jsonPrimitive.content)
        assertEquals(MicroWakeWordModel.SHA256, json["wake_model"]!!.jsonObject["sha256"]!!.jsonPrimitive.content)
        assertEquals("SM-A325M", json["device"]!!.jsonObject["model"]!!.jsonPrimitive.content)
        assertEquals("33", json["device"]!!.jsonObject["android_api"]!!.jsonPrimitive.content)
        val capture = json["capture"]!!.jsonObject
        assertEquals("16000", capture["sample_rate_hz"]!!.jsonPrimitive.content)
        assertEquals("pcm_s16le", capture["encoding"]!!.jsonPrimitive.content)
        assertEquals("AudioRecord", capture["source"]!!.jsonPrimitive.content)
        assertEquals("kws_fanout", capture["path"]!!.jsonPrimitive.content)
        val clips = json["clips"]!!.jsonArray
        assertEquals(18, clips.size)
        assertEquals(ContributionScript.required.map { it.id }, clips.map { it.jsonObject["id"]!!.jsonPrimitive.content })
        val first = clips.first().jsonObject
        assertEquals("clips/p1_near.wav", first["file"]!!.jsonPrimitive.content)
        assertEquals("positive", first["kind"]!!.jsonPrimitive.content)
        assertEquals("near", first["condition"]!!.jsonPrimitive.content)
        assertTrue(json.containsKey("ambient"))
        assertEquals("null", json["ambient"].toString())
    }

    @Test
    fun `ambiente opcional vai no campo ambient e nao nos clips obrigatorios`() {
        val ambient = clip(ContributionScript.ambient, 3000)
        val json = Json.parseToJsonElement(ContributionManifest.build(input(ambient))).jsonObject
        assertEquals(18, json["clips"]!!.jsonArray.size)
        val amb = json["ambient"]!!.jsonObject
        assertEquals("ambient", amb["id"]!!.jsonPrimitive.content)
        assertEquals("ambient", amb["kind"]!!.jsonPrimitive.content)
        assertEquals("clips/ambient.wav", amb["file"]!!.jsonPrimitive.content)
        assertEquals("3000", amb["duration_ms"]!!.jsonPrimitive.content)
    }

    @Test
    fun `manifesto nao contem chaves de PII ou texto livre`() {
        val raw = ContributionManifest.build(input())
        val keys = Regex("\"([a-z_]+)\"\\s*:").findAll(raw).map { it.groupValues[1] }.toSet()
        val allowed = setOf(
            "schema_version", "batch_id", "session_id", "install_id",
            "consent", "version", "license", "raw_audio", "accepted_at",
            "app", "version_name", "version_code", "wake_model", "name", "sha256",
            "device", "model", "android_api", "capture", "sample_rate_hz", "channels", "encoding", "source", "path",
            "clips", "id", "kind", "phrase_id", "condition", "file", "duration_ms", "peak_dbfs", "rms_dbfs",
            "clipped_ratio", "vad_speech_ms", "ambient",
        )
        assertTrue("chaves inesperadas: ${keys - allowed}", allowed.containsAll(keys))
        val forbidden = listOf("name", "email", "user", "account", "location", "ip", "serial", "phone", "android_id", "token")
        for (word in forbidden.drop(1)) {
            assertFalse("não pode conter '$word': $raw", raw.contains("\"$word\""))
        }
        // `name` só aparece em wake_model.name (modelo fixo), nunca como campo de pessoa.
        val json = Json.parseToJsonElement(raw).jsonObject
        assertNotNull(json["wake_model"]!!.jsonObject["name"])
        assertFalse(json.containsKey("email"))
    }

    @Test(expected = IllegalArgumentException::class)
    fun `rejeita versao de consentimento diferente`() {
        ContributionManifest.build(input().copy(consentVersion = "outra-versao"))
    }

    @Test(expected = IllegalArgumentException::class)
    fun `rejeita clipe obrigatorio faltando`() {
        ContributionManifest.build(input().copy(clips = input_clips().drop(1)))
    }

    private fun input_clips() = ContributionScript.required.map { clip(it) }
}
