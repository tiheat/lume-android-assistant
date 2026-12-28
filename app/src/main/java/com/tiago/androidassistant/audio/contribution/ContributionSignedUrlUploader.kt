package com.tiago.androidassistant.audio.contribution

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import java.io.IOException
import java.io.InterruptedIOException
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit

/**
 * PUT binário do ZIP na URL V4 assinada por `prepareContribution` (ADR 0035): sem token Firebase,
 * sem SDK de Storage, sem redirects nem reenvio oculto. HTTP 412 é "já enviado" (o fluxo segue
 * para `completeContribution`); erros de rede/timeout/cancelamento não fazem upload em background.
 */
class SignedUrlOkHttpUploader(
    private val httpClient: OkHttpClient = defaultHttpClient(),
    private val requireHttps: Boolean = true,
) : SignedUrlUploader {
    override suspend fun put(
        upload: SignedUpload,
        bytes: ByteArray,
        onProgress: (Float) -> Unit,
    ): SignedPutResult {
        val parsed = upload.url.toHttpUrlOrNull()
            ?: return SignedPutResult.Failure(UploadFailureKind.PROTOCOL)
        if (requireHttps && parsed.scheme != "https") {
            return SignedPutResult.Failure(UploadFailureKind.PROTOCOL)
        }
        val builder = Request.Builder()
            .url(parsed)
            .put(ProgressRequestBody(bytes, onProgress))
        for ((name, value) in upload.headers) {
            if (name.equals("Authorization", ignoreCase = true)) continue
            builder.header(name, value)
        }
        val request = builder.build()
        return try {
            execute(request) { status ->
                when (status) {
                    200, 201, 204 -> SignedPutResult.Success(status)
                    412 -> SignedPutResult.AlreadyExists(status)
                    413 -> SignedPutResult.Failure(UploadFailureKind.TOO_LARGE, status)
                    408 -> SignedPutResult.Failure(UploadFailureKind.TIMEOUT, status)
                    429 -> SignedPutResult.Failure(UploadFailureKind.RATE_LIMITED, status)
                    in 500..599 -> SignedPutResult.Failure(UploadFailureKind.SERVER, status)
                    // URL expirada/assinatura inválida/4xx do PUT: reenvio manual com o mesmo lote.
                    else -> SignedPutResult.Failure(UploadFailureKind.UPLOAD_INCOMPLETE, status)
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: SocketTimeoutException) {
            SignedPutResult.Failure(UploadFailureKind.TIMEOUT)
        } catch (e: InterruptedIOException) {
            SignedPutResult.Failure(UploadFailureKind.TIMEOUT)
        } catch (e: IOException) {
            SignedPutResult.Failure(UploadFailureKind.NETWORK)
        } catch (e: Exception) {
            SignedPutResult.Failure(UploadFailureKind.PROTOCOL)
        }
    }

    private suspend fun <T> execute(request: Request, parse: (Int) -> T): T = coroutineScope {
        val call = httpClient.newCall(request)
        val canceller = launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                awaitCancellation()
            } finally {
                call.cancel()
            }
        }
        try {
            withContext(Dispatchers.IO) { call.execute().use { parse(it.code) } }
        } finally {
            canceller.cancel()
        }
    }

    private class ProgressRequestBody(
        private val bytes: ByteArray,
        private val onProgress: (Float) -> Unit,
    ) : RequestBody() {
        override fun contentType(): MediaType = "application/zip".toMediaType()
        override fun contentLength(): Long = bytes.size.toLong()
        override fun writeTo(sink: BufferedSink) {
            var offset = 0
            while (offset < bytes.size) {
                val n = minOf(CHUNK_BYTES, bytes.size - offset)
                sink.write(bytes, offset, n)
                offset += n
                onProgress(offset.toFloat() / bytes.size)
            }
        }
    }

    companion object {
        private const val CHUNK_BYTES = 8 * 1024

        fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .callTimeout(30, TimeUnit.SECONDS)
            .followRedirects(false)
            .followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .build()
    }
}
