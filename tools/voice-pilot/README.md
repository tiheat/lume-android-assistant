# Backend/ingestão do piloto de voz "oi, lume" (ADR 0035 — PR B)

Ferramentas locais, só **Python 3 stdlib**, para receber, validar, moderar e congelar
contribuições de voz do piloto opt-in da wake word "oi, lume". A especificação é o [ADR 0035 — PR #103](https://github.com/tiheat/lume-android-assistant/pull/103)
(`docs/decisions/0035-crowdsourcing-voz-oi-lume.md`, §§7–11, 13). Este diretório não altera o app,
o Home Assistant nem o NPM e não expõe nenhum endpoint: é código + README.

**Nada de áudio, transcrição, token ou dado de testador entra no git.** Todo dado vivo fica em
`$LUME_VOICE_DATA`, fora do repositório (o código recusa um caminho dentro do repo). O padrão no
Mac é `~/.cache/lume-voice-pilot`; no servidor, use `/share/lume-voice-pilot`.

## Arquivos

| Arquivo | Papel |
| --- | --- |
| `server.py` | HTTP interno: `POST /v1/voice-contributions`, `DELETE /v1/voice-contributions/{batch_id}`, `GET /healthz` |
| `validate.py` | Validação fechada de ZIP, `manifest.json`, WAV PCM16 16 kHz mono, hashes, níveis/duração/VAD e tolerâncias |
| `ingest.py` | Quarentena → validação estrutural/dedupe → fila de moderação; ASR local opcional; `approve`/`reject` com motivo |
| `snapshot.py` | Snapshot imutável/versionado com splits por contribuidor inteiro e held-out `val`+`test` ≥ 2 contribuidores |
| `cleanup.py` | Retenção automatizada: incoming >24h, rejected >7d, tombstones >2 anos e áudio approved/snapshot >90d após o fim do piloto |
| `storage.py` | Layout `$LUME_VOICE_DATA`, SQLite sem IP, escrita atômica, tombstone, anonimização no delete e exclusão por token (só hash) |
| `tests/` | `unittest` com WAVs sintéticos gerados em teste (nenhuma voz real/privada) |

## Layout privado (`$LUME_VOICE_DATA`)

```text
$LUME_VOICE_DATA/                  # 0700, fora do git
├── incoming/                      # upload em andamento: <uuid>.zip.part (0600)
├── quarantine/                    # recebido/validado aguardando moderação: <storage_uuid>.zip
├── approved/                      # moderado aprovado: <storage_uuid>.zip
├── rejected/                      # rejeitado (estrutura/moderação): <storage_uuid>.zip (retenção curta)
├── deleted/                       # tombstones JSON: <batch_id>.json (sem áudio, sem token)
├── manifests/                     # manifestos técnicos pseudonimizados (0600) após limpeza de áudio
├── snapshots/<snapshot_id>/       # imutável (chmod 0555/0444): snapshot.json, index.json,
│                                  # splits.json, SHA256SUMS, batches/<batch_id>.zip
│                                  # (90d pós-piloto: batches/*.zip removidos; 2 anos: diretório removido)
├── index.sqlite                   # metadados técnicos, hashes, estados, moderação, ASR flags
└── split.key                      # 32 bytes aleatórios (0600) para HMAC do contributor_id
```

- Arquivos e diretórios são criados com `0600`/`0700`. O ZIP em `quarantine/` tem nome próprio do
  servidor (`uuid4`); o `batch_id` do aparelho fica só no manifesto/banco.
- `index.sqlite`: `batches` (estado, motivo, hashes, `snapshot_id`, `delete_token_hash`),
  `clips` (métricas e SHA-256 do PCM16 dos clipes, como no app), `deleted_clip_hashes`
  (dedupe pós-exclusão) e `snapshots`. **Não existe coluna de IP**; o IP só vive em memória no
  rate limit do processo.
- `delete_token` tem 256 bits aleatórios, aparece **uma única vez** na resposta `201` e só fica
  gravado como SHA-256. Token, corpo, áudio, transcrição e cabeçalhos não vão para logs.
- **Retenção efetiva (`cleanup.py`, rodar diariamente via cron/systemd):**

  | Dado | Prazo | O que a limpeza faz |
  | --- | --- | --- |
  | `incoming/` órfão | > 24 h | remove o `.part`/arquivo sem vínculo |
  | `rejected/` áudio | > 7 dias | remove o ZIP, copia os SHAs dos clipes/manifesto para `deleted_clip_hashes`, **remove as linhas de `clips`** e anonimiza a linha (`install_id=''`, `session_id=''`, `device_model=NULL`, `android_api=NULL`); mantém `batch_id`, `state='rejected'`, `reason`, hashes, timestamps, `consent_version`/`consent_license` |
  | `quarantine/` sem moderação | > 30 dias | marca `state='rejected'`, `reason='quarantine_expired'`, remove o ZIP/áudio, copia SHAs para `deleted_clip_hashes`, remove `clips` e anonimiza a linha (`install_id`/`session_id` vazios, `device_model`/`android_api` NULL), mantendo `batch_id`/hashes/timestamps/consentimento |
  | áudio de `approved/` + `snapshots/<versão>/batches/` | > 90 dias após `pilot_ended_at` | remove ZIP/áudio; salva manifest sanitizado em `manifests/<batch_id>.json`; anonimiza no SQLite as linhas `approved` (`install_id=''`, `session_id=''`, `device_model=NULL`, `android_api=NULL`), mantendo `batch_id`, hashes, timestamps, `consent_version`/`consent_license`, `snapshot_id` e estado; metadados imutáveis do snapshot (`snapshot.json`, `index.json`, `splits.json`, `SHA256SUMS`) ficam intactos |
  | qualquer áudio ainda em `quarantine/` ou `rejected/` | > 90 dias após `pilot_ended_at` | remove o ZIP, copia SHAs para `deleted_clip_hashes`, remove `clips`, marca quarentena como `rejected`/`quarantine_expired` e anonimiza **todas** as linhas `state <> 'deleted'` (`approved`, `rejected`, `quarantine_expired`), mantendo `batch_id`, hashes, timestamps, `consent_version`/`consent_license`, `snapshot_id`, estado e motivo |
  | manifestos sanitizados, diretórios de snapshot (metadados/índices), tabelas `snapshots` e hashes de `approved`/`rejected`/`quarantine` | > 2 anos após `pilot_ended_at` | remove `manifests/*`, remove os diretórios em `snapshots/`, limpa `snapshots`, `clips` e `batches` não `deleted` (tombstones expiram pelo prazo próprio de 2 anos desde a exclusão) |
  | tombstones (`deleted/*.json`) | > 2 anos desde a exclusão | remove JSON, `deleted_clip_hashes` e a linha `deleted` de `batches` (as linhas de `clips` já saíram no próprio `DELETE`) |
  | backups privados | mesmos prazos | backups/rotação seguem a mesma retenção: áudio expurgado/rotacionado em até 90 dias após o fim do piloto e metadados em até 2 anos; não manter áudio além disso |

  A limpeza de 90 dias usa `--pilot-ended-at` ou `LUME_VOICE_PILOT_ENDED_AT` (data
  `AAAA-MM-DD`/ISO UTC). Sem essa data, `approved`/snapshots/quarantine não são tocados por prazo
  pós-piloto (mas incoming/rejected/quarentena de 30d/tombstones continuam valendo). O prazo de
  2 anos é calendário (`pilot_ended_at + 2 anos`). O `SHA256SUMS` continua com os hashes originais;
  após a purga de 90d, a ausência dos `batches/*.zip` referenciados é esperada. Gere o snapshot
  antes dos 90 dias: lote `approved` sem snapshot cujo áudio já foi apagado não pode virar snapshot
  depois.
  - **Manifesto sanitizado:** `manifests/<batch_id>.json` (0600) é um manifesto técnico
    pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização, IP): remove
    `install_id`, `session_id`, `device` (`model`/`android_api`) e `consent.accepted_at`
    (e `consent.raw_audio`); mantém `schema_version`, `batch_id`, `consent.version`,
    `consent.license`, `app`, `wake_model`, `capture`, `clips`/`ambient` com métricas/hashes.
  - **Snapshots:** `index.json` não guarda `session_id`, `device` nem `consent.accepted_at`
    (consent só `version`/`license`); usa `session_key = HMAC-SHA256(split_key, 'session:'+session_id)`
    e `contributor_id = HMAC-SHA256(split_key, install_id)`, mantendo `batch_id`, `split`,
    `received_at`, `app`, `wake_model`, `capture`, `zip.sha256/size` e clipes/ambiente
    (métricas/hashes, sem áudio). `splits.json` também usa `session_keys`.
  - Faça backup privado do diretório (incluindo `split.key`) fora do git e aplique **a mesma
    retenção aos backups** (sem áudio após 90d pós-piloto; metadados/hashes em até 2 anos);
    snapshots/manifestos ficam em mídia/local privado. O modelo treinado é privado e mantido
    separado, fora do repo.
