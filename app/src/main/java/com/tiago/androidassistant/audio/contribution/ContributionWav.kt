package com.tiago.androidassistant.audio.contribution

import java.nio.ByteBuffer
import java.nio.ByteOrder

/** WAV PCM16 16 kHz mono com cabeçalho RIFF mínimo (44 bytes, sem chunks extras). */
object ContributionWav {
    const val HEADER_BYTES = 44

    fun encodePcm16(pcm: ShortArray): ByteArray {
        val dataBytes = pcm.size * 2
        val buf = ByteBuffer.allocate(HEADER_BYTES + dataBytes).order(ByteOrder.LITTLE_ENDIAN)
        buf.put("RIFF".toByteArray(Charsets.US_ASCII))
        buf.putInt(36 + dataBytes)
        buf.put("WAVE".toByteArray(Charsets.US_ASCII))
        buf.put("fmt ".toByteArray(Charsets.US_ASCII))
        buf.putInt(16)
        buf.putShort(1) // PCM
        buf.putShort(ContributionPolicy.CHANNELS.toShort())
        buf.putInt(ContributionPolicy.SAMPLE_RATE_HZ)
        buf.putInt(ContributionPolicy.SAMPLE_RATE_HZ * ContributionPolicy.CHANNELS * 2)
        buf.putShort((ContributionPolicy.CHANNELS * 2).toShort())
        buf.putShort(16)
        buf.put("data".toByteArray(Charsets.US_ASCII))
        buf.putInt(dataBytes)
        for (s in pcm) buf.putShort(s)
        return buf.array()
    }
}
