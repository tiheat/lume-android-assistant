package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.net.CleartextPolicy
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class ContributionUploaderTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun uploader(baseUrl: String = server.url("/").toString(), policy: CleartextPolicy = CleartextPolicy.AllowCleartext) =
        ContributionUploader(baseUrl, policy, ContributionUploader.defaultHttpClient())

    private fun batch(bytes: ByteArray = "zip-ficticio".toByteArray()) = ContributionBatch("batch-local", bytes)

    @Test
    fun `envia zip anonimo por https e devolve recibo`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"batch_id":"batch-servidor","delete_token":"tok-123"}"""))
        val progress = mutableListOf<Float>()
        val result = uploader().upload(batch()) { progress += it }
        assertEquals(ContributionUploadResult.Success("batch-servidor", "tok-123"), result)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/v1/voice-contributions", request.path)
        assertEquals("application/zip", request.getHeader("Content-Type"))
        assertTrue("sem chave/autenticação no upload", request.getHeader("Authorization") == null)
        assertTrue("sem cabeçalho de segredo", request.getHeader("X-Pilot-Invite") == null)
        assertTrue(request.body.readByteArray().contentEquals("zip-ficticio".toByteArray()))
        assertEquals(1f, progress.last(), 0f)
    }

    @Test
    fun `mapeia erros do servidor para mensagens curtas`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(429).setBody("""{"error":"RATE_LIMITED"}"""))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.RATE_LIMITED, 429), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(413).setBody("""{"error":"TOO_LARGE"}"""))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE, 413), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(422).setBody("""{"error":"BAD_MANIFEST"}"""))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.BAD_BATCH, 422), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(403).setBody("""{"error":"INVITE_REQUIRED"}"""))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.INVITE_REQUIRED, 403), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(503).setBody("""{"error":"UNAVAILABLE"}"""))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.UNAVAILABLE, 503), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(500).setBody("erro"))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.SERVER, 500), uploader().upload(batch()))
    }

    @Test
    fun `nao segue redirect e devolve protocolo`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(302).setHeader("Location", server.url("/outro")))
        val result = uploader().upload(batch())
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.PROTOCOL, 302), result)
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `exige endpoint configurado e https em release`() = runBlocking {
        assertFalse(ContributionUploader("", CleartextPolicy.HttpsOnly).configured)
        val http = uploader(policy = CleartextPolicy.HttpsOnly)
        assertFalse(http.configured)
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.NOT_CONFIGURED), http.upload(batch()))
        assertFalse(ContributionUploader("http://host:4000", CleartextPolicy.HttpsOnly).configured)
        assertTrue(ContributionUploader("https://voz.exemplo", CleartextPolicy.HttpsOnly).configured)
    }

    @Test
    fun `rejeita zip vazio ou acima do limite sem fazer requisicao`() = runBlocking {
        assertFalse(uploader().upload(batch(ByteArray(0))).let { it is ContributionUploadResult.Success })
        val huge = ByteArray(ContributionPolicy.MAX_ZIP_BYTES + 1)
        val result = uploader().upload(batch(huge))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.TOO_LARGE), result)
        assertEquals(0, server.requestCount)
    }

    @Test
    fun `apaga lote com token no cabecalho e trata snapshot`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(204))
        assertEquals(ContributionDeleteResult.Deleted, uploader().delete("batch-123", "tok-abc"))
        val req = server.takeRequest()
        assertEquals("DELETE", req.method)
        assertEquals("/v1/voice-contributions/batch-123", req.path)
        assertEquals("Bearer tok-abc", req.getHeader("Authorization"))

        server.enqueue(MockResponse().setResponseCode(409).setBody("""{"error":"SNAPSHOTTED"}"""))
        assertEquals(ContributionDeleteResult.Snapshotted, uploader().delete("batch-123", "tok-abc"))

        server.enqueue(MockResponse().setResponseCode(404).setBody("""{"error":"NOT_FOUND"}"""))
        val failed = uploader().delete("batch-x", "tok")
        assertTrue(failed is ContributionDeleteResult.Failure)
    }
}
