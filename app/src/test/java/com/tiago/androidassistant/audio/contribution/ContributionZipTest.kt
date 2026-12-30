package com.tiago.androidassistant.audio.contribution

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream
import kotlin.math.PI
import kotlin.math.sin

class ContributionZipTest {
    private fun pcm(durationMs: Int, amplitude: Double = 0.25): ShortArray {
        val n = 16_000 * durationMs / 1000
        return ShortArray(n) { i -> (sin(2 * PI * 180.0 * i / 16_000) * amplitude * 32767).toInt().toShort() }
    }

    private fun clip(id: String, durationMs: Int = 1000): RecordedClip {
        val spec = ContributionScript.byId(id)!!
        val p = pcm(durationMs, if (spec.kind == ClipKind.AMBIENT) 0.01 else 0.25)
        return RecordedClip(spec, p, ContributionAnalyzer.stats(p))
    }

    private fun manifest(ambient: RecordedClip? = null): String = ContributionManifest.build(
        ContributionManifestInput(
            batchId = "batch-1",
            sessionId = "session-1",
            installId = "install-1",
            consentVersion = ContributionPolicy.CONSENT_VERSION,
            acceptedAt = "2026-12-26T18:00:00Z",
            app = ContributionAppInfo("0.1.7", 107),
            device = ContributionDeviceInfo("SM-A325M", 33),
            clips = ContributionScript.required.map { clip(it.id) },
            ambient = ambient,
        ),
    )

    private fun entries(zip: ByteArray): Map<String, ByteArray> {
        val out = linkedMapOf<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(zip)).use { zis ->
            var entry = zis.nextEntry
            while (entry != null) {
                out[entry.name] = zis.readBytes()
                entry = zis.nextEntry
            }
        }
        return out
    }

    @Test
    fun `zip contem manifesto e 18 wavs pcm16 16k mono`() {
        val zip = ContributionZip.build(manifest(), ContributionScript.required.map { clip(it.id) })
        val entries = entries(zip)
        assertEquals(19, entries.size)
        assertNotNull(entries["manifest.json"])
        assertNotNull(entries["clips/p1_near.wav"])
        assertNotNull(entries["clips/n5_ligaluz.wav"])
        assertNotNull(entries["clips/n13_apagaluz.wav"])
        assertNotNull(entries["clips/n12_ilumina.wav"])
        val wav = entries["clips/p1_near.wav"]!!
        assertEquals(44 + 16_000 * 2, wav.size)
        assertEquals("RIFF", String(wav, 0, 4, Charsets.US_ASCII))
        assertEquals("WAVE", String(wav, 8, 4, Charsets.US_ASCII))
        assertEquals("fmt ", String(wav, 12, 4, Charsets.US_ASCII))
        assertEquals(1, u16(wav, 20)) // PCM
        assertEquals(1, u16(wav, 22)) // mono
        assertEquals(16_000, u32(wav, 24))
        assertEquals(16, u16(wav, 34))
        assertEquals("data", String(wav, 36, 4, Charsets.US_ASCII))
        val manifestJson = Json.parseToJsonElement(String(entries["manifest.json"]!!, Charsets.UTF_8))
        assertEquals("batch-1", manifestJson.jsonObject["batch_id"]!!.jsonPrimitive.content)
        assertEquals(18, manifestJson.jsonObject["clips"]!!.jsonArray.size)
    }

    @Test
    fun `ambiente opcional entra como clips ambient wav`() {
        val ambient = clip("ambient", 3000)
        val zip = ContributionZip.build(manifest(ambient), ContributionScript.required.map { clip(it.id) }, ambient)
        val entries = entries(zip)
        assertEquals(20, entries.size)
        assertNotNull(entries["clips/ambient.wav"])
        assertTrue(entries["clips/ambient.wav"]!!.size > 44 + 16_000 * 2)
    }

    @Test
    fun `zip e deterministico e cabe no limite de 8 MB`() {
        val m = manifest()
        val clips = ContributionScript.required.map { clip(it.id) }
        val a = ContributionZip.build(m, clips)
        val b = ContributionZip.build(m, clips)
        assertTrue(a.contentEquals(b))
        assertTrue(a.size < ContributionPolicy.MAX_ZIP_BYTES)
    }

    @Test(expected = ContributionZipException::class)
    fun `rejeita entradas demais no zip`() {
        val clip = clip("p1_near")
        ContributionZip.build(manifest(), List(ContributionPolicy.MAX_ENTRIES) { clip })
    }

    private fun u16(b: ByteArray, off: Int): Int = (b[off].toInt() and 0xFF) or ((b[off + 1].toInt() and 0xFF) shl 8)
    private fun u32(b: ByteArray, off: Int): Int = u16(b, off) or (u16(b, off + 2) shl 16)
}
