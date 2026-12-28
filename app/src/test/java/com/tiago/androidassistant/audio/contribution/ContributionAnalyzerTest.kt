package com.tiago.androidassistant.audio.contribution

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class ContributionAnalyzerTest {
    private fun pcm(durationMs: Int, amplitude: Double, frequency: Double = 180.0, sampleRate: Int = 16_000): ShortArray {
        val n = sampleRate * durationMs / 1000
        return ShortArray(n) { i -> (sin(2 * PI * frequency * i / sampleRate) * amplitude * 32767).toInt().toShort() }
    }

    private fun noise(durationMs: Int, amplitude: Double): ShortArray {
        val n = 16_000 * durationMs / 1000
        val r = java.util.Random(7)
        return ShortArray(n) { i -> (((r.nextDouble() * 2 - 1) * amplitude) * 32767).toInt().toShort() }
    }

    private fun phraseSpec(id: String = "p1_near") = ContributionScript.byId(id)!!

    @Test
    fun `fala valida passa e calcula stats`() {
        val clip = pcm(1000, 0.25)
        val result = ContributionAnalyzer.analyze(clip, phraseSpec())
        assertTrue("rejeições: ${result.rejections}", result.ok)
        val stats = result.stats
        assertEquals(1000, stats.durationMs)
        assertTrue(stats.peakDbfs in -13.0..-11.0)
        assertTrue(stats.rmsDbfs in -16.0..-14.0)
        assertEquals(0.0, stats.clippedRatio, 0.0)
        assertTrue(stats.vadSpeechMs >= 200)
        assertEquals(64, stats.sha256.length)
        assertEquals(ContributionAnalyzer.sha256(clip), stats.sha256)
    }

    @Test
    fun `silencio e muito baixo sao rejeitados`() {
        val silent = ShortArray(16_000)
        val r1 = ContributionAnalyzer.analyze(silent, phraseSpec())
        assertFalse(r1.ok)
        assertTrue(ClipRejectReason.SILENT in r1.rejections)
        assertTrue(ClipRejectReason.NO_SPEECH in r1.rejections)

        val quiet = pcm(1000, 0.002)
        val r2 = ContributionAnalyzer.analyze(quiet, phraseSpec())
        assertFalse(r2.ok)
        assertTrue(ClipRejectReason.TOO_QUIET in r2.rejections)
        assertTrue(ClipRejectReason.NO_SPEECH in r2.rejections)
    }

    @Test
    fun `curto demais e longo demais sao rejeitados`() {
        val short = pcm(150, 0.25)
        val r1 = ContributionAnalyzer.analyze(short, phraseSpec())
        assertFalse(r1.ok)
        assertTrue(ClipRejectReason.TOO_SHORT in r1.rejections)
        assertTrue(ClipRejectReason.NO_SPEECH in r1.rejections)

        val long = pcm(5_200, 0.25)
        val r2 = ContributionAnalyzer.analyze(long, phraseSpec())
        assertFalse(r2.ok)
        assertTrue(ClipRejectReason.TOO_LONG in r2.rejections)
    }

    @Test
    fun `clipping no limite e rejeitado`() {
        val clipped = ShortArray(16_000) { if (it % 2 == 0) Short.MAX_VALUE else Short.MIN_VALUE }
        val r = ContributionAnalyzer.analyze(clipped, phraseSpec())
        assertFalse(r.ok)
        assertTrue(ClipRejectReason.CLIPPED in r.rejections)
        assertTrue(r.stats.clippedRatio >= 0.01)
    }

    @Test
    fun `silencio com fala curta no meio passa idealmente`() {
        val lead = ShortArray(3200)
        val speech = pcm(700, 0.2)
        val tail = ShortArray(3200)
        val clip = lead + speech + tail
        val result = ContributionAnalyzer.analyze(clip, phraseSpec())
        assertTrue("rejeições: ${result.rejections}", result.ok)
        assertTrue(result.stats.vadSpeechMs in 600..800)
    }

    @Test
    fun `ambiente valido aceita ruido baixo e rejeita fala predominante`() {
        val ambient = noise(3000, 0.01)
        val ok = ContributionAnalyzer.analyze(ambient, ContributionScript.ambient)
        assertTrue("rejeições: ${ok.rejections}", ok.ok)

        val talking = pcm(3000, 0.25)
        val bad = ContributionAnalyzer.analyze(talking, ContributionScript.ambient)
        assertFalse(bad.ok)
        assertTrue(ClipRejectReason.SPEECH_IN_AMBIENT in bad.rejections)

        val silent = ShortArray(16_000 * 3)
        val empty = ContributionAnalyzer.analyze(silent, ContributionScript.ambient)
        assertFalse(empty.ok)
        assertTrue(ClipRejectReason.SILENT in empty.rejections)
    }

    @Test
    fun `ambiente fora da duracao alvo e rejeitado`() {
        val shortAmbient = noise(1000, 0.01)
        val r = ContributionAnalyzer.analyze(shortAmbient, ContributionScript.ambient)
        assertFalse(r.ok)
        assertTrue(ClipRejectReason.TOO_SHORT in r.rejections)
    }

    @Test
    fun `nivel normalizado acompanha o volume`() {
        assertEquals(0f, ContributionAnalyzer.levelNorm(ShortArray(0)), 0f)
        val low = ContributionAnalyzer.levelNorm(pcm(500, 0.01))
        val high = ContributionAnalyzer.levelNorm(pcm(500, 0.5))
        assertTrue(high > low)
        assertTrue(high in 0f..1f)
        assertTrue(low in 0f..1f)
    }
}
