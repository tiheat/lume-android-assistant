package com.tiago.androidassistant.ui.settings

import android.content.ClipData
import android.content.ClipDescription
import android.content.ClipboardManager
import android.content.Context
import android.os.Build
import android.os.PersistableBundle
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import com.tiago.androidassistant.R
import com.tiago.androidassistant.audio.contribution.ClipCondition
import com.tiago.androidassistant.audio.contribution.ClipKind
import com.tiago.androidassistant.audio.contribution.ClipRejectReason
import com.tiago.androidassistant.audio.contribution.ContributionClipSpec
import com.tiago.androidassistant.audio.contribution.ContributionPolicy
import com.tiago.androidassistant.audio.contribution.ContributionReceipt
import com.tiago.androidassistant.audio.contribution.ContributionScript
import com.tiago.androidassistant.audio.contribution.RecordedClip
import com.tiago.androidassistant.ui.designsystem.AppTheme
import com.tiago.androidassistant.ui.designsystem.LumeBadge
import com.tiago.androidassistant.ui.designsystem.LumeButton
import com.tiago.androidassistant.ui.designsystem.LumeButtonVariant
import com.tiago.androidassistant.ui.designsystem.LumeCard
import com.tiago.androidassistant.ui.designsystem.LumeConfirmDialog
import com.tiago.androidassistant.ui.designsystem.LumeDivider
import com.tiago.androidassistant.ui.designsystem.LumeIconTile
import com.tiago.androidassistant.ui.designsystem.LumeIcons
import com.tiago.androidassistant.ui.designsystem.LumeNotice
import com.tiago.androidassistant.ui.designsystem.LumeProgressBar
import com.tiago.androidassistant.ui.designsystem.LumeRichText
import com.tiago.androidassistant.ui.designsystem.LumeSectionLabel
import com.tiago.androidassistant.ui.designsystem.LumeSettingsSection
import com.tiago.androidassistant.ui.designsystem.LumeSwitchRow
import com.tiago.androidassistant.ui.designsystem.LumeText
import com.tiago.androidassistant.ui.designsystem.LumeTextAction
import com.tiago.androidassistant.ui.designsystem.LumeTone
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/**
 * Página "Ajude a melhorar o 'oi, lume'" (issue #75, ADR 0035): opt-in desligado por padrão,
 * consentimento versionado, sessão guiada, revisão/ouvir/regravar/apagar, envio em primeiro plano
 * e recibos com exclusão por lote. Não há envio automático nem em segundo plano.
 */
