package com.tiago.androidassistant.audio.contribution

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

class ContributionScriptTest {
    private val expectedNegatives = listOf(
        "n1_lume" to "lume",
        "n6_olume" to "o lume",
        "n7_eilume" to "ei, lume",
        "n2_volume" to "volume",
        "n8_ovolume" to "o volume",
        "n3_luma" to "oi, Luma",
        "n9_lula" to "oi, Lula",
        "n10_lucas" to "oi, Lucas",
        "n11_luana" to "oi, Luana",
        "n12_ilumina" to "oi, ilumina",
        "n5_ligaluz" to "liga a luz",
        "n13_apagaluz" to "apaga a luz",
        "n4_tudobem" to "oi, tudo bem",
    )
    private val expectedNegativePhraseIds = listOf(
        "lume", "o_lume", "ei_lume", "volume", "o_volume", "oi_luma", "oi_lula",
        "oi_lucas", "oi_luana", "oi_ilumina", "liga_a_luz", "apaga_a_luz", "oi_tudo_bem",
    )

    @Test
    fun `roteiro tem 5 positivos 13 negativas e ambiente opcional na ordem`() {
        assertEquals(19, ContributionScript.steps.size)
        assertEquals(18, ContributionScript.required.size)
        assertEquals(20, ContributionPolicy.MAX_ENTRIES)
        val positives = ContributionScript.steps.filter { it.kind == ClipKind.POSITIVE }
        assertEquals(5, positives.size)
        assertTrue(positives.all { it.phraseId == "oi_lume" && it.phrase == "oi, lume" })
        assertEquals(3, positives.count { it.condition == ClipCondition.NEAR })
        assertEquals(2, positives.count { it.condition == ClipCondition.ONE_METER })
        val negatives = ContributionScript.steps.filter { it.kind == ClipKind.NEGATIVE }
        assertEquals(13, negatives.size)
        assertEquals(expectedNegatives.map { it.second }, negatives.map { it.phrase })
        assertEquals(expectedNegativePhraseIds, negatives.map { it.phraseId })
        assertEquals(expectedNegatives.map { it.first }, negatives.map { it.id })
        assertTrue(negatives.all { it.kind == ClipKind.NEGATIVE && it.condition == ClipCondition.NEAR })
        // "oi, lumi" é positivo e não pode entrar nas negativas.
        assertTrue(negatives.none { it.phrase == "oi, lumi" || it.phraseId == "oi_lumi" })
        assertTrue(positives.all { it.phrase == "oi, lume" })
        assertEquals(
            listOf("p1_near", "p2_near", "p3_near", "p4_meter", "p5_meter") +
                expectedNegatives.map { it.first } + "ambient",
            ContributionScript.steps.map { it.id },
        )
        val ambient = ContributionScript.steps.last()
        assertTrue(ambient.optional)
        assertEquals(ClipKind.AMBIENT, ambient.kind)
        assertEquals(ClipCondition.AMBIENT, ambient.condition)
        assertEquals("ambient", ambient.id)
        assertNull(ContributionScript.byId("nao_existe"))
        assertNotNull(ContributionScript.byId("p1_near"))
        assertEquals(listOf("p1_near", "p2_near", "p3_near", "p4_meter", "p5_meter"), positives.map { it.id })
    }

    @Test
    fun `ids sao unicos e limites de duracao estao no intervalo`() {
        val ids = ContributionScript.steps.map { it.id }
        assertEquals(ids.size, ids.toSet().size)
        val phraseIds = ContributionScript.required.map { it.phraseId }
        assertEquals(14, phraseIds.toSet().size)
        for (spec in ContributionScript.steps) {
            assertTrue(spec.minDurationMs > 0 && spec.minDurationMs < spec.maxDurationMs)
            assertFalse(spec.id.isBlank() || spec.phraseId.isBlank())
        }
        assertEquals(300, ContributionScript.byId("p1_near")!!.minDurationMs)
        assertEquals(5_000, ContributionScript.byId("p1_near")!!.maxDurationMs)
        assertEquals(2_500, ContributionScript.ambient.minDurationMs)
        assertEquals(3_500, ContributionScript.ambient.maxDurationMs)
    }

    @Test
    fun `defaults centralizados sao CC0 e audio bruto privado`() {
        assertEquals("CC0-1.0", ContributionPolicy.LICENSE)
        assertEquals("private", ContributionPolicy.RAW_AUDIO)
        assertEquals("piloto-2026-12-31-v4", ContributionPolicy.CONSENT_VERSION)
        assertEquals(16_000, ContributionPolicy.SAMPLE_RATE_HZ)
        assertEquals(8 * 1024 * 1024, ContributionPolicy.MAX_ZIP_BYTES)
    }

    private fun repoRoot(): File {
        val cwd = File(System.getProperty("user.dir")!!)
        return listOf(cwd, cwd.parentFile, cwd.parentFile?.parentFile)
            .filterNotNull()
            .firstOrNull { File(it, "app/src/main/res/values/strings_contribution.xml").isFile }
            ?: error("não encontrei strings_contribution.xml a partir de $cwd")
    }

    @Test
    fun `textos do app citam as contagens e frases do roteiro`() {
        val xml = File(repoRoot(), "app/src/main/res/values/strings_contribution.xml").readText()
        assertTrue(xml.contains("Pronto para gravar 5 “oi, Lume” e 13 frases"))
        assertTrue(xml.contains("5 falas de “oi, Lume”"))
        assertTrue(xml.contains("13 frases parecidas"))
        assertTrue(xml.contains("os 18 clipes obrigatórios (5 “oi, Lume” e 13 frases parecidas)"))
        assertTrue(xml.contains("versão 1.6"))
        assertTrue(xml.contains("us-east1 (Estados Unidos)"))
        assertFalse(xml.contains("southamerica-east1"))
        assertFalse(xml.contains("versão 1.5"))
        assertTrue(xml.contains("Leva cerca de 1–2 min"))
        assertFalse(xml.contains("10 clipes"))
        assertFalse(xml.contains("5 frases parecidas"))
        assertFalse(xml.contains("versão 1.4"))
        assertFalse(xml.contains("30–45"))
        for (spec in ContributionScript.steps.filter { it.kind == ClipKind.NEGATIVE }) {
            assertTrue("frase negativa ausente no consentimento: ${spec.phrase}", xml.contains(spec.phrase!!))
        }
    }

    @Test
    fun `backend valida os mesmos ids e phrase ids do app`() {
        val validate = File(repoRoot(), "tools/voice-pilot-firebase/functions/validate.py").readText()
        assertTrue(validate.contains("MAX_ENTRIES = 20"))
        assertTrue(validate.contains("CONSENT_VERSION = \"piloto-2026-12-31-v4\""))
        val ids = Regex("\"id\": \"([a-z0-9_]+)\"").findAll(validate).map { it.groupValues[1] }.toList()
        assertEquals(ContributionScript.steps.map { it.id }, ids)
        for (spec in ContributionScript.required) {
            assertTrue("phrase_id ausente no PHRASE_TEXT: ${spec.phraseId}", validate.contains("\"${spec.phraseId}\":"))
            assertTrue("phrase_id ausente em CLIP_SPECS: ${spec.phraseId}", validate.contains("\"phrase_id\": \"${spec.phraseId}\""))
        }
        assertFalse(validate.contains("oi_lumi"))
    }
}
