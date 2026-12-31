# Backend Firebase do piloto de voz "oi, lume" (#75, ADR 0035)

Backend Firebase do piloto de crowdsourcing de voz **"oi, lume"**: projeto Firebase
**`lume-android-assistant`** (plano **Blaze ativo**), com Cloud **Storage** privado, **Auth
anônimo**, **App Check/Play Integrity**, **Firestore**, **Cloud Functions 2nd gen (Python 3.12)**
e **Cloud Scheduler**, em **`us-east1`** (EUA; migrado de `southamerica-east1` em 30/12/2026, ADR 0036).
Design aprovado com ajustes em `DESIGN.md`; migrado para **`us-east1`** em 30/12/2026 (ADR 0036) para usar a cota gratuita do Firebase; fatos de privacidade para a política v1.6/Data Safety
em `PRIVACY_FACTS.md`. **Nada aqui contém áudio real, token, chave ou segredo.**

## 1. O que existe neste diretório

| Arquivo | Papel |
| --- | --- |
| `DESIGN.md` | design/contrato/ajustes P1–P3 do parecer de arquitetura |
| `PRIVACY_FACTS.md` | fatos exatos para owner A redigir política v1.6/`.html`, consentimento e Data Safety |
| `firestore.rules`, `storage.rules` | `allow read, write: if false` (cliente nunca acessa direto) |
| `firebase.json` | deploy das Functions Python 3.12 + rules/índices + emuladores |
| `lifecycle.json` | GCS lifecycle `incoming/` 1 dia e `rejected/` 7 dias (fallback) |
| `functions/main.py` | callables `prepareContribution`/`completeContribution`/`deleteContribution` (App Check enforced) e `runRetention` (`scheduler_fn.on_schedule`, horário, privado) |
| `functions/core.py` | regras stdlib (contrato, retenção, reconciliação, snapshot/export/withdraw/moderação) |
| `functions/validate.py` | validador portado do PR #104 (ZIP/manifesto/WAV/VAD/hashes; consent v4, 5 positivos + 13 hard negatives) |
| `functions/adapters.py` | adaptadores reais Firestore/Storage/Auth Admin/Secret Manager |
| `functions/requirements.txt` | dependências fixadas |
| `admin.py` | CLI local de moderação, snapshot, export (omite áudio após fim+90d), retenção manual (`prune-local` por prazos do piloto) e retirada LGPD |
| `scripts/deploy.sh` | provisiona região/bucket/segredos/IAM/TTL/logs/budget e faz deploy |
| `scripts/verify.sh` | verifica região, soft delete 0, PAP, sem versionamento, PITR off, exclusões de log (`remoteIp`/request logs e logs do app), TTL `ENABLED` (`rate_limits`/`uid_limits`), provedor **Anonymous** do Firebase Auth, budget, scheduler, segredos e SA |
| `scripts/init_config.py` | cria `config/pilot`/`config/counters` (enabled=false por padrão) |
| `scripts/test-emulator.sh` | roda testes de regras no Firebase Emulator Suite |
| `tests/` | 41 testes offline stdlib + teste de regras no emulador |

## 2. Contrato app ↔ backend (fonte: `DESIGN.md` §3)

O app **não usa `firebase-storage`/UploadTask**. Usa `firebase-auth` (anônimo),
`firebase-appcheck-playintegrity` (release; debug provider só debug/emulador),
`firebase-functions` (callables em `us-east1`) e o **OkHttp existente** para o PUT
binário do ZIP ≤ 8 MiB na URL V4 assinada.

1. `prepareContribution` (`{batch_id, session_id, install_id, consent_version, zip_size,
   zip_sha256, delete_token, invite?}`) → `pending_upload` + `upload{url, headers}` ou recibo
   idempotente (`quarantine`/`approved`) ou erro. Headers exatos do PUT:
   `Content-Type: application/zip`, `x-goog-if-generation-match: 0`,
   `x-goog-content-length-range: 0,8388608`. URL expira em 10 min e só cria `incoming/<batch_id>.zip`.
