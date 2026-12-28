package com.tiago.androidassistant.audio.contribution

import com.tiago.androidassistant.audio.wake.MicroWakeWordModel
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

data class ContributionManifestInput(
    val batchId: String,
    val sessionId: String,
    val installId: String,
    val consentVersion: String,
    val acceptedAt: String,
    val app: ContributionAppInfo,
    val device: ContributionDeviceInfo,
    val clips: List<RecordedClip>,
    val ambient: RecordedClip? = null,
)

/**
 * Manifesto JSON sem PII (ADR 0035 §7): apenas enums fixos, UUIDs aleatórios, versão/modelo,
 * aparelho/Android técnico e métricas dos clipes. Licença/áudio vêm de [ContributionPolicy].
 */
object ContributionManifest {
    fun build(input: ContributionManifestInput): String = buildObject(input).toString()

    fun buildObject(input: ContributionManifestInput): JsonObject {
        require(input.consentVersion == ContributionPolicy.CONSENT_VERSION) {
            "Versão de consentimento não suportada"
        }
        require(input.installId.isNotBlank() && input.batchId.isNotBlank() && input.sessionId.isNotBlank()) {
            "IDs do lote ausentes"
        }
        val expected = ContributionScript.required.map { it.id }
        require(input.clips.map { it.spec.id } == expected) { "Clipe obrigatório ausente ou fora de ordem" }
        input.ambient?.let { require(it.spec.id == ContributionScript.ambient.id) { "Ambiente inválido" } }
        return buildJsonObject {
            put("schema_version", ContributionPolicy.SCHEMA_VERSION)
            put("batch_id", input.batchId)
            put("session_id", input.sessionId)
            put("install_id", input.installId)
            put(
                "consent",
                buildJsonObject {
                    put("version", input.consentVersion)
                    put("license", ContributionPolicy.LICENSE)
                    put("raw_audio", ContributionPolicy.RAW_AUDIO)
                    put("accepted_at", input.acceptedAt)
                },
            )
            put(
                "app",
                buildJsonObject {
                    put("version_name", input.app.versionName)
                    put("version_code", input.app.versionCode)
                },
            )
            put(
                "wake_model",
                buildJsonObject {
                    put("name", ContributionPolicy.WAKE_MODEL_NAME)
                    put("sha256", MicroWakeWordModel.SHA256)
                },
            )
            put(
                "device",
                buildJsonObject {
                    put("model", ContributionDeviceInfo.sanitizeModel(input.device.model))
                    put("android_api", input.device.androidApi)
                },
            )
            put(
                "capture",
                buildJsonObject {
                    put("sample_rate_hz", ContributionPolicy.SAMPLE_RATE_HZ)
                    put("channels", ContributionPolicy.CHANNELS)
                    put("encoding", ContributionPolicy.ENCODING)
                    put("source", ContributionPolicy.CAPTURE_SOURCE)
                    put("path", ContributionPolicy.CAPTURE_PATH)
                },
            )
            put("clips", buildJsonArray { input.clips.forEach { add(clipJson(it)) } })
            val ambient = input.ambient
            if (ambient != null) {
                put("ambient", clipJson(ambient))
            } else {
                put("ambient", kotlinx.serialization.json.JsonNull)
            }
        }
    }

    private fun clipJson(clip: RecordedClip): JsonObject = buildJsonObject {
        val spec = clip.spec
        val stats = clip.stats
        put("id", spec.id)
        put("kind", spec.kind.key)
        put("phrase_id", spec.phraseId)
        put("condition", spec.condition.key)
        put("file", "clips/${spec.id}.wav")
        put("duration_ms", stats.durationMs)
        put("peak_dbfs", stats.peakDbfs)
        put("rms_dbfs", stats.rmsDbfs)
        put("clipped_ratio", stats.clippedRatio)
        put("vad_speech_ms", stats.vadSpeechMs)
        put("sha256", stats.sha256)
    }
}
