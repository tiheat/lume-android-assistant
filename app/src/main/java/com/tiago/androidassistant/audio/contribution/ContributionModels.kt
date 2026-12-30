package com.tiago.androidassistant.audio.contribution

import kotlinx.serialization.Serializable

/** Constantes centralizadas do piloto de crowdsourcing (ADR 0035 §3/§5/§14). */
object ContributionPolicy {
    const val CONSENT_VERSION = "piloto-2026-12-28-v3"
    const val LICENSE = "CC0-1.0"
    const val RAW_AUDIO = "private"
    const val SCHEMA_VERSION = 1

    const val SAMPLE_RATE_HZ = 16_000
    const val CHANNELS = 1
    const val ENCODING = "pcm_s16le"
    const val CAPTURE_SOURCE = "AudioRecord"
    const val CAPTURE_PATH = "kws_fanout"

    const val WAKE_MODEL_NAME = "oi_lume_v3"

    const val MAX_ZIP_BYTES = 8 * 1024 * 1024
    const val MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
    const val MAX_ENTRIES = 20
    const val MAX_WAV_BYTES = 1_500_000
}

/** Condições de captura de um clipe (valores do manifesto). */
enum class ClipCondition(val key: String) {
    NEAR("near"),
    ONE_METER("one_meter"),
    AMBIENT("ambient"),
}

/** Tipo do clipe (valores do manifesto). */
enum class ClipKind(val key: String) {
    POSITIVE("positive"),
    NEGATIVE("negative"),
    AMBIENT("ambient"),
}

/** Um passo do roteiro fixo (sem texto livre do usuário). */
data class ContributionClipSpec(
    val id: String,
    val kind: ClipKind,
    val phraseId: String,
    val phrase: String?,
    val condition: ClipCondition,
    val minDurationMs: Int,
    val maxDurationMs: Int,
    val optional: Boolean = false,
)

/**
 * Roteiro fixo da sessão (~1–2 min): 5 positivos (3 perto + 2 a ~1 m), 13 negativas parecidas
 * (hard negatives agrupadas por família fonética) + ambiente opcional.
 */
object ContributionScript {
    private const val PHRASE_MIN_MS = 300
    private const val PHRASE_MAX_MS = 5_000
    private const val AMBIENT_MIN_MS = 2_500
    private const val AMBIENT_MAX_MS = 3_500

    private fun phrase(id: String, kind: ClipKind, phraseId: String, phrase: String, condition: ClipCondition) =
        ContributionClipSpec(id, kind, phraseId, phrase, condition, PHRASE_MIN_MS, PHRASE_MAX_MS)

    private fun positive(id: String, condition: ClipCondition) =
        phrase(id, ClipKind.POSITIVE, "oi_lume", "oi, lume", condition)

    val steps: List<ContributionClipSpec> = listOf(
        positive("p1_near", ClipCondition.NEAR),
        positive("p2_near", ClipCondition.NEAR),
        positive("p3_near", ClipCondition.NEAR),
        positive("p4_meter", ClipCondition.ONE_METER),
        positive("p5_meter", ClipCondition.ONE_METER),
        phrase("n1_lume", ClipKind.NEGATIVE, "lume", "lume", ClipCondition.NEAR),
        phrase("n6_olume", ClipKind.NEGATIVE, "o_lume", "o lume", ClipCondition.NEAR),
        phrase("n7_eilume", ClipKind.NEGATIVE, "ei_lume", "ei, lume", ClipCondition.NEAR),
        phrase("n2_volume", ClipKind.NEGATIVE, "volume", "volume", ClipCondition.NEAR),
        phrase("n8_ovolume", ClipKind.NEGATIVE, "o_volume", "o volume", ClipCondition.NEAR),
        phrase("n3_luma", ClipKind.NEGATIVE, "oi_luma", "oi, Luma", ClipCondition.NEAR),
        phrase("n9_lula", ClipKind.NEGATIVE, "oi_lula", "oi, Lula", ClipCondition.NEAR),
        phrase("n10_lucas", ClipKind.NEGATIVE, "oi_lucas", "oi, Lucas", ClipCondition.NEAR),
        phrase("n11_luana", ClipKind.NEGATIVE, "oi_luana", "oi, Luana", ClipCondition.NEAR),
        phrase("n12_ilumina", ClipKind.NEGATIVE, "oi_ilumina", "oi, ilumina", ClipCondition.NEAR),
        phrase("n5_ligaluz", ClipKind.NEGATIVE, "liga_a_luz", "liga a luz", ClipCondition.NEAR),
        phrase("n13_apagaluz", ClipKind.NEGATIVE, "apaga_a_luz", "apaga a luz", ClipCondition.NEAR),
        phrase("n4_tudobem", ClipKind.NEGATIVE, "oi_tudo_bem", "oi, tudo bem", ClipCondition.NEAR),
        ContributionClipSpec(
            id = "ambient",
            kind = ClipKind.AMBIENT,
            phraseId = "ambient",
            phrase = null,
            condition = ClipCondition.AMBIENT,
            minDurationMs = AMBIENT_MIN_MS,
            maxDurationMs = AMBIENT_MAX_MS,
            optional = true,
        ),
    )