2. App faz `PUT` na URL. **HTTP 412 = objeto já existe → chamar `completeContribution`**.
3. `completeContribution` (`{batch_id, delete_token}`): fixa a `generation` lida, valida
   tamanho/SHA-256/ZIP/manifesto/WAV/VAD/hashes, valida IDs/consent, sanitiza manifesto, copia a
   mesma generation para `quarantine/` (destino `if_generation_match=0`), transaciona o Firestore
   (dedupe + estado `quarantine`) e **só então** apaga `incoming/`. Devolve recibo
   `{batch_id, delete_token, state, reason, received_at, idempotent}`.
4. `deleteContribution` (`{batch_id, delete_token}`): antes do snapshot apaga áudio, anonimiza e
   vira tombstone; depois do snapshot responde `failed-precondition`/`SNAPSHOTTED`.

Erros (`HttpsError.code` + `details.error`): `APP_CHECK`/`UNAUTHENTICATED` (enforcement de App
Check rejeita com `unauthenticated` sem details; o app tenta login anônimo uma vez e então mostra
`APP_CHECK`), `CONSENT_VERSION`, `BAD_REQUEST`, `BAD_ZIP`, `BAD_MANIFEST`, `BAD_AUDIO`,
`TOO_LARGE`, `UPLOAD_INCOMPLETE` (retentável: objeto ausente/truncado/corrompido/`sha_mismatch`;
mantém `pending_upload` e apaga `incoming/`), `DUPLICATE`, `INVITE_REQUIRED`, `RATE_LIMITED`,
`UNAVAILABLE`, `FORBIDDEN`, `NOT_FOUND`, `SNAPSHOTTED`. `UPLOAD_INCOMPLETE`/`UNAVAILABLE`/
`RATE_LIMITED` são retentáveis com backoff; `DUPLICATE`/`BAD_*`/`CONSENT_VERSION`/`SNAPSHOTTED`
não repetem automaticamente.

## 3. Pré-requisitos de deploy (projeto `lume-android-assistant` Blaze ativo; backend em `us-east1` desde 30/12/2026; smoke real pendente)

- Projeto Firebase **`lume-android-assistant`** no plano **Blaze ativo** com faturamento/cartão e budget alert **US$ 5**.
- **Passo manual obrigatório — provedor Anonymous do Firebase Authentication:** o
  `scripts/deploy.sh` **não habilita** o provedor de login anônimo. No Console Firebase (ou
  Identity Platform) do projeto `lume-android-assistant`, abra **Authentication → Sign-in method →
  Anonymous → Enable** antes do smoke. Sem isso o `signInAnonymously` do app falha e os callables
  não têm `request.auth.uid`. O `scripts/verify.sh` confere `signIn.anonymous.enabled` pela API
  Admin do Identity Toolkit (quando a conta tem permissão de leitura; se a API negar, o próprio
  `verify.sh` falha e pede a checagem manual no Console).
- `gcloud` autenticado (Owner/Editor ou permissões equivalentes), `npx`/Node, Python 3.12 no
  deploy das Functions e JDK 17 para o emulador local.
- **App Check/Play Integrity:** registrar o app `com.tiago.lume` com o **SHA-256 do Play App
  Signing** (não da chave de upload), vincular o projeto Google Cloud no Play Console (Play
  Integrity API → Link Cloud project) e testar upload real por **faixa de teste interno**.
  **Play Integrity só aceita app instalado pela Play** (`PLAY_RECOGNIZED`); `release-smoke`/
  sideload por `adb` **não passa** no App Check (não exercita upload ou usa build debug). Debug
  provider só em debug/emulador com debug token restrito.
- `gcloud auth application-default login` (ou SA) para `admin.py`/`init_config.py` — credenciais
  **fora do repositório** (Keychain/1Password/CI secret). Nunca commitar chave JSON/`.env`.

## 4. Deploy e configuração

```bash
cd tools/voice-pilot-firebase
PROJECT_ID=lume-android-assistant BILLING_ACCOUNT_ID=<conta-faturamento> \
  VOICE_INVITE='<convite opcional>' scripts/deploy.sh
```

O script (idempotente; não imprime segredos) faz:

