package com.tiago.androidassistant.data

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import com.tiago.androidassistant.audio.contribution.ContributionPolicy
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.job
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class ContributionPreferencesTest {
    @get:Rule
    val tempFolder = TemporaryFolder()

    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())

    private fun newRepository(file: File): Pair<DataStore<Preferences>, ContributionPreferencesRepository> {
        val dataStore = PreferenceDataStoreFactory.create(scope = scope, produceFile = { file })
        return dataStore to ContributionPreferencesRepository(dataStore)
    }

    @After
    fun tearDown() = runBlocking {
        scope.coroutineContext.job.cancelAndJoin()
    }

    @Test
    fun `defaults sao opt-in desligado wifi-only ligado e sem consentimento`() = runBlocking {
        val file = File(tempFolder.root, "contrib.preferences_pb")
        val (_, repo) = newRepository(file)
        val state = repo.read()
        assertFalse(state.optIn)
        assertTrue(state.wifiOnly)
        assertEquals("", state.consentVersion)
        assertEquals("", state.consentAcceptedAt)
        assertTrue(state.receipts.isEmpty())
        assertTrue(state.installId.isEmpty())
    }

    @Test
    fun `opt-in e consentimento versionado persistem e revogar limpa o consentimento`() = runBlocking {
        val (_, repo) = newRepository(File(tempFolder.root, "contrib.preferences_pb"))
        repo.setOptIn(true)
        repo.acceptConsent(ContributionPolicy.CONSENT_VERSION, "2026-12-26T18:00:00Z")
        var state = repo.read()
        assertTrue(state.optIn)
        assertEquals(ContributionPolicy.CONSENT_VERSION, state.consentVersion)
        assertEquals("2026-12-26T18:00:00Z", state.consentAcceptedAt)

        val receipt = ContributionReceipt("b1", "tok1", "2026-12-26T18:01:00Z")
        repo.addReceipt(receipt)
        repo.setWifiOnly(false)
        repo.revokeConsent()
        state = repo.read()
        assertFalse(state.optIn)
        assertEquals("", state.consentVersion)
        assertEquals("", state.consentAcceptedAt)
        assertFalse(state.wifiOnly)
        assertEquals(listOf(receipt), state.receipts)
    }

    @Test
    fun `install id e uuid aleatorio estavel e recibos deduplicam e removem`() = runBlocking {
        val (_, repo) = newRepository(File(tempFolder.root, "contrib.preferences_pb"))
        val first = repo.ensureInstallId()
        val second = repo.ensureInstallId()
        assertEquals(first, second)
        assertTrue(first.matches(Regex("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")))

        val r1 = ContributionReceipt("batch-1", "token-1", "2026-12-26T18:00:00Z")
        val r2 = ContributionReceipt("batch-2", "token-2", "2026-12-26T18:02:00Z")
        repo.addReceipt(r1)
        repo.addReceipt(r1)
        repo.addReceipt(r2)
        assertEquals(listOf(r1, r2), repo.read().receipts)
        repo.removeReceipt("batch-1")
        assertEquals(listOf(r2), repo.read().receipts)
        assertNotEquals("batch-1", r2.batchId)
    }
}
