package com.tiago.androidassistant.ui

import android.content.ClipboardManager
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.tiago.androidassistant.R
import com.tiago.androidassistant.audio.contribution.ContributionAppInfo
import com.tiago.androidassistant.audio.contribution.ContributionBackend
import com.tiago.androidassistant.audio.contribution.ContributionBatch
import com.tiago.androidassistant.audio.contribution.ContributionDeleteResult
import com.tiago.androidassistant.audio.contribution.ContributionDeviceInfo
import com.tiago.androidassistant.audio.contribution.ContributionPreferencesState
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionUploadResult
import com.tiago.androidassistant.audio.targetContext
import com.tiago.androidassistant.data.AppSettings
import com.tiago.androidassistant.data.ListeningMode
import com.tiago.androidassistant.e2e.Full
import com.tiago.androidassistant.e2e.wakeAndUnlock
import com.tiago.androidassistant.ui.designsystem.AppearanceSettings
import com.tiago.androidassistant.ui.designsystem.LumeTheme
import com.tiago.androidassistant.ui.preview.PreviewSettingsBackend
import com.tiago.androidassistant.ui.settings.SettingsCallbacks
import com.tiago.androidassistant.ui.settings.SettingsContent
import com.tiago.androidassistant.ui.settings.SettingsPage
import com.tiago.androidassistant.ui.settings.SettingsStrings
import com.tiago.androidassistant.ui.settings.SettingsSystemState
import com.tiago.androidassistant.ui.settings.SettingsViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.math.PI
import kotlin.math.sin

/**
 * U-21 (issue #75, ADR 0035): Configurações › Ajude a melhorar o "oi, lume" — opt-in desligado,
 * consentimento versionado, sessão guiada (5 "oi, lume" + 13 negativas, ambiente pulado), revisão,
 * envio anônimo (fake) e exclusão do lote pelo app. Sem áudio real/privado.
 */
@Full
@RunWith(AndroidJUnit4::class)
class VoiceContributionDeviceTest {
    @get:Rule
    val compose = createComposeRule()

    private fun str(id: Int, vararg args: Any) = targetContext.getString(id, *args)

    private class FakeContributionBackend : ContributionBackend {
        var state = ContributionPreferencesState(installId = "install-teste")
        override var configured = true
        var pcm = sinePcm()
        var uploads = 0
        var deletes = 0
        var recording = false

        override suspend fun readState() = state
        override suspend fun installId() = state.installId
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
        override fun hasMicPermission() = true
        override fun isOnWifi() = true
        override fun startRecording(onLevel: (Float) -> Unit): Boolean {
            recording = true
            onLevel(0.5f)
            return true
        }
        override fun stopRecording(): ShortArray {
            recording = false
            return pcm
        }
        override fun cancelRecording() {
            recording = false
        }
        override fun playClip(pcm: ShortArray) = Unit
        override fun stopPlayback() = Unit
        override suspend fun upload(batch: ContributionBatch, onProgress: (Float) -> Unit): ContributionUploadResult {
            uploads++
            onProgress(1f)
            return ContributionUploadResult.Success("6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b", "token-teste")
        }
        override suspend fun deleteReceipt(receipt: ContributionReceipt): ContributionDeleteResult {
            deletes++
            removeReceipt(receipt.batchId)
            return ContributionDeleteResult.Deleted
        }

        companion object {
            fun sinePcm(): ShortArray {
                val n = 16_000
                return ShortArray(n) { i -> (sin(2 * PI * 180.0 * i / 16_000) * 0.25 * 32767).toInt().toShort() }
            }
        }
    }

    private fun waitText(text: String) {
        compose.waitUntil(5_000) {
            compose.onAllNodes(androidx.compose.ui.test.hasText(text)).fetchSemanticsNodes().isNotEmpty()
        }
    }

