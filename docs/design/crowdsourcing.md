# Crowdsourcing de voz "oi, Lume": página em Configurações

> **Status:** PR #103 (PR A app + PR C docs) com **revisão do lead Lume aplicada** (issue
> [#75](https://github.com/tiheat/lume-android-assistant/issues/75),
> [ADR 0035](../decisions/0035-crowdsourcing-voz-oi-lume.md)); backend/ingestão no PR #104 e
> cartões do usuário (licença/áudio bruto/backend) ainda pendentes. A política de privacidade v1.3
> e a matriz de Data Safety estão em `docs/legal/privacy-policy.md`/`.html` e
> `docs/play-store/README.md`/ADR 0035 §13.

A página **Ajude a melhorar o “oi, Lume”** fica em **Configurações › Sobre** (`SettingsPage.CONTRIBUTE`,
dentro do grupo existente **Sobre**, junto de "Sobre o Lume"; não existe grupo "Lume" novo). A tela
principal continua **sem nenhum controle** de escuta ou contribuição (ADR 0034). **Com
`BuildConfig.VOICE_CONTRIBUTION_URL` vazio (ou backend injetado não configurado), a linha do hub e
a página ficam ocultas** — não há estado "indisponível", e a rota `CONTRIBUTE` volta ao hub sem
permitir opt-in/consentimento. Só tokens e componentes do Design System; nenhum componente ou
baseline novo no guardrail.

## Fluxo e estados

1. **Desligado (padrão).** Cartão com explicação, privacidade resumida e switch **Participar do
   piloto de voz** (`opt_in=false`). Nada é gravado nem enviado. A linha no hub (grupo Sobre) mostra
   o selo **Desligado**; com endpoint configurado, os selos possíveis são **Desligado**,
   **Consentimento pendente**, **Pronto**, **Enviando…** e **Enviado** (resumo + selo em até 2 linhas).
2. **Ligado sem consentimento atual.** Cartão **Consentimento** com versão
   (`piloto-2026-12-26-v1`), texto completo, ação **Ler a política de privacidade** (abre
   `settings_about_privacy_url`, política v1.3 no mesmo PR), resumo de licença (`CC0-1.0`) e áudio
   bruto privado, checkbox “Li e aceito contribuir com a minha voz” e **Aceitar e continuar**
   (desabilitado até marcar). O texto enumera: 10 clipes obrigatórios + ambiente opcional; UUIDs
   aleatórios `batch_id`/`session_id`/`install_id` (`install_id` persistente no aparelho, usado
   para limite de abuso e splits); versão do app, wake model/hash, modelo do aparelho/API Android,
   consentimento (versão/data) e métricas/hashes; chama o manifesto de **pseudonimizado, sem dados
   pessoais diretos (nome, e-mail, conta, localização, IP)**. Diz **sem conta** (não "anônimo"
   absoluto): HTTPS, IP usado só para segurança/limite e fora do lote; retenção explícita
   (rejeitados ≤ 7 dias; quarentena sem moderação ≤ 30 dias; recepção incompleta ≤ 24 h; **todo
   áudio** incluso snapshots ≤ 90 dias após o fim do piloto; snapshots imutáveis nos metadados/
   índices; manifestos sanitizados, índices HMAC, tombstones e hashes de dedupe ≤ 2 anos pós-piloto,
   tombstones 2 anos da exclusão; backups com a mesma retenção; pós-snapshot sem exclusão); CC0
   **caso haja publicação futura** (sem prometer dataset/modelo abertos enquanto
   `libritts_r`/`lessac`/RIR não resolvidos). Texto final em
   `strings_contribution.xml` (`contribution_consent_body`), espelhado no ADR 0035 §5.
3. **Pronto (consentimento aceito).** Switch **Enviar só no Wi-Fi** (padrão ligado), cartão de
   introdução com **Começar sessão**. Selo *Pronto* no hub.
