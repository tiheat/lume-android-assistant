package com.tiago.androidassistant.audio.contribution

import java.security.MessageDigest

/** Resultado bruto de um callable Firebase (já convertido para Map/erro pelo chamador). */
sealed interface ContributionCallResult {
    data class Ok(val data: Map<String, Any?>) : ContributionCallResult
    data class Error(
        val kind: UploadFailureKind,
        val code: String? = null,
        val detailsError: String? = null,
        val httpStatus: Int? = null,
    ) : ContributionCallResult
}

/** Porta dos callables `prepareContribution`/`completeContribution`/`deleteContribution`. */
interface ContributionCaller {
    suspend fun prepare(payload: Map<String, Any?>): ContributionCallResult
    suspend fun complete(payload: Map<String, Any?>): ContributionCallResult
    suspend fun delete(payload: Map<String, Any?>): ContributionCallResult
}

/** URL V4 assinada de PUT retornada por `prepareContribution` (headers exatos do servidor). */
data class SignedUpload(
    val url: String,
    val headers: Map<String, String>,
    val expiresAt: String = "",
)

sealed interface SignedPutResult {
    data class Success(val status: Int) : SignedPutResult
    /** HTTP 412: o objeto já existe (`if-generation-match: 0`); seguir para `complete`. */
    data class AlreadyExists(val status: Int = 412) : SignedPutResult
    data class Failure(val kind: UploadFailureKind, val httpStatus: Int? = null) : SignedPutResult
}

/** PUT binário do ZIP na URL V4 assinada (OkHttp; sem token Firebase, sem SDK de Storage). */
interface SignedUrlUploader {
    suspend fun put(upload: SignedUpload, bytes: ByteArray, onProgress: (Float) -> Unit = {}): SignedPutResult
}

/**
 * Mapeia erros de callables (`details.error`/código HttpsError) para [UploadFailureKind].
 * Sem `details` em `UNAUTHENTICATED`/`PERMISSION_DENIED` é o enforcement de App Check (o
 * chamador já tentou refazer o login anônimo uma vez): falha de integridade `APP_CHECK`.
 */
object ContributionFailureMapper {
    fun map(code: String?, detailsError: String?): UploadFailureKind {
        val detail = detailsError?.trim()?.uppercase()
        when (detail) {
            "APP_CHECK" -> return UploadFailureKind.APP_CHECK
            "UNAUTHENTICATED" -> return UploadFailureKind.UNAUTHENTICATED
            "CONSENT_VERSION" -> return UploadFailureKind.CONSENT_VERSION
            "BAD_REQUEST" -> return UploadFailureKind.BAD_REQUEST
            "BAD_ZIP" -> return UploadFailureKind.BAD_ZIP
            "BAD_MANIFEST" -> return UploadFailureKind.BAD_MANIFEST
            "BAD_AUDIO" -> return UploadFailureKind.BAD_AUDIO
            "UPLOAD_INCOMPLETE" -> return UploadFailureKind.UPLOAD_INCOMPLETE
            "TOO_LARGE" -> return UploadFailureKind.TOO_LARGE
            "RATE_LIMITED" -> return UploadFailureKind.RATE_LIMITED
            "INVITE_REQUIRED" -> return UploadFailureKind.INVITE_REQUIRED
            "DUPLICATE" -> return UploadFailureKind.DUPLICATE
            "UNAVAILABLE" -> return UploadFailureKind.UNAVAILABLE
            "FORBIDDEN" -> return UploadFailureKind.FORBIDDEN
            "NOT_FOUND" -> return UploadFailureKind.NOT_FOUND
            "SNAPSHOTTED" -> return UploadFailureKind.BAD_REQUEST
            "BAD_BATCH" -> return UploadFailureKind.BAD_BATCH
            "SERVER" -> return UploadFailureKind.SERVER
            "TIMEOUT" -> return UploadFailureKind.TIMEOUT
            "NETWORK" -> return UploadFailureKind.NETWORK
            "PROTOCOL" -> return UploadFailureKind.PROTOCOL
            "NOT_CONFIGURED" -> return UploadFailureKind.NOT_CONFIGURED
        }
        return when (code?.trim()?.uppercase()) {
            "UNAUTHENTICATED", "PERMISSION_DENIED" -> UploadFailureKind.APP_CHECK
            "INVALID_ARGUMENT", "OUT_OF_RANGE" -> UploadFailureKind.BAD_REQUEST
            "ALREADY_EXISTS" -> UploadFailureKind.DUPLICATE
            "RESOURCE_EXHAUSTED" -> UploadFailureKind.RATE_LIMITED
            "FAILED_PRECONDITION" -> UploadFailureKind.UPLOAD_INCOMPLETE
            "UNAVAILABLE", "UNIMPLEMENTED" -> UploadFailureKind.UNAVAILABLE
            "DEADLINE_EXCEEDED" -> UploadFailureKind.TIMEOUT
            "NOT_FOUND" -> UploadFailureKind.NOT_FOUND
            "INTERNAL", "UNKNOWN", "ABORTED", "DATA_LOSS" -> UploadFailureKind.SERVER
            else -> UploadFailureKind.PROTOCOL
        }
    }
}

/**
 * Fluxo único do app no Firebase (ADR 0035): `prepareContribution` → PUT OkHttp na URL V4 assinada
 * (HTTP 412 = já enviado, segue para `complete`) → `completeContribution` → recibo local.
 * Puro/injetável: os testes JVM usam fakes de callable/PUT sem chaves nem SDK Firebase.
 */