@Composable
fun VoiceContributionPage(
    state: ContributionFormState,
    vm: SettingsViewModel,
    onRequestMicPermission: () -> Unit,
    onOpenUrl: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    // Modo foco: com a sessão em andamento (gravar, revisar, enviar) só o passo atual aparece, para
    // instrução, botão e aviso de rejeição caberem na primeira tela. Opt-in, privacidade e recibos
    // voltam ao terminar ou descartar a sessão.
    val inSession = state.optIn && state.consentCurrent && state.phase != ContributionPhase.IDLE
    Column(modifier, verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.section)) {
        if (!inSession) {
            state.highlightedReceipt?.let { receipt -> NewReceiptCard(receipt, vm) }
            OptInCard(state, vm)
        }

        if (state.optIn && !state.consentCurrent) {
            ConsentCard(onAccept = vm::acceptContributionConsent, onOpenUrl = onOpenUrl)
        }

        if (state.optIn && state.consentCurrent) {
            when (state.phase) {
                ContributionPhase.IDLE -> {
                    WifiCard(state, vm)
                    SessionIntro(state, vm)
                }
                ContributionPhase.CAPTURE -> CaptureStep(state, vm, onRequestMicPermission)
                ContributionPhase.REVIEW_CLIP -> ReviewClip(state, vm)
                ContributionPhase.REVIEW_ALL -> {
                    ReviewAll(state, vm)
                    WifiCard(state, vm)
                }
                ContributionPhase.UPLOADING -> Uploading(state, vm)
            }
        }

        if (!inSession && state.historyReceipts.isNotEmpty()) {
            Receipts(state, vm)
        }
    }

    if (state.confirmCancelSession) {
        LumeConfirmDialog(
            title = stringResource(R.string.contribution_cancel_session_title),
            body = stringResource(R.string.contribution_cancel_session_body),
            onDismiss = vm::dismissContributionCancel,
        ) {
            LumeButton(stringResource(R.string.contribution_cancel_confirm), vm::confirmContributionCancel, variant = LumeButtonVariant.DANGER, modifier = Modifier.fillMaxWidth())
            LumeButton(stringResource(R.string.contribution_cancel_keep), vm::dismissContributionCancel, variant = LumeButtonVariant.MUTE, modifier = Modifier.fillMaxWidth())
        }
    }
    if (state.confirmMobileUpload) {
        LumeConfirmDialog(
            title = stringResource(R.string.contribution_mobile_title),
            body = stringResource(R.string.contribution_mobile_body),
            onDismiss = vm::dismissContributionMobileUpload,
        ) {
            LumeButton(stringResource(R.string.contribution_mobile_confirm), vm::confirmContributionMobileUpload, modifier = Modifier.fillMaxWidth())
            LumeButton(stringResource(R.string.contribution_delete_cancel), vm::dismissContributionMobileUpload, variant = LumeButtonVariant.MUTE, modifier = Modifier.fillMaxWidth())
        }
    }
    state.confirmDeleteReceipt?.let { receipt ->
        LumeConfirmDialog(
            title = stringResource(R.string.contribution_delete_title),
            body = stringResource(R.string.contribution_delete_body),
            onDismiss = vm::dismissDeleteContributionReceipt,
        ) {
            LumeButton(stringResource(R.string.contribution_delete_confirm), vm::confirmDeleteContributionReceipt, variant = LumeButtonVariant.DANGER, modifier = Modifier.fillMaxWidth())
            LumeButton(stringResource(R.string.contribution_delete_cancel), vm::dismissDeleteContributionReceipt, variant = LumeButtonVariant.MUTE, modifier = Modifier.fillMaxWidth())
        }
    }
}

@Composable
private fun OptInCard(state: ContributionFormState, vm: SettingsViewModel) {
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            LumeText(stringResource(R.string.contribution_title), AppTheme.typography.titleMedium, modifier = Modifier.semantics { heading() })
            LumeText(stringResource(R.string.contribution_intro), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            LumeSwitchRow(
                title = stringResource(R.string.contribution_opt_in_title),
                description = stringResource(R.string.contribution_opt_in_desc),
                checked = state.optIn,
                onCheckedChange = vm::setContributionOptIn,
                icon = LumeIcons.Sparkle,
                tone = LumeTone.SECONDARY,
            )
            LumeText(stringResource(R.string.contribution_privacy_note), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
        }
    }
}

@Composable
private fun WifiCard(state: ContributionFormState, vm: SettingsViewModel) {
    LumeCard {
        LumeSwitchRow(
            title = stringResource(R.string.contribution_wifi_title),
            description = stringResource(R.string.contribution_wifi_desc),
            checked = state.wifiOnly,
            onCheckedChange = vm::setContributionWifiOnly,
            icon = LumeIcons.Link,
            tone = LumeTone.SECONDARY,
        )
    }
}