1. habilita APIs (Auth/Firestore/Storage/Functions/Run/Build/Artifact Registry/Eventarc/
   Scheduler/Secret Manager/IAM Credentials/App Check/Play Integrity/Logging/Monitoring/
   Billing Budgets/PubSub);
2. cria Firestore **Native em `us-east1`** (localização imutável; `freeTier=true` em região
   elegível à cota gratuita) e desliga **PITR** (sem backups agendados);
3. cria/endurece bucket dedicado **`${PROJECT_ID}-voice-pilot-audio-use1`** (projeto:
   `lume-android-assistant-voice-pilot-audio-use1`) em `us-east1`:
   Uniform access, Public Access Prevention enforced, **soft delete 0**, **sem versionamento**,
   lifecycle `incoming/` 1d + `rejected/` 7d, sem CORS;
4. cria segredos **`VOICE_UID_HMAC_SECRET`**, **`VOICE_HMAC_SECRET`**, **`VOICE_INVITE_SHA256`**
   (HMACs aleatórios gerados no Secret Manager; não rotaciona HMAC existente sem recriar);
5. cria SA **`voice-pilot-fn@<projeto>.iam.gserviceaccount.com`** com IAM mínimo:
   `roles/datastore.user`, `roles/firebaseauth.admin`, `roles/storage.objectAdmin` só no bucket,
   `roles/secretmanager.secretAccessor` nos três segredos,
   `roles/secretmanager.secretVersionManager` só em `VOICE_UID_HMAC_SECRET` e
   `roles/iam.serviceAccountTokenCreator` nela mesma (URL V4 sem chave JSON). O
   `firebase-tools@13.35.1` ainda implanta as Functions com a SA default do Compute
   (`<project-number>-compute@developer.gserviceaccount.com`), que por isso recebe
   `roles/datastore.user`, `roles/firebaseauth.admin` e `roles/iam.serviceAccountTokenCreator`
   na SA dedicada para o `signBlob` da URL V4 (em vez de rodar como a SA dedicada);
6. habilita TTL Firestore no campo `expire_at` de `rate_limits` e `uid_limits` (48 h; reaplicado
   depois do deploy porque o `firebase deploy --force` remove esses overrides de índice);
7. logs: bucket dedicado **`voice-pilot-app-logs`** em `us-east1` com **1 dia** de
   retenção, sink das Functions para ele, e **exclusões no sink `_Default`** para
   `run.googleapis.com/requests` (que traz `httpRequest.remoteIp`/user agent) e para os logs do
   app; Data Access audit logs não são habilitados;
8. cria budget alert **`lume-voice-pilot-5`** (US$ 5/mês, avisos 50/90/100%) na conta de
   faturamento (se `BILLING_ACCOUNT_ID` não for identificado, o script avisa para criar no
   console); alerta **não** corta gasto — o corte é `admin.py config --enabled false`/teto global;
9. garante o bucket default do Firebase Storage (`<projeto>.firebasestorage.app`, criado via
   REST `defaultBucket` se ausente, endurecido com soft delete 0/PAP/uniform access), cria
   `functions/venv` local (gitignored), instala `requirements.txt`, gera `functions/.env`
   local (gitignored) com bucket/SA e faz `firebase deploy --only
   functions,firestore:rules,firestore:indexes,storage` (o alvo `storage` cobre o bucket default com
   as regras `allow read, write: if false`; `storage:rules` não funciona com a config legada de
   bucket único no `firebase-tools@13.35.1`) via `firebase-tools@13.35.1`
   (ajustável por `FB_TOOLS_VERSION`; versões novas exigem JDK 25). Se o primeiro deploy de
   Functions falhar com `409 Could not create bucket gcf-v2-sources-...` (corrida na criação
   simultânea do bucket de fontes), rode `firebase deploy --only functions` de novo. O Cloud
   Scheduler horário `runRetention` é criado pelo `scheduler_fn.on_schedule` (sem HTTP
   público/OIDC manual);
