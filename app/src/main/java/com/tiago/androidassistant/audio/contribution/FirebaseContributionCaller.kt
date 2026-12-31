package com.tiago.androidassistant.audio.contribution

import android.content.Context
import com.google.android.gms.tasks.Task
import com.google.firebase.FirebaseApp
import com.google.firebase.FirebaseOptions
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.auth.FirebaseAuthException
import com.google.firebase.auth.FirebaseUser
import com.google.firebase.functions.FirebaseFunctions
import com.google.firebase.functions.FirebaseFunctionsException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.suspendCancellableCoroutine
import java.io.IOException
import java.io.InterruptedIOException
import java.net.SocketTimeoutException
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Implementação Android dos callables `prepareContribution`/`completeContribution`/
 * `deleteContribution` (ADR 0035, região `southamerica-east1`). Inicializa o Firebase só quando
 * há configuração completa e só no primeiro envio/exclusão (preguiçoso; nunca no boot nem antes
 * do consentimento). Auth anônimo; App Check instalado antes de Auth/Functions.
 */
class FirebaseContributionCaller(
    context: Context,
    private val config: ContributionFirebaseConfig,
) : ContributionCaller {
    private val appContext = context.applicationContext
    private val lock = Any()

    @Volatile
    private var runtime: Runtime? = null

    private data class Runtime(
        val auth: FirebaseAuth,
        val functions: FirebaseFunctions,
    )

    override suspend fun prepare(payload: Map<String, Any?>): ContributionCallResult =
        call("prepareContribution", payload)

    override suspend fun complete(payload: Map<String, Any?>): ContributionCallResult =
        call("completeContribution", payload)

    override suspend fun delete(payload: Map<String, Any?>): ContributionCallResult =
        call("deleteContribution", payload)

    private suspend fun call(name: String, payload: Map<String, Any?>): ContributionCallResult {
        if (!config.configured) {
            return ContributionCallResult.Error(UploadFailureKind.NOT_CONFIGURED)
        }
        val rt = try {
            runtime()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            return ContributionCallResult.Error(mapException(e))
        }
        val signedIn = try {
            ensureSignedIn(rt)
            true
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            return ContributionCallResult.Error(mapException(e))
        }
        if (!signedIn) return ContributionCallResult.Error(UploadFailureKind.UNAUTHENTICATED)
        val first = invoke(rt, name, payload)
        if (shouldRetryAuth(first) && retryAuthOnce(rt)) {
            return invoke(rt, name, payload)
        }
        return first
    }

    private fun runtime(): Runtime {
        runtime?.let { return it }
        return synchronized(lock) {
            runtime?.let { return@synchronized it }
            val app = try {
                FirebaseApp.getInstance()
            } catch (_: IllegalStateException) {
                val options = FirebaseOptions.Builder()
                    .setProjectId(config.projectId)
                    .setApplicationId(config.applicationId)
                    .setApiKey(config.apiKey)
                    .setGcmSenderId(config.gcmSenderId)
                    .apply {
                        if (config.storageBucket.isNotBlank()) setStorageBucket(config.storageBucket)
                    }
                    .build()
                FirebaseApp.initializeApp(appContext, options)
            }
            ContributionAppCheck.install(app)
            Runtime(
                auth = FirebaseAuth.getInstance(app),
                functions = FirebaseFunctions.getInstance(app, config.region),
            ).also { runtime = it }
        }
    }

    private suspend fun ensureSignedIn(rt: Runtime) {
        if (rt.auth.currentUser == null) {
            rt.auth.signInAnonymously().awaitTask()
        }
    }

    private suspend fun retryAuthOnce(rt: Runtime): Boolean = try {
        val user: FirebaseUser? = rt.auth.currentUser
        if (user == null) {
            rt.auth.signInAnonymously().awaitTask()
        } else {
            user.getIdToken(true).awaitTask()
        }
        true
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        false
    }

    private suspend fun invoke(rt: Runtime, name: String, payload: Map<String, Any?>): ContributionCallResult = try {
        val result = rt.functions.getHttpsCallable(name).call(payload).awaitTask()
        val raw = result.data
        val data = when (raw) {
            is Map<*, *> -> raw.entries.associate { (k, v) -> k.toString() to v }
            null -> emptyMap()
            else -> emptyMap()
        }
        if (raw != null && raw !is Map<*, *>) {
            ContributionCallResult.Error(UploadFailureKind.PROTOCOL)
        } else {
            ContributionCallResult.Ok(data)
        }
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        fromException(e)
    }

    private fun fromException(e: Exception): ContributionCallResult {
        if (e is FirebaseFunctionsException) {
            val details = e.details
            val detailsError = (details as? Map<*, *>)?.get("error")?.toString()?.trim()?.takeIf { it.isNotEmpty() }
                ?: (details as? String)?.trim()?.takeIf { it.isNotEmpty() }
            val code = e.code.name
            val kind = ContributionFailureMapper.map(code, detailsError)
            return ContributionCallResult.Error(kind, code = code, detailsError = detailsError)
        }
        if (e is FirebaseAuthException) {
            return ContributionCallResult.Error(UploadFailureKind.UNAUTHENTICATED, code = e.errorCode)
        }
        if (e is SocketTimeoutException || e is InterruptedIOException) {
            return ContributionCallResult.Error(UploadFailureKind.TIMEOUT)
        }
        if (e is IOException) {
            return ContributionCallResult.Error(UploadFailureKind.NETWORK)
        }
        val name = e.javaClass.name
        if (name.contains("AppCheck", ignoreCase = true)) {
            return ContributionCallResult.Error(UploadFailureKind.APP_CHECK)
        }
        return ContributionCallResult.Error(UploadFailureKind.SERVER)
    }

    private fun mapException(e: Exception): UploadFailureKind = when (val result = fromException(e)) {
        is ContributionCallResult.Error -> result.kind
        else -> UploadFailureKind.PROTOCOL
    }

    private fun shouldRetryAuth(result: ContributionCallResult): Boolean =
        result is ContributionCallResult.Error && (
            result.code.equals("UNAUTHENTICATED", ignoreCase = true) ||
                result.detailsError.equals("UNAUTHENTICATED", ignoreCase = true)
            )

    private companion object {
        suspend fun <T> Task<T>.awaitTask(): T = suspendCancellableCoroutine { cont ->
            addOnCompleteListener { task ->
                if (!cont.isActive) return@addOnCompleteListener
                if (task.isCanceled) {
                    cont.resumeWithException(CancellationException("Tarefa Firebase cancelada"))
                } else {
                    val error = task.exception
                    if (error != null) cont.resumeWithException(error) else cont.resume(task.result)
                }
            }
        }
    }
}
