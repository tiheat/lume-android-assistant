package com.tiago.androidassistant.ui.preview

import com.tiago.androidassistant.audio.stt.TranscriptionConfig
import com.tiago.androidassistant.audio.tts.RemoteTtsConfig
import com.tiago.androidassistant.audio.contribution.ContributionAppInfo
import com.tiago.androidassistant.audio.contribution.ContributionBackend
import com.tiago.androidassistant.audio.contribution.ContributionBatch
import com.tiago.androidassistant.audio.contribution.ContributionDeleteResult
import com.tiago.androidassistant.audio.contribution.ContributionDeviceInfo
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionUploadResult
import com.tiago.androidassistant.data.AgentSettings
import com.tiago.androidassistant.data.AppSettings
import com.tiago.androidassistant.data.ListeningMode
import com.tiago.androidassistant.data.SttMode
import com.tiago.androidassistant.data.VoiceSettings
import com.tiago.androidassistant.llm.LlmConfig
import com.tiago.androidassistant.llm.ModelCatalogResult
import com.tiago.androidassistant.net.CleartextPolicy
import com.tiago.androidassistant.ui.settings.SettingsBackend
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flowOf

/**
 * Backend em memória das previews e prints de Configurações (dados fictícios, sem rede nem
 * DataStore): nada é gravado e as ações não fazem nada.
 */
class PreviewSettingsBackend(
    private val settings: AppSettings,
    private val mode: ListeningMode = ListeningMode.OFF,
    private val active: Boolean = false,
    private val models: ModelCatalogResult = ModelCatalogResult(emptyList(), typed = true),
) : SettingsBackend {
    override val cleartextPolicy: CleartextPolicy = CleartextPolicy.HttpsOnly
    override suspend fun read(): AppSettings = settings
    override suspend fun saveConnection(baseUrl: String, model: String, systemPrompt: String, apiKey: String?) = Unit
    override suspend fun clearApiKey() = Unit
    override suspend fun saveVoice(voice: VoiceSettings) = Unit
    override suspend fun saveTranscription(mode: SttMode, model: String) = Unit
    override suspend fun saveAgent(settings: AgentSettings, lockedApiKey: String?, unlockedApiKey: String?) = Unit
    override suspend fun clearAgentProfileKey(locked: Boolean) = Unit
    override suspend fun testChat(config: LlmConfig): String? = "ok"
    override suspend fun testTranscription(config: TranscriptionConfig) = Unit
    override suspend fun previewVoice(config: RemoteTtsConfig, text: String) = Unit
    override fun stopVoicePreview() = Unit
    override suspend fun listModels(config: LlmConfig): ModelCatalogResult = models
    override suspend fun needsLocalNetwork(baseUrl: String): Boolean = false
    override fun localNetworkGranted(): Boolean = true
    override val listeningMode: Flow<ListeningMode> = flowOf(mode)
    override val sessionActive: Flow<Boolean> = flowOf(active)
    override suspend fun setListeningMode(mode: ListeningMode) = Unit
    override fun startListening(): String? = null
    override fun stopListening() = Unit
    override fun now(): Long = 0L
}

/** Backend em memória do piloto de crowdsourcing nas previews/prints (sem áudio real, sem rede). */
class PreviewContributionBackend(
    initial: ContributionPreferencesState = ContributionPreferencesState(),
    configured: Boolean = true,
    private val wifi: Boolean = true,
    private val mic: Boolean = true,
) : ContributionBackend {
    private var state = initial
    override val configured: Boolean = configured
    override suspend fun readState(): ContributionPreferencesState = state
    override suspend fun installId(): String = state.installId.ifBlank { "00000000-0000-4000-8000-000000000001" }
    override suspend fun setOptIn(enabled: Boolean) {
        state = state.copy(optIn = enabled)
    }
    override suspend fun acceptConsent(version: String, acceptedAt: String) {
        state = state.copy(consentVersion = version, consentAcceptedAt = acceptedAt)
    }
    override suspend fun revokeConsent() {
        state = state.copy(optIn = false, consentVersion = "", consentAcceptedAt = "")
    }
    override suspend fun setWifiOnly(enabled: Boolean) {
        state = state.copy(wifiOnly = enabled)
    }
    override suspend fun addReceipt(receipt: ContributionReceipt) {
        state = state.copy(receipts = state.receipts + receipt)
    }
    override suspend fun removeReceipt(batchId: String) {
        state = state.copy(receipts = state.receipts.filterNot { it.batchId == batchId })
    }
    override fun deviceInfo(): ContributionDeviceInfo = ContributionDeviceInfo("SM-A325M", 33)
    override fun appInfo(): ContributionAppInfo = ContributionAppInfo("0.1.7", 107)
    override fun nowIso(): String = "2026-12-26T18:00:00Z"
    override fun hasMicPermission(): Boolean = mic
    override fun isOnWifi(): Boolean = wifi
    override fun startRecording(onLevel: (Float) -> Unit): Boolean = true
    override fun stopRecording(): ShortArray = ShortArray(0)
    override fun cancelRecording() = Unit
    override fun playClip(pcm: ShortArray) = Unit
    override fun stopPlayback() = Unit
    override suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult {
        onProgress(1f)
        return ContributionUploadResult.Success(batch.batchId, "preview-delete-token")
    }
    override suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult {
        state = state.copy(receipts = state.receipts.filterNot { it.batchId == receipt.batchId })
        return ContributionDeleteResult.Deleted
    }
}
