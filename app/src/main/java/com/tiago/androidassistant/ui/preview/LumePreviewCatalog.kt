package com.tiago.androidassistant.ui.preview

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.tooling.preview.Preview
import com.tiago.androidassistant.core.AssistantState
import com.tiago.androidassistant.core.ConversationMessage
import com.tiago.androidassistant.core.MessageKind
import com.tiago.androidassistant.core.MessageRole
import com.tiago.androidassistant.core.MessageStatus
import com.tiago.androidassistant.core.ToolActivity
import com.tiago.androidassistant.core.ToolActivityState
import com.tiago.androidassistant.ui.assistant.AssistantActions
import com.tiago.androidassistant.ui.assistant.AssistantContent
import com.tiago.androidassistant.ui.assistant.AssistantUiState
import com.tiago.androidassistant.ui.assistant.ConversationItem
import com.tiago.androidassistant.ui.designsystem.AppTheme
import com.tiago.androidassistant.ui.designsystem.AppearanceMode
import com.tiago.androidassistant.ui.designsystem.AppearanceSettings
import com.tiago.androidassistant.ui.designsystem.LumeBackground
import com.tiago.androidassistant.ui.designsystem.LumeButton
import com.tiago.androidassistant.ui.designsystem.LumeButtonVariant
import com.tiago.androidassistant.ui.designsystem.LumeComposer
import com.tiago.androidassistant.ui.designsystem.LumeComposerButton
import com.tiago.androidassistant.ui.designsystem.LumeIcons
import com.tiago.androidassistant.ui.designsystem.LumeOrb
import com.tiago.androidassistant.ui.designsystem.LumeOrbPhase
import com.tiago.androidassistant.ui.designsystem.LumeSectionLabel
import com.tiago.androidassistant.ui.designsystem.LumeSettingsScaffold
import com.tiago.androidassistant.ui.designsystem.LumeSettingsSection
import com.tiago.androidassistant.ui.designsystem.LumeStatusChip
import com.tiago.androidassistant.ui.designsystem.LumeSystemBars
import com.tiago.androidassistant.ui.designsystem.LumeTheme
import com.tiago.androidassistant.ui.designsystem.LumeThemeId
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.tiago.androidassistant.audio.contribution.ClipKind
import com.tiago.androidassistant.audio.contribution.ClipRejectReason
import com.tiago.androidassistant.audio.contribution.ContributionAnalyzer
import com.tiago.androidassistant.audio.contribution.ContributionPolicy
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionScript
import com.tiago.androidassistant.audio.contribution.RecordedClip
import com.tiago.androidassistant.data.AgentProfileSettings
import com.tiago.androidassistant.data.AgentSettings
import com.tiago.androidassistant.data.AppSettings
import com.tiago.androidassistant.data.ListeningMode
import com.tiago.androidassistant.data.SettingsFieldError
import com.tiago.androidassistant.data.SttMode
import com.tiago.androidassistant.data.TtsEngine
import com.tiago.androidassistant.data.VoiceSettings
import com.tiago.androidassistant.llm.ModelCatalogResult
import com.tiago.androidassistant.llm.ModelCategory
import com.tiago.androidassistant.llm.ServerModel
import com.tiago.androidassistant.ui.designsystem.LumeFeedback
import com.tiago.androidassistant.ui.designsystem.LumeFeedbackKind
import com.tiago.androidassistant.ui.settings.ContributionFormState
import com.tiago.androidassistant.ui.settings.ContributionPhase
import com.tiago.androidassistant.ui.settings.ModelField
import com.tiago.androidassistant.ui.settings.ModelPickerState
import com.tiago.androidassistant.ui.settings.SettingsCallbacks
import com.tiago.androidassistant.ui.settings.SettingsContent
import com.tiago.androidassistant.ui.settings.SettingsFormState
import com.tiago.androidassistant.ui.settings.SettingsPage
import com.tiago.androidassistant.ui.settings.SettingsStrings
import com.tiago.androidassistant.ui.settings.SettingsSystemState
import com.tiago.androidassistant.ui.settings.SettingsViewModel
import com.tiago.androidassistant.voice.AssistPanel

/**
 * Catálogo das telas/estados do Lume v2 com dados de exemplo. Alimenta as `@Preview` do Android
 * Studio e a `DesignPreviewActivity` (só no debug), usada para gerar os prints dos PRs.
 * Animações ficam no fallback estático para a captura ser determinística.
 */
object LumePreviewCatalog {
    private val question = ConversationMessage(1, MessageRole.USER, "Que horas são em Tóquio?")
    private val streaming = ConversationMessage(2, MessageRole.ASSISTANT, "Agora em Tóquio são 21h", MessageStatus.STREAMING)
    private val answered = ConversationMessage(2, MessageRole.ASSISTANT, "Agora em Tóquio são 21h42.")

    // Fases 3/4 (ADR 0026): ação sensível e pedido que espera o desbloqueio (dados fictícios).
    // Itens separados do modo agêntico (issue #80, ADR 0030): fala intermediária, cartão e resposta.
    private val garage = ConversationMessage(1, MessageRole.USER, "Abre a garagem")
    private val garageCard = actions(2, "Executar o comando abrir garagem" to ToolActivityState.AWAITING_CONFIRMATION)
    private val confirmQuestion = interim(3, "Posso executar o comando abrir garagem? Diga sim ou não.")
    private val lightRequest = ConversationMessage(1, MessageRole.USER, "Acende a luz da cozinha")
    private val unlockCard = actions(2, "Ligar luz em cozinha" to ToolActivityState.AWAITING_UNLOCK)
    private val unlockAsk = ConversationMessage(3, MessageRole.ASSISTANT, "Preciso que você desbloqueie o celular para ligar luz em cozinha.")

    private val homeRequest = ConversationMessage(1, MessageRole.USER, "Acende a luz da sala e vê se vai chover amanhã")
    private val waitPhrase = interim(2, "Um momento, vou verificar.")
    private val homeCard = actions(3, "Ligar luz em sala" to ToolActivityState.DONE, "Consultar a previsão do tempo" to ToolActivityState.DONE)
    private val homeRunning = actions(3, "Ligar luz em sala" to ToolActivityState.DONE, "Consultar a previsão do tempo" to ToolActivityState.RUNNING)
    private val homeReply = ConversationMessage(4, MessageRole.ASSISTANT, "Pronto, a luz da sala está acesa. Amanhã não deve chover.")
    private val searchRequest = ConversationMessage(1, MessageRole.USER, "Quem ganhou o jogo de ontem?")
    private val searchPreamble = interim(2, "Vou pesquisar.")
    private val searchCard = actions(3, "Pesquisar na web" to ToolActivityState.DONE)
    private val searchStreaming = ConversationMessage(4, MessageRole.ASSISTANT, "O time da casa venceu por 2 a 1", MessageStatus.STREAMING)
    private val outcomesCard = actions(
        2,
        "Ligar luz em varanda" to ToolActivityState.FAILED,
        "Consultar a casa" to ToolActivityState.TIMED_OUT,
        "Executar o comando abrir portão" to ToolActivityState.DECLINED,
        "Usar uma ferramenta não oferecida" to ToolActivityState.DENIED,
        "Pesquisar na web" to ToolActivityState.INTERRUPTED,
    )