@Composable
private fun ConsentCard(onAccept: () -> Unit, onOpenUrl: (String) -> Unit) {
    var checked by rememberSaveable(ContributionPolicy.CONSENT_VERSION) { mutableStateOf(false) }
    val privacyUrl = stringResource(R.string.settings_about_privacy_url)
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            LumeText(
                stringResource(R.string.contribution_consent_title),
                AppTheme.typography.titleMedium,
                modifier = Modifier.semantics { heading() },
            )
            LumeText(
                stringResource(R.string.contribution_consent_version, ContributionPolicy.CONSENT_VERSION),
                AppTheme.typography.bodySmall,
                color = AppTheme.colors.muted,
            )
            LumeRichText(
                text = stringResource(R.string.contribution_consent_body, ContributionPolicy.CONSENT_VERSION, ContributionPolicy.LICENSE),
                style = AppTheme.typography.bodySmall,
            )
            LumeText(
                stringResource(R.string.contribution_consent_license, ContributionPolicy.LICENSE),
                AppTheme.typography.bodySmall,
                color = AppTheme.colors.muted,
            )
            LumeTextAction(
                stringResource(R.string.contribution_privacy_policy_action),
                { onOpenUrl(privacyUrl) },
                color = AppTheme.colors.primary,
            )
            LumeSwitchRow(
                title = stringResource(R.string.contribution_consent_checkbox_title),
                description = stringResource(R.string.contribution_consent_checkbox_desc),
                checked = checked,
                onCheckedChange = { checked = it },
                icon = LumeIcons.Check,
                tone = LumeTone.SECONDARY,
            )
            LumeButton(
                stringResource(R.string.contribution_consent_accept),
                onAccept,
                enabled = checked,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

@Composable
private fun SessionIntro(state: ContributionFormState, vm: SettingsViewModel) {
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            LumeText(stringResource(R.string.contribution_session_intro), AppTheme.typography.bodyMedium, color = AppTheme.colors.onBackground)
            LumeText(stringResource(R.string.contribution_safety_note), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            LumeButton(
                stringResource(R.string.contribution_start),
                vm::startContributionSession,
                enabled = state.configured,
                icon = LumeIcons.Mic,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

/**
 * "Clipe N de 18" (ou "Ambiente (opcional)") + barra de progresso da sessão: o mesmo rótulo ao
 * gravar e ao revisar o clipe; o percentual fica visível e no `contentDescription` da barra.
 */
@Composable
private fun StepProgress(spec: ContributionClipSpec, state: ContributionFormState) {
    val percent = state.sessionProgressPercent
    val progressDescription = stringResource(R.string.contribution_session_progress_cd, percent)
    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LumeText(
                stringResource(
                    if (spec.optional) R.string.contribution_step_progress_optional else R.string.contribution_step_progress,
                    state.stepIndex + 1,
                    ContributionScript.required.size,
                ),
                AppTheme.typography.labelMedium,
                color = AppTheme.colors.muted,
                modifier = Modifier.weight(1f),
            )
            LumeText(
                stringResource(R.string.contribution_progress_percent, percent),
                AppTheme.typography.labelMedium,
                color = AppTheme.colors.muted,
            )
        }
        LumeProgressBar(
            progress = state.sessionProgress,
            modifier = Modifier.semantics { contentDescription = progressDescription },
        )
    }
}

/** Progresso geral da sessão na revisão final e no envio (18 clipes obrigatórios). */
@Composable
private fun SessionProgressSummary(state: ContributionFormState) {
    val percent = state.sessionProgressPercent
    val progressDescription = stringResource(R.string.contribution_session_progress_cd, percent)
    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LumeText(
                stringResource(
                    R.string.contribution_session_progress_count,
                    state.requiredRecordedCount,
                    ContributionScript.required.size,
                ),
                AppTheme.typography.labelMedium,
                color = AppTheme.colors.muted,
                modifier = Modifier.weight(1f),
            )
            LumeText(
                stringResource(R.string.contribution_progress_percent, percent),
                AppTheme.typography.labelMedium,
                color = AppTheme.colors.muted,
            )
        }
        LumeProgressBar(
            progress = state.sessionProgress,
            modifier = Modifier.semantics { contentDescription = progressDescription },
        )
    }
}

@Composable
private fun CaptureStep(state: ContributionFormState, vm: SettingsViewModel, onRequestMicPermission: () -> Unit) {
    val spec = state.currentSpec ?: return
    val levelPercent = ((if (state.recording) state.recordingLevel else 0f) * 100).toInt().coerceIn(0, 100)
    val levelDescription = stringResource(R.string.contribution_level_cd, levelPercent)
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            StepProgress(spec, state)
            LumeText(
                clipPrompt(spec),
                AppTheme.typography.titleMedium,
                color = AppTheme.colors.onBackground,
                modifier = Modifier.semantics { heading() },
            )
            if (spec.kind == ClipKind.NEGATIVE) {
                LumeText(stringResource(R.string.contribution_prompt_negative_hint), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            }
            if (spec.optional) {
                LumeText(stringResource(R.string.contribution_prompt_ambient_hint), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            }
            LumeText(stringResource(R.string.contribution_safety_note), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            LumeText(
                if (state.recording) stringResource(R.string.contribution_recording) else stringResource(R.string.contribution_level),
                AppTheme.typography.bodySmall,
                color = AppTheme.colors.muted,
            )
            LumeProgressBar(
                progress = if (state.recording) state.recordingLevel else 0f,
                modifier = Modifier.semantics { contentDescription = levelDescription },
            )
            if (state.recording) {
                LumeButton(
                    stringResource(R.string.contribution_stop),
                    vm::stopContributionRecording,
                    icon = LumeIcons.Stop,
                    variant = LumeButtonVariant.SOFT,
                    modifier = Modifier.fillMaxWidth(),
                )
            } else {
                LumeButton(
                    stringResource(R.string.contribution_record),
                    { if (vm.hasContributionMicPermission()) vm.startContributionRecording() else onRequestMicPermission() },
                    icon = LumeIcons.Mic,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (state.rejection.isNotEmpty()) {
                LumeNotice(
                    title = stringResource(R.string.contribution_rejected_title),
                    text = rejectionText(state.rejection),
                    tone = LumeTone.ERROR,
                    modifier = Modifier.semantics(mergeDescendants = true) {
                        liveRegion = LiveRegionMode.Assertive
                        heading()
                    },
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs), verticalAlignment = Alignment.CenterVertically) {
                if (spec.optional) {
                    LumeTextAction(stringResource(R.string.contribution_skip_ambient), vm::skipContributionAmbient)
                }
                LumeTextAction(stringResource(R.string.contribution_cancel_session), vm::requestContributionCancel, color = AppTheme.colors.error)
            }
        }
    }
}

@Composable
private fun ReviewClip(state: ContributionFormState, vm: SettingsViewModel) {
    val pending = state.pendingClip ?: return
    val id = pending.spec.id
    val playing = state.playingId == id
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            StepProgress(pending.spec, state)
            LumeText(
                stringResource(R.string.contribution_review_clip_title),
                AppTheme.typography.titleMedium,
                modifier = Modifier.semantics { heading() },
            )
            LumeText(clipLabel(pending.spec), AppTheme.typography.bodyMedium, color = AppTheme.colors.onBackground)
            LumeText(
                stringResource(R.string.contribution_clip_ready, secondsOf(pending.stats.durationMs)),
                AppTheme.typography.bodySmall,
                color = AppTheme.colors.muted,
            )
            LumeButton(
                stringResource(if (playing) R.string.contribution_stop_listening else R.string.contribution_listen),
                { vm.playContributionClip(id) },
                variant = LumeButtonVariant.SOFT,
                icon = if (playing) LumeIcons.Stop else LumeIcons.Headphones,
                compact = true,
                modifier = Modifier.fillMaxWidth(),
            )
            LumeButton(
                stringResource(R.string.contribution_use),
                vm::useContributionClip,
                icon = LumeIcons.Check,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs), verticalAlignment = Alignment.CenterVertically) {
                LumeTextAction(stringResource(R.string.contribution_retake), vm::retakeContributionClip)
                if (pending.spec.optional) {
                    LumeTextAction(stringResource(R.string.contribution_skip), vm::skipContributionAmbient)
                }
            }
            LumeTextAction(stringResource(R.string.contribution_cancel_session), vm::requestContributionCancel, color = AppTheme.colors.error)
        }
    }
}

@Composable
private fun ReviewAll(state: ContributionFormState, vm: SettingsViewModel) {
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            LumeText(stringResource(R.string.contribution_review_title), AppTheme.typography.titleMedium, modifier = Modifier.semantics { heading() })
            SessionProgressSummary(state)
            LumeText(stringResource(R.string.contribution_review_hint), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
            ContributionReviewLayout.sections.forEach { section -> ReviewSection(section, state, vm) }
            LumeDivider()
            LumeButton(
                stringResource(R.string.contribution_send),
                vm::requestContributionSend,
                enabled = state.canSend,
                icon = LumeIcons.Send,
                modifier = Modifier.fillMaxWidth(),
            )
            LumeTextAction(stringResource(R.string.contribution_discard), vm::requestContributionCancel, color = AppTheme.colors.error)
        }
    }
}

