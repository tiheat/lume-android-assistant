package com.tiago.androidassistant.audio.contribution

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

class ContributionSignedUrlUploaderTest {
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

    private fun uploader(httpClient: OkHttpClient = SignedUrlOkHttpUploader.defaultHttpClient()) =
        SignedUrlOkHttpUploader(httpClient = httpClient, requireHttps = false)

    private fun upload(url: String = server.url("/incoming/batch.zip?X-Goog-Signature=abc").toString()) = SignedUpload(
        url = url,
        headers = mapOf(
            "Content-Type" to "application/zip",
            "x-goog-if-generation-match" to "0",
            "x-goog-content-length-range" to "0,8388608",
        ),
    )

    @Test
    fun `put envia zip e cabecalhos assinados sem token Firebase`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(200))
        val progress = mutableListOf<Float>()
        val bytes = "zip-ficticio".toByteArray()
        val result = uploader().put(upload(), bytes) { progress += it }
        assertEquals(SignedPutResult.Success(200), result)
        val request = server.takeRequest()
        assertEquals("PUT", request.method)
        assertEquals("/incoming/batch.zip?X-Goog-Signature=abc", request.path)
        assertEquals("application/zip", request.getHeader("Content-Type"))
        assertEquals("0", request.getHeader("x-goog-if-generation-match"))
        assertEquals("0,8388608", request.getHeader("x-goog-content-length-range"))
        assertNull("PUT não leva Authorization", request.getHeader("Authorization"))
        assertTrue(request.body.readByteArray().contentEquals(bytes))
        assertEquals(1f, progress.last(), 0f)
    }

    @Test
    fun `412 e tratado como ja enviado e demais 4xx como envio incompleto`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(412))
        assertEquals(SignedPutResult.AlreadyExists(412), uploader().put(upload(), "zip".toByteArray()))
        server.enqueue(MockResponse().setResponseCode(403))
        assertEquals(
            SignedPutResult.Failure(UploadFailureKind.UPLOAD_INCOMPLETE, 403),
            uploader().put(upload(), "zip".toByteArray()),
        )
        server.enqueue(MockResponse().setResponseCode(413))
        assertEquals(
            SignedPutResult.Failure(UploadFailureKind.TOO_LARGE, 413),
            uploader().put(upload(), "zip".toByteArray()),
        )
        server.enqueue(MockResponse().setResponseCode(503))
        assertEquals(
            SignedPutResult.Failure(UploadFailureKind.SERVER, 503),
            uploader().put(upload(), "zip".toByteArray()),
        )
    }

    @Test
    fun `cliente padrao nao faz reenvio oculto e exige https por padrao`() = runBlocking {
        assertFalse(SignedUrlOkHttpUploader.defaultHttpClient().retryOnConnectionFailure)
        val strict = SignedUrlOkHttpUploader()
        val http = upload()
        assertEquals(SignedPutResult.Failure(UploadFailureKind.PROTOCOL), strict.put(http, "zip".toByteArray()))
        assertEquals(0, server.requestCount)
    }

    @Test
    fun `timeout vira TIMEOUT sem repetir o put`() = runBlocking {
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
        val result = uploader(client).put(upload(), "zip".toByteArray())
        assertEquals(SignedPutResult.Failure(UploadFailureKind.TIMEOUT), result)
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `headers do servidor sao enviados e Authorization nunca e repassado`() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(201))
        val signed = SignedUpload(
            url = server.url("/incoming/batch.zip").toString(),
            headers = mapOf(
                "Content-Type" to "application/zip",
                "x-goog-if-generation-match" to "0",
                "Authorization" to "Bearer nao-pode-vazar",
            ),
        )
        assertEquals(SignedPutResult.Success(201), uploader().put(signed, "zip".toByteArray()))
        val request = server.takeRequest()
        assertNull(request.getHeader("Authorization"))
        assertEquals("0", request.getHeader("x-goog-if-generation-match"))
    }
}