    @Test
    fun u21_contribuicaoOptInConsentimentoSessaoEnvioEApagar() {
        wakeAndUnlock()
        val fake = FakeContributionBackend()
        lateinit var vm: SettingsViewModel
        compose.setContent {
            LumeTheme(reducedMotion = true) {
                Box(Modifier.requiredSize(360.dp, 800.dp)) {
                    vm = remember {
                        SettingsViewModel(
                            backend = PreviewSettingsBackend(AppSettings(baseUrl = "https://litellm.casa.lan", model = "medio"), mode = ListeningMode.OFF),
                            strings = SettingsStrings { id, args -> targetContext.getString(id, *args) },
                            initialPage = SettingsPage.HUB,
                            contributionBackend = fake,
                        )
                    }
                    SettingsContent(
                        viewModel = vm,
                        appearance = AppearanceSettings(),
                        system = SettingsSystemState(),
                        listeningMode = ListeningMode.OFF,
                        listening = false,
                        callbacks = SettingsCallbacks(),
                        onBack = {},
                    )
                }
            }
        }
        compose.waitForIdle()

        // Hub: linha nova no grupo Lume, desligada por padrão.
        val title = str(R.string.settings_page_contribute)
        compose.onNode(hasContentDescription(title, substring = true)).performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(SettingsPage.CONTRIBUTE, vm.page)
        assertFalse(vm.form.contribution.optIn)
        compose.onNodeWithText(str(R.string.contribution_opt_in_title)).assertExists()

        // Liga o opt-in: consentimento aparece e o botão só habilita com o aceite marcado.
        compose.onNodeWithText(str(R.string.contribution_opt_in_title)).performScrollTo().performClick()
        compose.waitForIdle()
        assertTrue(vm.form.contribution.optIn)
        waitText(str(R.string.contribution_consent_title))
        compose.onNodeWithText(str(R.string.contribution_privacy_policy_action)).performScrollTo().assertExists()
        compose.onNodeWithText(str(R.string.contribution_consent_accept)).performScrollTo().assertIsNotEnabled()
        compose.onNodeWithText(str(R.string.contribution_consent_checkbox_title)).performScrollTo().performClick()
        compose.waitForIdle()
        compose.onNodeWithText(str(R.string.contribution_consent_accept)).performScrollTo().performClick()
        compose.waitForIdle()
        assertTrue(vm.form.contribution.consentCurrent)

        // Sessão guiada: 5 "oi, Lume" + 13 negativas; ambiente pulado.
        compose.onNodeWithText(str(R.string.contribution_start)).performScrollTo().performClick()
        compose.waitForIdle()
        // Barra de progresso e contador da sessão (acessíveis).
        compose.onNodeWithText(str(R.string.contribution_step_progress, 1, 18)).assertExists()
        compose.onNodeWithContentDescription(str(R.string.contribution_session_progress_cd, 0)).assertExists()
        // Medidor de nível rotulado para leitor de tela.
        compose.onNodeWithContentDescription(str(R.string.contribution_level_cd, 0)).assertExists()
        // Um clipe rejeitado (silêncio) é anunciado como região viva/heading e não avança.
        fake.pcm = ShortArray(16_000)
        compose.onNodeWithText(str(R.string.contribution_record)).performScrollTo().performClick()
        compose.waitForIdle()
        waitText(str(R.string.contribution_stop))
        compose.onNodeWithText(str(R.string.contribution_stop)).performScrollTo().performClick()
        compose.waitForIdle()
        waitText(str(R.string.contribution_rejected_title))
        compose.onNode(SemanticsMatcher.expectValue(SemanticsProperties.LiveRegion, LiveRegionMode.Assertive)).assertExists()
        compose.onNodeWithText(str(R.string.contribution_reject_silent), substring = true).assertExists()
        assertEquals(0, vm.form.contribution.recorded.size)
        fake.pcm = FakeContributionBackend.sinePcm()
        repeat(18) { index ->
            waitText(str(R.string.contribution_record))
            compose.onNodeWithText(str(R.string.contribution_record)).performScrollTo().performClick()
            compose.waitForIdle()
            waitText(str(R.string.contribution_stop))
            compose.onNodeWithText(str(R.string.contribution_stop)).performScrollTo().performClick()
            compose.waitForIdle()
            waitText(str(R.string.contribution_use))
            compose.onNodeWithText(str(R.string.contribution_use)).performScrollTo().performClick()
            compose.waitForIdle()
            assertEquals(index + 1, vm.form.contribution.recorded.size)
        }
        // No passo do ambiente opcional o progresso dos 18 clipes já está em 100%.
        compose.onNodeWithText(str(R.string.contribution_step_progress_optional)).performScrollTo().assertExists()
        compose.onNodeWithContentDescription(str(R.string.contribution_session_progress_cd, 100)).assertExists()
        compose.onNodeWithText(str(R.string.contribution_skip_ambient)).performScrollTo().performClick()
        compose.waitForIdle()
        assertTrue(vm.form.contribution.canSend)

        // Revisão agrupada e numerada: clipes 1–18 por tipo; ambiente opcional separado.
        waitText(str(R.string.contribution_review_title))
        compose.onNodeWithContentDescription(str(R.string.contribution_session_progress_cd, 100)).assertExists()
        compose.onNodeWithText(str(R.string.contribution_review_group_positive_near), substring = true, ignoreCase = true)
            .performScrollTo()
            .assertExists()
        compose.onNodeWithText(str(R.string.contribution_review_group_positive_meter), substring = true, ignoreCase = true)
            .performScrollTo()
            .assertExists()
        compose.onNodeWithText(
            str(R.string.contribution_review_clip_item, 1, str(R.string.contribution_clip_positive_near)),
        ).performScrollTo().assertExists()
        compose.onNodeWithText(str(R.string.contribution_review_group_negatives), substring = true, ignoreCase = true)
            .performScrollTo()
            .assertExists()
        compose.onNodeWithText(str(R.string.contribution_review_group_ambient), substring = true, ignoreCase = true)
            .performScrollTo()
            .assertExists()
        compose.onNodeWithText(str(R.string.contribution_ambient_skipped)).performScrollTo().assertExists()

        // Revisão: envia e recebe recibo com o batch_id completo; nada em background.
        compose.onNodeWithText(str(R.string.contribution_send)).performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(1, fake.uploads)
        waitText(str(R.string.contribution_sent_ok))
        assertEquals(1, vm.form.contribution.receipts.size)
        assertTrue(vm.form.contribution.recorded.isEmpty())
        val fullBatchId = "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b"
        // Recibo novo destacado no topo; sem duplicar no histórico.
        waitText(str(R.string.contribution_new_receipt_title))
        compose.onNodeWithText(str(R.string.contribution_new_receipt_badge)).assertExists()
        compose.onNodeWithText(str(R.string.contribution_receipt_id, fullBatchId)).performScrollTo().assertExists()
        assertTrue(
            compose.onAllNodes(androidx.compose.ui.test.hasText(str(R.string.contribution_receipts_title)))
                .fetchSemanticsNodes().isEmpty(),
        )
        compose.onNodeWithText(str(R.string.contribution_copy_id)).performScrollTo().performClick()
        compose.waitForIdle()
        val clipboard = targetContext.getSystemService(ClipboardManager::class.java)
        assertEquals(fullBatchId, clipboard?.primaryClip?.getItemAt(0)?.text?.toString())

        // Apaga a contribuição pelo app (diálogo de confirmação).
        compose.onNodeWithText(str(R.string.contribution_receipt_delete)).performScrollTo().performClick()
        compose.waitForIdle()
        waitText(str(R.string.contribution_delete_title))
        compose.onNodeWithText(str(R.string.contribution_delete_confirm)).performClick()
        compose.waitForIdle()
        assertEquals(1, fake.deletes)
        assertTrue(vm.form.contribution.receipts.isEmpty())
        waitText(str(R.string.contribution_delete_ok))
    }