10. roda `scripts/init_config.py` criando `config/pilot` com `enabled=false`, `global_cap=200`,
    `accepted_consent_versions=["piloto-2026-12-31-v4"]`, `pilot_started_at` UTC atual (ou
    `PILOT_STARTED_AT` se informado) e `pilot_ended_at=null`.

Depois do deploy:

```bash
PROJECT_ID=lume-android-assistant scripts/verify.sh
# Passo manual (se ainda não habilitou): Firebase Console > Authentication > Sign-in method >
# Anonymous > Enable (o deploy.sh não habilita; sem isso signInAnonymously falha).
VOICE_BUCKET=lume-android-assistant-voice-pilot-audio-use1 \
  python3 admin.py --project lume-android-assistant config --enabled true   # só após smoke/convite ok
```

**Estado em 30/12/2026 (migração us-east1, issue #129/ADR 0036; projeto `lume-android-assistant`,
Blaze ativo):** `scripts/deploy.sh` (venv Python 3.12; `firebase-tools@13.35.1` com `--force` nos
indexes e TTL reaplicado depois do deploy) e `scripts/verify.sh` executados com sucesso — Firestore
`(default)` em **`us-east1`** (PITR off, **`freeTier=true`**; o database antigo em
`southamerica-east1` foi excluído com o lote de teste em quarentena), TTLs ACTIVE
(`rate_limits`/`uid_limits`), rules/índices aplicados, bucket dedicado
**`lume-android-assistant-voice-pilot-audio-use1`** em `us-east1` (Uniform access, PAP enforced,
soft delete 0, sem versionamento, lifecycle `incoming/` 1d + `rejected/` 7d, IAM objectAdmin da
SA), bucket default `lume-android-assistant.firebasestorage.app` vazio (0 objetos; regras deny),
segredos/SA/budget `lume-voice-pilot-5`, Functions (`prepareContribution`,
`completeContribution`, `deleteContribution`, `runRetention`) e Scheduler
`firebase-schedule-runRetention-us-east1` (`ENABLED`) em `us-east1`, log bucket
`voice-pilot-app-logs` em `us-east1` (1 dia) com sink/exclusões no `_Default`, `config/pilot`
(`enabled=true`, `global_cap=200`, `invite_required=false`,
`pilot_started_at=2026-12-28T22:13:12Z`, `accepted_consent_versions=["piloto-2026-12-31-v4"]`) e
Auth Anonymous habilitado. Recursos antigos em `southamerica-east1` removidos
(Functions/Cloud Run/Scheduler/Artifact Registry/buckets de fontes/uploads/áudio; bucket de log
antigo em `DELETE_REQUESTED`). Smoke sem auth nos 3 callables responde HTTP 401
`UNAUTHENTICATED` (esperado, não 404/500) e o Scheduler está `ENABLED`. **Restam:** smoke real de
upload/complete/delete com Play Integrity no A32 via faixa interna no release 0.1.10 (o release
será gerado pelo lead; sideload/debug usam debug token) e Play Console (política v1.6/URL, Data
Safety com região EUA/transferência internacional, SHA-256 do Play App Signing/Play Integrity/App
Check).

**Verificação manual mínima** (o `verify.sh` cobre a maior parte):
`gcloud storage buckets describe gs://<bucket> --format=json` (location `US-EAST1`,
`softDeletePolicy.retentionDurationSeconds=0`, `publicAccessPrevention=enforced`,
`uniformBucketLevelAccess.enabled=true`, sem `versioning.enabled`); `gcloud firestore databases
describe --database='(default)'` (`us-east1`, PITR off);
`gcloud logging sinks describe _Default --format=json` (exclusões
`exclude-run-requests-remote-ip` e `exclude-voice-pilot-app-logs`); Logs Explorer sem `remoteIp`
das Functions; `gcloud logging buckets describe voice-pilot-app-logs --location=us-east1`
(`retentionDays=1`); `gcloud firestore fields ttls list --collection-group=rate_limits` e
`uid_limits`; `gcloud billing budgets list --billing-account=<conta>`; `gcloud scheduler jobs list
--location=us-east1`. Conferir que **Data Access audit logs** continuam desligados. Conferir também que não restam
Functions/Scheduler/Logs/buckets/Artifact Registry em `southamerica-east1` (limpeza da migração).

