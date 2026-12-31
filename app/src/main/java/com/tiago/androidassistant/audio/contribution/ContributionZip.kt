package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.observability.StableErrorClass
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class ContributionZipException(message: String, val tooLarge: Boolean = false) : Exception(message), StableErrorClass {
    override val stableClassName: String get() = "com.tiago.androidassistant.audio.contribution.ContributionZipException"
}

/** Monta o lote: um ZIP com `manifest.json` + `clips/<id>.wav` (PCM16 16 kHz mono). */
object ContributionZip {
    fun build(manifestJson: String, clips: List<RecordedClip>, ambient: RecordedClip? = null): ByteArray {
        val all = clips + listOfNotNull(ambient)
        if (all.size + 1 > ContributionPolicy.MAX_ENTRIES) throw ContributionZipException("Entradas demais")
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            fun put(name: String, bytes: ByteArray) {
                val entry = ZipEntry(name).apply { time = 0L }
                zip.putNextEntry(entry)
                zip.write(bytes)
                zip.closeEntry()
            }
            put("manifest.json", manifestJson.toByteArray(Charsets.UTF_8))
            var uncompressed = manifestJson.toByteArray(Charsets.UTF_8).size
            for (clip in all) {
                val wav = ContributionWav.encodePcm16(clip.pcm)
                if (wav.size > ContributionPolicy.MAX_WAV_BYTES) throw ContributionZipException("Clipe grande demais")
                uncompressed += wav.size
                if (uncompressed > ContributionPolicy.MAX_UNCOMPRESSED_BYTES) throw ContributionZipException("Lote grande demais")
                put("clips/${clip.spec.id}.wav", wav)
            }
        }
        val bytes = out.toByteArray()
        if (bytes.size > ContributionPolicy.MAX_ZIP_BYTES) {
            throw ContributionZipException("Lote maior que o limite de envio", tooLarge = true)
        }
        return bytes
    }
}
