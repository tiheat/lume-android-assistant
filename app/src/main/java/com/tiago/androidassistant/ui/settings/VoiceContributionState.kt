package com.tiago.androidassistant.ui.settings

import androidx.compose.runtime.Stable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.tiago.androidassistant.audio.contribution.ClipRejectReason
import com.tiago.androidassistant.audio.contribution.ContributionClipSpec
import com.tiago.androidassistant.audio.contribution.ContributionPolicy
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionScript
import com.tiago.androidassistant.audio.contribution.RecordedClip

enum class ContributionPhase { IDLE, CAPTURE, REVIEW_CLIP, REVIEW_ALL, UPLOADING }

/**
 * Estado da página "Ajude a melhorar o 'oi, lume'" (ADR 0035): opt-in, consentimento versionado,
 * sessão guiada (19 passos, ambiente opcional), revisão, envio em primeiro plano e recibos.
 * Vive no `SettingsViewModel` e sobrevive à rotação; nada é gravado/enviado sem ação do usuário.
 */
@Stable
class ContributionFormState {
    var loaded by mutableStateOf(false)
    var configured by mutableStateOf(false)

    var optIn by mutableStateOf(false)
    var consentVersion by mutableStateOf("")
    var consentAcceptedAt by mutableStateOf("")
    var wifiOnly by mutableStateOf(true)
    var receipts by mutableStateOf<List<ContributionReceipt>>(emptyList())

    var phase by mutableStateOf(ContributionPhase.IDLE)
    var stepIndex by mutableStateOf(0)
    var recording by mutableStateOf(false)
    var recordingLevel by mutableStateOf(0f)
    var recordingElapsedMs by mutableStateOf(0)
    var pendingClip by mutableStateOf<RecordedClip?>(null)
    var rejection by mutableStateOf<List<ClipRejectReason>>(emptyList())
    var recorded by mutableStateOf<Map<String, RecordedClip>>(emptyMap())
    var ambientSkipped by mutableStateOf(false)
    var playingId by mutableStateOf<String?>(null)
    var uploadProgress by mutableStateOf(0f)
    var pendingBatchId by mutableStateOf<String?>(null)
    var pendingSessionId by mutableStateOf<String?>(null)
    var pendingDeleteToken by mutableStateOf<String?>(null)
    var confirmDeleteReceipt by mutableStateOf<ContributionReceipt?>(null)
    var confirmMobileUpload by mutableStateOf(false)
    var confirmCancelSession by mutableStateOf(false)
    /** Recibo recém-enviado, destacado no topo até iniciar outra sessão, apagar ou recarregar. */
    var highlightedReceiptId by mutableStateOf<String?>(null)

    val consentCurrent: Boolean get() = consentVersion == ContributionPolicy.CONSENT_VERSION
    val currentSpec: ContributionClipSpec? get() = ContributionScript.steps.getOrNull(stepIndex)
    val uploading: Boolean get() = phase == ContributionPhase.UPLOADING
    val requiredDone: Boolean get() = ContributionScript.required.all { recorded.containsKey(it.id) }
    val ambientResolved: Boolean get() = recorded.containsKey(ContributionScript.ambient.id) || ambientSkipped
    val canSend: Boolean get() = requiredDone && ambientResolved
    val stepCount: Int get() = ContributionScript.required.size
    val highlightedReceipt: ContributionReceipt?
        get() = highlightedReceiptId?.let { id -> receipts.firstOrNull { it.batchId == id } }
    val historyReceipts: List<ContributionReceipt>
        get() = receipts.filterNot { it.batchId == highlightedReceiptId }
    val requiredRecordedCount: Int
        get() = ContributionScript.required.count { recorded.containsKey(it.id) }
    /** Progresso dos 18 clipes obrigatórios (0–1); o ambiente opcional não entra na contagem. */
    val sessionProgress: Float
        get() {
            val pendingRequired = if (pendingClip?.spec?.let { !it.optional && !recorded.containsKey(it.id) } == true) 1 else 0
            val done = (requiredRecordedCount + pendingRequired).coerceAtMost(ContributionScript.required.size)
            return done.toFloat() / ContributionScript.required.size
        }
    val sessionProgressPercent: Int get() = (sessionProgress * 100).toInt().coerceIn(0, 100)

    fun apply(state: ContributionPreferencesState) {
        optIn = state.optIn
        consentVersion = state.consentVersion
        consentAcceptedAt = state.consentAcceptedAt
        wifiOnly = state.wifiOnly
        receipts = state.receipts
        loaded = true
    }

    fun resetDraft() {
        phase = ContributionPhase.IDLE
        stepIndex = 0
        recording = false
        recordingLevel = 0f
        recordingElapsedMs = 0
        pendingClip = null
        rejection = emptyList()
        recorded = emptyMap()
        ambientSkipped = false
        playingId = null
        uploadProgress = 0f
        confirmMobileUpload = false
        confirmCancelSession = false
        highlightedReceiptId = null
        clearPendingUploadIdentity()
    }

    /** Muda o conteúdo do lote: a próxima tentativa gera novos IDs/token (retry só reusa se igual). */
    fun clearPendingUploadIdentity() {
        pendingBatchId = null
        pendingSessionId = null
        pendingDeleteToken = null
    }

    fun startSession() {
        resetDraft()
        confirmDeleteReceipt = null
        phase = ContributionPhase.CAPTURE
        stepIndex = 0
    }
}