    val required: List<ContributionClipSpec> = steps.filterNot { it.optional }
    val ambient: ContributionClipSpec = steps.last()

    fun byId(id: String): ContributionClipSpec? = steps.firstOrNull { it.id == id }
}

/** Resultado da análise local de um clipe (PCM16 16 kHz mono). */
data class ClipStats(
    val durationMs: Int,
    val peakDbfs: Double,
    val rmsDbfs: Double,
    val clippedRatio: Double,
    val vadSpeechMs: Int,
    val sha256: String,
)

/** Motivo legível de rejeição local. */
enum class ClipRejectReason {
    TOO_SHORT,
    TOO_LONG,
    SILENT,
    TOO_QUIET,
    CLIPPED,
    NO_SPEECH,
    SPEECH_IN_AMBIENT,
}

data class ClipValidation(
    val stats: ClipStats,
    val rejections: List<ClipRejectReason>,
) {
    val ok: Boolean get() = rejections.isEmpty()
}

/** Clipe capturado e validado localmente. */
data class RecordedClip(
    val spec: ContributionClipSpec,
    val pcm: ShortArray,
    val stats: ClipStats,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is RecordedClip) return false
        return spec == other.spec && pcm.contentEquals(other.pcm) && stats == other.stats
    }

    override fun hashCode(): Int {
        var result = spec.hashCode()
        result = 31 * result + pcm.contentHashCode()
        result = 31 * result + stats.hashCode()
        return result
    }
}

/** Configuração pública do Firebase injetada no build (sem segredo; incompleta = recurso oculto). */
data class ContributionFirebaseConfig(
    val projectId: String = "",
    val applicationId: String = "",
    val apiKey: String = "",
    /** Número do projeto Google Cloud (`gcm_defaultSenderId`); o provider Play Integrity o usa como projectNumber. */
    val gcmSenderId: String = "",
    val storageBucket: String = "",
    val region: String = DEFAULT_REGION,
    val inviteCode: String = "",
) {
    val configured: Boolean
        get() = projectId.isNotBlank() && applicationId.isNotBlank() && apiKey.isNotBlank() &&
            gcmSenderId.isNotBlank() && region.isNotBlank()

    companion object {
        const val DEFAULT_REGION = "southamerica-east1"
    }
}

/** Estado persistido localmente (DataStore, sem PII: UUID aleatório e recibos anônimos). */
data class ContributionPreferencesState(
    val optIn: Boolean = false,
    val consentVersion: String = "",
    val consentAcceptedAt: String = "",
    val wifiOnly: Boolean = true,
    val installId: String = "",
    val receipts: List<ContributionReceipt> = emptyList(),
)

/** Recibo local de um lote enviado (permite apagar antes do snapshot). */
@Serializable
data class ContributionReceipt(
    val batchId: String,
    val deleteToken: String,
    val submittedAt: String,
)

/** Dados técnicos do aparelho (sem PII; sem serial/Android ID/conta). */
data class ContributionDeviceInfo(
    val model: String,
    val androidApi: Int,
) {
    companion object {
        const val MODEL_MAX_LENGTH = 63
        private val ALLOWED = Regex("[A-Za-z0-9][A-Za-z0-9 ._+-]{0,$MODEL_MAX_LENGTH}")
        private fun isLeadingPunct(ch: Char): Boolean =
            ch == ' ' || ch == '.' || ch == '_' || ch == '+' || ch == '-'

        /**
         * Sanitiza o modelo do aparelho para o contrato do servidor
         * (`^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$`): remove caracteres fora do conjunto ASCII
         * (parênteses, acentos, emoji…), colapsa espaços, remove pontuação inicial (o primeiro
         * caractere precisa ser alfanumérico), trunca em 63 e cai em `unknown` se vazio.
         */
        fun sanitizeModel(raw: String?): String {
            if (raw.isNullOrBlank()) return "unknown"
            val out = StringBuilder()
            var lastSpace = false
            for (ch in raw.trim()) {
                val allowed = ch in 'A'..'Z' || ch in 'a'..'z' || ch in '0'..'9' || ch == ' ' || ch == '.' || ch == '_' || ch == '+' || ch == '-'
                if (!allowed) continue
                if (ch == ' ' && lastSpace) continue
                out.append(ch)
                lastSpace = ch == ' '
            }
            val clean = out.toString().trim().take(MODEL_MAX_LENGTH).trim()
                .trimStart(::isLeadingPunct)
                .trim()
            return clean.ifEmpty { "unknown" }
        }

        fun isValidModel(model: String): Boolean = ALLOWED.matches(model)
    }
}

/** Token opaco gerado no aparelho (≥ 128 bits) para exclusão/idempotência do lote. */
object ContributionTokens {
    fun newDeleteToken(): String {
        val bytes = ByteArray(16)
        java.security.SecureRandom().nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }
}

/** Versão do app no manifesto. */
data class ContributionAppInfo(
    val versionName: String,
    val versionCode: Int,
)

