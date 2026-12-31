package com.tiago.androidassistant.ui.settings

import com.tiago.androidassistant.audio.contribution.ContributionScript
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ContributionReviewLayoutTest {
    @Test
    fun `revisao agrupa os 18 clipes por tipo e numeracao acompanha o passo`() {
        val sections = ContributionReviewLayout.sections
        assertEquals(
            listOf(
                ContributionReviewSectionKey.POSITIVE_NEAR,
                ContributionReviewSectionKey.POSITIVE_ONE_METER,
                ContributionReviewSectionKey.NEGATIVES,
                ContributionReviewSectionKey.AMBIENT,
            ),
            sections.map { it.key },
        )

        val near = sections.first { it.key == ContributionReviewSectionKey.POSITIVE_NEAR }.items
        assertEquals(listOf("p1_near", "p2_near", "p3_near"), near.map { it.spec.id })
        assertEquals(listOf(1, 2, 3), near.map { it.number })

        val meter = sections.first { it.key == ContributionReviewSectionKey.POSITIVE_ONE_METER }.items
        assertEquals(listOf("p4_meter", "p5_meter"), meter.map { it.spec.id })
        assertEquals(listOf(4, 5), meter.map { it.number })

        val negatives = sections.first { it.key == ContributionReviewSectionKey.NEGATIVES }.families
        assertEquals(
            listOf(
                ContributionReviewFamily.LUME,
                ContributionReviewFamily.VOLUME,
                ContributionReviewFamily.NAMES,
                ContributionReviewFamily.ILUMINA,
                ContributionReviewFamily.LUZ,
                ContributionReviewFamily.TUDO_BEM,
            ),
            negatives.map { it.family },
        )
        assertEquals(
            listOf("lume", "o lume", "ei, lume"),
            negatives.first { it.family == ContributionReviewFamily.LUME }.items.map { it.spec.phrase },
        )
        assertEquals(13, negatives.sumOf { it.items.size })
        assertEquals(listOf(6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18), negatives.flatMap { it.items }.map { it.number })

        val all = ContributionReviewLayout.items
        assertEquals(19, all.size)
        assertEquals(ContributionScript.steps.map { it.id }, all.map { it.spec.id })
        // A ordem exibida é a mesma do roteiro (e do "Clipe N de 18" no passo).
        assertEquals((1..18).toList(), all.filterNot { it.spec.optional }.map { it.number })
        for ((index, item) in all.filterNot { it.spec.optional }.withIndex()) {
            assertEquals(index + 1, ContributionReviewLayout.numberFor(item.spec))
            // stepIndex+1 do passo (ContributionScript.steps) coincide com a numeração da revisão.
            assertEquals(index + 1, ContributionScript.steps.indexOfFirst { it.id == item.spec.id } + 1)
        }
    }

    @Test
    fun `ambiente opcional fica em secao propria sem entrar na contagem 1 a 18`() {
        val ambientSection = ContributionReviewLayout.sections.last()
        assertEquals(ContributionReviewSectionKey.AMBIENT, ambientSection.key)
        assertEquals(1, ambientSection.items.size)
        val ambient = ambientSection.items.single()
        assertEquals("ambient", ambient.spec.id)
        assertTrue(ambient.spec.optional)
        assertNull(ambient.number)
        assertNull(ContributionReviewLayout.numberFor(ContributionScript.ambient))

        val required = ContributionReviewLayout.items.filterNot { it.spec.optional }
        assertEquals(18, required.size)
        assertTrue(required.none { it.spec.id == "ambient" })
        val numbered = ContributionReviewLayout.items.mapNotNull { it.number }
        assertEquals((1..18).toList(), numbered)
    }
}