    private fun interim(id: Long, text: String) = ConversationMessage(id, MessageRole.ASSISTANT, text, kind = MessageKind.INTERIM)

    private fun actions(id: Long, vararg items: Pair<String, ToolActivityState>) = ConversationMessage(
        id,
        MessageRole.ASSISTANT,
        "",
        kind = MessageKind.ACTIONS,
        actions = items.map { (label, state) -> ToolActivity(label, state) },
    )

    /** Estados da tela principal (nome → estado). */
    val mainStates: Map<String, AssistantUiState> = linkedMapOf(
        "idle" to AssistantUiState(configured = true),
        "download" to AssistantUiState(status = AssistantState.Preparing(0.42f), configured = true, alwaysListening = true),
        "listen" to AssistantUiState(status = AssistantState.Listening, configured = true, alwaysListening = true),
        // Conversa iniciada e de volta à espera: sem o selo "Ouvindo 'oi, Lume'" (issue #83).
        "listen-chat" to AssistantUiState(status = AssistantState.Listening, configured = true, alwaysListening = true, messages = listOf(question, answered)),
        "capture" to AssistantUiState(status = AssistantState.Capturing(), configured = true),
        "transcribe" to AssistantUiState(status = AssistantState.Transcribing, configured = true),
        // Issue #98: fala já transcrita (wake word ou microfone, a mesma apresentação) no campo do composer.
        "transcribe-text" to AssistantUiState(status = AssistantState.Transcribing, configured = true, voiceDraft = "Acende a luz da sala"),
        "transcribe-chat" to AssistantUiState(status = AssistantState.Transcribing, configured = true, messages = listOf(question, answered)),
        "think" to AssistantUiState(status = AssistantState.Thinking, configured = true, messages = listOf(question, streaming)),
        "speak" to AssistantUiState(status = AssistantState.Speaking, configured = true, messages = listOf(question, streaming)),
        // ADR 0031: texto completo, TTS terminando, wake word e envio já liberados (orelhas; Parar no composer).
        "speak-listening" to AssistantUiState(status = AssistantState.SpeakingListening, configured = true, alwaysListening = true, messages = listOf(question, answered)),
        // Issue #94: microfone do composer ouvindo um comando, já com conversa.
        "capture-chat" to AssistantUiState(status = AssistantState.Capturing(speechDetected = true), configured = true, messages = listOf(question, answered)),
        "confirm" to AssistantUiState(status = AssistantState.Confirming(), configured = true, messages = listOf(garage, garageCard, confirmQuestion)),
        "agent-done" to AssistantUiState(status = AssistantState.Speaking, configured = true, messages = listOf(homeRequest, waitPhrase, homeCard, homeReply)),
        "agent-running" to AssistantUiState(status = AssistantState.Thinking, configured = true, messages = listOf(homeRequest, waitPhrase, homeRunning)),
        "agent-search" to AssistantUiState(status = AssistantState.Speaking, configured = true, messages = listOf(searchRequest, searchPreamble, searchCard, searchStreaming)),
        "error" to AssistantUiState(status = AssistantState.Error("Falha ao baixar modelo: timeout"), configured = true),
        "denied" to AssistantUiState(configured = true, micPermissionDenied = true, notice = "Permissão de microfone negada."),
    )

    /** Estados do painel (nome → estado). */
    val panelStates: Map<String, AssistantUiState> = linkedMapOf(
        "panel-listening" to AssistantUiState(status = AssistantState.Capturing()),
        "panel-transcribing" to AssistantUiState(status = AssistantState.Transcribing),
        "panel-thinking" to AssistantUiState(status = AssistantState.Thinking, messages = listOf(question, streaming)),
        "panel-speaking" to AssistantUiState(status = AssistantState.Speaking, messages = listOf(question, streaming)),
        "panel-speaking-listening" to AssistantUiState(status = AssistantState.SpeakingListening, messages = listOf(question, answered)),
        "panel-error" to AssistantUiState(status = AssistantState.Listening, messages = listOf(question), notice = "Erro do LLM: HTTP 502"),
        "panel-confirming" to AssistantUiState(status = AssistantState.Confirming(), messages = listOf(garage, garageCard, confirmQuestion)),
        "panel-awaiting-unlock" to AssistantUiState(messages = listOf(lightRequest, unlockCard, unlockAsk), awaitingUnlock = true),
        "panel-agent-done" to AssistantUiState(status = AssistantState.Speaking, messages = listOf(homeRequest, waitPhrase, homeCard, homeReply)),
        "panel-unlock-expired" to AssistantUiState(
            messages = listOf(lightRequest, unlockCard.copy(actions = unlockCard.actions.map { it.copy(state = ToolActivityState.TIMED_OUT) }), unlockAsk),
            notice = com.tiago.androidassistant.core.AssistantController.NOTICE_UNLOCK_EXPIRED,
        ),
    )

    /** Configurações (hub + páginas, ADR 0034): dados fictícios, sem rede nem DataStore. */
    private class SettingsShot(
        val page: SettingsPage,
        val settings: AppSettings = sampleSettings,
        val mode: ListeningMode = ListeningMode.ALWAYS,
        val listening: Boolean = true,
        val system: SettingsSystemState = SettingsSystemState(ignoringBattery = false),
        val feedback: LumeFeedback? = null,
        val picker: ModelPickerState? = null,
        val notFound: Map<ModelField, List<String>> = emptyMap(),
        val edit: (SettingsFormState) -> Unit = {},
        val contribution: ContributionPreferencesState? = null,
        val editContribution: (ContributionFormState) -> Unit = {},
    )

    private val sampleSettings = AppSettings(
        baseUrl = "https://litellm.casa.lan",
        model = "medio",
        apiKey = "chave-ficticia",
        voice = VoiceSettings(engine = TtsEngine.LITELLM),
        sttMode = SttMode.ON_DEVICE,
        agent = AgentSettings(lockedModel = "leve"),
    )

    private val sampleModels = ModelCatalogResult(
        listOf(
            ServerModel("medio", ModelCategory.CHAT),
            ServerModel("leve", ModelCategory.CHAT),
            ServerModel("pesado", ModelCategory.CHAT),
            ServerModel("openai/gpt-4o-mini-tts", ModelCategory.TTS),
            ServerModel("openai/tts-1-hd", ModelCategory.TTS),
            ServerModel("openai/gpt-transcribe", ModelCategory.STT),
            ServerModel("whisper-1", ModelCategory.STT),
            ServerModel("text-embedding-3-small", ModelCategory.OTHER),
        ),
        typed = true,
    )

    private val untypedModels = ModelCatalogResult(
        listOf(
            ServerModel("medio", null),
            ServerModel("leve", null),
            ServerModel("openai/gpt-4o-mini-tts", ModelCategory.TTS, categoryGuessed = true),
            ServerModel("openai/gpt-transcribe", ModelCategory.STT, categoryGuessed = true),
        ),
        typed = false,
    )

