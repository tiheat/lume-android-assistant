# ADR 0022 — Target/compile SDK 37 (Android 17)

- **Status:** em andamento (build, testes JVM, lint e smoke e2e no emulador API 37 verdes; A32 e primeiro
  envio à Play com o novo AAB `verificar`)
- **Registrado em:** 24/12/2026
- **Evidências:** [app/build.gradle.kts](../../app/build.gradle.kts),
  [gradle.properties](../../gradle.properties), [version.properties](../../version.properties),
  [LocalNetwork.kt](../../app/src/main/java/com/tiago/androidassistant/net/LocalNetwork.kt) e
  [LocalNetworkTest.kt](../../app/src/test/java/com/tiago/androidassistant/net/LocalNetworkTest.kt),
  [AndroidManifest.xml](../../app/src/main/AndroidManifest.xml), workflows de CI e release,
  [ADR 0019](0019-build-de-release.md)

## Contexto

O Play Console recusou o AAB `v0.1.0` (`versionCode` 100): "o nível desejado da API do app é 35; precisa
ser de pelo menos 36". O usuário pediu para subir o target para a API mais recente. O SDK local tem as
plataformas 36.1 e 37.0 (Android 17) e `build-tools` 37.0.0; o AGP é o 8.13.0.

## Decisão

- **`compileSdk` 37, `targetSdk` 37, `buildToolsVersion` 37.0.0** (era 35/35/36.0.0). `minSdk` 26 não muda.
  Atende a exigência da Play (≥ 36) com folga: a próxima subida obrigatória deve ficar para 2027.
- **AGP 8.13.0 mantido:** ele só foi testado até o `compileSdk` 36.1 e avisa sobre o 37, mas compila,
  empacota e passa nos testes. Subir o AGP (e Gradle/Kotlin/Compose junto) é uma mudança grande e
  arriscada que não cabe numa correção de publicação; em vez disso `gradle.properties` ganhou
  `android.suppressUnsupportedCompileSdk=37.0`, que **deve sair** quando o AGP for atualizado.
  **Atualização:** o AGP subiu para 9.5.3 (suporta a API 37) e o suppress saiu do `gradle.properties`
  no [ADR 0028](0028-agp-9-r8-otimizado.md).
  Alternativa descartada: ficar no 36 (menos risco, mas só adia a exigência do ano que vem e deixa de
  testar o comportamento do 37 que a Play vai cobrar).
- **CI:** `platforms;android-37.0` e `build-tools;37.0.0` nos workflows `ci`, `android-instrumented`,
  `design-guardrails` e `release` (inclusive o `apksigner`/`aapt2` do passo de conferência). A matriz e2e
  continua em emuladores API 35/30/26 (o app com target 37 roda neles; só a imagem do emulador não muda).