/** Grupo da revisão final: positivos (perto / ~1 m), negativas por família e ambiente opcional. */
@Composable
private fun ReviewSection(section: ContributionReviewSection, state: ContributionFormState, vm: SettingsViewModel) {
    when (section.key) {
        ContributionReviewSectionKey.POSITIVE_NEAR -> {
            LumeDivider()
            ReviewGroup(stringResource(R.string.contribution_review_group_positive_near), section.items, state, vm)
        }
        ContributionReviewSectionKey.POSITIVE_ONE_METER -> {
            LumeDivider()
            ReviewGroup(stringResource(R.string.contribution_review_group_positive_meter), section.items, state, vm)
        }
        ContributionReviewSectionKey.NEGATIVES -> {
            LumeDivider()
            LumeSectionLabel(stringResource(R.string.contribution_review_group_negatives))
            Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
                section.families.forEach { family ->
                    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs)) {
                        LumeText(
                            reviewFamilyTitle(family.family),
                            AppTheme.typography.labelMedium,
                            color = AppTheme.colors.muted,
                        )
                        family.items.forEachIndexed { index, item ->
                            if (index > 0) LumeDivider()
                            ReviewItem(item, state, vm)
                        }
                    }
                }
            }
        }
        ContributionReviewSectionKey.AMBIENT -> {
            LumeDivider()
            LumeSectionLabel(stringResource(R.string.contribution_review_group_ambient))
            val item = section.items.firstOrNull() ?: return
            val clip = state.recorded[item.spec.id]
            if (clip != null) {
                ReviewItem(item, state, vm, clip = clip)
            } else if (state.ambientSkipped) {
                LumeText(stringResource(R.string.contribution_ambient_skipped), AppTheme.typography.bodySmall, color = AppTheme.colors.muted)
                LumeTextAction(
                    stringResource(R.string.contribution_add_ambient),
                    { vm.retakeContributionClipById(item.spec.id) },
                )
            }
        }
    }
}

