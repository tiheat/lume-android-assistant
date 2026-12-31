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
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream
import kotlin.math.PI
import kotlin.math.sin

@OptIn(ExperimentalCoroutinesApi::class)
class VoiceContributionViewModelTest {
    private val strings = SettingsStrings { id, args -> if (args.isEmpty()) "$id" else "$id|${args.joinToString(",")}" }
    private val mainDispatcher = UnconfinedTestDispatcher()

    @Before
    fun setUp() = Dispatchers.setMain(mainDispatcher)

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
        var uploadGate: CompletableDeferred<ContributionUploadResult>? = null
        var uploadStarted: CompletableDeferred<Unit>? = null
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
            uploadStarted?.complete(Unit)
            return uploadGate?.await() ?: uploadResult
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

    private fun ambientPcm(durationMs: Int = 3000): ShortArray {
        val r = java.util.Random(3)
        return ShortArray(16_000 * durationMs / 1000) { ((r.nextDouble() * 2 - 1) * 0.01 * 32767).toInt().toShort() }
    }

    private fun manifestOf(batch: ContributionBatch): JsonObject {
        ZipInputStream(ByteArrayInputStream(batch.zip)).use { zis ->
            var entry = zis.nextEntry
            while (entry != null) {
                if (entry.name == "manifest.json") {
                    return Json.parseToJsonElement(zis.readBytes().toString(Charsets.UTF_8)).jsonObject
                }
                entry = zis.nextEntry
            }
        }
        error("manifest.json ausente no ZIP")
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
    fun `sessao guiada tem 18 obrigatorios e ambiente opcional`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        assertEquals("p1_near", vm.form.contribution.currentSpec?.id)
        completeRequired(vm, fake)
        assertEquals("ambient", vm.form.contribution.currentSpec?.id)
        assertEquals(18, vm.form.contribution.recorded.size)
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
        // Recibo novo em destaque no topo; o histórico fica sem duplicar.
        assertEquals("batch-servidor", vm.form.contribution.highlightedReceiptId)
        assertEquals("batch-servidor", vm.form.contribution.highlightedReceipt?.batchId)
        assertTrue(vm.form.contribution.historyReceipts.isEmpty())
    }

    @Test
    fun `recibo novo fica destacado ate iniciar nova sessao e o historico mantem os antigos`() {
        val old = ContributionReceipt("batch-antigo", "tok-antigo", "2026-12-20T10:00:00Z")
        val fake = FakeContributionBackend(
            ContributionPreferencesState(
                optIn = true,
                consentVersion = ContributionPolicy.CONSENT_VERSION,
                consentAcceptedAt = "2026-12-26T18:00:00Z",
                installId = "install-1",
                receipts = listOf(old),
            ),
        )
        val vm = viewModel(fake)
        assertEquals(listOf(old), vm.form.contribution.historyReceipts)
        assertNull(vm.form.contribution.highlightedReceipt)
        readyToSend(vm, fake)
        vm.requestContributionSend()

        assertEquals(2, vm.form.contribution.receipts.size)
        assertEquals("batch-servidor", vm.form.contribution.highlightedReceipt?.batchId)
        assertEquals(listOf(old), vm.form.contribution.historyReceipts)

        // Nova sessão tira o destaque e o recibo novo entra no histórico (sem desaparecer).
        vm.startContributionSession()
        assertNull(vm.form.contribution.highlightedReceipt)
        assertEquals(listOf(old, vm.form.contribution.receipts.last()), vm.form.contribution.historyReceipts)

        // Recarregar/navegar: o estado local não destaca ninguém, mas todos os recibos estão no histórico.
        val reloaded = viewModel(
            FakeContributionBackend(
                ContributionPreferencesState(
                    optIn = true,
                    consentVersion = ContributionPolicy.CONSENT_VERSION,
                    consentAcceptedAt = "2026-12-26T18:00:00Z",
                    installId = "install-1",
                    receipts = listOf(old, ContributionReceipt("batch-novo", "tok-novo", "2026-12-26T18:00:00Z")),
                ),
            ),
        )
        assertNull(reloaded.form.contribution.highlightedReceipt)
        assertEquals(listOf("batch-antigo", "batch-novo"), reloaded.form.contribution.historyReceipts.map { it.batchId })
    }