- Exclusão por lote (`DELETE`) remove o ZIP (áudio + manifesto) de qualquer diretório de estado,
  apaga o corpo de duplicatas, grava tombstone em `deleted/<batch_id>.json` com `batch_id`,
  `zip_sha256`, hashes dos clipes e horários, e **anonimiza/limpa** na linha de `batches`:
  `install_id=''`, `session_id=''`, `device_model=NULL`, `android_api=NULL`; as linhas de `clips`
  do lote são removidas após copiar os SHAs para `deleted_clip_hashes`. Permanecem
  `batch_id`, `delete_token_hash`, `zip_sha256`/hashes em `deleted_clip_hashes`,
  `received_at`/`deleted_at` e estado `deleted` (dedupe/bloqueio de reenvio até o tombstone
  expirar em 2 anos). Depois que o lote entra em um snapshot, o `DELETE` responde
  `409 SNAPSHOTTED` (não há "desaprendizado" de snapshot/modelo já treinado).

## HTTP interno (`server.py`)

```bash
export LUME_VOICE_DATA="$HOME/.cache/lume-voice-pilot"   # fora do repo
python3 -I tools/voice-pilot/server.py                    # 127.0.0.1:8080 por padrão
```

Variáveis de ambiente (segredos nunca em arquivo do git; use `EnvironmentFile`/secret do
container fora do repo):

