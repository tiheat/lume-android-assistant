package com.tiago.androidassistant.audio.contribution

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ContributionScriptTest {
    @Test
    fun `roteiro tem 5 positivos 5 negativas e ambiente opcional na ordem`() {
        assertEquals(11, ContributionScript.steps.size)
        assertEquals(10, ContributionScript.required.size)
        val positives = ContributionScript.steps.filter { it.kind == ClipKind.POSITIVE }
        assertEquals(5, positives.size)
        assertTrue(positives.all { it.phraseId == "oi_lume" && it.phrase == "oi, lume" })
        assertEquals(3, positives.count { it.condition == ClipCondition.NEAR })
        assertEquals(2, positives.count { it.condition == ClipCondition.ONE_METER })
        val negatives = ContributionScript.steps.filter { it.kind == ClipKind.NEGATIVE }
        assertEquals(
            listOf("lume", "volume", "oi, Luma", "oi, tudo bem", "liga a luz"),
            negatives.map { it.phrase },
        )
        assertEquals(
            listOf("lume", "volume", "oi_luma", "oi_tudo_bem", "liga_a_luz"),
            negatives.map { it.phraseId },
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
        assertEquals("piloto-2026-12-26-v1", ContributionPolicy.CONSENT_VERSION)
        assertEquals(16_000, ContributionPolicy.SAMPLE_RATE_HZ)
        assertEquals(8 * 1024 * 1024, ContributionPolicy.MAX_ZIP_BYTES)
    }
}