    @Test
    fun `apagar o recibo destacado limpa o destaque e preserva o historico`() {
        val old = ContributionReceipt("batch-antigo", "tok-antigo", "2026-12-20T10:00:00Z")
        val fake = FakeContributionBackend(
            ContributionPreferencesState(
                optIn = true,
                consentVersion = ContributionPolicy.CONSENT_VERSION,
                consentAcceptedAt = "2026-12-26T18:00:00Z",
                installId = "install-1",
                receipts = listOf(old),
            ),
        )
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        vm.requestContributionSend()
        val newReceipt = vm.form.contribution.highlightedReceipt!!
        vm.requestDeleteContributionReceipt(newReceipt)
        vm.confirmDeleteContributionReceipt()
        assertNull(vm.form.contribution.highlightedReceipt)
        assertNull(vm.form.contribution.highlightedReceiptId)
        assertEquals(listOf(old), vm.form.contribution.receipts)
        assertEquals(listOf(old), vm.form.contribution.historyReceipts)
    }

    @Test
    fun `progresso da sessao acompanha os clipes gravados e o ambiente nao muda a contagem`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        val state = vm.form.contribution
        assertEquals(0f, state.sessionProgress, 0.0001f)
        assertEquals(0, state.sessionProgressPercent)
        acceptAndStart(vm)
        assertEquals(0, state.requiredRecordedCount)
        assertEquals(0, state.sessionProgressPercent)

        recordCurrent(vm, fake)
        assertEquals(ContributionPhase.REVIEW_CLIP, state.phase)
        // Clipe pendente conta como feito no progresso (1 de 18 = 5%), mas ainda não está em recorded.
        assertEquals(0, state.requiredRecordedCount)
        assertEquals(1f / 18f, state.sessionProgress, 0.0001f)
        assertEquals(5, state.sessionProgressPercent)
        vm.useContributionClip()
        assertEquals(1, state.requiredRecordedCount)
        assertEquals(5, state.sessionProgressPercent)

        vm.startContributionSession()
        assertEquals(0, state.sessionProgressPercent)
        completeRequired(vm, fake)
        // 18 clipes obrigatórios concluídos (100%), mesmo no passo do ambiente opcional.
        assertEquals(18, state.requiredRecordedCount)
        assertEquals(1f, state.sessionProgress, 0.0001f)
        assertEquals(100, state.sessionProgressPercent)
        recordCurrent(vm, fake, ambient = true)
        assertEquals(ContributionPhase.REVIEW_CLIP, state.phase)
        assertEquals(100, state.sessionProgressPercent)
        vm.useContributionClip()
        assertEquals(ContributionPhase.REVIEW_ALL, state.phase)
        assertEquals(100, state.sessionProgressPercent)

