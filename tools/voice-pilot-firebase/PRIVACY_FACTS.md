# Fatos de privacidade do backend Firebase — piloto de voz "oi, lume" (#75)

Documento de fatos exatos para o owner A redigir a **política de privacidade v1.6** (e
`privacy-policy.html` regenerado), o **texto de consentimento `piloto-2026-12-31-v4`** e o
**Data safety** da Play Console. Reflete o que o backend Firebase implementado neste branch faz
(ADRs 0035 e 0036; DESIGN.md §§5–14). Sem áudio, token, chave ou dado privado.

## 1. Controlador, operador e subprocessadores

- **Controlador/operador do piloto:** o responsável pelo app Lume (desenvolvedor do app, pessoa
  física; contato na política de privacidade do app). O piloto é privado/interno (faixa interna).
  Projeto Firebase: **`lume-android-assistant`** (plano **Blaze ativo**; deploy e smoke real no
  A32/faixa interna validados no release 0.1.10; política v1.6 publicada no mesmo URL e Data
  Safety mantido por decisão do usuário em 31/12/2026 — ADR 0036).
- **Subprocessador de infraestrutura:** **Google LLC / Google Cloud / Firebase** (Firebase Auth,
  App Check, Play Integrity, Cloud Firestore, Cloud Storage, Cloud Functions/Cloud Run, Cloud
  Scheduler, Cloud Logging, Secret Manager, Cloud Billing), sob os termos/DPA do Google Cloud
  (https://cloud.google.com/terms/data-processing-addendum e
  https://cloud.google.com/terms/cloud-privacy-notice). A política deve citar Google/Firebase
  como subprocessador/prestador de infraestrutura, não como finalidade de publicidade.
- **Outros terceiros:** não há analytics/publicidade nem Sentry para o áudio/backend do piloto.
  O app usa Sentry para diagnóstico do app (continua **sem áudio** e sem UID/token/convite).
- **Sem venda/compartilhamento para publicidade:** o áudio e os identificadores do piloto não são
  vendidos nem compartilhados para publicidade; são processados pelo Google/Firebase para
  hospedar/executar o backend.

## 2. Serviços e região (o que fica onde)

| Serviço | Uso | Região/configuração |
| --- | --- | --- |
| Firebase Auth (Anonymous) | login anônimo; `uid` pseudônimo estável por instalação | global (Google); provedor **Anonymous** habilitado manualmente no Console Firebase/Identity Platform (`deploy.sh` não habilita; sem ele `signInAnonymously` falha); App Check enforcement |
| App Check / Play Integrity | atestação de integridade do app em release (Play) | global; Play Integrity só aceita app instalado pela Play (`PLAY_RECOGNIZED`); debug provider só debug/emulador |
| Cloud Firestore (Native) | metadados técnicos, quarentena, snapshots, rate limit, config | **`us-east1`** (EUA; localização imutável); **PITR off**; sem backups agendados; **freeTier=true** (cota gratuita do Firestore) |
| Cloud Storage | ZIPs (`incoming/`, `quarantine/`, `approved/`, `rejected/`) | bucket dedicado **`lume-android-assistant-voice-pilot-audio-use1`** em **`us-east1`** (elegível à cota gratuita do Storage); privado; Uniform access; Public Access Prevention enforced; **sem versionamento**; **soft delete 0** (desligado); sem retention lock; sem CORS/website; criptografia padrão Google; lifecycle `incoming/` 1 dia e `rejected/` 7 dias |
| Cloud Functions 2nd gen / Cloud Run | callables `prepareContribution`, `completeContribution`, `deleteContribution`; função agendada `runRetention` | **`us-east1`**; Python 3.12; `min_instances=0` |
| Cloud Scheduler | job horário da retenção criado por `on_schedule` | **`us-east1`**; timezone `America/Sao_Paulo` |
| Secret Manager | segredos HMAC/token/convite (fora do repo) | automático (Google); acesso só pela SA `voice-pilot-fn` e admin |
| Cloud Logging | logs de aplicação (bucket dedicado **1 dia**) e logs internos/auditoria do Google | bucket da aplicação `voice-pilot-app-logs` em `us-east1`; ver §5 |

- **Transferência internacional:** o áudio e os metadados do piloto são armazenados e
  processados **nos Estados Unidos (`us-east1`, Carolina do Sul, EUA)**, o que
  caracteriza **transferência internacional de dados** a partir do Brasil (LGPD, art. 33), com
  a **Google LLC** como subprocessador. Os serviços gerenciados do Google (Auth, App Check, Play
  Integrity, controle de acesso, faturamento, suporte, logs internos/auditoria e eventual
  replicação de controle) também podem processar dados fora do Brasil/EUA conforme os
  termos/SCCs do Google Cloud. A política e o consentimento devem declarar essa transferência
  internacional (EUA) e as salvaguardas contratuais do Google Cloud.
- **Cota gratuita e custo:** a migração para `us-east1` (ADR 0036) recoloca o projeto nas cotas
  gratuitas do Firebase/Google Cloud: Firestore com `freeTier=true` (1 GiB armazenado, 50 mil
  leituras/dia, 20 mil escritas/dia), Cloud Storage em região elegível (5 GB-mês, 5 mil uploads
  e 50 mil downloads/mês), Cloud Functions (2 milhões de invocações/mês no limite free) e Cloud
  Logging dentro do free tier; o piloto mantém `global_cap=200`, retenção de 90 dias (teto) e
  `config/pilot.enabled` como kill switch. Buckets antigos em `southamerica-east1` e o lote de
  teste em quarentena foram descartados/removidos na migração; o bucket default
  (`lume-android-assistant.firebasestorage.app`) ficou vazio (0 objetos, sem dados do piloto;
  permanece na região antiga apenas para o deploy das Storage rules deny, sem custo de armazenamento).
- **Não há servidor próprio do desenvolvedor:** o app não envia áudio para servidor mantido pelo
  desenvolvedor; envia para o Firebase/Google (subprocessador) quando o usuário opta por
  contribuir. Conversa normal continua sem envio de áudio.

## 3. Dados coletados no piloto (mapa exato)

### 3.1 Áudio e manifesto no ZIP (opt-in, primeiro plano)
- **Áudio bruto:** 18 clipes obrigatórios (3 "oi, lume" perto, 2 a ~1 m, 13 negativas fixas hard-negative: "lume", "o lume", "ei, lume", "volume", "o volume", "oi, Luma", "oi, Lula", "oi, Lucas", "oi, Luana", "oi, ilumina", "liga a luz", "apaga a luz", "oi, tudo bem") +
  1 ambiente opcional, WAV PCM16 16 kHz mono; ZIP ≤ 8 MiB; enviado só ao pressionar Enviar, em
  primeiro plano (**sem coleta/upload em background**).
- **Manifesto técnico (`manifest.json`):** `schema_version=1`, `batch_id`/`session_id`/
  `install_id` (UUIDs aleatórios v4), `consent` (`version`, `license`, `raw_audio`,
  `accepted_at`), `app` (versão/nome), `wake_model` (nome/hash), `device.model` sanitizado +
  `android_api`, `capture` (16 kHz, mono, pcm_s16le, AudioRecord, kws_fanout), `clips`/`ambient`
  (métricas técnicas: duração, pico/RMS dBFS, clipping, VAD, SHA-256). Sem nome, e-mail, conta,
  localização, IP ou transcrição no manifesto. **Dentro do ZIP** os UUIDs `session_id`/
  `install_id` e `accepted_at` ficam crus até o áudio ser apagado.
- **Licença:** lotes aceitos são **CC0 1.0** (`consent.license=CC0-1.0`), mas **`raw_audio=private`**:
  o áudio bruto **não é publicado**; snapshots são privados. A política/consentimento não devem
  prometer dataset/modelo público; publicação futura de derivados só condicional e por decisão
  explícita.

### 3.2 Identificadores e pseudonimização (servidor)
- **UID anônimo do Firebase Auth:** persistente por instalação; **não é login/conta com e-mail**;
  identificador pseudônimo ligado aos lotes. No Firestore fica só o **HMAC-SHA256**:
  - `contributor_id`/`owner_hmac` = HMAC-SHA256(`VOICE_UID_HMAC_SECRET`, `"uid:" + uid`);
  - `install_key` = HMAC-SHA256(`VOICE_HMAC_SECRET`, `"install:" + install_id`);
  - `session_key` = HMAC-SHA256(`VOICE_HMAC_SECRET`, `"session:" + session_id`);
  - IP de rate limit = HMAC-SHA256(`VOICE_HMAC_SECRET`, `"ip:" + ip`).
- **Nunca vão crus para Firestore/logs/export/snapshot:** `install_id`, `session_id`,
  `consent.accepted_at`, `device` no manifesto cru, IP, `delete_token` (só SHA-256), convite (só
  SHA-256 no segredo), URL assinada, áudio/ZIP. O manifesto persistido é sanitizado na validação
  (substitui `session_id`/`install_id` pelos HMACs; remove `device` e `accepted_at`; preserva
  `consent.version/license`, app, modelo, captura, clipes/ambiente métricas/hashes).
- **`device_model` e `android_api`:** dados técnicos sanitizados do aparelho/Android (ex.:
  `SM-A325M`, `33`) ficam no doc do lote só enquanto necessário; são anonimizados em rejeitados
  (7d), quarentena expirada (30d), purga pós-fim+90d e DELETE. Não são IMEI/serial/Android ID.
- **`delete_token`:** gerado no aparelho (≥128 bits), usado como prova de exclusão; o servidor
  guarda só SHA-256; o recibo é local no aparelho.
- **UID/HMAC `uid:`:** o UID anônimo existe no Firebase Auth até a purga pós-fim+90d, quando os
  usuários anônimos são **apagados** e todas as versões do segredo `VOICE_UID_HMAC_SECRET` são
  **destruídas** — o `contributor_id` HMAC dos snapshots deixa de poder ser religado ao UID.

### 3.3 App Check / Play Integrity / SDKs
- O app inicializa o Firebase de forma **preguiçosa, só depois do opt-in**, e usa `firebase-auth`,
  `firebase-appcheck-playintegrity`, `firebase-functions` (sem `firebase-storage`).
- **Play Integrity/App Check:** tokens de integridade do app/Google Play são verificados nas
  Functions (enforcement). A página oficial **"Prepare for Google Play's data disclosure
  requirements"** (https://firebase.google.com/docs/android/play-data-disclosure) orienta o
  enquadramento de App Check/Play Integrity e Auth; o owner A deve conferir a BOM/SDKs atuais
  (`firebase-auth`, `firebase-functions`, `firebase-appcheck-playintegrity`; possível Firebase
  user agent/instalações conforme a página oficial) e declarar no formulário como SDK de
  terceiro (Google/Firebase), criptografado em trânsito, finalidade funcionalidade + segurança/
  limite de abuso, sem publicidade e sem background.

### 3.4 Logs, IP e diagnóstico
- **Nosso código (Functions/admin):** nunca grava corpo, áudio, ZIP, transcrição, token, convite,
  URL assinada, UID cru, e-mail ou IP cru. Logs de aplicação são JSON curto só com `event`,
  `batch_id`/estado/código curto/contagens. Ficam em bucket dedicado **1 dia**
  (`voice-pilot-app-logs`, `us-east1`), com exclusão no sink `_Default` dos logs de
  request do Cloud Run (`run.googleapis.com/requests`, que contêm `httpRequest.remoteIp`/user
  agent) e dos logs das funções do piloto. Data Access audit logs do Firestore/GCS não são
  habilitados. Sentry do app não recebe áudio/UID/token/convite.
- **IP:** usado em memória/requisição para rate limit; persistido só como HMAC em
  `rate_limits`/`uid_limits` (validade 48h via TTL de Firestore, campo `expire_at`; limpeza
  horária); nunca cru no Firestore ou em logs do projeto. O IP sai da entrada mais à direita do
  `X-Forwarded-For` (acrescentada pelo Google Front End/Cloud Run).
- **Mesmo assim, o Google/Firebase processa metadados de conexão/logs internos** (endereço IP,
  user agent, timestamps, requisições) nos sistemas do provedor, fora do controle de retenção do
  projeto — ver §6.

## 4. Rate limit, segurança e antiabuso (fatos para Data safety/segurança)

- **Auth anônimo + App Check/Play Integrity obrigatórios** em todos os callables;
  `enforce_app_check=True` rejeita token inválido com `unauthenticated` sem detalhes. Rules
  Firestore e Storage **negam leitura/escrita direta** do cliente (`allow read, write: if false`).
- **Upload:** callable `prepareContribution` reserva lote/URL V4 assinada de PUT (10 min, só
  escrita em `incoming/<batch_id>.zip`, `Content-Type: application/zip`,
  `x-goog-if-generation-match: 0`, `x-goog-content-length-range: 0,8388608`); app faz PUT OkHttp e
  chama `completeContribution`, que valida ZIP/manifesto/WAV/VAD/hashes, copia a generation exata
  para `quarantine/`, transaciona e apaga `incoming/`. `deleteContribution` usa `batch_id`+token.
- **Limites server-side:** por UID: 10 uploads aceitos/24h, 3 `pending_upload`, 60 `complete`/h,
  30 `delete`/h; por IP (HMAC): 20/h e 100/24h; teto global 200 lotes ativos; convite opcional
  (`invite_required`, hash em segredo); kill switch `config/pilot.enabled`; ZIP ≤8 MiB/20 entradas/
  40 MiB descompactado/WAV ≤1,5 MB/razão 50:1/sem traversal/symlink/zip bomb.
- **Segredos:** fora do repositório no Secret Manager (HMACs/convite) e credenciais admin em
  ADC/Keychain/1Password/CI; nenhuma chave JSON de service account no repo.
- **Retenção local de logs:** 1 dia (bucket da aplicação); Cloud Logging de auditoria/administrativo
  do Google tem retenção própria (§6).

## 5. Retenção exata do piloto (nuvem)

Rotina horária (`runRetention` via Cloud Scheduler `on_schedule`, `America/Sao_Paulo`, idempotente)
+ lifecycle GCS como segunda linha + TTL Firestore de `rate_limits`/`uid_limits` (`expire_at`).

| Dado | Prazo | Ação |
| --- | --- | --- |
| upload incompleto `incoming/` (`pending_upload`) | **24 h** (rotina horária; remoção efetiva em até ~25 h; lifecycle `incoming/` 1 dia como fallback) | apaga objeto, lote e hash do ZIP; libera cota/contador |
| áudio rejeitado `rejected/` | **7 dias** (rotina horária; lifecycle `rejected/` 7 dias) | apaga o **áudio**; anonimiza `device_model`/`android_api`/HMACs; remove manifesto/clipes; indexa hashes dos clipes em `clip_hashes` (dedupe); mantém **registro técnico anonimizado** (`batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason`, `delete_token_hash`, sem áudio/IDs/HMACs) até o prazo de **+2 anos** após o fim efetivo |
| quarentena sem moderação | **30 dias** | vira rejeitado (`quarantine_expired`), apaga o **áudio**, anonimiza e remove manifesto/clipes; mantém o mesmo **registro técnico anonimizado** (`batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent.version`/`license`, `reason`, `delete_token_hash`) até **+2 anos** após o fim efetivo |
| **fim efetivo + 90 dias** (fim efetivo = `min(pilot_ended_at, pilot_started_at + 90 dias)` quando `pilot_ended_at` existe; senão **`pilot_started_at + 90 dias`** — auto-fim; a partir do fim efetivo `prepare` recusa novos uploads e a purga força `enabled=false`) | **fim+90d ⇒ teto absoluto 180 dias do início do piloto** | apaga **todo áudio** (approved/quarantine/rejected/withdrawn/pending e objetos órfãos; não há cópia de áudio em snapshot no bucket); anonimiza todos os lotes `state != deleted` (HMACs/device/api; preserva manifesto sanitizado sem IDs crus/device/accepted_at); **apaga todos os usuários anônimos do Firebase Auth**; **destrói todas as versões do segredo HMAC `uid:`** (snapshots preservam `contributor_id`/`session_key` HMAC, mas sem vínculo ao UID); os callables/Functions ficam **inoperantes por desenho** após a destruição desse segredo; snapshots/índices/hashes sanitizados ficam até +2 anos; sem versionamento/soft delete/backups de áudio |
| **fim efetivo + 2 anos** | 2 anos | remove manifestos sanitizados, `snapshots` (docs + `index`/`splits`/meta), `withdrawals`, tombstones, linhas `batches`, `zip_hashes`, `clip_hashes`, `rate_limits`, `uid_limits`, `audit_log`; `config/pilot` mantém só parâmetros operacionais/datas (sem dados privados) |
| DELETE do usuário (app, por `batch_id`+token) | imediato antes do snapshot; depois do snapshot `SNAPSHOTTED` + canal manual | apaga áudio nos 4 prefixos, anonimiza `owner_hmac`/`contributor_id`/`install_key`/`session_key`/`device_model`/`android_api`, remove manifesto/clips após copiar SHAs; mantém tombstone (`state=deleted`, `batch_id`, `delete_token_hash`, `zip_sha256`, `clip_hashes`, timestamps, consent version/license) até fim+2 anos; reconciliação horária cobre falha de deleção de objeto |
| retirada manual pós-snapshot (`withdraw`, canal por e-mail) | imediato; tombstone até fim+2 anos | apaga áudio na nuvem e do export local indicado, anonimiza o lote, marca `state=withdrawn`, registra `withdrawals/{batch_id}`/audit; snapshots **futuros** excluem o lote; snapshots já congelados/exportados/backups antigos são imutáveis/rotacionados no prazo e **modelo treinado não desaprende** |
| snapshots/índices sanitizados | até fim+2 anos | contêm só HMACs (`contributor_id`/`session_key`), métricas/hashes, consent version/license, app/modelo/captura; sem IDs crus/device/accepted_at; `SHA256SUMS` local |
| Auth/HMAC `uid:` | apagados em **fim+90 dias** | usuários anônimos removidos via Auth Admin (`listUsers`/`deleteUsers`); versões de `VOICE_UID_HMAC_SECRET` destruídas |
| rate limit `rate_limits`/`uid_limits` | 48 h (TTL) e limpeza horária | só HMAC de IP/UID e timestamps; sem IP cru |
| logs de aplicação | **1 dia** | bucket `voice-pilot-app-logs` + exclusões no `_Default`; logs internos do Google em §6 |

- **Reconciliação:** objetos órfãos/divergentes só são apagados com **mais de 1 h** pelo `updated`
  do GCS (protege a janela copy→transação do `complete`/`moderate`); objetos esperados ausentes
  são apenas contados, sem apagar o lote.
- **Backups/versões:** Storage sem versionamento e soft delete 0; Firestore PITR desligado e sem
  backups agendados; não existe backup de áudio no projeto. Se algum backup for criado no futuro,
  deve seguir os mesmos prazos (só metadados sanitizados, ≤2 anos; nunca áudio além de fim+90d).
- **Exports/backups locais (fora do git):** `~/.cache/lume-wakeword/crowd/<snapshot_id>/`
  (diretório 0700, arquivos 0600) com ZIPs aprovados + `index.json`/`splits.json`/`manifests/*.json`
  sanitizados + `SHA256SUMS`. Os prazos usam o **fim efetivo do piloto** (`min(pilot_ended_at,
  pilot_started_at+90d)`, ou `pilot_started_at+90d` se `pilot_ended_at` nulo):
  `admin.py prune-local` lê `config/pilot` (ou usa `--pilot-ended-at`) e remove **áudio local**
  (`.zip`/`.wav`, inclusive `batches/*.zip`) somente quando `now >= fim efetivo + 90 dias`,
  mantendo metadados/índices sanitizados até `fim efetivo + 2 anos`, quando também os remove.
  `--all` **não força** prazos (antes deles não apaga nada). `admin.py export` **omite áudio**
  quando `now >= fim efetivo + 90 dias` (exporta só metadados/índices sanitizados; um export
  feito na janela pós-fim antes desse prazo contém áudio e deve ser podado até `fim+90d`).
  Responsável pela poda local: **operador/lead** do piloto (`voice-pilot-admin`/ADC), rodando
  `prune-local` em cada export/backup local até `fim+90d` (áudio) e `fim+2a` (metadados); nunca
  no repositório/PR/log/issue.
- **O que muda com snapshot/treino:** antes do snapshot o usuário pode apagar o próprio lote
  (`deleteContribution`); depois de congelado o autoatendimento responde `SNAPSHOTTED`, mas o
  **canal manual por e-mail** (`withdraw`) apaga áudio bruto na nuvem e no export local indicado,
  anonimiza e retira de snapshots futuros; snapshots antigos/backups privados são imutáveis/
  rotacionados no prazo e um modelo já treinado **não desaprende**. A política deve explicar isso.

## 6. Prazos próprios do Google/Firebase (não configuráveis pelo projeto)

O projeto configura e verifica o que lhe cabe (bucket soft delete 0/sem versionamento, PITR/backups
off, logs de aplicação 1 dia, exclusões do `_Default`). Os sistemas internos do provedor mantêm
seus próprios prazos, fora do controle do controlador, conforme termos/DPA e documentação pública:

- **Admin Activity / Data Access audit logs** do Google Cloud: Admin Activity retido por
  **400 dias** por padrão (não pode ser excluído; Data Access não habilitamos). Fonte:
  https://cloud.google.com/logging/docs/audit/retention e
  https://cloud.google.com/logging/docs/audit.
- **Logs internos, segurança, faturamento e suporte do Google/Firebase:** podem reter metadados
  de conexão/uso (IP, user agent, tokens de serviço, eventos de segurança) por prazos próprios do
  Google, conforme Google Cloud Privacy Notice (https://cloud.google.com/terms/cloud-privacy-notice),
  Data Processing Addendum (https://cloud.google.com/terms/data-processing-addendum), Firebase
  Privacy and Security (https://firebase.google.com/support/privacy) e políticas de retenção de
  Cloud Logging (https://cloud.google.com/logging/docs/retention). A política deve dizer que a
  eliminação nos sistemas internos do Google segue os prazos do provedor.
- **Play Integrity/App Check/Auth/Google Play:** tokens e metadados de atestação/autenticação são
  processados pelo Google conforme os termos do Google Play/Integrity e Firebase; o app pode
  remover usuários anônimos do Auth (feito no projeto em fim+90d), mas registros internos de
  segurança/logs do provedor seguem os prazos do Google. Base de enquadramento Data safety:
  https://firebase.google.com/docs/android/play-data-disclosure.
- **Firestore/Cloud Storage:** sem PITR/backups/versionamento/soft delete, a remoção no bucket e
  no Firestore é efetiva no nível do projeto; replicação/registros internos de operação e
  segurança do Google seguem os termos do provedor.

## 7. Consentimento e o que muda nos textos

- **Nova `consent_version`:** `piloto-2026-12-31-v4` (inválida `piloto-2026-12-28-v3`, `piloto-2026-12-28-v2` e `piloto-2026-12-26-v1`; pedir novo
  aceite). Deve citar Firebase/Google LLC como subprocessador e os componentes (Auth anônimo/UID,
  App Check/Play Integrity, Cloud Storage, Cloud Functions, Firestore, Cloud Logging), a região
  `us-east1` (EUA) e a transferência internacional inerente; explicar o **UID anônimo
  persistente** como identificador pseudônimo ligado aos lotes (não é conta com e-mail/login).
- **"Não recebe áudio" / "sem conta":** ajustar para distinguir a conversa normal (não enviada)
  da **contribuição opt-in** enviada ao Firebase/Google; "sem conta" = sem login/e-mail/perfil,
  mas com conta anônima do Firebase Auth. A coleta é opt-in, primeiro plano, sem background.
- **Licença × privacidade:** lotes aceitos **CC0 1.0**, áudio bruto **privado/não publicado**;
  snapshots/export privados; sem promessa de dataset/modelo público; publicação futura de
  derivados condicional.
- **Data safety (resumo factual):** áudio/gravações (`Voice or sound recordings`) opcional/opt-in,
  criptografado em trânsito, não compartilhado para publicidade, finalidade funcionalidade +
  segurança/limite, exclusão até snapshot e canal manual após; `Device or other IDs` = UID anônimo
  do Firebase + produto App Check/Play Integrity e SDKs Google/Firebase conforme página oficial;
  dados técnicos do aparelho/app; IP não persistido no projeto (apenas HMAC temporário) e
  metadados de conexão processados pelo Google/Firebase; **sem coleta em background**; retenção
  descrita na §5 (90d pós-fim efetivo para áudio / teto 180d do início; 2 anos metadados).
- **Canal LGPD pós-snapshot:** e-mail do controlador/encarregado na política; operador roda
  `admin.py withdraw` (nuvem + export local indicado), registra a retirada e explica que snapshots
  antigos/modelo treinado não são revertidos; snapshot/backup local obedecem aos prazos acima.
- **Sem áudio/PII em repo/logs/Sentry/PR/issues:** nenhum áudio real, token, chave, segredo ou
  export local no repositório; dados vão para `~/.cache/lume-wakeword` fora do git.