@Composable
private fun ReviewGroup(title: String, items: List<ContributionReviewItem>, state: ContributionFormState, vm: SettingsViewModel) {
    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs)) {
        LumeSectionLabel(title)
        items.forEachIndexed { index, item ->
            if (index > 0) LumeDivider()
            ReviewItem(item, state, vm)
        }
    }
}

@Composable
private fun ReviewItem(item: ContributionReviewItem, state: ContributionFormState, vm: SettingsViewModel, clip: RecordedClip? = null) {
    val recorded = clip ?: state.recorded[item.spec.id] ?: return
    val id = recorded.spec.id
    val playing = state.playingId == id
    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs)) {
        LumeText(
            if (item.number != null) {
                stringResource(R.string.contribution_review_clip_item, item.number, clipLabel(recorded.spec))
            } else {
                clipLabel(recorded.spec)
            },
            AppTheme.typography.bodyMedium,
            color = AppTheme.colors.onBackground,
        )
        LumeText(
            stringResource(R.string.contribution_clip_ready, secondsOf(recorded.stats.durationMs)),
            AppTheme.typography.bodySmall,
            color = AppTheme.colors.muted,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs), verticalAlignment = Alignment.CenterVertically) {
            LumeTextAction(
                stringResource(if (playing) R.string.contribution_stop_listening else R.string.contribution_listen),
                { vm.playContributionClip(id) },
            )
            LumeTextAction(stringResource(R.string.contribution_retake), { vm.retakeContributionClipById(id) })
            if (recorded.spec.optional) {
                LumeTextAction(stringResource(R.string.contribution_delete), vm::skipContributionAmbient, color = AppTheme.colors.error)
            }
        }
    }
}