        // Regravar um clipe já usado reduz o progresso enquanto ele não é usado de novo.
        vm.retakeContributionClipById("p1_near")
        assertEquals(17, state.requiredRecordedCount)
        assertEquals(17f / 18f, state.sessionProgress, 0.0001f)
        assertEquals(94, state.sessionProgressPercent)
        recordCurrent(vm, fake)
        assertEquals(17, state.requiredRecordedCount)
        assertEquals(100, state.sessionProgressPercent)
        vm.useContributionClip()
        assertEquals(ContributionPhase.REVIEW_ALL, state.phase)
        assertEquals(18, state.requiredRecordedCount)
        assertEquals(100, state.sessionProgressPercent)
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
        assertTrue(vm.form.contribution.recorded.size >= 18)
        assertTrue(vm.form.contribution.receipts.isEmpty())
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_error_network}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
    }

    @Test
    fun `auto-stop para no limite e trunca o pcm para nao rejeitar TOO_LONG`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        acceptAndStart(vm)
        fake.pcm = sinePcm(durationMs = 6000)
        vm.startContributionRecording()
        assertTrue(vm.form.contribution.recording)
        mainDispatcher.scheduler.advanceTimeBy(5_000)
        mainDispatcher.scheduler.runCurrent()
        assertFalse(vm.form.contribution.recording)
        assertEquals(ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
        val clip = vm.form.contribution.pendingClip!!
        assertEquals(5_000, clip.stats.durationMs)
        assertEquals(5_000 * 16, clip.pcm.size)
        assertTrue(clip.spec.maxDurationMs == 5_000)

        // Ambiente: auto-stop em 3,5 s e truncamento em 56.000 amostras.
        vm.startContributionSession()
        vm.form.contribution.stepIndex = ContributionScript.steps.lastIndex
        vm.form.contribution.phase = ContributionPhase.CAPTURE
        fake.pcm = ambientPcm(durationMs = 4_000)
        vm.startContributionRecording()
        mainDispatcher.scheduler.advanceTimeBy(3_500)
        mainDispatcher.scheduler.runCurrent()
        assertFalse(vm.form.contribution.recording)
        assertEquals(ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
        val ambient = vm.form.contribution.pendingClip!!
        assertEquals(3_500, ambient.stats.durationMs)
        assertEquals(3_500 * 16, ambient.pcm.size)
    }

    @Test
    fun `regravar um clipe na revisao volta direto para a revisao final`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        val before = vm.form.contribution.recorded
        assertEquals(18, before.size)
        assertTrue(vm.form.contribution.ambientSkipped)

        vm.retakeContributionClipById("p1_near")
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
        assertEquals("p1_near", vm.form.contribution.currentSpec?.id)
        assertEquals(17, vm.form.contribution.recorded.size)
        assertTrue(vm.form.contribution.ambientSkipped)

        recordCurrent(vm, fake)
        assertEquals(ContributionPhase.REVIEW_CLIP, vm.form.contribution.phase)
        vm.useContributionClip()
        assertEquals("outros clipes e ambiente continuam", ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.canSend)
        assertEquals(18, vm.form.contribution.recorded.size)
        assertTrue(vm.form.contribution.ambientSkipped)
        for (id in before.keys - "p1_near") assertEquals(before[id], vm.form.contribution.recorded[id])
        assertNotNull(vm.form.contribution.recorded["p1_near"])

        // Ambiente gravado: regravar só o ambiente também volta direto a REVIEW_ALL.
        vm.startContributionSession()
        completeRequired(vm, fake)
        recordCurrent(vm, fake, ambient = true)
        vm.useContributionClip()
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.containsKey("ambient"))
        vm.retakeContributionClipById("ambient")
        assertEquals(ContributionPhase.CAPTURE, vm.form.contribution.phase)
        assertEquals("ambient", vm.form.contribution.currentSpec?.id)
        assertFalse(vm.form.contribution.ambientSkipped)
        recordCurrent(vm, fake, ambient = true)
        vm.useContributionClip()
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.canSend)
        assertTrue(vm.form.contribution.recorded.containsKey("ambient"))
    }

    @Test
    fun `revogar opt-in durante upload cancela o job e ignora callbacks tardios`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        val gate = CompletableDeferred<ContributionUploadResult>()
        val started = CompletableDeferred<Unit>()
        fake.uploadGate = gate
        fake.uploadStarted = started
        vm.requestContributionSend()
        assertTrue(started.isCompleted)
        assertEquals(1, fake.uploadCalls)
        assertEquals(ContributionPhase.UPLOADING, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.uploading)

        vm.setContributionOptIn(false)
        assertFalse(vm.form.contribution.uploading)
        assertFalse(vm.form.contribution.optIn)
        assertEquals(ContributionPhase.IDLE, vm.form.contribution.phase)
        assertTrue(vm.form.contribution.recorded.isEmpty())

        gate.complete(ContributionUploadResult.Success("batch-tarde", "token-tarde"))
        mainDispatcher.scheduler.runCurrent()
        mainDispatcher.scheduler.advanceTimeBy(1_000)
        mainDispatcher.scheduler.runCurrent()
        assertTrue("recibo tardio não pode entrar", vm.form.contribution.receipts.isEmpty())
        assertTrue(fake.state.receipts.isEmpty())
        assertEquals(ContributionPhase.IDLE, vm.form.contribution.phase)
        assertFalse(vm.feedback[SettingsPage.CONTRIBUTE]?.kind == LumeFeedbackKind.SUCCESS)
    }

    @Test
    fun `timeout e retry manual reutilizam batch id session id e delete token`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        fake.uploadResult = ContributionUploadResult.Failure(UploadFailureKind.TIMEOUT)
        vm.requestContributionSend()
        assertEquals(1, fake.uploadCalls)
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_error_timeout}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)

        val first = fake.lastBatch!!
        assertTrue(first.batchId.isNotBlank())
        assertTrue(first.deleteToken.matches(Regex("[0-9a-f]{32}")))
        val manifest1 = manifestOf(first)
        assertEquals(first.batchId, manifest1["batch_id"]!!.jsonPrimitive.content)
        val session1 = manifest1["session_id"]!!.jsonPrimitive.content
        assertTrue(session1.isNotBlank())
        val installId = manifest1["install_id"]!!.jsonPrimitive.content

        // Retry manual sem editar os clipes: mesmo ZIP/lote/token; resposta pode vir 200/sem eco.
        fake.uploadResult = ContributionUploadResult.Success("", "")
        vm.requestContributionSend()
        assertEquals(2, fake.uploadCalls)
        val second = fake.lastBatch!!
        assertEquals(first.batchId, second.batchId)
        assertEquals(first.deleteToken, second.deleteToken)
        assertTrue(first.zip.contentEquals(second.zip))
        val manifest2 = manifestOf(second)
        assertEquals(manifest1, manifest2)
        assertEquals(installId, manifest2["install_id"]!!.jsonPrimitive.content)

        assertEquals(ContributionPhase.IDLE, vm.form.contribution.phase)
        assertEquals(1, vm.form.contribution.receipts.size)
        val receipt = vm.form.contribution.receipts.first()
        assertEquals(first.batchId, receipt.batchId)
        assertEquals(first.deleteToken, receipt.deleteToken)
        assertEquals(1, fake.state.receipts.size)
    }

    @Test
    fun `upload incompleto permite reenviar o mesmo lote e novos erros tem texto proprio`() {
        val fake = FakeContributionBackend()
        val vm = viewModel(fake)
        readyToSend(vm, fake)
        fake.uploadResult = ContributionUploadResult.Failure(UploadFailureKind.UPLOAD_INCOMPLETE)
        vm.requestContributionSend()
        assertEquals(1, fake.uploadCalls)
        val first = fake.lastBatch!!
        assertTrue(first.sessionId.isNotBlank())
        assertTrue(first.installId.isNotBlank())
        assertEquals(ContributionPolicy.CONSENT_VERSION, first.consentVersion)
        assertEquals(ContributionPhase.REVIEW_ALL, vm.form.contribution.phase)
        assertEquals("${R.string.contribution_error_upload_incomplete}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)

        fake.uploadResult = ContributionUploadResult.Success(first.batchId, first.deleteToken)
        vm.requestContributionSend()
        assertEquals(2, fake.uploadCalls)
        val second = fake.lastBatch!!
        assertEquals(first.batchId, second.batchId)
        assertEquals(first.deleteToken, second.deleteToken)
        assertEquals(first.sessionId, second.sessionId)
        assertEquals(1, vm.form.contribution.receipts.size)

        val expected = mapOf(
            UploadFailureKind.APP_CHECK to R.string.contribution_error_app_check,
            UploadFailureKind.UNAUTHENTICATED to R.string.contribution_error_unauthenticated,
            UploadFailureKind.CONSENT_VERSION to R.string.contribution_error_consent_version,
            UploadFailureKind.BAD_REQUEST to R.string.contribution_error_bad_request,
            UploadFailureKind.BAD_MANIFEST to R.string.contribution_error_bad_manifest,
            UploadFailureKind.BAD_ZIP to R.string.contribution_error_bad_zip,
            UploadFailureKind.BAD_AUDIO to R.string.contribution_error_bad_audio,
            UploadFailureKind.UPLOAD_INCOMPLETE to R.string.contribution_error_upload_incomplete,
            UploadFailureKind.FORBIDDEN to R.string.contribution_error_forbidden,
            UploadFailureKind.NOT_FOUND to R.string.contribution_error_not_found,
        )
        for ((kind, stringId) in expected) {
            readyToSend(vm, fake)
            fake.uploadResult = ContributionUploadResult.Failure(kind)
            vm.requestContributionSend()
            assertEquals("erro $kind", "${stringId}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
        }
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

        // Callback do launcher do Android quando o usuário nega o pedido de RECORD_AUDIO.
        vm.dismissFeedback(SettingsPage.CONTRIBUTE)
        vm.onContributionMicPermissionResult(false)
        assertFalse(vm.form.contribution.recording)
        assertEquals(0, fake.recordingStarts)
        assertEquals(LumeFeedbackKind.ERROR, vm.feedback[SettingsPage.CONTRIBUTE]?.kind)
        assertEquals("${R.string.contribution_mic_denied}", vm.feedback[SettingsPage.CONTRIBUTE]?.summary)
        assertEquals("${R.string.settings_result_open_settings}", vm.feedback[SettingsPage.CONTRIBUTE]?.actionLabel)

        // Concedido: começa a gravar.
        fake.mic = true
        fake.pcm = sinePcm()
        vm.onContributionMicPermissionResult(true)
        assertTrue(vm.form.contribution.recording)
        assertEquals(1, fake.recordingStarts)
        vm.stopContributionRecording()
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
