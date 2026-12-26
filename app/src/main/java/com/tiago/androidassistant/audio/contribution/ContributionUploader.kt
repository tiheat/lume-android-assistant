package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.data.SettingsValidator
import com.tiago.androidassistant.net.CleartextPolicy
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.Response
import okio.BufferedSink
import java.io.IOException
import java.io.InterruptedIOException
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit

/**
 * Cliente anônimo do piloto de crowdsourcing (ADR 0035 §7): `POST /v1/voice-contributions`
 * (ZIP único, HTTPS em release, sem chave/segredo) e `DELETE /v1/voice-contributions/{batch_id}`
 * com o token de exclusão. Sem redirects, sem logs de corpo; nada é enviado em background.
 */
class ContributionUploader(
    baseUrl: String,
    private val cleartextPolicy: CleartextPolicy = CleartextPolicy.HttpsOnly,
    private val httpClient: OkHttpClient = defaultHttpClient(),
    private val inviteCode: String = "",
) {
    private val base = baseUrl.trim()

    val configured: Boolean get() = collectionUrl() != null

    suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit = {}): ContributionUploadResult {
        val url = collectionUrl() ?: return ContributionUploadResult.Failure(UploadFailureKind.NOT_CONFIGURED)
        if (batch.zip.isEmpty() || batch.zip.size > ContributionPolicy.MAX_ZIP_BYTES) {
            return ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE)
        }
        val request = Request.Builder()
            .url(url)
            .post(ProgressRequestBody(batch.zip, onProgress))
            .header("Accept", "application/json")
            .apply {
                if (batch.deleteToken.isNotBlank()) header("X-Delete-Token", batch.deleteToken)
                if (inviteCode.isNotBlank()) header("X-Pilot-Invite", inviteCode)
            }
            .build()
        return try {
            execute(request) { response ->
                val status = response.code
                val body = response.peekBody(MAX_RESPONSE_BYTES).string()
                if (status == 201 || status == 200) {
                    val ack = parseAck(body)
                    val id = ack?.first ?: batch.batchId
                    val token = ack?.second ?: batch.deleteToken
                    if (id.isBlank() || token.isBlank()) {
                        ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL, status)
                    } else {
                        ContributionUploadResult.Success(id, token)
                    }
                } else {
                    uploadFailure(status, errorCode(body))
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: SocketTimeoutException) {
            ContributionUploadResult.Failure(UploadFailureKind.TIMEOUT)
        } catch (e: InterruptedIOException) {
            ContributionUploadResult.Failure(UploadFailureKind.TIMEOUT)
        } catch (e: IOException) {
            ContributionUploadResult.Failure(UploadFailureKind.NETWORK)
        } catch (e: Exception) {
            ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL)
        }
    }

    suspend fun delete(batchId: String, deleteToken: String): ContributionDeleteResult {
        val collection = collectionUrl() ?: return ContributionDeleteResult.Failure(UploadFailureKind.NOT_CONFIGURED)
        if (batchId.isBlank() || deleteToken.isBlank()) {
            return ContributionDeleteResult.Failure(UploadFailureKind.BAD_BATCH)
        }
        val url = collection.newBuilder().addPathSegment(batchId).build()
        val request = Request.Builder()
            .url(url)
            .delete()
            .header("Authorization", "Bearer $deleteToken")
            .header("Accept", "application/json")
            .build()
        return try {
            execute(request) { response ->
                val status = response.code
                when (status) {
                    204, 200 -> ContributionDeleteResult.Deleted
                    409 -> ContributionDeleteResult.Snapshotted
                    else -> {
                        val body = response.peekBody(MAX_RESPONSE_BYTES).string()
                        ContributionDeleteResult.Failure(uploadFailure(status, errorCode(body)).kind, status)
                    }
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: SocketTimeoutException) {
            ContributionDeleteResult.Failure(UploadFailureKind.TIMEOUT)
        } catch (e: InterruptedIOException) {
            ContributionDeleteResult.Failure(UploadFailureKind.NETWORK)
        } catch (e: IOException) {
            ContributionDeleteResult.Failure(UploadFailureKind.NETWORK)
        } catch (e: Exception) {
            ContributionDeleteResult.Failure(UploadFailureKind.PROTOCOL)
        }
    }

    private fun collectionUrl(): HttpUrl? {
        if (base.isEmpty() || SettingsValidator.validateBaseUrl(base, cleartextPolicy) != null) return null
        val parsed = base.toHttpUrlOrNull() ?: return null
        if (!cleartextPolicy.allows(parsed)) return null
        return parsed.newBuilder().addPathSegment("v1").addPathSegment("voice-contributions").build()
    }

    private suspend fun <T> execute(request: Request, parse: (Response) -> T): T = coroutineScope {
        val call = httpClient.newCall(request)
        val canceller = launch(start = CoroutineStart.UNDISPATCHED) {
            try {
                awaitCancellation()
            } finally {
                call.cancel()
            }
        }
        try {
            withContext(Dispatchers.IO) { call.execute().use(parse) }
        } finally {
            canceller.cancel()
        }
    }

    private fun parseAck(body: String): Pair<String, String>? = runCatching {
        if (body.isBlank()) return@runCatching null
        val obj = json.parseToJsonElement(body).jsonObject
        val id = obj["batch_id"]?.jsonPrimitive?.contentOrNull?.takeIf { it.isNotBlank() }
        val token = obj["delete_token"]?.jsonPrimitive?.contentOrNull?.takeIf { it.isNotBlank() }
        if (id != null && token != null) id to token else null
    }.getOrNull()

    private fun errorCode(body: String): String? = runCatching {
        val obj: JsonObject = json.parseToJsonElement(body).jsonObject
        obj["error"]?.jsonPrimitive?.contentOrNull
    }.getOrNull()

    private fun uploadFailure(status: Int, error: String?): ContributionUploadResult.Failure = when {
        status == 413 || error == "TOO_LARGE" -> ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE, status)
        status == 429 || error == "RATE_LIMITED" -> ContributionUploadResult.Failure(UploadFailureKind.RATE_LIMITED, status)
        status == 403 || error == "INVITE_REQUIRED" -> ContributionUploadResult.Failure(UploadFailureKind.INVITE_REQUIRED, status)
        status == 409 || error == "DUPLICATE" -> ContributionUploadResult.Failure(UploadFailureKind.DUPLICATE, status)
        error in setOf("BAD_ZIP", "BAD_MANIFEST", "BAD_AUDIO") -> ContributionUploadResult.Failure(UploadFailureKind.BAD_BATCH, status)
        status == 503 || error == "UNAVAILABLE" -> ContributionUploadResult.Failure(UploadFailureKind.UNAVAILABLE, status)
        status in 500..599 -> ContributionUploadResult.Failure(UploadFailureKind.SERVER, status)
        status in 400..499 -> ContributionUploadResult.Failure(UploadFailureKind.BAD_BATCH, status)
        else -> ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL, status)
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
        private const val MAX_RESPONSE_BYTES = 4_096L
        private const val CHUNK_BYTES = 8 * 1024
        private val json = Json { ignoreUnknownKeys = true; isLenient = true }

        fun defaultHttpClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(30, TimeUnit.SECONDS)
            .callTimeout(30, TimeUnit.SECONDS)
            .followRedirects(false)
            .followSslRedirects(false)
            // Sem reenvio oculto: retry manual e idempotente (mesmo batch/hash/token).
            .retryOnConnectionFailure(false)
            .build()
    }
}