    private fun fb(kind: LumeFeedbackKind, summary: String, details: String? = null, action: String? = null, expanded: Boolean = false) =
        LumeFeedback(kind, summary, details, action, id = 1, expanded = expanded)

    private val testOkDetails = "Ação: Testar conexão\nEndereço: litellm.casa.lan/v1/chat/completions\nModelo: medio\nChave: a do rascunho (não exibida)\nTempo: 842 ms\nHorário: 14:32:10"
    private val testErrorDetails = "Ação: Testar conexão\nTipo do erro: LlmException.Http\nStatus HTTP: 401\nEndereço: litellm.casa.lan/v1/chat/completions\nModelo: medio\nChave: a do rascunho (não exibida)\nTempo: 311 ms\nHorário: 14:33:02"
    private val sttErrorDetails = "Ação: Testar transcrição\nTipo do erro: LlmException.Http\nStatus HTTP: 404\nEndereço: litellm.casa.lan/v1/audio/transcriptions\nModelo: openai/whisper-x\nTempo: 205 ms\nHorário: 14:35:40"
    private val listErrorDetails = "Ação: Listar modelos\nTipo do erro: LlmException.Timeout\nEndereço: litellm.casa.lan/v1/models\nChave: a do rascunho (não exibida)\nTempo: 10002 ms\nHorário: 14:36:12"

    private val contributedReceipt = ContributionReceipt(
        batchId = "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b",
        deleteToken = "token-ficticio",
        submittedAt = "2026-12-26T18:00:00Z",
    )

    private val oldContributedReceipt = ContributionReceipt(
        batchId = "0a4d9e51-7c3b-4a2e-8f6d-1c2b3a4d5e6f",
        deleteToken = "token-ficticio-antigo",
        submittedAt = "2026-12-23T14:30:00Z",
    )

    private fun previewPcm(durationMs: Int, amplitude: Float, seed: Int): ShortArray {
        val r = java.util.Random(seed.toLong())
        val samples = ContributionPolicy.SAMPLE_RATE_HZ * durationMs / 1000
        return ShortArray(samples) { i ->
            val t = i.toFloat() / ContributionPolicy.SAMPLE_RATE_HZ
            val wave = kotlin.math.sin((2.0 * Math.PI * 180.0 * t).toFloat()) * amplitude
            val noise = (r.nextFloat() - 0.5f) * amplitude * 0.25f
            ((wave + noise) * 32767f).toInt().coerceIn(-32768, 32767).toShort()
        }
    }

    private fun previewRecorded(id: String): RecordedClip? {
        val spec = ContributionScript.byId(id) ?: return null
        val pcm = if (spec.kind == ClipKind.AMBIENT) previewPcm(3000, 0.03f, 11) else previewPcm(1100, 0.25f, id.hashCode())
        return RecordedClip(spec, pcm, ContributionAnalyzer.stats(pcm))
    }

    private fun contributionShot(
        state: ContributionPreferencesState = ContributionPreferencesState(
            optIn = true,
            consentVersion = ContributionPolicy.CONSENT_VERSION,
            consentAcceptedAt = "2026-12-26T18:00:00Z",
            wifiOnly = true,
            installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
        ),
        edit: (ContributionFormState) -> Unit = {},
        feedback: LumeFeedback? = null,
    ): SettingsShot = SettingsShot(
        page = SettingsPage.CONTRIBUTE,
        contribution = state,
        editContribution = edit,
        feedback = feedback,
    )

    private val contributed = ContributionPreferencesState(
        optIn = true,
        consentVersion = ContributionPolicy.CONSENT_VERSION,
        consentAcceptedAt = "2026-12-26T18:00:00Z",
        wifiOnly = true,
        installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
        receipts = listOf(contributedReceipt),
    )

    private val contributedReady = contributed.copy(receipts = emptyList())

    private val contributedSent = contributed.copy(receipts = listOf(oldContributedReceipt, contributedReceipt))

    private val contributedPending = ContributionPreferencesState(
        optIn = true,
        wifiOnly = true,
        installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
    )

    private fun recordedAll() = ContributionScript.steps
        .mapNotNull { spec -> previewRecorded(spec.id)?.let { spec.id to it } }
        .toMap()

    private fun stepIndexOf(id: String) = ContributionScript.steps.indexOfFirst { it.id == id }

    private fun captureShot(id: String, edit: (ContributionFormState) -> Unit = {}) = contributionShot(
        edit = {
            it.startSession()
            val index = stepIndexOf(id)
            it.stepIndex = index
            // Clipes anteriores já gravados: a barra de progresso da sessão mostra o passo atual.
            it.recorded = ContributionScript.required.take(index)
                .mapNotNull { spec -> previewRecorded(spec.id)?.let { clip -> spec.id to clip } }
                .toMap()
            edit(it)
        },
    )

    private fun reviewClipShot(id: String) = captureShot(id) {
        it.pendingClip = previewRecorded(id)
        it.phase = ContributionPhase.REVIEW_CLIP
    }

    private fun fillReview(form: ContributionFormState) {
        form.phase = ContributionPhase.REVIEW_ALL
        form.stepIndex = ContributionScript.steps.lastIndex
        form.recorded = recordedAll()
    }

