package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.net.CleartextPolicy
import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.TimeUnit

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

    private fun uploader(
        baseUrl: String = server.url("/").toString(),
        policy: CleartextPolicy = CleartextPolicy.AllowCleartext,
        httpClient: OkHttpClient = ContributionUploader.defaultHttpClient(),
        inviteCode: String = "",
    ) = ContributionUploader(baseUrl, policy, httpClient, inviteCode)

    private fun batch(bytes: ByteArray = "zip-ficticio".toByteArray(), token: String = "token-local") =
        ContributionBatch("batch-local", bytes, token)

    @Test
    fun `envia zip sem conta com X-Delete-Token e devolve recibo`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"batch_id":"batch-servidor","delete_token":"tok-123"}"""))
        val progress = mutableListOf<Float>()
        val result = uploader().upload(batch()) { progress += it }
        assertEquals(ContributionUploadResult.Success("batch-servidor", "tok-123"), result)
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/v1/voice-contributions", request.path)
        assertEquals("application/zip", request.getHeader("Content-Type"))
        assertNull("sem Authorization no upload", request.getHeader("Authorization"))
        assertNull("sem convite por padrão", request.getHeader("X-Pilot-Invite"))
        assertEquals("token-local", request.getHeader("X-Delete-Token"))
        assertTrue(request.body.readByteArray().contentEquals("zip-ficticio".toByteArray()))
        assertEquals(1f, progress.last(), 0f)
    }

    @Test
    fun `cliente padrao nao faz reenvio oculto`() {
        assertFalse(ContributionUploader.defaultHttpClient().retryOnConnectionFailure)
    }

    @Test
    fun `convite opcional vai em X-Pilot-Invite quando configurado`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"batch_id":"b","delete_token":"t"}"""))
        uploader(inviteCode = "convite-piloto-123").upload(batch())
        val request = server.takeRequest()
        assertEquals("convite-piloto-123", request.getHeader("X-Pilot-Invite"))
    }

    @Test
    fun `aceita 200 ou 201 como sucesso e usa fallback em corpo vazio`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"batch_id":"batch-local","delete_token":"token-local"}"""))
        assertEquals(ContributionUploadResult.Success("batch-local", "token-local"), uploader().upload(batch()))

        server.enqueue(MockResponse().setResponseCode(201).setBody(""))
        assertEquals(ContributionUploadResult.Success("batch-local", "token-local"), uploader().upload(batch()))
        assertEquals(2, server.requestCount)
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
    fun `timeout vira TIMEOUT e retry manual reusa o mesmo zip e token`() = runBlocking {
        val client = OkHttpClient.Builder()
            .connectTimeout(300, TimeUnit.MILLISECONDS)
            .readTimeout(300, TimeUnit.MILLISECONDS)
            .writeTimeout(300, TimeUnit.MILLISECONDS)
            .callTimeout(700, TimeUnit.MILLISECONDS)
            .retryOnConnectionFailure(false)
            .followRedirects(false)
            .followSslRedirects(false)
            .build()
        server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
        val first = uploader(httpClient = client).upload(batch(bytes = "mesmo-zip".toByteArray(), token = "mesmo-token"))
        assertEquals(ContributionUploadResult.Failure(UploadFailureKind.TIMEOUT), first)
        val firstRequest = server.takeRequest(2, TimeUnit.SECONDS)!!
        val firstPath = firstRequest.path
        val firstToken = firstRequest.getHeader("X-Delete-Token")
        val firstBody = firstRequest.body.readByteArray()

        val retryServer = MockWebServer().apply { start() }
        try {
            retryServer.enqueue(MockResponse().setResponseCode(200).setBody("""{"batch_id":"batch-local","delete_token":"mesmo-token"}"""))
            val retry = uploader(baseUrl = retryServer.url("/").toString(), httpClient = client)
                .upload(batch(bytes = "mesmo-zip".toByteArray(), token = "mesmo-token"))
            assertEquals(ContributionUploadResult.Success("batch-local", "mesmo-token"), retry)
            val retryRequest = retryServer.takeRequest(2, TimeUnit.SECONDS)!!
            assertEquals(firstPath, retryRequest.path)
            assertEquals("mesmo-token", firstToken)
            assertEquals("mesmo-token", retryRequest.getHeader("X-Delete-Token"))
            assertTrue(firstBody.contentEquals("mesmo-zip".toByteArray()))
            assertTrue(retryRequest.body.readByteArray().contentEquals("mesmo-zip".toByteArray()))
        } finally {
            retryServer.shutdown()
        }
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
