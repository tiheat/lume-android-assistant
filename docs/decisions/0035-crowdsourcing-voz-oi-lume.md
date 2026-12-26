# ADR 0035 — Crowdsourcing de voz "oi, Lume": piloto opt-in, backend próprio e dados privados

- **Status:** em andamento — **PR #103 (app + PR C) com revisão do lead Lume aplicada** no branch
  `openchamber/crowdsourcing-75`: página opt-in em Configurações › Sobre ("Ajude a melhorar o
  “oi, Lume”"), oculta quando `VOICE_CONTRIBUTION_URL` está vazio; consentimento versionado com
  manifesto enumerado, retenção explícita e link da política; sessão guiada, validação local
  (nível/clipping/duração/VAD), ZIP + manifesto técnico pseudonimizado (sem dados pessoais diretos:
  nome, e-mail, conta, localização, IP), upload HTTPS sem conta/IP fora do lote
  configurável, Wi-Fi-only, recibos com `batch_id` completo/cópia e exclusão pelo app; acessibilidade
  (rejeição em região viva/heading, medidor rotulado, headings de revisão/envio); docs/legal v1.3 +
  `.html`, `docs/play-store/README.md` e `tools/wakeword/DATA_SOURCES.md` atualizados. Testes JVM,
  guardrail, previews/prints (Creme/Maré) e U-21/U-22 no emulador API 37 verdes; A32 e validação com
  áudio real `verificar`. Fase 1 aprovada pelo lead em 26/12/2026 com os defaults recomendados
  (CC0, áudio bruto privado, backend próprio atrás do NPM). **Pendente:** cartões do usuário
  (seção 14 — condicionais), backend/ingestão (PR #104, outro owner), publicação manual no Play
  Console (Data Safety + URL da política) e validação em aparelho.
- **Registrado em:** 26/12/2026
- **Issues:** [#75](https://github.com/tiheat/lume-android-assistant/issues/75) (crowdsourcing de
  voz); [#91](https://github.com/tiheat/lume-android-assistant/issues/91) (retreino v5/v6)
- **Relacionado:** [ADR 0027](0027-wake-word-oi-lume-microwakeword.md) (wake word microWakeWord,
  dados e licenças), [ADR 0014](0014-https-rede.md) (HTTPS obrigatório em release), [ADR 0034](0034-configuracoes-hub-e-escuta.md)
  (Configurações em hub + páginas), [ADR 0002](0002-segredos-identidade.md) (segredos e privacidade),
  [ADR 0018](0018-sentry.md) (sem áudio em Sentry/logs)
- **Numeração:** 0033 está reservado ao PR #100 (ainda aberto); 0034 é o Configurações (na `main`);
  este é o 0035.
- **Evidências (código e docs atuais):** [AudioCapture.kt](../../app/src/main/java/com/tiago/androidassistant/audio/AudioCapture.kt)
  (`AudioRecord` 16 kHz mono PCM16 e fan-out), [MicroWakeWord.kt](../../app/src/main/java/com/tiago/androidassistant/audio/wake/MicroWakeWord.kt)
  (`MwwConfig`, modelo v3), [SettingsScreen.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsScreen.kt),
  [SettingsPages.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsPages.kt),
  [SettingsViewModel.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsViewModel.kt),
  [SettingsModels.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/SettingsModels.kt),
  [SettingsRepository.kt](../../app/src/main/java/com/tiago/androidassistant/data/SettingsRepository.kt),
  [docs/legal/privacy-policy.md](../legal/privacy-policy.md),
  [docs/play-store/README.md](../play-store/README.md),
  [tools/wakeword/DATA_SOURCES.md](../../tools/wakeword/DATA_SOURCES.md),
  [docs/decisions/0034-configuracoes-hub-e-escuta.md](0034-configuracoes-hub-e-escuta.md),
  [ContributionModels.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionModels.kt)
  (política centralizada, roteiro, portas e modelos), [ContributionAnalyzer.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionAnalyzer.kt)
  (validação local/VAD), [ContributionManifest.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionManifest.kt),
  [ContributionZip.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionZip.kt),
  [ContributionUploader.kt](../../app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionUploader.kt),
  [ContributionPreferences.kt](../../app/src/main/java/com/tiago/androidassistant/data/ContributionPreferences.kt),
  [AndroidContributionBackend.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/AndroidContributionBackend.kt),
  [VoiceContributionPage.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/VoiceContributionPage.kt),
  [VoiceContributionState.kt](../../app/src/main/java/com/tiago/androidassistant/ui/settings/VoiceContributionState.kt),
  [strings_contribution.xml](../../app/src/main/res/values/strings_contribution.xml),
  [docs/design/crowdsourcing.md](../design/crowdsourcing.md), testes
  `ContributionScriptTest`, `ContributionAnalyzerTest`, `ContributionManifestTest`,
  `ContributionZipTest`, `ContributionUploaderTest`, `ContributionPreferencesTest`,
  `VoiceContributionViewModelTest`, `VoiceContributionDeviceTest` (U-21).
  Infraestrutura do HA/NPM verificada só em leitura em 26/12/2026 (sem alterar servidor, sem copiar
  segredos).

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
pseudonimizado (sem dados pessoais diretos: nome, e-mail, conta, localização, IP),
formato de lote, armazenamento/exclusão, splits, plano v6e, orçamento zero, abuso e critérios de
aceite. O app, o backend e o Home Assistant **não** são alterados nesta fase.

## 2. Viabilidade do backend (26/12/2026, leitura apenas)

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

1. **Opt-in explícito, desligado por padrão**, numa página própria em Configurações › **Sobre**
   ("Ajude a melhorar o “oi, Lume”"), sem nenhum controle na tela principal (ADR 0034). A linha e a
   página ficam **ocultas** quando `BuildConfig.VOICE_CONTRIBUTION_URL` está vazio (sem estado
   "indisponível" e sem permitir opt-in/consentimento). Só envia quando o usuário toca **Enviar
   contribuição**; sem envio automático, em background ou por WorkManager.
2. **Sessão curta guiada (~30–45 s)**: 5 "oi, Lume" (3 perto ~30 cm + 2 a ~1 m), 5 negativas
   parecidas ("lume", "volume", "oi, Luma", "oi, tudo bem", "liga a luz") e **opcional** 3 s de
   ambiente/TV. Revisão antes de enviar (ouvir, regravar, apagar cada clipe).
3. **Mesmo caminho de captura do KWS**: `AudioCapture` (`AudioRecord` 16 kHz mono PCM16) com a
   tela aberta; WAV PCM16 16 kHz mono; nada de gravador do sistema. Microfone só durante a gravação
   na tela (sem serviço em primeiro plano novo).
4. **Validação local** de nível, clipping, duração e VAD antes de aceitar cada clipe; motivo legível
   e "Gravar de novo".
5. **Um lote = um ZIP** (`manifest.json` + `clips/*.wav`), manifesto técnico **pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP)**, envio **sem
   conta** por HTTPS (o IP é usado só para segurança/limite de abuso, fora do lote), Wi-Fi-only por
   opção (padrão ligado; desligar pede confirmação de dados móveis), upload só em primeiro plano.
6. **Backend próprio atrás do NPM** (zero billing) com validação no servidor, hash/dedupe,
   quarentena e moderação; dados privados fora do git; exclusão por lote antes do snapshot.
7. **Defaults recomendados para o consentimento**: licença **CC0-1.0** dos lotes aceitos e **áudio
   bruto privado** (não publicado; modelo/snapshot privados no piloto). Onde há escolha, ela entra
   em cartão (seção 5).
8. **Splits por contribuidor + aparelho + sessão** com held-out; **v6e** treinado/avaliado depois
   do piloto; **orçamento zero** sem cartão.

## 4. Fluxo no app (Configurações)

Nova página `CONTRIBUTE` em Configurações (nome visível: "Ajude a melhorar o “oi, Lume”"),
dentro do grupo existente **Sobre** (não há grupo "Lume" novo; a linha fica junto de "Sobre o
Lume"), com selo de estado (`Desligado` / `Consentimento pendente` / `Pronto` / `Enviando…` /
`Enviado`). **Quando `BuildConfig.VOICE_CONTRIBUTION_URL` está vazio (ou o backend injetado não
está configurado), a linha do hub e a página ficam ocultas**: `SettingsViewModel` redireciona a
rota `CONTRIBUTE` para o hub, ignora `open(CONTRIBUTE)`, `setContributionOptIn`/`acceptConsent` e
`SettingsPageContent` não compõe a página; não há aviso "indisponível". **Sem** controles na tela
principal. Componentes e tokens só do Design System (`ui/designsystem`); novos componentes só se
necessários e com preview.

1. **Abertura:** explicação curta do que é, para que serve (melhorar a wake word "oi, Lume",
   experimental), que é voluntário e que nada é gravado/enviado sem consentimento. Chave de opt-in
   `voice_contribution_opt_in` (padrão `false`). Ligar não grava nem envia nada ainda.
2. **Consentimento (versão `piloto-2026-12-26-v1`):** texto completo (seção 5) rolável, com
   **Ler a política de privacidade** (link para `settings_about_privacy_url`, seção 5 em
   `strings_contribution.xml`), checkbox "Li e aceito contribuir com a minha voz" e botão
   **Aceitar e continuar**; guardar versão aceita e data no aparelho; revogar desliga o opt-in e
   apaga rascunhos locais. Se o texto/versão mudar, pedir consentimento de novo. Cartões de escolha
   (seção 14) só entram se o lead decidir mudar os defaults (por ora CC0 + áudio privado).
3. **Pré-requisitos:** permissão `RECORD_AUDIO` (se negada — negada no pedido do Android ou sem
   permissão — mostrar feedback de erro com **Abrir ajustes**; não pedir outras permissões);
   verificar espaço livre mínimo (ex.: 20 MB) e microfone disponível; aviso "grave em lugar
   silencioso, só a sua voz; sem terceiros falando".
4. **Sessão guiada (~30–45 s):** uma tela por clipe, com a frase/condição em destaque
   ("Diga: **oi, Lume** — perto do celular, ~30 cm"), contador (1/10), medidor de nível em tempo
   real, parada automática (frase até 5 s; ambiente 3 s) ou botão parar. O auto-stop agenda ticks
   limitados ao tempo restante (nunca passa de `maxDurationMs`) e o PCM é truncado em
   `maxDurationMs * 16` amostras antes de validar (evita `TOO_LONG` por arredondamento de tick).
   Depois de cada clipe: **Ouvir**, **Gravar de novo** (descarta/**apaga** o clipe atual e regrava
   o mesmo passo), **Usar**; no ambiente opcional também **Pular/Apagar** (pode enviar sem ele).
   A ordem pedida é: 3 positivos perto → 2 positivos a ~1 m → 5 negativas ("lume", "volume",
   "oi, Luma", "oi, tudo bem", "liga a luz") → ambiente (opcional). Positivos e negativas são
   obrigatórios para habilitar o envio. Pausa/cancelar descarta só os clipes não salvos.
5. **Revisão da sessão:** lista dos 10 (ou 11) clipes com duração/nível, botão para ouvir cada um,
   **Regravar** individual (apaga e grava só aquele clipe; os demais e o ambiente continuam e o app
   volta direto à revisão final ao usar o novo clipe; para o ambiente, idem) e **Apagar** o ambiente
   opcional; e **Enviar contribuição**. Opção **Enviar só no Wi-Fi** (padrão ligado); com ela
   desligada e rede móvel, confirmar "Enviar usando dados móveis?".
6. **Envio (primeiro plano apenas):** gera no aparelho `batch_id`/`session_id` (UUID v4) e um
   `delete_token` opaco (≥ 128 bits) **antes** da primeira tentativa; monta o ZIP e faz `POST`
   HTTPS único; barra de progresso; cancelar durante o envio aborta o job (OkHttp incluso) e
   mantém o rascunho. Sem reenvio oculto (`retryOnConnectionFailure=false`) nem repetição em
   background; em erro/timeout, o retry manual **reutiliza os mesmos `batch_id`, `session_id`,
   `delete_token`, ZIP e hash** (se o conteúdo dos clipes mudar, novos IDs são gerados). O token
   vai no header `X-Delete-Token`; o backend #104 aceita/ecoa e responde `200` em retry idempotente
   do mesmo lote/hash/token (o app aceita `200` ou `201` como sucesso). Sucesso: guardar localmente
   o recibo (`batch_id` + `delete_token` + data) e apagar os WAVs/rascunho locais; mostrar
   "Contribuição enviada" com data/hora, `batch_id` completo (copiável) e opção **Apagar
   contribuição enviada**. Falha definitiva (4xx): mostrar motivo curto e permitir corrigir/regravar
   (clipes continuam na revisão; um novo lote será gerado só se o conteúdo mudar).
7. **Remover contribuições:** lista local dos recibos (sem PII) com `batch_id` completo,
   **Copiar código** e **Apagar contribuição** → `DELETE` com o token; se o lote já entrou em
   snapshot, explicar que não é mais possível apagá-lo do modelo/dataset publicado (seção 8).
   Alternativa sem app: e-mail de privacidade com o `batch_id` (não é PII, mas identifica o lote).
8. **Desligar opt-in:** para de oferecer a sessão; cancela **qualquer envio em andamento**
   (`contributionUploadJob` é cancelado, callbacks/progresso tardios são ignorados por geração e
   fase) e apaga rascunhos locais; não apaga recibos de lotes já enviados. Sem nova gravação até
   ligar/consentir de novo.
9. **Acessibilidade:** a rejeição local é anunciada como região viva assertiva + heading; o
   medidor de nível tem rótulo ("Nível do microfone: N%"); a revisão do clipe, a revisão final e o
   envio têm headings; o progresso de envio é rotulado; o código do lote é copiável (clipe marcado
   sensível).

Persistência local (DataStore/arquivo privado): `opt_in`, `consent_version`, `consent_accepted_at`,
`wifi_only` (padrão `true`), `install_id` (UUID v4 aleatório persistente no aparelho, sem vínculo
com conta/Sentry/serial/Android ID, usado para rate limit/limite de abuso e splits), recibos
(`batch_id`, `delete_token`, `submitted_at`) e o rascunho da sessão **em memória** no
`ViewModel` (sobrevive à rotação e a erro/cancelamento de envio; persistir em
`filesDir/contribute/draft` para sobreviver à morte do processo ficou pendente, §15).
`allowBackup=false` já cobre o backup.

## 5. Texto de consentimento (implementado; fonte de verdade em `strings_contribution.xml`)

> **Contribuir com a sua voz para melhorar o “oi, Lume”** — versão `piloto-2026-12-26-v1`
>
> Esta é uma contribuição **voluntária** para o piloto da wake word “oi, Lume” do Lume. Você pode
> não participar; o app continua funcionando igual sem isto.
>
> **O que será gravado:** 5 falas de “oi, Lume” (3 perto do celular e 2 a cerca de 1 metro), 5
> frases parecidas (“lume”, “volume”, “oi, Luma”, “oi, tudo bem”, “liga a luz”) e, se você quiser,
> 3 segundos de som do ambiente/TV. O áudio será capturado pelo mesmo microfone do app, em 16 kHz
> mono, com a tela aberta. Você revisa cada trecho antes de enviar. É só a **sua própria voz**,
> você tem 18 anos ou mais, e não deve haver outras pessoas falando nem dados pessoais nas gravações.
>
> **O que será enviado:** um arquivo compactado (ZIP) com os 10 clipes obrigatórios (5 “oi, Lume” e
> 5 frases parecidas) e, se você quiser, 1 clipe de ambiente de 3 segundos; junto vai um manifesto
> técnico **pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP)**:
> `batch_id`, `session_id` e `install_id` (UUIDs aleatórios; o
> `install_id` fica persistente no aparelho e é usado para limite de abuso e divisão em conjuntos
> de treino/teste), versão do app, nome/hash do modelo da wake word, modelo do aparelho e versão da
> API Android, versão e data/hora do consentimento aceito, e métricas/hashes de cada clipe
> (duração, nível, clipping, VAD e SHA-256). Não vão nome, e-mail, conta, localização, contatos,
> identificador de publicidade, número de série nem IP no manifesto.
>
> **Para que serve:** treinar e avaliar o modelo local de detecção de “oi, Lume” e reduzir falsos
> disparos.
>
> **Conta, envio e IP:** o envio não exige conta nem login e usa HTTPS. O servidor do
> desenvolvedor do Lume (Tiago Almeida Santos, contato `home.assistant@tieuil.com.br`) pode
> processar o seu endereço IP apenas para segurança e limite de abuso; ele não é gravado no lote
> nem no manifesto.
>
> **Onde e por quanto tempo:** os lotes vão para o servidor do desenvolvedor do Lume, ficam em
> área privada e passam por validação automática, quarentena e revisão antes de entrar em um
> conjunto de dados. O áudio bruto não é publicado. Lotes rejeitados são apagados em até 7 dias;
> itens em quarentena sem moderação concluída em até 30 dias; recepção incompleta em até 24 horas.
> Todo o áudio (inclusive quarentena, lotes aceitos e snapshots) é removido em até 90 dias após o
> fim do piloto; o snapshot é congelado nos metadados/índices e não guarda áudio além disso. Depois
> do cleanup ficam por até 2 anos (tombstones por 2 anos da exclusão) o manifesto sanitizado, o
> índice de snapshot pseudonimizado (HMAC, sem install_id/session_id cru, aparelho ou data do
> consentimento), tombstones com batch_id/hashes/datas e hashes de dedupe, e então são removidos;
> backups privados seguem a mesma retenção (áudio só até 90 dias pós-piloto; metadados até 2 anos).
> Os lotes aceitos recebem a licença **CC0 1.0** (domínio público), caso haja publicação futura de
> dataset ou modelo; o código do app continua Apache-2.0. Hoje o áudio bruto não é publicado e uma
> publicação futura só ocorrerá depois de resolvidas as pendências de licença das fontes já usadas
> no treino.
>
> **Seus direitos:** você pode apagar uma contribuição pelo próprio app (ou pedir por e-mail com o
> código do lote) **enquanto ela não tiver entrado em um snapshot do dataset** (o snapshot é
> versionado e imutável nos metadados/índices). Ao apagar, o lote sai do servidor e `install_id`, `session_id`, modelo do
> aparelho e API são anonimizados, mantendo apenas `batch_id`, hash do token, hashes e datas.
> Depois do snapshot ou de publicação/treino, não é possível “desaprender” uma voz específica de
> um dataset ou modelo já publicados. Você pode revogar o consentimento e desligar a opção a
> qualquer momento; isso vale para o futuro. Detalhes na Política de Privacidade (versão 1.3,
> seção sobre contribuição de voz).
>
> **Privacidade e segurança:** o áudio da contribuição não vai ao Sentry nem a logs; o app não
> grava em segundo plano e só envia quando você toca em “Enviar contribuição”.
>
> `[ ] Li e aceito contribuir com a minha voz nos termos acima.`

O texto final é o de `strings_contribution.xml` (`contribution_consent_body`), com a ação **Ler a
política de privacidade** no cartão apontando para `settings_about_privacy_url` (a política v1.3
está publicada neste mesmo PR #103). As escolhas alternativas dos cartões (seção 14) exigem nova
versão do consentimento e da política antes de qualquer mudança (ex.: áudio bruto público).
Os defaults atuais são CC0 + áudio bruto privado, e o texto não promete dataset/modelo abertos.

## 6. Dados pedidos na sessão

| Ordem | Tipo | Texto/Frase | Condição | Qtde | Duração alvo/limite |
| --- | --- | --- | --- | --- | --- |
| 1–3 | positivo | "oi, Lume" | perto (~30 cm) | 3 | ~0,8–1,5 s; máx. 5 s |
| 4–5 | positivo | "oi, Lume" | ~1 m | 2 | ~0,8–1,5 s; máx. 5 s |
| 6–10 | negativo | "lume"; "volume"; "oi, Luma"; "oi, tudo bem"; "liga a luz" | perto (~30 cm), mesma voz/ritmo | 5 (1 de cada, nesta ordem) | máx. 5 s cada |
| 11 (opcional) | ambiente | — | ambiente normal ou TV/música, sem falas de terceiros | 0–1 | ~3 s (2,5–3,5 s aceito) |

- IDs de frase fixos no manifesto (`oi_lume`, `lume`, `volume`, `oi_luma`, `oi_tudo_bem`,
  `liga_a_luz`, `ambient`); nada de texto livre do usuário.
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
| 7 | `n2_volume` | `negative` | `volume` | `near` | `clips/n2_volume.wav` | não |
| 8 | `n3_luma` | `negative` | `oi_luma` | `near` | `clips/n3_luma.wav` | não |
| 9 | `n4_tudobem` | `negative` | `oi_tudo_bem` | `near` | `clips/n4_tudobem.wav` | não |
| 10 | `n5_ligaluz` | `negative` | `liga_a_luz` | `near` | `clips/n5_ligaluz.wav` | não |
| 11 | `ambient` | `ambient` | `ambient` | `ambient` | `clips/ambient.wav` | sim (campo `ambient`; `null` se pulado) |

  **IDs/condições antigos do backend não são aceitos** no canônico: `p4_1m`/`p5_1m` (condição
  `1m`), `n3_oiluma` e `n4_oitudobem` devem ser alinhados pelo servidor para `p4_meter`/`p5_meter`
  (`condition: "one_meter"`), `n3_luma` e `n4_tudobem`; `ambient` continua fora de `clips`.
- Os 10 primeiros vão em `clips` **nesta ordem**; o 11º (`ambient`) é opcional e ocupa o campo
  `ambient` (objeto do clipe ou `null`), nunca `clips`.
- A negativa "oi, tudo bem" e "liga a luz" são frases comuns; "lume", "volume" e "oi, Luma" são os
  pares mínimos que mais disparam hoje (ADR 0027). A ordem evita viés de repetição.
- Total: ~15–20 s de fala + 3 s opcionais; com instruções e revisão, ~30–45 s.

## 7. Manifesto, lote e contrato do endpoint

### Formato do lote

- **Um ZIP por contribuição** (`application/zip`), sem senha, com exatamente:
  `manifest.json` na raiz e `clips/<id>.wav` (um WAV PCM16, 16 kHz, mono, cabeçalho RIFF mínimo;
  sem chunks extras de metadados).
- Limites no app e no servidor: ZIP ≤ **8 MB**; ≤ **12 entradas**; ≤ **40 MB descompactado**;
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
    "version": "piloto-2026-12-26-v1",
    "license": "CC0-1.0",
    "raw_audio": "private",
    "accepted_at": "2026-12-26T18:00:00Z"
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
- `clips` tem exatamente os 10 IDs canônicos obrigatórios na ordem da tabela do §6
  (`p1_near`, `p2_near`, `p3_near`, `p4_meter`, `p5_meter`, `n1_lume`, `n2_volume`, `n3_luma`,
  `n4_tudobem`, `n5_ligaluz`), com `kind`/`phrase_id`/`condition`/`file` exatamente como naquela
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
- O app **não** embute chave de API nem segredo; o convite opcional do piloto (só antiabuso,
  rotacionável no servidor e não secreto) vai no header `X-Pilot-Invite` quando configurado no
  build por `VOICE_CONTRIBUTION_INVITE` (`-PvoiceContributionInvite=...` ou env), **vazio/desligado
  por padrão**.
- No app, a URL base do endpoint é configurável no build por `-PvoiceContributionUrl=...` ou
  variável `VOICE_CONTRIBUTION_URL` (`BuildConfig.VOICE_CONTRIBUTION_URL`, vazio = linha/página
  ocultas); é injetável em testes/previews por `TestHooks.contributionUploader`/backend fake.
  O `ContributionUploader` rejeita `http://` em release (ADR 0014), não segue redirects, não loga
  corpo/cabeçalhos, tem `retryOnConnectionFailure=false` (sem reenvio oculto) e envia
  `X-Delete-Token` (token gerado no app) no POST; retry manual reusa o mesmo lote/ZIP/hash/token e
  aceita `200` ou `201` como sucesso.

### Endpoint (contrato; implementação fora desta fase)

- `POST /v1/voice-contributions` (HTTPS, `Content-Type: application/zip`, corpo = ZIP, ≤ 8 MB,
  timeouts 10 s conexão / 30 s total; headers opcionais `X-Delete-Token` (token opaco ≥ 128 bits
  gerado no app; reusado no retry) e `X-Pilot-Invite`): responde `201` (ou `200` em retry
  idempotente do mesmo lote/hash/token, ecoando `batch_id`/`delete_token`)
  `{"batch_id": "...", "delete_token": "..."}` (só o hash do token fica no servidor) ou
  `4xx {"error": "código curto"}` (`TOO_LARGE`, `BAD_ZIP`, `BAD_MANIFEST`, `BAD_AUDIO`,
  `DUPLICATE`, `RATE_LIMITED`, `CONSENT_VERSION`, `INVITE_REQUIRED`, `UNAVAILABLE`).
- `DELETE /v1/voice-contributions/{batch_id}` com `Authorization: Bearer <delete_token>`: apaga o
  lote (áudio e manifesto) se ainda não estiver em snapshot; `204`; `409 SNAPSHOTTED` depois.
- `GET /healthz` (sem detalhes internos). **Sem** endpoint de leitura/listagem pública, sem
  cookies, sem redirect para outro host, sem `Server`/stack trace nas respostas.
- Sem CORS (app nativo); `Cache-Control: no-store`; limite de requisições: 10 envios/dia por
  `install_id`, 20/hora e 100/dia por IP (janela em memória, sem persistir IP), teto global do
  piloto (ex.: 200 contribuições) com `503` explicativo. O envio não exige conta/login; o IP é
  processado transitoriamente só para segurança/limite de abuso e fica **fora do lote/manifesto**;
  o registro de acesso do NPM fica desativado ou com retenção curta, e o backend não persiste IP
  nos metadados. A Cloudflare pode processar metadados de conexão e atuar como proxy reverso/TLS;
  se o túnel for escolhido, a política e o Data Safety serão atualizados e será avaliado TLS ponta
  a ponta ou Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare
  não recebe o conteúdo.
- TLS termina no NPM (wildcard existente); o serviço só escuta na rede interna dos containers.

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

1. **Recepção:** só HTTPS no NPM → serviço interno; valida tamanho pelo `Content-Length` e pelo
   corpo (corta em 8 MB), rate limit, convite se configurado; grava em
   `incoming/<uuid>.zip.part` e renomeia atomicamente para `quarantine/<uuid>.zip`; responde 201
   só depois de gravar (e de registrar metadados mínimos: `batch_id`, SHA-256 do ZIP, tamanho,
   horário, estado `quarantine`, hash do `delete_token`; **sem IP** nos metadados).
2. **Validação estrutural (síncrona ou rotina de ingestão logo depois):**
   - ZIP sem senha, sem symlinks, sem caminhos absolutos/`..`, ≤ 12 entradas, ≤ 40 MB
     descompactado, razão de compressão ≤ 50:1 (anti zip bomb), exatamente `manifest.json` +
     `clips/*.wav` esperados;
   - `manifest.json` valida schema/versão/enums/limites (sem campos extras) e **exatamente os IDs,
     `kind`, `phrase_id`, `condition` e arquivos canônicos do §6** (inclusive ordem de `clips`;
     IDs antigos = `BAD_MANIFEST`); `batch_id` e hashes coerentes; versão de consentimento e
     licença aceitas;
   - cada WAV: cabeçalho RIFF/WAVE PCM, 16 kHz, mono, 16 bits, duração dentro dos limites;
     recalcula `duration_ms`, `peak_dbfs`, `rms_dbfs`, `clipped_ratio`, `vad_speech_ms` e `sha256`
     dos bytes PCM16 LE com o **mesmo algoritmo de `ContributionAnalyzer.kt` (§7)** e aplica as
     mesmas rejeições do §8; compara com o manifesto (esperado igual após o arredondamento;
     tolerância só de ponto flutuante: ±0,1 dB em pico/RMS, ±0,0001 em clipping e VAD exato em
     múltiplos de 20 ms);
   - **dedupe:** SHA-256 do ZIP e de cada WAV contra índice SQLite (`batches`, `clips`); duplicado
     vira `rejected:duplicate` (apaga corpo ou mantém só hash);
   - se aprovado na estrutura: estado `quarantine` (aguardando checagem de conteúdo/moderação).
3. **Checagem de conteúdo (quarentena):** rodar VAD (energia/Silero) e, opcionalmente, ASR leve
   (Whisper no Mac ou outro local, sem nuvem) para sinalizar positivo sem "oi, Lume", negativo que
   parece positivo, fala de terceiros ou conteúdo pessoal; resultado é **sinalizador para
   moderação**, não veredito automático; silêncio/junk/clipping grosseiro é rejeitado.
4. **Moderação:** no piloto o responsável (lead/owner) revisa os lotes em quarentena (todos os
   lotes, dado o volume de 5–10 testadores) e marca `approved`/`rejected` com motivo curto; amostra
   do áudio é ouvida para confirmar frase/condição. Nada de áudio em logs, PRs, issues ou no repo.
5. **Estados, diretórios e limpeza automática (PR #104)** (em `/share/lume-voice-pilot/`, fora do
   git, `chmod` restrito): `incoming/`, `quarantine/`, `approved/`, `rejected/`, `deleted/` (só
   tombstones com `batch_id`/hash/horário, sem áudio), `snapshots/<versão>/`, `index.sqlite`
   (metadados, hashes, estado, motivo, `snapshot_id`). Limpeza automática implementada no backend
   (PR #104): `incoming/` incompleto/órfão **24 h**; `rejected/` **7 dias**; quarentena sem moderação
   concluída **30 dias**; **todo áudio** (inclusive quarentena, `approved/` e snapshots) **90 dias
   após o fim do piloto** (configurável), pois o snapshot é congelado nos metadados/índices e não
   guarda áudio além de 90 dias. Após o cleanup pós-piloto ficam por até **2 anos** o manifesto
   sanitizado (`manifests/<batch_id>.json`, sem `install_id`/`session_id`/`device`/`accepted_at`),
   os índices de snapshot (`contributor_id` pseudônimo HMAC, `session_key` HMAC do `session_id`, sem
   `install_id`/`session_id` cru, `device` nem `accepted_at`), tombstones (**2 anos da exclusão**,
   sem áudio) e hashes de dedupe, e então são removidos pelo cleanup; backups privados seguem a
   mesma retenção (áudio não além de 90 dias pós-piloto; metadados até 2 anos), com
   expurgo/rotação após o cleanup. Não há mais retenção além desses prazos, salvo decisão
   explícita de dataset público (que muda a política/Data Safety).
6. **Operação administrativa:** `tools/voice-pilot/` no repo (código, sem dados): `server.py`
   (endpoint HTTP interno atrás do NPM), `validate.py` (regras acima), `ingest.py` (drena
   `incoming/`/`quarantine/`, roda validação/ASR opcional, gera fila de moderação), `snapshot.py`
   (gera snapshot imutável com splits e índices), `README.md`; banco/dados e chaves em arquivo de
   ambiente fora do git (`$LUME_VOICE_DATA`), análogo ao `$WW_DATA` do wakeword. Testes só com
   WAVs sintéticos gerados em teste (sem voz privada).

## 10. Armazenamento, exclusão por lote e snapshots

- **Nada de áudio privado no git**, em issues/PRs, no Sentry, no Sentry do servidor ou em logs.
  Snapshots ficam fora do repo (ex.: `~/.cache/lume-wakeword/crowd/` no Mac, cópia em
  `/share/lume-voice-pilot/snapshots/` no HA); só o código e os manifestos de proveniência
  (hashes/contagens, sem áudio) podem ser referenciados nos docs.
- **Exclusão por lote (antes do snapshot):** o app guarda `batch_id` + `delete_token`; o botão
  **Apagar contribuição** chama `DELETE`; o servidor apaga ZIP/WAV/manifesto de `quarantine/`,
  `approved/` ou `rejected/` e, no tombstone (PR #104), **anonimiza `install_id`, `session_id`,
  `device_model` e `android_api`**, mantendo apenas `batch_id`, hash do token, hashes e timestamps
  (sem áudio/PII). Excluir é possível até o lote entrar em um snapshot (`snapshot_id` nulo).
  Depois do snapshot: `409` e explicação (“não dá para desaprender de um modelo já treinado”);
  pedidos por e-mail usam o `batch_id` completo (sem PII).
- **Snapshot:** `snapshot.py` congela um conjunto versionado (`snapshot-v1-AAAAAMMDD`) com
  `approved/` + índice (`sha256`, `batch_id`, `install_id` pseudônimo, `session_id`, `device`,
  `clips`) e **splits**; a partir daí é imutável nos metadados/índices; correções viram snapshot
  novo e o antigo é preservado para reprodutibilidade. Exclusão posterior só afeta snapshots
  futuros. Após o cleanup pós-piloto, `snapshots/*/index.json` contém só `contributor_id`
  pseudônimo (HMAC), `session_key` (HMAC do `session_id`), `batch_id`, `split`, `received_at`,
  `app`/`wake_model`, `capture`, `clips`/`ambient` (métricas/hashes) e `consent.version`/`license` —
  **sem** `install_id`/`session_id` cru, `device` ou `accepted_at`.
- **Retenção (explícita na política v1.3 e implementada no backend/PR #104):** `incoming/`
  órfão **24 h**; `rejected/` **7 dias**; quarentena sem moderação concluída **30 dias**; **todo
  áudio** (inclusive quarentena, lotes aceitos e snapshots) **90 dias após o fim do piloto**
  (configurável), quando é removido — o snapshot é congelado no momento e a imutabilidade é dos
  metadados/índices, não guarda áudio além de 90 dias. Após o cleanup pós-piloto: o manifesto
  sanitizado (`manifests/<batch_id>.json`, sem `install_id`/`session_id`/`device`/`accepted_at`;
  mantém `batch_id`, `app`/`wake_model`, `capture`, `clips`/`ambient`, métricas/hashes e
  `consent.version`/`license`), os índices de snapshot pseudonimizados (HMAC), os tombstones
  (**2 anos da exclusão**, sem áudio nem `install_id`/`session_id`/modelo/API) e os hashes de
  dedupe ficam até **2 anos após o fim do piloto** e depois são removidos pelo cleanup; backups
  privados têm a mesma retenção (áudio não fica além de 90 dias pós-piloto; metadados até 2 anos),
  com expurgo/rotação após o cleanup. Exclusão posterior ao snapshot só afeta snapshots futuros. Se
  o áudio bruto virar público (cartão 2) ou o ingresso usar Cloudflare Tunnel (cartão 3), a
  retenção, a política e o Data Safety mudam junto — **condicional, cartões ainda pendentes**; se o
  túnel for escolhido, a Cloudflare pode processar metadados de conexão e atuar como proxy
  reverso/TLS, e será avaliado TLS ponta a ponta ou Tailscale (enquanto o áudio bruto for privado e o
  ingresso não usar túnel, a Cloudflare não recebe o conteúdo).

## 11. Splits, dataset e plano v6e

- **Unidade de split = contribuidor + aparelho + sessão:** nenhum clipe da mesma contribuição
  (mesmo `batch_id`/`session_id`/`install_id`+`device`) aparece em partições diferentes; splits
  são feitos por `install_id` (hash estável com segredo do servidor; nunca pelo conteúdo) e,
  quando o mesmo contribuidor tiver várias sessões/aparelhos, por grupo contribuidor.
- **Held-out:** no piloto, separar **contribuidores inteiros** (ex.: ≥ 2 testadores, se houver 5+)
  e/ou sessões de teste; nunca colocar no treino os clipes do held-out, e manter o held-out
  congelado no snapshot antes de qualquer ajuste de limiar. O A32 do usuário pode ficar como teste
  externo separado (ou entrar no treino somente com decisão explícita, como no v5).
- **v6e:** depois do piloto, com os lotes aprovados:
  1. montar dataset `crowd-v1` (snapshot) + fontes sintéticas/públicas já permissivas (as mesmas
     do v3/v5, com `DATA_SOURCES.md` atualizado com licença/consentimento dos lotes);
  2. alvos do treino: positivos reais de várias vozes/distâncias + negativos reais
     ("lume", "volume", "oi, Luma", "oi, tudo bem", "liga a luz") com voz real, rebalanceando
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

**Orçamento:** piloto com custo **R$ 0**: infra existente do HA/NPM (TLS wildcard já emitido),
serviço Python stdlib em container no host, < 1 GB de disco (< 0,1% dos 26 GB livres no piloto),
nenhum serviço pago, nenhum cartão. Se o ingresso externo exigir conta/cartão (Blaze, R2), **parar
e voltar ao lead** com a alternativa (Tailscale/Cloudflare Tunnel gratuito) — nunca ativar billing.

| Risco/abuso | Mitigação |
| --- | --- |
| Spam/flood de uploads sem conta | convite do piloto opcional + rate limit por `install_id`/IP + teto global + 8 MB + timeout + `503`/`429`; disco em cota; logs sem IP persistido |
| Zip bomb, path traversal, executáveis | limites de entradas/tamanho/razão, rejeição de symlink/`..`, só `manifest.json` + WAV PCM, extração controlada em diretório aleatório, nunca executar conteúdo |
| Áudio vazio/junk/silêncio | validação local + VAD/clipping no servidor; rejeição com motivo; quarentena e moderação |
| Frase errada ou fala de terceiros/menores | instrução clara, só 18+, revisão antes de enviar, ASR leve/sinalizador e revisão humana; rejeitar lote com terceiros |
| PII em manifesto/logs | enums fixos, sem texto livre, sem device IDs/contas; campos técnicos limitados; revisão do batch antes do snapshot; Sentry sem áudio |
| Voz re-identificável / privacidade | opt-in explícito, áudio privado por padrão, consentimento versionado, exclusão por lote antes do snapshot, aviso de que depois do treino não há "desaprendizado" |
| Exposição do endpoint/HA | serviço isolado atrás do NPM sem Authelia mas sem leitura, sem listagem, sem debug, sem stack trace; TLS; só rotas de upload/delete/health; não expõe HA/LiteLLM; opção Tailscale restringe ainda mais |
| Disco do HA quase cheio | cota + limpeza de `incoming/`/`rejected/` + monitorar 26 GB livres; snapshots no Mac e cópia opcional |
| Viés de 5–10 testadores | splits por contribuidor, held-out, métricas por voz/dispositivo; não declarar vitória com 1–2 vozes; manter sintético/público |
| Sobrecarga de moderação | no piloto são poucos lotes; fila semanal; se crescer, amostragem + regras automáticas (fora do piloto) |
| Licença/impublicabilidade | CC0 nos lotes do piloto; documentar em `DATA_SOURCES.md`; não misturar fontes NC; revisar `lessac`/RIR antes de publicar modelo |
| Falha de rede no envio | rascunho local preservado; retry manual; sem background; idempotência por `batch_id` (reenvio do mesmo UUID devolve o mesmo recibo/`DUPLICATE` tratado) |

## 13. Critérios de aceite, fases e plano de implementação

### Critérios de aceite do piloto (v1)

1. Especificação/ADR aprovados pelo lead (decisões da seção 14) com consentimento, licença,
   backend, esquema do manifesto, regras de servidor e plano de moderação fechados.
2. App: opt-in desligado por padrão; consentimento versionado; sessão de 10 clipes + ambiente
   opcional; revisão/regravar/apagar; validação local; ZIP único; upload HTTPS só em primeiro plano,
   Wi-Fi-only por opção; recibo local + exclusão pelo app; nenhuma PII no manifesto; nenhum áudio
   em log/Sentry; testes JVM e de UI/previews verdes (`mise run check` e `design-check`).
3. Backend: endpoint responde/valida/rejeita dentro dos limites; quarentena e moderação funcionam;
   dedupe por hash; lote aprovado vira snapshot com splits por contribuidor+aparelho+sessão e
   held-out; `DELETE` remove o lote antes do snapshot e devolve 409 depois; nada em git.
4. Privacidade/Play: política atualizada (v1.3) e `.html` regerado, Data Safety revisado, texto e
   prints da Play analisados no PR do app; revisão única do lead antes do merge.
5. Piloto com 5–10 testadores: pelo menos os primeiros lotes reais aprovados; medir taxa de
   rejeição local/servidor, motivos, tamanho/custo (deve ser ~0), abuso e tempo de moderação;
   nenhum incidente de PII.
6. v6e: treinado/avaliado só depois do piloto, contra v3/v5/Hey Jarvis no mesmo protocolo, com
   held-out de contribuidores novos; decisão de promover/manter v3 registrada no ADR 0027/0035.

### Fases

1. **Fase 1 (agora):** este ADR + índice + plano — feito; decisões abertas e revisão do lead.
2. **Fase 2 (implementação):** app (Design System, previews, testes, `mise run check`), backend
   (`tools/voice-pilot/` + deploy no HA/NPM + ingresso externo), docs/legal/Play; PR(s) com prints
   e análise Play Store; revisão única do lead Lume antes do merge.
3. **Fase 3 (piloto):** recrutar 5–10 testadores, rodar, moderar, medir e registrar resultados
   (sem áudio no repo); ajustar limiares/UX se necessário.
4. **Fase 4 (v6e):** snapshot congelado, treino/avaliação do v6e e decisão no ADR 0027.

### Plano de implementação (arquivos/classes/testes/PRs)

**PR A — app (Lume, Design System, opt-in e envio):**

- `data/SettingsRepository.kt` (ou `data/ContributionPreferences.kt` novo): chaves `opt_in`,
  `consent_version`, `consent_accepted_at`, `wifi_only`, `install_id`, recibos
  (`batch_id`/`delete_token`/data/estado); defaults `opt_in=false`, `wifi_only=true`; testes
  `ContributionPreferencesTest`/`SettingsRepositoryTest`.
- `audio/contribution/` (pacote novo; sem rede/UI):
  - `ContributionScript.kt`: roteiro fixo (IDs, frases, condições, ordem, limites);
  - `ContributionManifest.kt`: modelo + JSON canônico pseudonimizado (sem dados pessoais diretos), validação de enums/limites;
  - `ContributionAnalyzer.kt`: nível, clipping, duração, VAD por energia e limiares (constantes
    em `ContributionScript`/`ContributionAnalyzer`, sem Silero); `ContributionWav.kt`
    (PCM16→WAV 16 kHz mono, sem chunks extras);
  - `ContributionZip.kt`: escreve/valida ZIP (manifest + clips, limites);
  - `ContributionUploader.kt`: OkHttp HTTPS (reusa padrão de clientes; sem chave de API; sem
    redirects para outro host; Wi-Fi-only via `ConnectivityManager` injetável; timeouts; sem log de
    corpo; `DELETE` com token); `ContributionReceipt.kt`;
  - `VoiceContributionState.kt`/`SettingsViewModel.kt` + `AndroidContributionBackend.kt`: estado
    da sessão, gravação pelo `AudioCapture` (mesmo `AudioRecord`/fan-out, sem novo serviço),
    revisão, envio e exclusão;
  - testes JVM (fakes/MockWebServer): `ContributionScriptTest`, `ContributionManifestTest`
    (sem PII, contrato/enums), `ContributionAnalyzerTest` (limites/clipping/VAD),
    `ContributionZipTest` (WAV/limites/zip inválido), `ContributionUploaderTest`
    (sucesso/erros/409/409/rate limit/Wi-Fi-only/DELETE), `VoiceContributionViewModelTest`
    (opt-in/consentimento/versão/regravar/enviar/excluir).
- UI em `ui/settings/`: `VoiceContributionPage.kt` (consentimento, sessão, revisão, envio,
  recibos) usando só tokens/componentes do DS; `SettingsModels.kt` (`SettingsPage.CONTRIBUTE`),
  `SettingsPages.kt` (linha do hub, grupo e rota da página, selo), `SettingsScreen.kt`/
  `SettingsViewModel.kt`/`SettingsBackend` (estado, gravação e envio; sobrevive à rotação);
  `AppContainer` injeta o controller/uploader (fake via `TestHooks` só em debug; sem reflexão).
  Novos componentes do DS só se indispensáveis, em `ui/designsystem/` com preview; `LumeConfirmDialog`
  e `LumeNotice` já existentes para avisos/descarte/erro.
- Testes instrumentados: `VoiceContributionDeviceTest` (fluxo opt-in→sessão fake→revisão→envio
  fake→recibo→exclusão; sem áudio real/privado) em `@Full`, com ID novo no catálogo
  `docs/e2e-roteiro-device.md`; `SettingsHubDeviceTest` cobre a linha/página nova se aplicável.
- Previews/prints: adicionar previews (claro/escuro) em `DesignPreviewActivity`/`LumePreviewCatalog`
  para consentimento, sessão, revisão e enviado; prints em `docs/design/configuracoes/prints/` ou
  `docs/design/crowdsourcing/` e link no PR; documentar UI em `docs/design/configuracoes.md` (nova
  seção) ou `docs/design/crowdsourcing.md` referenciada pelo ADR.
- `mise run check` + `mise run design-check` verdes; nenhuma baseline de guardrail aumentada.

**PR B — backend/ingestão (tools/voice-pilot; deploy fora do app):**

- `tools/voice-pilot/server.py` (HTTP interno: `POST /v1/voice-contributions`, `DELETE`, `GET
  /healthz`; limites, rate limit em memória, gravação atômica em `incoming/`→`quarantine/`,
  metadados no SQLite sem IP; token de exclusão só em hash);
- `tools/voice-pilot/validate.py`, `ingest.py`, `snapshot.py` (validação estrutural/WAV/VAD/hash/
  dedupe, ASR leve opcional, fila de moderação, exclusão por lote, snapshots imutáveis com splits
  por contribuidor+aparelho+sessão e held-out); `README.md` com layout de diretórios, env
  (`$LUME_VOICE_DATA` fora do git), retenção e operação; testes stdlib (`unittest`) com WAVs
  sintéticos gerados em teste (sem voz privada);
- Deploy: novo container/add-on no `ha-addons` (PR separado, fora deste repo) + host no NPM
  (`voz.<domínio-interno>` ou nome aprovado) + ingresso externo (Tailscale ou Cloudflare Tunnel
  conforme decisão 3); `/share/lume-voice-pilot/` com permissões restritas; **sem mudanças no HA
  nesta fase**.

**PR C — privacidade, Play Store e docs (incluído no PR #103, revisão Lume):**

- **Feito:** `docs/legal/privacy-policy.md` **v1.3** + `docs/legal/privacy-policy.html` regenerado
  com `docs/legal/build-html.py` (`--check` ok): corrige "não recebe áudio" para distinguir
  conversa vs contribuição opt-in e cria a **seção 7 — Contribuição de voz opcional (piloto “oi,
  Lume”)** com dados/manifesto enumerados, finalidade, base legal (consentimento + legítimo
  interesse de segurança/rate limit), licença CC0 condicional a publicação futura (sem prometer
  dataset/modelo abertos enquanto `libritts_r`/`lessac`/RIR não resolvidos), retenção explícita
  (incoming 24 h; rejeitados 7 d; quarentena sem moderação 30 d; **todo áudio** inclusive quarentena/
  aceitos/snapshots 90 d pós-piloto; snapshot congelado nos metadados/índices; manifestos
  sanitizados, índices de snapshot HMAC, tombstones e hashes de dedupe até 2 anos pós-piloto;
  tombstones 2 anos da exclusão; backups com a mesma retenção), exclusão antes do snapshot com
  anonimização de `install_id`/`session_id`/`device_model`/`android_api` (PR #104), pós-snapshot sem
  exclusão/“desaprendizado”, Sentry/logs sem áudio, IP/proxy sem acesso ao lote. **Cloudflare
  (condicional):** pode processar metadados de conexão e atuar como proxy reverso/TLS; se o túnel
  for escolhido, política/Data Safety atualizados e avaliado TLS ponta a ponta ou Tailscale;
  enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o
  conteúdo. Referências de seção renumeradas (direitos §11, crianças §12, alterações §14).
- **Feito:** `docs/play-store/README.md` com análise da ficha/screenshots (só anunciar se o build
  distribuído tiver endpoint configurado; sem prometer dataset/modelo abertos), **matriz de Data
  Safety** (Audio files → Voice or sound recordings opcional/consentido, não compartilhado com áudio
  privado — muda se dataset público —, App functionality, em trânsito, exclusão até snapshot,
  rejeitados 7 d, quarentena sem moderação 30 d, todo áudio ≤ 90 d pós-piloto; Device or other IDs →
  `install_id` UUID aleatório persistente + dados técnicos do manifesto pseudonimizado (sem dados
  pessoais diretos: nome, e-mail, conta, localização, IP), opcional, App functionality/segurança;
  sem background; IP/metadados fora do lote; NPM sem access log ou retenção curta; após o cleanup
  ficam manifesto sanitizado/índices HMAC/tombstones/hashes de dedupe até 2 anos pós-piloto,
  tombstones 2 anos da exclusão, backups com a mesma retenção; Cloudflare condicional: pode
  processar metadados de conexão e atuar como proxy reverso/TLS; se túnel escolhido, política/Data
  Safety atualizados e avaliado TLS ponta a ponta ou Tailscale; enquanto o áudio bruto for privado e
  o ingresso não usar túnel, a Cloudflare não recebe o conteúdo) e passo manual do Play Console
  (publicar URL da política v1.3 e revisar Data safety).
- **Feito:** `tools/wakeword/DATA_SOURCES.md` com a seção condicional do piloto (consentimento,
  CC0/áudio privado, splits, retenção, anonimização/limpeza do PR #104, dados fora do git); ADR
  0027/0035/índice e `docs/design/crowdsourcing.md` atualizados; `docs/e2e-roteiro-device.md` com
  U-21/U-22.
- **Pendente (manual/`verificar`):** publicar a política v1.3 no GitHub Pages e salvar Data Safety
  + URL no Play Console (passo a passo no `docs/play-store/README.md`); cartões do usuário podem
  ajustar licença/áudio/backend antes do merge (condicionais na matriz); backend/ingestão PR #104
  (não alterado aqui).

**Matriz de Data Safety (condicional aos cartões do usuário; espelho no `docs/play-store/README.md`):**

| Categoria Play | Dado | Coletado? | Compartilhado? | Finalidade | Observações |
| --- | --- | --- | --- | --- | --- |
| Audio files → Voice or sound recordings | Clipes da contribuição (5 “oi, Lume” + 5 negativas + ambiente opcional 3 s; WAV 16 kHz mono) | Sim, opcional/consentido (opt-in off; só ao tocar Enviar; sem background) | Não com áudio privado (default); **Sim se dataset público** (condicional) | App functionality (melhorar a wake word “oi, Lume”) | Em trânsito (HTTPS); sem áudio no Sentry/logs; exclusão até o snapshot; rejeitados 7 d; quarentena sem moderação 30 d; **todo áudio** (inclusive quarentena/aprovados/snapshots) 90 d pós-piloto; snapshot imutável nos metadados/índices e sem áudio além de 90 d |
| Device or other IDs | `install_id` UUID v4 aleatório persistente + dados técnicos do manifesto pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP) (modelo sanitizado, API Android, versão do app/modelo) | Sim, opcional/consentido (só no lote enviado) | Não com áudio privado; **Sim se dataset público** (condicional) | App functionality + Security/fraud prevention (rate limit e splits) | Não é conta/publicidade/ID de hardware; anonimizado no DELETE (PR #104); tombstones sem ele. Após o cleanup: manifesto sanitizado, índices HMAC sem IDs crus/device/`accepted_at`, tombstones/hashes de dedupe até 2 anos pós-piloto (tombstones 2 anos da exclusão); backups com a mesma retenção |
| Relatórios técnicos de erro (existente) | Dados técnicos/Sentry | Sim em release, sem áudio/conteúdo | Não | App functionality/Diagnostics | Sentry não recebe áudio da contribuição nem armazena IP |

Notas: IP/metadados de conexão processados transitoriamente só para segurança/limite, fora do
lote; NPM sem access log ou retenção curta; **Cloudflare (condicional):** pode processar metadados
de conexão e atuar como proxy reverso/TLS; se o túnel for escolhido, declarar Cloudflare como
provedor de ingresso/terceiro, atualizar política/Data Safety e avaliar TLS ponta a ponta ou
Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe o
conteúdo. Sem coleta em segundo plano. Criptografia em trânsito = Sim; exclusão = Sim (apagar pelo
app antes do snapshot ou pedir por e-mail com o `batch_id`; explicar limitação pós-snapshot e que o
áudio é removido em até 90 dias após o fim do piloto).

**Fronteira do lead Lume (aprovação antes do merge):**

- **Design System/previews:** aprovar componentes/tokens novos (se houver), previews claro/escuro e
  prints das telas reais no PR; a página entra em Configurações (hub + página, sem controles na
  tela principal) e o guardrail `mise run design-check` não pode aumentar baseline.
- **Privacidade/Data Safety/política de privacidade:** revisar e aprovar o texto final do
  consentimento, a política v1.3 + `.html`, a matriz de Data Safety/Play Console e a retenção.
- **Play Store:** textos, screenshots, análise da página e declarações atualizadas no PR.
- **Revisão única:** um PR de revisão do lead (UI, privacidade, Play Store) antes do merge; nada de
  áudio/dados privados no repo, PR, issue ou Sentry.

## 14. Decisões abertas (cartões)

> **Ainda pendentes com o usuário (26/12/2026):** os defaults recomendados estão implementados
> (CC0, áudio bruto privado, backend próprio atrás do NPM), mas licença/áudio bruto/backend não
> estão fechados como definitivos. Se o áudio bruto virar público (cartão 2) ou o ingresso usar
> Cloudflare Tunnel (cartão 3), a política, o consentimento, `DATA_SOURCES.md` e a matriz de Data
> Safety acima precisam ser atualizados antes do merge/publicação (no túnel, a Cloudflare pode
> processar metadados de conexão e atuar como proxy reverso/TLS; será avaliado TLS ponta a ponta ou
> Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare não recebe
> o conteúdo); nenhuma promessa de dataset/modelo abertos deve ser publicada enquanto
> `libritts_r`/`lessac`/RIR não forem resolvidos.

1. **Licença dos lotes aceitos:** `CC0-1.0` (recomendado — mais simples para publicação futura +
   modelo Apache-2.0) × `CC-BY-4.0` (atribuição obrigatória; precisa de registro de autoria sem
   PII) × só uso interno (não redistribuir). Afeta consentimento, manifesto, política e
   `DATA_SOURCES.md`.
2. **Áudio bruto:** privado (recomendado — só modelo/snapshot privados no piloto) × dataset
   público (ex.: Hugging Face; muda Data Safety para "compartilhado", retenção, exclusão e
   política).
3. **Backend:** servidor próprio atrás do NPM (recomendado, R$ 0) × Firebase Blaze (exige cartão).
   Se próprio: ingresso externo por **Tailscale** (mais fechado, exige instalar/compartilhar nó) ×
   **Cloudflare Tunnel** gratuito (URL pública para testadores; exige autorizar na conta
   Cloudflare e declarar Cloudflare como ingresso/terceiro que pode processar metadados de conexão e
   atuar como proxy reverso/TLS; se escolhido, atualizar política/Data Safety e avaliar TLS ponta a
   ponta ou Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare
   não recebe o conteúdo) × piloto só de conhecidos na LAN/Tailscale.
4. **Moderação:** lead/owner revisa todos os lotes do piloto (recomendado) × amostragem; quem
   revisa, prazo (ex.: semanal) e destino dos rejeitados.
5. **Recrutamento/testadores e convite:** quem recruta os 5–10, se `X-Pilot-Invite` é exigido e
   como é distribuído; se o ambiente opcional de 3 s entra no v1 (recomendado sim).
6. **Retenção e snapshots:** aprovar prazos recomendados (incoming 24 h; rejeitados 7 dias;
   quarentena sem moderação 30 dias; **todo áudio** inclusive quarentena/aceitos/snapshots até 90
   dias pós-piloto; snapshot congelado nos metadados/índices; manifestos sanitizados, índices HMAC,
   tombstones e hashes de dedupe até 2 anos pós-piloto; tombstones 2 anos da exclusão; backups com a
   mesma retenção) e o tamanho mínimo do held-out (ex.: ≥ 2 contribuidores inteiros).

## 15. Pendências (`verificar`)

- Cartões 1–6 ainda pendentes com o usuário; se algo mudar (licença/áudio público/Cloudflare),
  atualizar consentimento/política/Data Safety/`DATA_SOURCES.md` antes do merge. O texto
  atual/final do consentimento está em `strings_contribution.xml` e a política v1.3 no mesmo PR
  #103; não fechar como definitivo enquanto os cartões estiverem abertos.
- **Revisão do lead Lume aplicada (PR #103):** página movida para o grupo **Sobre** e oculta com
  `VOICE_CONTRIBUTION_URL` vazio (sem "indisponível"); consentimento com manifesto técnico
  pseudonimizado (sem dados pessoais diretos: nome, e-mail, conta, localização, IP) enumerado,
  "sem conta"/IP fora do lote, retenção explícita (incoming 24 h; rejeitados 7 d; quarentena 30 d;
  todo áudio 90 d pós-piloto; manifesto sanitizado/índices HMAC/tombstones/hashes de dedupe até 2
  anos pós-piloto; tombstones 2 anos da exclusão; backups com a mesma retenção), CC0 condicional a
  publicação futura e link "Ler a política de privacidade"; recibo mostra/copia `batch_id`
  completo; acessibilidade (liveRegion/heading na rejeição, medidor rotulado, headings de
  revisão/envio); PR C incluído (política v1.3 + `.html`, play-store/README, DATA_SOURCES, matriz
  Data Safety; Cloudflare condicional verdadeira: pode processar metadados de conexão e atuar como
  proxy reverso/TLS; se túnel escolhido, política/Data Safety atualizados e avaliado TLS ponta a
  ponta ou Tailscale; enquanto o áudio bruto for privado e o ingresso não usar túnel, a Cloudflare
  não recebe o conteúdo). Prints/previews: hub (Sobre + selos), rejeição, erro e enviando,
  Creme/Maré, em `docs/design/crowdsourcing/prints/`.
- **Ajustes da revisão automática (P1–P3):** auto-stop para antes do limite e trunca o PCM em
  `maxDurationMs * 16` amostras (teste de auto-stop frases/ambiente); cancelar/revogar durante o
  envio cancela `contributionUploadJob` e ignora callbacks tardios (geração/fase); **Regravar** na
  revisão volta direto a `REVIEW_ALL` quando os demais já existem; `device.model` sanitizado em
  `^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$` (sem pontuação inicial, fallback `unknown`, testado com modelos reais e `.foo`/`_x`/`+a`/`-`); negação de
  `RECORD_AUDIO` mostra feedback com **Abrir ajustes**; retry manual reusa os mesmos
  `batch_id`/`session_id`/`delete_token` (token gerado no app em `X-Delete-Token`, 200/201 de
  sucesso, `retryOnConnectionFailure=false`); `wake_model.sha256` usa `MicroWakeWordModel.SHA256`;
  convite opcional por `VOICE_CONTRIBUTION_INVITE` → `X-Pilot-Invite` (vazio por padrão); testes
  novos de auto-stop, regravar individual, permissão negada, revogação durante envio e contrato
  cruzado (`ContributionContractTest`).
- Testes desta revisão: `mise run check` e `mise run design-check` verdes; `VoiceContributionDeviceTest`
  (U-21 fluxo com rejeição/recibo copiável/exclusão e U-22 endpoint vazio ocultando linha/página)
  no emulador API 37; A32 ficou com a tela bloqueada na execução anterior — rodar no A32 e validar
  limiares locais/servidor com áudio real no A32 e em outro aparelho.
- Rascunho local da sessão: nesta entrega o rascunho vive no `SettingsViewModel` (sobrevive à
  rotação, à navegação e a erro/cancelamento de envio); persistir os clipes em `filesDir/contribute/draft`
  para sobreviver à morte do processo não foi implementado (fica como `verificar`/próximo).
- Backend/ingestão (PR #104, outro owner): endpoint HTTPS real, limites/rate limit, validação de
  zip/áudio/manifesto, quarentena/moderação/snapshot, exclusão por lote com anonimização de
  `install_id`/`session_id`/`device_model`/`android_api` no DELETE (mantendo `batch_id`, token
  hash, hashes e timestamps) e limpeza automática (incoming 24 h, rejected 7 d, quarentena sem
  moderação 30 d, **todo áudio** inclusive quarentena/aprovados/snapshots 90 d pós-piloto
  configurável; após o cleanup, manifesto sanitizado sem `install_id`/`session_id`/`device`/
  `accepted_at`, índices de snapshot com `contributor_id`/`session_key` HMAC e sem IDs crus/device/
  `accepted_at`, tombstones e hashes de dedupe até 2 anos pós-piloto, tombstones 2 anos da exclusão;
  backups privados com a mesma retenção e expurgo/rotação após o cleanup); deploy no HA/NPM e
  ingresso externo (Tailscale × Cloudflare Tunnel condicional) — não alterado neste PR.
- Play Console (manual): publicar `docs/legal/privacy-policy.html` v1.3 no GitHub Pages, colar a
  URL da política em Configurar → Política do app/ficha e preencher/confirmar Data Safety com a
  matriz do §13 (passo a passo em `docs/play-store/README.md`); revisão de privacidade do lead.
- Configuração real do host/ingresso no NPM/HA (fora desta fase; só depois da aprovação): host
  `voz.<domínio-interno>` (ou nome escolhido), TLS wildcard, NPM sem access log ou retenção curta,
  container/serviço, volume em `/share/lume-voice-pilot/`, cota/limites; testar de fora (Tailscale
  e/ou Cloudflare Tunnel).
- Teste de campo dos limiares locais/servidor no A32 e em outro aparelho (não só emulador).
- Validação de que o `allowBackup=false`/Keystore/Network Security Config continuam válidos sem
  nova permissão (só `INTERNET`/`ACCESS_NETWORK_STATE`/`RECORD_AUDIO` já existentes; Wi-Fi-only usa
  `ConnectivityManager` sem nova permissão).