| Variável | Padrão | Efeito |
| --- | --- | --- |
| `LUME_VOICE_DATA` | `~/.cache/lume-voice-pilot` | diretório privado acima |
| `LUME_VOICE_HOST` / `LUME_VOICE_PORT` | `127.0.0.1` / `8080` | bind interno (atrás do NPM; não expor direto) |
| `LUME_VOICE_INVITE` | vazio (desligado) | se definido, exige `X-Pilot-Invite` igual (comparação em tempo constante); não logar |
| `LUME_VOICE_GLOBAL_CAP` | `200` | teto de lotes ativos (`state IN ('quarantine','approved')`); `rejected`/`deleted` não contam; acima disso `503 UNAVAILABLE` |
| `LUME_VOICE_INSTALL_DAY_LIMIT` | `10` | envios aceitos por `install_id` em 24 h (janela em memória) |
| `LUME_VOICE_IP_HOUR_LIMIT` / `LUME_VOICE_IP_DAY_LIMIT` | `20` / `100` | envios aceitos por IP efetivo em 1 h / 24 h (memória, sem persistir IP) |
| `LUME_VOICE_TRUSTED_PROXIES` | vazio (não confiar) | IPs/CIDRs do NPM/proxy separados por vírgula/espaço; só nesses sockets o `X-Forwarded-For` é lido (cliente real = primeiro IP não confiável da direita; forjados à esquerda ignorados) |
| `LUME_VOICE_TRUST_PROXY` | `0` | atalho `1/true` para confiar em qualquer socket como proxy (só usar com o serviço inalcançável fora do proxy; prefira `LUME_VOICE_TRUSTED_PROXIES`) |

Sem proxy confiável configurado, `X-Forwarded-For` é **ignorado** e o rate limit usa o IP do
socket (atrás do NPM todos compartilham o IP do container do proxy). Para separar testadores
reais no NPM, configure no host do backend:

```nginx
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
# e no serviço: LUME_VOICE_TRUSTED_PROXIES=<IP-do-container-NPM> ou <CIDR-da-rede-docker>
```

O `RateLimiter` mantém só janelas em memória, sem IP em disco; chaves (>24 h) são expiradas e
varridas periodicamente (`sweep_interval`/`sweep()`), evitando crescimento indefinido. O IP é
pré-checado antes de ler/parsear o corpo de até 8 MB: sem `X-Delete-Token` (requisição nova) um
IP bloqueado recebe `429` na hora; com `X-Delete-Token` bem-formado, o IP bloqueado só segue para
o parse se o hash pertencer a algum lote existente (retry ativo devolve `200`; `rejected`/`deleted`
devolve `409 DUPLICATE`), e token desconhecido recebe `429` antes do corpo. Se `receive_batch`
falhar (`DUPLICATE`/teto global/erro), a reserva feita é liberada (`RateLimiter.release`).

No app, a URL base desse endpoint é configurável no build por
`-PvoiceContributionUrl=https://voz.exemplo.interno` ou pela variável de ambiente
`VOICE_CONTRIBUTION_URL` (`BuildConfig.VOICE_CONTRIBUTION_URL`; vazia = recurso de contribuição
desligado). O app acrescenta `/v1/voice-contributions` à base e usa HTTPS em release. O convite
opcional do piloto é configurado no build por `-PvoiceContributionInvite=...` ou
`VOICE_CONTRIBUTION_INVITE` (`BuildConfig.VOICE_CONTRIBUTION_INVITE`; já implementado no app HEAD
e577e8d — que também sanitiza `device.model`; o app envia `X-Pilot-Invite` só quando não vazio).
No servidor o convite continua
**desligado por padrão**: só é exigido se `LUME_VOICE_INVITE` estiver definido; nesse caso o
header precisa bater (ausente/errado → `403 INVITE_REQUIRED`), e sem `LUME_VOICE_INVITE` qualquer
header de convite é ignorado.

Contrato:

- `GET /healthz` → `200 {"status":"ok"}`; sem detalhes internos.
- `POST /v1/voice-contributions` — corpo ZIP bruto, `Content-Type: application/zip`,
  `Content-Length` obrigatório e ≤ **8 MiB** (sem `Transfer-Encoding: chunked`). Header opcional
  `X-Delete-Token` (`32`–`128` chars `[A-Za-z0-9_-]`): **ausente → o servidor gera um token
  aleatório**; **presente válido → usa/ecoa o valor do header**; **presente inválido → `400
  BAD_REQUEST`** (não gera token nesse caso).
  Fluxo: convite (se configurado) → validação de `X-Delete-Token` → leitura limitada ao
  `Content-Length` → validação estrutural síncrona do ZIP/manifesto (limites/entradas/sem
  traversal/symlink/zip bomb, schema/enums/UUIDs/consentimento e sintaxe dos hashes; **não**
  decodifica WAV nem recalcula áudio) → retentativa idempotente → dedupe → reserva de rate limit
  pelo IP efetivo → escrita atômica em `incoming/<uuid>.zip.part` (fsync) → transação SQLite +
  `rename` para `quarantine/<uuid>.zip` → `201`.
  Resposta `201 {"batch_id":"<batch_id do manifesto>","delete_token":"<eco do X-Delete-Token ou token aleatório>"}`.
  `delete_token_hash` guarda só o SHA-256 (do header ou do token gerado). O `201` é só o recibo de
  recebimento em quarentena; a validação de áudio/hashes dos WAVs (cabeçalho, SHA-256 contra o
  manifesto, duração/níveis/VAD/clipping) acontece no `ingest.py` e rejeita o lote com
  `state=rejected` e reason `bad_audio:*`/`bad_zip:*`/`bad_manifest:*` (não há resposta HTTP
  `BAD_AUDIO` no POST; o motivo fica na fila/estado assíncrono). Erros síncronos são JSON curto
  `{"error":"CODIGO"}`: `400 BAD_ZIP|BAD_MANIFEST|BAD_REQUEST|CONSENT_VERSION`,
  `403 INVITE_REQUIRED`, `409 DUPLICATE`, `411 LENGTH_REQUIRED`, `413 TOO_LARGE`,
  `415 UNSUPPORTED_MEDIA_TYPE`, `429 RATE_LIMITED`, `503 UNAVAILABLE`.
  **Idempotência:** retentativa do MESMO `batch_id` + ZIP + clipes com `X-Delete-Token` cujo
  SHA-256 bate com o `delete_token_hash` gravado devolve `200 {"batch_id","delete_token":<header>}`
  sem novo arquivo nem consumo de rate limit, **somente** enquanto o lote está em
  `quarantine` ou `approved` (perda de resposta do app). Retry de lote `rejected` ou `deleted`,
  ou token ausente/divergente, devolve `409 DUPLICATE`.
- `DELETE /v1/voice-contributions/{batch_id}` com `Authorization: Bearer <delete_token>`:
  `204` apaga o ZIP/tombstone; `409 {"error":"SNAPSHOTTED"}` após snapshot; `403 FORBIDDEN` token
  inválido; `404 NOT_FOUND`. Idempotente com o mesmo token enquanto não houver snapshot.
- Sem CORS (nenhum `Access-Control-*`), sem cookies, sem redirect, sem endpoint de leitura,
  sem `Server`, sem stack trace; `Cache-Control: no-store` e `X-Content-Type-Options: nosniff`
  em todas as respostas; conexão é fechada após cada resposta. O log de acesso tem só
  `MÉTODO rota-template status` (sem IP, headers, corpo, token ou áudio). TLS termina no NPM
  (wildcard existente) e o serviço só deve escutar na rede interna dos containers.

Exemplos (substitua host/token; nada real no git):

```bash
curl -fsS https://voz.exemplo.interno/healthz

# POST do ZIP gerado pelo app (batch.zip é privado; não versionar)
# X-Delete-Token é opcional: o app pode gerar o token e perdê-lo só na resposta (retry 200);
# sem ele o servidor gera um token aleatório como antes (curl).
curl -fsS -X POST https://voz.exemplo.interno/v1/voice-contributions \
  -H 'Content-Type: application/zip' \
  -H 'X-Pilot-Invite: <convite-se-distribuido>' \
  -H 'X-Delete-Token: <token-aleatorio-32-a-128-chars-A-Za-z0-9_->' \
  --data-binary @batch.zip
# 201 {"batch_id":"f47ac10b-58cc-4372-a567-0e02b2c3d479","delete_token":"<eco do header ou gerado>"}
# retry do mesmo ZIP/header após perda da resposta: 200 com o mesmo {"batch_id","delete_token"}

# Exclusão antes do snapshot
curl -fsS -X DELETE https://voz.exemplo.interno/v1/voice-contributions/f47ac10b-58cc-4372-a567-0e02b2c3d479 \
  -H 'Authorization: Bearer <delete_token>'
```

