package com.tiago.androidassistant.audio.contribution

import androidx.test.ext.junit.runners.AndroidJUnit4
import com.tiago.androidassistant.e2e.Full
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.PI
import kotlin.math.sin

/**
 * AudioTrack real do clipe da contribuição (issue #123): o "Ouvir" da revisão toca de verdade,
 * termina sozinho liberando o track, e stop/novo clipe cortam na hora. Sem áudio privado.
 */
@Full
@RunWith(AndroidJUnit4::class)
class ClipPlayerDeviceTest {

    private fun tone(ms: Int): ShortArray {
        val samples = ContributionPolicy.SAMPLE_RATE_HZ * ms / 1000
        return ShortArray(samples) { i ->
            (sin(2 * PI * 440 * i / ContributionPolicy.SAMPLE_RATE_HZ) * 3000).toInt().toShort()
        }
    }

    private fun waitFor(timeoutMs: Long = 2_000, condition: () -> Boolean): Boolean {
        val end = System.nanoTime() + timeoutMs * 1_000_000
        while (System.nanoTime() < end) {
            if (condition()) return true
            Thread.sleep(20)
        }
        return condition()
    }

    @Test
    fun tocaAteOFimELiberaOTrack() {
        val player = AndroidClipPlayer()
        val start = System.nanoTime()
        player.play(tone(600))
        assertTrue("não abriu o track", player.isPlaying)
        assertTrue("playbackHeadPosition não avançou", waitFor { player.playbackHeadPosition > 0 })
        assertTrue("track não foi liberado ao terminar", waitFor(3_000) { !player.isPlaying })
        val elapsedMs = (System.nanoTime() - start) / 1_000_000
        player.close()
        assertTrue("tocou rápido demais: $elapsedMs ms", elapsedMs >= 400)
        assertTrue("demorou demais: $elapsedMs ms", elapsedMs < 3_000)
    }

    @Test
    fun stopCortaEReleaseNaHora() {
        val player = AndroidClipPlayer()
        player.play(tone(5_000))
        assertTrue("playbackHeadPosition não avançou", waitFor { player.playbackHeadPosition > 0 })
        val start = System.nanoTime()
        player.stop()
        assertFalse("track continuou aberto depois do stop", player.isPlaying)
        val elapsedMs = (System.nanoTime() - start) / 1_000_000
        player.close()
        assertTrue("stop demorou $elapsedMs ms", elapsedMs < 500)
        Thread.sleep(100)
        assertFalse("track reabriu depois do stop", player.isPlaying)
    }

    @Test
    fun novoClipeCortaOAnteriorEToca() {
        val player = AndroidClipPlayer()
        player.play(tone(3_000))
        assertTrue("primeiro clipe não avançou", waitFor { player.playbackHeadPosition > 0 })
        player.play(tone(300))
        assertTrue("novo clipe não avançou", waitFor { player.playbackHeadPosition > 0 })
        assertTrue("novo clipe não terminou", waitFor(2_000) { !player.isPlaying })
        player.close()
    }

    @Test
    fun clipeVazioNaoAbreTrack() {
        val player = AndroidClipPlayer()
        player.play(ShortArray(0))
        assertFalse("track aberto para clipe vazio", player.isPlaying)
        player.close()
    }
}
