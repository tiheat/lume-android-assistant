# Crowdsourcing de voz "oi, Lume": página em Configurações

> **Status:** PR #103 (PR A app + PR C docs) **migrado para Firebase Blaze** (issue
> [#75](https://github.com/tiheat/lume-android-assistant/issues/75),
> [ADR 0035](../decisions/0035-crowdsourcing-voz-oi-lume.md)); decisões fechadas: CC0 1.0, áudio
> bruto privado e Firebase (Auth anônimo + App Check/Play Integrity + Functions + Firestore +
> Storage + Logging em `us-east1`; sem SDK Firebase Storage). Backend no branch/PR
> próprio (`tools/voice-pilot-firebase/`, owner B, head `ea3429f`; PR #104 superado) no projeto
> Firebase **`lume-android-assistant`** (Blaze ativo); restam deploy/smoke real e Play Console manual.
> Política **v1.6** e matriz de Data Safety em
> `docs/legal/privacy-policy.md`/`.html` e `docs/play-store/README.md`/ADR 0035 §13. Roteiro
> ampliado para 5 “oi, Lume” + 13 frases parecidas (hard negatives) = 18 clipes obrigatórios + 1
> ambiente opcional; consentimento **v4** (`piloto-2026-12-31-v4`). **Jornada de gravação validada
> pelo usuário em 30/12/2026** (issue
> [#121](https://github.com/tiheat/lume-android-assistant/issues/121)): modo foco confirmado,
> revisão final agrupada e numerada, barra de progresso da sessão e recibo novo em destaque.

A linha **Ajude a melhorar o “oi, Lume”** fica no **hub de Configurações** (`SettingsPage.CONTRIBUTE`),
no grupo existente **Sobre**, logo acima de "Sobre o Lume", e **não dentro da página Sobre** (que só
tem versão, privacidade e licenças); não existe grupo "Lume" novo. A tela
principal continua **sem nenhum controle** de escuta ou contribuição (ADR 0034). **Sem a
configuração Firebase completa no build** (`VOICE_FIREBASE_PROJECT_ID`/`APPLICATION_ID`/`API_KEY`/
`GCM_SENDER_ID`/`STORAGE_BUCKET`/`REGION`, ou backend injetado não configurado), a linha do hub e a página ficam ocultas — não há
estado "indisponível", e a rota `CONTRIBUTE` volta ao hub sem permitir opt-in/consentimento. Só
tokens e componentes do Design System; nenhum componente ou baseline novo no guardrail.

## Fluxo e estados

1. **Desligado (padrão).** Cartão com explicação, privacidade resumida e switch **Participar do
   piloto de voz** (`opt_in=false`). Nada é gravado nem enviado. A linha no hub (grupo Sobre) mostra
   o selo **Desligado**; com configuração Firebase presente, os selos possíveis são **Desligado**,
   **Consentimento pendente**, **Pronto**, **Enviando…** e **Enviado** (resumo + selo em até 2 linhas).
2. **Ligado sem consentimento atual.** Cartão **Consentimento** com versão
   (`piloto-2026-12-31-v4`), texto completo, ação **Ler a política de privacidade** (abre
   `settings_about_privacy_url`, política v1.6 no mesmo PR), resumo de licença (`CC0-1.0`) e áudio
   bruto privado, checkbox “Li e aceito contribuir com a minha voz” e **Aceitar e continuar**
   (desabilitado até marcar). O texto enumera: 18 clipes obrigatórios (5 “oi, Lume” e 13 frases
   parecidas — “lume”, “o lume”, “ei, lume”, “volume”, “o volume”, “oi, Luma”, “oi, Lula”,
   “oi, Lucas”, “oi, Luana”, “oi, ilumina”, “liga a luz”, “apaga a luz”, “oi, tudo bem”) +
   ambiente opcional; UUIDs
   aleatórios `batch_id`/`session_id`/`install_id` (`install_id` persistente no aparelho, usado
   para limite de abuso e splits); versão do app, wake model/hash, modelo do aparelho/API Android,
   consentimento (versão/data) e métricas/hashes; chama o manifesto de **pseudonimizado, sem dados
   diretos de identidade no arquivo (nome, e-mail, conta, localização, IP)** e cita **Firebase/Google
   LLC como subprocessador/operador** com componentes (Auth anônimo/UID, App Check/Play Integrity,
   Cloud Storage, Cloud Functions, Cloud Firestore, Cloud Logging), região `us-east1` (EUA) e
   transferência internacional (LGPD, art. 33); o UID anônimo persistente é identificador pseudônimo ligado aos
   lotes (HMAC no servidor; não entra no manifesto/export). Explica **“não recebe áudio”** (conversa
   vs contribuição opt-in) e **“sem conta”** (sem login/e-mail/senha; conta anônima Firebase criada
   no primeiro envio; limpar dados/reinstalar gera novo UID e perde recibos). Retenção explícita
   (incompleto ≤ 24 h; rejeitados ≤ 7 dias; quarentena sem moderação ≤ 30 dias; nesses dois casos o
   áudio é apagado e o registro técnico anonimizado do lote fica até 2 anos pós-fim; **todo áudio**
   inclusive snapshots ≤ 90 dias após o fim do piloto, teto do piloto 90 d → ≤180 d do início;
   +90 d apaga usuários anônimos do Auth e destrói/rotaciona HMAC do UID; snapshots imutáveis nos
   metadados/índices; manifestos sanitizados/índices HMAC/tombstones/hashes de dedupe ≤ 2 anos
   pós-piloto, tombstones 2 anos da exclusão; backups/export local com a mesma purga; pós-snapshot
   canal manual por e-mail apaga áudio nuvem/export local e exclui de snapshots futuros, sem
   “desaprendizado”; em +90 d os HMACs de install/session saem do manifesto; GCS sem soft delete (0)/versionamento, Firestore sem PITR/backups agendados, logs de
   aplicação em bucket de 1 dia sem corpo/áudio/token/URL/convite e `remoteIp` excluído do sink
   `_Default`; Admin Activity/internos do Google seguem prazos próprios (até 400 dias); IP só em
   HMAC temporário de 48 h; CC0 **caso haja publicação futura** (sem
   prometer dataset/modelo abertos enquanto `libritts_r`/`lessac`/`RIR` não resolvidos); Sentry sem
   áudio. Texto final em `strings_contribution.xml` (`contribution_consent_body`), espelhado no ADR
   0035 §5.
3. **Pronto (consentimento aceito).** Switch **Enviar só no Wi-Fi** (padrão ligado), cartão de
   introdução com **Começar sessão**. Selo *Pronto* no hub.
4. **Sessão guiada (19 passos, ~1–2 min)**, em modo foco (só o cartão do passo atual). Se o pedido de `RECORD_AUDIO` for negado (ou a
   permissão faltar), a página mostra feedback de erro com ação **Abrir ajustes** (não fica
   silenciosa).
   - 3× “oi, Lume” perto (~30 cm) → 2× “oi, Lume” a ~1 m → 13 negativas hard-negative agrupadas
     por família fonética (“lume”, “o lume”, “ei, lume”, “volume”, “o volume”, “oi, Luma”,
     “oi, Lula”, “oi, Lucas”, “oi, Luana”, “oi, ilumina”, “liga a luz”, “apaga a luz”, “oi, tudo
     bem”) → ambiente/TV de 3 s **opcional** (pode pular). IDs canônicos do manifesto (ADR 0035
     §6/§7): `p1_near`, `p2_near`, `p3_near` (`near`), `p4_meter`, `p5_meter` (`one_meter`),
     `n1_lume`, `n6_olume`, `n7_eilume`, `n2_volume`, `n8_ovolume`, `n3_luma`, `n9_lula`,
     `n10_lucas`, `n11_luana`, `n12_ilumina`, `n5_ligaluz`, `n13_apagaluz`, `n4_tudobem` (`near`)
     e `ambient` (campo `ambient`, opcional).
   - Cada clipe: contador “Clipe N de 18” (ou “Ambiente (opcional)”) com **barra de progresso da
     sessão** (`LumeProgressBar`, percentual visível e `contentDescription` “Progresso da sessão:
     N%”), instrução (heading), aviso “só a sua voz (18+)”, medidor de nível rotulado
     (`contentDescription` “Nível do microfone: N%”), **Gravar** / **Parar** (auto-stop 5 s frases,
     3,5 s ambiente; o timer para antes do limite e o PCM é truncado em `maxDurationMs * 16`
     amostras, então nunca vira `TOO_LONG` por arredondamento de tick), validação local imediata.
     O progresso conta os 18 clipes obrigatórios (0–100%): o clipe pendente conta ao ouvir e o
     ambiente opcional não muda a contagem (no passo do ambiente já está em 100%).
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
6. **Revisão final.** Título com heading **Revisão da contribuição**, barra de progresso da sessão
   (18 de 18 clipes, 100%) e lista **agrupada por tipo e numerada** (issue #121): **Positivos perto
   do celular** (clipes 1–3), **Positivos a ~1 m** (4–5), **Frases parecidas (negativas)** (6–18,
   por família fonética: “lume” 6–8, “volume” 9–10, “Luma, Lula, Lucas, Luana” 11–14, “ilumina” 15,
   “liga/apaga a luz” 16–17, “tudo bem” 18) e **Ambiente (opcional)** numa seção própria por
   último, **sem número e fora da contagem 1–18** — os clipes mostram “Clipe N · rótulo” com o
   mesmo N de “Clipe N de 18” do passo, e o ambiente aparece só como “Ambiente (opcional)” /
   “Ambiente”. Cada item mantém **Ouvir**, **Regravar** (apaga e volta só ao passo daquele clipe;
   ao usar, retorna direto a esta revisão) e **Apagar** só no ambiente opcional; se o ambiente foi
   pulado, a seção do ambiente mostra “Ambiente pulado.” e **Gravar ambiente**. **Enviar
   contribuição** fica no fim, só habilita com os 18 obrigatórios e o ambiente resolvido (gravado
   ou pulado). **Descartar sessão** pede confirmação; durante a gravação, **Cancelar sessão**
   também.
7. **Envio (primeiro plano apenas).** Antes da primeira tentativa o app gera e guarda no rascunho
   `batch_id`, `session_id` (UUID v4), `install_id` e `delete_token` opaco (≥ 128 bits, hex) e os
   reutiliza no retry manual (mesmo lote/ZIP/hash/token; se um clipe for apagado/regravado, novos
   IDs são gerados). Depois do opt-in/consentimento, no primeiro envio o Firebase é inicializado
   de forma preguiçosa (config BuildConfig, sem `google-services.json` obrigatório), o App Check é
   instalado (Play Integrity em release; Debug provider só em debug/emulador) e o Auth faz
   `signInAnonymously` sem UI de login. Fluxo: `prepareContribution` (`us-east1`; payload
   com IDs, `consent_version` v4, tamanho/SHA-256 do ZIP, token e `invite` opcional) → **PUT
   OkHttp** do ZIP ≤ 8 MiB na URL V4 assinada (headers exatos: `Content-Type: application/zip`,
   `x-goog-if-generation-match: 0`, `x-goog-content-length-range: 0,8388608`; sem token Firebase;
   HTTPS; sem redirect/retry oculto; **HTTP 412 = já enviado**) → `completeContribution`
   (`batch_id` + token) → recibo. Cartão com heading **Enviando contribuição…**, progresso da sessão
   (18 de 18 clipes, 100%), barra de envio rotulada (“Enviando contribuição: N%”) e **Cancelar
   envio** (aborta o job/call/OkHttp e preserva o rascunho). Revogar o opt-in/descartar durante o envio também cancela o job e ignora progresso/
   respostas tardias (proteção por sequência/fase). Wi-Fi-only por opção (sem Wi-Fi com a opção
   ligada: bloqueia com aviso; desligada: diálogo “Enviar usando dados móveis?”). Erros mapeados para
   `APP_CHECK`, `UNAUTHENTICATED`, `CONSENT_VERSION`, `BAD_REQUEST`, `BAD_MANIFEST`, `BAD_ZIP`,
   `BAD_AUDIO`, `UPLOAD_INCOMPLETE`, `TOO_LARGE`, `RATE_LIMITED`, `INVITE_REQUIRED`, `DUPLICATE`,
   `UNAVAILABLE`, `SERVER`, `TIMEOUT`, `NETWORK`, `PROTOCOL`, `FORBIDDEN`, `NOT_FOUND` têm mensagem
   pt-BR; `UPLOAD_INCOMPLETE`/`sha_mismatch` e timeouts mantêm a revisão e permitem reenviar o mesmo
   lote/`batch_id` (o objeto inválido é apagado no servidor). O manifesto usa apenas enums, UUIDs
   aleatórios, versão/modelo (`MicroWakeWordModel.SHA256`), aparelho/API (modelo sanitizado para
   `^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$`, sem pontuação inicial, fallback `unknown`) e métricas dos
   clipes (sem nome, e-mail, conta, localização, IDs de hardware, IP ou texto livre). Nada de áudio
   em log/Sentry; IP/metadados de conexão processados pelo Google e sem IP em texto puro.
8. **Recibo novo em destaque e contribuições enviadas.** Ao enviar com sucesso (sessão termina,
   fase volta a *Desligado/Pronto*), o recibo novo aparece **no topo da página, acima do opt-in, do
   consentimento/Wi-Fi e da lista de recibos antigos**, num `LumeCard(selected = true)` com
   `LumeIconTile`/`LumeBadge` de sucesso **Recibo novo**, título **Contribuição enviada** (heading),
   texto curto, data/hora, **`batch_id` completo** (“Código do lote: <uuid>”) e **Copiar código**
   (clipboard marcado sensível; confirma em Android < 13) + **Apagar contribuição** → diálogo
   **Apagar esta contribuição?** → `deleteContribution` com `batch_id` + token. O destaque fica só
   no estado em memória da sessão (`highlightedReceiptId`): sobrevive à rotação e à navegação
   dentro do app, e some ao iniciar outra sessão, ao apagar o recibo ou se o processo for
   recriado/reabrir o app (o recibo continua salvo e vai para o histórico). O
   histórico **Contribuições enviadas** continua listando os recibos locais com exclusão por lote,
   sem duplicar o recibo destacado; ao recarregar/reabrir o app, todos aparecem no histórico
   (ordem do mais recente para o mais antigo). `SNAPSHOTTED` (já em snapshot) explica que o app não
   apaga e indica o canal manual de privacidade (e-mail com `batch_id` apaga áudio bruto na nuvem/
   export local e exclui de snapshots futuros, sem “desaprender” modelo treinado) e mantém o recibo.
   Os recibos ficam disponíveis mesmo com o opt-in desligado. O backend Firebase anonimiza
   `install_id`/`session_id`/`device_model`/`android_api`/`owner_hmac` no DELETE, mantendo
   `batch_id`, hash do token, hashes e timestamps.
9. **Desligar o opt-in.** Revoga o consentimento (limpa versão/data), descarta rascunho/gravação/
   reprodução e mantém os recibos e os lotes já enviados. Selo *Desligado*.

O rascunho da sessão vive no `SettingsViewModel` (sobrevive à rotação e a erro/cancelamento de
envio). Persistir clipes em `filesDir/contribute/draft` para sobreviver à morte do processo não foi
implementado nesta entrega (pendência `verificar` no ADR 0035).

## Componentes e dados

- Tudo na página usa `LumeCard`, `LumeSwitchRow`, `LumeButton`, `LumeTextAction`, `LumeNotice`,
  `LumeProgressBar` (nível do microfone, progresso da sessão e envio), `LumeBadge`, `LumeIconTile`,
  `LumeSectionLabel`, `LumeConfirmDialog`, `LumeSettingsSection`, `LumeText`/`LumeRichText`, ícones
  `LumeIcons` e tokens `AppTheme`; nenhum token cru fora de `ui/designsystem`. A revisão final usa
  `ContributionReviewLayout` (puro, testável) para agrupar/numerar; o recibo novo usa `LumeCard`
  selecionado (borda `primary`).
- Hub: linha no grupo **Sobre** com `LumeIcons.Sparkle`, resumo e selo (`Desligado`, `Consentimento
  pendente`, `Pronto`, `Enviando…`, `Enviado`) a partir de `SettingsHubStatus`; oculta quando
  `contributionAvailable=false` (configuração Firebase BuildConfig incompleta).
- Persistência: `ContributionPreferencesRepository` no mesmo DataStore de Configurações
  (`contribution_opt_in`, `contribution_consent_version`, `contribution_consent_accepted_at`,
  `contribution_wifi_only`, `contribution_install_id`, `contribution_receipts`), sem PII;
  `install_id` é UUID v4 aleatório local persistente; UID anônimo do Firebase fica no armazenamento
  das SDKs; `allowBackup=false` já cobre o backup.
- Rede: `FirebaseContributionGateway`/`ContributionFirebaseProtocol` (fluxo puro testável),
  `FirebaseContributionCaller` (Auth anônimo preguiçoso, App Check antes, `FirebaseFunctions` em
  `us-east1`, retry de login anônimo uma vez), `ContributionAppCheck` (debug = Debug
  provider só em `debugImplementation`; release = Play Integrity), `SignedUrlOkHttpUploader` (PUT
  binário com OkHttp, timeout 30 s, sem redirects/retry oculto, 412 = já enviado; sem token
  Firebase; sem SDK `firebase-storage`). Config público injetado no build
  (`VOICE_FIREBASE_PROJECT_ID`/`APPLICATION_ID`/`API_KEY`/`GCM_SENDER_ID`/
  `STORAGE_BUCKET`/`REGION` + `VOICE_CONTRIBUTION_INVITE` opcional, via Gradle property/env/local.properties), sem
  `google-services.json` obrigatório; incompleta = linha/página ocultas. Injetável em
  testes/previews (`TestHooks.contributionBackend` / `ContributionBackend` fake).
- Testes: `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionFirebaseGatewayTest` (prepare/convite, recibo idempotente,
  PUT/412→complete, `UPLOAD_INCOMPLETE` retry, erros `APP_CHECK`/`UNAUTHENTICATED`/
  `CONSENT_VERSION`/`BAD_*`/`DUPLICATE`/`RATE_LIMITED`/etc., delete snapshot/forbidden/not found,
  sha256, config), `ContributionSignedUrlUploaderTest` (headers assinados, 412, 403/413/503,
  timeout sem retry, HTTPS obrigatório), `ContributionContractTest` (modelo sanitizado/manifesto/
  ZIP/WAV/hash/VAD), `ContributionPreferencesTest`, `ContributionReviewLayoutTest` (agrupamento
  por tipo/família, ordem, numeração 1–18 igual ao passo e ambiente opcional fora da contagem),
  `VoiceContributionViewModelTest` (config oculta, auto-stop/truncamento, regravar individual,
  negação de microfone, revogação durante envio, retry com mesmos IDs/token, `UPLOAD_INCOMPLETE`
  retentável, progresso da sessão, recibo novo destacado/histórico/exclusão, strings novas) e
  `VoiceContributionDeviceTest` (U-21 fluxo com rejeição, revisão agrupada, progresso acessível,
  recibo novo destacado/copiável/exclusão; U-22 sem config ocultando linha/página; `@Full`,
  emulador API 37 com fakes; sem chaves/áudio reais).
- Privacidade/Play: política **v1.6** (`docs/legal/privacy-policy.md` + `.html` regenerado),
  consentimento v4 (`piloto-2026-12-31-v4`), matriz de Data Safety e passo manual do Play Console
  em `docs/play-store/README.md` e ADR 0035 §13. Firebase/Google LLC (Auth anônimo/UID, App
  Check/Play Integrity, Storage, Functions, Firestore, Logging) como subprocessador, região
  `us-east1` (EUA)/transferência internacional (LGPD, art. 33), UID pseudônimo/HMAC, logs de request sem
  `remoteIp`/app sem corpo/áudio/token/URL/convite e bucket de 1 dia, GCS sem soft delete (0)/
  versionamento, Firestore sem PITR/backups agendados, retenção 24 h (efetiva ~25 h)/7 d/30 d/90 d pós-fim (teto 90 d → ≤180 d do
  início), +90 d Auth/HMAC, sanitizados/HMAC 2 anos, backups/export local com mesma purga e canal
  manual LGPD pós-snapshot; projetar/conferir `tools/voice-pilot-firebase/PRIVACY_FACTS.md` do
  owner B. Projeto `lume-android-assistant` (Blaze) e backend head `ea3429f` (`PRIVACY_FACTS.md` conferido); deploy/smoke real, Play Console (inclui habilitar Anonymous no Auth) e A32/faixa interna ainda pendentes (`verificar`).

## Jornada de gravação (validada pelo usuário em 30/12/2026)

`entrada (hub) → consentimento → início → gravar → gravando → ouvir o clipe → … 18 clipes + ambiente
→ revisão final → envio → recibo novo em destaque`

**Decisões de design desta rodada** (validada a base em 30/12/2026; ajustes da issue
[#121](https://github.com/tiheat/lume-android-assistant/issues/121)):

1. **Modo foco durante a sessão (confirmado).** Em gravar, ouvir o clipe, revisão final e envio, a
   página mostra só o passo atual: o cartão de opt-in/privacidade, o Wi-Fi e os recibos saem da
   frente. Antes, eles ocupavam quase a primeira tela inteira, e **Gravar**, o medidor e o aviso de
   rejeição ficavam abaixo da dobra em cada um dos 19 passos. Na revisão final o cartão **Enviar
   só no Wi-Fi** fica logo abaixo da lista, porque ainda afeta o envio. Trade-off: para desligar o
   piloto no meio da sessão é preciso antes **Cancelar sessão** / **Descartar sessão**; o botão
   voltar da tela continua disponível. **Inalterado em 30/12/2026.**
2. **Progresso também ao ouvir o clipe (confirmado).** “Clipe N de 18” (ou “Ambiente (opcional)”)
   aparece nas duas metades de cada passo.
3. **Barra de progresso da sessão (novo em 30/12/2026).** `LumeProgressBar` no topo do cartão ao
   gravar, ouvir o clipe, revisar e enviar, junto do texto “Clipe N de 18”/“Ambiente (opcional)” ou
   “Progresso da sessão · N de 18 clipes” e do percentual; `contentDescription` “Progresso da
   sessão: N%”. O progresso conta só os 18 clipes obrigatórios (100% no ambiente opcional e na
   revisão final); no envio, a barra da sessão (100%) aparece acima da barra de envio.
4. **Revisão final agrupada e numerada (novo em 30/12/2026).** A lista longa de 19 itens virou
   seções: Positivos perto do celular (1–3), Positivos a ~1 m (4–5), Frases parecidas (negativas)
   (6–18) por família fonética (“lume”, “volume”, “Luma/Lula/Lucas/Luana”, “ilumina”, “liga/apaga a
   luz”, “tudo bem”) e **Ambiente (opcional)** em seção própria, por último, sem número e fora da
   contagem 1–18. Cada clipe mostra “Clipe N · rótulo”, com o mesmo N de “Clipe N de 18” do passo,
   para não confundir a numeração; o ambiente fica só como “Ambiente”. **Ouvir**, **Regravar**,
   **Apagar** (só ambiente) e **Enviar contribuição** no fim foram mantidos.
5. **Recibo novo em destaque (novo em 30/12/2026).** Logo após enviar, o recibo novo aparece no
   topo da página (acima do opt-in/privacidade e dos recibos antigos) num cartão selecionado com
   selo **Recibo novo**, data/hora, código do lote e **Copiar código**/**Apagar contribuição**;
   quando a sessão termina, o histórico **Contribuições enviadas** segue abaixo sem duplicar o
   recibo destacado. O destaque é só de sessão (em memória): sobrevive à rotação e à navegação
   dentro do app; inicia outra sessão, apaga o recibo ou reabre o app (processo novo) e ele entra
   no histórico; os recibos continuam salvos e a exclusão por lote funciona sempre.
6. **Data do recibo legível.** “Enviada em” mostra data e hora locais em pt-BR, não o ISO-8601 UTC
   que fica gravado no recibo.
7. Textos de consentimento, contagens e o modo foco não mudaram.

## Previews e prints

Shots no `LumePreviewCatalog` (`settings-hub-contribute-off/pending/ready/uploading/sent` e
`settings-contribute-off/consent/intro/capture/capture-meter/capture-recording/capture-negative/`
`capture-ambient/rejected/cancel-session/review-clip/review-clip-ambient/review/uploading/error/`
`sent/sent-history/delete-confirm`; `@Preview` em Creme claro e Maré escuro). Prints do emulador
API 37 (`DesignPreviewActivity`, 1080×2400, 420 dpi; issue #121 regenerada em 30/12/2026;
prints de consentimento `settings-contribute-consent`/`consent-full` Creme/Maré regenerados em
30/12/2026 para a região `us-east1`/consentimento v4/política v1.6) em
[`crowdsourcing/prints/`](crowdsourcing/prints/). Os `-full` usam uma janela mais alta só na
captura (720 px de largura × 5550 px a 280 dpi na revisão e 720×6500 no consentimento; 1080 px
× 3500/3250 px a 420 dpi nos recibos), para mostrar a página inteira que no aparelho é vista com rolagem.

### Entrada

| Tela | Creme claro | Maré escuro |
| --- | --- | --- |
| Hub · Desligado | ![](crowdsourcing/prints/settings-hub-contribute-off-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-off-mare-escuro.webp) |
| Hub · Consentimento pendente | ![](crowdsourcing/prints/settings-hub-contribute-pending-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-pending-mare-escuro.webp) |
| Hub · Pronto | ![](crowdsourcing/prints/settings-hub-contribute-ready-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-ready-mare-escuro.webp) |
| Hub · Enviando… | ![](crowdsourcing/prints/settings-hub-contribute-uploading-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-uploading-mare-escuro.webp) |
| Hub · Enviado | ![](crowdsourcing/prints/settings-hub-contribute-sent-creme-claro.webp) | ![](crowdsourcing/prints/settings-hub-contribute-sent-mare-escuro.webp) |
| Página · desligado (opt-in off) | ![](crowdsourcing/prints/settings-contribute-off-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-off-mare-escuro.webp) |
| Consentimento | ![](crowdsourcing/prints/settings-contribute-consent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-consent-mare-escuro.webp) |
| Consentimento · página inteira | ![](crowdsourcing/prints/settings-contribute-consent-full-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-consent-full-mare-escuro.webp) |

### Sessão, em ordem

| Tela | Creme claro | Maré escuro |
| --- | --- | --- |
| 1 · Início da sessão | ![](crowdsourcing/prints/settings-contribute-intro-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-intro-mare-escuro.webp) |
| 2 · Gravar perto (clipe 3 de 18, progresso 11%) | ![](crowdsourcing/prints/settings-contribute-capture-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-mare-escuro.webp) |
| 3 · Gravar a ~1 m (clipe 4, progresso 17%) | ![](crowdsourcing/prints/settings-contribute-capture-meter-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-meter-mare-escuro.webp) |
| 4 · Gravando (nível + Parar) | ![](crowdsourcing/prints/settings-contribute-capture-recording-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-recording-mare-escuro.webp) |
| 5 · Frase parecida (clipe 15, progresso 78%) | ![](crowdsourcing/prints/settings-contribute-capture-negative-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-negative-mare-escuro.webp) |
| 6 · Ambiente (opcional, 18/18 clipes = 100%) | ![](crowdsourcing/prints/settings-contribute-capture-ambient-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-capture-ambient-mare-escuro.webp) |
| 7 · Ouvir o clipe antes de usar (clipe 1, progresso 5%) | ![](crowdsourcing/prints/settings-contribute-review-clip-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-clip-mare-escuro.webp) |
| 7b · Ouvir o ambiente (com Pular, 100%) | ![](crowdsourcing/prints/settings-contribute-review-clip-ambient-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-clip-ambient-mare-escuro.webp) |
| 8 · Revisão final agrupada e numerada | ![](crowdsourcing/prints/settings-contribute-review-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-mare-escuro.webp) |
| 8 · Revisão final · página inteira | ![](crowdsourcing/prints/settings-contribute-review-full-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-review-full-mare-escuro.webp) |
| 9 · Enviando (sessão 100% + envio 62%) | ![](crowdsourcing/prints/settings-contribute-uploading-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-uploading-mare-escuro.webp) |
| 10 · Recibo novo em destaque (logo após enviar) | ![](crowdsourcing/prints/settings-contribute-sent-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-sent-mare-escuro.webp) |
| 10 · Recibo novo em destaque · página inteira | ![](crowdsourcing/prints/settings-contribute-sent-full-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-sent-full-mare-escuro.webp) |
| 10b · Recibos no histórico (ao reabrir o app) · página inteira | ![](crowdsourcing/prints/settings-contribute-sent-history-full-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-sent-history-full-mare-escuro.webp) |

### Exceções e diálogos

| Tela | Creme claro | Maré escuro |
| --- | --- | --- |
| Clipe rejeitado | ![](crowdsourcing/prints/settings-contribute-rejected-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-rejected-mare-escuro.webp) |
| Erro no envio | ![](crowdsourcing/prints/settings-contribute-error-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-error-mare-escuro.webp) |
| Descartar sessão? | ![](crowdsourcing/prints/settings-contribute-cancel-session-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-cancel-session-mare-escuro.webp) |
| Apagar esta contribuição? | ![](crowdsourcing/prints/settings-contribute-delete-confirm-creme-claro.webp) | ![](crowdsourcing/prints/settings-contribute-delete-confirm-mare-escuro.webp) |

Sem preview própria: diálogo **Enviar usando dados móveis?** (mesmo `LumeConfirmDialog` dos outros
dois), reprodução ativa (**Ouvir** vira **Parar**) e permissão de microfone negada.

## Pendências (fora do PR #103)

- Backend/ingestão Firebase no branch/PR do owner B (`tools/voice-pilot-firebase/`, head `ea3429f`),
  projeto `lume-android-assistant` (Blaze ativo): falta deploy/smoke real; `PRIVACY_FACTS.md`
  conferido; PR #104 (endpoint próprio) fechado como superado.
- Play Console manual: publicar a política v1.6 no GitHub Pages, salvar URL/e-mail/site, Data
  Safety (matriz de `docs/play-store/README.md`), Play Integrity/App Check/faixa interna e SHA-256
  do Play App Signing; anotar no PR.
- Validação em aparelho (A32) dos limiares locais, microfone real e fluxo completo via faixa
  interna da Play (release-smoke com sideload não passa no App Check); U-21/U-22 com fakes verdes
  no emulador API 37 em 28/12/2026; prints das telas de contribuição regenerados no mesmo
  emulador (Creme/Maré) em 30/12/2026 para os ajustes da issue #121.
