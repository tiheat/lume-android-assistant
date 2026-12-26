package com.tiago.androidassistant.ui.settings

import com.tiago.androidassistant.R
import com.tiago.androidassistant.audio.contribution.ClipKind
import com.tiago.androidassistant.audio.contribution.ContributionAppInfo
import com.tiago.androidassistant.audio.contribution.ContributionBackend
import com.tiago.androidassistant.audio.contribution.ContributionBatch
import com.tiago.androidassistant.audio.contribution.ContributionDeleteResult
import com.tiago.androidassistant.audio.contribution.ContributionDeviceInfo
import com.tiago.androidassistant.audio.contribution.ContributionPolicy
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionScript
import com.tiago.androidassistant.audio.contribution.ContributionUploadResult
import com.tiago.androidassistant.audio.contribution.UploadFailureKind
import com.tiago.androidassistant.audio.stt.TranscriptionConfig
import com.tiago.androidassistant.audio.tts.RemoteTtsConfig
import com.tiago.androidassistant.data.AgentSettings
import com.tiago.androidassistant.data.AppSettings
import com.tiago.androidassistant.data.ListeningMode
import com.tiago.androidassistant.data.SttMode
import com.tiago.androidassistant.data.VoiceSettings
import com.tiago.androidassistant.llm.LlmConfig
import com.tiago.androidassistant.llm.ModelCatalogResult
import com.tiago.androidassistant.net.CleartextPolicy
import com.tiago.androidassistant.ui.designsystem.LumeFeedbackKind
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceContributionViewModelTest {
    private val strings = SettingsStrings { id, args -> if (args.isEmpty()) "$id" else "$id|${args.joinToString(",")}" }

    @Before
    fun setUp() = Dispatchers.setMain(UnconfinedTestDispatcher())

    @After
    fun tearDown() = Dispatchers.resetMain()

    private class FakeSettingsBackend : SettingsBackend {
        override val cleartextPolicy = CleartextPolicy.HttpsOnly
        override suspend fun read() = AppSettings()
        override suspend fun saveConnection(baseUrl: String, model: String, systemPrompt: String, apiKey: String?) = Unit
        override suspend fun clearApiKey() = Unit
        override suspend fun saveVoice(voice: VoiceSettings) = Unit
        override suspend fun saveTranscription(mode: SttMode, model: String) = Unit
        override suspend fun saveAgent(settings: AgentSettings, lockedApiKey: String?, unlockedApiKey: String?) = Unit
        override suspend fun clearAgentProfileKey(locked: Boolean) = Unit
        override suspend fun testChat(config: LlmConfig): String? = null
        override suspend fun testTranscription(config: TranscriptionConfig) = Unit
        override suspend fun previewVoice(config: RemoteTtsConfig, text: String) = Unit
        override fun stopVoicePreview() = Unit
        override suspend fun listModels(config: LlmConfig): ModelCatalogResult = ModelCatalogResult(emptyList(), true)
        override suspend fun needsLocalNetwork(baseUrl: String) = false
        override fun localNetworkGranted() = true
        override val listeningMode: Flow<ListeningMode> = MutableStateFlow(ListeningMode.OFF)
        override val sessionActive: Flow<Boolean> = flowOf(false)
        override suspend fun setListeningMode(mode: ListeningMode) = Unit
        override fun startListening(): String? = null
        override fun stopListening() = Unit
    }

    private class FakeContributionBackend(
        initialState: ContributionPreferencesState = ContributionPreferencesState(installId = "install-123"),
    ) : ContributionBackend {
        var state = initialState
        override var configured = true
        var mic = true
        var wifi = true
        var pcm = ShortArray(0)
        var uploadResult: ContributionUploadResult = ContributionUploadResult.Success("batch-servidor", "delete-token")
        var deleteResult: ContributionDeleteResult = ContributionDeleteResult.Deleted
        var uploadCalls = 0
        var lastBatch: ContributionBatch? = null
        var deleteCalls = 0
        var recordingStarts = 0
        var cancelled = 0
        var played = 0
        var playbackStops = 0

        override suspend fun readState(): ContributionPreferencesState = state
        override suspend fun installId(): String = state.installId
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
        override fun deviceInfo() = ContributionDeviceInfo("SM-A325M", 33)
        override fun appInfo() = ContributionAppInfo("0.1.7", 107)
        override fun nowIso() = "2026-12-26T18:00:00Z"
        override fun hasMicPermission() = mic
        override fun isOnWifi() = wifi
        override fun startRecording(onLevel: (Float) -> Unit): Boolean {
            recordingStarts++
            return true
        }
        override fun stopRecording(): ShortArray = pcm
        override fun cancelRecording() {
            cancelled++
        }
        override fun playClip(pcm: ShortArray) {
            played++
        }
        override fun stopPlayback() {
            playbackStops++
        }
        override suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult {
            uploadCalls++
            lastBatch = batch
            onProgress(0.5f)
            return uploadResult
        }
        override suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult {
            deleteCalls++
            if (deleteResult == ContributionDeleteResult.Deleted) removeReceipt(receipt.batchId)
            return deleteResult
        }
    }

    private fun sinePcm(durationMs: Int = 1000, amplitude: Double = 0.25): ShortArray {
        val n = 16_000 * durationMs / 1000
        return ShortArray(n) { i -> (sin(2 * PI * 180.0 * i / 16_000) * amplitude * 32767).toInt().toShort() }
    }

    private fun ambientPcm(): ShortArray {
        val r = java.util.Random(3)
        return ShortArray(16_000 * 3) { ((r.nextDouble() * 2 - 1) * 0.01 * 32767).toInt().toShort() }
    }

    private fun viewModel(fake: FakeContributionBackend): SettingsViewModel =
        SettingsViewModel(FakeSettingsBackend(), strings, SettingsPage.CONTRIBUTE, fake)

    private fun acceptAndStart(vm: SettingsViewModel) {
        vm.setContributionOptIn(true)
        vm.acceptContributionConsent()
        vm.startContributionSession()
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
    }

    private fun recordCurrent(vm: SettingsViewModel, fake: FakeContributionBackend, ambient: Boolean = false) {
        fake.pcm = if (ambient) ambientPcm() else sinePcm()
        vm.startContributionRecording()
        if (!ambient) assertTrue(vm.form.contribution.recording)
        vm.stopContributionRecording()
    }

    private fun completeRequired(vm: SettingsViewModel, fake: FakeContributionBackend) {
        for (spec in ContributionScript.required) {
            recordCurrent(vm, fake)
            assertEquals("rejeitou ${spec.id}: ${vm.form.contribution.rejection}", ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
            vm.useContributionClip()
        }
    }

    private fun readyToSend(vm: SettingsViewModel, fake: FakeContributionBackend) {
        acceptAndStart(vm)
        completeRequired(vm, fake)
        vm.skipContributionAmbient()
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.canSend)
    }

    @Test
    fun `sem endpoint configurado oculta pagina e ignora opt-in`() {
        val fake = FakeContributionBackend().apply { configured = false }
        val vm = SettingsViewModel(FakeSettingsBackend(), strings, SettingsPage.CONTRIBUTE, fake)
        assertEquals(SettingsPage.HUB, vm.page)
        vm.open(SettingsPage.CONTRIBUTE)
        assertEquals(SettingsPage.HUB, vm.page)
        vm.setContributionOptIn(true)
        assertFalse(vm.form.contribution.optIn)
        assertFalse(fake.state.optIn)
        vm.acceptContributionConsent()
        assertFalse(vm.form.contribution.consentCurrent)
    }

    @Test
    fun `opt-in desligado por padrao e consentimento versionado`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        val state = vm.form.contribution
        assertTrue(state.loaded)
        assertFalse(state.optIn)
        assertFalse(state.consentCurrent)
        assertTrue(state.wifiOnly)

        vm.setContributionOptIn(true)
        assertTrue(state.optIn)
        assertTrue(fake.state.optIn)
        assertFalse(state.consentCurrent)

        vm.acceptContributionConsent()
        assertTrue(state.consentCurrent)
        assertEquals(ContributionPolicy.CONSENT_VERSION, fake.state.consentVersion)
        assertEquals("2026-12-26T18:00:00Z", state.consentAcceptedAt)

        vm.setContributionOptIn(false)
        assertFalse(state.optIn)
        assertFalse(state.consentCurrent)
        assertEquals("", fake.state.consentVersion)
        assertFalse(fake.state.optIn)
    }

    @Test
    fun `sessao guiada tem 10 obrigatorios e ambiente opcional`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        assertEquals("p1_near", vm.form.contribution.currentSpec?.id)
        completeRequired(vm, fake)
        assertEquals("ambient", vm.form.contribution.currentSpec?.id)
        assertEquals(10, vm.form.contribution.recorded.size)
        assertTrue(vm.form.contribution.requiredDone)
        assertFalse(vm.form.contribution.ambientResolved)
        assertFalse(vm.form.contribution.canSend)

        vm.skipContributionAmbient()
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.ambientSkipped)
        assertTrue(vm.form.contribution.ambientResolved)
        assertTrue(vm.form.contribution.canSend)
    }

    @Test
    fun `valida silencio e clipping localmente sem avancar`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        fake.pcm = ShortArray(16_000)
        vm.startContributionRecording()
        vm.stopContributionRecording()
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.rejection.contains(com.tiago.androidassistant.audio.contribution.ClipRejectReason.SILENT))
        assertEquals(0, vm.form.contribution.recorded.size)

        fake.pcm = ShortArray(16_000) { if (it % 2 == 0) Short.MAX_VALUE else Short.MIN_VALUE }
        vm.startContributionRecording()
        vm.stopContributionRecording()
        assertTrue(vm.form.contribution.rejection.contains(com.tiago.androidassistant.audio.contribution.ClipRejectReason.CLIPPED))

        recordCurrent(vm, fake)
        assertEquals(ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.rejection.isEmpty())
    }

    @Test
    fun `revisao ouve regrava e apaga o ambiente`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        recordCurrent(vm, fake)
        val pending = vm.form.contribution.pendingClip!!
        vm.playContributionClip(pending.spec.id)
        assertEquals(pending.spec.id, vm.form.contribution.playingId)
        assertEquals(1, fake.played)
        vm.playContributionClip(pending.spec.id)
        assertEquals(null, vm.form.contribution.playingId)

        vm.retakeContributionClip()
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
        assertEquals(0, vm.form.contribution.recorded.size)

        recordCurrent(vm, fake)
        vm.useContributionClip()
        assertEquals("p2_near", vm.form.contribution.currentSpec?.id)
        vm.retakeContributionClipById("p1_near")
        assertEquals("p1_near", vm.form.contribution.currentSpec?.id)
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
        assertFalse(vm.form.contribution.recorded.containsKey("p1_near"))

        completeRequired(vm, fake)
        recordCurrent(vm, fake, ambient = true)
        assertEquals(ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.pendingClip!!.spec.optional)
        vm.useContributionClip()
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.containsKey("ambient"))

        vm.skipContributionAmbient()
        assertFalse(vm.form.contribution.recorded.containsKey("ambient"))
        assertTrue(vm.form.contribution.ambientSkipped)
        vm.retakeContributionClipById("ambient")
        assertFalse(vm.form.contribution.ambientSkipped)
        assertEquals("ambient", vm.form.contribution.currentSpec?.id)
    }

    @Test
    fun `envio exige wifi-only ou confirmacao de dados moveis e envia zip com recibo`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        fake.wifi = false

        vm.requestContributionSend()
        assertEquals(0, fake.uploadCalls)
        assertEquals("${R.string.contribution_wifi_required}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)

        vm.setContributionWifiOnly(false)
        assertFalse(vm.form.contribution.wifiOnly)
        vm.requestContributionSend()
        assertTrue(vm.form.contribution.confirmMobileUpload)
        assertEquals(0, fake.uploadCalls)

        vm.confirmContributionMobileUpload()
        assertFalse(vm.form.contribution.confirmMobileUpload)
        assertEquals(1, fake.uploadCalls)
        assertNotNull(fake.lastBatch)
        assertTrue(fake.lastBatch!!.zip.isNotEmpty())
        assertEquals(ContributionPhase.IDLE, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.isEmpty())
        assertEquals(1, vm.form.contribution.receipts.size)
        assertEquals("batch-servidor", vm.form.contribution.receipts.first().batchId)
        assertEquals("delete-token", vm.form.contribution.receipts.first().deleteToken)
        assertEquals(1, fake.state.receipts.size)
        assertEquals(LumeFeedbackKind.SUCCESS, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_sent_ok}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
    }

    @Test
    fun `falha de envio preserva o rascunho e mostra mensagem`() {
        val fake = FakeContributionBackend()
        fake.uploadResult = ContributionUploadResult.Failure(UploadFailureKind.NETWORK)
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        vm.requestContributionSend()
        assertEquals(1, fake.uploadCalls)
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.size >= 10)
        assertTrue(vm.form.contribution.receipts.isEmpty())
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_error_network}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
    }

    @Test
    fun `sem permissao de microfone nao grava e avisa`() {
        val fake = FakeContributionBackend()
        fake.mic = false
        val vm = viewModel(fake)
        acceptAndStart(vm)
        vm.startContributionRecording()
        assertFalse(vm.form.contribution.recording)
        assertEquals(0, fake.recordingStarts)
        assertEquals("${R.string.contribution_mic_denied}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
        assertEquals("${R.string.settings_result_open_settings}", vm.feedback[SettingsPage.CONTRIBUTE]?.actionLabel)
    }

    @Test
    fun `apagar contribuicao remove lote e trata snapshot`() {
        val receipt = ContributionReceipt("batch-1", "tok-1", "2026-12-26T18:00:00Z")
        val fake = FakeContributionBackend(
            ContributionPreferencesState(
                optIn = true,
                consentVersion = ContributionPolicy.CONSENT_VERSION,
                consentAcceptedAt = "2026-12-26T18:00:00Z",
                installId = "install-1",
                receipts = listOf(receipt),
            ),
        )
        val vm = viewModel(fake)
        assertEquals(1, vm.form.contribution.receipts.size)
        vm.requestDeleteContributionReceipt(receipt)
        assertEquals(receipt, vm.form.contribution.confirmDeleteReceipt)
        vm.confirmDeleteContributionReceipt()
        assertEquals(1, fake.deleteCalls)
        assertTrue(vm.form.contribution.receipts.isEmpty())
        assertTrue(fake.state.receipts.isEmpty())
        assertEquals(LumeFeedbackKind.SUCCESS, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)

        fake.state = fake.state.copy(receipts = listOf(receipt))
        fake.deleteResult = ContributionDeleteResult.Snapshotted
        vm.requestDeleteContributionReceipt(receipt)
        vm.confirmDeleteContributionReceipt()
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_delete_snapshot}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
        assertEquals(1, fake.state.receipts.size)
    }

    @Test
    fun `cancelar sessao descarta clipes e confirmacao protege`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        recordCurrent(vm, fake)
        vm.useContributionClip()
        vm.requestContributionCancel()
        assertTrue(vm.form.contribution.confirmCancelSession)
        vm.dismissContributionCancel()
        assertFalse(vm.form.contribution.confirmCancelSession)
        assertEquals(1, vm.form.contribution.recorded.size)
        vm.requestContributionCancel()
        vm.confirmContributionCancel()
        assertEquals(ContributionPhase.IDLE, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.isEmpty())
    }
}