4. **Sessão guiada (11 passos, ~30–45 s).** Se o pedido de `RECORD_AUDIO` for negado (ou a
   permissão faltar), a página mostra feedback de erro com ação **Abrir ajustes** (não fica
   silenciosa).
   - 3× “oi, Lume” perto (~30 cm) → 2× “oi, Lume” a ~1 m → 5 negativas (“lume”, “volume”,
     “oi, Luma”, “oi, tudo bem”, “liga a luz”) → ambiente/TV de 3 s **opcional** (pode pular).
     IDs canônicos do manifesto (ADR 0035 §6/§7): `p1_near`, `p2_near`, `p3_near` (`near`),
     `p4_meter`, `p5_meter` (`one_meter`), `n1_lume`, `n2_volume`, `n3_luma`, `n4_tudobem`,
     `n5_ligaluz` (`near`) e `ambient` (campo `ambient`, opcional).
   - Cada clipe: instrução (heading), aviso “só a sua voz (18+)”, medidor de nível rotulado
     (`contentDescription` “Nível do microfone: N%”), **Gravar** / **Parar** (auto-stop 5 s frases,
     3,5 s ambiente; o timer para antes do limite e o PCM é truncado em `maxDurationMs * 16`
     amostras, então nunca vira `TOO_LONG` por arredondamento de tick), validação local imediata.
   - **Apagar cada clipe, incluindo o ambiente:** no clipe pendente, **Gravar de novo** descarta/
     apaga o clipe atual e volta a gravar o mesmo passo (obrigatório); **Pular** (ou **Apagar** na
     revisão final) descarta o ambiente opcional. Na revisão final, **Regravar** apaga e refaz só
     aquele clipe (os demais e o ambiente continuam; ao usar o novo clipe o app volta direto à
     revisão final, sem obrigar a regravar os seguintes).
   - Validação local (energia/clipping/VAD, quadros de 20 ms, sem rede): duração (0,3–5 s frases;
     2,5–3,5 s ambiente), silêncio/muito baixo (pico ≤ −60 ou RMS ≤ −60 = silêncio; pico < −40 ou
     RMS < −50 = baixo), clipping (`|s| >= 32112`, razão ≥ 1%), fala ausente (< 200 ms) e fala
     predominante no ambiente (`vad_ms*100 > duração_ms*80`). Rejeição aparece em `LumeNotice`
     **região viva assertiva + heading** (anunciada ao leitor de tela), mostra o motivo e mantém o
     passo para **Gravar** de novo. O servidor recalcula métricas, VAD e hash exatamente com o
     mesmo algoritmo de `ContributionAnalyzer.kt` (ADR 0035 §7).
5. **Revisão do clipe.** Título com heading **Ouça antes de usar**; **Ouvir**/Parar (reprodução
   local do PCM), **Usar**, **Gravar de novo** (descarta/apaga e repete o mesmo passo) e **Pular**
   no ambiente. Captura pelo mesmo `AudioCapture` (`AudioRecord` 16 kHz mono, fonte
   `VOICE_RECOGNITION`) da wake word; microfone só com a tela aberta, sem serviço em primeiro plano
   novo.
6. **Revisão final.** Título com heading **Revisão da contribuição**; lista dos 10 clipes
   obrigatórios (+ ambiente, se gravado), com **Ouvir**, **Regravar** (apaga e volta só ao passo
   daquele clipe; ao usar, retorna direto a esta revisão) e **Apagar** só no ambiente opcional; se
   o ambiente foi pulado, oferece **Gravar ambiente**. **Enviar contribuição** só habilita com os 10
   obrigatórios e o ambiente resolvido (gravado ou pulado). **Descartar sessão** pede confirmação;
   durante a gravação, **Cancelar sessão** também.
7. **Envio (primeiro plano apenas).** Antes da primeira tentativa o app gera e guarda no rascunho
   `batch_id`, `session_id` (UUID v4) e um `delete_token` opaco (≥ 128 bits, hex) e os reutiliza
   no retry manual (mesmo lote/ZIP/hash/token; se um clipe for apagado/regravado, novos IDs são
   gerados). Cartão com heading **Enviando contribuição…**, barra de progresso rotulada
   (“Enviando contribuição: N%”) e **Cancelar envio** (aborta o job/OkHttp e preserva o rascunho).
   Revogar o opt-in/descartar durante o envio também cancela o job e ignora progresso/respostas
   tardias (proteção por sequência/fase). Um ZIP (`manifest.json` + `clips/*.wav` PCM16 16 kHz mono;
   ≤ 8 MB) por contribuição, `POST HTTPS` sem conta/chave com `X-Delete-Token` (e `X-Pilot-Invite`
   quando `VOICE_CONTRIBUTION_INVITE` estiver configurado; vazio/desligado por padrão), sem
   `retryOnConnectionFailure` (nenhum reenvio oculto), aceitando **200 ou 201** como sucesso e
   guardando o recibo. Wi-Fi-only por opção (sem Wi-Fi com a opção ligada: bloqueia com aviso;
   desligada: diálogo “Enviar usando dados móveis?”). Erro de rede/timeout/servidor mantém a
   revisão com mensagem na área de resultado; retry manual reusa o mesmo lote. O manifesto usa
   apenas enums, UUIDs aleatórios, versão/modelo (`MicroWakeWordModel.SHA256`), aparelho/API
   (modelo sanitizado para `^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$`, sem pontuação inicial, fallback `unknown`) e métricas dos clipes (sem
   nome, e-mail, conta, localização, IDs de hardware, IP ou texto livre). Nada de áudio em log ou
   Sentry; o IP é usado só para segurança/limite de abuso e fica fora do lote.
