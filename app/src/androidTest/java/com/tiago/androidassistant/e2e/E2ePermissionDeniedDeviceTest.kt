package com.tiago.androidassistant.e2e

import android.Manifest
import android.content.pm.PackageManager
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performScrollTo
import com.tiago.androidassistant.AppContainer
import kotlinx.coroutines.runBlocking
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import com.tiago.androidassistant.MainActivity
import com.tiago.androidassistant.R
import com.tiago.androidassistant.audio.targetContext
import com.tiago.androidassistant.core.AssistantState
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.regex.Pattern

/**
 * U-04: microfone **negado** no diálogo do sistema (UiAutomator) ao escolher o modo de escuta
 * "Sempre" em Configurações › Sistema e permissões (a principal não tem botão de escuta, #95): a
 * área de resultado avisa e oferece abrir os ajustes, o modo não muda e nada sobe. Revogar a permissão mata o processo do app (e o do teste), então
 * este teste só roda num passe próprio com a permissão já revogada antes de o processo subir:
 *
 * ```
 * adb shell pm revoke com.tiago.lume android.permission.RECORD_AUDIO
 * adb shell am instrument -w -e permissionDenied true \
 *   -e class com.tiago.androidassistant.e2e.E2ePermissionDeniedDeviceTest \
 *   com.tiago.lume.test/androidx.test.runner.AndroidJUnitRunner
 * ```
 * (`.github/scripts/run-instrumented.sh` faz isso no smoke). No passe normal é pulado.
 */
@Smoke
@RunWith(AndroidJUnit4::class)
class E2ePermissionDeniedDeviceTest {

    @get:Rule(order = 0)
    val artifacts = FailureArtifactsRule()

    @get:Rule(order = 1)
    val compose = createEmptyComposeRule()

    private var harness: E2eHarness? = null
    private var scenario: ActivityScenario<MainActivity>? = null

    @After
    fun tearDown() {
        scenario?.close()
        harness?.close()
    }

    @Test
    fun u04_microfoneNegadoAvisaEOfereceAjustes() {
        assumeTrue("só no passe com -e permissionDenied true", instrumentationArgs.getString("permissionDenied") == "true")
        assumeTrue(
            "rode com RECORD_AUDIO revogada antes (pm revoke)",
            targetContext.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED,
        )
        wakeAndUnlock()
        val h = E2eHarness().also { harness = it }
        scenario = ActivityScenario.launch(MainActivity::class.java)
        val settings = AppContainer.get(targetContext).settingsRepository
        val modeBefore = runBlocking { settings.readListeningMode() }
        val gear = targetContext.getString(R.string.action_open_settings)
        // A hierarquia do Compose só existe depois da splash (ADR 0021) e pode sumir
        // temporariamente enquanto outra janela (permission controller) está em primeiro plano.
        waitForCompose(30_000) { compose.onAllNodesWithContentDescription(gear).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithContentDescription(gear).performClick()
        val system = targetContext.getString(R.string.settings_page_system)
        waitForCompose(10_000) { compose.onAllNodes(hasContentDescription(system, substring = true)).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasContentDescription(system, substring = true)).performScrollTo().performClick()
        val always = targetContext.getString(R.string.settings_listen_always)
        waitForCompose(10_000) { compose.onAllNodesWithText(always).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText(always).performScrollTo().performClick()

        // Diálogo do sistema (permissioncontroller no Android 10+, packageinstaller antes).
        val device = UiDevice.getInstance(InstrumentationRegistry.getInstrumentation())
        val denyButton = By.res(Pattern.compile(".*:id/permission_deny_button"))
        val deny = device.wait(Until.findObject(denyButton), 15_000)
        assertNotNull("diálogo de permissão não apareceu", deny)
        deny.click()
        // Espera a janela do permission controller fechar antes de voltar a ler a hierarquia do app.
        device.wait(Until.gone(denyButton), 5_000)

        val denied = targetContext.getString(R.string.settings_result_mic_denied)
        waitForCompose(15_000) { compose.onAllNodesWithText(denied, substring = true).fetchSemanticsNodes().isNotEmpty() }
        compose.onNodeWithText(targetContext.getString(R.string.settings_result_open_settings)).assertExists()
        assertEquals("o modo não muda sem microfone", modeBefore, runBlocking { settings.readListeningMode() })
        assertEquals("escuta não começa sem microfone", AssistantState.Stopped, h.controller.state.value)
        assertEquals(0, h.mic.opens)
        e2eLog("U-04: aviso de permissão negada exibido")
    }

    /**
     * O `waitUntil` não captura exceções do lambda; durante a troca de foco com o permission
     * controller o Compose pode não ter hierarquia por alguns instantes. "No compose hierarchies
     * found" aqui é espera, não falha (o app não crashou).
     */
    private fun waitForCompose(timeoutMs: Long, condition: () -> Boolean) {
        compose.waitUntil(timeoutMs) {
            runCatching(condition).getOrDefault(false)
        }
    }

    private fun androidx.compose.ui.test.SemanticsNodeInteraction.assertExists() = assertExists()
}
