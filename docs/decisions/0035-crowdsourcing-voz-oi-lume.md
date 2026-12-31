# ADR 0035 — Crowdsourcing de voz "oi, Lume": piloto opt-in, Firebase Blaze e dados privados

- **Status:** em andamento — **PR #103 (app + legal/PR C) migrado para Firebase Blaze** no branch
  `openchamber/crowdsourcing-75`, com revisão única final do Lume aprovando a base e **OK final
  pendente dos últimos alinhamentos de texto/projeto**. Página opt-in em Configurações › Sobre ("Ajude a melhorar o “oi, Lume”"), oculta sem
  configuração Firebase completa; consentimento **`piloto-2026-12-31-v4`**, política **v1.6** +
  `.html` regenerado, sessão guiada com **18 clipes obrigatórios (5 “oi, Lume” + 13 frases
  parecidas/hard negatives) + ambiente opcional**, validação local, ZIP + manifesto técnico pseudonimizado,
  upload Firebase (Auth anônimo + App Check/Play Integrity + Functions `prepare`/`complete`/`delete`
  em `us-east1` + PUT OkHttp na URL V4 assinada), recibos com `batch_id` completo/cópia e
  exclusão. Testes JVM, guardrail, previews/prints e U-21/U-22 no emulador API 37; A32/faixa interna
  e projeto Firebase `lume-android-assistant` (Blaze ativo), backend head `ea3429f`; deploy,
  release 0.1.10 e smoke real no A32 validados em 31/12/2026 ([ADR 0036](0036-migracao-us-east1-cota-free.md),
  issue #129); política v1.6 publicada no mesmo URL e Data Safety mantido sem mudança (decisão do
  usuário em 31/12/2026).
- **Decisões fechadas em 28/12/2026:** licença **CC0 1.0** nos lotes aceitos; **áudio bruto privado
  e NÃO publicado**; backend **Firebase Blaze** (Storage + Auth anônimo + App Check/Play Integrity +
  Firestore + Functions + Logging, região **`us-east1`**), com ciência de billing/cartão do
  Google Cloud pelo usuário; **PR #104 (endpoint HTTPS próprio/NPM/Cloudflare/Tailscale) fechado
  como superado**, preservado como referência histórica; convite opcional desligado por padrão
  (campo `invite` do `prepare`, não mais header HTTP); `schema_version=1`.
