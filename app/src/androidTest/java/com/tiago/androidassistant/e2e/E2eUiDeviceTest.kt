package com.tiago.androidassistant.e2e

import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.lifecycle.Lifecycle
import com.tiago.androidassistant.AppContainer
import com.tiago.androidassistant.data.ListeningMode
import kotlinx.coroutines.runBlocking
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.tiago.androidassistant.MainActivity
import com.tiago.androidassistant.R
import com.tiago.androidassistant.audio.targetContext
import com.tiago.androidassistant.core.AssistantState
import com.tiago.androidassistant.service.AssistantService
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

/**
 * Tela principal real ([MainActivity], ViewModel, serviço) com Compose UI Test: ligar e parar a escuta
 * em Configurações › Sistema e permissões (issue #95; a principal não tem botão de escuta), o modo
 * "Com o app aberto", mandar
 * texto e ver a resposta do LLM fake na tela, e recriar a Activity (rotação/troca de configuração do
 * sistema) sem perder a escuta. O modo de escuta do usuário é salvo e restaurado. Microfone/TTS fakes e LLM no
 * [FakeLlmServer] via hook debug-only, instalados **antes** de abrir a tela.
 */
@Full
@RunWith(AndroidJUnit4::class)
class E2eUiDeviceTest {

    @get:Rule(order = 0)
    val artifacts = FailureArtifactsRule()

    @get:Rule(order = 1)
    val compose = createEmptyComposeRule()

    private lateinit var harness: E2eHarness
    private var scenario: ActivityScenario<MainActivity>? = null
    private val settings get() = AppContainer.get(targetContext).settingsRepository
    private var modeBefore: ListeningMode? = null

    private fun str(id: Int) = targetContext.getString(id)

    @Before
    fun setUp() {
        grantRuntimePermissions()
        wakeAndUnlock()
        harness = E2eHarness()
        modeBefore = runBlocking { settings.readListeningMode() }
        runBlocking { settings.setListeningMode(ListeningMode.OFF) }
        scenario = ActivityScenario.launch(MainActivity::class.java)
    }

    @After
    fun tearDown() {
        runCatching { AssistantService.stop(targetContext) }
        scenario?.close()
        harness.close()
        modeBefore?.let { runBlocking { settings.setListeningMode(it) } }
    }

    private fun waitText(text: String, timeoutMs: Long = 30_000, substring: Boolean = false) {
        // Com a splash (ADR 0021) a hierarquia do Compose só existe depois do primeiro frame: o
        // "No compose hierarchies found" dos primeiros instantes é espera, não falha.
        compose.waitUntil(timeoutMs) {
            runCatching {
                compose.onAllNodesWithText(text, substring = substring, useUnmergedTree = true).fetchSemanticsNodes().isNotEmpty()
            }.getOrDefault(false)
        }
    }

    /** Principal pronta (depois da splash): o botão de Configurações existe. */
    private fun waitMain() {
        compose.waitUntil(30_000) {
            runCatching {
                compose.onAllNodesWithContentDescription(str(R.string.action_open_settings)).fetchSemanticsNodes().isNotEmpty()
            }.getOrDefault(false)
        }
    }

    /** Abre Configurações › Sistema e permissões a partir da principal. */
    private fun openSystemSettings() {
        compose.onNodeWithContentDescription(str(R.string.action_open_settings)).performClick()
        val system = str(R.string.settings_page_system)
        compose.waitUntil(10_000) {
            compose.onAllNodes(hasContentDescription(system, substring = true)).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNode(hasContentDescription(system, substring = true)).performScrollTo().performClick()
        waitText(str(R.string.settings_listen_title))
    }

    /**
     * U-01: a principal não tem nenhum controle de escuta (issue #95). Em Configurações › Sistema e
     * permissões, "Com o app aberto" liga a escuta ("Ouvindo agora") e "Parar escuta agora" para e
     * deixa o modo em Desligada.
     */
    @Smoke
    @Test
    fun u01_ligarEPararEscutaEmConfiguracoes() {
        waitMain()
        compose.onAllNodesWithText("Iniciar escuta").assertCountEquals(0)
        compose.onAllNodesWithText("Parar escuta", substring = true).assertCountEquals(0)

        openSystemSettings()
        compose.onNodeWithText(str(R.string.settings_listen_app_open)).performScrollTo().performClick()
        harness.awaitState(180_000) { it == AssistantState.Listening }
        assertEquals(ListeningMode.APP_OPEN, runBlocking { settings.readListeningMode() })
        waitText(str(R.string.settings_listen_now))
        compose.onNodeWithText(str(R.string.settings_listen_stop_now)).performScrollTo().performClick()
        harness.awaitState(15_000) { it == AssistantState.Stopped }
        waitText(str(R.string.settings_result_listening_stopped))
        waitText(str(R.string.settings_listen_stopped))
        assertEquals(ListeningMode.OFF, runBlocking { settings.readListeningMode() })
    }

    /**
     * U-14 (issue #95): no modo "Com o app aberto", o Lume começa a ouvir ao voltar para a tela e
     * para ao sair dela (Activity parada), sem mexer no modo.
     */
    @Test
    fun u14_comOAppAbertoOuveAoAbrirEParaAoSair() {
        waitMain()
        runBlocking { settings.setListeningMode(ListeningMode.APP_OPEN) }
        scenario!!.moveToState(Lifecycle.State.CREATED)
        scenario!!.moveToState(Lifecycle.State.RESUMED)
        harness.awaitState(180_000) { it == AssistantState.Listening }
        scenario!!.moveToState(Lifecycle.State.CREATED)
        harness.awaitState(15_000) { it == AssistantState.Stopped }
        assertEquals("o modo continua", ListeningMode.APP_OPEN, runBlocking { settings.readListeningMode() })
    }

    /** U-02: comando digitado vai ao LLM e a resposta aparece na conversa da tela. */
    @Test
    fun u02_textoDigitadoMostraARespostaNaTela() {
        harness.llm.enqueueSse("Resposta ", "na tela.")
        waitMain()
        compose.onNode(hasSetTextAction()).performTextInput("oi assistente")
        compose.onNodeWithContentDescription(str(R.string.assistant_send)).performClick()
        waitText("Resposta na tela.", timeoutMs = 60_000, substring = true)
        waitText("oi assistente", substring = true)
        assertEquals(1, harness.llm.requestCount)
    }

    /** U-03: recriar a Activity (rotação/tema/idioma) com a escuta ligada não para nem reabre o microfone. */
    @Test
    fun u03_recriarActivityMantemAEscuta() {
        waitMain()
        // Escuta ligada pelo modo "Com o app aberto" (a principal não tem botão de escuta).
        runBlocking { settings.setListeningMode(ListeningMode.APP_OPEN) }
        scenario!!.moveToState(Lifecycle.State.CREATED)
        scenario!!.moveToState(Lifecycle.State.RESUMED)
        harness.awaitState(180_000) { it == AssistantState.Listening }
        val opens = harness.mic.opens
        scenario!!.recreate()
        waitText("Tô te esperando", substring = true)
        Thread.sleep(1_000)
        assertEquals(AssistantState.Listening, harness.controller.state.value)
        assertEquals("microfone não reabriu", opens, harness.mic.opens)
    }
}