class FirebaseContributionGateway(
    private val config: ContributionFirebaseConfig,
    private val caller: ContributionCaller,
    private val uploader: SignedUrlUploader,
) {
    suspend fun upload(
        batch: ContributionBatch,
        onProgress: (Float) -> Unit = {},
    ): ContributionUploadResult {
        if (batch.zip.isEmpty()) return ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE)
        if (batch.zip.size > ContributionPolicy.MAX_ZIP_BYTES) {
            return ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE)
        }
        if (batch.batchId.isBlank() || batch.sessionId.isBlank() || batch.installId.isBlank()) {
            return ContributionUploadResult.Failure(UploadFailureKind.BAD_REQUEST)
        }
        val consentVersion = batch.consentVersion.ifBlank { ContributionPolicy.CONSENT_VERSION }
        val prepare = caller.prepare(
            buildMap {
                put("batch_id", batch.batchId)
                put("session_id", batch.sessionId)
                put("install_id", batch.installId)
                put("consent_version", consentVersion)
                put("zip_size", batch.zip.size)
                put("zip_sha256", sha256Hex(batch.zip))
                put("delete_token", batch.deleteToken)
                if (config.inviteCode.isNotBlank()) put("invite", config.inviteCode)
            },
        )
        when (prepare) {
            is ContributionCallResult.Error -> return ContributionUploadResult.Failure(prepare.kind, prepare.httpStatus)
            is ContributionCallResult.Ok -> {
                val data = prepare.data
                val receipt = parseReceipt(data, batch.batchId, batch.deleteToken)
                if (receipt != null) {
                    onProgress(1f)
                    return receipt
                }
                val upload = parseSignedUpload(data)
                    ?: return ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL)
                onProgress(0f)
                val putResult = uploader.put(upload, batch.zip) { progress ->
                    onProgress((progress * PUT_PROGRESS_WEIGHT).coerceIn(0f, PUT_PROGRESS_WEIGHT))
                }
                when (putResult) {
                    is SignedPutResult.Failure -> return ContributionUploadResult.Failure(putResult.kind, putResult.httpStatus)
                    is SignedPutResult.Success, is SignedPutResult.AlreadyExists -> Unit
                }
                val complete = caller.complete(
                    mapOf(
                        "batch_id" to batch.batchId,
                        "delete_token" to batch.deleteToken,
                    ),
                )
                return when (complete) {
                    is ContributionCallResult.Error -> ContributionUploadResult.Failure(complete.kind, complete.httpStatus)
                    is ContributionCallResult.Ok -> {
                        val receiptResult = parseReceipt(complete.data, batch.batchId, batch.deleteToken)
                        if (receiptResult is ContributionUploadResult.Success) {
                            onProgress(1f)
                            receiptResult
                        } else {
                            ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL)
                        }
                    }
                }
            }
        }
    }

    suspend fun delete(batchId: String, deleteToken: String): ContributionDeleteResult {
        if (batchId.isBlank() || deleteToken.isBlank()) {
            return ContributionDeleteResult.Failure(UploadFailureKind.BAD_REQUEST)
        }
        return when (
            val result = caller.delete(mapOf("batch_id" to batchId, "delete_token" to deleteToken))
        ) {
            is ContributionCallResult.Error -> {
                if (result.detailsError?.trim()?.uppercase() == "SNAPSHOTTED" ||
                    result.code?.trim()?.uppercase() == "FAILED_PRECONDITION" && result.detailsError.isNullOrBlank()
                ) {
                    ContributionDeleteResult.Snapshotted
                } else {
                    ContributionDeleteResult.Failure(result.kind, result.httpStatus)
                }
            }
            is ContributionCallResult.Ok -> {
                val state = result.data["state"]?.toString()?.trim()?.lowercase()
                val returnedId = result.data["batch_id"]?.toString()?.trim().orEmpty()
                if (state == "deleted" || (state.isNullOrEmpty() && (returnedId.isEmpty() || returnedId == batchId))) {
                    ContributionDeleteResult.Deleted
                } else {
                    ContributionDeleteResult.Failure(UploadFailureKind.PROTOCOL)
                }
            }
        }
    }

    private fun parseReceipt(
        data: Map<String, Any?>,
        fallbackBatchId: String,
        fallbackToken: String,
    ): ContributionUploadResult.Success? {
        val state = data["state"]?.toString()?.trim()?.lowercase()
        val hasUpload = data["upload"] is Map<*, *>
        val id = data["batch_id"]?.toString()?.trim().orEmpty()
        val token = data["delete_token"]?.toString()?.trim().orEmpty()
        if (state == "pending_upload" || hasUpload) return null
        if (state != null && state !in setOf("quarantine", "approved")) return null
        if (id.isEmpty() && state == null) return null
        return ContributionUploadResult.Success(
            batchId = id.ifEmpty { fallbackBatchId },
            deleteToken = token.ifEmpty { fallbackToken },
        )
    }

    private fun parseSignedUpload(data: Map<String, Any?>): SignedUpload? {
        val upload = data["upload"] as? Map<*, *> ?: return null
        val url = upload["url"]?.toString()?.trim().orEmpty()
        if (url.isEmpty()) return null
        val rawHeaders = upload["headers"] as? Map<*, *> ?: emptyMap<Any?, Any?>()
        val headers = LinkedHashMap<String, String>()
        for ((k, v) in rawHeaders) {
            val key = k?.toString()?.trim().orEmpty()
            val value = v?.toString() ?: continue
            if (key.isNotEmpty()) headers[key] = value
        }
        if (headers.keys.none { it.equals("Content-Type", ignoreCase = true) }) {
            headers["Content-Type"] = "application/zip"
        }
        return SignedUpload(
            url = url,
            headers = headers,
            expiresAt = upload["expires_at"]?.toString().orEmpty(),
        )
    }

    companion object {
        private const val PUT_PROGRESS_WEIGHT = 0.95f

        fun sha256Hex(bytes: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }
}
