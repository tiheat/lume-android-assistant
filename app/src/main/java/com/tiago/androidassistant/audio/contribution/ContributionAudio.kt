package com.tiago.androidassistant.audio.contribution

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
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

/** Toca o clipe já capturado (PCM16 16 kHz mono) para a revisão antes do envio. */
internal class AndroidClipPlayer : AutoCloseable {
    private var track: AudioTrack? = null

    fun play(pcm: ShortArray) {
        stop()
        if (pcm.isEmpty()) return
        val min = AudioTrack.getMinBufferSize(
            ContributionPolicy.SAMPLE_RATE_HZ,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        )
        val player = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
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
            .setBufferSizeInBytes(maxOf(min, pcm.size * 2))
            .setTransferMode(AudioTrack.MODE_STATIC)
            .build()
        if (player.state != AudioTrack.STATE_INITIALIZED) {
            runCatching { player.release() }
            return
        }
        runCatching {
            player.write(pcm, 0, pcm.size)
            player.play()
        }.onFailure { runCatching { player.release() } }
        track = player
    }

    fun stop() {
        track?.let { t ->
            runCatching {
                t.stop()
                t.flush()
                t.release()
            }
            track = null
        }
    }

    override fun close() = stop()
}