- **Backend Firebase (owner B):** implementado no branch `openchamber/crowdsourcing-75-firebase`
  (head `ea3429f`, PR draft #105), com `tools/voice-pilot-firebase/PRIVACY_FACTS.md` conferido
  contra a política v1.6/consentimento v4/ADR. Projeto Firebase **`lume-android-assistant`** (Blaze
  já ativo); deploy e smoke real no A32 via faixa interna **validados** no release 0.1.10 (lote em
  quarentena de 18 clipes/643.418 bytes recebido no bucket novo em `us-east1`, sem erro de
  App Check/permissão; provedor Anonymous, vínculo Play Integrity/App Check e 3 SHA-256 do app
  `com.tiago.lume` no caminho); política v1.6 publicada no GitHub Pages no mesmo URL e Data Safety
  mantido por decisão do usuário em 31/12/2026; resta o OK final do Lume. Nada de áudio/dado privado no repo/PR/issue/log.
- **Emenda 30/12/2026 (migração de região/cota free):** o backend foi migrado de
  `southamerica-east1` para **`us-east1` (EUA)** para recuperar a cota gratuita do Firebase
  (Firestore recreado com `freeTier=true`, bucket dedicado novo
  `lume-android-assistant-voice-pilot-audio-use1`, Functions/Scheduler/Logs/Artifact Registry em
  `us-east1`, recursos antigos removidos), com consentimento **v4** (`piloto-2026-12-31-v4`) e
  política **v1.6** (transferência internacional/LGPD art. 33). Decisão, trade-off e quotas no
  [ADR 0036](0036-migracao-us-east1-cota-free.md) e issue
  [#129](https://github.com/tiheat/lume-android-assistant/issues/129); as menções operacionais
  abaixo já refletem `us-east1`.
- **Registrado em:** 26/12/2026 (emenda Firebase em 28/12/2026; jornada de gravação validada em 30/12/2026; migração us-east1 em 30/12/2026; smoke real A32/release 0.1.10 e política v1.6/Data Safety em 31/12/2026)
- **Issues:** [#75](https://github.com/tiheat/lume-android-assistant/issues/75) (crowdsourcing de
  voz); [#91](https://github.com/tiheat/lume-android-assistant/issues/91) (retreino v5/v6);
  [#121](https://github.com/tiheat/lume-android-assistant/issues/121) (jornada de UI: revisão
  agrupada/numerada, progresso da sessão e recibo novo em destaque; implementada no
  [PR #122](https://github.com/tiheat/lume-android-assistant/pull/122))
- **Relacionado:** [ADR 0027](0027-wake-word-oi-lume-microwakeword.md) (wake word microWakeWord,
  dados e licenças), [ADR 0014](0014-https-rede.md) (HTTPS obrigatório em release), [ADR 0034](0034-configuracoes-hub-e-escuta.md)
  (Configurações em hub + páginas), [ADR 0002](0002-segredos-identidade.md) (segredos e privacidade),
  [ADR 0018](0018-sentry.md) (sem áudio em Sentry/logs)
- **Evidências (código e docs atuais):** [AudioCapture.kt](../../app/src/main/java/com/tiago/androidassistant/audio/AudioCapture.kt)
  (`AudioRecord` 16 kHz mono PCM16 e fan-out), [MicroWakeWord.kt](../../app/src/main/java/com/tiago/androidassistant/audio/wake/MicroWakeWord.kt),
  [SettingsScreen.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsScreen.kt),
  [SettingsPages.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsPages.kt),
  [SettingsViewModel.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsViewModel.kt),
  [SettingsModels.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsModels.kt),
  [ContributionModels.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionModels.kt),
  [ContributionAnalyzer.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionAnalyzer.kt),
  [ContributionManifest.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionManifest.kt),
  [ContributionZip.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionZip.kt),
  [ContributionFirebaseProtocol.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionFirebaseProtocol.kt),
  [FirebaseContributionCaller.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/FirebaseContributionCaller.kt),
  [ContributionSignedUrlUploader.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionSignedUrlUploader.kt),
  [ContributionPreferences.kt](../../app/src/main/java/com/tiago/androidassistant/data/ContributionPreferences.kt),
  [AndroidContributionBackend.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/AndroidContributionBackend.kt),
  [VoiceContributionPage.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/VoiceContributionPage.kt),
  [VoiceContributionState.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/VoiceContributionState.kt),
  [strings_contribution.xml](../../app/src/main/res/values/strings_contribution.xml),
  [docs/legal/privacy-policy.md](../legal/privacy-policy.md),
  [docs/play-store/README.md](../play-store/README.md),
  [tools/wakeword/DATA_SOURCES.md](../../tools/wakeword/DATA_SOURCES.md),
  [docs/design/crowdsourcing.md](../design/crowdsourcing.md), testes
  `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionFirebaseGatewayTest`, `ContributionSignedUrlUploaderTest`,
  `ContributionContractTest`, `ContributionPreferencesTest`, `VoiceContributionViewModelTest`,
  `VoiceContributionDeviceTest` (U-21/U-22), `ClipPlayerDeviceTest` (issue #123).

## 0. Decisão final Firebase (emenda 28/12/2026 — substitui o backend próprio)

- **Arquitetura:** projeto Firebase dedicado no **Blaze**; **Firebase Auth anônimo** (UID persistente
  pseudônimo; servidor guarda só `contributor_id`/`owner_hmac` em HMAC, nunca UID cru nos metadados),
  **App Check Play Integrity** em release (debug provider só em debug/emulador; token/secret fora do
  git), **Cloud Functions 2nd gen** Python 3.12 em `us-east1` (`prepareContribution`,
  `completeContribution`, `deleteContribution`; retenção por função agendada), **Cloud Firestore**
  Native em `us-east1`, **Cloud Storage** dedicado em `us-east1` (Uniform access,
  PAP enforced, **sem soft delete (retenção 0)**, sem versionamento/retention), **Cloud Logging** de aplicação em bucket dedicado de **1 dia**, sem
  corpo/áudio/ZIP/token/URL assinada/convite, e logs de requisição do Cloud Run/Functions com
  `remoteIp` excluídos do sink `_Default` (Data Access audit logs não habilitados; Admin
  Activity/internos do Google seguem prazos próprios, até 400 dias); **PITR/backups agendados de
  Firestore desligados** (sem áudio em backup); GCS sem soft delete (retenção 0) nem versionamento;
  IP de rate limit só em HMAC com validade de 48 h; billing/cartão do Google Cloud assumidos pelo usuário, alerta de orçamento (ex.: US$
  5/mês) e guardrails de custo no backend.
- **Contrato único do app (sem SDK Firebase Storage):** consentimento → `signInAnonymously`
  preguiçoso (só após opt-in/consentimento, no primeiro envio) → App Check → `prepareContribution`
  (região `us-east1`; payload `batch_id`, `session_id`, `install_id`, `consent_version:
  piloto-2026-12-31-v4`, `zip_size`, `zip_sha256`, `delete_token`, `invite` opcional) → PUT binário
  do ZIP ≤ 8 MiB com o OkHttp existente na **URL V4 assinada** (headers exatos do servidor, sem
  token Firebase; `x-goog-if-generation-match: 0` + `x-goog-content-length-range`; **HTTP 412 =
  já enviado → chamar `completeContribution`**) → `completeContribution` (`batch_id`,
  `delete_token`; valida ZIP/manifesto/WAV/VAD/hashes/dedupe e devolve recibo ecoando
  `batch_id`/`delete_token`/estado) → recibo local; `deleteContribution` (`batch_id`,
  `delete_token`) apaga áudio/anonimiza antes do snapshot ou devolve `SNAPSHOTTED`. Retry manual
  reusa os mesmos IDs/token/ZIP/hash; `sha_mismatch`/upload incompleto (`UPLOAD_INCOMPLETE`) e
  objeto ausente mantêm `pending_upload` e permitem reenviar o mesmo `batch_id`; `rejected`/`deleted`
  devolvem `DUPLICATE`; erros de App Check enforcement sem details (`unauthenticated`/`permission
  denied`) refazem o login anônimo uma vez e depois mostram falha `APP_CHECK`; `resource-exhausted`
  por `max_instances` é retentável (`RATE_LIMITED`). Falhas do app: `APP_CHECK`, `UNAUTHENTICATED`,
  `CONSENT_VERSION`, `BAD_REQUEST`, `BAD_MANIFEST`, `BAD_ZIP`, `BAD_AUDIO`, `UPLOAD_INCOMPLETE`
  (além de `TOO_LARGE`, `RATE_LIMITED`, `INVITE_REQUIRED`, `DUPLICATE`, `UNAVAILABLE`, `SERVER`,
  `TIMEOUT`, `NETWORK`, `PROTOCOL`, `FORBIDDEN`, `NOT_FOUND`), todas com string pt-BR.
- **Build/ocultação:** sem `google-services.json` obrigatório; configuração pública injetada no
  build via `BuildConfig`/Gradle property/env/local.properties (`voiceFirebaseProjectId`,
  `voiceFirebaseApplicationId`, `voiceFirebaseApiKey`, `voiceFirebaseGcmSenderId`,
  `voiceFirebaseStorageBucket`, `voiceFirebaseRegion` default `us-east1`,
  `voiceContributionInvite` opcional); qualquer
  campo essencial vazio = `configured=false` e linha/página ocultas (CI/forks sem config). Firebase
  inicializado manualmente com `FirebaseOptions` de forma preguiçosa; `ContributionAppCheck` tem
  implementações debug (Debug provider, dependência só `debugImplementation`) e release (Play
  Integrity). `okhttp` continua no PUT assinado e no resto do app; **sem `firebase-storage`**.
- **Textos/legal:** `consent_version` v4 `piloto-2026-12-31-v4`; política **v1.6** + `.html`
  (`build-html.py --check`); consentimento/strings citam Firebase/Google LLC como subprocessador e
  componentes (Auth anônimo/UID, App Check/Play Integrity, Cloud Storage, Cloud Functions, Cloud
  Firestore, Cloud Logging), região `us-east1`, transferência internacional, UID anônimo
  persistente pseudônimo ligado aos lotes (linguagem “pseudonimizado/sem dados diretos de
  identidade”, não “sem dados pessoais” quando há UID), o que muda em “não recebe áudio” (conversa vs
  contribuição opt-in) e “sem conta” (sem login/e-mail/senha, mas conta anônima Firebase), retenção
  24 h/7 d/30 d/90 d pós-fim (teto de piloto 90 d → áudio ≤ 180 d do início), +90 d apaga usuários
  anônimos do Auth e destrói/rotaciona HMAC do UID, manifesto sanitizado/índices HMAC/tombstones/
  hashes 2 anos, backups/export local com a mesma purga, canal manual LGPD pós-snapshot (apaga áudio
  bruto na nuvem/export local e exclui de snapshots futuros, sem “desaprendizado”), CC0 1.0 × áudio
  bruto privado coerentes, Sentry sem áudio. Data Safety atualizado no `docs/play-store/README.md` e
  §13; `PRIVACY_FACTS.md` do backend conferido (head `ea3429f`).
- **Histórico:** o backend próprio/NPM/Tailscale/Cloudflare e o PR #104 (fechado como superado)
  permanecem apenas como referência nas seções marcadas como históricas abaixo.

## 1. Contexto e objetivo

A wake word própria **"oi, Lume"** usa microWakeWord (Apache-2.0; v3 integrado como experimental).
O treino até aqui usou dados sintéticos e públicos permissivos (ADR 0027). A coleta real no A32
mostrou dois gargalos que só dados reais variados resolvem: recall a ~1 m/em ambiente com TV
(~25–35% no v3 a 0,5) e **falsos aceites em frases parecidas** ("lume", "volume", "oi, Luma",
"o lume" — 18 disparos em 2 min no v3). O v5 melhorou o recall da voz do usuário (40/40 held-out)
mas piorou/estagnou os falsos aceites e não generaliza para vozes nunca vistas; o próximo passo
(**v6e**) precisa de positivos e negativos reais de **mais vozes, aparelhos e sessões**.

Este ADR entrega a especificação executável do **piloto opt-in de crowdsourcing** (Fase 1 da #75):
fluxo no app, consentimento, dados pedidos, validação local e no servidor, manifesto técnico
pseudonimizado (sem dados diretos de identidade no arquivo: nome, e-mail, conta, localização, IP),
formato de lote, armazenamento/exclusão, splits, plano v6e, orçamento zero, abuso e critérios de
aceite. O app, o backend e o Home Assistant **não** são alterados nesta fase.

## 2. Viabilidade do backend (26/12/2026, leitura apenas — HISTÓRICO, superado pelo §0)

> **Nota:** a comparação abaixo é histórica (backend próprio atrás do NPM com orçamento zero). A
> decisão final de 28/12/2026 é o **Firebase Blaze** (§0); NPM/Tailscale/Cloudflare e o PR #104 não
> são usados.

### Infraestrutura existente observada

- O HA da casa roda o **Nginx Proxy Manager 4.2.0** nas portas 80/443 com certificados wildcard
  Let's Encrypt já emitidos para o domínio interno do usuário (validade até fev/mar de 2027) e
  dezenas de hosts proxied para containers/add-ons. Exemplo: o host interno do LiteLLM aponta para
  o container do LiteLLM na porta 4000.
- O app chega ao LiteLLM do usuário por **HTTPS** (release recusa HTTP; ADR 0014) numa URL base
  configurada nas Configurações; o projeto não tem servidor próprio hoje e não recebe conversas.
- O domínio interno tem registro A público apontando para o IP privado da LAN (DNS only): de fora
  de casa o acesso é pela **LAN/Tailscale**, não pela internet aberta. Não há `cloudflared` nem
  Tailscale rodando no host do HA (só o que o host/roteador possivelmente expõe); a skill do HA
  registra o uso de Tailscale para acesso remoto.
- Host do HA com ~26 GB livres (~88% usado), Python 3 com biblioteca padrão (sem `yaml`/
  `aiohttp`); sem Redis/banco dedicado novo para o piloto.
- O NPM é a borda TLS do host; hosts novos ficam sem Authelia (o portal de login é do usuário) e
  podem usar o certificado wildcard existente. O NPM não tem API utilizável
  para automação (mudança de host = banco SQLite + `.conf` + `nginx -t/reload`), mas isso é setup de
  infra, fora do código do app.

### Comparação das opções

| Opção | Custo/cartão | Prós | Contras | Veredito |
| --- | --- | --- | --- | --- |
| **Servidor próprio no HA atrás do NPM** | **R$ 0, sem cartão** (infra existente; disco ~< 1 GB no piloto) | HTTPS já resolvido pelo wildcard; dados ficam sob controle do desenvolvedor (já é o controlador da política); sem terceiro novo; Python stdlib basta; exclusão por lote controlada; sem Blaze | Precisa de um serviço/container novo + host no NPM (mudança de infra fora desta fase); alcance externo exige Tailscale ou túnel gratuito; precisa endurecer limites/rate limit (endpoint sem conta); disco do HA está em 88% | **Recomendado**, com endpoint sem conta só de upload/health/delete por recibo |
| **Firebase Storage + Auth anônimo + App Check (Blaze)** | Exige **conta de faturamento/cartão** (Blaze); cota gratuita de 5 GB/5.000 uploads/mês em `us-central1`, `us-west1` ou `us-east1`, depois cobra | Escala, regras prontas, App Check (Play Integrity) | Contraria o requisito de orçamento zero sem cartão; adiciona Google como subprocessador e declaração de compartilhamento/Data Safety; mais uma conta/projeto para manter; não resolve moderação/validação (Admin SDK/Cloud Functions também exigem Blaze) | **Descartado para o piloto** salvo decisão explícita do usuário |
| Cloudflare R2 / Workers / HF | Free tier pode exigir cartão/R2; HF é só depois | Boa escala | Cartão/limites e terceiro novo; não é necessário para 5–10 testadores | Adiar para depois do piloto, se houver dataset público |
| **Cloudflare Tunnel** (ingresso para o servidor próprio) | Free, sem cartão; requer a conta Cloudflare do usuário e autorização para criar túnel/DNS | Dá uma URL HTTPS pública para testadores sem Tailscale, sem abrir porta no roteador | Mais um componente e conta a configurar; a Cloudflare pode processar metadados de conexão e atuar como proxy reverso/TLS (o TLS pode terminar na Cloudflare, que pode acessar o tráfego); se escolhido, atualizar política/Data Safety e avaliar TLS ponta a ponta ou Tailscale | **Alternativa de ingresso** se os testadores não estiverem no Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o conteúdo |

### O que falta para receber uploads (fora desta fase; só leitura agora)

1. **Decidir o alcance externo** (cartão aberto): testadores no Tailscale (menos exposição, mas exige
   instalar Tailscale e compartilhar o nó) × Cloudflare Tunnel gratuito para testadores fora de casa.
   Sem isso, o endpoint atrás do NPM só funciona na LAN/Tailscale.
2. **Serviço de ingestão** (novo container/add-on no HA ou script no host, com volume em `/share/lume-voice-pilot`,
   fora de qualquer repo), atrás de um host novo do NPM (ex.: `voz.<domínio-interno>` —
   nome a confirmar), TLS wildcard, **sem Authelia**, sem listagem, com limites e rate limit; logs
   sem corpo, sem áudio, sem IP persistido.
3. **Endpoints** (contrato na seção 7): `POST /v1/voice-contributions` (zip bruto, ≤ 8 MB),
   `DELETE /v1/voice-contributions/{batch_id}` (com recibo/token de exclusão),
   `GET /healthz`; nenhum endpoint de leitura pública.
4. **Rotina administrativa** de validação/quarentena/moderação e geração de snapshot
   (`tools/voice-pilot/`), rodando no Mac ou no servidor, com dados fora do git.
5. **Capacidade e backup**: ~10 testadores × 1 contribuição (~1–2 MB) = < 50 MB; monitorar os 26 GB
   livres do HA e aplicar cota do diretório; snapshot privado fora do git.
6. **Revisão do lead Lume** (ver seção 13) antes do merge do PR do app.

## 3. Decisão proposta (resumo)

## 3. Decisão final (resumo)

1. **Opt-in explícito, desligado por padrão**, na página própria em Configurações › **Sobre**
   ("Ajude a melhorar o “oi, Lume”"), sem controle na tela principal (ADR 0034). Linha e página
   ficam **ocultas** quando a configuração Firebase está incompleta (sem estado "indisponível" e
   sem permitir opt-in/consentimento). Só envia quando o usuário toca **Enviar contribuição**; sem
   envio automático, em background ou por WorkManager.
2. **Sessão curta guiada (~1–2 min):** 5 "oi, Lume" (3 perto ~30 cm + 2 a ~1 m), 13 negativas
   parecidas hard-negative ("lume", "o lume", "ei, lume", "volume", "o volume", "oi, Luma",
   "oi, Lula", "oi, Lucas", "oi, Luana", "oi, ilumina", "liga a luz", "apaga a luz", "oi, tudo bem")
   e **opcional** 3 s de ambiente/TV; revisão antes de enviar (ouvir, regravar, apagar cada clipe).
3. **Mesmo caminho de captura do KWS:** `AudioCapture` (`AudioRecord` 16 kHz mono PCM16) com a
   tela aberta; WAV PCM16 16 kHz mono; sem serviço em primeiro plano novo.
4. **Validação local** de nível, clipping, duração e VAD antes de aceitar cada clipe; motivo
   legível e "Gravar de novo".
5. **Um lote = um ZIP** (`manifest.json` + `clips/*.wav`), manifesto técnico **pseudonimizado, sem
   dados diretos de identidade no arquivo** (nome, e-mail, conta, localização, IP), ligado ao UID
   anônimo persistente do Firebase Auth/HMAC no servidor; envio **com conta anônima Firebase**
   (sem login/e-mail/senha), Wi-Fi-only por opção, upload só em primeiro plano.
6. **Backend Firebase Blaze** (Auth anônimo + App Check/Play Integrity + Functions + Firestore +
   Storage + Logging em `us-east1`, billing/cartão cientes) com validação no servidor,
   hash/dedupe, quarentena e moderação; dados privados fora do git; exclusão por lote antes do
   snapshot e canal manual LGPD depois.
7. **Licença e áudio fechados:** **CC0 1.0** nos lotes aceitos e **áudio bruto privado/não
   publicado**; publicação futura de derivados é condicional e não prometida.
8. **Splits por contribuidor (HMAC do UID) + sessão** com held-out; **v6e** treinado/avaliado
   depois do piloto; orçamento em centavos (Blaze com alerta de orçamento, teto global e limites).

## 4. Fluxo no app (Configurações)

Nova página `CONTRIBUTE` em Configurações (nome visível: "Ajude a melhorar o “oi, Lume”"),
dentro do grupo existente **Sobre** (não há grupo "Lume" novo; a linha fica junto de "Sobre o
Lume"), com selo de estado (`Desligado` / `Consentimento pendente` / `Pronto` / `Enviando…` /
`Enviado`). **Quando a configuração Firebase do build está incompleta (ou o backend injetado não
está configurado), a linha do hub e a página ficam ocultas**: `SettingsViewModel` redireciona a
rota `CONTRIBUTE` para o hub, ignora `open(CONTRIBUTE)`, `setContributionOptIn`/`acceptConsent` e
`SettingsPageContent` não compõe a página; não há aviso "indisponível". **Sem** controles na tela
principal. Componentes e tokens só do Design System (`ui/designsystem`); novos componentes só se
necessários e com preview.

1. **Abertura:** explicação curta do que é, para que serve (melhorar a wake word "oi, Lume",
   experimental), que é voluntário e que nada é gravado/enviado sem consentimento. Chave de opt-in
   `voice_contribution_opt_in` (padrão `false`). Ligar não grava nem envia nada ainda.
2. **Consentimento (versão `piloto-2026-12-31-v4`):** texto completo (seção 5) rolável, com
   **Ler a política de privacidade** (link para `settings_about_privacy_url`, seção 5 em
   `strings_contribution.xml`), checkbox "Li e aceito contribuir com a minha voz" e botão
   **Aceitar e continuar**; guardar versão aceita e data no aparelho; revogar desliga o opt-in e
   apaga rascunhos locais. Se o texto/versão mudar, pedir consentimento de novo. Cartões de escolha
   (seção 14) só entram se o lead decidir mudar os defaults (por ora CC0 + áudio privado).
3. **Pré-requisitos:** permissão `RECORD_AUDIO` (se negada — negada no pedido do Android ou sem
   permissão — mostrar feedback de erro com **Abrir ajustes**; não pedir outras permissões);
   verificar espaço livre mínimo (ex.: 20 MB) e microfone disponível; aviso "grave em lugar
   silencioso, só a sua voz; sem terceiros falando".
4. **Sessão guiada (~1–2 min)** — **design validado pelo usuário em 30/12/2026** (base no modo
   foco; ajustes da issue [#121](https://github.com/tiheat/lume-android-assistant/issues/121)):
   durante gravar/revisar/enviar a página entra em modo foco (só o passo atual), o progresso aparece
   também ao ouvir o clipe e o recibo mostra a data local; jornada, prints e decisões em
   [`../design/crowdsourcing.md`](../design/crowdsourcing.md#jornada-de-gravação-validada-pelo-usuário-em-30122026): uma tela por clipe, com a frase/condição em destaque
   ("Diga: **oi, Lume** — perto do celular, ~30 cm"), contador ("Clipe N de 18" ou "Ambiente
   (opcional)") com **barra de progresso da sessão** (`LumeProgressBar`, percentual visível e
   `contentDescription` "Progresso da sessão: N%", contando só os 18 clipes obrigatórios), medidor
   de nível em tempo real, parada automática (frase até 5 s; ambiente 3 s) ou botão parar. O
   auto-stop agenda ticks limitados ao tempo restante (nunca passa de `maxDurationMs`) e o PCM é
   truncado em `maxDurationMs * 16` amostras antes de validar (evita `TOO_LONG` por arredondamento
   de tick). Depois de cada clipe: **Ouvir**, **Gravar de novo** (descarta/**apaga** o clipe atual e
   regrava o mesmo passo), **Usar**; no ambiente opcional também **Pular/Apagar** (pode enviar sem
   ele). A ordem pedida é: 3 positivos perto → 2 positivos a ~1 m → 13 negativas hard-negative
   agrupadas por família fonética ("lume", "o lume", "ei, lume", "volume", "o volume", "oi, Luma",
   "oi, Lula", "oi, Lucas", "oi, Luana", "oi, ilumina", "liga a luz", "apaga a luz", "oi, tudo
   bem") → ambiente (opcional). Positivos e negativas são obrigatórios para habilitar o envio.
   Pausa/cancelar descarta só os clipes não salvos.
5. **Revisão da sessão:** barra de progresso da sessão (18 de 18) e lista **agrupada e numerada**
   por tipo: Positivos perto do celular (1–3), Positivos a ~1 m (4–5), Frases parecidas (negativas)
   (6–18) por família fonética ("lume", "volume", "Luma, Lula, Lucas, Luana", "ilumina",
   "liga/apaga a luz", "tudo bem") e **Ambiente (opcional)** em seção própria por último, sem
   número e fora da contagem 1–18; cada clipe mostra "Clipe N · rótulo" com o mesmo N do passo.
   Duração, botão para ouvir cada um, **Regravar** individual (apaga e grava só aquele clipe; os
   demais e o ambiente continuam e o app volta direto à revisão final ao usar o novo clipe; para o
   ambiente, idem) e **Apagar** o ambiente opcional; **Enviar contribuição** no fim. Opção **Enviar
   só no Wi-Fi** (padrão ligado); com ela desligada e rede móvel, confirmar "Enviar usando dados
   móveis?".
6. **Envio (primeiro plano apenas):** depois do opt-in/consentimento, no primeiro envio o app
   inicializa o Firebase (config BuildConfig), instala o App Check (Play Integrity em release;
   debug provider só em debug/emulador), faz `signInAnonymously` preguiçoso (UID persistente
   pseudônimo; sem UI de login) e chama `prepareContribution` em `us-east1` com
   `batch_id`/`session_id`/`install_id` (UUIDs v4 gerados antes da 1ª tentativa),
   `consent_version` v4, tamanho/SHA-256 do ZIP, `delete_token` (hex ≥128 bits) e `invite` opcional
   (`VOICE_CONTRIBUTION_INVITE`, vazio = omite). Recebe uma URL V4 assinada de PUT (10 min,
   `x-goog-if-generation-match: 0`, `x-goog-content-length-range: 0,8388608`) e envia o ZIP pelo
   OkHttp existente (sem token Firebase, progresso/cancelamento, HTTPS, sem retry oculto). HTTP
   **412** significa "já enviado" e o fluxo segue para `completeContribution` (`batch_id` +
   `delete_token`), que valida e devolve o recibo ecoando `batch_id`/`delete_token`/estado; erro
   transitório (`UPLOAD_INCOMPLETE`/`sha_mismatch`/objeto ausente) mantém o mesmo `batch_id` e o
   retry manual reenvia o mesmo lote/ZIP/hash/token (se o conteúdo dos clipes mudar, novos IDs são
   gerados). Durante o envio o cartão mostra o progresso da sessão (18 de 18) e a barra de envio
   ("Enviando contribuição: N%"). Sucesso: guardar localmente o recibo (`batch_id` + `delete_token`
   + data) e apagar os WAVs/rascunho locais; mostrar no **topo da página, acima do
   opt-in/privacidade e dos recibos antigos**, o recibo novo em destaque (`LumeCard` selecionado,
   selo "Recibo novo", heading "Contribuição enviada") com data/hora, `batch_id` completo
   (copiável) e opção **Apagar contribuição**; o destaque é só de sessão (em memória: sobrevive à
   rotação/navegação e some ao iniciar outra sessão, apagar o recibo ou reabrir o app/recriar o
   processo) e o recibo continua no histórico **Contribuições enviadas** sem duplicar o destacado.
   Falhas mapeadas (`APP_CHECK`, `UNAUTHENTICATED`,
   `CONSENT_VERSION`, `BAD_REQUEST`, `BAD_MANIFEST`, `BAD_ZIP`, `BAD_AUDIO`, `UPLOAD_INCOMPLETE`,
   etc.) mostram motivo curto e mantêm os clipes na revisão.
7. **Remover contribuições:** lista local (histórico) dos recibos com `batch_id` completo, **Copiar
   código** e **Apagar contribuição** → `deleteContribution` (`batch_id` + token); o servidor apaga
   áudio e anonimiza antes do snapshot; se já entrou em snapshot (`SNAPSHOTTED`), o app explica o
   canal manual de privacidade por e-mail com o `batch_id` (apaga áudio bruto na nuvem/export local
   e exclui de snapshots futuros, sem “desaprender” modelo treinado). O recibo destacado também tem
   as mesmas ações; apagá-lo limpa o destaque e preserva os demais recibos.
8. **Desligar opt-in:** para de oferecer a sessão; cancela **qualquer envio em andamento**
   (`contributionUploadJob` é cancelado, callbacks/progresso tardios são ignorados por geração e
   fase) e apaga rascunhos locais; não apaga recibos de lotes já enviados. Sem nova gravação até
   ligar/consentir de novo.
9. **Acessibilidade:** a rejeição local é anunciada como região viva assertiva + heading; o
   medidor de nível tem rótulo ("Nível do microfone: N%"); a barra de progresso da sessão tem
   rótulo ("Progresso da sessão: N%") e o contador "Clipe N de 18" continua visível ao gravar e ao
   ouvir o clipe; a revisão do clipe, a revisão final (seções como headings), o recibo novo e o
   envio têm headings; o progresso de envio é rotulado; o código do lote é copiável (clipe marcado
   sensível).

Persistência local (DataStore/arquivo privado): `opt_in`, `consent_version`, `consent_accepted_at`,
`wifi_only` (padrão `true`), `install_id` (UUID v4 aleatório persistente no aparelho, sem vínculo
com conta/Sentry/serial/Android ID, usado para rate limit/limite de abuso e splits), recibos
(`batch_id`, `delete_token`, `submitted_at`) e o rascunho da sessão **em memória** no
`ViewModel` (sobrevive à rotação e a erro/cancelamento de envio; persistir em
`filesDir/contribute/draft` para sobreviver à morte do processo ficou pendente, §15).
`allowBackup=false` já cobre o backup; o SDK do Firebase Auth guarda o UID anônimo no
armazenamento do app (limpar dados/reinstalar gera novo UID e perde os recibos locais).

## 5. Texto de consentimento (implementado; fonte de verdade em `strings_contribution.xml`)

## 5. Texto de consentimento (versão `piloto-2026-12-31-v4`)

Fonte de verdade: `strings_contribution.xml` (`contribution_consent_body`), mostrado no cartão
**Consentimento** com o link **Ler a política de privacidade** (política v1.6). O aceite das versões
anteriores (`piloto-2026-12-28-v2` e `piloto-2026-12-26-v1`) é inválido e pede novo consentimento.
Pontos obrigatórios do texto v3:

- contribuição voluntária, 18+, só a própria voz, 18 clipes obrigatórios (5 “oi, Lume” e 13 frases
  parecidas) + ambiente opcional;
- **Firebase/Google LLC como subprocessador/operador** e componentes **Auth anônimo (UID), App
  Check/Play Integrity, Cloud Storage, Cloud Functions, Cloud Firestore e Cloud Logging**; região
  **`us-east1`** (Storage/Functions/Firestore) e **transferência internacional** inerente
  aos serviços globais do Google (termos/SCCs do Google Cloud);
- manifesto técnico **pseudonimizado, sem dados diretos de identidade no arquivo** (nome, e-mail,
  conta, localização, IP), enumerando `batch_id`/`session_id`/`install_id`, versão/app, wake
  model/hash, aparelho sanitizado/API, consentimento e métricas/hashes; o **UID anônimo persistente
  do Auth** é identificador pseudônimo ligado aos lotes (HMAC no servidor; não vai no manifesto/export);
- explicar o que muda em **“não recebe áudio”** (conversa continua no aparelho/servidor do usuário;
  contribuição opt-in vai ao Firebase/Google em nome do desenvolvedor e é acessada pelo backend) e
  **“sem conta”** (sem login/e-mail/senha; conta anônima Firebase criada só no primeiro envio; UID
  persistente; limpar dados/reinstalar gera novo UID e perde recibos locais);
- **CC0 1.0** nos lotes aceitos, **áudio bruto privado/não publicado**, publicação futura de
  derivados condicional sem prometer dataset/modelo abertos;
- retenção: incompleto 24 h; rejeitado 7 d; quarentena 30 d; **todo áudio** 90 d pós-fim do piloto
  (teto de 90 d → ≤180 d do início); +90 d apaga usuários anônimos do Auth e destrói/rotaciona o
  HMAC do UID; manifesto sanitizado/índices HMAC/tombstones/hashes de dedupe 2 anos pós-piloto
  (tombstones 2 anos da exclusão; em rejeitados 7 d e quarentena expirada 30 d o áudio é apagado e
  fica até +2 anos o registro técnico anonimizado do lote: batch_id, zip_sha256/clip_hashes, datas,
  consent.version/license, reason e delete_token_hash, sem áudio/IDs crus/HMACs/aparelho/API);
  backups/export local com a mesma purga; GCS sem soft delete (0)/
  versionamento, Firestore sem PITR/backups agendados, logs de app sem corpo/áudio/token/URL/
  convite em bucket de 1 dia e `remoteIp` excluído do sink `_Default` (Admin Activity/internos do
  Google até 400 dias); IP só em HMAC temporário de 48 h; Google/Firebase processa metadados de conexão;
- direitos: apagar pelo app antes do snapshot; **depois do snapshot**, canal manual por e-mail com
  `batch_id` apaga o áudio bruto (nuvem/export local) e exclui de snapshots futuros, sem
  “desaprendizado” de modelo treinado; revogar consentimento; Sentry continua sem áudio.

## 6. Dados pedidos na sessão

| Ordem | Tipo | Texto/Frase | Condição | Qtde | Duração alvo/limite |
| --- | --- | --- | --- | --- | --- |
| 1–3 | positivo | "oi, Lume" | perto (~30 cm) | 3 | ~0,8–1,5 s; máx. 5 s |
| 4–5 | positivo | "oi, Lume" | ~1 m | 2 | ~0,8–1,5 s; máx. 5 s |
| 6–18 | negativo | 13 frases parecidas hard-negative (tabela canônica abaixo) | perto (~30 cm), mesma voz/ritmo | 13 (1 de cada, nesta ordem) | máx. 5 s cada |
| 19 (opcional) | ambiente | — | ambiente normal ou TV/música, sem falas de terceiros | 0–1 | ~3 s (2,5–3,5 s aceito) |

- IDs de frase fixos no manifesto (`oi_lume`, `lume`, `o_lume`, `ei_lume`, `volume`, `o_volume`,
  `oi_luma`, `oi_lula`, `oi_lucas`, `oi_luana`, `oi_ilumina`, `liga_a_luz`, `apaga_a_luz`,
  `oi_tudo_bem`, `ambient`); nada de texto livre do usuário.
- **IDs e condições canônicos** (contrato fechado com o backend; é o que
  [`ContributionModels.kt`](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionModels.kt)
  emite e o que os testes conferem):

| Ordem | `id` | `kind` | `phrase_id` | `condition` | Arquivo no ZIP | Opcional |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `p1_near` | `positive` | `oi_lume` | `near` | `clips/p1_near.wav` | não |
| 2 | `p2_near` | `positive` | `oi_lume` | `near` | `clips/p2_near.wav` | não |
| 3 | `p3_near` | `positive` | `oi_lume` | `near` | `clips/p3_near.wav` | não |
| 4 | `p4_meter` | `positive` | `oi_lume` | `one_meter` | `clips/p4_meter.wav` | não |
| 5 | `p5_meter` | `positive` | `oi_lume` | `one_meter` | `clips/p5_meter.wav` | não |
| 6 | `n1_lume` | `negative` | `lume` | `near` | `clips/n1_lume.wav` | não |
| 7 | `n6_olume` | `negative` | `o_lume` | `near` | `clips/n6_olume.wav` | não |
| 8 | `n7_eilume` | `negative` | `ei_lume` | `near` | `clips/n7_eilume.wav` | não |
| 9 | `n2_volume` | `negative` | `volume` | `near` | `clips/n2_volume.wav` | não |
| 10 | `n8_ovolume` | `negative` | `o_volume` | `near` | `clips/n8_ovolume.wav` | não |
| 11 | `n3_luma` | `negative` | `oi_luma` | `near` | `clips/n3_luma.wav` | não |
| 12 | `n9_lula` | `negative` | `oi_lula` | `near` | `clips/n9_lula.wav` | não |
| 13 | `n10_lucas` | `negative` | `oi_lucas` | `near` | `clips/n10_lucas.wav` | não |
| 14 | `n11_luana` | `negative` | `oi_luana` | `near` | `clips/n11_luana.wav` | não |
| 15 | `n12_ilumina` | `negative` | `oi_ilumina` | `near` | `clips/n12_ilumina.wav` | não |
| 16 | `n5_ligaluz` | `negative` | `liga_a_luz` | `near` | `clips/n5_ligaluz.wav` | não |
| 17 | `n13_apagaluz` | `negative` | `apaga_a_luz` | `near` | `clips/n13_apagaluz.wav` | não |
| 18 | `n4_tudobem` | `negative` | `oi_tudo_bem` | `near` | `clips/n4_tudobem.wav` | não |
| 19 | `ambient` | `ambient` | `ambient` | `ambient` | `clips/ambient.wav` | sim (campo `ambient`; `null` se pulado) |

  **IDs/condições antigos do backend não são aceitos** no canônico: `p4_1m`/`p5_1m` (condição
  `1m`), `n3_oiluma` e `n4_oitudobem` devem ser alinhados pelo servidor para `p4_meter`/`p5_meter`
  (`condition: "one_meter"`), `n3_luma` e `n4_tudobem`; `ambient` continua fora de `clips`.
- Os 18 primeiros vão em `clips` **nesta ordem**; o 19º (`ambient`) é opcional e ocupa o campo
  `ambient` (objeto do clipe ou `null`), nunca `clips`.
- **Famílias de hard negatives (13 negativas; justificativa para o treino do v6e):** palavra
  isolada/contexto "lume" (`lume`, `o lume`, `ei, lume`); par mínimo "volume" (`volume`,
  `o volume`); vocativos "ei"/"o" (`ei, lume`, `o lume`, `o volume`); nomes com "Lu-"
  (`oi, Luma`, `oi, Lula`, `oi, Lucas`, `oi, Luana`); raiz "lum-" em comando (`oi, ilumina`);
  comandos com ritmo/"luz" (`liga a luz`, `apaga a luz`); "oi" + frase comum (`oi, tudo bem`).
  **"oi, lumi" é positivo e não entra nas negativas.** **Não subir o peso global de negativos**
  (lição do v4): o ganho deve vir da diversidade real de hard negatives por família, voz e sessão,
  sem piorar recall/FA de fala comum. A negativa "oi, tudo bem" e os comandos "liga a luz"/
  "apaga a luz"/"oi, ilumina" são frases comuns; "lume", "volume" e "oi, Luma" são os pares mínimos
  que mais disparam hoje (ADR 0027). A ordem agrupa por família fonética e evita viés de repetição.
- Total: ~30–45 s de fala + 3 s opcionais; com instruções e revisão, ~1–2 min.

## 7. Manifesto, lote e contrato do endpoint

### Formato do lote

- **Um ZIP por contribuição** (`application/zip`), sem senha, com exatamente:
  `manifest.json` na raiz e `clips/<id>.wav` (um WAV PCM16, 16 kHz, mono, cabeçalho RIFF mínimo;
  sem chunks extras de metadados).
- Limites no app e no servidor: ZIP ≤ **8 MB**; ≤ **20 entradas**; ≤ **40 MB descompactado**;
  cada WAV ≤ **1,5 MB** (≤ 5,2 s a 16 kHz mono 16-bit).
- Nome do arquivo enviado: `batch_id` (UUID v4 gerado no aparelho); o servidor ignora o nome e
  regrava com UUID próprio em quarentena.
- `manifest.json` (UTF-8, sem campos extras; strings com tamanho máximo e enums fechados):

```json
{
  "schema_version": 1,
  "batch_id": "6f1c2b7e-2a1d-4c55-9f3a-0b6f6f0e1a2b",
  "session_id": "c0a8012e-1b2c-4d3e-8f4a-5b6c7d8e9f00",
  "install_id": "0d6f8a2c-3b4e-4f5a-9c6d-7e8f9a0b1c2d",
  "consent": {
    "version": "piloto-2026-12-31-v4",
    "license": "CC0-1.0",
    "raw_audio": "private",
    "accepted_at": "2026-12-28T18:00:00Z"
  },
  "app": { "version_name": "0.1.7", "version_code": 107 },
  "wake_model": {
    "name": "oi_lume_v3",
    "sha256": "d54134d4b0667eb02ce2842b981059c737439cde251ae07d56b6a9bc71336706"
  },
  "device": { "model": "SM-A325M", "android_api": 33 },
  "capture": {
    "sample_rate_hz": 16000,
    "channels": 1,
    "encoding": "pcm_s16le",
    "source": "AudioRecord",
    "path": "kws_fanout"
  },
  "clips": [
    {
      "id": "p1_near",
      "kind": "positive",
      "phrase_id": "oi_lume",
      "condition": "near",
      "file": "clips/p1_near.wav",
      "duration_ms": 1180,
      "peak_dbfs": -6.2,
      "rms_dbfs": -24.1,
      "clipped_ratio": 0.0,
      "vad_speech_ms": 760,
      "sha256": "<sha256 dos bytes PCM16 little-endian do clipe>"
    }
  ],
  "ambient": null
}
```

- `install_id`/`session_id`/`batch_id` são UUID v4 **aleatórios**; `install_id` é persistente no
  aparelho e serve só para limite de abuso/rate limit e para dividir os conjuntos
  treino/validação/teste (splits), fica só no aparelho/servidor e nunca vai ao Sentry.
- `device.model`/`android_api` são técnicos (como no Sentry); `device.model` é sanitizado no app
  (`ContributionDeviceInfo.sanitizeModel`: `^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$`, primeiro caractere
  alfanumérico (pontuação inicial removida), até 63 chars, espaços colapsados,
  fallback `unknown`; ex.: `moto g(7) play` → `moto g7 play`) para caber na regex do servidor;
  **não** entram serial, `ANDROID_ID`, IMEI, operadora, localização, IP, nome, e-mail, conta,
  contatos, textos digitados, histórico, URL do servidor LLM, API key ou qualquer conteúdo das
  Configurações. `accepted_at` é UTC. `wake_model.sha256` vem de `MicroWakeWordModel.SHA256` (sem
  duplicar o hash em `ContributionPolicy`, evitando drift quando o v6e for empacotado).
- `clips` tem exatamente os 18 IDs canônicos obrigatórios na ordem da tabela do §6
  (`p1_near`, `p2_near`, `p3_near`, `p4_meter`, `p5_meter`, `n1_lume`, `n6_olume`, `n7_eilume`,
  `n2_volume`, `n8_ovolume`, `n3_luma`, `n9_lula`, `n10_lucas`, `n11_luana`, `n12_ilumina`,
  `n5_ligaluz`, `n13_apagaluz`, `n4_tudobem`), com `kind`/`phrase_id`/`condition`/`file` exatamente como naquela
  tabela; o ambiente opcional vai no campo `ambient` (objeto do clipe `ambient`/`ambient`/`ambient`
  ou `null`), como no exemplo acima; `capture.path` fixo `kws_fanout`; nada de campo livre.
- **Métricas, VAD e hash canônicos (servidor = `ContributionAnalyzer.kt`):** o servidor recalcula
  cada campo a partir do PCM16 do WAV usando exatamente o mesmo algoritmo de
  [`ContributionAnalyzer.kt`](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionAnalyzer.kt)
  (e não confia nos valores do manifesto):
  - `duration_ms = (n_amostras * 1000) / 16000` (divisão inteira; WAV 16 kHz mono PCM16);
  - `peak_dbfs`/`rms_dbfs`: `20*log10(linear)` com piso `-120,0` quando `linear <= 1e-6`
    (`peak = max|s|/32768`; `rms = sqrt(mean((s/32768)^2))`), arredondados a 1 casa decimal
    (`round(v*10)/10`);
  - `clipped_ratio`: amostras com `|s| >= 32112` (= `0.98*32767`) divididas pelo total,
    arredondado a 4 casas (`round(v*10000)/10000`); rejeita `CLIPPED` se `>= 0,01`;
  - `sha256`: SHA-256 dos **bytes PCM16 little-endian crus** do clipe (2 bytes por amostra), não do
    arquivo WAV;
  - **VAD por energia (`vad_speech_ms`)**: quadros de **20 ms** (`320` amostras; `q = n/320`, 0 se
    `q < 1`); dBFS RMS de cada quadro (piso `-120`); `floor = sorted_db[(q * 0.1).toInt()]`;
    `threshold = min(max(floor + 8.0, -55.0), peak_frame_db - 10.0)` limitado a no mínimo `-70.0`;
    quadro é fala se `db >= threshold && db > -40.0`; `vad_speech_ms = quadros_de_fala * 20`;
  - **Rejeições locais/servidor (mesmos limiares de `ContributionScript`):** `min/max` de duração
    por tipo (frase `300..5000 ms`; ambiente `2500..3500 ms`); em frase, `SILENT` se
    `peak_dbfs <= -60` ou `rms_dbfs <= -60`, senão `TOO_QUIET` se `peak_dbfs < -40` ou
    `rms_dbfs < -50`, e `NO_SPEECH` se `vad_speech_ms < 200`; em ambiente, `SILENT` se
    `rms_dbfs <= -60` e `SPEECH_IN_AMBIENT` se `vad_speech_ms * 100 > duration_ms * 80`
    (fala predominante). Ordem das rejeições: `TOO_SHORT`, `TOO_LONG`, `CLIPPED` e depois as do
    tipo.
  - O servidor compara os valores recalculados com o manifesto (esperado idêntico após o
    arredondamento; diferença de implementação em ponto flutuante aceita até ±0,1 dB em
    `peak/rms`, ±0,0001 em `clipped_ratio` e VAD exato em múltiplos de 20 ms) e aplica as mesmas
    rejeições antes da quarentena.
- **IDs/condições antigos do backend não são aceitos**: `p4_1m`/`p5_1m`/condição `1m`,
  `n3_oiluma` e `n4_oitudobem` devem ser migrados no servidor para `p4_meter`/`p5_meter`
  (`condition: "one_meter"`), `n3_luma` e `n4_tudobem`; qualquer lote com IDs fora da tabela do
  §6 é `BAD_MANIFEST`.
- O app não embute segredo de servidor; a configuração Firebase pública vem do build
  (`VOICE_FIREBASE_PROJECT_ID`, `APPLICATION_ID`, `API_KEY`, `GCM_SENDER_ID`, `STORAGE_BUCKET`,
  `REGION`, `VOICE_CONTRIBUTION_INVITE` opcional; sem `google-services.json` obrigatório; no CI de
  release vêm dos secrets do environment `release`: o `release.yml` repassa os seis ao build e o
  preflight os exige fora de `dry_run`, issue #119). Config incompleta =
  linha/página ocultas. A linha fica no hub de Configurações, grupo **Sobre**, logo acima de "Sobre o
  Lume" (não dentro da página Sobre). O convite opcional (não secreto, rotacionável) vai como campo `invite` no
  payload de `prepareContribution` (vazio = omitido), não em header HTTP; `delete_token` vai nos
  payloads dos callables e só o SHA-256 fica no servidor. `consent.version` é
  `piloto-2026-12-31-v4`; `schema_version` continua 1; SHA-256 do ZIP é enviado no `prepare` para
  idempotência/dedupe.

### Contrato Firebase (callables + URL assinada; fonte detalhada em `tools/voice-pilot-firebase/DESIGN.md`)

- **`prepareContribution`** (`us-east1`, Auth anônimo + App Check): recebe `batch_id`,
  `session_id`, `install_id`, `consent_version`, `zip_size`, `zip_sha256`, `delete_token` e
  `invite` opcional; valida formato/consentimento/convite/rate limit/teto global/idempotência.
  Devolve `pending_upload` com `upload = {method:"PUT", url: <V4 assinada 10 min>, headers
  (Content-Type application/zip; x-goog-if-generation-match: 0; x-goog-content-length-range:
  0,8388608), expires_at}`; para lote já em quarentena/aprovado com mesmo owner/token/hash,
  devolve recibo `{batch_id, delete_token, state, received_at, idempotent:true}` sem reabrir upload.
  Mesmo `batch_id` com token/hash/tamanho diferente, `rejected`/`deleted` ou `zip_sha256` já indexado
  em outro lote → `ALREADY_EXISTS`/`DUPLICATE`; ZIP > 8 MiB → `TOO_LARGE`.
- **PUT do ZIP:** OkHttp existente direto na URL V4 assinada, sem `Authorization`/token Firebase,
  corpo binário `application/zip` ≤ 8 MiB, headers exatos do `upload.headers`, progresso e
  cancelamento em primeiro plano, timeout 30 s, HTTPS obrigatório, sem redirects/retry oculto.
  HTTP 412 = objeto já existe (`if-generation-match: 0`) → seguir para `completeContribution`.
- **`completeContribution`:** recebe `batch_id` e `delete_token`; confere Auth/App Check,
  propriedade/HMAC, token hash em tempo constante e estado. Em `quarantine`/`approved` devolve o
  recibo idempotente `{batch_id, delete_token, state, reason, received_at, idempotent}`; em
  `pending_upload` baixa o objeto fixando a geração, verifica SHA-256/tamanho, valida ZIP/manifesto/
  WAV/VAD/métricas/hashes/dedupe, move para `quarantine/` e transaciona no Firestore, devolvendo
  recibo; objeto ausente/tamanho/`sha_mismatch` mantêm `pending_upload`, apagam o objeto inválido e
  devolvem `UPLOAD_INCOMPLETE` retentável (o app reenvia o mesmo `batch_id`); conteúdo inválido →
  `rejected` + `BAD_ZIP`/`BAD_MANIFEST`/`BAD_AUDIO`/`CONSENT_VERSION`; duplicata → `DUPLICATE`.
- **`deleteContribution`:** recebe `batch_id` + `delete_token`; Auth/App Check obrigatórios; token é
  prova de propriedade (funciona mesmo após reinstalação/novo UID); apaga o objeto de áudio e
  anonimiza `install_id`/`session_id`/`device_model`/`android_api`/`owner_hmac` (guardando só
  `batch_id`, hash do token, hashes, `consent_version/license` e timestamps) antes do snapshot;
  `SNAPSHOTTED` (`FAILED_PRECONDITION`) depois do snapshot; `FORBIDDEN` para token errado,
  `NOT_FOUND` para lote inexistente/tombstone expirado; retry em `deleted` com token correto é
  sucesso idempotente.
- **Erros e app:** o app mapeia `details.error` (e o código HttpsError como reserva) para
  `UploadFailureKind`: `APP_CHECK`, `UNAUTHENTICATED`, `CONSENT_VERSION`, `BAD_REQUEST`,
  `BAD_MANIFEST`, `BAD_ZIP`, `BAD_AUDIO`, `UPLOAD_INCOMPLETE`, `TOO_LARGE`, `RATE_LIMITED`,
  `INVITE_REQUIRED`, `DUPLICATE`, `UNAVAILABLE`, `SERVER`, `TIMEOUT`, `NETWORK`, `PROTOCOL`,
  `FORBIDDEN`, `NOT_FOUND`; `delete` também trata `SNAPSHOTTED`. Enforcement de App Check sem
  `details` (`unauthenticated`/`permission denied`) refaz o login anônimo uma vez e depois mostra
  `APP_CHECK` (sem loop); `resource-exhausted`/429 sem details é retentável (`RATE_LIMITED`).
- **Play Integrity/testes:** release só aceita build instalado pela Play com SHA-256 do **Play App
  Signing** registrado no Firebase/App Check e Play Integrity API vinculada ao mesmo projeto Google
  Cloud; debug/emulador usa Debug provider com debug token em secret/allowlist fora do git (nunca
  no APK release). `release-smoke` com sideload **não passa** no App Check e não depende do fluxo
  real; smoke real no A32 só pela faixa de teste interno da Play. Testes JVM/emulador usam fakes
  (`ContributionBackend`/`ContributionCaller`/`SignedUrlUploader`) e não precisam de chaves reais.

## 8. Validação local (no aparelho)

Antes de aceitar cada clipe (e o ambiente), calcular em PCM16 16 kHz mono:

| Checagem | Regra implementada (constantes em `ContributionAnalyzer.kt`/`ContributionScript`) | Motivo exibido |
| --- | --- | --- |
| Duração | frases 0,3–5,0 s; ambiente 2,5–3,5 s (`duration_ms = n*1000/16000`) | "Muito curto" / "Muito longo" |
| Silêncio/nível | frases: `SILENT` se pico ≤ −60 dBFS ou RMS ≤ −60 dBFS; senão `TOO_QUIET` se pico < −40 dBFS ou RMS < −50 dBFS. Ambiente: `SILENT` se RMS ≤ −60 dBFS | "Sem som — verifique o microfone" / "Muito baixo" |
| Clipping | amostras com `|s| >= 32112` (`0.98*32767`); rejeita se razão ≥ 1% (arredondada a 4 casas) | "Distorcido (muito alto)" |
| Fala (VAD por energia) | quadros de 20 ms (320 amostras), piso = percentil 10%, `threshold = min(max(floor+8,-55), peak_frame-10)` com mínimo −70 dB; fala se `db >= threshold && db > -40`; frases: `NO_SPEECH` se < 200 ms; ambiente: `SPEECH_IN_AMBIENT` se `vad_ms*100 > duração_ms*80` | "Não detectei fala" / "Tem alguém falando?" |
| Auto-stop | frases 5,0 s; ambiente 3,5 s (sem corte/cauda automática; o usuário revisa e regrava) | — |

- O VAD é o mesmo algoritmo de energia documentado no §7 (não usa Silero nem rede); limiares
  ficam nas constantes de `ContributionScript`/`ContributionAnalyzer`, testáveis na JVM; nunca
  bloqueiam o usuário sem oferecer **Gravar de novo**.
- O clipe só sai da tela se passar; o usuário ainda pode ouvir/regravar/apagar.
- Nada de transcrição/ASR no aparelho nesta fase (privacidade e custo); a checagem de frase fica
  na quarentena do servidor (seção 9).

## 9. Ingestão, validação e moderação no servidor

## 9. Ingestão, validação e moderação no Firebase

1. **Recepção:** `prepareContribution` valida Auth/App Check/consentimento/convite/quotas (10
   uploads/24 h e 3 `pending_upload` por UID; 20/h e 100/24 h por HMAC de IP vindo da entrada da
   direita do `X-Forwarded-For`; teto global 200) e reserva `batches/{batch_id}` em
   `pending_upload` sem IP; devolve URL V4 assinada (`if-generation-match: 0`,
   `content-length-range ≤ 8 MiB`, expira em 10 min) para `incoming/{batch_id}.zip`.
2. **Complete e validação:** `completeContribution` confere objeto/geração, tamanho, SHA-256 do ZIP
   e roda o validador portado do #104 (`tools/voice-pilot-firebase/functions/validate.py`):
   schema fechado, consent_version v3, IDs/condições canônicos do §6, modelo sanitizado, WAV PCM16
   16 kHz mono, recálculo de duração/níveis/clipping/VAD/hashes (mesmo algoritmo de
   `ContributionAnalyzer.kt`/§7), limites anti zip bomb/symlink/traversal e dedupe por ZIP/clipe.
   Ordem: objeto em `quarantine/` → transação Firestore → apagar `incoming/`; reconciliação diária
   apaga `incoming/` órfão ou sobrescrito após complete.
3. **Quarentena e moderação:** `quarantine` aguarda moderação humana (lead/owner, todos os lotes no
   piloto); `approved`/`rejected` com motivo curto; ASR local opcional só como sinalizador; áudio
   fora de logs/PR/repo.
4. **Estados e retenção:** `incoming` 24 h; `rejected` 7 d (apaga áudio, anonimiza linha, copia SHAs
   para `clip_hashes`, remove `clips`); quarentena sem moderação 30 d → `rejected`/
   `quarantine_expired` (mesmo expurgo; em rejeitados 7 d e quarentena expirada 30 d o áudio é
   apagado e permanece até +2 anos o registro técnico anonimizado do lote: `batch_id`,
   `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason`,
   `delete_token_hash`, sem áudio/IDs crus/HMACs/aparelho/API); **fim do piloto + 90 d** apaga **todo áudio**
   (`approved`, `quarantine`, `rejected`, referências de snapshot), anonimiza todas as linhas
   `state != deleted`, apaga usuários anônimos do Auth e destrói/rotaciona o segredo HMAC do UID e
   preserva manifestos sanitizados (sem `install_id`/`session_id`/`device`/`accepted_at`) e índices
   com `contributor_id`/`session_key` HMAC; **fim do piloto + 2 anos** remove manifestos
   sanitizados, snapshots/índices, tombstones e hashes de dedupe; tombstones têm 2 anos da exclusão.
   Teto de duração do piloto: `pilot_ended_at` ou auto-fim em `pilot_started_at + 90 d` (então áudio
   ≤ 180 d do início). GCS lifecycle e TTL do Firestore são segunda linha de defesa. Backups/export
   local seguem a mesma retenção. `runRetention` é função agendada horária privada;
   `remoteIp` dos logs de requisição das funções excluído do sink `_Default`; logs de aplicação em
   bucket de 1 dia; Data Access audit logs não habilitados; Admin Activity/internos do Google
   seguem prazos próprios (até 400 dias); GCS sem soft delete (0)/versionamento; Firestore sem
   PITR/backups agendados/backup de áudio; IP de rate limit em HMAC de 48 h.
5. **Segurança/regras:** Firestore e Storage rules `allow read, write: if false` (cliente só usa
   callables e URL V4 assinada); App Check enforcement em Auth/Functions; segredos em Secret
   Manager/fora do repo; logs só com IDs/códigos/contagens; sem áudio/corpo/ZIP/token/URL assinada/
   convite.
6. **Operação administrativa:** `tools/voice-pilot-firebase/` (branch/PR do owner B): functions
   Python, rules, índices, `admin.py` (fila/moderação/snapshot/export local/`withdraw` manual),
   `DESIGN.md`, `README.md` operacional e `PRIVACY_FACTS.md`; dados/export fora do git (ex.:
   `~/.cache/lume-wakeword/crowd/`), snapshots imutáveis em metadados/índices, sem áudio além de
   90 d pós-piloto. PR #104 (`tools/voice-pilot/`) fica só como referência histórica de validação.

## 10. Armazenamento, exclusão por lote e snapshots

## 10. Armazenamento, exclusão por lote, snapshots e pós-snapshot

- **Nada de áudio privado no git**, em issues/PRs, no Sentry, no Sentry do servidor ou em logs.
  Export local privado fora do repo (ex.: `~/.cache/lume-wakeword/crowd/<snapshot_id>/`), com a
  mesma retenção: áudio até 90 d pós-piloto; metadados/hashes sanitizados até 2 anos; nada além.
- **Cloud Storage/Firestore (Firebase/Google Cloud, `us-east1`):** bucket privado dedicado
  (Uniform access, Public Access Prevention, sem website/CORS público, **sem soft delete
  (retenção 0)** e sem versionamento/retention); objetos `incoming/`, `quarantine/`, `approved/`, `rejected/`; Firestore
  Native sem PITR e sem backups agendados/backup de áudio; metadados técnicos sem UID/install_id/session_id crus (só HMACs
  e campos sanitizados); logs de aplicação sem corpo/áudio/ZIP/token/URL/convite e com retenção
  curta; logs de requisição do Cloud Run/Functions com `remoteIp` excluídos/desativados no projeto;
  logs internos do Google seguem os prazos do provedor.
- **Exclusão por lote (antes do snapshot):** o app guarda `batch_id` + `delete_token`; **Apagar
  contribuição** chama `deleteContribution`; o servidor apaga o áudio de qualquer prefixo e
  anonimiza `install_id`/`session_id`/`device_model`/`android_api`/`owner_hmac`, mantendo apenas
  `batch_id`, hash do token, `consent_version/license`, hashes e timestamps; remove `clips` após
  copiar SHAs para `clip_hashes`. Depois do snapshot: `SNAPSHOTTED` no app; pedidos por e-mail usam
  o `batch_id` completo.
- **Snapshot e export local:** `admin.py snapshot` congela um conjunto versionado
  (`snapshot-v1-AAAAMMDD`) em metadados/índices no Firestore, com splits por contribuidor
  (`contributor_id` = HMAC do UID) + aparelho + sessão (`session_key` HMAC), held-out e hashes de
  integridade; não guarda cópia de áudio. O snapshot é imutável nos metadados/índices (novo snapshot
  para correção); `admin.py export` baixa os ZIPs aprovados antes dos 90 d pós-piloto para diretório
  privado fora do git. Exclusão posterior só afeta snapshots futuros.
- **Retenção e limpeza:** incoming 24 h; o **áudio** de rejeitados é apagado em 7 d e o de
  quarentena sem moderação em 30 d (ficando até +2 anos só o registro técnico anonimizado do lote:
  `batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason`,
  `delete_token_hash`); **todo
  áudio** (inclusive quarentena/aceitos/snapshots) 90 d após o fim do piloto (teto de piloto 90 d →
  ≤ 180 d do início); em +90 d também apaga usuários anônimos do Auth e destrói/rotaciona o segredo
  HMAC do UID; manifesto sanitizado já na validação (`manifests/<batch_id>.json` com `install_id`/`session_id`
  substituídos por `install_key`/`session_key` em HMAC, sem `device`/`accepted_at`; mantém
  `batch_id`, `app`/`wake_model`, `capture`, `clips`/`ambient`, métricas/hashes e
  `consent.version`/`license`; na purga de +90 d os HMACs de install/session saem do manifesto), índices de snapshot com `contributor_id`/
  `session_key` HMAC (sem IDs crus/device/`accepted_at`), tombstones e hashes de dedupe ficam até
  2 anos após o fim do piloto (tombstones 2 anos da exclusão) e então são removidos pelo cleanup;
  backups privados e export local têm a mesma retenção (áudio ≤ 90 d pós-piloto; metadados ≤ 2 anos)
  com expurgo/rotação. A remoção nos sistemas internos do Google segue os prazos do provedor; o
  projeto desliga soft delete (0)/versionamento/PITR/backups e exclui `remoteIp` dos logs de
  requisição do sink `_Default`; logs de aplicação ficam em bucket de 1 dia; Admin Activity/internos
  do Google seguem prazos próprios (até 400 dias).
- **Canal manual LGPD pós-snapshot:** mesmo depois do snapshot, o contato de privacidade (e-mail
  com `batch_id`) pode acionar o `withdraw` administrativo: apaga o áudio bruto na nuvem e no export
  local, exclui o lote de snapshots futuros e mantém os metadados/índices pseudonimizados já
  congelados; um modelo já treinado não “desaprende” uma voz. O autoatendimento do app continua
  devolvendo `SNAPSHOTTED` depois do snapshot. A política v1.6 documenta esse canal.

## 11. Splits, dataset e plano v6e

- **Unidade de split = contribuidor (HMAC do UID) + aparelho + sessão:** nenhum clipe da mesma
  contribuição (mesmo `batch_id`/`session_key`/`contributor_id`) aparece em partições diferentes;
  splits são feitos por `contributor_id` = HMAC-SHA256(segredo, "uid:"+uid) e `session_key` =
  HMAC-SHA256(segredo, "session:"+session_id) (nunca pelo conteúdo); o UID cru e o `session_id` cru
  só ficam no ZIP/manifesto até a limpeza/anonimização, nunca nos índices/export; em +90 d pós-fim
  do piloto as contas anônimas do Auth são apagadas e o segredo HMAC é destruído/rotacionado.
- **Held-out:** no piloto, separar **contribuidores inteiros** (ex.: ≥ 2 testadores, se houver 5+)
  e/ou sessões de teste; nunca colocar no treino os clipes do held-out, e manter o held-out
  congelado no snapshot antes de qualquer ajuste de limiar. O A32 do usuário pode ficar como teste
  externo separado (ou entrar no treino somente com decisão explícita, como no v5).
- **v6e:** depois do piloto, com os lotes aprovados:
  1. montar dataset `crowd-v1` (snapshot) + fontes sintéticas/públicas já permissivas (as mesmas
     do v3/v5, com `DATA_SOURCES.md` atualizado com licença/consentimento dos lotes);
  2. alvos do treino: positivos reais de várias vozes/distâncias + negativos reais
     ("lume", "o lume", "ei, lume", "volume", "o volume", "oi, Luma", "oi, Lula", "oi, Lucas",
     "oi, Luana", "oi, ilumina", "liga a luz", "apaga a luz", "oi, tudo bem") com voz real, rebalanceando
     ruído/música/TV e background do augment (causa apontada no v5);
  3. fine-tune a partir do v3 (e comparar com v5 no privado), LR menor/menos passos ou congelar
     camadas iniciais; bônus/hard-negative mining só nas partições de treino;
  4. seleção de checkpoint por FA/h em validação que inclua fala real/TV **e** recall no held-out
     de contribuidores novos; avaliar no mesmo protocolo do ADR 0027 (clipes reais held-out,
     `say` limpo/ruído, adversariais/hard, fala/TV, `eval_real.py`), comparando v3 × v5 × v6e ×
     "Hey Jarvis" (baseline histórico);
  5. critério de parada: melhora clara de recall 1 m/TV e/ou FA/h em frases parecidas sem piorar
     recall de voz desconhecida; se o piloto não der dados suficientes (poucas vozes/lotes), não
     promover o v6e — repetir/expandir o piloto.
- **Publicabilidade:** com áudio bruto privado (default), o modelo v6e fica privado/pessoal como o
  v5; só publicar se licença dos dados (CC0/CC-BY) e as pendências de licença já conhecidas do
  v3/v5 (base `libritts_r`/`lessac`, RIR do MIT) forem resolvidas (ver `DATA_SOURCES.md`).

## 12. Orçamento zero e abuso/riscos

## 12. Orçamento Blaze, guardrails e riscos

**Orçamento:** projeto Firebase dedicado no plano **Blaze** (billing/cartão do Google Cloud
assumidos pelo usuário em 28/12/2026), com alerta de orçamento (ex.: **US$ 5/mês**) e guardrails:
`max_instance_count` baixos, timeouts curtos, `min_instances=0`, teto global de 200 lotes ativos,
rate limits por UID/HMAC de IP, ZIP ≤ 8 MiB, URL assinada de 10 min, GCS lifecycle/TTL, sem
Cloud NAT/BigQuery/Dataflow nem outros serviços pagos; custo estimado em centavos a < US$ 1/mês
para 5–10 testadores. Alerta não corta gasto; o corte é o kill switch (`config/pilot.enabled=false`)
e os tetos/quotas. PR #104 (orçamento zero no HA/NPM) não é mais usado.

| Risco/abuso | Mitigação no Firebase |
| --- | --- |
| Spam/flood/bots | Auth anônimo + App Check/Play Integrity obrigatórios nos callables; convite opcional; rate limit por UID e HMAC de IP; teto global; URL assinada de curta duração e tamanho limitado; kill switch |
| Zip bomb, path traversal, symlink, executáveis | rules negam cliente; validação estrita no `complete` (≤ 8 MiB/20 entradas/40 MiB/razão 50:1, só manifesto + WAV PCM); nunca executa conteúdo |
| Sobrescrita/TOCTOU na URL assinada | `if-generation-match: 0` + range no PUT; `complete` fixa a geração e lê os bytes validados; reconciliação diária apaga `incoming/` órfão/sobrescrito |
| Falha transitória/upload truncado | `UPLOAD_INCOMPLETE`/`sha_mismatch` mantêm `pending_upload`, apagam objeto inválido e permitem retry do mesmo `batch_id`; validação de conteúdo leva a `rejected` |
| Duplicata/retry | idempotência por `batch_id`/token hash/hash ZIP no `prepare`/`complete`; `rejected`/`deleted` → `DUPLICATE`; token divergente → `FORBIDDEN`/`DUPLICATE` |
| Regras/isolamento | Firestore/Storage rules `allow read, write: if false`; cliente só acessa callables e PUT assinado; IAM mínimo das funções/admin; segredos em Secret Manager/fora do repo |
| Logs/PII | sem corpo/áudio/ZIP/token/URL assinada/convite em logs; bucket de aplicação de 1 dia; `remoteIp` dos logs de requisição excluído do sink `_Default`; Data Access audit logs não habilitados; Admin Activity/internos do Google até 400 dias; nenhum UID/install/session cru no Firestore (só HMAC); Sentry sem áudio |
| Voz re-identificável/privacidade | opt-in/consentimento v4; áudio privado; exclusão por lote antes do snapshot; canal manual LGPD pós-snapshot; retenção 90 d/2 anos; sem áudio em backup/PITR/soft delete |
| Frase errada/terceiros/menores | só 18+, revisão antes de enviar, moderação humana na quarentena, rejeição de terceiros/ASR sinalizador |
| Custo/abuso de billing | alerta de orçamento + teto/quotas + limites de instâncias/timeouts + monitoramento; billing assumido pelo usuário |
| Viés/moderação | splits por contribuidor, held-out, revisão semanal; não declarar vitória com 1–2 vozes |
| Licença/publicação | CC0 1.0 nos lotes; áudio privado; não misturar fontes NC; publicação futura só condicional após licenças (`libritts_r`/`lessac`/RIR) |
| App Check no sideload | release só aceita app da Play com SHA-256 do Play App Signing; debug provider só debug/emulador; release-smoke sideload não exercita upload real |

## 13. Critérios de aceite, fases e plano de implementação

## 13. Critérios de aceite, fases e plano (Firebase)

### Critérios de aceite do piloto (v1)

1. ADR/decisões fechadas (CC0 1.0, áudio privado, Firebase Blaze com billing ciente) e contrato
   Firebase app/backend fechado (`prepare`/PUT assinado/`complete`/`delete`, região
   `us-east1`).
2. App: opt-in desligado por padrão; hub em Sobre oculto sem config; consentimento v4; sessão de
   18 clipes (5 “oi, Lume” + 13 frases parecidas) + ambiente opcional; revisão/regravar/apagar; validação local; ZIP único; Auth anônimo
   + App Check/Play Integrity + Functions + PUT OkHttp (sem SDK Storage); Wi-Fi-only; recibo local
   com `batch_id` completo/copiável e exclusão; falhas mapeadas com strings pt-BR; sem áudio em
   log/Sentry; testes JVM/emulador/previews verdes (`mise run check`/`design-check`).
3. Backend Firebase (owner B, PR próprio): callables com Auth/App Check enforced; URL V4 assinada
   com `if-generation-match: 0`/range; validação portada do #104; quarentena/moderação/snapshot;
   rules negando acesso direto; rate limits/teto/kill switch; retenção automatizada
   (24 h/7 d/30 d/90 d pós-fim/2 anos, teto de 90 d, +90 d Auth/HMAC), GCS sem soft delete (0)/
   versionamento, Firestore sem PITR/backups agendados, logs de app em bucket de 1 dia e sem
   `remoteIp`/corpo/áudio/token/URL/convite (sink `_Default`); IP de rate limit em HMAC de 48 h; canal manual
   pós-snapshot; `PRIVACY_FACTS.md`.
4. Privacidade/Play: política **v1.6** + `.html` (`build-html.py --check`), consentimento v4
   coerente, Data Safety (Play README + §13 abaixo), prints atualizados se textos/UI mudarem,
   passos manuais da Play Console (política/URL, Data Safety, Play Integrity/faixa interna, SHA-256
   do Play App Signing, e-mail/site/política) anotados no PR; revisão única final do Lume antes do
   merge.
5. Piloto 5–10 testadores (faixa interna): lotes reais aprovados, medir rejeição/qualidade/
   abuso/custo, nenhum incidente de PII/custo; export local antes dos 90 d.
6. v6e: treinado/avaliado só depois do piloto, contra v3/v5/Hey Jarvis, held-out de contribuidores
   novos; decisão no ADR 0027/0035.

### Fases

1. **Fase 1 (feita):** ADR/decisões (pivô Firebase em 28/12/2026; PR #104 superado).
2. **Fase 2 (em andamento):** app + legal/PR C no PR #103 (implementado; revisão automática/checks/
   prints pendentes) e backend Firebase no branch `openchamber/crowdsourcing-75-firebase` (owner B,
   design aprovado com ajustes); deploy só após projeto Firebase real, credenciais e revisão.
3. **Fase 3:** piloto com 5–10 testadores via faixa interna; export local antes de 90 d pós-fim.
4. **Fase 4:** snapshot congelado, treino/avaliação v6e e decisão no ADR 0027.

### Plano de implementação (PRs/arquivos)

**PR A — app (Lume, Design System, opt-in e envio Firebase) — implementado no PR #103:**

- `audio/contribution/`: `ContributionFirebaseProtocol.kt` (gateway puro: `prepare`→PUT→`complete`,
  `delete`, parse/mapa de erros), `FirebaseContributionCaller.kt` (Auth anônimo preguiçoso, App
  Check instalado antes, Functions em `us-east1`, retry de login uma vez), debug/release
  `ContributionAppCheck.kt` (Debug provider só debug; Play Integrity em release),
  `ContributionSignedUrlUploader.kt` (OkHttp PUT assinado, 412=AlreadyExists, sem token Firebase),
  `ContributionModels.kt` (`ContributionFirebaseConfig`, `ContributionBatch` com
  session/install/consent, novas `UploadFailureKind`), `ContributionManifest.kt`/`Analyzer`/`Wav`/
  `Zip` mantidos; `ContributionUploader.kt` (endpoint próprio) removido.
- `AndroidContributionBackend`: `configured` pela config Firebase BuildConfig; gateway lazy;
  DataStore/recorder/player mantidos. `AppContainer`/`TestHooks`: `contributionBackend` fake em
  debug; release constante.
- `ui/settings`: `VoiceContributionPage`/`SettingsViewModel` mantêm fluxo/DS/cancelamento/
  revogação/sequência, envio com `ContributionBatch` completo, mapeamento de erros novos e strings
  pt-BR; hub em Sobre oculto sem config; `strings_contribution.xml` v3/erros/privacidade.
- `data/ContributionPreferences`: mesmas chaves (opt-in, consent version/time, wifi-only,
  install_id, recibos); consent v4 força novo aceite.
- `app/build.gradle.kts`/`libs.versions.toml`: BoM `35.3.0`, `firebase-auth 25.0.0`,
  `firebase-appcheck-playintegrity/debug 20.1.1`, `firebase-functions 23.0.1` (sem
  `firebase-storage`); Kotlin 2.4.21 (metadados 2.4.0 do Auth 25); configs
  `VOICE_FIREBASE_*`/`VOICE_CONTRIBUTION_INVITE`; sem google-services.json;
  `VOICE_CONTRIBUTION_URL` removida.
- Testes: `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionContractTest` (modelo sanitizado/ZIP/WAV/hash/VAD → Firebase),
  `ContributionFirebaseGatewayTest` (prepare/convite, recibo idempotente, PUT/412, 412→complete,
  `UPLOAD_INCOMPLETE` retry, erros `APP_CHECK`/`UNAUTHENTICATED`/`CONSENT_VERSION`/`BAD_*`/
  `DUPLICATE`/`RATE_LIMITED`/etc., delete snapshot/forbidden/not found, sha256, config),
  `ContributionSignedUrlUploaderTest` (headers assinados, 412, 403/413/503, timeout sem retry,
  HTTPS obrigatório), `ContributionPreferencesTest`, `ContributionReviewLayoutTest` (agrupamento
  por tipo/família, numeração 1–18 igual ao passo e ambiente fora da contagem),
  `VoiceContributionViewModelTest` (auto-stop/truncamento, regravar individual, permissão negada,
  revogação durante envio, retry com mesmos IDs/token, `UPLOAD_INCOMPLETE` retentável, progresso
  da sessão, recibo novo destacado/histórico/exclusão, strings novas), `VoiceContributionDeviceTest`
  U-21/U-22 (`@Full`, fakes; emulador API 37).

**PR B — backend/ingestão Firebase (`tools/voice-pilot-firebase/`, outro owner/branch):**

- `firebase.json`, `firestore.rules`/`storage.rules` (`allow read, write: if false`), functions
  Python 3.12 em `us-east1`: `prepareContribution`, `completeContribution`,
  `deleteContribution`, `runRetention` agendada; validador portado `validate.py`; `admin.py`
  (fila/play/approve/reject/snapshot/export/withdraw/cleanup local); `README.md` operacional,
  `DESIGN.md`, `PRIVACY_FACTS.md`; segredos em Secret Manager/fora do repo; sem áudio no repo.

**PR C — privacidade, Play Store e docs (no PR #103):**

- **Feito (PR #103, v1.4; ampliada para v1.5 nesta entrega):** `docs/legal/privacy-policy.md` **v1.4** + `.html` regenerado
  (`build-html.py --check`): Firebase/Google LLC como subprocessador, componentes (Auth anônimo/
  UID, App Check/Play Integrity, Storage, Functions, Firestore, Logging), região
  `us-east1`/transferência internacional, UID pseudônimo/HMAC, “não recebe áudio” e
  “sem conta” explicados, retenção 24 h/7 d/30 d/90 d pós-fim (teto 90 d → ≤180 d), +90 d Auth/
  HMAC, sanitizados/HMAC 2 anos, backups/export local com mesma purga, canal manual pós-snapshot,
  CC0 × áudio privado, GCS sem soft delete (0)/versionamento/PITR/backups off, logs de app em bucket de 1 dia sem
  `remoteIp`/corpo/áudio/token/URL/convite (sink `_Default`), IP em HMAC 48 h, Admin Activity até
  400 dias; Sentry sem áudio. **Conferido com `PRIVACY_FACTS.md` (head `ea3429f`).**
- **Feito (PR #103, v2; ampliado para v3 nesta entrega):** consentimento v2 (`piloto-2026-12-28-v2`) em `strings_contribution.xml`; mensagens
  pt-BR de erros novos; Play Store README com Data Safety e passos manuais (política v1.4/URL +
  e-mail/site, Data Safety, Play Integrity/faixa interna, SHA-256 Play App Signing, conferência do
  `PRIVACY_FACTS.md`); `tools/wakeword/DATA_SOURCES.md` (Firebase/Google, export local fora do
  git, CC0/áudio privado, condicional); ADR 0035/índice; `docs/design/crowdsourcing.md` +
  `configuracoes.md`; `docs/e2e-roteiro-device.md` U-21/U-22; prints regenerados se UI/texto
  mudarem.
- **Resolvido em 31/12/2026 ([ADR 0036](0036-migracao-us-east1-cota-free.md), issue #129, PR #130):**
  política v1.6 publicada no GitHub Pages no mesmo URL; Data Safety revisado e mantido sem mudança
  por decisão do usuário (31/12/2026); release 0.1.10 publicado (tag `v0.1.10` em `400c37d`, run
  `52897351089` `success`) e smoke real no A32 com faixa interna validado (lote em quarentena de
  18 clipes/643.418 bytes no bucket `…-use1` em `us-east1`, consentimento v4, CC0-1.0, áudio
  privado, sem erro de App Check/permissão); 3 SHA-256 no app Firebase `com.tiago.lume`;
  `PRIVACY_FACTS.md` conferido.
- **Pendente (manual):** OK final do Lume.

**Matriz de Data Safety (espelho no `docs/play-store/README.md`):**

| Categoria Play | Dado | Coletado? | Compartilhado? | Finalidade | Observações |
| --- | --- | --- | --- | --- | --- |
| Audio files → Voice or sound recordings | Clipes da contribuição (5 “oi, Lume” + 13 frases parecidas hard-negative = 18 clipes obrigatórios + ambiente opcional 3 s; WAV 16 kHz mono) | Sim, opcional/consentido (opt-in off; só ao tocar Enviar; sem background) | **Não** (Google/Firebase como subprocessador em nome do desenvolvedor; muda só se dataset público futuro) | App functionality (melhorar a wake word “oi, Lume”) | Em trânsito (HTTPS/TLS; URL V4 assinada); sem áudio no Sentry/logs; exclusão pelo app até o snapshot e depois explicada no canal manual (áudio apagado nuvem/export local; futuros snapshots excluem; modelo treinado não desaprende); 24 h/7 d/30 d; **todo áudio** 90 d pós-fim do piloto (teto 90 d → ≤180 d do início); +90 d apaga Auth anônimo/HMAC; snapshot só metadados/índices sem áudio além de 90 d |
| Device or other IDs | UID anônimo persistente do Firebase Auth (pseudônimo/HMAC), App Check/Play Integrity, identificadores técnicos das SDKs Firebase (ex.: Firebase Installations/FID), `install_id` UUID v4 persistente, modelo sanitizado/API/versão do app/modelo | Sim, opcional/consentido (só no fluxo da contribuição enviada; conta anônima criada após consentimento no 1º envio) | **Não** para finalidade própria; Google/Firebase como subprocessador/SDK de terceiro (conferir “Firebase data disclosure”) | App functionality (envio/limite/splits) + Security/fraud prevention (App Check/Play Integrity/rate limit) | Não é login/e-mail/perfil nem ID de publicidade/hardware; HMAC no servidor, sem UID cru em metadados/export; anonimizado no DELETE/quarentena/rejeição/purga; Google processa metadados de conexão; logs de aplicação em bucket de 1 dia sem corpo/áudio/token/URL/convite; `remoteIp` de request logs excluído do sink `_Default`; Data Access audit logs não habilitados; Admin Activity/internos do Google até 400 dias; GCS sem soft delete (0)/versionamento; Firestore sem PITR/backups agendados/backup de áudio; IP em HMAC temporário de 48 h; após cleanup: manifesto sanitizado já na validação (IDs substituídos por HMACs, retirados em +90 d; sem device/accepted_at)/índices HMAC/tombstones/hashes até 2 anos pós-piloto (tombstones 2 anos da exclusão); backups/export local com mesma retenção |
| Dados técnicos do aparelho/app | Versão do app, wake model/hash, modelo sanitizado/API, métricas/hashes dos clipes | Sim, opcional/consentido (manifesto da contribuição) | Não para finalidade própria; Google/Firebase subprocessador | App functionality + Security/fraud prevention (integridade/limite) | Sem nome/e-mail/conta/localização/contatos/publicidade/IMEI/serial/`ANDROID_ID`; sem background |
| Relatórios técnicos de erro (existente) | Dados técnicos/Sentry | Sim em release, sem áudio/conteúdo | Não | App functionality/Diagnostics | Sentry não recebe áudio da contribuição nem armazena IP |

Notas: criptografia em trânsito = Sim; exclusão = Sim (app até snapshot; depois canal manual por
e-mail com `batch_id` apaga áudio bruto nuvem/export local e exclui de snapshots futuros, sem
desaprender modelo treinado); sem coleta em segundo plano; Google/Firebase (Google LLC)
subprocessador para Auth anônimo/App Check+Play Integrity/Storage/Functions/Firestore/Logging;
IP/metadados processados pelo Google fora do lote; projeto sem logs de request com `remoteIp`,
logs de aplicação em bucket de 1 dia sem corpo/áudio/token/URL/convite; IP em HMAC temporário de
48 h; Admin Activity/internos do Google até 400 dias; região `us-east1` +
transferência internacional; `PRIVACY_FACTS.md` conferido (head `ea3429f`) e “Firebase data
disclosure” a conferir no Play Console.

**Fronteira do lead Lume (aprovação antes do merge):**

- **Design System/previews:** aprovar componentes/tokens novos (se houver), previews claro/escuro
  e prints das telas reais no PR; hub em Sobre oculto sem config; guardrail sem aumento de baseline.
- **Privacidade/Data Safety/política:** revisar/aprovar consentimento v4, política v1.6 + `.html`,
  matriz de Data Safety/Play Console, `DATA_SOURCES`/ADR e fatos de infraestrutura do backend
  (`PRIVACY_FACTS.md`).
- **Play Store:** textos, screenshots, análise da página, passos manuais (política/URL/Data Safety/
  Play Integrity/SHA-256/e-mail/site) no PR.
- **Revisão única final:** um PR de revisão do lead (UI, privacidade, Play Store) antes do merge;
  nada de áudio/dados privados no repo, PR, issue, Sentry ou logs.

## 14. Decisões fechadas e pendências de projeto

**Fechadas em 28/12/2026:** 1) licença **CC0 1.0** nos lotes aceitos (publicação futura condicional,
sem prometer dataset/modelo abertos); 2) **áudio bruto privado/não publicado**; 3) backend
**Firebase Blaze** (Storage + Auth anônimo + App Check/Play Integrity + Firestore + Functions +
Logging em `us-east1`), com billing/cartão do Google Cloud cientes pelo usuário; 4)
moderação humana de todos os lotes no piloto; 5) convite opcional desligado por padrão (campo
`invite` do `prepare`); ambiente opcional de 3 s entra no v1; 6) retenção 24 h/7 d/30 d/90 d pós-fim
do piloto (teto de 90 d → áudio ≤ 180 d do início), +90 d apaga usuários anônimos do Auth e
destrói/rotaciona HMAC do UID, manifesto sanitizado/índices HMAC/tombstones/hashes 2 anos
(tombstones 2 anos da exclusão), backups/export local com a mesma purga, canal manual LGPD
pós-snapshot (apaga áudio nuvem/export local e exclui de snapshots futuros, sem desaprender);
`consent_version = piloto-2026-12-31-v4`, `schema_version = 1`, região `us-east1`,
alerta de orçamento US$ 5/mês, debug provider só em debug/emulador.

**Resolvidas em 31/12/2026:** deploy/smoke real do backend Firebase no projeto
**`lume-android-assistant`** (Blaze ativo, head `ea3429f`), provedor **Anonymous**, SHA-256 do
Play App Signing/App Check e vínculo do Play Integrity, política v1.6 publicada no mesmo URL e
Data Safety mantido sem mudança (decisão do usuário), validação no A32 via faixa interna
(release 0.1.10) — ver [ADR 0036](0036-migracao-us-east1-cota-free.md) e issue #129.

**Ainda pendentes:** OK final do Lume; cartões/decisões futuras (ex.: dataset público) exigiriam
nova revisão de política/Data Safety/consentimento.

## 15. Pendências (`verificar`)

- **Backend Firebase (owner B, branch `openchamber/crowdsourcing-75-firebase`):** implementado
  (head `ea3429f`, PR draft #105) com callables/rules/validador/admin/cleanup/`PRIVACY_FACTS.md`
  conferido contra política v1.6/Data Safety/ADR; **deploy/smoke real validado** em 31/12/2026
  (release 0.1.10 no A32; lote em quarentena de 18 clipes/643.418 bytes no bucket novo em
  `us-east1`; `verify.sh` OK com `freeTier=true`; [ADR 0036](0036-migracao-us-east1-cota-free.md));
  fica `verificar` só o Scheduler `runRetention` observado em execução horária; sem áudio real no
  repo.
- **Projeto/credenciais:** projeto **`lume-android-assistant`** (Blaze ativo), `VOICE_FIREBASE_*`
  em secrets do environment `release` (`VOICE_FIREBASE_REGION=us-east1` e
  `VOICE_FIREBASE_STORAGE_BUCKET=lume-android-assistant-voice-pilot-audio-use1` em uso no release
  0.1.10), provedor **Anonymous**, app Firebase `com.tiago.lume` com **3 SHA-256** e Play
  Integrity/App Check vinculados — confirmados pelo smoke real no A32 sem erro de
  App Check/permissão; release-smoke com sideload continua fora do App Check.
- **Play Console (manual):** política v1.6 + `.html` publicada no GitHub Pages no mesmo URL
  (`https://tiheat.github.io/lume-android-assistant/legal/privacy-policy.html`); Data Safety
  revisado e **mantido sem mudança** por decisão do usuário em 31/12/2026 (URL não muda; a
  transferência internacional já está na política v1.6); conferir e-mail/site/política segue
  igual.
- **Validação em aparelho (A32):** smoke real via faixa de teste interno da Play **validado** no
  release 0.1.10 (SM-A325M, Android 13): lote recebido em quarentena (18 clipes, ZIP 643.418
  bytes), `consent_version=piloto-2026-12-31-v4`, `CC0-1.0`, `validated=true`, áudio privado,
  `config/pilot` `enabled=true`/`global_cap=200`/`invite_required=false`/`pilot_started_at=2026-12-28T22:13:12Z`;
  `VoiceContributionDeviceTest` U-21/U-22 com fakes passou no emulador API 37 em 28/12/2026
  (2 testes, 0 falhas).
- **Reprodução do clipe ("Ouvir", issue #123):** `AndroidClipPlayer` usava `AudioTrack` em
  `MODE_STATIC` e checava `STATE_INITIALIZED` logo após o `build`; em `MODE_STATIC` o track nasce
  em `STATE_NO_STATIC_DATA` (2) até o primeiro `write`, então o "Ouvir" liberava o track sem tocar
  (comprovado com sonda no emulador API 37: `state not initialized=2`). Corrigido para
  `MODE_STREAM` + `USAGE_ASSISTANT`/fala (como `AndroidPcmPlayer`), com `write`/espera em thread
  própria, tratamento de retorno/erro, fim do áudio liberando o track e `stop`/`close` imediatos;
  `ClipPlayerDeviceTest` (4 testes) verde no emulador API 37 em 30/12/2026 (toca 600 ms até o fim
  e libera, `playbackHeadPosition` avança, `stop`/novo clipe cortam). Validação do som real no A32
  fica `verificar` para um build novo (o release 0.1.8 instalado da Play tem o bug).
- **Rascunho local da sessão:** vive no `SettingsViewModel` (sobrevive a rotação/navegação/erro);
  persistir em `filesDir/contribute/draft` para sobreviver à morte do processo não foi
  implementado (fica `verificar`/próximo).
- **Testes/CI:** `mise run check`, `design-check`, `build-html.py --check` verdes sem chaves;
  U-21/U-22 no emulador; smoke real com App Check debug token e faixa interna no A32; simulação de
  retenção no backend; R8/licenças de Firebase/SDKs e release smoke; nenhum áudio em log/Sentry.
- **Decisões futuras:** persistência do rascunho, dataset público/derivados (decisão condicional),
  licenças `libritts_r`/`lessac`/RIR e treino/avaliação v6e.