/** Lote pronto para envio (um ZIP compactado por contribuição) e metadados do callable prepare. */
data class ContributionBatch(
    val batchId: String,
    val zip: ByteArray,
    /** Token gerado no app, enviado no payload dos callables; reutilizado em retry idempotente. */
    val deleteToken: String = "",
    val sessionId: String = "",
    val installId: String = "",
    val consentVersion: String = ContributionPolicy.CONSENT_VERSION,
) {
    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is ContributionBatch) return false
        return batchId == other.batchId && zip.contentEquals(other.zip) && deleteToken == other.deleteToken &&
            sessionId == other.sessionId && installId == other.installId && consentVersion == other.consentVersion
    }

    override fun hashCode(): Int {
        var result = batchId.hashCode()
        result = 31 * result + zip.contentHashCode()
        result = 31 * result + deleteToken.hashCode()
        result = 31 * result + sessionId.hashCode()
        result = 31 * result + installId.hashCode()
        result = 31 * result + consentVersion.hashCode()
        return result
    }
}

enum class UploadFailureKind {
    NOT_CONFIGURED,
    NETWORK,
    TIMEOUT,
    TOO_LARGE,
    RATE_LIMITED,
    INVITE_REQUIRED,
    DUPLICATE,
    BAD_BATCH,
    UNAVAILABLE,
    SERVER,
    PROTOCOL,
    APP_CHECK,
    UNAUTHENTICATED,
    CONSENT_VERSION,
    BAD_REQUEST,
    BAD_MANIFEST,
    BAD_ZIP,
    BAD_AUDIO,
    UPLOAD_INCOMPLETE,
    FORBIDDEN,
    NOT_FOUND,
}

sealed interface ContributionUploadResult {
    data class Success(val batchId: String, val deleteToken: String) : ContributionUploadResult
    data class Failure(val kind: UploadFailureKind, val httpStatus: Int? = null) : ContributionUploadResult
}

sealed interface ContributionDeleteResult {
    data object Deleted : ContributionDeleteResult
    data object Snapshotted : ContributionDeleteResult
    data class Failure(val kind: UploadFailureKind, val httpStatus: Int? = null) : ContributionDeleteResult
}

/**
 * Porto do piloto no app (injetável nos testes/previews). O Android real implementa em
 * `AndroidContributionBackend` (AudioCapture 16 kHz mono, DataStore, Firebase Auth/App Check/Functions
 * e PUT OkHttp na URL V4 assinada).
 */
interface ContributionBackend {
    val configured: Boolean
    suspend fun readState(): ContributionPreferencesState
    suspend fun installId(): String
    suspend fun setOptIn(enabled: Boolean)
    suspend fun acceptConsent(version: String, acceptedAt: String)
    suspend fun revokeConsent()
    suspend fun setWifiOnly(enabled: Boolean)
    suspend fun addReceipt(receipt: ContributionReceipt)
    suspend fun removeReceipt(batchId: String)
    fun deviceInfo(): ContributionDeviceInfo
    fun appInfo(): ContributionAppInfo
    fun nowIso(): String
    fun hasMicPermission(): Boolean
    fun isOnWifi(): Boolean
    fun startRecording(onLevel: (Float) -> Unit): Boolean
    fun stopRecording(): ShortArray
    fun cancelRecording()
    fun playClip(pcm: ShortArray)
    fun stopPlayback()
    suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult
    suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult
    fun release() = Unit
}

/** Backend inerte (padrão dos testes antigos de Configurações que não exercitam a página nova). */
open class NoOpContributionBackend : ContributionBackend {
    override val configured: Boolean = false
    override suspend fun readState(): ContributionPreferencesState = ContributionPreferencesState()
    override suspend fun installId(): String = "00000000-0000-4000-8000-000000000000"
    override suspend fun setOptIn(enabled: Boolean) = Unit
    override suspend fun acceptConsent(version: String, acceptedAt: String) = Unit
    override suspend fun revokeConsent() = Unit
    override suspend fun setWifiOnly(enabled: Boolean) = Unit
    override suspend fun addReceipt(receipt: ContributionReceipt) = Unit
    override suspend fun removeReceipt(batchId: String) = Unit
    override fun deviceInfo(): ContributionDeviceInfo = ContributionDeviceInfo("preview", 0)
    override fun appInfo(): ContributionAppInfo = ContributionAppInfo("0.0.0", 0)
    override fun nowIso(): String = "1970-01-01T00:00:00Z"
    override fun hasMicPermission(): Boolean = false
    override fun isOnWifi(): Boolean = false
    override fun startRecording(onLevel: (Float) -> Unit): Boolean = false
    override fun stopRecording(): ShortArray = ShortArray(0)
    override fun cancelRecording() = Unit
    override fun playClip(pcm: ShortArray) = Unit
    override fun stopPlayback() = Unit
    override suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult =
        ContributionUploadResult.Failure(UploadFailureKind.NOT_CONFIGURED)
    override suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult =
        ContributionDeleteResult.Failure(UploadFailureKind.NOT_CONFIGURED)
}