**Ativar/desligar e datas do piloto:**

```bash
python3 admin.py --project lume-android-assistant config --planned-end-at 2027-01-31T23:59:59Z
python3 admin.py --project lume-android-assistant config --ended-at 2027-01-31T23:59:59Z   # fim explícito
python3 admin.py --project lume-android-assistant config --ended-at ""                     # limpa fim (volta ao auto-fim)
python3 admin.py --project lume-android-assistant config --enabled false                   # kill switch de custo/incidente
python3 admin.py --project lume-android-assistant config --invite-required true --global-cap 200
```

**Teto de duração:** se `pilot_ended_at` ficar nulo, o fim efetivo é
`pilot_started_at + 90 dias` (auto-fim); se informado além disso, o fim efetivo é limitado a
`min(pilot_ended_at, pilot_started_at + 90 dias)`. O `admin.py config` **não altera**
`pilot_started_at` depois de definido e recusa `pilot_ended_at` acima de
`pilot_started_at + 90 dias`. A partir do fim efetivo, `prepareContribution` é recusado com
`unavailable`/`UNAVAILABLE` (mesmo com `enabled=true`); a purga pós-fim roda em fim efetivo +
90 dias, **força `enabled=false`** em `config/pilot` e remove **todo áudio** ⇒ **áudio removido
em até 180 dias do início do piloto** (mesmo se o operador esquecer). Em fim+90d também são
apagados os usuários anônimos do Auth e destruídas as versões de `VOICE_UID_HMAC_SECRET`; em
fim+2 anos são removidos manifestos sanitizados, snapshots, tombstones, hashes e metadados.

**Após a destruição do segredo HMAC `VOICE_UID_HMAC_SECRET` (fim+90d):** o `functions/main.py`
fica **inoperante por desenho** (os callables dependem desse segredo para calcular
`contributor_id`/`owner_hmac`; sem versão no Secret Manager o handler falha fechado/erro interno,
e `prepare` também já é recusado pelo fim efetivo). É o comportamento esperado da purga pós-piloto:
para um novo piloto é preciso criar um novo segredo/versão e nova configuração; o segredo antigo
destruído não é recuperável.

## 5. Operação/admin (`admin.py`)

Credenciais ADC/SA fora do repo; `--project`/`--bucket` ou `VOICE_STORAGE_BUCKET`. Nada imprime
áudio/token/ID cru.

```bash
python3 admin.py --project lume-android-assistant queue
python3 admin.py --project lume-android-assistant play <batch_id> [--clip p1_near]   # temp 0600; toca ou --print-path
python3 admin.py --project lume-android-assistant approve <batch_id>
python3 admin.py --project lume-android-assistant reject <batch_id> --reason bad_quality
python3 admin.py --project lume-android-assistant snapshot --version snapshot-v1-20261228
python3 admin.py --project lume-android-assistant export snapshot-v1-20261228   # ~/.cache/lume-wakeword/crowd/<id>
python3 admin.py --project lume-android-assistant status
python3 admin.py --project lume-android-assistant cleanup    # mesma rotina do Scheduler (idempotente)
python3 admin.py --project lume-android-assistant withdraw <batch_id> --reason owner_request --request-id LGPD-1 \
  --default-export-dir     # ou --export-dir <dir-de-export>
python3 admin.py --project lume-android-assistant prune-local ~/.cache/lume-wakeword/crowd/<snapshot_id>
python3 admin.py --project lume-android-assistant prune-local ~/.cache/lume-wakeword/crowd/<snapshot_id> --all
# offline/sem Firestore: python3 admin.py prune-local <dir> --pilot-ended-at 2027-01-31T00:00:00Z
```

- **Snapshot:** exige ≥3 contribuidores (held-out ≥2 contribuidores inteiros em `val`/`test`);
  grava índice/splits sanitizados (só HMACs `contributor_id`/`session_key`, sem IDs crus/device/
  accepted_at) e hashes de integridade; imutável; DELETE posterior devolve `SNAPSHOTTED`.