    /** Sem endpoint configurado no build, a linha do hub e a página ficam ocultas. */
    @Test
    fun u22_semEndpointOcultaLinhaEPagina() {
        wakeAndUnlock()
        val fake = FakeContributionBackend().apply { configured = false }
        lateinit var vm: SettingsViewModel
        compose.setContent {
            LumeTheme(reducedMotion = true) {
                Box(Modifier.requiredSize(360.dp, 800.dp)) {
                    vm = remember {
                        SettingsViewModel(
                            backend = PreviewSettingsBackend(AppSettings(baseUrl = "https://litellm.casa.lan", model = "medio"), mode = ListeningMode.OFF),
                            strings = SettingsStrings { id, args -> targetContext.getString(id, *args) },
                            initialPage = SettingsPage.CONTRIBUTE,
                            contributionBackend = fake,
                        )
                    }
                    SettingsContent(
                        viewModel = vm,
                        appearance = AppearanceSettings(),
                        system = SettingsSystemState(),
                        listeningMode = ListeningMode.OFF,
                        listening = false,
                        callbacks = SettingsCallbacks(),
                        onBack = {},
                    )
                }
            }
        }
        compose.waitForIdle()
        assertEquals(SettingsPage.HUB, vm.page)
        val title = str(R.string.settings_page_contribute)
        assertTrue(compose.onAllNodes(hasContentDescription(title, substring = true)).fetchSemanticsNodes().isEmpty())
        compose.waitForIdle()
        assertEquals(SettingsPage.HUB, vm.page)
    }
}