@Composable
private fun reviewFamilyTitle(family: ContributionReviewFamily): String = stringResource(
    when (family) {
        ContributionReviewFamily.LUME -> R.string.contribution_review_family_lume
        ContributionReviewFamily.VOLUME -> R.string.contribution_review_family_volume
        ContributionReviewFamily.NAMES -> R.string.contribution_review_family_names
        ContributionReviewFamily.ILUMINA -> R.string.contribution_review_family_ilumina
        ContributionReviewFamily.LUZ -> R.string.contribution_review_family_luz
        ContributionReviewFamily.TUDO_BEM -> R.string.contribution_review_family_tudo_bem
    },
)

@Composable
private fun Uploading(state: ContributionFormState, vm: SettingsViewModel) {
    val percent = (state.uploadProgress * 100).toInt().coerceIn(0, 100)
    val progressDescription = stringResource(R.string.contribution_sending_cd, percent)
    LumeCard {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.md)) {
            LumeText(
                stringResource(R.string.contribution_sending),
                AppTheme.typography.titleMedium,
                modifier = Modifier.semantics { heading() },
            )
            SessionProgressSummary(state)
            LumeProgressBar(
                progress = state.uploadProgress,
                modifier = Modifier.semantics { contentDescription = progressDescription },
            )
            LumeText(
                stringResource(R.string.contribution_progress_percent, percent),
                AppTheme.typography.bodySmall,
                color = AppTheme.colors.muted,
            )
            LumeButton(
                stringResource(R.string.contribution_cancel_upload),
                vm::cancelContributionUpload,
                variant = LumeButtonVariant.SOFT,
                compact = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

/** Recibo recém-enviado em destaque no topo da página, com foco visual (cartão selecionado). */
@Composable
private fun NewReceiptCard(receipt: ContributionReceipt, vm: SettingsViewModel) {
    LumeCard(selected = true) {
        Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
            Row(verticalAlignment = Alignment.Top) {
                LumeIconTile(LumeIcons.Check, LumeTone.SUCCESS)
                Spacer(Modifier.width(AppTheme.spacing.sm))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xxs)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        LumeText(
                            stringResource(R.string.contribution_new_receipt_title),
                            AppTheme.typography.titleMedium,
                            modifier = Modifier
                                .weight(1f)
                                .semantics { heading() },
                        )
                        LumeBadge(stringResource(R.string.contribution_new_receipt_badge), LumeTone.SUCCESS, dot = true)
                    }
                    LumeText(
                        stringResource(R.string.contribution_new_receipt_body),
                        AppTheme.typography.bodySmall,
                        color = AppTheme.colors.muted,
                    )
                }
            }
            ReceiptRow(receipt, onDelete = { vm.requestDeleteContributionReceipt(receipt) })
        }
    }
}

@Composable
private fun Receipts(state: ContributionFormState, vm: SettingsViewModel) {
    LumeSettingsSection(stringResource(R.string.contribution_receipts_title)) {
        LumeCard {
            Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.sm)) {
                state.historyReceipts.reversed().forEachIndexed { index, receipt ->
                    if (index > 0) LumeDivider()
                    ReceiptRow(receipt, onDelete = { vm.requestDeleteContributionReceipt(receipt) })
                }
            }
        }
    }
}