## Manifesto, ZIP e validação (`validate.py`)

Limites do lote (contrato §7/§9): ZIP ≤ 8 MiB, ≤ **12 entradas**, ≤ **40 MiB descompactado**,
razão de compressão ≤ **50:1** por entrada e no total, ZIP sem senha/criptografia, somente
`ZIP_STORED`/`ZIP_DEFLATED`, sem symlink/arquivo especial, sem diretório, sem caminho absoluto,
`\`, `..`, `.` ou NUL. Conteúdo esperado **exatamente**: `manifest.json` + `clips/<id>.wav` dos
10 clipes fixos (e `clips/ambient.wav` se `ambient` não for `null`). Manifesto ≤ 64 KiB, UTF-8,
JSON sem chaves duplicadas, sem `NaN`/`Infinity`, **sem campos extras**. O `manifest.json` é um
**manifesto técnico pseudonimizado, sem dados pessoais diretos (nome, e-mail, conta, localização,
IP)**; os UUIDs aleatórios e campos técnicos são os únicos identificadores e o IP nunca entra no
arquivo.

`manifest.json` (schema fechado, versão 1):

```json
{
  "schema_version": 1,
  "batch_id": "<uuid-v4>",
  "session_id": "<uuid-v4>",
  "install_id": "<uuid-v4>",
  "consent": {
    "version": "piloto-2026-12-26-v1",
    "license": "CC0-1.0",
    "raw_audio": "private",
    "accepted_at": "2026-12-26T18:00:00Z"
  },
  "app": { "version_name": "0.1.7", "version_code": 107 },
  "wake_model": { "name": "oi_lume_v3", "sha256": "<sha256-hex-64>" },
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
      "duration_ms": 700,
      "peak_dbfs": -11.2,
      "rms_dbfs": -17.9,
      "clipped_ratio": 0.0,
      "vad_speech_ms": 500,
      "sha256": "<sha256 do PCM16 (sem RIFF); o servidor aceita também o hash do WAV inteiro>"
    }
  ],
  "ambient": null
}
```

IDs/ordem/enums fixos (o app precisa usar exatamente estes nomes; `ambient` é o campo
**top-level**, `null` ou o mesmo objeto de clipe com `id`/`kind`/`phrase_id`/`condition`
`"ambient"`, arquivo `clips/ambient.wav`):

| Ordem | `id` | `kind` | `phrase_id` | `condition` | condição/duração |
| --- | --- | --- | --- | --- | --- |
| 1 | `p1_near` | `positive` | `oi_lume` | `near` | perto, 0,3–5,0 s |
| 2 | `p2_near` | `positive` | `oi_lume` | `near` | perto, 0,3–5,0 s |
| 3 | `p3_near` | `positive` | `oi_lume` | `near` | perto, 0,3–5,0 s |
| 4 | `p4_meter` | `positive` | `oi_lume` | `one_meter` | ~1 m, 0,3–5,0 s |
| 5 | `p5_meter` | `positive` | `oi_lume` | `one_meter` | ~1 m, 0,3–5,0 s |
| 6 | `n1_lume` | `negative` | `lume` | `near` | 0,3–5,0 s |
| 7 | `n2_volume` | `negative` | `volume` | `near` | 0,3–5,0 s |
| 8 | `n3_luma` | `negative` | `oi_luma` | `near` | 0,3–5,0 s |
| 9 | `n4_tudobem` | `negative` | `oi_tudo_bem` | `near` | 0,3–5,0 s |
| 10 | `n5_ligaluz` | `negative` | `liga_a_luz` | `near` | 0,3–5,0 s |
| opcional | `ambient` | `ambient` | `ambient` | `ambient` | 2,5–3,5 s |

- Enums fechados: `consent.version` aceita só `piloto-2026-12-26-v1` (outro valor →
  `CONSENT_VERSION`); `consent.license` só `CC0-1.0`; `consent.raw_audio` só `private`;
  `capture` exatamente PCM16 16 kHz mono, `AudioRecord`, `kws_fanout`. UUIDs são UUID v4
  minúsculos canônicos; hashes são SHA-256 hex minúsculos; `accepted_at` é `AAAA-MM-DDTHH:MM:SSZ`.
  `device.model` (coluna/DB `device_model`) é sanitizado pelo app e o backend mantém a validação
  pela regex `^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,63}$` (inicia alfanumérico, até 64 chars; o app
  colapsa espaços/remove pontuação inicial e usa `unknown` se vazio); `app.version_name` ≤ 32;
  `wake_model` é o par fixo do piloto `oi_lume_v3` +
  `d54134d4b0667eb02ce2842b981059c737439cde251ae07d56b6a9bc71336706`.
- `ambient` pode ser `null`; quando presente, `clips` continua com exatamente os 10 clipes.
- Cada WAV: cabeçalho RIFF/WAVE mínimo de 44 bytes (`fmt ` PCM, 16 kHz, mono, 16-bit), sem chunks
  extras/bytes no fim, ≤ 1.500.000 bytes; o SHA-256 do clipe precisa bater com o manifesto. O app
  (`ContributionAnalyzer.kt`) calcula o SHA-256 sobre o **PCM16 sem o cabeçalho RIFF** e arredonda
  as métricas; o servidor replica o algoritmo: duração truncada em ms
  (`size*1000/16000`), clipping `|x| >= 32112`, `peak_dbfs`/`rms_dbfs` com 1 casa e
  `clipped_ratio` com 4 casas. O VAD de energia usa quadros de 20 ms (320 amostras),
  `frames = size/320`, piso no índice `int(frames*0.1)` da lista ordenada de dB,
  `threshold = min(max(piso+8, -55), pico-10)` com mínimo `-70`, conta quadros com
  `db >= threshold` **e** `db > -40 dBFS`, e retorna `speechFrames*20`. O hash do WAV inteiro
  também é aceito para compatibilidade, normalizado para o SHA do PCM no índice.
  Regras de qualidade do app: fala rejeita `peak <= -60` ou `rms <= -60` (silêncio), `peak < -40`
  ou `rms < -50` (muito baixo), clipping ≥ 1% e VAD < 200 ms (não há teto superior de VAD no
  app); ambiente exige 2,5–3,5 s, rejeita `rms <= -60 dBFS`, clipping ≥ 1% e fala predominante
  quando `vad_speech_ms*100 > duration_ms*80`. Tolerâncias contra o manifesto apenas para
  arredondamento: duração ±100 ms, pico/RMS ±1 dB, `clipped_ratio` ±0,0001 e VAD ±100 ms.
- Manifesto/hash/áudio inválidos em `ingest.py` viram `rejected` com motivo curto
  (`bad_zip:...`, `bad_manifest:...`, `bad_audio:...`, `duplicate_clip`). Duplicatas têm o corpo
  apagado imediatamente (só hashes ficam no índice).

## Operação (`ingest.py`, `snapshot.py` e `cleanup.py`)

```bash
export LUME_VOICE_DATA="$HOME/.cache/lume-voice-pilot"