- **Export local:** destino padrão `~/.cache/lume-wakeword/crowd/<snapshot_id>/` (fora do git;
  recusa diretório dentro do repositório), diretório 0700/arquivos 0600, ZIPs verificados por
  SHA-256 + `index.json`/`splits.json`/`manifests/*.json` + `SHA256SUMS`. O snapshot **não**
  duplica áudio no bucket: o áudio vem de `approved/` até a purga fim+90d.
- **Retirada LGPD pós-snapshot (`withdraw`):** canal manual por e-mail (política/README). Apaga
  áudio na nuvem e no export local indicado, anonimiza o lote, marca `state=withdrawn`, grava
  `withdrawals/{batch_id}`/audit; snapshots **futuros** excluem o lote; snapshots antigos/backups
  privados são imutáveis/rotacionados no prazo e **modelo treinado não desaprende**.

## 6. Retenção — quem apaga o quê (resumo; detalhes em `DESIGN.md` §8 e `PRIVACY_FACTS.md` §5)

| Prazo | Nuvem (SA `voice-pilot-fn` + `runRetention` horário) | Local (operador/lead) |
| --- | --- | --- |
| 24 h | upload incompleto `incoming/` (`pending_upload`) removido (rotina horária; lifecycle 1d fallback) | — |
| 7 dias | `rejected/` áudio apagado, linha anonimizada, SHAs indexados | — |
| 30 dias | `quarantine/` → `rejected`/`quarantine_expired`, áudio apagado, anonimizado | — |
| fim efetivo + 90 dias (fim = `min(pilot_ended_at, pilot_started_at+90d)` ou `pilot_started_at+90d` se nulo) | **todo áudio** da nuvem apagado; usuários anônimos do Auth apagados; versões de `VOICE_UID_HMAC_SECRET` destruídas; lotes anonimizados; manifestos sanitizados e snapshots (índices/hashes) preservados | operador/lead roda `prune-local` (lê `config/pilot`/`--pilot-ended-at`): remove `.zip`/`.wav` locais quando `now >= fim+90d`, preservando metadados/índices; `export` após `fim+90d` omite áudio |
| fim efetivo + 2 anos | manifestos sanitizados, snapshots (`index`/`splits`/meta), tombstones/withdrawn, `batches`, `zip_hashes`/`clip_hashes`, `withdrawals`, `audit_log`, `rate_limits`, `uid_limits` removidos | operador/lead roda `prune-local` (ou `--all`, mesmo efeito): remove metadados/indexes/manifestos/hashes locais quando `now >= fim+2a` |
| DELETE do app antes do snapshot | imediato: áudio apagado + linha anonimizada (tombstone 2 anos) | remover o lote de export indicado se houver (`withdraw`/manual) |

**Quem apaga snapshots privados:** **nuvem** — a SA agendada `voice-pilot-fn` remove áudio em
fim+90d e metadados/snapshots/hashes em fim+2 anos (e `admin.py cleanup` é idempotente para
execução manual). **Local** — o operador/lead é responsável por rodar `admin.py prune-local` em
cada export/backup local até `fim+90d` (áudio) e `fim+2a` (metadados), usando `config/pilot` ou
`--pilot-ended-at`; `prune-local --all` não força prazos e `export` omite áudio após `fim+90d`. A reconciliação horária só apaga objeto órfão/divergente com **mais de 1 h**
(`updated` do GCS), preservando objetos recém-copiados na janela copy→transação do
`complete`/`moderate`; objetos esperados ausentes são apenas contados em `missing_objects`
(sem apagar o lote). **Exports/backups locais** — o responsável pelo piloto/operador (lead/owner,
via `admin.py prune-local` ou remoção manual) com os mesmos prazos: áudio até fim+90d,
metadados/hashes até fim+2 anos. Nada de áudio/export em git, PR, issue ou log; o `export` já
recusa diretório dentro do repositório. Backups/PITR/versionamento/soft delete de áudio não
existem no projeto; se algum backup for criado, segue os mesmos prazos.

## 7. Testes e validação

