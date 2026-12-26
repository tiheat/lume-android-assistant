package com.tiago.androidassistant.audio.contribution

import java.security.MessageDigest
import kotlin.math.abs
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Análise local pura (JVM) de um clipe PCM16 16 kHz mono: duração, pico/RMS em dBFS, clipping,
 * VAD por energia e SHA-256. Sem Android, sem rede.
 */
object ContributionAnalyzer {
    private const val FRAME_MS = 20
    private const val FRAME_SAMPLES = ContributionPolicy.SAMPLE_RATE_HZ * FRAME_MS / 1000
    private const val CLIP_SAMPLE = 32112 // 0.98 * 32767
    private const val CLIP_RATIO_MAX = 0.01

    /** Nível normalizado 0..1 para o medidor da tela (-60 dBFS..0 dBFS). */
    fun levelNorm(pcm: ShortArray): Float {
        if (pcm.isEmpty()) return 0f
        val rms = rmsLinear(pcm)
        val db = 20.0 * log10(max(rms, 1e-6))
        return ((db + 60.0) / 60.0).toFloat().coerceIn(0f, 1f)
    }

    fun analyze(pcm: ShortArray, spec: ContributionClipSpec): ClipValidation {
        val stats = stats(pcm)
        val rejections = buildList {
            if (stats.durationMs < spec.minDurationMs) add(ClipRejectReason.TOO_SHORT)
            if (stats.durationMs > spec.maxDurationMs) add(ClipRejectReason.TOO_LONG)
            if (stats.clippedRatio >= CLIP_RATIO_MAX) add(ClipRejectReason.CLIPPED)
            if (spec.kind == ClipKind.AMBIENT) {
                if (stats.rmsDbfs <= -60.0) add(ClipRejectReason.SILENT)
                // Fala predominante (ex.: alguém falando perto) não serve como ambiente.
                if (stats.durationMs > 0 && stats.vadSpeechMs * 100L > stats.durationMs * 80L) {
                    add(ClipRejectReason.SPEECH_IN_AMBIENT)
                }
            } else {
                when {
                    stats.peakDbfs <= -60.0 || stats.rmsDbfs <= -60.0 -> add(ClipRejectReason.SILENT)
                    stats.peakDbfs < -40.0 || stats.rmsDbfs < -50.0 -> add(ClipRejectReason.TOO_QUIET)
                }
                if (stats.vadSpeechMs < 200) add(ClipRejectReason.NO_SPEECH)
            }
        }
        return ClipValidation(stats, rejections)
    }

    fun stats(pcm: ShortArray): ClipStats {
        val durationMs = (pcm.size * 1000L / ContributionPolicy.SAMPLE_RATE_HZ).toInt()
        var peak = 0
        var clipped = 0
        var sumSq = 0.0
        for (s in pcm) {
            val a = abs(s.toInt())
            if (a > peak) peak = a
            if (a >= CLIP_SAMPLE) clipped++
            val f = s / 32768.0
            sumSq += f * f
        }
        val peakLinear = peak / 32768.0
        val rmsLinear = if (pcm.isEmpty()) 0.0 else sqrt(sumSq / pcm.size)
        return ClipStats(
            durationMs = durationMs,
            peakDbfs = round1(dbfs(peakLinear)),
            rmsDbfs = round1(dbfs(rmsLinear)),
            clippedRatio = round4(if (pcm.isEmpty()) 0.0 else clipped.toDouble() / pcm.size),
            vadSpeechMs = speechMs(pcm),
            sha256 = sha256(pcm),
        )
    }

    /**
     * VAD por energia: quadros de 20 ms; limiar adaptativo ao piso de ruído, limitado entre o
     * piso+8 dB e 10 dB abaixo do quadro mais alto (para um clipe só de fala ainda contar fala).
     */
    internal fun speechMs(pcm: ShortArray): Int {
        if (pcm.size < FRAME_SAMPLES) return 0
        val frames = pcm.size / FRAME_SAMPLES
        val dbfs = DoubleArray(frames)
        var peak = -120.0
        for (i in 0 until frames) {
            var sum = 0.0
            val start = i * FRAME_SAMPLES
            for (j in 0 until FRAME_SAMPLES) {
                val f = pcm[start + j] / 32768.0
                sum += f * f
            }
            val db = dbfs(sqrt(sum / FRAME_SAMPLES))
            dbfs[i] = db
            if (db > peak) peak = db
        }
        val sorted = dbfs.copyOf().also { it.sort() }
        val floor = sorted[(frames * 0.1).toInt().coerceIn(0, frames - 1)]
        val threshold = minOf(max(floor + 8.0, -55.0), peak - 10.0).coerceAtLeast(-70.0)
        var speechFrames = 0
        // Piso absoluto de -40 dBFS: ruído ambiente baixo/estacionário não conta como fala.
        for (db in dbfs) if (db >= threshold && db > -40.0) speechFrames++
        return speechFrames * FRAME_MS
    }

    private fun rmsLinear(pcm: ShortArray): Double {
        var sum = 0.0
        for (s in pcm) {
            val f = s / 32768.0
            sum += f * f
        }
        return sqrt(sum / pcm.size)
    }

    private fun dbfs(linear: Double): Double =
        if (linear <= 1e-6) -120.0 else 20.0 * log10(linear)

    private fun round1(v: Double): Double = kotlin.math.round(v * 10.0) / 10.0

    private fun round4(v: Double): Double = kotlin.math.round(v * 10_000.0) / 10_000.0

    internal fun sha256(pcm: ShortArray): String {
        val bytes = ByteArray(pcm.size * 2)
        var i = 0
        for (s in pcm) {
            bytes[i++] = (s.toInt() and 0xFF).toByte()
            bytes[i++] = ((s.toInt() shr 8) and 0xFF).toByte()
        }
        return sha256(bytes)
    }

    fun sha256(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
}
