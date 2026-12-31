# ADR 0036 — Migração do backend do piloto de voz para us-east1 (cota gratuita do Firebase)

- **Status:** **validada** (A32, release 0.1.10) — migração cloud, código/docs, smoke real no A32
  pelo release 0.1.10 e decisão da Play Console/política v1.6 concluídos; só o Scheduler horário
  observado fica `verificar`.
- **Data:** 30/12/2026 (local; 31/12/2026 UTC para a string do consentimento).
- **Issue:** [#129](https://github.com/tiheat/lume-android-assistant/issues/129) — migrar
  Storage/Functions/Firestore/Logging para `us-east1`, recuperar a cota gratuita do Firebase e
  descartar o lote de teste em quarentena (autorizado pelo usuário em 30/12/2026).
- **Relacionado:** [ADR 0035](0035-crowdsourcing-voz-oi-lume.md) (piloto opt-in de voz "oi, Lume"
  e backend Firebase), [ADR 0002](0002-segredos-identidade.md) (privacidade/segredos),
  [ADR 0018](0018-sentry.md) (sem áudio em Sentry/logs), [ADR 0014](0014-https-rede.md).
- **Evidências:** `tools/voice-pilot-firebase/` (`scripts/deploy.sh`, `scripts/verify.sh`,
  `functions/main.py`, `README.md`, `PRIVACY_FACTS.md`, `DESIGN.md`),
  `app/src/main/java/com/tiago/androidassistant/audio/contribution/ContributionModels.kt`,
  `app/build.gradle.kts`, `app/src/main/res/values/strings_contribution.xml`,
  `docs/legal/privacy-policy.md` + `.html` (v1.6), `docs/play-store/README.md`,
  `docs/design/crowdsourcing.md`, `tools/wakeword/DATA_SOURCES.md`.

## Contexto

O backend do piloto de voz (ADR 0035) foi provisionado em 28/12/2026 em
`southamerica-east1` (São Paulo): Firestore `(default)` Native, bucket dedicado
`lume-android-assistant-voice-pilot-audio`, Cloud Functions/Cloud Run, Cloud Scheduler,
Cloud Logging e Artifact Registry. O estado encontrado em 30/12/2026 era:

- Firestore `(default)` em `southamerica-east1` com **`freeTier=false`**;
- Cloud Storage em `southamerica-east1` (região **fora** da cota gratuita do Cloud Storage);
- Functions/Scheduler/Logging/Artifact Registry em `southamerica-east1`;
- 1 lote de teste em quarentena no bucket antigo (`quarantine/3a72b68c-....zip`), sem lotes
  aprovados/snapshot; `config/pilot` com `enabled=true`, `global_cap=200`,
  `accepted_consent_versions=["piloto-2026-12-28-v3"]`,
  `pilot_started_at=2026-12-28T22:13:12Z`.

Com billing Blaze ativo, Storage fora das regiões elegíveis e Firestore sem `freeTier`
geram custo fora da cota gratuita mesmo com piloto pequeno.

## Decisão

Migrar o backend do piloto para **`us-east1`** (Estados Unidos; Carolina do Sul):

1. **Firestore:** apagar o database `(default)` em `southamerica-east1` (descartando o lote de
   teste em quarentena, autorizado), aguardar a exclusão e criar Firestore Native `(default)` em
   `us-east1` com **PITR desligado**; confirmar `freeTier=true` pela Firestore Admin API.
   Habilitar TTL `expire_at` em `rate_limits`/`uid_limits`, aplicar rules/índices e recriar
   `config/pilot` com `pilot_started_at=2026-12-28T22:13:12Z`, `global_cap=200`,
   `invite_required=false`, `accepted_consent_versions=["piloto-2026-12-31-v4"]`,
   `enabled=true` (operacional após validação) e `config/counters`.
2. **Storage:** criar bucket dedicado novo `lume-android-assistant-voice-pilot-audio-use1` em
   `us-east1` (Uniform access, Public Access Prevention enforced, soft delete 0, sem
   versionamento, sem CORS, lifecycle `incoming/` 1 dia e `rejected/` 7 dias, IAM
   `roles/storage.objectAdmin` para `voice-pilot-fn@lume-android-assistant.iam.gserviceaccount.com`);
   o nome antigo não é reutilizado. O bucket default `lume-android-assistant.firebasestorage.app`
   permanece vazio (0 objetos do piloto) para o deploy das Storage rules (deny).
3. **Functions/Scheduler/Artifact Registry/Logs:** `functions/main.py` (decorators e config),
   `scripts/deploy.sh`, `scripts/verify.sh`, `app/build.gradle.kts` e
   `ContributionModels.DEFAULT_REGION` passam a `us-east1`; o deploy cria
   `prepareContribution`, `completeContribution`, `deleteContribution` e `runRetention` em
   `us-east1`; o Scheduler `firebase-schedule-runRetention-us-east1` é criado pelo
   `on_schedule`; o bucket de log `voice-pilot-app-logs` e o sink são recriados em `us-east1`
   (retenção 1 dia, mesmas exclusões do `_Default`); Artifact Registry `gcf-artifacts` é
   recriado em `us-east1` pelo deploy.
4. **Limpeza:** remover Functions/Cloud Run, Scheduler, sink/bucket de logs, repositório
   Artifact Registry e buckets (`lume-android-assistant-voice-pilot-audio`,
   `gcf-v2-sources-...`, `gcf-v2-uploads-...`) antigos em `southamerica-east1`; conferir que
   não sobram recursos ativos na região antiga.
5. **App/CI:** secrets do environment `release` no GitHub: `VOICE_FIREBASE_REGION=us-east1`
   e `VOICE_FIREBASE_STORAGE_BUCKET=lume-android-assistant-voice-pilot-audio-use1` (os demais
   `VOICE_FIREBASE_*` inalterados).
6. **Consentimento/política:** bump do consentimento para **`piloto-2026-12-31-v4`** (data UTC
   atual; invalida `v3`/`v2`/`v1`) e da política de privacidade para **v1.6 (30/12/2026)**,
   declarando armazenamento/processamento nos EUA (`us-east1`) e a **transferência
   internacional de dados** (LGPD, art. 33) com a Google LLC como subprocessador; atualizar
   `PRIVACY_FACTS.md`, `docs/play-store/README.md`, ADR 0035/índice, `DATA_SOURCES.md` e
   `strings_contribution.xml` (texto do consentimento e nota de privacidade). Prints das
   telas de consentimento (`settings-contribute-consent` e `consent-full`, Creme/Maré) são
   regenerados por mudarem de texto.

## Cotas e limites considerados

- **Cloud Firestore (free tier):** 1 GiB armazenado, 50 mil leituras de documentos/dia e 20 mil
  escritas/dia (e 20 mil exclusões/dia); `freeTier=true` confirmado após recriar em `us-east1`.
- **Cloud Storage (free tier em região elegível, `us-east1`):** 5 GB-mês de armazenamento
  Standard, 5 mil operações de upload (Class A)/mês e 50 mil downloads/consultas (Class B)/mês
  (o piloto usa bucket privado com soft delete 0, sem versionamento e lifecycle);
- **Cloud Functions 2nd gen:** 2 milhões de invocações/mês, 400 mil GB-segundos e 200 mil
  GHz-segundos, 5 GB de saída de rede/mês;
- **Cloud Logging:** 50 GiB/mês por projeto no free tier; o bucket do app tem retenção de 1 dia
  e o sink exclui request logs do Cloud Run (com `remoteIp`) e os logs das funções do piloto;
- **Cloud Scheduler:** 3 jobs/mês gratuitos (o piloto usa 1);
- **Guardrails do piloto:** `config/pilot.global_cap=200` lotes ativos, limites por UID/IP
  (10 uploads aceitos/24 h por UID; 20/h e 100/24 h por IP; 60 `complete`/h; 30 `delete`/h),
  ZIP ≤ 8 MiB, `min_instances=0`/`max_instances` baixos, kill switch
  `config/pilot.enabled`, budget alert US$ 5/mês (alerta, não corta gasto);
- **Retenção:** 24 h upload incompleto, 7 d rejeitado, 30 d quarentena sem moderação,
  **todo áudio em até 90 dias após o fim efetivo** (teto do piloto de 90 dias → ≤180 dias do
  início), +90 d apaga usuários anônimos do Auth e destrói/rotaciona o HMAC do UID, metadados
  sanitizados/índices HMAC/tombstones/hashes até 2 anos.

## Alternativas descartadas

- **Permanecer em `southamerica-east1`:** Storage continuaria fora da cota gratuita e o
  Firestore `(default)` existente tem `freeTier=false` e localização imutável; exigiria
  continuar pagando ou migrar para um projeto novo, perdendo o projeto `lume-android-assistant`.
- **Trocar apenas o bucket para `us-east1`:** reduziria parte do custo, mas manteria o
  Firestore sem free tier e as Functions/Scheduler/Logs fora da região; a latência
  cross-region e o custo de egress aumentariam e a política já precisaria mudar de região.
- **Manter o bucket default do Firebase Storage como bucket do piloto:** ele está em
  `southamerica-east1` e não pode ter a localização alterada; o piloto usa bucket dedicado
  desde a ADR 0035, então um bucket novo em `us-east1` é necessário.

## Consequências

- **Positivas:** custo do backend volta às cotas gratuitas do Firebase/Google Cloud; mantém o
  mesmo projeto, domínios e regras de privacidade; `verify.sh` passa a checar `us-east1` e
  `freeTier=true`; a migração elimina recursos antigos em `southamerica-east1`.
- **Trade-off de residência de dados / transferência internacional:** o áudio e os metadados
  do piloto passam a ficar armazenados/processados nos **Estados Unidos** (`us-east1`), em vez
  do Brasil. Para usuários no Brasil isso é **transferência internacional de dados** (LGPD,
  art. 33), baseada nos termos/DPA/SCCs do Google Cloud e declarada na política v1.6 e no
  consentimento v4; a Google LLC continua como subprocessador. O texto do consentimento muda,
  então o aceite anterior é invalidado e o app pede novo aceite v4.
- **Dados descartados:** o único lote de teste em quarentena do bucket antigo foi descartado
  (autorizado); nenhum snapshot/dado aprovado existia. As regras do `config/pilot` preservam o
  `pilot_started_at` original e o teto de 90 dias.
- **Play Console/Data Safety:** a política **v1.6** (HTML) foi publicada no GitHub Pages no mesmo
  URL (`https://tiheat.github.io/lume-android-assistant/legal/privacy-policy.html`); o usuário
  decidiu em 31/12/2026 que o URL não muda e o Data Safety **não muda** (a transferência
  internacional já está declarada na política v1.6); o app Firebase `com.tiago.lume` tem 3
  SHA-256 cadastrados. `PRIVACY_FACTS.md` conferido.

## Verificação e o que fica `verificar`

- [x] Código/docs/scripts com `us-east1`, bucket novo, consentimento v4/política v1.6 e
  `scripts/verify.sh` adaptado (inclui checagem de `freeTier=true`).
- [x] Firestore `(default)` recriado em `us-east1`, PITR off, `freeTier=true`, TTLs
  `rate_limits`/`uid_limits` habilitados, rules/índices e `config/pilot` recriados.
- [x] Bucket `lume-android-assistant-voice-pilot-audio-use1` em `us-east1` endurecido, com
  lifecycle e IAM da SA.
- [x] Functions/Scheduler/Logs/Artifact Registry em `us-east1`; recursos antigos em
  `southamerica-east1` removidos.
- [x] Testes offline do backend (41 testes) e `mise run check`; `verify.sh` executado com
  sucesso (bucket `US-EAST1`, Firestore `us-east1`/`freeTier=true`/PITR off, TTLs ENABLED, log
  bucket 1 dia, sink/exclusões, Scheduler `ENABLED`, functions em `us-east1`, Auth Anonymous,
  secrets/SA).
- [x] Smoke mínimo: os 3 callables em `https://us-east1-lume-android-assistant.cloudfunctions.net/*`
  respondem HTTP 401 `UNAUTHENTICATED` sem auth/App Check (esperado, não 404/500);
  `prepareContribution` usa `VOICE_STORAGE_BUCKET=lume-android-assistant-voice-pilot-audio-use1`
  e a SA `voice-pilot-fn`; Scheduler `firebase-schedule-runRetention-us-east1` `ENABLED`; bucket
  default vazio (0 objetos) e recursos antigos de `southamerica-east1` removidos (bucket de log
  antigo em `DELETE_REQUESTED`).
- [x] Release **0.1.10** publicado: tag `v0.1.10` em `400c37d` (contém #126, #128, #130, #131);
  run `52897351089` com `success` (build assinado, envio do AAB ao internal da Play e GitHub
  Release), secrets `VOICE_FIREBASE_REGION=us-east1` e bucket novo em uso.
- [x] **Smoke real no A32** (SM-A325M, Android 13, app 0.1.10): lote recebido em estado
  quarantena (**18 clipes**, ZIP de **643.418 bytes**) no bucket
  `lume-android-assistant-voice-pilot-audio-use1` em `us-east1`, com
  `consent_version=piloto-2026-12-31-v4`, licença `CC0-1.0`, `validated=true`, áudio privado e
  `config/pilot` com `enabled=true`, `global_cap=200`, `invite_required=false`,
  `pilot_started_at=2026-12-28T22:13:12Z`; sem erro de App Check/permissão.
- [x] **Política v1.6/Play Console:** política v1.6 publicada no GitHub Pages no mesmo URL; URL e
  Data Safety inalterados por decisão do usuário em 31/12/2026 (transferência internacional
  coberta pela política v1.6); app Firebase `com.tiago.lume` com 3 SHA-256 cadastrados.
- [ ] **`verificar`:** Scheduler `firebase-schedule-runRetention-us-east1` observado em execução
  horária (operação pós-release; não bloqueia a validação).