8. **Contribuições enviadas.** Lista de recibos locais: data/hora (`submittedAt`), **`batch_id`
   completo** (“Código do lote: <uuid>”) e ações **Copiar código** (clipboard marcado sensível;
   confirma em Android < 13) e **Apagar contribuição** → diálogo **Apagar esta contribuição?** →
   `DELETE` com o token do recibo. `409` (já em snapshot) avisa que não é possível “desaprender”
   do dataset/modelo e mantém o recibo. Os recibos ficam disponíveis mesmo com o opt-in desligado.
   O backend (PR #104) anonimiza `install_id`/`session_id`/`device_model`/`android_api` no DELETE,
   mantendo `batch_id`, hash do token, hashes e timestamps.
9. **Desligar o opt-in.** Revoga o consentimento (limpa versão/data), descarta rascunho/gravação/
   reprodução e mantém os recibos e os lotes já enviados. Selo *Desligado*.

O rascunho da sessão vive no `SettingsViewModel` (sobrevive à rotação e a erro/cancelamento de
envio). Persistir clipes em `filesDir/contribute/draft` para sobreviver à morte do processo não foi
implementado nesta entrega (pendência `verificar` no ADR 0035).

## Componentes e dados

- Tudo na página usa `LumeCard`, `LumeSwitchRow`, `LumeButton`, `LumeTextAction`, `LumeNotice`,
  `LumeProgressBar`, `LumeConfirmDialog`, `LumeSettingsSection`, `LumeText`/`LumeRichText`, ícones
  `LumeIcons` e tokens `AppTheme`; nenhum token cru fora de `ui/designsystem`.
- Hub: linha no grupo **Sobre** com `LumeIcons.Sparkle`, resumo e selo (`Desligado`, `Consentimento
  pendente`, `Pronto`, `Enviando…`, `Enviado`) a partir de `SettingsHubStatus`; oculta quando
  `contributionAvailable=false` (`VOICE_CONTRIBUTION_URL` vazio).
- Persistência: `ContributionPreferencesRepository` no mesmo DataStore de Configurações
  (`contribution_opt_in`, `contribution_consent_version`, `contribution_consent_accepted_at`,
  `contribution_wifi_only`, `contribution_install_id`, `contribution_receipts`), sem PII;
  `install_id` é UUID v4 aleatório local persistente; `allowBackup=false` já cobre o backup.
- Rede: `ContributionUploader` (OkHttp, timeouts 10/30 s, sem redirects, sem log de corpo, HTTPS em
  release), endpoint `BuildConfig.VOICE_CONTRIBUTION_URL` configurado por
  `-PvoiceContributionUrl=...` ou `VOICE_CONTRIBUTION_URL`; vazio = linha/página ocultas. Injetável
  em testes/previews (`TestHooks.contributionUploader` / `ContributionBackend` fake).
- Testes: `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionUploaderTest` (200/201, `X-Delete-Token`, convite, timeout,
  sem retry oculto), `ContributionContractTest` (contrato cruzado com o backend #104: modelo
  sanitizado, manifesto/ZIP/WAV/hash/VAD), `ContributionPreferencesTest`,
  `VoiceContributionViewModelTest` (inclui endpoint vazio, auto-stop/truncamento, regravar
  individual, negação de microfone, revogação durante envio, retry com mesmos IDs/token) e
  `VoiceContributionDeviceTest` (U-21 fluxo com rejeição/recibo copiável/exclusão; U-22 endpoint
  vazio ocultando linha/página; `@Full`).
- Privacidade/Play: política v1.3 (`docs/legal/privacy-policy.md` + `.html` regenerado), matriz de
  Data Safety e passo manual do Play Console em `docs/play-store/README.md` e ADR 0035 §13. O
  backend (PR #104) terá limpeza automática (incoming 24 h, rejected 7 dias, quarentena sem
  moderação 30 dias, **todo áudio** inclusive quarentena/aprovados/snapshots 90 dias pós-piloto
  configurável; após o cleanup ficam manifesto sanitizado, índices de snapshot HMAC, tombstones e
  hashes de dedupe até 2 anos pós-piloto, tombstones 2 anos da exclusão, backups com a mesma
  retenção) e anonimização no DELETE. Defaults atuais: áudio privado, CC0, backend próprio atrás do
  NPM — condicionais aos cartões pendentes. **Cloudflare (condicional):** a Cloudflare pode
  processar metadados de conexão e atuar como proxy reverso/TLS; se o túnel for escolhido, a
  política e o Data Safety serão atualizados e será avaliado TLS ponta a ponta ou Tailscale;
  enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o
  conteúdo (áudio público também muda Data Safety/política).

## Previews e prints

Shots no `LumePreviewCatalog` (`settings-hub-contribute-off/pending/ready/uploading/sent`,
`settings-contribute-off/consent/capture/rejected/error/uploading/review/sent`; `@Preview` em
Creme claro e Maré escuro). Prints gerados no emulador API 37 (`DesignPreviewActivity`, 1080×2400)
em [`crowdsourcing/prints/`](crowdsourcing/prints/).

| Tela | Creme claro | Maré escuro |
| --- | --- | --- |
| Hub · selo Desligado | ![](crowdsourcing/prints/settings-hub-contribute-off-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-off-mare-escuro.webp) |
| Hub · selo Consentimento pendente | ![](crowdsourcing/prints/settings-hub-contribute-pending-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-pending-mare-escuro.webp) |
| Hub · selo Pronto | ![](crowdsourcing/prints/settings-hub-contribute-ready-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-ready-mare-escuro.webp) |
| Hub · selo Enviando… | ![](crowdsourcing/prints/settings-hub-contribute-uploading-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-uploading-mare-escuro.webp) |
| Hub · selo Enviado | ![](crowdsourcing/prints/settings-hub-contribute-sent-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-sent-mare-escuro.webp) |
| Página · desligado (opt-in off) | ![](crowdsourcing/prints/settings-contribute-off-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-off-mare-escuro.webp) |
| Página · consentimento | ![](crowdsourcing/prints/settings-contribute-consent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-consent-mare-escuro.webp) |
| Página · gravando (passo 3/10) | ![](crowdsourcing/prints/settings-contribute-capture-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-mare-escuro.webp) |
| Página · rejeição local | ![](crowdsourcing/prints/settings-contribute-rejected-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-rejected-mare-escuro.webp) |
| Página · erro no envio | ![](crowdsourcing/prints/settings-contribute-error-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-error-mare-escuro.webp) |
| Página · enviando | ![](crowdsourcing/prints/settings-contribute-uploading-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-uploading-mare-escuro.webp) |
| Página · revisão final | ![](crowdsourcing/prints/settings-contribute-review-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-mare-escuro.webp) |
| Página · enviado + recibo (código completo) | ![](crowdsourcing/prints/settings-contribute-sent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-sent-mare-escuro.webp) |

## Pendências (fora do PR #103)

- Backend/ingestão (PR #104) e deploy no HA/NPM; decisão de ingresso externo (Tailscale ×
  Cloudflare Tunnel) e cartões de licença/áudio/consentimento do usuário (condicionais em ADR 0035
  §14; se o túnel Cloudflare for escolhido, atualizar política/Data Safety e avaliar TLS ponta a
  ponta ou Tailscale; se áudio público, atualizar política/consentimento/Data Safety).
- Play Console manual: publicar a política v1.3 no GitHub Pages, salvar URL e Data Safety com a
  matriz de `docs/play-store/README.md`.
- Validação em aparelho (A32) dos limiares locais, do microfone real e do fluxo completo; no
  emulador API 37 U-21/U-22 passaram; política `.html` regenerada e sincronizada.
