# Proposta de design — backend Firebase do piloto de voz "oi, lume" (#75)

- **Status:** design **aprovado com ajustes pelo lead Lume (28/12/2026)** e **backend Firebase
  implementado localmente** no branch `openchamber/crowdsourcing-75-firebase` (sem deploy/merge).
  Projeto Firebase **`lume-android-assistant`** (plano **Blaze ativo**); restam deploy real/smoke e
  Play Console/faixa interna. Testes offline e de regras no Emulator Suite passaram; inventário
  em §16. Checklist de aceite em §14 e ajustes do parecer em §15.
- **Base:** branch `openchamber/crowdsourcing-75-firebase`, a partir de `origin/main` (`cdc4fd5`)
- **Decisão do piloto:** Firebase **Blaze** (Cloud Storage + Auth anônimo + App Check/Play Integrity +
  Firestore + Cloud Functions 2nd gen), licença **CC0 1.0** dos lotes aceitos, **áudio bruto privado**
- **Referências preservadas:** o PR #104 (endpoint próprio HTTPS) foi fechado como superado; o branch
  `openchamber/crowdsourcing-75-backend` fica como referência de `validate.py`, testes, retenção e
  contrato de manifesto. Nada deste design contém áudio, chave, token ou dado privado.

## 1. Resumo executivo

