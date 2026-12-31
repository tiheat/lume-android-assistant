package com.tiago.androidassistant.ui.settings

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import com.tiago.androidassistant.BuildConfig
import com.tiago.androidassistant.audio.AudioCapture
import com.tiago.androidassistant.audio.contribution.AndroidClipPlayer
import com.tiago.androidassistant.audio.contribution.ContributionAppInfo
import com.tiago.androidassistant.audio.contribution.ContributionBackend
import com.tiago.androidassistant.audio.contribution.ContributionBatch
import com.tiago.androidassistant.audio.contribution.ContributionDeleteResult
import com.tiago.androidassistant.audio.contribution.ContributionDeviceInfo
import com.tiago.androidassistant.audio.contribution.ContributionFirebaseConfig
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionRecorder
import com.tiago.androidassistant.audio.contribution.ContributionUploadResult
import com.tiago.androidassistant.audio.contribution.FirebaseContributionCaller
import com.tiago.androidassistant.audio.contribution.FirebaseContributionGateway
import com.tiago.androidassistant.audio.contribution.SignedUrlOkHttpUploader
import com.tiago.androidassistant.data.ContributionPreferencesRepository
import com.tiago.androidassistant.data.settingsDataStore
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Implementação Android do piloto (ADR 0035): DataStore próprio no mesmo arquivo de Configurações,
 * captura pelo AudioCapture (mesmo caminho do KWS), reprodução local do clipe e envio Firebase
 * (Auth anônimo + App Check + Functions callables em `southamerica-east1` + PUT OkHttp na URL V4
 * assinada). Firebase só inicializa no primeiro envio/exclusão e só com configuração completa.
 */
internal class AndroidContributionBackend(context: Context) : ContributionBackend {
    private val app = context.applicationContext
    private val prefs = ContributionPreferencesRepository(app.settingsDataStore)
    private val recorderLazy = lazy { ContributionRecorder(app) }
    private val playerLazy = lazy { AndroidClipPlayer() }
    private val firebaseConfig = ContributionFirebaseConfig(
        projectId = BuildConfig.VOICE_FIREBASE_PROJECT_ID,
        applicationId = BuildConfig.VOICE_FIREBASE_APPLICATION_ID,
        apiKey = BuildConfig.VOICE_FIREBASE_API_KEY,
        gcmSenderId = BuildConfig.VOICE_FIREBASE_GCM_SENDER_ID,
        storageBucket = BuildConfig.VOICE_FIREBASE_STORAGE_BUCKET,
        region = BuildConfig.VOICE_FIREBASE_REGION,
        inviteCode = BuildConfig.VOICE_CONTRIBUTION_INVITE,
    )
    private val gatewayLazy = lazy {
        FirebaseContributionGateway(
            config = firebaseConfig,
            caller = FirebaseContributionCaller(app, firebaseConfig),
            uploader = SignedUrlOkHttpUploader(),
        )
    }

    override val configured: Boolean get() = firebaseConfig.configured

    override suspend fun readState(): ContributionPreferencesState {
        val state = prefs.read()
        if (state.installId.isBlank()) {
            prefs.ensureInstallId()
            return prefs.read()
        }
        return state
    }

    override suspend fun installId(): String = prefs.ensureInstallId()
    override suspend fun setOptIn(enabled: Boolean) = prefs.setOptIn(enabled)
    override suspend fun acceptConsent(version: String, acceptedAt: String) = prefs.acceptConsent(version, acceptedAt)
    override suspend fun revokeConsent() = prefs.revokeConsent()
    override suspend fun setWifiOnly(enabled: Boolean) = prefs.setWifiOnly(enabled)
    override suspend fun addReceipt(receipt: ContributionReceipt) = prefs.addReceipt(receipt)
    override suspend fun removeReceipt(batchId: String) = prefs.removeReceipt(batchId)

    override fun deviceInfo(): ContributionDeviceInfo = ContributionDeviceInfo(
        model = ContributionDeviceInfo.sanitizeModel(Build.MODEL),
        androidApi = Build.VERSION.SDK_INT,
    )

    override fun appInfo(): ContributionAppInfo = ContributionAppInfo(BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE)

    override fun nowIso(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
        .apply { timeZone = TimeZone.getTimeZone("UTC") }
        .format(Date())

    override fun hasMicPermission(): Boolean = AudioCapture.hasRecordPermission(app)

    override fun isOnWifi(): Boolean = runCatching {
        val cm = app.getSystemService(ConnectivityManager::class.java) ?: return false
        val network = cm.activeNetwork ?: return false
        cm.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
    }.getOrDefault(false)

    override fun startRecording(onLevel: (Float) -> Unit): Boolean {
        if (playerLazy.isInitialized()) playerLazy.value.stop()
        return recorderLazy.value.start(onLevel)
    }

    override fun stopRecording(): ShortArray = recorderLazy.value.stop()
    override fun cancelRecording() {
        if (recorderLazy.isInitialized()) recorderLazy.value.cancel()
    }

    override fun playClip(pcm: ShortArray) = playerLazy.value.play(pcm)
    override fun stopPlayback() {
        if (playerLazy.isInitialized()) playerLazy.value.stop()
    }

    override suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult =
        gatewayLazy.value.upload(batch, onProgress)

    override suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult =
        gatewayLazy.value.delete(receipt.batchId, receipt.deleteToken)

    override fun release() {
        if (recorderLazy.isInitialized()) runCatching { recorderLazy.value.release() }
        if (playerLazy.isInitialized()) runCatching { playerLazy.value.close() }
    }
}
