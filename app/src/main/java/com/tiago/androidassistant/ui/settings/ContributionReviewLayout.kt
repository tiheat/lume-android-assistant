package com.tiago.androidassistant.ui.settings

import com.tiago.androidassistant.audio.contribution.ClipCondition
import com.tiago.androidassistant.audio.contribution.ClipKind
import com.tiago.androidassistant.audio.contribution.ContributionClipSpec
import com.tiago.androidassistant.audio.contribution.ContributionScript

/** Seções da revisão final (agrupadas por tipo, na mesma ordem da sessão). */
enum class ContributionReviewSectionKey { POSITIVE_NEAR, POSITIVE_ONE_METER, NEGATIVES, AMBIENT }

/** Famílias fonéticas das 13 negativas hard-negative (ADR 0035 §4/§7). */
enum class ContributionReviewFamily { LUME, VOLUME, NAMES, ILUMINA, LUZ, TUDO_BEM }

/** Item da revisão: [number] é 1–18 para os clipes obrigatórios e `null` para o ambiente opcional. */
data class ContributionReviewItem(
    val spec: ContributionClipSpec,
    val number: Int?,
)

data class ContributionReviewFamilyGroup(
    val family: ContributionReviewFamily,
    val items: List<ContributionReviewItem>,
)

data class ContributionReviewSection(
    val key: ContributionReviewSectionKey,
    val items: List<ContributionReviewItem> = emptyList(),
    val families: List<ContributionReviewFamilyGroup> = emptyList(),
)

/**
 * Agrupamento e numeração da revisão final da contribuição (issue #75, issue #121):
 * positivos perto (1–3), positivos a ~1 m (4–5), 13 negativas por família fonética (6–18) e o
 * ambiente opcional por último, **fora** da contagem 1–18 (sem número, como "Ambiente (opcional)"
 * no passo). A numeração de cada clipe é a mesma de "Clipe N de 18" durante a gravação/audição.
 */
object ContributionReviewLayout {
    private val familyPhraseIds: List<Pair<ContributionReviewFamily, List<String>>> = listOf(
        ContributionReviewFamily.LUME to listOf("lume", "o_lume", "ei_lume"),
        ContributionReviewFamily.VOLUME to listOf("volume", "o_volume"),
        ContributionReviewFamily.NAMES to listOf("oi_luma", "oi_lula", "oi_lucas", "oi_luana"),
        ContributionReviewFamily.ILUMINA to listOf("oi_ilumina"),
        ContributionReviewFamily.LUZ to listOf("liga_a_luz", "apaga_a_luz"),
        ContributionReviewFamily.TUDO_BEM to listOf("oi_tudo_bem"),
    )

    fun numberFor(spec: ContributionClipSpec): Int? {
        if (spec.optional) return null
        val index = ContributionScript.required.indexOfFirst { it.id == spec.id }
        return if (index >= 0) index + 1 else null
    }

    val sections: List<ContributionReviewSection> = buildList {
        val positives = ContributionScript.required.filter { it.kind == ClipKind.POSITIVE }
        add(
            ContributionReviewSection(
                key = ContributionReviewSectionKey.POSITIVE_NEAR,
                items = positives.filter { it.condition == ClipCondition.NEAR }.map(::item),
            ),
        )
        add(
            ContributionReviewSection(
                key = ContributionReviewSectionKey.POSITIVE_ONE_METER,
                items = positives.filter { it.condition == ClipCondition.ONE_METER }.map(::item),
            ),
        )
        val negatives = ContributionScript.required.filter { it.kind == ClipKind.NEGATIVE }
        add(
            ContributionReviewSection(
                key = ContributionReviewSectionKey.NEGATIVES,
                families = familyPhraseIds.map { (family, phraseIds) ->
                    ContributionReviewFamilyGroup(
                        family = family,
                        items = phraseIds.map { phraseId -> item(negatives.first { it.phraseId == phraseId }) },
                    )
                },
            ),
        )
        add(
            ContributionReviewSection(
                key = ContributionReviewSectionKey.AMBIENT,
                items = listOf(item(ContributionScript.ambient)),
            ),
        )
    }

    /** Todos os itens na ordem exibida: os 18 clipes numerados e o ambiente opcional por último. */
    val items: List<ContributionReviewItem> get() = sections.flatMap { section ->
        section.items + section.families.flatMap { it.items }
    }

    private fun item(spec: ContributionClipSpec): ContributionReviewItem = ContributionReviewItem(spec, numberFor(spec))
}