O app continua montando e enviando **um ZIP ≤ 8 MiB** (`manifest.json` + `clips/*.wav`, mesmo
contrato de IDs/métricas/VAD/hashes do PR #103/#104), mas troca o POST HTTP para o backend próprio
por um fluxo **callable + URL assinada de upload direto**:

1. O app autentica **anonimamente** no Firebase Auth e obtém um token do **App Check (Play
   Integrity em release; debug provider só em debug/emulador)**.
2. `prepareContribution` (callable) valida Auth/App Check, convite opcional, quota/rate limit,
   teto global e idempotência; reserva o lote em `batches/{batch_id}` e devolve uma **URL V4
   assinada, curta (10 min), só de PUT** para `incoming/{batch_id}.zip`.
3. O app faz `PUT` do ZIP diretamente no Cloud Storage privado (sem base64, sem SDK de Storage no
   cliente, com progresso e sem background).
4. `completeContribution` (callable) baixa o objeto, valida **estrutura ZIP/manifesto/WAV/VAD/
   hashes/métricas** com o `validate.py` portado (Python stdlib), confere dedupe/duplicata, move o
   áudio para `quarantine/{batch_id}.zip` e devolve o recibo
   `{batch_id, delete_token, state:"quarantine", ...}` de forma idempotente.
5. `deleteContribution` (callable) apaga o áudio e anonimiza o lote antes do snapshot; depois de um
   snapshot devolve erro `SNAPSHOTTED`.
6. A moderação é feita por CLI administrativa local (`admin.py`) com Admin SDK. Snapshots são
   congelados em metadados no Firestore e exportados pelo admin para
   `~/.cache/lume-wakeword/crowd/<snapshot_id>/` (fora do git), baixando o áudio aprovado antes dos
   90 dias pós-piloto.
7. Uma função agendada horária (`scheduler_fn.on_schedule`, cria o job/SA) + regras de lifecycle do
   Storage + TTL do Firestore aplicam a retenção: 24 h incompleto, 7 d rejeitado, 30 d quarentena, 90 d pós-piloto todo áudio,
   2 anos metadados/tombstones/manifestos/índices sanitizados e hashes.

**Por que não um callable único com o ZIP em base64:** 8 MiB viram ~10,7 MiB de JSON/base64, perto
dos limites de payload de callable/função, gastam CPU/memória/timeout à toa e dificultam retry de
upload grande. **Por que não upload direto com o SDK do Firebase Storage e regras:** as regras não
conseguem reservar quota/idempotência/convite antes de os bytes chegarem nem garantir caminho
gerado pelo servidor; um cliente autenticado anonimamente poderia encher o bucket. A URL assinada
emitida depois de `prepareContribution` mantém o upload binário eficiente e o controle no servidor.

## 2. Serviços e região

Projeto Firebase do piloto: **`lume-android-assistant`** (plano **Blaze ativo**; deploy/smoke e
Play Console/faixa interna pendentes).

| Serviço | Uso | Região/config |
| --- | --- | --- |
| Firebase Auth | Login anônimo; `uid` pseudônimo | Global; provedor Anonymous habilitado; App Check enforcement ligado |
| App Check | Play Integrity (release) / debug provider (debug) | Global; Play Integrity com SHA-256 do certificado de release |
| Cloud Firestore (Native) | Metadados técnicos, fila de moderação, snapshots, rate limits, config | **`southamerica-east1`** (São Paulo; localização imutável após criar) |
| Cloud Storage | ZIPs privados (`incoming/`, `quarantine/`, `approved/`, `rejected/`) | Bucket **`southamerica-east1`**; Uniform access; Public Access Prevention; **sem versionamento**; **soft delete = 0**; sem retention lock; sem website/CORS amplo |
| Cloud Functions 2nd gen (Cloud Run) | Callables `prepareContribution`, `completeContribution`, `deleteContribution`; função agendada `runRetention` (`scheduler_fn.on_schedule`) | **`southamerica-east1`**; Python 3.12; `min_instances=0`; `max_instance_count` baixo |
| Cloud Scheduler | Job criado pelo `on_schedule` para `runRetention` (privado, sem HTTP público) | `southamerica-east1`; timezone `America/Sao_Paulo`; horário (`17 * * * *`) |
| Secret Manager | `VOICE_UID_HMAC_SECRET`, `VOICE_HMAC_SECRET`, `VOICE_INVITE_SHA256` | Global; acesso só pela SA do serviço/admin |
| App Check/Play Integrity/Auth | Serviços globais do Google | Dados podem transitar/processar fora do Brasil (ver §12) |

Região dos dados de áudio e metadados é São Paulo (`southamerica-east1`); salientar na política que
o Firebase/Google é subprocessador e que há transferência internacional inerente aos serviços
gerenciados (Google LLC/EUA e infraestrutura global), com os termos/SCCs do Google Cloud.

## 3. Fluxo de upload e contrato exato com o app

### 3.1 Pré-requisitos no app

- `signInAnonymously()` antes de qualquer chamada; o app mantém o usuário anônimo e não mostra
  e-mail/login. O `uid` do Auth é pseudônimo; o servidor guarda apenas
  `contributor_id = owner_hmac = HMAC-SHA256(segredo_uid, "uid:" + uid)` (mesmo UID anonimizado
  estável no Auth, mas fora dos metadados/export) e `install_key = HMAC-SHA256(segredo, "install:" +
  install_id)`, `session_key = HMAC-SHA256(segredo, "session:" + session_id)`. **Os UUIDs crus
  `install_id`/`session_id` e `consent.accepted_at` nunca são gravados no Firestore**; ficam só
  dentro do ZIP até o áudio ser apagado. Os splits de snapshot agrupam por `contributor_id` (HMAC
  do UID) e usam `session_key` como chave de sessão; em fim+90d o segredo `uid:` é destruído e os
  usuários anônimos do Auth são apagados, quebrando o vínculo UID↔snapshot.
- App Check inicializado (`Play Integrity` em release, debug provider só em debug/emulador). O SDK
  de Functions anexa o token de App Check; as funções são implantadas com
  `enforce_app_check=True` e também confirmam `request.auth.uid` presente.
- SDK **`firebase-functions` (callable) e `firebase-auth`/`firebase-appcheck-playintegrity`** apenas
  (o app **NÃO usa `firebase-storage`/UploadTask**); callables em `southamerica-east1`; o PUT do ZIP
  continua no **OkHttp existente** direto na URL V4 assinada, sem chave/token Firebase no header do
  PUT. Contrato único app/backend em §3.2–§3.6 (fonte da verdade).
- Build configs do app (injetadas por ambiente/CI, sem segredo no repo):
  `voiceFirebaseProjectId`, `voiceFirebaseApplicationId`, `voiceFirebaseApiKey`,
  `voiceFirebaseStorageBucket`, `voiceFirebaseRegion` (`southamerica-east1`),
  `voiceContributionInvite` (opcional, vazia = sem convite). Config Firebase client não é segredo
  de servidor, mas deve ser injetada no build (não versionar `google-services.json` com dados de
  projeto se o time preferir; nunca versionar service account/JSON de chave).
- Manifesto: mesmo schema `schema_version: 1`, mesmos IDs/condições/métricas/VAD/hashes do PR #103
  (`p1_near..n4_tudobem`, `ambient` top-level, `device.model` sanitizado pelo app, SHA-256 do PCM16
  ou fallback do WAV aceito no servidor; o hash canônico exportado é o do PCM). Única mudança de
  conteúdo: **`consent.version = "piloto-2026-12-28-v3"`** (nova versão; ver §12). `consent.license`
  continua `CC0-1.0`, `consent.raw_audio` continua `private`.
- `delete_token`: gerado no app (`ContributionTokens.newDeleteToken()`), 32–128 chars
  `[A-Za-z0-9_-]`; o app guarda o recibo local antes de enviar e reutiliza o mesmo token em retries.
  O servidor guarda **somente SHA-256** do token; nunca loga nem devolve token gerado pelo servidor.
- Convite opcional: `VOICE_CONTRIBUTION_INVITE`/`-PvoiceContributionInvite` → campo `invite` do
  payload de `prepareContribution` (não é mais header HTTP `X-Pilot-Invite`, pois o callable SDK não
  envia headers arbitrários). No servidor, `config/pilot.invite_required` + hash SHA-256 do convite
  em Secret Manager; comparação em tempo constante; vazio/ausente/errado → `INVITE_REQUIRED`.

### 3.2 `prepareContribution` (callable HTTPS, `southamerica-east1`)

**Request (`data`):**

```json
{
  "batch_id": "<uuid-v4>",
  "session_id": "<uuid-v4>",
  "install_id": "<uuid-v4>",
  "consent_version": "piloto-2026-12-28-v3",
  "zip_size": 123456,
  "zip_sha256": "<sha256-hex-64 do ZIP>",
  "delete_token": "<32..128 chars [A-Za-z0-9_-]>",
  "invite": "<opcional, <=512 chars; omitir se não usado>"
}
```

Validações síncronas: Auth+App Check; `consent_version` aceita; UUIDs v4; `zip_size` inteiro
`1..8388608`; `zip_sha256` 64 hex; `delete_token` no formato e no mínimo 32 chars; `invite` se
exigido; Auth UID/cap; `session_id`/`install_id` ainda não foram validados contra o manifesto (isso
acontece no `completeContribution`, que valida o ZIP inteiro). `zip_sha256` é obrigatório para
vincular a URL assinada ao conteúdo pretendido e pré-checar duplicatas; o `complete` recalcula.

**Resposta de sucesso (lote novo ou retry pendente):**

```json
{
  "batch_id": "<uuid-v4>",
  "state": "pending_upload",
  "upload": {
    "method": "PUT",
    "url": "https://storage.googleapis.com/<bucket>/incoming/<batch_id>.zip?<V4-assinada>",
    "headers": {
      "Content-Type": "application/zip",
      "x-goog-if-generation-match": "0",
      "x-goog-content-length-range": "0,8388608"
    },
    "expires_at": "2026-12-28T18:10:00Z"
  },
  "idempotent": false
}
```

- URL V4 assinada por `getSignedUrl` (service account da função com
  `iam.serviceAccountTokenCreator` em si mesma; sem chave JSON em disco), **somente escrita** no
  caminho exato `incoming/{batch_id}.zip`, expira em **10 min**, com `Content-Type: application/zip`,
  **`x-goog-if-generation-match: 0`** (somente criação; não sobrescreve objeto existente) e
  **`x-goog-content-length-range: 0,8388608`** (≤8 MiB). O app envia exatamente os três headers
  retornados em `upload.headers`; um `412 Precondition Failed` no PUT significa **"objeto já
  enviado"** → o app chama `completeContribution` em vez de repetir o PUT. Em qualquer caso o
  `completeContribution` confere tamanho/conteúdo/generation reais. O bucket não tem leitura
  pública; o cliente nunca recebe URL de leitura/listagem.
- **Minimização já no `prepare`:** os UUIDs `install_id`/`session_id` chegam no request apenas para
  calcular `install_key = HMAC-SHA256(segredo, "install:"+install_id)` e
  `session_key = HMAC-SHA256(segredo, "session:"+session_id)` (domínios separados) e para conferir
  contra o manifesto no `complete`; **nunca são gravados crus no Firestore** (nem `accepted_at`).
  O `batch_id` é o doc ID técnico/UUID; `delete_token` só vira SHA-256; `owner_hmac`/
  `contributor_id` são HMAC do UID Auth.
- Se já existir o mesmo lote `pending_upload` com mesmo `uid`+`delete_token_hash`+`zip_size`+
  `zip_sha256`, devolve nova URL assinada com `idempotent: true`, **sem consumir nova cota**.
- Se o lote já estiver `quarantine`/`approved` com o mesmo owner/token/zip, não reabre upload:
  devolve `200 lógico` `{batch_id, delete_token, state, received_at, idempotent:true}` (recibo;
  ver `complete`).

**Idempotência/duplicata em `prepare`:** mesmo `batch_id` com token/hash/tamanho diferente, ou
`batch_id` em `rejected`/`deleted`, ou `zip_sha256` já indexado em outro lote → erro callable
`already-exists` com `details.error = "DUPLICATE"` (o app mapeia para `UploadFailureKind.DUPLICATE`).
`zip_size > 8 MiB` → `invalid-argument`/`TOO_LARGE`.

### 3.3 Upload direto (PUT)

- O app faz `PUT` binário na `upload.url` com exatamente os headers de `upload.headers`
  (`Content-Type: application/zip`, `x-goog-if-generation-match: 0`,
  `x-goog-content-length-range: 0,8388608`), tamanho exato `zip_size` ≤ 8 MiB, timeout 30 s, em
  primeiro plano, com progresso/cancelamento. Não inclui Authorization nem token de Auth/App Check
  (a URL assinada é a capability temporária).
- Em erro de rede: o app pode repetir o mesmo PUT enquanto a URL não expirar ou chamar
  `prepareContribution` de novo (idempotente, nova URL) — nunca há upload em background/WorkManager.
- **`412` no PUT** (objeto já criado, ex.: resposta perdida) → o app **não** reenvia bytes; chama
  `completeContribution` com o mesmo `batch_id`/`delete_token`.
- O objeto cai em `incoming/` (privado, sem versionamento/soft delete); objetos `incoming/`
  órfãos são apagados pelo lifecycle/serviço em 24 h (ver §7).

### 3.4 `completeContribution` (callable HTTPS, `southamerica-east1`)

**Request:**

```json
{ "batch_id": "<uuid-v4>", "delete_token": "<mesmo token do app>" }
```

- Autentica Auth/App Check; confere owner (`contributor_id`/HMAC do UID), `delete_token_hash` em
  tempo constante e `state`.
- Se `state` é `quarantine`/`approved` e owner+token conferem: retry idempotente devolve o recibo
  `{batch_id, delete_token, state, reason, received_at, idempotent:true}` (não revalida nem move
  áudio). Se `state` é `rejected`/`deleted`, ou token/hash divergente, devolve
  `already-exists`/`DUPLICATE` (o app não recebe recibo de lote rejeitado/excluído).
- Se `state` é `pending_upload`:
  1. Lê o objeto `incoming/{batch_id}.zip` **fixando a `generation` atual** (metadados + bytes
     baixados com `ifGenerationMatch=generation`/leitura condicionada); se o objeto sumiu,
     retornar `failed-precondition` com `details.error="UPLOAD_INCOMPLETE"` e manter
     `pending_upload` para o app refazer o PUT (novo `prepare`/URL), sem queimar o `batch_id`. A
     leitura/validação usa exatamente a `generation` fixada; se o objeto mudar no meio (nova
     generation/`412`), o `complete` devolve `UPLOAD_INCOMPLETE` sem alterar o lote.
  2. Confere `≤ 8 MiB` e `sha256(bytes) == zip_sha256` do prepare. **`sha_mismatch`/upload
     truncado/corrompido é transitório:** apaga o objeto `incoming/` (com `ifGenerationMatch` da
     generation lida), mantém `state=pending_upload` (mesmo `batch_id`/token) e devolve
     `failed-precondition`/`UPLOAD_INCOMPLETE`; o app refaz `prepare` (nova URL) + PUT e
     `complete`. Não vira `rejected`/DUPLICATE.
  3. Roda o **validador portado** (§4): limites/entradas/sem traversal/symlink/zip bomb, manifesto
     fechado/versão de consentimento/licença/enums/UUIDs, WAV PCM16 16 kHz mono, SHA-256 PCM/WAV,
     recálculo de duração/níveis/clipping/VAD e tolerâncias, duração/VAD/ambiente (regras do app).
     O manifesto é validado em memória e **sanitizado já na validação antes de persistir** (IDs
     crus `install_id`/`session_id` substituídos por `install_key`/`session_key` HMAC; sem
     `device`/`consent.accepted_at`; só consent version/license + metadados técnicos/clipes/hashes);
     os UUIDs crus do request são conferidos contra o manifesto e descartados imediatamente.
  4. Dedupe: `zip_sha256` e cada `clip_sha` contra `zip_hashes`/`clip_hashes` (exceto o próprio
     `batch_id`). Duplicata de outro lote → `rejected` (`duplicate_zip`/`duplicate_clip`), corpo
     apagado imediatamente; erro callable `already-exists`/`DUPLICATE`.
  5. Se inválido por **conteúdo** (ZIP/manifesto/áudio): marca `rejected` com `reason` curto
     (`bad_zip:*`, `bad_manifest:*`, `bad_audio:*`, `consent_version`), move/remove o objeto
     conforme o caso (`rejected/{batch_id}.zip` só se ≤8 MiB e seguro; zip bomb/traversal/oversize
     apaga o corpo imediatamente), indexa hashes que couberem e devolve erro callable
     `invalid-argument` com `details.error` em
     `BAD_ZIP|BAD_MANIFEST|BAD_AUDIO|CONSENT_VERSION` e `details.reason` slug. (Rejeitado segue
     retenção de 7 dias de áudio; metadados sanitizados até 2 anos.)
  6. Se válido: **ordem de integridade (TOCTOU):** copia exatamente a `generation` lida de
     `incoming/{batch_id}.zip` para `quarantine/{batch_id}.zip` com
     `if_source_generation_match=generation` e `if_generation_match=0` (sem sobrescrever destino);
     em seguida transaciona o Firestore (`batches/{batch_id}` em `state=quarantine`,
     `validated=true`, `reason=awaiting_moderation`, `received_at`,
     `quarantine_expires_at=+30d`, `install_key`/`session_key`/`contributor_id` HMACs,
     manifesto sanitizado/clipes/métricas/hashes, `zip_sha256`, `zip_size`,
     `consent_version/license`, `device_model/android_api` sanitizados; `zip_hashes/{zip_sha}` e
     `clip_hashes/{sha}`; contadores) e **só depois** apaga `incoming/{batch_id}.zip` com
     `ifGenerationMatch=generation`. Se a cópia falhar/`412` no destino, reconciliação/erro
     `UPLOAD_INCOMPLETE`/retry sem corromper estado; se o Firestore falhar depois da cópia, o
     objeto em `quarantine/` órfão é removido na reconciliação (estado ainda `pending_upload`/
     `incoming` intacto). Devolve o recibo:

```json
{
  "batch_id": "<uuid-v4>",
  "delete_token": "<eco do token do app>",
  "state": "quarantine",
  "reason": "awaiting_moderation",
  "received_at": "2026-12-28T18:12:34Z",
  "idempotent": false
}
```

  O recibo é o equivalente ao antigo `201 {"batch_id","delete_token"}`; o app guarda
  `delete_token` localmente e pode chamar `completeContribution` novamente se perder a resposta.

### 3.5 `deleteContribution` (callable HTTPS, `southamerica-east1`)

**Request:** `{ "batch_id": "<uuid-v4>", "delete_token": "<token>" }`

- Auth/App Check obrigatórios; o token é a prova de propriedade (funciona mesmo se o UID anônimo
  tiver mudado por reinstalação); comparação de SHA-256 em tempo constante.
- `batch_id` inexistente/tombstone expirado → `not-found`/`NOT_FOUND`; token errado →
  `permission-denied`/`FORBIDDEN`; lote com `snapshot_id != null` →
  `failed-precondition`/`SNAPSHOTTED` (nada é apagado). Se já `deleted` e token confere → sucesso
  idempotente `{batch_id, state:"deleted", deleted_at}`.
- Antes do snapshot: apaga o objeto de áudio em todos os prefixos, atualiza `batches` na transação
  para `state=deleted`, `reason=deleted_by_owner`, `deleted_at/updated_at`, anonimiza
  `owner_hmac=NULL`, `contributor_id=NULL`, `install_key=NULL`, `session_key=NULL`,
  `device_model=NULL`, `android_api=NULL`, `manifest_sanitized`/`clips` removidos após copiar os
  SHAs para `clip_hashes` com `batch_id`/`deleted_at`; mantém `batch_id`, `delete_token_hash`,
  `zip_sha256`, `clip_hashes`, timestamps, `consent_version/license`, `state/reason`. Devolve
  sucesso `{batch_id, state:"deleted", deleted_at}`.

### 3.6 Mapeamento de erros callable → app

| Situação | Callable HttpsError | `details.error` | Ação do app |
| --- | --- | --- | --- |
| Auth ausente/token inválido | `unauthenticated` (sem details) | — | refazer `signInAnonymously` uma vez; se repetir, tratar como falha de integridade/rede |
| App Check/Play Integrity rejeitado pelo **enforcement** (`enforce_app_check=True`) | `unauthenticated` **sem `details`** (framework rejeita antes do handler) | — | após tentar login anônimo uma vez, mostrar `APP_CHECK`/falha de integridade; falha local do provider Play Integrity no aparelho também vira `APP_CHECK` no cliente |
| Convite exigido errado/ausente | `permission-denied` | `INVITE_REQUIRED` | pedir/build config de convite |
| Formato/JSON inválido | `invalid-argument` | `BAD_REQUEST` | falha definitiva |
| ZIP/limite/manifesto/áudio inválido (validação de conteúdo) | `invalid-argument` | `BAD_ZIP`/`BAD_MANIFEST`/`BAD_AUDIO`/`TOO_LARGE`/`CONSENT_VERSION` | mostrar motivo/regravar; `CONSENT_VERSION` pedir novo consentimento; não repetir automático |
| Duplicata/token divergente/retry não ativo (`rejected`/`deleted`) | `already-exists` | `DUPLICATE` | mostrar já enviado/erro de lote |
| Upload ausente/truncado/corrompido/`sha_mismatch` ou generation divergente | `failed-precondition` | `UPLOAD_INCOMPLETE` | **retentável:** o servidor mantém `pending_upload` e limpa `incoming`; app refaz `prepare` (nova URL) + PUT + `complete`, mesmo `batch_id`/token (não vira rejeitado) |
| Quota/teto por UID/IP | `resource-exhausted` | `RATE_LIMITED` | mostrar tentar mais tarde |
| `max_instances`/429 do Cloud Run (pode chegar `resource-exhausted` **sem details**) | `resource-exhausted` | — | tratar como retryable/`RATE_LIMITED` com backoff |
| Teto global/desligado/indisponível | `unavailable` | `UNAVAILABLE` | tentar mais tarde |
| DELETE após snapshot | `failed-precondition` | `SNAPSHOTTED` | explicar snapshot imutável/canal manual de retirada |
| DELETE token errado | `permission-denied` | `FORBIDDEN` | falha definitiva |
| Lote não encontrado/expirado | `not-found` | `NOT_FOUND` | informar recibo expirado/inexistente |

O app adiciona ao contrato os tipos/falhas `APP_CHECK`, `UNAUTHENTICATED`, `CONSENT_VERSION`,
`BAD_REQUEST`, `BAD_ZIP`, `BAD_MANIFEST`, `BAD_AUDIO`, `UPLOAD_INCOMPLETE` (além dos já existentes)
e mapeia pelo `details.error`/`HttpsError.code`; `412` do PUT não é erro final: chama
`completeContribution`. Retry: `UPLOAD_INCOMPLETE`/`unavailable`/`resource-exhausted` são
retentáveis com backoff limitado; `DUPLICATE`/`SNAPSHOTTED`/`BAD_*`/`CONSENT_VERSION` não repetem
automático. Não há endpoint HTTP público `GET`/listagem; o recibo é local. `App Check` enforcement
também é aplicado; o app não pode distinguir a rejeição sem details de Auth inválido, por isso faz
um único retry de login anônimo e então mostra falha de integridade.

## 4. Validação e testes offline (reaproveitando `validate.py`)

- **Porte:** copiar o núcleo stdlib de `tools/voice-pilot/validate.py` (branch de referência
  `4593f56`) para `tools/voice-pilot-firebase/functions/validate.py`, mantendo constantes/IDs/
  condições do app (`p1_near..n4_tudobem`, `ambient`, VAD 20 ms de `ContributionAnalyzer`, hash
  canônico PCM, tolerâncias de arredondamento, regras de ambiente 80%/RMS ≤ -60, aceite de hash
  WAV legado). Ajustar somente: `CONSENT_VERSION = "piloto-2026-12-28-v3"` (ou versão aprovada) e
  eventual `schema_version` se o lead decidir bumpar (proposta: manter 1). O validador permanece
  **sem imports Firebase/SDK**, recebendo bytes e devolvendo `{ok, manifest, clips, ambient,
  zip_sha256, zip_size, metrics, reason}`.
- **Função Cloud:** `completeContribution` em Python 3.12 (`firebase-functions`/`firebase-admin`)
  só orquestra Auth/App Check/Firestore/Storage e chama `validate_zip_bytes`/`validate_manifest`.
  A validação síncrona cabe no timeout (60 s, memória 512 MiB; ZIP ≤ 8 MiB, 10–11 WAVs).
- **Testes offline sem chaves (CI/local):**
  1. Testes unitários stdlib do validador (portar os testes do PR #104: schema fechado, zip
     bomb/symlink/traversal, WAV inválido, silence/clipping/VAD/ambiente, tolerâncias, vetor
     golden fixo WAV PCM + stats/VAD + hash, fixture exata do app). Rodam com `python3 -I -m
     unittest` sem Firebase.
  2. Testes de contrato dos handlers com dependências injetadas (adapters fake de Auth/App
     Check/Firestore/Storage/signer): `prepare`/`complete`/`delete`/retenção, idempotência,
     token divergente, convite, quotas, teto global, retry após perda de resposta, rejected/deleted
     `409 DUPLICATE`, purge 90d/2y.
  3. Testes de integração com **Firebase Emulator Suite** (`demo-lume-voice`, `--only
     auth,firestore,storage,functions`): sem projeto/billing/chaves reais; App Check em emulador
     usa debug provider/fake do verificador; signer de URL assinada é mockado no emulador/CI
     (Storage emulator não assina V4 com IAM real); testar upload PUT, mover objeto, regras
     Firestore/Storage negando todo acesso de cliente, Auth anônimo e callables com token
     emulador. Em CI, instalar `firebase-tools`/Java via mise/action e rodar
     `firebase emulators:exec --project demo-lume-voice "python3 ..."` sem credenciais. O
     emulador de Functions **não prova** o enforcement de App Check; o emulador de Storage **não
     assina** V4 com IAM real — enforcement e URL assinada só são provados no smoke real (debug
     token em debug/emulador e build da faixa interna na Play com Play Integrity).
  4. Testes de regras (REST/`@firebase/rules-unit-testing` no emulador) confirmando que clientes
     não leem/escrevem Firestore/Storage diretamente e que só as Functions/admin SDK acessam.
  5. Testes de contrato cobrem: 412 no re-PUT (com `x-goog-if-generation-match: 0`), sobrescrita
     depois do `complete` (reconciliação apaga `incoming/` de lote não pendente), `sha_mismatch`
     retentável (mantém `pending_upload`), crash entre cópia e transação, `incoming/` órfão e
     retenção 24h/7d/30d/90d/2a com relógio injetado + auto-fim em `pilot_started_at+90d` +
     remoção de usuários Auth/HMAC `uid:` e `withdraw`.

## 5. Modelo de dados (Firestore + Storage)

### Firestore (Native, `southamerica-east1`)

- **`batches/{batch_id}`** (privado; doc ID = UUID do app; tamanho ~5–10 KiB):
  `batch_id`, `state` (`pending_upload|quarantine|approved|rejected|deleted|withdrawn`),
  `reason`, `validated`, `owner_hmac`/`contributor_id` (HMAC do UID Auth), `session_key`
  (HMAC-SHA256(secret, `session:`+session_id)), `install_key` (HMAC-SHA256(secret,
  `install:`+install_id)), **nunca `install_id`/`session_id` crus nem `consent.accepted_at`**,
  `device_model`, `android_api` (técnicos sanitizados; anonimizados em delete/rejected
  7d/quarentena 30d/90d), `consent_version`, `consent_license`, `manifest_sanitized` (schema_version,
  batch_id, consent version/license, app, wake_model, capture, clips/ambient métricas/hashes;
  IDs substituídos por `install_key`/`session_key` HMAC; sem device/accepted_at), `zip_sha256`,
  `zip_size`, `delete_token_hash` (SHA-256), `created_at`, `received_at`, `updated_at`,
  `rejected_at`, `deleted_at`, `withdrawn_at`, `quarantine_expires_at`, `upload_expires_at`,
  `snapshot_id`, `audio_purged_at`.
- **`zip_hashes/{zip_sha256}`** e **`clip_hashes/{sha256}`**: índice de dedupe privado
  (`batch_id`, `created_at`, `state`/`deleted_at`); hashes dos clipes são copiados/confirmados antes
  de remover `clips` (delete/rejected/quarentena expirada); removidos na expiração de 2 anos.
- **`snapshots/{snapshot_id}`** + subcoleção **`snapshots/{snapshot_id}/index/{batch_id}`**
  (sanitizado: batch_id, contributor_id HMAC, session_key HMAC, split, received_at, app,
  wake_model, capture, consent só version/license, zip_sha256/size, clipes/ambiente métricas e
  hashes, **sem** install_id/session_id cru/device/accepted_at) + **`splits`** (mapa/partições
  train/val/test, held-out ≥2 contribuidores inteiros; regra ≥3 contribuidores) + metadados de
  integridade (`SHA256SUMS`/hashes dos documentos). Imutável após criação; escrita só Admin SDK.
- **`config/pilot`**: `enabled`, `global_cap=200`, `pilot_started_at` (ISO, obrigatório),
  `pilot_planned_end_at` (ISO, alerta), `pilot_ended_at` (ISO/null; ausente → fim efetivo =
  `pilot_started_at + 90d`), `accepted_consent_versions`, `invite_required` (bool; hash em Secret
  Manager), limites de retenção. **`withdrawals/{batch_id}`**: registro de retirada manual
  (`request_id`/`reason`/timestamps; sem áudio/PII) até +2 anos.
  **`config/counters`** (ou doc contador transacional): `active_count` = lotes
  `pending_upload|quarantine|approved` (rejeitados/deletados não contam).
- **`rate_limits/{key}`** e **`uid_limits/{contributor_id}`**: contadores deslizantes por UID/IP HMAC (`expire_at` com TTL de 48 h no Firestore);
  nenhum IP cru persistido. **`audit_log/{auto}`**: ações de moderação/admin (quem, ação, batch_id,
  reason, timestamp; sem áudio/PII).
- **Índices sugeridos:** `batches(state, quarantine_expires_at)`, `batches(state, snapshot_id)`,
  `batches(state, deleted_at)`, `snapshots(created_at)`; consultas de admin/retention.

### Cloud Storage (bucket privado, `southamerica-east1`)

```text
gs://<bucket>/
├── incoming/<batch_id>.zip        # alvo da URL V4 assinada; órfão >24h apagado
├── quarantine/<batch_id>.zip      # validado, aguardando moderação (até 30d)
├── approved/<batch_id>.zip        # moderado aprovado (até 90d pós-fim do piloto)
└── rejected/<batch_id>.zip        # rejeitado (até 7d)
```

- Sem `snapshots/` com cópia de áudio: o snapshot congela a lista/índices/hashes dos ZIPs em
  `approved/`; o export local baixa esses ZIPs antes dos 90 dias. (Opcional de implementação:
  copiar para `snapshots/<id>/` manteria outra cópia; desnecessário para 5–10 testadores e aumenta
  superfície de retenção.) `Uniform bucket-level access`, `Public Access Prevention=enforced`,
  **object versioning desligado** (para não reter versões apagadas), sem CORS público;
  criptografia padrão Google; IAM só nas SAs de Functions/admin.
- Metadados de objeto mínimos (`batch_id`, `state`); sem e-mail/UID/IP/nome. Nada de áudio no
  Firestore/logs.

## 6. Regras de segurança

- **Firestore rules:** `allow read, write: if false` em `/{document=**}` — o app não acessa
  Firestore diretamente; todas as operações são callables/admin SDK (que ignoram rules). Isso
  impede listagem/leitura de lotes, tokens ou snapshots.
- **Storage rules:** `allow read, write: if false` em `/{allPaths=**}` — o cliente só grava via
  URL V4 assinada pelo `prepareContribution` (a URL assinada não passa pelas Storage rules, é
  capability de PUT exato); Admin SDK faz leitura/movimentação. Bucket sem listagem/leitura pública.
- **App Check:** enforcement para Cloud Functions e Auth (e para Firestore/Storage embora o cliente
  não os use); **Play Integrity** só funciona para app instalado pela Play (`PLAY_RECOGNIZED`;
  requer SHA-256 do **Play App Signing** e vínculo do projeto Cloud no Play Console), então o
  teste real é via faixa interna; sideload/`release-smoke` **não passa**; debug provider apenas em
  builds debug/emulador com debug token restrito; revogar tokens debug periodicamente. Com
  `enforce_app_check=True`, o framework rejeita token inválido com `unauthenticated` **sem
  `details`** antes do handler (documentado em §3.6; o app tenta login anônimo uma vez e mostra
  `APP_CHECK`).
- **IAM mínimo:** SA das Functions `voice-pilot-fn` com `roles/datastore.user`,
  `roles/storage.objectAdmin` restrito ao bucket, `roles/secretmanager.secretAccessor` nos segredos
  do piloto, `roles/iam.serviceAccountTokenCreator` nela mesma (assinar URLs) e logging padrão; sem
  Owner/Editor. SA/credencial de admin (`voice-pilot-admin` ou ADC do operador) com
  `roles/datastore.user`, `roles/storage.objectViewer/Admin` no bucket e leitura dos segredos;
  credenciais fora do repo (Keychain/1Password/secret de CI), nunca em `google-services.json`/git.
- **Auditoria:** `audit_log` para aprovar/rejeitar/snapshot/delete/withdraw administrativo; logs
  de Functions/Cloud sem corpo/URL assinada/token/convite/áudio (redigir/omitir payload;
  `cleanup` só contagens); logs da aplicação só com IDs técnicos/códigos/contagens, bucket de log
  com retenção de **1 dia** e **exclusão no sink `_Default`** dos request logs do Cloud Run que
  contêm `httpRequest.remoteIp`; sem Sentry para áudio.

## 7. Moderação/admin, snapshots e export local

Ferramenta `tools/voice-pilot-firebase/admin.py` (proposta; Python + Firebase Admin SDK,
`google-cloud-storage`, `google-cloud-firestore` via ADC/SA fora do repo; não roda no app):

- `queue`: lista lotes `quarantine` validados (batch_id, horário, aparelho/API técnico, métricas,
  flags; **sem áudio/token/UID cru/install_id/session_id**).
- `play <batch_id> --clip <id>`: baixa só o clipe para arquivo temporário `0600` ou gera URL GET
  assinada de 2 min para o moderador ouvir; nunca loga URL/áudio; apaga o temp ao sair.
- `approve <batch_id>` / `reject <batch_id> --reason <slug>`: transação Firestore + move objeto
  `quarantine/`→`approved/`/`rejected/`; `snapshot_id != null` bloqueia alteração; motivo curto
  `[a-z0-9_]{1,64}`; audit log. `reject` mantém áudio para moderação/auditoria por 7 dias.
- `snapshot [--version snapshot-v1-AAAAMMDD]`: lê aprovados sem `snapshot_id` **e exclui
  `withdrawn`/`deleted`**, exige ≥3 contribuidores e held-out ≥2 contribuidores inteiros (splits
  e HMACs do §5; contribuidor = `contributor_id` = HMAC(uid), sessão = `session_key`, nunca
  conteúdo), grava `snapshots/{id}` + `index/*` + `splits` sanitizados + hashes/`SHA256SUMS` em
  transação (recusa sobrescrever versão), marca `snapshot_id` nos lotes. A partir daí DELETE
  desses lotes devolve `SNAPSHOTTED`; correções viram snapshot novo. Imutável; o doc guarda o
  SHA-256 do índice/splits e o export confere.
- `export <snapshot_id> [--out ~/.cache/lume-wakeword/crowd/<snapshot_id>]`: recusa diretório dentro
  do git/repo; cria diretório `0700`, baixa os ZIPs aprovados daquele snapshot verificando SHA-256,
  confere o SHA-256 do índice/splits gravado no snapshot, grava `index.json`/`splits.json`/
  `manifests/<batch_id>.json` sanitizados (`0600`) e `SHA256SUMS`; não inclui áudio fora de
  `~/.cache/lume-wakeword` e nunca no git. Export não altera snapshot/cloud. **Quando
  `now >= fim_efetivo + 90 dias` o export OMITE o áudio** (não baixa ZIPs; devolve
  `audio_omitted:true`) e grava só metadados/índices sanitizados; na janela pós-fim anterior a
  `fim+90d` o export pode conter áudio e o operador deve podá-lo até `fim+90d`.
- `prune-local <dir> [--all] [--pilot-ended-at ISO]`: lê `config/pilot` no Firestore (ou usa
  `--pilot-ended-at` offline) e calcula o mesmo `effective_end` do cleanup. Remove **áudio local**
  (`.zip`/`.wav`, inclusive `batches/*.zip`) somente quando `now >= fim_efetivo + 90 dias`;
  preserva metadados/índices/manifestos sanitizados até `now >= fim_efetivo + 2 anos`, quando
  também os remove. `--all` **nunca força** prazos: antes dos prazos não apaga nada (não há
  force); depois de `fim+2a` tem o mesmo efeito do default. Recusa diretório dentro do repo e
  exige datas do piloto (sem `config/pilot` e sem `--pilot-ended-at` → `pilot_dates_missing`).
  **Quem apaga localmente:** operador/lead (`voice-pilot-admin`/ADC), rodando `prune-local` em
  cada export/backup local até `fim+90d` (áudio) e `fim+2a` (metadados).
- `status`/`cleanup` (opcional para operação/teste): contadores, pendências, execução manual da
  mesma rotina do Scheduler (idempotente).
- `withdraw <batch_id> --reason <slug> [--request-id <id>] [--export-dir DIR]`: **canal manual
  LGPD pós-snapshot** (exclusão por e-mail). Apaga o áudio na nuvem (objeto aprovado/quarentena/
  rejeitado), remove o áudio de export local indicado (`--export-dir`, nunca automático fora do
  caminho informado), anonimiza a linha (`install_id/session_id/device/api/owner_hmac` já ausentes;
  limpa `clips` após copiar SHAs para `clip_hashes`), marca `state=withdrawn`, `reason=withdrawn_*`,
  `withdrawn_at`, mantém tombstone/hashes sanitizados e registra `withdrawals/{batch_id}`; snapshots
  **futuros** excluem lotes `withdrawn`; snapshots já congelados/exportados são imutáveis (a
  política explica que não há desaprendizado de modelo treinado; o áudio bruto é removido da nuvem
  e do export local indicado). Comando admin/SA fora do app. **Canal LGPD pós-snapshot:** o
  controlador/lead atende pedido por e-mail, localiza o(s) lote(s) pelo recibo/token/dados
  informados, roda `withdraw` para cada lote (nuvem + export local indicado) e registra
  `withdrawals/{batch_id}`/`audit_log`; snapshots futuros não incluem lotes `withdrawn`; snapshots
  já congelados/exportados/backups privados antigos são imutáveis/rotacionados conforme prazo e o
  modelo treinado não desaprende — política e README deixam isso explícito.

## 8. Retenção idêntica à política

Tabela normativa (aplicada pela função horária `runRetention` chamada pelo Cloud Scheduler;
GCS lifecycle e Firestore TTL são segunda linha de defesa):

| Dado | Prazo | Ação |
| --- | --- | --- |
| upload incompleto em `incoming/` (`pending_upload`) | > 24 h | apaga objeto e linha `pending_upload`; libera contador/cota; lifecycle `incoming/` age > 1 dia como fallback |
| áudio `rejected/` | > 7 dias | apaga o **áudio**; anonimiza `batches`: `device_model=NULL`, `android_api=NULL`, `owner_hmac=NULL`, `contributor_id=NULL`, `install_key=NULL`, `session_key=NULL`, remove `manifest_sanitized`/`clips` após indexar SHAs em `clip_hashes`; mantém **registro técnico anonimizado** (`batch_id`, `state=rejected`, `reason`, `zip_sha256`, `clip_hashes`, datas, `consent_version/license`, `delete_token_hash`; sem áudio/IDs/HMACs) até **fim+2 anos**; lifecycle `rejected/` age > 7 dias como fallback |
| `quarantine/` sem moderação | > 30 dias | marca `state=rejected`, `reason=quarantine_expired`, apaga o **áudio**, indexa SHAs, remove `clips`/`manifest_sanitized` e anonimiza os mesmos campos; mantém o **registro técnico anonimizado** (`batch_id`, `zip_sha256`/`clip_hashes`, datas, `consent_version/license`, `reason`, `delete_token_hash`) até **fim+2 anos** |
| pós-fim efetivo + 90 dias (`fim = pilot_ended_at ou pilot_started_at + 90d`; teto 180d do início) | > 90 dias | apaga **todo áudio** restante: `approved/`, `quarantine/` (vira rejected/anonimizada), `rejected/`/`withdrawn` remanescente e qualquer referência de snapshot; `pending_upload`/incoming já devem estar vazios; anonimiza **todas** as linhas `state != deleted` (`device_model`, `android_api`, `owner_hmac`, `contributor_id`, `install_key`, `session_key`, `manifest_sanitized`); salva manifestos sanitizados dos aprovados (`schema_version`, `batch_id`, consent version/license, app, wake_model, capture, clips/ambient métricas/hashes; sem install/session/device/accepted_at); **apaga usuários anônimos do Auth e destrói versões do segredo HMAC `uid:`**; preserva snapshots/índices/hashes/metadados sanitizados |
| pós-fim do piloto + 2 anos (`pilot_ended_at`) | > 2 anos | remove manifestos sanitizados (`install_id`/`session_id`/`device`/`consent.accepted_at` ausentes), `snapshots/{id}` e subcoleções (índices só com `contributor_id`/`session_key` HMAC), `zip_hashes`/`clip_hashes`, tombstones e linhas `batches` (e coleções de auditoria/rate limit expiradas) |
| tombstones (`state=deleted`/`withdrawn`) e demais metadados/hashes sanitizados | 2 anos após `pilot_ended_at` | remove documento/tombstone, `withdrawals`, hashes em `clip_hashes`/`zip_hashes` e metadados; sem áudio (já apagado no DELETE/withdraw ou na purga de 90d) |
| backups privados/exports locais | mesmos prazos | áudio local (`.zip`/`.wav`) eliminado/rotacionado em até **90 dias após o fim efetivo** (teto 180d do início) via `admin.py prune-local` (lê `config/pilot` ou `--pilot-ended-at`; `--all` não força); metadados/índices/manifestos sanitizados até **fim+2 anos**; `export` omite áudio quando `now >= fim+90d`; **sem áudio local além de fim+90d**; quem apaga: operador/lead (`voice-pilot-admin`/ADC), nunca em git/PR/logs |

- **Recusa após o fim:** `prepareContribution` retorna `unavailable`/`UNAVAILABLE`
  (`reason=pilot_ended`) quando `now >= effective_end` (fim explícito ou auto-fim
  `pilot_started_at+90d`); a purga pós-fim+90d grava `enabled=false` em `config/pilot`. O
  `admin.py config` não altera `pilot_started_at` após definido e recusa `pilot_ended_at` acima de
  `pilot_started_at+90d`; `effective_end = min(ended, started+90d)`. Após destruir as versões de
  `VOICE_UID_HMAC_SECRET` em fim+90d, o `main.py` fica inoperante por desenho (callables dependem
  do segredo; `prepare` já é recusado pelo fim).
- **Cloud Scheduler (função agendada):** `scheduler_fn.on_schedule(schedule="17 * * * *",
  timezone="America/Sao_Paulo", region="southamerica-east1", max_instances=1, timeout_sec=180,
  min_instances=0)` — **não** há HTTP público/OIDC manual; o framework cria o job e a SA. Roda de
  hora em hora (idempotente) para que 24 h/7 d/30 d sejam aplicados em até ~1 h após o prazo.
  Lê `config/pilot`: `pilot_started_at` (obrigatório) e `pilot_ended_at` (opcional). Teto de
  duração e auto-fim em +90d descritos abaixo. Falha loga só evento seguro e o próximo ciclo
  reexecuta.
- **GCS lifecycle:** `incoming/` age ≥1 dia (incompletos); `rejected/` age ≥7 dias (fallback);
  `nearline/coldline` não necessário; sem versionamento/noncurrent versions; **soft delete = 0**;
  sem regra de 120 dias em `approved/` (apagaria áudio antes do export se o piloto durar mais).
- **Firestore TTL:** política nos campos `expire_at` de `rate_limits` e `uid_limits` (48 h) e
  documentos efêmeros de quota/upload; **não** usar TTL em `batches` (precisa anonimizar/contar
  antes de apagar).
- **Porte do cleanup do #104 (obrigatório na implementação):** `runRetention` repete o
  comportamento do PR #104 também nos detalhes de privacidade: `rejected` >7d, quarentena >30d
  (`reason=quarantine_expired`) e purga pós-fim+90d **anonimizam a linha** (`device_model=NULL`,
  `android_api=NULL`, `owner_hmac=NULL`, `contributor_id=NULL`, `install_key=NULL`, `session_key=NULL`,
  `manifest_sanitized` sem IDs), copiam os SHAs dos clipes/manifesto para `clip_hashes` e removem
  `clips`; o DELETE por `batch_id`+token apaga o áudio, anonimiza os mesmos campos e remove
  `clips` após copiar os SHAs; a purga de +90d cobre `approved`, `quarantine`, `rejected`,
  `withdrawn` e referências de snapshot e anonimiza todo `state != deleted` (preservando
  `batch_id`, `state`, `reason`, `consent_version/license`, hashes e timestamps); o expurgo de
  +2 anos remove manifestos sanitizados, `snapshots` (metadados/índices só com
  `contributor_id`/`session_key` HMAC), tombstones e hashes; tudo idempotente.
- **Teto de duração e vínculo de UID:** `config/pilot` guarda `pilot_started_at` (obrigatório),
  `pilot_planned_end_at` (alerta quando passar) e `pilot_ended_at` (opcional). Fim efetivo =
  `pilot_ended_at` se definido; senão **`pilot_started_at + 90 dias` (auto-fim)**. A purga pós-fim
  roda em fim efetivo + 90 dias → **todo áudio é removido em até 180 dias do início** (teto
  declarado na política). Em fim+90d, além de apagar áudio: **apaga todos os usuários anônimos do
  Firebase Auth** (`listUsers`/`deleteUsers` em lotes; projeto dedicado só tem anônimos) e
  **destrói todas as versões do segredo HMAC de domínio `uid:`** (`VOICE_UID_HMAC_SECRET`) para
  `contributor_id` de snapshots não poder ser religado a um UID; os HMACs de sessão/install/ip
  podem ser destruídos junto ou mantidos até +2a conforme necessidade (proposta: destruir o de
  `uid:` em +90d e o restante em +2a).
- **Reconciliação horária (na mesma `runRetention`):** lista objetos em `incoming/`, `quarantine/`,
  `approved/`, `rejected/`:
  - `incoming/<batch_id>.zip` cujo lote não existe ou não está `pending_upload` (>24h ou qualquer
    estado) → apaga (cobre URL ainda válida depois do `complete`, PUT tardio e retries);
  - `quarantine/<batch_id>.zip` de lote inexistente ou em estado `pending_upload` (crash entre o
    copy e a transação) → apaga; de lote em `approved`/`rejected` (cópia antiga após moderar) →
    apaga;
  - `approved/`/`rejected/` de lote inexistente ou de estado divergente → apaga; objetos esperados
    ausentes → só contam anomalia no log (sem conteúdo) para investigação;
  - `incoming/` de `pending_upload` com mais de 24 h é tratado pela regra de 24 h (apaga objeto e
    lote).
- **README operacional (`tools/voice-pilot-firebase/README.md`, implementado):** documenta região
  (`southamerica-east1`), deploy (regras/índices/functions/segredos/IAM), execução manual e
  agendada do `runRetention` (`scheduler_fn.on_schedule`, conta de serviço `voice-pilot-fn`), como
  verificar contadores/lotes/objetos/expiração, GCS lifecycle/TTL, kill switch, backup/rotação
  privada e quem apaga snapshots privados: **nuvem** — a SA agendada apaga áudio em fim+90d,
  usuários anônimos/HMAC `uid:` em fim+90d e metadados/índices/tombstones em +2 anos; **snapshots
  privados locais/exports/backups** — o responsável pelo piloto/operador (lead/owner,
  `voice-pilot-admin` ou `admin.py prune-local`) apaga/rotaciona áudio local em até 90d pós-fim e
  metadados em até 2 anos; nenhuma cópia local pode sobreviver a esses prazos, e nada vai para
  git/PR/log. Também documenta o canal manual pós-snapshot (`admin.py withdraw`).
- **Backups/Storage:** sem versionamento de objetos e **soft delete 0**; nenhum backup/retenção de
  áudio além de 90d pós-fim; **PITR e backups agendados do Firestore desligados**; se algum backup
  for habilitado no futuro, só metadados sanitizados e ≤2 anos; lifecycle e `runRetention` com a
  mesma purga; documentar no README que backup não é exceção à política.

## 9. Rate limit, abuso e idempotência operacional

- **Pré-condições:** App Check (Play Integrity) + Auth anônimo obrigatórios em todos os callables;
  convite opcional no `prepare` (e poderá ser exigido por `config/pilot.invite_required`); Auth com
  App Check enforcement reduz bots; limite de tentativas de login anônimo no console/Identity
  Platform.
- **Quotas no `prepareContribution` (transação Firestore):**
  - por `contributor_id`/UID: **10 uploads aceitos/24 h**, no máximo **3 `pending_upload`
    simultâneos** (evita reservar URLs e não concluir);
  - por IP: **20/h e 100/24 h**, chaveado por `HMAC-SHA256(segredo, "ip:"+ip)`; o IP é extraído da
    **entrada mais à direita** do `X-Forwarded-For` acrescentada pelo Google Front End/Cloud Run
    (a primeira é forjável pelo cliente); nunca cru no Firestore/log, TTL 48 h;
  - rate limit por UID também em `complete`/`delete` (limites de tentativas/erros para não abusar
    de CPU/Storage mesmo com App Check); `consume` do token App Check no `prepare` se o SDK/versão
    permitir (anti-replay), sem quebrar retry idempotente;
  - teto global **200 lotes ativos** (`pending_upload` + `quarantine` + `approved`; `rejected` e
    `deleted` não contam); contador transacional em `config/counters` reconcilia diariamente;
  - `config/pilot.enabled=false` → `UNAVAILABLE` (kill switch de custo/incidente).
- **Upload:** URL assinada 10 min, somente PUT no caminho exato do batch; tamanho máximo 8 MiB
  validado no `complete` (e, se suportado, `x-goog-content-length-range` na assinatura); objeto
  `incoming` órfão removido em 24 h; nada de leitura/listagem pelo cliente.
- **Validação/dedupe:** zip bomb/entradas/razão/symlink/traversal; SHA ZIP e WAV/PCM; dedupe de
  `zip_sha256` e `clip_sha`; retry idempotente só em `pending_upload`/`quarantine`/`approved` (nunca
  `rejected`/`deleted`: `DUPLICATE`); token divergente/ausente → `DUPLICATE`/`BAD_REQUEST`;
  `complete` só para owner/token corretos.
- **Logs sem conteúdo (e sem IP no nosso projeto):** Cloud Logging/Functions sem corpo, ZIP, WAV,
  transcrição, URL assinada, token ou convite; log estruturado só com `batch_id`/estado/código
  curto/duração; **excluir/desativar no sink `_Default` os logs de request do Cloud Run
  (`run.googleapis.com/requests`) que gravam `httpRequest.remoteIp`/user agent** (filtro de
  exclusão no sink; não habilitar Data Access audit logs de GCS/Firestore); logs de aplicação do
  projeto com retenção curta (**1 dia**, bucket de log com retenção mínima configurada) e
  preferir desligar/limitar logging de request quando possível; sem Sentry para áudio/PII; IP
  só em hash temporário de rate limit (48 h). Documentar que **sistemas internos/segurança do
  Google/Firebase podem processar metadados de conexão/logs pelos prazos próprios do provedor**
  (não configuráveis pelo projeto), com fontes em §15/PRIVACY_FACTS.
- **Abuso de custo:** orçamento/billing alertas; limites de instâncias/timeout/memória; Storage
  lifecycle; desligar/rotacionar convite; bloquear app/App Check; teto global; monitorar Storage
  bytes, invocações e erros.

## 10. Guardrails de custo e estimativa (5–10 testadores)

- **Blaze exige cartão/conta de faturamento** (decisão aprovada pelo usuário em 28/12/2026);
  configurar alerta de orçamento (ex.: **US$ 5/mês**, avisos em 50/90/100%; lembrar que alerta não
  corta gasto — o corte é o kill switch/tetos) e rótulos de billing para monitorar.
- **Limites técnicos:** ZIP ≤ 8 MiB/20 entradas/40 MiB descompactado/WAV ≤ 1.500.000 bytes; teto
  global 200; quotas UID/IP; `max_instance_count`: prepare 3, complete 3, delete 2, retention 1;
  `concurrency=1` (ou 2 se medido); memória prepare/delete 256 MiB, complete 512 MiB, retention
  512 MiB; timeouts prepare 15 s, complete 60 s, delete 30 s, retention 120 s; URL 10 min;
  lifecycle incoming 24 h.
- **Estimativa:** 5–10 testadores × 1–3 lotes típicos de 1–2 MiB = ~15–60 MiB (pior caso 10×8 MiB
  =80 MiB) em Storage (~US$ 0,00–0,02/mês); download apenas para export local de ~20–80 MiB
  (egress ~US$ 0,01); Functions: ~2–4 invocações por lote × poucas dezenas + 1 retenção/dia = <500
  invocações/mês (dentro de free tier/centavos); Firestore: poucos milhares de leituras/escritas
  (free tier diário cobre); Cloud Scheduler 1 job (~US$ 0,10/mês); Auth/App Check/Play Integrity
  sem custo no volume. **Ordem de grandeza: < US$ 1/mês (~R$ 5), com alerta em US$ 5**; não ativar
  outros serviços pagos (Cloud NAT, BigQuery, Dataflow, etc.). Validar preços atuais no console
  antes do deploy.

## 11. Passos e credenciais de deploy

1. **Projeto/billing:** projeto Firebase **`lume-android-assistant`** (plano **Blaze ativo**) com
   faturamento/cartão, orçamento e alertas; habilitar APIs: Identity Toolkit (Auth),
   Firestore, Cloud Storage, Cloud Functions/Cloud Run/Artifact Registry/Eventarc (se 2nd gen),
   Cloud Scheduler, Cloud Build (se deploy), Secret Manager, App Check/Play Integrity, IAM
   Service Account Credentials, Cloud Logging/Monitoring, Billing Budgets.
2. **Região/infra:** criar Firestore Native em `southamerica-east1`; criar bucket de áudio em
   `southamerica-east1` (se o projeto já tiver bucket default em outra região, criar bucket
   dedicado e configurá-lo nas funções; não migrar localização imutável) com **soft delete = 0**
   (`gcloud storage buckets update ... --soft-delete-duration=0s` ou `--clear-soft-delete`),
   Uniform access, Public Access Prevention, **sem versionamento/retention lock**; desligar
   **PITR** e não criar backups agendados do Firestore; configurar exclusão de logs de request do
   Cloud Run/remoteIp no sink `_Default` e não habilitar Data Access audit logs; bucket de logs do
   app com retenção de **1 dia**.
2b. **Login anônimo (passo manual obrigatório; `deploy.sh` não habilita):** no Console Firebase
   (ou Identity Platform) do projeto `lume-android-assistant`, **Authentication → Sign-in method →
   Anonymous → Enable**. Sem isso `signInAnonymously` falha e os callables ficam sem
   `request.auth.uid`. O `verify.sh` checa `signIn.anonymous.enabled` via API Admin do Identity
   Toolkit quando permitido; se a API negar, o próprio script orienta a verificação manual no
   Console.
3. **App Android/App Check/Play Integrity:** registrar app `com.tiago.lume` com o **SHA-256 da
   chave de assinatura do Play App Signing** (não a chave de upload) no Firebase/Play Integrity;
   vincular o projeto Google Cloud no Play Console (Play Integrity API → Link Cloud project,
   requer Owner); **Play Integrity só reconhece app instalado pela Play** (`PLAY_RECOGNIZED`):
   testar envio real por faixa de teste interno; `release-smoke`/sideload por `adb` **não passa**
   no App Check (esse smoke não exercita upload ou usa build debug); debug provider só em
   debug/emulador com debug token restrito; habilitar App Check enforcement em Functions/Auth (e
   Firestore/Storage).
4. **Segredos (Secret Manager, fora do repo; nomes batem com o `SecretParam` do Functions):**
   `VOICE_UID_HMAC_SECRET` (≥32 bytes aleatórios; domínio `uid:` — versões destruídas em fim+90d),
   `VOICE_HMAC_SECRET` (≥32 bytes aleatórios; domínios `session:`, `install:`, `ip:`),
   `VOICE_INVITE_SHA256` (hash SHA-256 do convite, nunca o valor cru em log; placeholder se
   convite desligado). Configs não secretas em Firestore `config/pilot`
   (`pilot_started_at` obrigatório, `pilot_planned_end_at` para alerta, `pilot_ended_at`,
   `accepted_consent_versions`, `enabled`, teto). Credenciais de admin em
   Keychain/1Password/secret de CI fora do repo.
5. **IAM:** criar SA `voice-pilot-fn` (`voice-pilot-fn@<projeto>.iam.gserviceaccount.com`) com
   `roles/datastore.user`, `roles/storage.objectAdmin` só no bucket, `roles/firebaseauth.admin`
   (apagar usuários anônimos), `roles/secretmanager.secretAccessor` nos três segredos,
   `roles/secretmanager.secretVersionManager` só em `VOICE_UID_HMAC_SECRET` (destruir versões em
   fim+90d) e `roles/iam.serviceAccountTokenCreator` nela mesma (assinar URL V4); o
   `scheduler_fn.on_schedule` herda a SA `voice-pilot-fn` via `VOICE_SERVICE_ACCOUNT` no deploy;
   operador/admin com ADC (`gcloud auth application-default login`) ou SA `voice-pilot-admin`
   com roles de Firestore/Storage/leitura de segredos. Nenhuma chave JSON no git/PR/CI público.
6. **Regras/índices/functions:** deployar `firestore.rules`, `storage.rules`, índices
   compostos/consultas, funções Python 3.12 em `southamerica-east1` (variáveis/segredos via
   Secret Manager), com `max_instance_count`/timeouts/memória do §10; deploy via
   `firebase deploy --only functions,firestore:rules,storage:rules` em máquina/CI com credencial
   fora do repo (não no app).
7. **Scheduler/lifecycle/TTL/monitor:** deployar `runRetention` via
   `scheduler_fn.on_schedule` (uma função agendada privada; sem HTTP público/OIDC manual; cron
   horário `17 * * * *`, `America/Sao_Paulo`, `max_instances=1`); GCS lifecycle `incoming/` 1d e
   `rejected/` 7d; soft delete 0/versionamento off; TTL Firestore `rate_limits.expire_at`;
   PITR/backups off; exclusion sink para request logs com `remoteIp`; bucket de log de app 1 dia;
   alertas de erro/latência, Storage bytes, Functions, orçamento; budget→Pub/Sub→função que grava
   `config/pilot.enabled=false` (opcional P3, corte automático); retenção curta de Cloud Logging.
8. **Build do app/CI:** configurar secrets/parâmetros de build Firebase client
   (`VOICE_FIREBASE_*`/props Gradle, região, convite opcional); rodar testes offline/emulador e
   depois smoke real com build debug/App Check debug token e com build da faixa interna
   (Play Integrity); `release-smoke` por sideload **não** exercita upload; registrar evidência no
   ADR/issue.
9. **Piloto:** inicializar `config/pilot.pilot_started_at`; validar upload/complete/delete,
   moderação, snapshot/export local; só então liberar convite/build aos testadores; definir
   `pilot_ended_at` no fim (ou auto-fim em +90d do início); executar export antes de fim+90d;
   acompanhar retenção (em fim+90d: áudio, Auth/HMAC `uid:`; em +2 anos: metadados/hashes).

## 12. O que muda no app/PR #103 e nos textos

### App (PR #103 — revisão da página de contribuição/uploader)

- **Transporte:** substituir `ContributionUploader` OkHttp/base URL `VOICE_CONTRIBUTION_URL` por
  cliente Firebase (Auth anônimo + App Check + Functions callable `prepareContribution`/
  `completeContribution`/`deleteContribution`, região `southamerica-east1`) + PUT na URL assinada
  (mantendo progresso/cancelamento/timeouts/primeiro plano); remover `voiceContributionUrl` e a
  tela/config de URL própria.
- **Auth/App Check:** inicializar Firebase (configs de build), `signInAnonymously()` no fluxo de
  contribuição, instalar App Check Play Integrity (release) / debug provider (debug/emulador);
  tratar `APP_CHECK`/`UNAUTHENTICATED` sem loop; nenhum UID exposto em log/Sentry.
- **Contrato/recibos:** gerar `delete_token` localmente (já existe em `ContributionTokens`),
  enviar em `prepare`/`complete`/`delete`, manter recibo local `{batch_id, delete_token,
  submitted_at}` antes do upload (retry após perda de resposta); usar `details.error` dos erros
  callable no mapeamento de falhas; `CONSENT_VERSION` invalida consentimento.
- **Convite:** `VOICE_CONTRIBUTION_INVITE`/`-PvoiceContributionInvite` continua opcional, agora
  enviado como campo `invite` no payload de `prepare` (não header `X-Pilot-Invite`); vazio = omite.
- **Manifesto/schema:** `consent.version = "piloto-2026-12-28-v3"`; manter schema_version 1, IDs,
  condições, métricas/VAD/hashes, `device.model` sanitizado (commit e577e8d), `delete_token` no
  contrato; `ambient` top-level; ZIP ≤8 MiB; remover dependência de `X-Pilot-Invite`/URL.
- **Offline/testes do app:** substituir MockWebServer/base URL por fakes de callable/uploader ou
  emulador Firebase; prever teste de retry idempotente, erro 409/DUPLICATE, 409/SNAPSHOTTED,
  App Check ausente, consent version; nenhum áudio real no CI/repo; previews/textos de UI atualizados.
- **Configurações/design/docs:** remover campo "URL do servidor de contribuição" (se existir) e
  instruções de `VOICE_CONTRIBUTION_URL`; documentar projeto/região Firebase e build configs;
  atualizar `docs/design/crowdsourcing.md` e prints/textos de consentimento/revisão/recibos.

### Textos/legal/Play Store (PR #103/PR C)

- **Consentimento:** nova `consent_version` **`piloto-2026-12-28-v3`** (texto revisado; pedir novo
  aceite, invalidar aceites antigos `piloto-2026-12-28-v2` e `piloto-2026-12-26-v1`). Deve citar explicitamente:
  **Firebase/Google LLC como subprocessador** e os componentes usados — **Auth anônimo (UID)**,
  **App Check/Play Integrity**, **Cloud Storage**, **Cloud Functions**, **Firestore** e **Cloud
  Logging**; região escolhida **`southamerica-east1`** (São Paulo) para Storage/Functions/Firestore
  e **transferência internacional** inerente aos serviços gerenciados do Google (termos/SCCs do
  Google Cloud); o **UID anônimo persistente** do Auth é um **identificador pseudônimo ligado aos
  lotes** (não é login/conta com e-mail; o servidor guarda HMAC/UID pseudônimo, não o coloca no
  manifesto/export); explicar o que muda nas frases antigas: **"não recebe áudio"** passa a
  distinguir conversa (não enviada) de contribuição opt-in enviada ao Firebase/Google em nome do
  controlador, e **"sem conta"** passa a significar "sem login/e-mail/perfil", mas com conta anônima
  do Firebase Auth; retenção idêntica (24h/7d/30d/90d pós-piloto/2 anos), backups com a mesma
  retenção, exclusão antes do snapshot e explicação de que depois do snapshot/treino não há
  desaprendizado; CC0 1.0 nos lotes aceitos e áudio bruto **privado/não publicado**; Sentry continua
  sem áudio.
- **Política de privacidade v1.5 + `.html` regenerado:** atualizar
  `docs/legal/privacy-policy.md` para v1.5 e **regerar `docs/legal/privacy-policy.html`** com o
  gerador do repo (`docs/legal/build-html.py`); fatos exatos em
  `tools/voice-pilot-firebase/PRIVACY_FACTS.md`; seção de contribuição de voz atualizada para
  Firebase/Google LLC (subprocessador/terceiro de infraestrutura), dados coletados (áudio, manifesto
  técnico **pseudonimizado, sem campos diretos de identidade no arquivo** — nome, e-mail, conta,
  localização, IP não entram no manifesto; UID anônimo persistente/HMAC ligado aos lotes no
  servidor, produto App Check/Play Integrity, dados técnicos do aparelho/app, logs/IP de
  infraestrutura do Google), finalidade, região/transferência internacional e salvaguardas
  (SCCs/termos Google Cloud), retenção (teto 180d do início para áudio; 2 anos metadados;
  usuários anônimos/HMAC `uid:` em fim+90d), backups, exclusão antes do snapshot, canal manual
  pós-snapshot (retirada por e-mail que apaga áudio na nuvem/export local e exclui de snapshots
  futuros) e impossibilidade de "desaprendizado" de modelo treinado, prazos próprios do Google,
  contato do controlador, direitos LGPD; corrigir a frase
  genérica de "não envia áudio/o desenvolvedor não recebe" para distinguir conversa vs contribuição
  opt-in processada por Firebase/Google; áudio bruto privado e licença CC0 1.0 dos lotes aceitos
  (sem prometer dataset/modelo público).
- **Data Safety / Play Store (`docs/play-store/README.md` e Play Console):** atualizar texto,
  screenshots se necessário e declarações:
  - **Audio files → "Voice or sound recordings":** coleta opcional/opt-in e consentida, **não
    compartilhado** com terceiros para publicidade (Google/Firebase atua como prestador/
    subprocessador; enquadrar SDKs/terceiros conforme o formulário), criptografia em trânsito
    (TLS), finalidade de funcionalidade (melhorar a wake word/modelo; se o lead declarar Analytics,
    refletir igualmente), exclusão disponível até o snapshot e explicação do que deixa de ser
    possível depois; **sem coleta em background** (só primeiro plano, botão Enviar).
  - **Device or other IDs → UID anônimo do Firebase** e sinais de **App Check/Play Integrity**:
    enquadrar como dados de terceiros/SDKs Firebase (Auth/App Check/Play Integrity), criptografados
    em trânsito, finalidade de funcionalidade + **segurança/limite de abuso/rate limit**, sem
    publicidade; **sem coleta em background**.
  - **Dados técnicos do aparelho/app:** versão do app, modelo/API sanitizados, métricas técnicas do
    manifesto (sem PII direta); finalidade funcionalidade + segurança/limite; criptografia em
    trânsito; sem background.
  - **IP/logs:** não persistir IP em logs do app/Functions (nem em Firestore; só hash temporário de
    rate limit); documentar que **Google/Firebase processa metadados de conexão/logs de
    infraestrutura**; projeto/Cloud Logging sem corpo/áudio/ZIP/token/URL assinada/convite; desligar
    ou limitar logs/auditoria quando possível e usar retenção curta (ex.: 30 dias); Sentry continua
    sem áudio; declarar retenção 90d pós-piloto para áudio, 2 anos para metadados/hashes/tombstones,
    backups com a mesma retenção, região/transferência.
  - Revisar URL da política de privacidade, textos de Configurações, remoção de referências a
    endpoint próprio/URL configurável e declaração de "sem conta"/"não recebe áudio".
- **CC0 1.0 × áudio bruto privado (coerência obrigatória):** consentimento, política v1.5,
  manifesto (`consent.license="CC0-1.0"`, `consent.raw_audio="private"`) e ADR devem dizer a mesma
  coisa: lotes aceitos são **CC0 1.0**, mas o **áudio bruto NÃO é publicado** (privado, só modelo/
  snapshot privados no piloto); **não prometer** dataset/modelo público; publicação futura de
  derivados (dataset/modelo) é condicional a decisão explícita do lead/usuário e revisão de
  licenças; tombstones/hashes/metadados seguem 2 anos pós-piloto; backups privados com a mesma
  retenção; nunca publicar áudio no repo/PR/log.
- **ADR 0035 / DATA_SOURCES / Play README refletindo Firebase/Google:** atualizar ADR 0035 (ou novo
  ADR/emenda no PR #103) para registrar o pivô Firebase/Google como backend/subprocessador,
  região/Blaze, CC0 + áudio privado, contrato callable/signed URL, retenção e quem apaga snapshots/
  backups; atualizar `docs/decisions/README.md`, `tools/wakeword/DATA_SOURCES.md` (fontes,
  consentimento/licença, export local fora do git, publicação futura condicional) e
  `docs/play-store/README.md`/Play Console; manter o branch/PR #104 apenas como referência
  histórica; **nenhum áudio real no repo** (dados vão para `~/.cache/lume-wakeword` e exports fora
  do git).
- **Sem áudio/PII em repo, logs, Sentry, issues ou PRs:** manter o mesmo cuidado do PR #104
  (manifesto técnico pseudonimizado, `manifests/` sanitizado, snapshots privados fora do git,
  Sentry sem áudio/PII, logs só com contagens/códigos curtos).

## 13. Decisões em aberto para o lead

1. **Projeto/billing:** projeto Firebase definido: **`lume-android-assistant`** (plano Blaze
   ativo); confirmar conta de faturamento/budget alert US$ 5 no deploy.
2. **Nome do bucket e datas do piloto:** confirmar bucket dedicado em `southamerica-east1`, quem
   define `pilot_started_at`/`pilot_planned_end_at`/`pilot_ended_at` no `config/pilot` e o teto
   de 90d para auto-fim.
3. **Convite:** se será obrigatório no piloto (`invite_required=true`) e qual valor/rotação; o app
   já tem build config opcional.
4. **Versão exata do consentimento:** proposta `piloto-2026-12-28-v3`; confirmar se `schema_version`
   do manifesto fica 1 (proposta) ou sobe para 2.
5. **App Check em debug/CI:** política de debug tokens e como o CI/emulador valida sem chaves;
   confirmar SHA-256 do **Play App Signing** (não da chave de upload) e o vínculo do projeto
   Google Cloud no Play Console; smoke real só na faixa interna (sideload/release-smoke não passa).
6. **Admin/export local:** confirmar que moderação/export rodam no Mac do responsável com ADC/SA
   fora do repo, destino `~/.cache/lume-wakeword/crowd/` e política de retenção/backup local
   (áudio até 90d pós-piloto; metadados/hashes até 2 anos).
7. **Data Safety final:** confirmar a redação factual (App functionality + segurança/limite de
   abuso; sem background; não compartilhado; Google/Firebase como subprocessador/SDK de terceiro)
   e a revisão jurídica da política v1.5 e do texto de consentimento `piloto-2026-12-28-v3`.
8. **Localização do Storage:** confirmar que o projeto novo está em `southamerica-east1` desde a
   criação (Firestore/Storage não mudam de região depois).

## 14. Requisitos de aceite do lead Lume (revisão única final)

A implementação Firebase só é considerada pronta para revisão única final quando todos os itens
abaixo estiverem implementados, testados e documentados (sem áudio real no repo):

### 14.1 Privacidade, consentimento, política e Data Safety

- [ ] **Política v1.5 + `.html`:** `docs/legal/privacy-policy.md` v1.5 e
  `docs/legal/privacy-policy.html` **regerado** pelo gerador do repo (`docs/legal/build-html.py`).
- [ ] **Consentimento `piloto-2026-12-28-v3`:** nova versão citando Firebase/Google LLC como
  subprocessador e os componentes **Auth anônimo (UID), App Check/Play Integrity, Cloud Storage,
  Cloud Functions, Firestore, Cloud Logging**; região `southamerica-east1` de Storage/Functions/
  Firestore; **transferência internacional**; UID anônimo persistente como **identificador
  pseudônimo ligado aos lotes** (não chamar de "sem dados pessoais" nem "sem dados pessoais
  diretos" quando houver UID; usar **pseudonimizado/sem dados diretos de identidade**); explicar o
  que muda em **"não recebe áudio"** (conversa vs contribuição opt-in processada pelo
  Firebase/Google) e **"sem conta"** (sem login/e-mail/perfil, mas com conta anônima do Firebase
  Auth); retenção e backups; Sentry continua **sem áudio**.
- [ ] **Data Safety/Play Console:** Audio files → **Voice or sound recordings** (opt-in,
  **não compartilhado**, criptografia em trânsito, finalidade funcionalidade + segurança/limite,
  exclusão até o snapshot e depois explicada, **sem coleta em background**); Device or other IDs →
  **UID anônimo do Firebase** e **App Check/Play Integrity** (enquadramento de terceiros/SDKs
  Firebase, funcionalidade + segurança/limite, sem background); dados técnicos do aparelho/app;
  **IP** não persistido em logs do app/Functions e documentado que Google/Firebase processa
  metadados de conexão; projeto/Cloud Logging sem corpo/áudio/ZIP/token/URL assinada/convite,
  desativar/limitar logs quando possível e retenção curta; atualizar `docs/play-store/README.md`
  e Play Console (texto, screenshots se afetados, política/URL).
- [ ] **CC0 1.0 × áudio privado coerentes:** consentimento, política, manifesto
  (`consent.license="CC0-1.0"`, `consent.raw_audio="private"`), ADR/DATA_SOURCES e Play dizem que
  lotes aceitos são CC0 1.0, mas **áudio bruto não é publicado**; não prometer dataset/modelo
  público; publicação futura de derivados só condicional e com decisão explícita; tombstones/
  hashes/metadados idem 2 anos; backups com a mesma retenção.

### 14.2 Segurança e validação

- [ ] **Rules:** Firestore e Storage negam leitura/escrita direta do cliente (`allow read, write:
  if false`; upload só via URL V4 assinada por Function autenticada com App Check enforced), ou
  caminho isolado equivalente validado por testes de regras.
- [ ] **Auth/App Check:** login anônimo + App Check/Play Integrity obrigatórios nos callables;
  enforcement em Functions/Auth; debug provider só em debug/emulador com token restrito.
- [ ] **Limites/validação:** ZIP ≤ 8 MiB/20 entradas/40 MiB/razão 50:1/sem symlink/traversal/zip
  bomb; manifesto fechado, consent version v3, device.model sanitizado, hashes/métricas/VAD do app;
  `validate.py` portado e testado offline (golden fixo, sem chaves) + testes de contrato/adapter +
  **Firebase Emulator Suite/regras no CI** (ou justificativa registrada se inviável).
- [ ] **Rate limit/abuso:** limites server-side por UID/IP HMAC e teto global, convite opcional,
  URL assinada curta, lifecycle incoming 24h, kill switch.
- [ ] **Idempotência/exclusão:** token de exclusão gerado no app (32–128 chars), só SHA-256 no
  servidor; retry idempotente só em `pending_upload`/`quarantine`/`approved`; `rejected`/`deleted`
  → `DUPLICATE`; DELETE por `batch_id`+token apaga áudio, anonimiza campos e remove `clips` após
  copiar SHAs; `SNAPSHOTTED` após snapshot; `SNAPSHOTTED`/CONSENT/erros mapeados no app.
- [ ] **Segredos/logs:** segredos fora do repo (Secret Manager/Keychain/CI secret); sem áudio,
  corpo, ZIP, token, convite ou URL assinada em logs/Sentry/PR/issues; logs só com IDs técnicos/
  códigos/contagens e retenção curta.

### 14.3 Retenção automatizada e operação

- [ ] **Cleanup portado do #104 para Cloud Scheduler/Functions + TTL/Firestore:**
  `incoming` 24h; `rejected` 7d (apaga áudio, anonimiza linha, copia SHAs para `clip_hashes`,
  remove `clips`); `quarantine` 30d → `rejected`/`quarantine_expired` (mesmo expurgo); pós-fim do
  piloto +90d remove **todo áudio** (approved/snapshot/quarentena/rejected), anonimiza todo
  `state != deleted`, preserva manifestos **sanitizados** (sem `install_id`, `session_id`,
  `device`, `consent.accepted_at`) e índices só com `contributor_id`/`session_key` HMAC; +2 anos
  remove manifestos/índices/snapshots/tombstones/hashes/metadados; backups/Storage com a mesma
  purga; TTL para rate limits/efêmeros; lifecycle `incoming`/`rejected`.
- [ ] **DELETE:** por `batch_id`+token apaga áudio e anonimiza `install_id`/`session_id`/
  `device_model`/`android_api`/`owner_hmac`, remove `clips` e mantém hashes/timestamps/estado
  tombstone até o prazo de 2 anos; retry após exclusão/rejeição não devolve recibo.
- [x] **README operacional:** região, conta de serviço, deploy, cron/Cloud Scheduler (`on_schedule`),
  verificação de contadores/objetos/expiração, backup/rotação e **quem apaga snapshots privados**
  (nuvem: SA agendada; exports/backups locais: operador/lead via `admin.py prune-local`/procedimento
  documentado) com prazos 90d/2 anos.
- [x] **Testes de retenção:** unidade offline com relógio injetado para 24h/7d/30d/90d/2a,
  idempotência, auto-fim, Auth/HMAC+90d, anonimização, `clips`/hashes, tombstone e purge
  pós-piloto; reconciliação de objetos.

### 14.4 Documentação e governança

- [ ] **ADR 0035/novo ADR + `docs/decisions/README.md`:** refletir Firebase/Google como backend/
  subprocessador, região, Blaze, CC0 × áudio privado, contrato callable/signed URL, retenção e
  quem apaga snapshots/backups; PR #104 como referência histórica.
- [ ] **`tools/wakeword/DATA_SOURCES.md`:** registrar export local (`~/.cache/lume-wakeword`),
  consentimento/licença CC0, áudio privado não publicado e publicação futura condicional.
- [ ] **Play README/Console/privacy:** atualizados em conjunto com a política v1.5/`.html`;
  **sem áudio real no repo** em nenhum commit/teste/PR.
- [ ] **Evidência de testes/deploy no PR:** comandos offline/emulador/regras, smoke com App Check
  debug, simulação de retenção e checklist de credenciais fora do repo.


## 15. Ajustes do parecer de arquitetura (28/12/2026) — implementados neste branch

### P1
- **Contrato único (§3):** app sem `firebase-storage`/`UploadTask`; callables + PUT OkHttp na URL
  V4 com headers exatos `Content-Type`, `x-goog-if-generation-match: 0`,
  `x-goog-content-length-range: 0,8388608`; `UploadFailureKind`/mapeamento com `APP_CHECK`,
  `UNAUTHENTICATED`, `CONSENT_VERSION`, `BAD_REQUEST`, `BAD_ZIP`, `BAD_MANIFEST`, `BAD_AUDIO`,
  `UPLOAD_INCOMPLETE` e retry documentado (§3.6). `412` no PUT = já enviado → `complete`.
- **Integridade/TOCTOU (§3.4, §8):** `complete` fixa `generation`, valida esses bytes, copia a
  mesma generation para `quarantine/` com `if_source_generation_match`/destino
  `if_generation_match=0`, transaciona Firestore e só então apaga `incoming/` com
  `if_generation_match=generation`; `runRetention` reconcilia objetos órfãos/divergentes
  (inclusive `incoming/` de lote não `pending_upload` por URL ainda válida); `sha_mismatch`/objeto
  ausente mantém `pending_upload` e devolve `UPLOAD_INCOMPLETE`.
- **Infra × política (§8, §9, §11, PRIVACY_FACTS):** bucket dedicado com soft delete `0`, sem
  versionamento/retention lock; PITR/backups Firestore desligados; exclusão no sink `_Default`
  dos request logs do Cloud Run com `remoteIp`; logs da app só IDs/códigos/contagens e retenção
  de 1 dia; sem áudio/corpo/ZIP/token/convite/URL assinada em logs; prazos próprios do Google
  documentados.

### P2
- **Play Integrity:** SHA-256 do Play App Signing + vínculo Cloud no Play Console; teste real via
  faixa interna; sideload/`release-smoke` não passa; debug provider só debug/emulador.
- **Enforcement:** `enforce_app_check=True` rejeita com `unauthenticated` sem `details`; app faz
  um retry de login anônimo e mostra `APP_CHECK`; `max_instances`/429 sem details é retryable.
- **Agendamento:** `scheduler_fn.on_schedule` (sem HTTP+OIDC manual), horário, `max_instances=1`.
- **Teto de duração:** `pilot_started_at` obrigatório; auto-fim em +90d se `pilot_ended_at` nulo;
  purga pós-fim +90d ⇒ áudio removido em até 180d do início; `pilot_planned_end_at` alerta.
- **IP/rate limit:** entrada mais à direita do `X-Forwarded-For`; HMAC de IP (`ip:`) com TTL 48h;
  limites também em `complete`/`delete`.
- **Minimização:** sem `install_id`/`session_id`/`accepted_at` crus no Firestore; só
  `install_key`/`session_key`/`contributor_id`/`owner_hmac`; manifesto sanitizado já na validação;
  splits mantêm HMACs.
- **Fim do vínculo UID:** em fim+90d apaga usuários anônimos do Auth e destrói versões do segredo
  HMAC `uid:`.
- **LGPD pós-snapshot:** `admin.py withdraw` (nuvem + export local indicado, tombstone/retirada,
  snapshots futuros excluem; modelo treinado não desaprende) documentado na política/README.
- **Data Safety:** baseado na página oficial "Firebase data disclosure"; Firebase inicializado de
  forma preguiçosa só depois do opt-in; `PRIVACY_FACTS.md` entrega os fatos exatos ao owner A.

### P3 (registrados / parciais)
- Snapshots guardam SHA-256 do índice/splits e o export verifica; `min_instances=0`; policy de
  limpeza do Artifact Registry no script de deploy; `admin.py play` baixa para arquivo temporário
  0600 (ADC de usuário não assina URL sem impersonar SA); `complete`/`delete` com rate limit.
- Budget alert US$ 5 e (opcional) budget→Pub/Sub→função de kill switch: alerta obrigatório no
  script de deploy; Pub/Sub kill switch documentado como opcional.


## 16. Implementação neste branch (inventário e evidências)

Arquivos criados em `tools/voice-pilot-firebase/` (nenhum áudio/segredo/dado privado):

- `functions/main.py` — callables `prepareContribution`/`completeContribution`/
  `deleteContribution` (`enforce_app_check=True`, `southamerica-east1`, Python 3.12, limites de
  instância/memória/timeout, `min_instances=0`) e `runRetention` via `scheduler_fn.on_schedule`
  (horário, `America/Sao_Paulo`, privado). Logs só de eventos seguros; `HttpsError` sempre
  mapeado de `core.CoreError`/`ValidationError` (enforcement de App Check devolve
  `unauthenticated` sem details, como documentado).
- `functions/core.py` — regras stdlib: contrato/erros/retry, HMACs separados (`uid:` x
  `session:/install:/ip:`), sanitização do manifesto, prepare/complete (generation fixada,
  `sha_mismatch` retentável, cópia para `quarantine/` antes da transação e só então apaga
  `incoming/`), delete por token, retenção 24h/7d/30d/90d/2a + auto-fim + Auth/HMAC `uid:` +
  reconciliação + contadores, snapshot/export/withdraw/prune-local/moderação.
- `functions/validate.py` — porte stdlib do `validate.py` do PR #104, `CONSENT_VERSION =
  piloto-2026-12-28-v3`, sem SDK Firebase.
- `functions/adapters.py` — adaptadores reais Firestore (transação com buffer de escritas para
  garantir todas as leituras antes das escritas), Cloud Storage (V4 assinada com
  `x-goog-if-generation-match: 0` e `x-goog-content-length-range`, copy com
  `if_source_generation_match`/`if_generation_match=0`), Auth Admin (apaga anônimos em lotes) e
  Secret Manager (destrói versões do segredo `uid:`).
- `admin.py` — CLI local: `queue`, `play` (temp 0600), `approve`, `reject`, `snapshot`, `export`,
  `config`, `status`, `cleanup`, `withdraw` (canal manual LGPD), `prune-local`.
- `firestore.rules`/`storage.rules` — `allow read, write: if false` (cliente nunca acessa direto).
- `firebase.json`, `firestore.indexes.json`, `lifecycle.json`, `functions/requirements.txt` —
  deploy Python 3.12, rules, lifecycle `incoming/` 1d + `rejected/` 7d.
- `scripts/deploy.sh` — APIs, Firestore em `southamerica-east1` + PITR off, bucket dedicado com
  soft delete 0/PAP/uniform/sem versionamento/lifecycle, segredos (gerados/rotacionados sem
  imprimir), SA `voice-pilot-fn` + IAM mínimo, TTL `expire_at` (`rate_limits`/`uid_limits`),
  bucket de logs do app 1 dia + sink + exclusões no `_Default` (`run.googleapis.com/requests` e
  logs do app), budget alert US$ 5, deploy via `firebase-tools`, init `config/pilot`
  (`enabled=false`), `functions/.env` gitignored.
- `scripts/verify.sh` — confere bucket/região/**soft delete 0**/PAP/uniform/versionamento,
  Firestore região/**PITR off**, exclusões do sink `_Default` (request logs `remoteIp` e logs do
  app), bucket de logs 1 dia, TTL Firestore (`ENABLED`), budget, scheduler, segredos/SA.
- `.github/workflows/voice-pilot-backend.yml` — job de CI barato roda `python3 -I -m unittest
  discover -s tests -p 'test_*.py'` e sintaxe dos scripts em PR/push que toquem o backend;
  Emulator Suite fica manual (`scripts/test-emulator.sh`).
- `scripts/init_config.py` — cria `config/pilot`/`config/counters` via REST (stdlib, sem dependência).
- `PRIVACY_FACTS.md` — fatos exatos para política v1.5/Data Safety/consentimento (serviços, região,
  HMACs, IDs crus, logs/config, retenção, poderes/limites do Google, canal pós-snapshot).
- `README.md` — deploy/verificação, operação, provedor Anonymous manual, retenção local ciente do
  fim efetivo (`prune-local`/`export`) e quem apaga snapshots/exports.
- `tests/` — suíte offline stdlib (41 testes): `test_validate.py` (porte do #104 + golden fixo),
  `test_core.py` (contrato prepare/complete/delete, generation/412/sha_mismatch, duplicatas,
  erros/mapeamento, rate limit, recusa após fim explícito/auto-fim, minimização),
  `test_retention.py` (24h/7d/30d/90d/2a, auto-fim, `enabled=false` na purga, teto/`started_at`
  imutável, Auth/segredo `uid:`, reconciliação só de órfãos >1h/missing_objects, tombstones) e
  `test_admin.py` (moderação, snapshot sanitizado/imutável, export com SHA256SUMS fora do repo e
  omissão de áudio após fim+90d, withdraw, `prune-local` ciente do fim efetivo sem force/`--all` e
  leitura de `config/pilot`/`--pilot-ended-at`, config sem alterar `started_at`/acima do teto);
  `tests/emulator/check_rules.py` + `scripts/test-emulator.sh` (regras negando cliente anônimo e
  sem token no Emulator Suite).

**Evidências executadas localmente (28/12/2026):**
- `python3 -m unittest discover -s tests -p 'test_*.py'` e `python3 -I ...` → 41 testes OK.
- Emulator Suite (firebase-tools 13.35.1, JDK 17) com `auth,firestore,storage` →
  `OK: Firestore/Storage negam leitura e escrita direta (cliente anônimo e sem token)`.
- O emulador de Functions **não** prova enforcement de App Check nem URL V4 assinada (Storage
  emulator não assina V4 com IAM real); esses pontos ficam para o smoke real (debug token em
  debug + build da faixa interna na Play) após o deploy, que **não** foi feito neste branch.