```bash
cd tools/voice-pilot-firebase
python3 -m unittest discover -s tests -p 'test_*.py' -v      # 41 testes offline, sem chaves
python3 -I -m unittest discover -s tests -p 'test_*.py'      # idem em modo isolado (-I)
scripts/test-emulator.sh                                     # rules no Emulator Suite (sem chaves)
```

- **Offline (stdlib, sem Firebase/segredo):** `test_validate.py` (porte do #104 + vetor golden
  fixo WAV/PCM/stats/VAD, zip bomb/traversal/symlink, tolerâncias, manifest exato do app),
  `test_core.py` (prepare/complete/delete, headers V4/`if-generation-match`/range, geração fixada,
  `412`/`sha_mismatch` retentável, duplicata por zip/clip, consent v4, IDs HMAC, rate limit UID/IP/
  teto global/convite/kill switch, minimização sem IDs crus/device/accepted_at), `test_retention.py`
  (24h/7d/30d/90d/2a com relógio injetado, auto-fim 180d, Auth/HMAC `uid:` em +90d, reconciliação
  de órfãos/URL tardia, contadores/tombstones), `test_admin.py` (moderação, snapshot sanitizado/
  imutável, export com SHA256SUMS fora do repo, withdraw pós-snapshot e snapshots futuros,
  prune-local 90d/2 anos).
- **CI:** `.github/workflows/voice-pilot-backend.yml` roda `python3 -I -m unittest discover -s
  tests -p 'test_*.py'` e checagem de sintaxe dos scripts a cada PR/push que toque
  `tools/voice-pilot-firebase/**` (sem chaves/rede; o Emulator Suite de regras segue manual via
  `scripts/test-emulator.sh`).
- **Emulator Suite (regras):** `tests/emulator/check_rules.py` confirma que cliente anônimo
  autenticado do Auth emulator e requisição sem token recebem negação ao ler/escrever Firestore
  e ao subir/ler Storage. **Justificativa:** o emulador de Functions não prova o enforcement de
  App Check e o emulador de Storage não assina URL V4 com IAM real; a lógica é coberta por
  contrato/adapter fakes offline e esses dois pontos só são provados no **smoke real** (debug
  token em debug/emulador e build da faixa interna na Play com Play Integrity), após o deploy.
  (Ferramentas: `firebase-tools@13.35.1` com JDK 17; versões atuais do CLI exigem JDK 25.)
- **Smoke real (pendente de deploy):** build debug com debug App Check token → upload/complete/
  delete; build de faixa interna (Play Integrity/`PLAY_RECOGNIZED`) → upload real no A32;
  `admin.py queue/play/approve/snapshot/export/withdraw/prune-local`; simular fim/auto-fim em
  projeto de teste e rodar `admin.py cleanup`/Scheduler conferindo prazos e `verify.sh`.

## 8. Segurança e limites

- **Rules:** Firestore/Storage negam todo acesso direto do cliente; upload só via URL V4 assinada
  emitida por `prepareContribution` (App Check enforced) e validada em `completeContribution`.
- **Segredos:** Secret Manager + ADC/Keychain/1Password fora do repo; `.env`/`.venv`/
  `__pycache__`/logs de emulador `.gitignore`ados. Nenhum segredo/chave/áudio no histórico.
- **Logs:** aplicação só com `event`/IDs técnicos/estado/código/contagens em bucket 1 dia;
  exclusões no `_Default` removem request logs do Cloud Run com `remoteIp` e logs do app; sem
  Data Access audit logs; Sentry continua sem áudio. Prazos internos do Google (ex.: audit logs
  administrativos 400 dias) estão em `PRIVACY_FACTS.md` §6 com fontes.
- **Pendências/fora deste branch:** smoke real com Play Integrity/faixa interna (release
  0.1.10/A32) **validado** em 31/12/2026, política v1.6 publicada no mesmo URL e Data Safety
  mantido por decisão do usuário (ADR 0036); fica `verificar` só o Scheduler `runRetention`
  observado em execução horária. Migração cloud e docs feitas na issue #129/ADR 0036. O PR #104 e o branch
  `openchamber/crowdsourcing-75-backend` permanecem apenas como referência histórica.