    private val settingsShots: Map<String, SettingsShot> = linkedMapOf(
        "settings-hub-contribute-off" to SettingsShot(SettingsPage.HUB, contribution = ContributionPreferencesState()),
        "settings-hub-contribute-pending" to SettingsShot(SettingsPage.HUB, contribution = contributedPending),
        "settings-hub-contribute-ready" to SettingsShot(SettingsPage.HUB, contribution = contributedReady),
        "settings-hub-contribute-uploading" to SettingsShot(
            SettingsPage.HUB,
            contribution = contributedReady,
            editContribution = { it.phase = ContributionPhase.UPLOADING; it.uploadProgress = 0.55f },
        ),
        "settings-hub-contribute-sent" to SettingsShot(SettingsPage.HUB, contribution = contributed),
        "settings-contribute-off" to SettingsShot(
            page = SettingsPage.CONTRIBUTE,
            contribution = ContributionPreferencesState(),
        ),
        "settings-contribute-consent" to SettingsShot(
            page = SettingsPage.CONTRIBUTE,
            contribution = ContributionPreferencesState(optIn = true, wifiOnly = true, installId = "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d"),
        ),
        // Jornada da sessão, em ordem (docs/design/crowdsourcing.md).
        "settings-contribute-intro" to contributionShot(),
        "settings-contribute-capture" to captureShot("p3_near"),
        "settings-contribute-capture-meter" to captureShot("p4_meter"),
        "settings-contribute-capture-recording" to captureShot("p4_meter") {
            it.recording = true
            it.recordingLevel = 0.72f
            it.recordingElapsedMs = 900
        },
        "settings-contribute-capture-negative" to captureShot("n12_ilumina"),
        "settings-contribute-capture-ambient" to captureShot("ambient"),
        "settings-contribute-rejected" to captureShot("p1_near") {
            it.rejection = listOf(ClipRejectReason.TOO_QUIET, ClipRejectReason.NO_SPEECH)
        },
        "settings-contribute-cancel-session" to captureShot("p3_near") { it.confirmCancelSession = true },
        "settings-contribute-review-clip" to reviewClipShot("p1_near"),
        "settings-contribute-review-clip-ambient" to reviewClipShot("ambient"),
        "settings-contribute-review" to contributionShot(edit = ::fillReview),
        "settings-contribute-uploading" to contributionShot(
            edit = {
                fillReview(it)
                it.phase = ContributionPhase.UPLOADING
                it.uploadProgress = 0.62f
            },
        ),
        "settings-contribute-error" to contributionShot(
            edit = ::fillReview,
            feedback = fb(LumeFeedbackKind.ERROR, "Sem conexão com o serviço de contribuição."),
        ),
        "settings-contribute-sent" to contributionShot(
            state = contributedSent,
            edit = { it.highlightedReceiptId = contributedReceipt.batchId },
        ),
        "settings-contribute-sent-history" to contributionShot(state = contributedSent),
        "settings-contribute-delete-confirm" to contributionShot(
            state = contributedSent,
            edit = {
                it.highlightedReceiptId = contributedReceipt.batchId
                it.confirmDeleteReceipt = contributedReceipt
            },
        ),
        "settings-hub" to SettingsShot(SettingsPage.HUB),
        "settings-hub-first" to SettingsShot(
            SettingsPage.HUB,
            settings = AppSettings(),
            mode = ListeningMode.OFF,
            listening = false,
            system = SettingsSystemState(ignoringBattery = true, isDefaultAssistant = false, fullScreenBlocked = true),
        ),
        "settings-hub-dirty" to SettingsShot(SettingsPage.HUB, edit = { it.voice = it.voice.copy(voice = "cedar") }),
        "settings-hub-ok" to SettingsShot(SettingsPage.HUB, mode = ListeningMode.APP_OPEN, system = SettingsSystemState()),
        "settings-connection" to SettingsShot(SettingsPage.CONNECTION, feedback = fb(LumeFeedbackKind.SUCCESS, "Conexão testada com sucesso.", testOkDetails)),
        "settings-connection-details" to SettingsShot(
            SettingsPage.CONNECTION,
            feedback = fb(LumeFeedbackKind.SUCCESS, "Conexão testada com sucesso.", testOkDetails, expanded = true),
        ),
        "settings-connection-error" to SettingsShot(SettingsPage.CONNECTION, feedback = fb(LumeFeedbackKind.ERROR, "Chave recusada pelo servidor.", testErrorDetails)),
        "settings-connection-error-details" to SettingsShot(
            SettingsPage.CONNECTION,
            feedback = fb(LumeFeedbackKind.ERROR, "Chave recusada pelo servidor.", testErrorDetails, expanded = true),
        ),
        "settings-connection-validation" to SettingsShot(
            SettingsPage.CONNECTION,
            feedback = fb(LumeFeedbackKind.ERROR, "Corrija a URL base: use https://."),
            edit = {
                it.baseUrl = "http://192.168.0.10:4000"
                it.baseUrlError = SettingsFieldError.CLEARTEXT_NOT_ALLOWED
            },
        ),
        "settings-voice-device" to SettingsShot(SettingsPage.VOICE, settings = sampleSettings.copy(voice = VoiceSettings())),
        "settings-voice-litellm" to SettingsShot(SettingsPage.VOICE, feedback = fb(LumeFeedbackKind.SUCCESS, "Voz e transcrição salvas.")),
        "settings-voice-custom" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(voice = VoiceSettings(engine = TtsEngine.LITELLM, voice = "cedar", instructions = "Fale baixinho, devagar e com calma.")),
            feedback = fb(LumeFeedbackKind.ERROR, "Não foi possível gerar a amostra.", "Ação: Ouvir amostra\nTipo do erro: LlmException.Http\nStatus HTTP: 401"),
        ),
        "settings-stt-device" to SettingsShot(SettingsPage.VOICE, settings = sampleSettings.copy(voice = VoiceSettings())),
        "settings-stt-litellm" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(sttMode = SttMode.LITELLM),
            feedback = fb(LumeFeedbackKind.SUCCESS, "Transcrição testada com sucesso."),
        ),
        "settings-stt-testing" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(sttMode = SttMode.LITELLM),
            feedback = fb(LumeFeedbackKind.PROGRESS, "Testando transcrição…"),
            edit = { it.sttTesting = true },
        ),
        "settings-stt-error" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(sttMode = SttMode.LITELLM, sttModel = "openai/whisper-x"),
            feedback = fb(LumeFeedbackKind.ERROR, "Modelo de transcrição não encontrado.", sttErrorDetails),
            notFound = mapOf(ModelField.STT to sampleModels.models.map { it.id }),
        ),
        "settings-agent-default" to SettingsShot(SettingsPage.AGENT, feedback = fb(LumeFeedbackKind.SUCCESS, "Agente salvo.")),
        "settings-agent-locked-writes" to SettingsShot(SettingsPage.AGENT, settings = sampleSettings.copy(agent = AgentSettings(lockedModel = "leve", lockedReversibleWrites = true))),
        "settings-agent-profiles" to SettingsShot(
            SettingsPage.PROFILES,
            settings = sampleSettings.copy(
                agent = AgentSettings(
                    separateProfiles = true,
                    lockedProfile = AgentProfileSettings("leve", apiKey = "chave-ficticia", mcpServers = listOf("ha_leitura")),
                    unlockedProfile = AgentProfileSettings("medio", mcpServers = listOf("ha")),
                ),
            ),
        ),
        "settings-agent-off" to SettingsShot(SettingsPage.AGENT, settings = sampleSettings.copy(agent = AgentSettings(enabled = false))),
        "settings-system" to SettingsShot(SettingsPage.SYSTEM),
        "settings-system-battery-ok" to SettingsShot(SettingsPage.SYSTEM, system = SettingsSystemState()),
        "settings-system-app-open" to SettingsShot(SettingsPage.SYSTEM, mode = ListeningMode.APP_OPEN, system = SettingsSystemState()),
        "settings-system-stopped" to SettingsShot(
            SettingsPage.SYSTEM,
            mode = ListeningMode.OFF,
            listening = false,
            system = SettingsSystemState(),
            feedback = fb(LumeFeedbackKind.SUCCESS, "Escuta parada."),
        ),
        "settings-appearance" to SettingsShot(SettingsPage.APPEARANCE),
        "settings-about" to SettingsShot(SettingsPage.ABOUT),
        "settings-picker-chat" to SettingsShot(
            SettingsPage.CONNECTION,
            picker = ModelPickerState(ModelField.CONNECTION, result = sampleModels, host = "litellm.casa.lan"),
        ),
        "settings-picker-search" to SettingsShot(
            SettingsPage.CONNECTION,
            picker = ModelPickerState(ModelField.CONNECTION, query = "me", result = sampleModels, host = "litellm.casa.lan"),
        ),
        "settings-picker-tts" to SettingsShot(
            SettingsPage.VOICE,
            picker = ModelPickerState(ModelField.TTS, result = sampleModels, host = "litellm.casa.lan"),
        ),
        "settings-picker-stt" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(sttMode = SttMode.LITELLM),
            picker = ModelPickerState(ModelField.STT, result = untypedModels, host = "litellm.casa.lan"),
        ),
        "settings-picker-untyped" to SettingsShot(
            SettingsPage.CONNECTION,
            picker = ModelPickerState(ModelField.CONNECTION, result = untypedModels, host = "litellm.casa.lan"),
        ),
        "settings-picker-stt-missing" to SettingsShot(
            SettingsPage.VOICE,
            settings = sampleSettings.copy(sttMode = SttMode.LITELLM),
            picker = ModelPickerState(
                ModelField.STT,
                result = ModelCatalogResult(listOf(ServerModel("medio", null), ServerModel("transcricao", ModelCategory.STT, categoryGuessed = true)), typed = false),
                host = "litellm.casa.lan",
            ),
        ),
        "settings-picker-loading" to SettingsShot(
            SettingsPage.CONNECTION,
            picker = ModelPickerState(ModelField.CONNECTION, loading = true, host = "litellm.casa.lan"),
        ),
        "settings-picker-empty" to SettingsShot(
            SettingsPage.VOICE,
            picker = ModelPickerState(
                ModelField.TTS,
                result = ModelCatalogResult(sampleModels.models.filter { it.category == ModelCategory.CHAT }, typed = true),
                host = "litellm.casa.lan",
            ),
        ),
        "settings-picker-error" to SettingsShot(
            SettingsPage.CONNECTION,
            picker = ModelPickerState(
                ModelField.CONNECTION,
                host = "litellm.casa.lan",
                error = fb(LumeFeedbackKind.ERROR, "Não foi possível listar os modelos.", listErrorDetails),
            ),
        ),
    )

    val screens: List<String> = mainStates.keys.toList() + panelStates.keys +
        settingsShots.keys + listOf("ds-gallery", "ds-conversation", "backdrop")

    private const val MOTION_SUFFIX = "-motion"

    /** Sufixo "-typing" (ex.: "listen-chat-typing"): principal como se o teclado estivesse aberto. */
    private const val TYPING_SUFFIX = "-typing"

    /** Texto já digitado no composer (com ele o botão vira Enviar), por nome de tela completo. */
    private val mainInputs: Map<String, String> = mapOf(
        "speak-listening-typing" to "E em Paris?",
        "think-typing" to "Na verdade, e em Paris?",
    )

    @Composable
    fun Render(screen: String, themeId: LumeThemeId, dark: Boolean) {
        // Sufixo "-motion" (ex.: "listen-motion") liga as animações, para capturar quadros do movimento;
        // sem ele, tudo fica no fallback estático (prints reproduzíveis).
        LumeTheme(themeId = themeId, isDarkOverride = dark, reducedMotion = !screen.endsWith(MOTION_SUFFIX)) {
            LumeSystemBars()
            Screen(screen.removeSuffix(MOTION_SUFFIX), themeId, dark)
        }
    }

    @Composable
    private fun Screen(screen: String, themeId: LumeThemeId, dark: Boolean) {
        val typing = screen.endsWith(TYPING_SUFFIX)
        val main = screen.removeSuffix(TYPING_SUFFIX)
        mainStates[main]?.let {
            val ignoringBattery = main != "listen" && main != "listen-chat"
            // Sem o sufixo, o teclado de verdade (WindowInsets) decide, como no app.
            if (typing) {
                AssistantContent(ui = it, ignoringBattery = ignoringBattery, actions = AssistantActions(), typing = true, initialInput = mainInputs[screen].orEmpty())
            } else {
                AssistantContent(ui = it, ignoringBattery = ignoringBattery, actions = AssistantActions(), initialInput = mainInputs[screen].orEmpty())
            }
            return
        }
        panelStates[screen]?.let {
            LumeBackground { }
            AssistPanel(ui = it, since = 0L, onDismissStart = {}, onDismissed = {}, onOpen = {})
            return
        }
        when (screen) {
            in settingsShots -> SettingsShotView(checkNotNull(settingsShots[screen]), themeId, dark)
            "ds-conversation" -> ConversationGallery()
            // Só o fundo (círculos de brilho): estático nas previews; "backdrop-motion" liga a deriva/respiração.
            "backdrop" -> LumeBackground { }
            else -> Gallery()
        }
    }

    @Composable
    private fun SettingsShotView(shot: SettingsShot, themeId: LumeThemeId, dark: Boolean) {
        val context = LocalContext.current
        val viewModel = remember(shot) {
            SettingsViewModel(
                backend = PreviewSettingsBackend(shot.settings, shot.mode, shot.listening, sampleModels),
                strings = SettingsStrings { id, args -> context.getString(id, *args) },
                initialPage = shot.page,
                contributionBackend = PreviewContributionBackend(
                    initial = shot.contribution ?: ContributionPreferencesState(optIn = false),
                ),
            ).also { vm ->
                shot.edit(vm.form)
                shot.contribution?.let { vm.form.contribution.apply(it) }
                shot.editContribution(vm.form.contribution)
                shot.feedback?.let { vm.feedback[shot.page.owner] = it }
                shot.picker?.let { vm.picker = it }
                shot.notFound.forEach { (field, ids) -> vm.fieldModels[field] = ids }
            }
        }
        SettingsContent(
            viewModel = viewModel,
            appearance = AppearanceSettings(themeId, if (dark) AppearanceMode.DARK else AppearanceMode.SYSTEM),
            system = shot.system,
            listeningMode = shot.mode,
            listening = shot.listening,
            callbacks = SettingsCallbacks(),
            onBack = {},
        )
    }

    /** Componentes da conversa do modo agêntico (issue #80) com todos os estados do cartão. */
    @Composable
    private fun ConversationGallery() {
        LumeBackground {
            Column(
                verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md),
                modifier = Modifier
                    .fillMaxSize()
                    .systemBarsPadding()
                    .verticalScroll(rememberScrollState())
                    .padding(AppTheme.spacing.screenH),
            ) {
                LumeSectionLabel("Conversa · modo agêntico")
                ConversationItem(waitPhrase)
                ConversationItem(homeRunning)
                ConversationItem(garageCard)
                ConversationItem(unlockCard)
                ConversationItem(outcomesCard)
            }
        }
    }

    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    private fun Gallery() {
        LumeBackground {
            Column(
                verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md),
                modifier = Modifier
                    .fillMaxSize()
                    .systemBarsPadding()
                    .verticalScroll(rememberScrollState())
                    .padding(AppTheme.spacing.screenH),
            ) {
                LumeSectionLabel("Carinha · estados")
                FlowRow(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm), verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
                    for (phase in LumeOrbPhase.entries) {
                        Column {
                            LumeOrb(phase, AppTheme.sizes.orbHeader, ringed = false, progress = if (phase == LumeOrbPhase.DOWNLOAD) 0.42f else null)
                            LumeStatusChip(phase.name.lowercase())
                        }
                    }
                }
                LumeSectionLabel("Carinha · falando e já ouvindo (orelhas)")
                LumeOrb(LumeOrbPhase.SPEAK, AppTheme.sizes.orbHeader, ringed = false, ears = true)
                LumeSectionLabel("Composer · voz, ouvindo, Enviar e Parar")
                LumeComposer("", {}, "Digite uma mensagem…", LumeComposerButton.VOICE, "Falar um comando", {})
                LumeComposer("", {}, "Digite uma mensagem…", LumeComposerButton.LISTENING, "Ouvindo. Toque para cancelar", {})
                LumeComposer("E em Paris?", {}, "Digite uma mensagem…", LumeComposerButton.SEND, "Enviar", {})
                LumeComposer("", {}, "Digite uma mensagem…", LumeComposerButton.STOP, "Parar a resposta", {})
                LumeSectionLabel("Selo · mini ondas")
                Row(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
                    // Ouvindo: ondas em movimento (aqui, com a animação do sistema ligada); parado: barras na altura base.
                    LumeStatusChip("ouvindo", waves = true, wavesMoving = true)
                    LumeStatusChip("parado", waves = true, wavesMoving = false)
                }
                LumeSectionLabel("Ícones")
                FlowRow(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.md), verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
                    for (icon in LumeIcons.all) Icon(icon, contentDescription = null, tint = AppTheme.colors.onBackground, modifier = Modifier.size(AppTheme.sizes.icon))
                }
                LumeSectionLabel("Botões")
                LumeButton("Primário", {}, icon = LumeIcons.Mic)
                LumeButton("Soft", {}, variant = LumeButtonVariant.SOFT, icon = LumeIcons.Stop)
                LumeButton("Warm", {}, variant = LumeButtonVariant.WARM, icon = LumeIcons.Close)
                LumeButton("Mute", {}, variant = LumeButtonVariant.MUTE)
                LumeButton("Desabilitado", {}, enabled = false)
            }
        }
    }
}