- **`versionName` 0.1.1 (`versionCode` 101), depois 0.1.2 (`versionCode` 102), 0.1.3 (`versionCode` 103), 0.1.4 (`versionCode` 104), 0.1.5 (`versionCode` 105), 0.1.6 (`versionCode` 106), 0.1.7 (`versionCode` 107), 0.1.8 (`versionCode` 108), 0.1.9 (`versionCode` 109) e 0.1.10 (`versionCode` 110):** a tag `v0.1.0` já existe e a Play
  recusou aquele AAB; a `v0.1.1` ficou como tag intermediária não publicada (target 37, sem os PRs #46 e #50) e o
  release seguinte usou `v0.1.2`; a `v0.1.3` reúne os PRs #60 a #65; a `v0.1.4` traz o R8 (PR #67, [ADR 0025](0025-r8-minify-release.md)); a `v0.1.5` traz as fases 3 e 4 do modo agêntico (PR #69, [ADR 0026](0026-ferramentas-agente-fases-3-4.md): desbloqueio com pedido pendente, escrita por risco e confirmação por voz); a `v0.1.6` traz o AGP 9.5.3 + Gradle 9.6.1 (PR #72, [ADR 0028](0028-agp-9-r8-otimizado.md): Kotlin embutido, R8 com redução de recursos otimizada e reempacotamento de classes, símbolos nativos do `onnxruntime4j_jni` no AAB) e os docs/scripts do spike de wake word (PR #71, [ADR 0027](0027-wake-word-oi-lume-microwakeword.md); sem mudança de comportamento do app); a `v0.1.7` reúne o redesign das Configurações e a escuta em Sistema e permissões (PR #101, [ADR 0034](0034-configuracoes-hub-e-escuta.md)), a interação contínua (#92, [ADR 0031](0031-interacao-continua-e-modalidade.md)), a wake word “oi, Lume” experimental (#97, [ADR 0027](0027-wake-word-oi-lume-microwakeword.md)), as animações do Lume e do fundo (#74, [ADR 0009](0009-design-lume-v2.md)), a transparência do modo agêntico (#87, [ADR 0030](0030-transparencia-modo-agentico.md)), a rotação/layout (#78, [ADR 0032](0032-estado-na-rotacao.md)), o Sentry (#81, [ADR 0029](0029-telemetria-pipeline-voz.md)) e os docs do v5 (#96); a `v0.1.8` reúne a página opt-in de contribuição de voz “oi, Lume” (PR #103, [ADR 0035](0035-crowdsourcing-voz-oi-lume.md)), o roteiro ampliado para 5 “oi, Lume” + 13 frases parecidas com consentimento v3 e política v1.5 (PR #107, [ADR 0035](0035-crowdsourcing-voz-oi-lume.md)), as correções de deploy/verify do backend Firebase (PR #106) e a injeção da config pública do Firebase de voz no build de release pelos secrets do environment `release` (PR #109), com os docs correspondentes (ver [ADR 0019](0019-build-de-release.md)); a `v0.1.9` reúne o preflight e teste da config Firebase de voz (`VOICE_FIREBASE_*`, PR #120), a UI da jornada de contribuição com revisão agrupada/numerada, barra de progresso da sessão e recibo em destaque (PR #122, [ADR 0035](0035-crowdsourcing-voz-oi-lume.md)) e a correção do “Ouvir” do clipe da revisão em `MODE_STREAM` (PR #124, [ADR 0035](0035-crowdsourcing-voz-oi-lume.md)), com os docs correspondentes (ver [ADR 0019](0019-build-de-release.md)); a `v0.1.10` reúne o Sentry com `ModelLoadException` esperado de download/verificação e nome estável no `HandledError` (PR #128, issue #127), a migração do backend do piloto de voz para us-east1/EUA com recuperação da cota free do Firebase, consentimento v4/política v1.6 (PR #130, [ADR 0035](0035-crowdsourcing-voz-oi-lume.md) e [ADR 0036](0036-migracao-us-east1-cota-free.md)) e os docs com evidências R8/Sentry 0.1.8 e status 0.1.9 (PR #126).

## Mudanças de comportamento avaliadas (targetSdk 36 e 37)

| Mudança | Avaliação no Lume |
| --- | --- |
| Edge-to-edge sem opt-out (36) | Já era obrigatório no 35 e o app usa insets; nenhum `windowOptOutEdgeToEdgeEnforcement`. Sem ação. |
| Predictive back por padrão (36) | Nenhum `BackHandler`/`onBackPressed`/`KEYCODE_BACK` no código. Sem ação. |
| Orientação/redimensionamento ignorados em telas ≥ 600dp (36; sem opt-out no 37) | Nenhum `screenOrientation`, `resizeableActivity` ou aspect ratio no manifest. Sem ação; a tela é de uma coluna e se adapta. |
| `elegantTextHeight` (36) | Não usado. |
| **Permissão de rede local `ACCESS_LOCAL_NETWORK` (37, obrigatória)** | **Muda o app.** Conectar a host da LAN (LiteLLM em `192.168.x`/`10.x`/`.local`) passa a exigir a permissão de runtime (grupo Dispositivos próximos). Tailscale/VPN e internet não precisam (a interface de VPN é isenta; o 100.64/10 também não é pedido). O manifest declara a permissão e a tela do assistente a pede, junto do microfone, **só quando a URL base é da LAN** (`LocalNetwork`, testado em JVM). A negação é opcional: a escuta funciona e só a chamada ao servidor local falha com erro de rede. Em release a URL é HTTPS ([ADR 0014](0014-https-rede.md)), mas a LAN com HTTPS continua afetada. |
| Background audio hardening (37) | Foco de áudio/TTS em segundo plano exige FGS com while-in-use. O FGS de microfone do Lume é iniciado com o app visível (ou pela notificação, ação do usuário) e o assistente é vinculado pelo sistema (`VoiceInteractionService`), o que concede WIU; o caminho do boot não consegue FGS de microfone (já tratado, [ADR 0007](0007-sempre-ouvindo.md)) e cai na notificação. O smoke e2e no API 37 passou sem entradas `AudioHardening` do app no `logcat`. **Não coberto:** TTS com tela apagada vindo de FGS restaurado no boot real (`verificar` no aparelho/emulador API 37 com `adb shell cmd audio set-enable-hardening enable`). |
| Certificate Transparency por padrão (37) | Vale para CAs públicas (ex.: Let's Encrypt do Tailscale/ts.net, que já registra em CT). CA privada/autoassinada instalada pelo usuário continua isenta. Sem ação; `verificar` se algum servidor usar certificado público sem CT. |
| ECH habilitado (37) | Só ativa com OkHttp/servidor com suporte; sem suporte, sai GREASE. Sem ação. |
| `static final` imutável, `MessageQueue` sem lock, DCL nativo só leitura (37) | Nenhuma reflexão em campos `static final`/`MessageQueue` e nenhum `System.load` de arquivo baixado (libs nativas vêm do APK; os modelos ONNX são dados). Sem ação. |
| Widgets, SMS OTP, contatos, Bluetooth RFCOMM, content capture (37) | Não usados. |

## Alternativas e consequências

- **Subir só para 36:** cumpre a Play de hoje, sem a permissão de rede local nem o hardening de áudio,
  mas repete esta correção em 2027. Descartada pelo pedido do usuário.
- **Pedir `ACCESS_LOCAL_NETWORK` sempre:** mais simples, mas mostraria o diálogo a quem usa só Tailscale
  ou internet. Descartado pelo pedido condicional.
- **Correção (bug no S23, Android 17):** a heurística só olhava o texto do host; `litellm.home.tieuil.com.br`
  (DNS → 192.168.31.242) não pedia a permissão e o "Testar conexão"/LLM davam timeout. Agora
  `LocalNetwork.needsPermission` resolve nomes DNS (fora da main) e pede a permissão se algum endereço for
  RFC1918/link-local/ULA; IP público, loopback, `localhost` e `*.ts.net` continuam sem pedir; falha de DNS =
  não pede. A tela do assistente usa isso (`needsLocalNetwork`); o "Testar conexão" pede a permissão antes de
  testar e, se timeout/rede falhar com a permissão negada, mostra como permitir em Ajustes → Apps → Lume →
  Permissões. Sem botão novo (sem mudança de design). Android < 37 inalterado.
- Bibliotecas AndroidX ficam nas versões atuais (compatíveis com o 37 na prática); a atualização
  conjunta (Compose BOM, activity, core, lifecycle) segue como dívida separada.

## Validação

- `mise run check` (testes JVM com `LocalNetworkTest`, `assembleDebug`, `lintDebug`): verde com
  `compileSdk 37`. `actionlint` sem achados nos workflows.
- Correção de DNS: `mise run check` verde (`LocalNetworkTest` cobre resolver injetado: LAN, ULA, link-local, público, loopback, VPN, falha de DNS). **Pendente (`verificar`):** validar no S23 (ver PR).
- `mise run e2e-smoke` no emulador `Pixel_10_Pro_XL` (Android 17, API 37, arm64) com o APK de
  `targetSdk 37`/`versionName 0.1.1`/`versionCode 101`: 12 testes, 0 falhas (1 ignorado pela própria suíte).
- **Pendente (`verificar`):** smoke/validação manual no A32 (Android 13: o target novo não muda o comportamento
  dele), run do CI com `platforms;android-37.0` no GitHub (o id do pacote foi conferido no `sdkmanager --list`),
  envio do AAB `v0.1.1` à Play e o cenário de áudio em segundo plano acima.

## Links

- [Behavior changes — Android 17 (apps com target 37)](https://developer.android.com/about/versions/17/behavior-changes-17)
- [Behavior changes — Android 16 (apps com target 36)](https://developer.android.com/about/versions/16/behavior-changes-16)
- [Background audio hardening](https://developer.android.com/about/versions/17/changes/bg-audio)
- [ADR 0001 — Stack base](0001-stack-base.md), [ADR 0011 — CI](0011-ci-e-fluxo-pr.md),
  [ADR 0019 — Release](0019-build-de-release.md)

## Teclado (IME) com targetSdk 37

- **Sintoma (release 0.1.2, S23/Android 17):** ao tocar em "Digite uma mensagem…" o conteúdo de cima
  saía da tela e sobrava um vazio entre os botões e o teclado.
- **Causa:** a `MainActivity` não declarava `windowSoftInputMode`; com `targetSdk` 37 o padrão
  (`adjustUnspecified` + conteúdo rolável) redimensiona a janela e o `imePadding()` da
  `AssistantContent` aplicava o teclado uma segunda vez. Reproduzido no AVD API 37.
- **Correção:** `android:windowSoftInputMode="adjustNothing"` na `MainActivity` (o IME chega só como
  inset, tratado por `imePadding()`), com [SoftInputModeManifestTest](../../app/src/test/java/com/tiago/androidassistant/ui/SoftInputModeManifestTest.kt).
  A `AssistActivity` não tem campo de texto. Em paisagem com teclado a tela ainda é apertada (o hero
  rola); melhoria de layout `verificar`.