@Composable
private fun ReceiptRow(receipt: ContributionReceipt, onDelete: () -> Unit) {
    val context = LocalContext.current
    val label = stringResource(R.string.contribution_receipt_id_label)
    val copied = stringResource(R.string.contribution_copied)
    Column(verticalArrangement = Arrangement.spacedBy(AppTheme.spacing.xxs)) {
        LumeText(
            stringResource(R.string.contribution_receipt_date, receiptDate(receipt.submittedAt)),
            AppTheme.typography.bodySmall,
            color = AppTheme.colors.onBackground,
        )
        LumeText(
            stringResource(R.string.contribution_receipt_id, receipt.batchId),
            AppTheme.typography.bodySmall,
            color = AppTheme.colors.muted,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(AppTheme.spacing.xs), verticalAlignment = Alignment.CenterVertically) {
            LumeTextAction(
                stringResource(R.string.contribution_copy_id),
                { copyBatchId(context, label, receipt.batchId, copied) },
            )
            LumeTextAction(stringResource(R.string.contribution_receipt_delete), onDelete, color = AppTheme.colors.error)
        }
    }
}

/** O recibo guarda ISO-8601 UTC; a tela mostra data e hora locais (valor inválido fica como está). */
private fun receiptDate(iso: String): String = runCatching {
    DateTimeFormatter.ofLocalizedDateTime(FormatStyle.MEDIUM, FormatStyle.SHORT)
        .withLocale(Locale.forLanguageTag("pt-BR"))
        .withZone(ZoneId.systemDefault())
        .format(Instant.parse(iso))
}.getOrDefault(iso)

private fun copyBatchId(context: Context, label: String, batchId: String, copiedMessage: String) {
    val clipboard = context.getSystemService(ClipboardManager::class.java) ?: return
    val clip = ClipData.newPlainText(label, batchId).apply {
        description.extras = PersistableBundle().apply {
            putBoolean(if (Build.VERSION.SDK_INT >= 33) ClipDescription.EXTRA_IS_SENSITIVE else "android.content.extra.IS_SENSITIVE", true)
        }
    }
    clipboard.setPrimaryClip(clip)
    if (Build.VERSION.SDK_INT < 33) Toast.makeText(context, copiedMessage, Toast.LENGTH_SHORT).show()
}

@Composable
private fun clipPrompt(spec: ContributionClipSpec): String = when (spec.kind) {
    ClipKind.POSITIVE -> stringResource(
        if (spec.condition == ClipCondition.ONE_METER) R.string.contribution_prompt_positive_meter else R.string.contribution_prompt_positive_near,
    )
    ClipKind.NEGATIVE -> stringResource(R.string.contribution_prompt_negative, spec.phrase.orEmpty())
    ClipKind.AMBIENT -> stringResource(R.string.contribution_prompt_ambient)
}

@Composable
private fun clipLabel(spec: ContributionClipSpec): String = when (spec.kind) {
    ClipKind.POSITIVE -> stringResource(
        if (spec.condition == ClipCondition.ONE_METER) R.string.contribution_clip_positive_meter else R.string.contribution_clip_positive_near,
    )
    ClipKind.NEGATIVE -> stringResource(R.string.contribution_clip_negative, spec.phrase.orEmpty())
    ClipKind.AMBIENT -> stringResource(R.string.contribution_clip_ambient)
}

@Composable
private fun rejectionText(reasons: List<ClipRejectReason>): String {
    val parts = mutableListOf<String>()
    for (reason in reasons) parts += rejectText(reason)
    return parts.joinToString("\n")
}

@Composable
private fun rejectText(reason: ClipRejectReason): String = stringResource(
    when (reason) {
        ClipRejectReason.TOO_SHORT -> R.string.contribution_reject_too_short
        ClipRejectReason.TOO_LONG -> R.string.contribution_reject_too_long
        ClipRejectReason.SILENT -> R.string.contribution_reject_silent
        ClipRejectReason.TOO_QUIET -> R.string.contribution_reject_too_quiet
        ClipRejectReason.CLIPPED -> R.string.contribution_reject_clipped
        ClipRejectReason.NO_SPEECH -> R.string.contribution_reject_no_speech
        ClipRejectReason.SPEECH_IN_AMBIENT -> R.string.contribution_reject_speech_in_ambient
    },
)

private fun secondsOf(durationMs: Int): Int = ((durationMs + 500) / 1000).coerceAtLeast(1)