// --- @Preview do Android Studio (mesmos dados do catálogo) -----------------------------------

@Preview(name = "Principal · desligado · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewIdle() = LumePreviewCatalog.Render("idle", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · baixando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewDownload() = LumePreviewCatalog.Render("download", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · ouvindo · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenCremeLight() = LumePreviewCatalog.Render("listen", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · ouvindo · Creme escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenCremeDark() = LumePreviewCatalog.Render("listen", LumeThemeId.CREME, dark = true)

@Preview(name = "Principal · ouvindo · Maré claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenMareLight() = LumePreviewCatalog.Render("listen", LumeThemeId.MARE, dark = false)

@Preview(name = "Principal · ouvindo · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenMareDark() = LumePreviewCatalog.Render("listen", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · ouvindo · Lavanda claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenLavandaLight() = LumePreviewCatalog.Render("listen", LumeThemeId.LAVANDA, dark = false)

@Preview(name = "Principal · ouvindo · Lavanda escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenLavandaDark() = LumePreviewCatalog.Render("listen", LumeThemeId.LAVANDA, dark = true)

@Preview(name = "Principal · ouvindo · Floresta claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenFlorestaLight() = LumePreviewCatalog.Render("listen", LumeThemeId.FLORESTA, dark = false)

@Preview(name = "Principal · ouvindo · Floresta escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenFlorestaDark() = LumePreviewCatalog.Render("listen", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Fundo · círculos estáticos · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewBackdropStatic() = LumePreviewCatalog.Render("backdrop", LumeThemeId.CREME, dark = false)

@Preview(name = "Fundo · círculos animados · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewBackdropMotion() = LumePreviewCatalog.Render("backdrop-motion", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · Lume e anéis animados · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenMotion() = LumePreviewCatalog.Render("listen-motion", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · capturando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewCapture() = LumePreviewCatalog.Render("capture", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · transcrevendo · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewTranscribe() = LumePreviewCatalog.Render("transcribe", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · transcrevendo (hint) · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewTranscribeDark() = LumePreviewCatalog.Render("transcribe", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · fala transcrita no campo · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewTranscribeText() = LumePreviewCatalog.Render("transcribe-text", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · fala transcrita no campo · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewTranscribeTextDark() = LumePreviewCatalog.Render("transcribe-text", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · pensando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewThink() = LumePreviewCatalog.Render("think", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · falando · Floresta escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSpeak() = LumePreviewCatalog.Render("speak", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Principal · pensando, Parar no composer · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewThinkStop() = LumePreviewCatalog.Render("think", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · pensando, digitando (Enviar substitui) · Creme escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewThinkTyping() = LumePreviewCatalog.Render("think-typing", LumeThemeId.CREME, dark = true)

@Preview(name = "Principal · falando e já ouvindo · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSpeakListeningLight() = LumePreviewCatalog.Render("speak-listening", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · falando e já ouvindo · Creme escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSpeakListeningDark() = LumePreviewCatalog.Render("speak-listening", LumeThemeId.CREME, dark = true)

@Preview(name = "Principal · falando e digitando, teclado aberto · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSpeakListeningTyping() = LumePreviewCatalog.Render("speak-listening-typing", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · ouvindo pelo microfone do composer · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewCaptureChat() = LumePreviewCatalog.Render("capture-chat", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · erro · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewError() = LumePreviewCatalog.Render("error", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · sem permissão · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewDenied() = LumePreviewCatalog.Render("denied", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · escutando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelListening() = LumePreviewCatalog.Render("panel-listening", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · pensando · Creme escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelThinking() = LumePreviewCatalog.Render("panel-thinking", LumeThemeId.CREME, dark = true)

@Preview(name = "Painel · falando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelSpeaking() = LumePreviewCatalog.Render("panel-speaking", LumeThemeId.MARE, dark = true)

@Preview(name = "Painel · falando e já ouvindo (sem botões) · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelSpeakingListening() = LumePreviewCatalog.Render("panel-speaking-listening", LumeThemeId.MARE, dark = true)

@Preview(name = "Painel · erro · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelError() = LumePreviewCatalog.Render("panel-error", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” desligado · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeOff() = LumePreviewCatalog.Render("settings-hub-contribute-off", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” desligado · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeOffDark() = LumePreviewCatalog.Render("settings-hub-contribute-off", LumeThemeId.MARE, dark = true)

@Preview(name = "Hub · ajude o “oi, Lume” consentimento pendente · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributePending() = LumePreviewCatalog.Render("settings-hub-contribute-pending", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” consentimento pendente · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributePendingDark() = LumePreviewCatalog.Render("settings-hub-contribute-pending", LumeThemeId.MARE, dark = true)

@Preview(name = "Hub · ajude o “oi, Lume” pronto · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeReady() = LumePreviewCatalog.Render("settings-hub-contribute-ready", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” pronto · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeReadyDark() = LumePreviewCatalog.Render("settings-hub-contribute-ready", LumeThemeId.MARE, dark = true)

@Preview(name = "Hub · ajude o “oi, Lume” enviando · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeUploading() = LumePreviewCatalog.Render("settings-hub-contribute-uploading", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” enviando · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeUploadingDark() = LumePreviewCatalog.Render("settings-hub-contribute-uploading", LumeThemeId.MARE, dark = true)

@Preview(name = "Hub · ajude o “oi, Lume” enviado · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeSent() = LumePreviewCatalog.Render("settings-hub-contribute-sent", LumeThemeId.CREME, dark = false)

@Preview(name = "Hub · ajude o “oi, Lume” enviado · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewHubContributeSentDark() = LumePreviewCatalog.Render("settings-hub-contribute-sent", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · desligado (opt-in off) · Creme claro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewContributeOff() = LumePreviewCatalog.Render("settings-contribute-off", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · desligado (opt-in off) · Maré escuro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewContributeOffDark() = LumePreviewCatalog.Render("settings-contribute-off", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · consentimento · Creme claro", widthDp = 360, heightDp = 1800)
@Composable
private fun PreviewContributeConsent() = LumePreviewCatalog.Render("settings-contribute-consent", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · consentimento · Maré escuro", widthDp = 360, heightDp = 1800)
@Composable
private fun PreviewContributeConsentDark() = LumePreviewCatalog.Render("settings-contribute-consent", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 1 · início da sessão · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewContributeIntro() = LumePreviewCatalog.Render("settings-contribute-intro", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 1 · início da sessão · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewContributeIntroDark() = LumePreviewCatalog.Render("settings-contribute-intro", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 2 · gravar (perto) · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCapture() = LumePreviewCatalog.Render("settings-contribute-capture", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 2 · gravar (perto) · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureDark() = LumePreviewCatalog.Render("settings-contribute-capture", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 3 · gravar a ~1 m · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureMeter() = LumePreviewCatalog.Render("settings-contribute-capture-meter", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 3 · gravar a ~1 m · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureMeterDark() = LumePreviewCatalog.Render("settings-contribute-capture-meter", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 4 · gravando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureRecording() = LumePreviewCatalog.Render("settings-contribute-capture-recording", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 4 · gravando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureRecordingDark() = LumePreviewCatalog.Render("settings-contribute-capture-recording", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 5 · frase parecida · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureNegative() = LumePreviewCatalog.Render("settings-contribute-capture-negative", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 5 · frase parecida · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureNegativeDark() = LumePreviewCatalog.Render("settings-contribute-capture-negative", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 6 · ambiente (opcional) · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureAmbient() = LumePreviewCatalog.Render("settings-contribute-capture-ambient", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 6 · ambiente (opcional) · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCaptureAmbientDark() = LumePreviewCatalog.Render("settings-contribute-capture-ambient", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · clipe rejeitado · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeRejected() = LumePreviewCatalog.Render("settings-contribute-rejected", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · clipe rejeitado · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeRejectedDark() = LumePreviewCatalog.Render("settings-contribute-rejected", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · diálogo descartar sessão · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCancelSession() = LumePreviewCatalog.Render("settings-contribute-cancel-session", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · diálogo descartar sessão · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeCancelSessionDark() = LumePreviewCatalog.Render("settings-contribute-cancel-session", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 7 · ouvir o clipe · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeReviewClip() = LumePreviewCatalog.Render("settings-contribute-review-clip", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 7 · ouvir o clipe · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeReviewClipDark() = LumePreviewCatalog.Render("settings-contribute-review-clip", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 7b · ouvir o ambiente · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeReviewClipAmbient() = LumePreviewCatalog.Render("settings-contribute-review-clip-ambient", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 7b · ouvir o ambiente · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeReviewClipAmbientDark() = LumePreviewCatalog.Render("settings-contribute-review-clip-ambient", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 8 · revisão final agrupada · Creme claro", widthDp = 360, heightDp = 3400)
@Composable
private fun PreviewContributeReview() = LumePreviewCatalog.Render("settings-contribute-review", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 8 · revisão final agrupada · Maré escuro", widthDp = 360, heightDp = 3400)
@Composable
private fun PreviewContributeReviewDark() = LumePreviewCatalog.Render("settings-contribute-review", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 9 · enviando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeUploading() = LumePreviewCatalog.Render("settings-contribute-uploading", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 9 · enviando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeUploadingDark() = LumePreviewCatalog.Render("settings-contribute-uploading", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · erro no envio · Creme claro", widthDp = 360, heightDp = 2900)
@Composable
private fun PreviewContributeError() = LumePreviewCatalog.Render("settings-contribute-error", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · erro no envio · Maré escuro", widthDp = 360, heightDp = 2900)
@Composable
private fun PreviewContributeErrorDark() = LumePreviewCatalog.Render("settings-contribute-error", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 10 · recibo novo em destaque · Creme claro", widthDp = 360, heightDp = 1500)
@Composable
private fun PreviewContributeSent() = LumePreviewCatalog.Render("settings-contribute-sent", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 10 · recibo novo em destaque · Maré escuro", widthDp = 360, heightDp = 1500)
@Composable
private fun PreviewContributeSentDark() = LumePreviewCatalog.Render("settings-contribute-sent", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · 10b · recibos no histórico · Creme claro", widthDp = 360, heightDp = 1300)
@Composable
private fun PreviewContributeSentHistory() = LumePreviewCatalog.Render("settings-contribute-sent-history", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · 10b · recibos no histórico · Maré escuro", widthDp = 360, heightDp = 1300)
@Composable
private fun PreviewContributeSentHistoryDark() = LumePreviewCatalog.Render("settings-contribute-sent-history", LumeThemeId.MARE, dark = true)

@Preview(name = "Contribuição · diálogo apagar contribuição · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeDeleteConfirm() = LumePreviewCatalog.Render("settings-contribute-delete-confirm", LumeThemeId.CREME, dark = false)

@Preview(name = "Contribuição · diálogo apagar contribuição · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewContributeDeleteConfirmDark() = LumePreviewCatalog.Render("settings-contribute-delete-confirm", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · aparência · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewSettingsAppearance() = LumePreviewCatalog.Render("settings-appearance", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · aparência · Maré escuro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewSettingsAppearanceDark() = LumePreviewCatalog.Render("settings-appearance", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · sistema · Creme claro", widthDp = 360, heightDp = 1200)
@Composable
private fun PreviewSettingsSystem() = LumePreviewCatalog.Render("settings-system", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · voz · no aparelho · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSettingsVoiceDevice() = LumePreviewCatalog.Render("settings-voice-device", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · voz · LiteLLM · Creme claro", widthDp = 360, heightDp = 1400)
@Composable
private fun PreviewSettingsVoiceLiteLlm() = LumePreviewCatalog.Render("settings-voice-litellm", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · voz · LiteLLM · Maré escuro", widthDp = 360, heightDp = 1400)
@Composable
private fun PreviewSettingsVoiceLiteLlmDark() = LumePreviewCatalog.Render("settings-voice-litellm", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · voz · personalizado + erro · Floresta escuro", widthDp = 360, heightDp = 1400)
@Composable
private fun PreviewSettingsVoiceCustom() = LumePreviewCatalog.Render("settings-voice-custom", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Configurações · conexão · Lavanda claro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewSettingsConnection() = LumePreviewCatalog.Render("settings-connection", LumeThemeId.LAVANDA, dark = false)

@Preview(name = "Configurações · transcrição no aparelho · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttDevice() = LumePreviewCatalog.Render("settings-stt-device", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · transcrição no aparelho · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttDeviceDark() = LumePreviewCatalog.Render("settings-stt-device", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · transcrição LiteLLM · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttLiteLlm() = LumePreviewCatalog.Render("settings-stt-litellm", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · transcrição LiteLLM · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttLiteLlmDark() = LumePreviewCatalog.Render("settings-stt-litellm", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · transcrição testando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttTesting() = LumePreviewCatalog.Render("settings-stt-testing", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · transcrição erro no teste · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewSttError() = LumePreviewCatalog.Render("settings-stt-error", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · agente · padrão · Creme claro", widthDp = 360, heightDp = 1100)
@Composable
private fun PreviewAgentDefault() = LumePreviewCatalog.Render("settings-agent-default", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · agente · padrão · Maré escuro", widthDp = 360, heightDp = 1100)
@Composable
private fun PreviewAgentDefaultDark() = LumePreviewCatalog.Render("settings-agent-default", LumeThemeId.MARE, dark = true)

@Preview(name = "Configurações · agente · perfis separados · Creme claro", widthDp = 360, heightDp = 1700)
@Composable
private fun PreviewAgentProfiles() = LumePreviewCatalog.Render("settings-agent-profiles", LumeThemeId.CREME, dark = false)

@Preview(name = "Configurações · agente · perfis separados · Floresta escuro", widthDp = 360, heightDp = 1700)
@Composable
private fun PreviewAgentProfilesDark() = LumePreviewCatalog.Render("settings-agent-profiles", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Configurações · agente · desligado · Lavanda claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewAgentOff() = LumePreviewCatalog.Render("settings-agent-off", LumeThemeId.LAVANDA, dark = false)

// Fases 3/4 (ADR 0026): confirmação por voz, espera do desbloqueio e escrita bloqueada.

@Preview(name = "Principal · confirmando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewConfirm() = LumePreviewCatalog.Render("confirm", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · confirmando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelConfirming() = LumePreviewCatalog.Render("panel-confirming", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · confirmando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelConfirmingDark() = LumePreviewCatalog.Render("panel-confirming", LumeThemeId.MARE, dark = true)

@Preview(name = "Painel · esperando o desbloqueio · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelAwaitingUnlock() = LumePreviewCatalog.Render("panel-awaiting-unlock", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · esperando o desbloqueio · Floresta escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelAwaitingUnlockDark() = LumePreviewCatalog.Render("panel-awaiting-unlock", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Painel · pedido expirado · Lavanda claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelUnlockExpired() = LumePreviewCatalog.Render("panel-unlock-expired", LumeThemeId.LAVANDA, dark = false)

@Preview(name = "Configurações · agente · ações simples bloqueado · Creme claro", widthDp = 360, heightDp = 1100)
@Composable
private fun PreviewAgentLockedWrites() = LumePreviewCatalog.Render("settings-agent-locked-writes", LumeThemeId.CREME, dark = false)

// Issue #80 (ADR 0030): fala intermediária, cartão de ações e resposta final em itens separados.

@Preview(name = "Principal · agente concluído · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewAgentDone() = LumePreviewCatalog.Render("agent-done", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · agente concluído · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewAgentDoneDark() = LumePreviewCatalog.Render("agent-done", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · agente executando · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewAgentRunning() = LumePreviewCatalog.Render("agent-running", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · agente pesquisando · Floresta escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewAgentSearch() = LumePreviewCatalog.Render("agent-search", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Principal · confirmando · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewConfirmDark() = LumePreviewCatalog.Render("confirm", LumeThemeId.MARE, dark = true)

@Preview(name = "Painel · agente concluído · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelAgentDone() = LumePreviewCatalog.Render("panel-agent-done", LumeThemeId.CREME, dark = false)

@Preview(name = "Painel · agente concluído · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPanelAgentDoneDark() = LumePreviewCatalog.Render("panel-agent-done", LumeThemeId.MARE, dark = true)

@Preview(name = "Design System · conversa agêntica · Creme claro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewConversationGallery() = LumePreviewCatalog.Render("ds-conversation", LumeThemeId.CREME, dark = false)

@Preview(name = "Design System · conversa agêntica · Maré escuro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewConversationGalleryDark() = LumePreviewCatalog.Render("ds-conversation", LumeThemeId.MARE, dark = true)

@Preview(name = "Design System · galeria · Creme claro", widthDp = 360, heightDp = 1000)
@Composable
private fun PreviewGallery() = LumePreviewCatalog.Render("ds-gallery", LumeThemeId.CREME, dark = false)

// Celular deitado (ADR 0032, issue #83): coluna do Lume (avisos abaixo) ao lado de conversa + campo.

@Preview(name = "Principal · falando · paisagem · Creme claro", widthDp = 800, heightDp = 360)
@Composable
private fun PreviewSpeakLandscape() = LumePreviewCatalog.Render("speak", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · ouvindo · paisagem · Maré escuro", widthDp = 800, heightDp = 360)
@Composable
private fun PreviewListenLandscapeDark() = LumePreviewCatalog.Render("listen", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · ouvindo com conversa (sem selo) · paisagem · Creme claro", widthDp = 800, heightDp = 360)
@Composable
private fun PreviewListenChatLandscape() = LumePreviewCatalog.Render("listen-chat", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · ouvindo com conversa (sem selo) · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewListenChat() = LumePreviewCatalog.Render("listen-chat", LumeThemeId.CREME, dark = false)

// Teclado aberto (issue #83): a altura livre decide. 520 dp ≈ celular com teclado (esconde avisos e
// botões); 900 dp ≈ tablet com teclado (mantém).

@Preview(name = "Principal · digitando · celular (520 dp livres) · Creme claro", widthDp = 360, heightDp = 520)
@Composable
private fun PreviewTypingPhone() = LumePreviewCatalog.Render("listen-chat-typing", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · digitando · celular (520 dp livres) · Maré escuro", widthDp = 360, heightDp = 520)
@Composable
private fun PreviewTypingPhoneDark() = LumePreviewCatalog.Render("listen-chat-typing", LumeThemeId.MARE, dark = true)

@Preview(name = "Principal · digitando · tablet (900 dp livres) · Creme claro", widthDp = 800, heightDp = 900)
@Composable
private fun PreviewTypingTablet() = LumePreviewCatalog.Render("listen-chat-typing", LumeThemeId.CREME, dark = false)

@Preview(name = "Principal · digitando · tablet (900 dp livres) · Floresta escuro", widthDp = 800, heightDp = 900)
@Composable
private fun PreviewTypingTabletDark() = LumePreviewCatalog.Render("listen-chat-typing", LumeThemeId.FLORESTA, dark = true)

@Preview(name = "Seletor · sem tipo (Conversa) · Creme claro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPickerUntyped() = LumePreviewCatalog.Render("settings-picker-untyped", LumeThemeId.CREME, dark = false)

@Preview(name = "Seletor · padrão fora do servidor · Maré escuro", widthDp = 360, heightDp = 800)
@Composable
private fun PreviewPickerSttMissing() = LumePreviewCatalog.Render("settings-picker-stt-missing", LumeThemeId.MARE, dark = true)