# 1) valida o que está em quarentena e monta a fila de moderação (ASR desligado por padrão)
python3 -I tools/voice-pilot/ingest.py run
python3 -I tools/voice-pilot/ingest.py queue --json

# 2) revisão humana (sem áudio no terminal/log): aprovar ou rejeitar com motivo curto
python3 -I tools/voice-pilot/ingest.py approve <batch_id>
python3 -I tools/voice-pilot/ingest.py reject <batch_id> --reason moderation_third_party

# 3) congelar snapshot imutável (padrão snapshot-v1-AAAAMMDD; recusa sobrescrever)
python3 -I tools/voice-pilot/snapshot.py --version snapshot-v1-20261226

# 4) retenção diária (pilot-ended-at também pode vir de LUME_VOICE_PILOT_ENDED_AT)
python3 -I tools/voice-pilot/cleanup.py --pilot-ended-at 2026-12-31
```

`cleanup.py` imprime um JSON só com contagens (`incoming_removed`, `quarantine_rejected`,
`quarantine_audio_removed`, `rejected_removed`, `rejected_anonymized`, `tombstones_removed`,
`manifests_saved`, `manifests_removed`, `approved_audio_removed`, `snapshot_audio_removed`,
`post_pilot_quarantine_rejected`, `post_pilot_quarantine_audio_removed`,
`post_pilot_rejected_audio_removed`, `approved_metadata_anonymized`, `metadata_anonymized`,
`snapshot_metadata_removed`, `snapshots_db_removed`,
`metadata_batches_removed`, `metadata_clips_removed`, `metadata_clip_hashes_removed`,
`metadata_expired`, `post_pilot_purged`, datas de corte), sem IP, token, áudio ou nomes de arquivo.
`--now` existe apenas para
auditoria/testes. Sem `--pilot-ended-at`/`LUME_VOICE_PILOT_ENDED_AT` a fase pós-piloto é ignorada
com segurança; com data inválida o comando sai com erro sem apagar nada.

Agendamento diário (usuário do serviço, fora do repo):

```cron
# crontab -e  (03:17 UTC; log só de contagens, sem áudio/IP)
17 3 * * * LUME_VOICE_DATA=/share/lume-voice-pilot LUME_VOICE_PILOT_ENDED_AT=2026-12-31 /usr/bin/python3 -I /opt/lume-voice-pilot/tools/voice-pilot/cleanup.py >> /var/log/lume-voice-cleanup.log 2>&1
```

```ini
# /etc/systemd/system/lume-voice-cleanup.service
[Unit]
Description=Limpeza/retencao do piloto de voz oi, lume
[Service]
Type=oneshot
User=lume
EnvironmentFile=/etc/lume-voice-pilot.env   # LUME_VOICE_DATA e LUME_VOICE_PILOT_ENDED_AT
ExecStart=/usr/bin/python3 -I /opt/lume-voice-pilot/tools/voice-pilot/cleanup.py

