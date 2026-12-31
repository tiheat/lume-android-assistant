package com.tiago.androidassistant.audio.contribution

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import androidx.annotation.VisibleForTesting
import com.tiago.androidassistant.audio.AudioCapture
import com.tiago.androidassistant.audio.AudioChunkListener

/**
 * Captura pelo MESMO caminho da wake word (AudioCapture: AudioRecord 16 kHz mono PCM16, fonte
 * VOICE_RECOGNITION) e acumula as amostras do clipe atual. Sem arquivos e sem log.
 */
internal class ContributionRecorder(context: Context) {
    private val capture = AudioCapture.create(context.applicationContext)
    private val lock = Any()
    private var active = false
    private var buffer = ShortArray(0)
    private var size = 0
    private var onLevel: (Float) -> Unit = {}

    private val listener = AudioChunkListener { chunk ->
        val level = ContributionAnalyzer.levelNorm(chunk.pcm)
        val callback: (Float) -> Unit
        synchronized(lock) {
            if (!active) return@AudioChunkListener
            val remaining = MAX_SAMPLES - size
            val n = minOf(remaining, chunk.pcm.size)
            if (n > 0) {
                if (size + n > buffer.size) {
                    buffer = buffer.copyOf(minOf(MAX_SAMPLES, maxOf(buffer.size * 2, size + n)))
                }
                System.arraycopy(chunk.pcm, 0, buffer, size, n)
                size += n
            }
            if (size >= MAX_SAMPLES) active = false
            callback = onLevel
        }
        callback(level)
    }

    init {
        capture.addListener(listener)
    }

    fun start(onLevel: (Float) -> Unit): Boolean {
        synchronized(lock) {
            buffer = ShortArray(ContributionPolicy.SAMPLE_RATE_HZ * 2)
            size = 0
            this.onLevel = onLevel
            active = true
        }
        val ok = capture.start()
        if (!ok) {
            synchronized(lock) {
                active = false
                buffer = ShortArray(0)
                size = 0
            }
        }
        return ok
    }

    fun stop(): ShortArray {
        capture.stop()
        synchronized(lock) {
            active = false
            val out = buffer.copyOf(size)
            buffer = ShortArray(0)
            size = 0
            return out
        }
    }

    fun cancel() {
        capture.stop()
        synchronized(lock) {
            active = false
            buffer = ShortArray(0)
            size = 0
        }
    }

    fun release() = capture.release()

    private companion object {
        // 6 s: folga para o auto-stop de 5 s (frase) / 3,5 s (ambiente).
        const val MAX_SAMPLES = ContributionPolicy.SAMPLE_RATE_HZ * 6
    }
}

/**
 * Toca o clipe já capturado (PCM16 16 kHz mono) para a revisão antes do envio.
 *
 * Usa [AudioTrack] em `MODE_STREAM` com `USAGE_ASSISTANT`/fala, como o player do TTS: um track
 * `MODE_STATIC` nasce em `STATE_NO_STATIC_DATA` e só vira `STATE_INITIALIZED` depois do primeiro
 * `write`, então checar `STATE_INITIALIZED` logo após o `build` liberava o track sem tocar nada.
 * O `write` (que bloqueia quando o buffer enche) e a espera pelo fim rodam numa thread própria;
 * [stop]/[close] incrementam a geração e liberam o track na hora. Ao terminar o clipe, o track é
 * liberado sozinho.
 */
internal class AndroidClipPlayer : AutoCloseable {
    private val lock = Any()
    private var track: AudioTrack? = null
    private var generation = 0L

    fun play(pcm: ShortArray) {
        stop()
        if (pcm.isEmpty()) return
        val audio: AudioTrack
        val gen: Long
        synchronized(lock) {
            audio = open() ?: return
            gen = ++generation
            track = audio
        }
        Thread({ pump(pcm, audio, gen) }, "contribution-clip-player").apply {
            isDaemon = true
            start()
        }
    }

    private fun pump(pcm: ShortArray, audio: AudioTrack, gen: Long) {
        try {
            var offset = 0
            while (offset < pcm.size) {
                if (!isCurrent(gen)) return
                val n = audio.write(pcm, offset, minOf(WRITE_CHUNK_SHORTS, pcm.size - offset))
                if (n <= 0) return
                offset += n
            }
            // Espera o áudio sair do alto-falante antes de liberar o track.
            val target = pcm.size.toLong()
            var lastHead = -1L
            var stalledMs = 0L
            while (isCurrent(gen)) {
                val head = runCatching { audio.playbackHeadPosition.toLong() and 0xFFFFFFFFL }.getOrNull() ?: break
                if (head >= target) break
                if (head == lastHead) {
                    stalledMs += POLL_MS
                    if (stalledMs > STALL_LIMIT_MS) break
                } else {
                    stalledMs = 0
                }
                lastHead = head
                Thread.sleep(POLL_MS)
            }
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (_: Exception) {
            // Erro de write/estado: o finally libera o track sem derrubar o app.
        } finally {
            releaseIfCurrent(gen)
        }
    }

    private fun open(): AudioTrack? {
        val minBuffer = AudioTrack.getMinBufferSize(
            ContributionPolicy.SAMPLE_RATE_HZ,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        val audio = runCatching {
            AudioTrack.Builder()
                .setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build(),
                )
                .setAudioFormat(
                    AudioFormat.Builder()
                        .setSampleRate(ContributionPolicy.SAMPLE_RATE_HZ)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .build(),
                )
                .setTransferMode(AudioTrack.MODE_STREAM)
                .setBufferSizeInBytes(maxOf(minBuffer, ContributionPolicy.SAMPLE_RATE_HZ / 5 * 2))
                .build()
        }.getOrNull() ?: return null
        if (audio.state != AudioTrack.STATE_INITIALIZED) {
            releaseTrack(audio)
            return null
        }
        return runCatching {
            audio.play()
            audio
        }.getOrElse {
            releaseTrack(audio)
            null
        }
    }

    private fun isCurrent(gen: Long): Boolean = synchronized(lock) { generation == gen && track != null }

    private fun releaseIfCurrent(gen: Long) {
        val audio = synchronized(lock) {
            if (generation != gen) return
            generation++
            track.also { track = null }
        } ?: return
        releaseTrack(audio)
    }

    fun stop() {
        val audio = synchronized(lock) {
            generation++
            track.also { track = null }
        } ?: return
        releaseTrack(audio)
    }

    private fun releaseTrack(audio: AudioTrack) {
        runCatching { audio.pause() }
        runCatching { audio.flush() }
        runCatching { audio.stop() }
        runCatching { audio.release() }
    }

    @get:VisibleForTesting
    internal val isPlaying: Boolean
        get() = synchronized(lock) { track != null }

    /** Para testes instrumentados: frames já tocados do track atual (0 quando não há track). */
    @get:VisibleForTesting
    internal val playbackHeadPosition: Int
        get() = synchronized(lock) {
            track?.let { t -> runCatching { t.playbackHeadPosition }.getOrDefault(0) } ?: 0
        }

    override fun close() = stop()

    private companion object {
        const val WRITE_CHUNK_SHORTS = ContributionPolicy.SAMPLE_RATE_HZ / 10 // 100 ms
        const val POLL_MS = 20L
        const val STALL_LIMIT_MS = 1_000L
    }
}
