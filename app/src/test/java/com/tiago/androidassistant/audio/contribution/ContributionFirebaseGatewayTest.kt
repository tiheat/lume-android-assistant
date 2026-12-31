package com.tiago.androidassistant.audio.contribution

import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ContributionFirebaseGatewayTest {
    private class FakeCaller : ContributionCaller {
        val preparePayloads = mutableListOf<Map<String, Any?>>()
        val completePayloads = mutableListOf<Map<String, Any?>>()
        val deletePayloads = mutableListOf<Map<String, Any?>>()
        var prepareResult: ContributionCallResult = ok(
            mapOf(
                "batch_id" to BATCH_ID,
                "state" to "pending_upload",
                "upload" to mapOf(
                    "method" to "PUT",
                    "url" to "https://storage.googleapis.com/bucket/incoming/$BATCH_ID.zip?X-Goog-Signature=abc",
                    "headers" to mapOf(
                        "Content-Type" to "application/zip",
                        "x-goog-if-generation-match" to "0",
                        "x-goog-content-length-range" to "0,8388608",
                    ),
                    "expires_at" to "2026-12-28T18:10:00Z",
                ),
                "idempotent" to false,
            ),
        )
        var completeResult: ContributionCallResult = ok(
            mapOf(
                "batch_id" to BATCH_ID,
                "delete_token" to TOKEN,
                "state" to "quarantine",
                "reason" to "awaiting_moderation",
                "received_at" to "2026-12-28T18:12:34Z",
                "idempotent" to false,
            ),
        )
        var deleteResult: ContributionCallResult = ok(mapOf("batch_id" to BATCH_ID, "state" to "deleted"))

        override suspend fun prepare(payload: Map<String, Any?>): ContributionCallResult {
            preparePayloads += payload
            return prepareResult
        }

        override suspend fun complete(payload: Map<String, Any?>): ContributionCallResult {
            completePayloads += payload
            return completeResult
        }

        override suspend fun delete(payload: Map<String, Any?>): ContributionCallResult {
            deletePayloads += payload
            return deleteResult
        }
    }

    private class FakeUploader : SignedUrlUploader {
        var result: SignedPutResult = SignedPutResult.Success(200)
        var calls = 0
        var lastUpload: SignedUpload? = null
        var lastBytes: ByteArray? = null
        override suspend fun put(
            upload: SignedUpload,
            bytes: ByteArray,
            onProgress: (Float) -> Unit,
        ): SignedPutResult {
            calls++
            lastUpload = upload
            lastBytes = bytes
            onProgress(0.5f)
            return result
        }
    }

    private val config = ContributionFirebaseConfig(
        projectId = "lume-voice-pilot",
        applicationId = "1:123:android:abc",
        apiKey = "public-api-key",
        gcmSenderId = "123456789012",
        storageBucket = "lume-voice-pilot.firebasestorage.app",
        region = "southamerica-east1",
        inviteCode = "convite-piloto",
    )
    private val batch = ContributionBatch(
        batchId = BATCH_ID,
        zip = "zip-ficticio".toByteArray(),
        deleteToken = TOKEN,
        sessionId = SESSION_ID,
        installId = INSTALL_ID,
    )

    @Test
    fun `prepare envia metadados e convite, PUT usa cabecalhos assinados e complete devolve recibo`() = runBlocking {
        val caller = FakeCaller()
        val uploader = FakeUploader()
        val progress = mutableListOf<Float>()
        val result = FirebaseContributionGateway(config, caller, uploader).upload(batch) { progress += it }

        assertEquals(ContributionUploadResult.Success(BATCH_ID, TOKEN), result)
        val payload = caller.preparePayloads.single()
        assertEquals(BATCH_ID, payload["batch_id"])
        assertEquals(SESSION_ID, payload["session_id"])
        assertEquals(INSTALL_ID, payload["install_id"])
        assertEquals("piloto-2026-12-28-v3", payload["consent_version"])
        assertEquals(batch.zip.size, payload["zip_size"])
        assertEquals(FirebaseContributionGateway.sha256Hex(batch.zip), payload["zip_sha256"])
        assertEquals(TOKEN, payload["delete_token"])
        assertEquals("convite-piloto", payload["invite"])

        val upload = uploader.lastUpload!!
        assertEquals("application/zip", upload.headers["Content-Type"])
        assertEquals("0", upload.headers["x-goog-if-generation-match"])
        assertEquals("0,8388608", upload.headers["x-goog-content-length-range"])
        assertTrue(uploader.lastBytes!!.contentEquals(batch.zip))
        assertEquals(mapOf("batch_id" to BATCH_ID, "delete_token" to TOKEN), caller.completePayloads.single())
        assertEquals(1f, progress.last(), 0f)
        assertEquals(1, uploader.calls)
    }

    @Test
    fun `sem convite configurado o payload omite invite`() = runBlocking {
        val caller = FakeCaller()
        val uploader = FakeUploader()
        val result = FirebaseContributionGateway(config.copy(inviteCode = ""), caller, uploader).upload(batch)
        assertTrue(result is ContributionUploadResult.Success)
        assertFalse(caller.preparePayloads.single().containsKey("invite"))
    }

    @Test
    fun `prepare idempotente com recibo ja existente nao faz PUT nem complete`() = runBlocking {
        val caller = FakeCaller().apply {
            prepareResult = ok(
                mapOf(
                    "batch_id" to BATCH_ID,
                    "delete_token" to TOKEN,
                    "state" to "quarantine",
                    "received_at" to "2026-12-28T18:12:34Z",
                    "idempotent" to true,
                ),
            )
        }
        val uploader = FakeUploader()
        val result = FirebaseContributionGateway(config, caller, uploader).upload(batch)
        assertEquals(ContributionUploadResult.Success(BATCH_ID, TOKEN), result)
        assertEquals(0, uploader.calls)
        assertTrue(caller.completePayloads.isEmpty())
    }

    @Test
    fun `PUT 412 ja enviado segue para complete e nao repete o PUT`() = runBlocking {
        val caller = FakeCaller()
        val uploader = FakeUploader().apply { result = SignedPutResult.AlreadyExists(412) }
        val result = FirebaseContributionGateway(config, caller, uploader).upload(batch)
        assertEquals(ContributionUploadResult.Success(BATCH_ID, TOKEN), result)
        assertEquals(1, uploader.calls)
        assertEquals(1, caller.completePayloads.size)
    }

    @Test
    fun `upload incompleto no complete permite retry manual com o mesmo lote`() = runBlocking {
        val caller = FakeCaller().apply {
            completeResult = ContributionCallResult.Error(UploadFailureKind.UPLOAD_INCOMPLETE, detailsError = "UPLOAD_INCOMPLETE")
        }
        val uploader = FakeUploader()
        val gateway = FirebaseContributionGateway(config, caller, uploader)
        val first = gateway.upload(batch)
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.UPLOAD_INCOMPLETE), first)
        assertEquals(1, uploader.calls)
        caller.completeResult = ok(mapOf("batch_id" to BATCH_ID, "delete_token" to TOKEN, "state" to "quarantine"))
        val retry = gateway.upload(batch)
        assertEquals(ContributionUploadResult.Success(BATCH_ID, TOKEN), retry)
        assertEquals(2, uploader.calls)
        assertEquals(2, caller.preparePayloads.size)
        assertEquals(caller.preparePayloads[0], caller.preparePayloads[1])
    }

    @Test
    fun `erros de prepare e complete viram falhas tipadas sem chamar etapas seguintes`() = runBlocking {
        val cases = listOf(
            "APP_CHECK" to UploadFailureKind.APP_CHECK,
            "UNAUTHENTICATED" to UploadFailureKind.UNAUTHENTICATED,
            "CONSENT_VERSION" to UploadFailureKind.CONSENT_VERSION,
            "BAD_REQUEST" to UploadFailureKind.BAD_REQUEST,
            "BAD_ZIP" to UploadFailureKind.BAD_ZIP,
            "BAD_MANIFEST" to UploadFailureKind.BAD_MANIFEST,
            "BAD_AUDIO" to UploadFailureKind.BAD_AUDIO,
            "INVITE_REQUIRED" to UploadFailureKind.INVITE_REQUIRED,
            "DUPLICATE" to UploadFailureKind.DUPLICATE,
            "RATE_LIMITED" to UploadFailureKind.RATE_LIMITED,
        )
        for ((code, kind) in cases) {
            val caller = FakeCaller().apply {
                prepareResult = ContributionCallResult.Error(kind, code = "INVALID_ARGUMENT", detailsError = code)
            }
            val uploader = FakeUploader()
            val result = FirebaseContributionGateway(config, caller, uploader).upload(batch)
            assertEquals("erro $code", ContributionUploadResult.Failure(kind), result)
            assertEquals(0, uploader.calls)
            assertTrue(caller.completePayloads.isEmpty())
        }
    }

    @Test
    fun `delete mapeia sucesso, snapshot, token invalido e ausente`() = runBlocking {
        val caller = FakeCaller()
        val gateway = FirebaseContributionGateway(config, caller, FakeUploader())
        assertEquals(ContributionDeleteResult.Deleted, gateway.delete(BATCH_ID, TOKEN))
        assertEquals(mapOf("batch_id" to BATCH_ID, "delete_token" to TOKEN), caller.deletePayloads.last())

        caller.deleteResult = ContributionCallResult.Error(
            UploadFailureKind.BAD_REQUEST,
            code = "FAILED_PRECONDITION",
            detailsError = "SNAPSHOTTED",
        )
        assertEquals(ContributionDeleteResult.Snapshotted, gateway.delete(BATCH_ID, TOKEN))

        caller.deleteResult = ContributionCallResult.Error(
            UploadFailureKind.FORBIDDEN,
            code = "PERMISSION_DENIED",
            detailsError = "FORBIDDEN",
        )
        assertEquals(
            ContributionDeleteResult.Failure(UploadFailureKind.FORBIDDEN),
            gateway.delete(BATCH_ID, TOKEN),
        )

        caller.deleteResult = ContributionCallResult.Error(
            UploadFailureKind.NOT_FOUND,
            code = "NOT_FOUND",
            detailsError = "NOT_FOUND",
        )
        assertEquals(
            ContributionDeleteResult.Failure(UploadFailureKind.NOT_FOUND),
            gateway.delete(BATCH_ID, TOKEN),
        )
    }

    @Test
    fun `mapeia details error e codigos HttpsError preservando retry e integridade`() {
        assertEquals(UploadFailureKind.APP_CHECK, ContributionFailureMapper.map("UNAUTHENTICATED", null))
        assertEquals(UploadFailureKind.APP_CHECK, ContributionFailureMapper.map("PERMISSION_DENIED", null))
        assertEquals(UploadFailureKind.APP_CHECK, ContributionFailureMapper.map("PERMISSION_DENIED", "APP_CHECK"))
        assertEquals(UploadFailureKind.UNAUTHENTICATED, ContributionFailureMapper.map("UNAUTHENTICATED", "UNAUTHENTICATED"))
        assertEquals(UploadFailureKind.CONSENT_VERSION, ContributionFailureMapper.map("INVALID_ARGUMENT", "CONSENT_VERSION"))
        assertEquals(UploadFailureKind.BAD_REQUEST, ContributionFailureMapper.map("INVALID_ARGUMENT", "BAD_REQUEST"))
        assertEquals(UploadFailureKind.BAD_MANIFEST, ContributionFailureMapper.map("INVALID_ARGUMENT", "BAD_MANIFEST"))
        assertEquals(UploadFailureKind.BAD_ZIP, ContributionFailureMapper.map("INVALID_ARGUMENT", "BAD_ZIP"))
        assertEquals(UploadFailureKind.BAD_AUDIO, ContributionFailureMapper.map("INVALID_ARGUMENT", "BAD_AUDIO"))
        assertEquals(UploadFailureKind.UPLOAD_INCOMPLETE, ContributionFailureMapper.map("FAILED_PRECONDITION", "UPLOAD_INCOMPLETE"))
        assertEquals(UploadFailureKind.DUPLICATE, ContributionFailureMapper.map("ALREADY_EXISTS", "DUPLICATE"))
        assertEquals(UploadFailureKind.RATE_LIMITED, ContributionFailureMapper.map("RESOURCE_EXHAUSTED", null))
        assertEquals(UploadFailureKind.UNAVAILABLE, ContributionFailureMapper.map("UNAVAILABLE", null))
        assertEquals(UploadFailureKind.FORBIDDEN, ContributionFailureMapper.map("PERMISSION_DENIED", "FORBIDDEN"))
        assertEquals(UploadFailureKind.NOT_FOUND, ContributionFailureMapper.map("NOT_FOUND", null))
        assertEquals(UploadFailureKind.TOO_LARGE, ContributionFailureMapper.map("INVALID_ARGUMENT", "TOO_LARGE"))
        assertEquals(UploadFailureKind.TIMEOUT, ContributionFailureMapper.map("DEADLINE_EXCEEDED", null))
        assertEquals(UploadFailureKind.SERVER, ContributionFailureMapper.map("INTERNAL", null))
        assertEquals(UploadFailureKind.PROTOCOL, ContributionFailureMapper.map("WHATEVER", null))
    }

    @Test
    fun `configuracao Firebase fica oculta enquanto incompleta`() {
        assertFalse(ContributionFirebaseConfig().configured)
        assertFalse(ContributionFirebaseConfig(projectId = "p").configured)
        assertFalse(ContributionFirebaseConfig(projectId = "p", applicationId = "a", apiKey = "k", gcmSenderId = "123", region = "").configured)
        assertFalse(ContributionFirebaseConfig(projectId = "p", applicationId = "a", apiKey = "k").configured)
        assertTrue(
            ContributionFirebaseConfig(
                projectId = "p",
                applicationId = "a",
                apiKey = "k",
                gcmSenderId = "123",
            ).configured,
        )
        assertEquals("southamerica-east1", ContributionFirebaseConfig.DEFAULT_REGION)
    }

    @Test
    fun `sha256 do zip e hex minusculo do conteudo`() {
        assertEquals(
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            FirebaseContributionGateway.sha256Hex("abc".toByteArray()),
        )
    }

    private companion object {
        const val BATCH_ID = "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b"
        const val SESSION_ID = "c0a8012e-1b2c-4d3e-8f4a-5b6c7d8e9f00"
        const val INSTALL_ID = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d"
        const val TOKEN = "0123456789abcdef0123456789abcdef"

        fun ok(data: Map<String, Any?>): ContributionCallResult = ContributionCallResult.Ok(data)
    }
}