# /etc/systemd/system/lume-voice-cleanup.timer
[Unit]
Description=Timer diario da limpeza do piloto de voz
[Timer]
OnCalendar=*-*-* 03:17:00 UTC
Persistent=true
RandomizedDelaySec=15m
[Install]
WantedBy=timers.target
```

- `run` drena `batches` em `quarantine` com `validated=0`: valida estrutura/hashes/métricas,
  aplica dedupe (ZIP, `batch_id` e cada WAV contra `clips`/`deleted_clip_hashes`), grava flags
  ASR e marca `validated=1` + `reason='awaiting_moderation'` (continua em `quarantine`). Rejeitados
  estruturais vão para `rejected/`; duplicatas não guardam corpo. Também limpa `incoming/*.part`
  com > 24 h. Pode rodar por cron/loop (uma execução por lote; é idempotente para o que já está
  validado).
- **ASR leve opcional** (desligado por padrão): `--asr-cmd /caminho/executavel` ou
  `LUME_VOICE_ASR_CMD` (use `--no-asr` para desligar). O executável local recebe um caminho WAV
  temporário `0600` como argumento, sem shell, sem nuvem, timeout 30 s; stdout é lido só para
  gerar `asr_flags` curtas (`*_negative_looks_positive`, `*_positive_missing_phrase`,
  `ambient_speech_suspected`, `asr_unavailable`...) e **nunca** é gravado no banco, em log ou em
  snapshot. É sinalizador para moderação humana, não veredito.
- `approve`/`reject` mudam o estado do lote validado e movem o ZIP para `approved/`/`rejected/`
  com `reason`; não permitem alterar lote já em snapshot. `queue` lista só
  `batch_id`, aparelho/API, datas, métricas dos clipes e flags ASR — sem áudio, token ou
  `install_id`.
- `snapshot.py` lê lotes `approved` ainda sem `snapshot_id`, exige ≥ **3 contribuidores**
  distintos (`install_id` via HMAC com `split.key`; `contributor_id` nunca é o `install_id` cru no
  índice) para ter treino + held-out, e atribui **contribuidores inteiros por hash** a
  `train`, `val` e `test`: todos os lotes/sessões/aparelhos do mesmo contribuidor ficam no mesmo
  split; `heldout = val + test` tem no mínimo 2 contribuidores inteiros (20% arredondado para
  cima, mínimo 2, sempre sobrando ≥1 em `train`). O snapshot copia os ZIPs aprovados verificados
  (hash/tamanho), grava índice técnico sem `install_id`, `session_id` cru, `device` ou
  `consent.accepted_at` (usa `contributor_id` e `session_key` HMAC; consent só `version`/`license`;
  clipes só com métricas/hashes), splits (`session_keys`), `snapshot.json` com tombstones
  excluídos e `SHA256SUMS`, fica somente leitura e registra `snapshot_id` nos lotes.
  Versão existente nunca é sobrescrita; correções viram versão nova e preservam a antiga.
  Lotes `deleted` (tombstones) e `quarantine`/`rejected` sempre ficam fora. Guarde `split.key`
  com o backup privado: perder a chave troca os `contributor_id`/`session_key` futuros.
- `LUME_VOICE_SPLIT_SECRET` (opcional, ambiente) substitui `split.key` via SHA-256 do segredo;
  prefira o arquivo aleatório persistente para manter os IDs estáveis.

## Como rodar os testes

Testes stdlib, só WAVs sintéticos gerados em teste (sem voz real/privada; diretórios temporários
fora do repo):

```bash
python3 -m unittest discover -s tools/voice-pilot/tests -v
```

Cobrem schema fechado/limites/zip bomb/symlink/traversal, qualidade e tolerâncias de áudio,
HTTP (limites, rate limit, convite opcional/header forjado, proxy confiável e XFF forjado, sem
CORS/Server, token só em hash, `X-Delete-Token` + retry idempotente 200/409, sem IP em disco),
limpeza/expiração de chaves do `RateLimiter` (pré-checagem de IP sem header e liberação de
reserva em falha), exclusão/tombstone com anonimização e remoção de `clips`, anonimização de
rejeitados (7d)/quarentena expirada (30d e 90d) com `clips=0`/hashes em `deleted_clip_hashes` e
retry `409`, dedupe/`global_cap` só com `quarantine`/`approved`, vetor golden fixo WAV PCM/métricas/VAD do app, ASR opcional sem
transcrição, fila/moderação, retry idempotente só em `quarantine`/`approved` (409 em
`rejected`/`deleted`), snapshots imutáveis com splits/held-out e metadados sanitizados
(`session_key`, sem `session_id`/`device`/`consent.accepted_at`) e a rotina `cleanup.py` (incoming/rejected/tombstones, quarentena de 30d, purga pós-piloto de 90d com
anonimização no SQLite/manifestos sanitizados e expiração de metadados/hashes em 2 anos).

## Deploy e checklist de privacidade (fora deste PR)

Só o código/README está aqui. O deploy fica para PR separado no `ha-addons`/infra: container ou
add-on Python stdlib com volume em `/share/lume-voice-pilot` (fora do git), `EnvironmentFile`
`0600` com `LUME_VOICE_DATA`/limites/convite/`LUME_VOICE_PILOT_ENDED_AT`, bind na rede interna
dos containers, host novo no NPM com TLS wildcard (sem Authelia, sem listagem, timeouts 10 s/30 s)
e ingresso externo por Tailscale/Cloudflare Tunnel/LAN conforme decisão do lead — **sem billing**.
Backup privado de `$LUME_VOICE_DATA` + `split.key`; nunca copiar áudio para o repo, Sentry, PR,
issue ou log. Modelo treinado (`v6e`) é privado e mantido fora do repo.

Checklist de privacidade/operação:

- [ ] **NPM:** desligar access log do host do backend ou configurar retenção curta (os logs do NPM
  podem conter IP/URL; não persistir IP no nosso serviço). Sem listagem, sem Authelia, só rotas de
  upload/delete/health, TLS wildcard e timeouts 10 s/30 s. Para rate limit por cliente real,
  encaminhar `X-Forwarded-For $proxy_add_x_forwarded_for` e configurar
  `LUME_VOICE_TRUSTED_PROXIES` com o IP/CIDR do NPM; sem isso o header é ignorado (usa o IP do
  proxy). Nunca usar `LUME_VOICE_TRUST_PROXY=1` com o serviço acessível fora do proxy.
- [ ] **App (já implementado no PR A, HEAD e577e8d):** verificar o build config opcional
  `VOICE_CONTRIBUTION_INVITE` (`-PvoiceContributionInvite`/env) que envia `X-Pilot-Invite`; o
  servidor só exige se `LUME_VOICE_INVITE` estiver definido (padrão desligado). O app já gera e
  envia `X-Delete-Token` (32–128 chars) para retry idempotente `200`; sem o header segue compatível
  (curl/token gerado no servidor). Nada pendente de implementação no app.
- [ ] **Retenção ativa (obrigatória no deploy):** o serviço não agenda limpeza sozinho; instalar o
  cron ou systemd timer diário acima com `LUME_VOICE_PILOT_ENDED_AT` e monitorar o JSON de saída;
  prazos: `incoming/` 24 h; `rejected/` 7 dias; `quarantine/` sem moderação 30 dias; áudio de
  `approved/` e snapshots (e qualquer áudio em quarentena) 90 dias após o fim do piloto;
  manifestos sanitizados, diretórios/metadados de snapshot e hashes 2 anos após o fim do piloto;
  tombstones 2 anos desde a exclusão. **Backups privados seguem a mesma retenção** (áudio
  expurgado/rotacionado em até 90 dias pós-piloto; metadados em até 2 anos; nunca áudio além disso).
- [ ] **Ingresso externo:** Tailscale é o preferido (menos exposição). Se for Cloudflare Tunnel,
  registrar Cloudflare como ingresso/terceiro de rede e revisar seus logs/analytics (metadados de
  conexão/IP; o payload continua TLS ponta a ponta até o NPM). Nunca ativar billing/cartão.
- [ ] **Logs do servidor:** `server.py` só registra `MÉTODO rota-template status` (sem IP,
  headers, corpo, áudio, token, convite, `X-Forwarded-For` ou query); `cleanup.py` só imprime
  contagens; ASR local não grava transcrição. Conferir `docker logs`/journald com rotação curta e
  sem acesso amplo.
- [ ] **Dados/snapshots:** `$LUME_VOICE_DATA` 0700/0600, backup privado criptografado, snapshots e
  manifests fora do git/PR/issues/Sentry. Após o fim do piloto + 90 dias, `cleanup.py` apaga áudio
  de `approved/` e `snapshots/.../batches/` e mantém apenas índices, manifestos (`manifests/`),
  hashes e metadados imutáveis dos snapshots (`snapshot.json`/`index.json`/`splits.json`/
  `SHA256SUMS`); o modelo privado é mantido privado (não publicar sem decisão explícita).
