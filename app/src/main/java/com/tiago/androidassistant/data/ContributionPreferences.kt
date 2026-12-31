package com.tiago.androidassistant.data

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.UUID

/**
 * Preferências do piloto de crowdsourcing no mesmo DataStore de Configurações (ADR 0035 §4):
 * opt-in desligado por padrão, consentimento versionado, Wi-Fi-only ligado por padrão, UUID
 * aleatório de instalação (sem PII) e recibos de lotes enviados (para exclusão pelo app).
 */
class ContributionPreferencesRepository(
    private val dataStore: DataStore<Preferences>,
) {
    private val json = Json { ignoreUnknownKeys = true }

    val state: Flow<ContributionPreferencesState> = dataStore.data.map { it.toState() }

    suspend fun read(): ContributionPreferencesState = state.first()

    suspend fun setOptIn(enabled: Boolean) {
        dataStore.edit { prefs -> prefs[Keys.OPT_IN] = enabled }
    }

    suspend fun acceptConsent(version: String, acceptedAt: String) {
        dataStore.edit { prefs ->
            prefs[Keys.CONSENT_VERSION] = version
            prefs[Keys.CONSENT_ACCEPTED_AT] = acceptedAt
        }
    }

    /** Revogar desliga o opt-in e apaga o consentimento aceito; recibos continuam. */
    suspend fun revokeConsent() {
        dataStore.edit { prefs ->
            prefs[Keys.OPT_IN] = false
            prefs.remove(Keys.CONSENT_VERSION)
            prefs.remove(Keys.CONSENT_ACCEPTED_AT)
        }
    }

    suspend fun setWifiOnly(enabled: Boolean) {
        dataStore.edit { prefs -> prefs[Keys.WIFI_ONLY] = enabled }
    }

    /** Gera uma vez um UUID v4 aleatório no aparelho (nunca serial/Android ID/conta). */
    suspend fun ensureInstallId(): String {
        val existing = dataStore.data.map { it[Keys.INSTALL_ID] }.first()
        if (!existing.isNullOrBlank()) return existing
        val id = UUID.randomUUID().toString()
        dataStore.edit { prefs ->
            if (prefs[Keys.INSTALL_ID].isNullOrBlank()) prefs[Keys.INSTALL_ID] = id
        }
        return dataStore.data.map { it[Keys.INSTALL_ID] }.first() ?: id
    }

    suspend fun addReceipt(receipt: ContributionReceipt) {
        dataStore.edit { prefs ->
            val current = parseReceipts(prefs[Keys.RECEIPTS])
            if (current.none { it.batchId == receipt.batchId }) {
                prefs[Keys.RECEIPTS] = json.encodeToString(current + receipt)
            }
        }
    }

    suspend fun removeReceipt(batchId: String) {
        dataStore.edit { prefs ->
            val current = parseReceipts(prefs[Keys.RECEIPTS])
            prefs[Keys.RECEIPTS] = json.encodeToString(current.filterNot { it.batchId == batchId })
        }
    }

    private fun Preferences.toState(): ContributionPreferencesState = ContributionPreferencesState(
        optIn = this[Keys.OPT_IN] ?: false,
        consentVersion = this[Keys.CONSENT_VERSION].orEmpty(),
        consentAcceptedAt = this[Keys.CONSENT_ACCEPTED_AT].orEmpty(),
        wifiOnly = this[Keys.WIFI_ONLY] ?: true,
        installId = this[Keys.INSTALL_ID].orEmpty(),
        receipts = parseReceipts(this[Keys.RECEIPTS]),
    )

    private fun parseReceipts(raw: String?): List<ContributionReceipt> {
        if (raw.isNullOrBlank()) return emptyList()
        return runCatching { json.decodeFromString<List<ContributionReceipt>>(raw) }.getOrDefault(emptyList())
    }

    private object Keys {
        val OPT_IN = booleanPreferencesKey("contribution_opt_in")
        val CONSENT_VERSION = stringPreferencesKey("contribution_consent_version")
        val CONSENT_ACCEPTED_AT = stringPreferencesKey("contribution_consent_accepted_at")
        val WIFI_ONLY = booleanPreferencesKey("contribution_wifi_only")
        val INSTALL_ID = stringPreferencesKey("contribution_install_id")
        val RECEIPTS = stringPreferencesKey("contribution_receipts")
    }
}
