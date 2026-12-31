#!/usr/bin/env bash
# Deploy/configuração do backend Firebase do piloto de voz "oi, lume" (#75, ADR 0035).
#
# Requer: gcloud autenticado com permissão de Owner/Editor no projeto (ou permissões
# equivalentes), firebase CLI, python3 e um projeto Firebase Blaze com faturamento.
# Nunca imprime segredos; credenciais ficam fora do repositório (ADC/gcloud auth).
#
# Uso:
#   PROJECT_ID=lume-voice-pilot BILLING_ACCOUNT_ID=0123-4567-89AB \
#     [VOICE_INVITE='convite'] [BUDGET_AMOUNT_USD=5] scripts/deploy.sh
#
# Passos: APIs -> Firestore (us-east1, PITR off) -> bucket dedicado
# (us-east1, soft delete 0, PAP enforced, uniform, sem versionamento,
# lifecycle incoming 1d/rejected 7d) -> segredos Secret Manager -> IAM ->
# TTL Firestore -> logs (bucket app 1 dia + exclusões no sink _Default) ->
# budget alert US$ 5 -> build/deploy das Functions/Rules pelo firebase deploy.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${BASE_DIR}"

: "${PROJECT_ID:?defina PROJECT_ID do projeto Firebase dedicado do piloto}"
REGION="${REGION:-us-east1}"
BUCKET="${VOICE_BUCKET:-${PROJECT_ID}-voice-pilot-audio-use1}"
BUDGET_AMOUNT_USD="${BUDGET_AMOUNT_USD:-5}"
LOG_BUCKET="${LOG_BUCKET:-voice-pilot-app-logs}"
LOG_SINK="${LOG_SINK:-voice-pilot-app-logs}"
EXCLUSION_REQUESTS="exclude-run-requests-remote-ip"
EXCLUSION_APP_LOGS="exclude-voice-pilot-app-logs"
FN_SA="voice-pilot-fn@${PROJECT_ID}.iam.gserviceaccount.com"
CONSENT_VERSION="piloto-2026-12-31-v4"

log() { printf '[deploy] %s\n' "$1"; }
gcloud_access_token() {
  if [[ -n "${CLOUDSDK_AUTH_ACCESS_TOKEN:-}" ]]; then
    printf '%s' "${CLOUDSDK_AUTH_ACCESS_TOKEN}"
  else
    gcloud auth print-access-token
  fi
}

# Descobre conta de faturamento se não informada.
BILLING_ACCOUNT_ID="${BILLING_ACCOUNT_ID:-}"
if [[ -z "${BILLING_ACCOUNT_ID}" ]]; then
  BILLING_ACCOUNT_ID="$(gcloud billing projects describe "${PROJECT_ID}" --format='value(billingAccountName)' 2>/dev/null | sed 's#^billingAccounts/##' || true)"
fi

log "projeto=${PROJECT_ID} região=${REGION} bucket=${BUCKET}"

export CLOUDSDK_CORE_PROJECT="${PROJECT_ID}"

# 1) APIs
log "habilitando APIs"
gcloud services enable \
  firebase.googleapis.com identitytoolkit.googleapis.com cloudbilling.googleapis.com \
  firestore.googleapis.com storage.googleapis.com \
  cloudfunctions.googleapis.com run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com eventarc.googleapis.com cloudscheduler.googleapis.com \
  secretmanager.googleapis.com iamcredentials.googleapis.com \
  firebaseappcheck.googleapis.com playintegrity.googleapis.com \
  logging.googleapis.com monitoring.googleapis.com \
  billingbudgets.googleapis.com pubsub.googleapis.com \
  --project="${PROJECT_ID}" >/dev/null

# 2) Firestore Native em us-east1 + PITR desligado
if ! gcloud firestore databases describe --project="${PROJECT_ID}" --database='(default)' >/dev/null 2>&1; then
  log "criando Firestore Native em ${REGION}"
  gcloud firestore databases create --project="${PROJECT_ID}" --location="${REGION}" --type=firestore-native --database='(default)' >/dev/null
else
  log "Firestore já existe (localização imutável; confirme ${REGION} no verify.sh)"
fi
log "desligando PITR/backups do Firestore"
gcloud firestore databases update --project="${PROJECT_ID}" --database='(default)' --no-enable-pitr >/dev/null || \
  log "AVISO: não foi possível desligar PITR automaticamente; confira no console (deve ficar off)"

# 3) Bucket privado dedicado: soft delete 0, sem versionamento, PAP enforced, uniform access
if ! gcloud storage buckets describe "gs://${BUCKET}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  log "criando bucket dedicado gs://${BUCKET} em ${REGION}"
  gcloud storage buckets create "gs://${BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" \
    --uniform-bucket-level-access --public-access-prevention --soft-delete-duration=0s >/dev/null
fi
log "endurecendo bucket (soft delete 0, PAP, uniform access, sem versionamento)"
gcloud storage buckets update "gs://${BUCKET}" --project="${PROJECT_ID}" \
  --uniform-bucket-level-access --public-access-prevention \
  --soft-delete-duration=0s --no-versioning >/dev/null
gcloud storage buckets update "gs://${BUCKET}" --project="${PROJECT_ID}" \
  --lifecycle-file="${BASE_DIR}/lifecycle.json" >/dev/null
# sem CORS amplo: não aplicar cors-file; acesso só por Admin/URL V4 assinada.
# Uniform access não usa ACL por objeto; garantir que não haja ACL pública:
gcloud storage buckets update "gs://${BUCKET}" --project="${PROJECT_ID}" --clear-cors >/dev/null 2>&1 || true

# 4) Segredos (Secret Manager; nunca ecoados). Não rotaciona HMAC existente sem pedir.
ensure_secret() {
  local name="$1"
  if ! gcloud secrets describe "${name}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud secrets create "${name}" --project="${PROJECT_ID}" --replication-policy=automatic >/dev/null
    echo "created"
  else
    echo "exists"
  fi
}
ensure_secret_version_stdin() {
  local name="$1"
  gcloud secrets versions add "${name}" --project="${PROJECT_ID}" --data-file=- >/dev/null
}
invite_sha256() {
  python3 -c 'import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest(), end="")' "$1"
}

if [[ "$(ensure_secret VOICE_UID_HMAC_SECRET)" == "created" ]]; then
  log "gerando VOICE_UID_HMAC_SECRET (32 bytes aleatórios)"
  python3 -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(48)).decode())' | ensure_secret_version_stdin VOICE_UID_HMAC_SECRET
fi
if [[ "$(ensure_secret VOICE_HMAC_SECRET)" == "created" ]]; then
  log "gerando VOICE_HMAC_SECRET (32 bytes aleatórios)"
  python3 -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(48)).decode())' | ensure_secret_version_stdin VOICE_HMAC_SECRET
fi
invite_secret_state="$(ensure_secret VOICE_INVITE_SHA256)"
if [[ "${invite_secret_state}" == "created" ]]; then
  if [[ -n "${VOICE_INVITE:-}" ]]; then
    log "gravando hash SHA-256 do convite informado"
    invite_sha256 "${VOICE_INVITE}" | ensure_secret_version_stdin VOICE_INVITE_SHA256
  else
    log "gravando hash placeholder (convite desligado; defina VOICE_INVITE e rotacione o segredo se for exigir convite)"
    python3 -c 'import hashlib,secrets; print(hashlib.sha256(secrets.token_hex(24).encode()).hexdigest())' | tr -d '\n' | ensure_secret_version_stdin VOICE_INVITE_SHA256
  fi
elif [[ -n "${VOICE_INVITE:-}" ]]; then
  log "adicionando nova versão do hash do convite (VOICE_INVITE informado)"
  invite_sha256 "${VOICE_INVITE}" | ensure_secret_version_stdin VOICE_INVITE_SHA256
fi

# 5) Service account dedicada + IAM mínimo
if ! gcloud iam service-accounts describe "${FN_SA}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  log "criando service account voice-pilot-fn"
  gcloud iam service-accounts create voice-pilot-fn --project="${PROJECT_ID}" --display-name="Voice pilot functions" >/dev/null
fi
for role in roles/datastore.user roles/firebaseauth.admin; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member="serviceAccount:${FN_SA}" --role="${role}" --condition=None >/dev/null
done
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" --project="${PROJECT_ID}" \
  --member="serviceAccount:${FN_SA}" --role=roles/storage.objectAdmin >/dev/null
for secret in VOICE_UID_HMAC_SECRET VOICE_HMAC_SECRET VOICE_INVITE_SHA256; do
  gcloud secrets add-iam-policy-binding "${secret}" --project="${PROJECT_ID}" \
    --member="serviceAccount:${FN_SA}" --role=roles/secretmanager.secretAccessor >/dev/null
done
# destroy de versões (fim+90d) só no segredo HMAC do UID
gcloud secrets add-iam-policy-binding VOICE_UID_HMAC_SECRET --project="${PROJECT_ID}" \
  --member="serviceAccount:${FN_SA}" --role=roles/secretmanager.secretVersionManager >/dev/null
# assinar URLs V4 com a própria SA (sem chave JSON)
gcloud iam service-accounts add-iam-policy-binding "${FN_SA}" --project="${PROJECT_ID}" \
  --member="serviceAccount:${FN_SA}" --role=roles/iam.serviceAccountTokenCreator >/dev/null

# O deploy das Functions via firebase-tools@13.35.1 usa a SA default do Compute como runtime;
# ela precisa acessar Firestore/Auth e assinar (signBlob) como a SA dedicada (URL V4).
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --project="${PROJECT_ID}" --format='value(projectNumber)')"
if [[ -n "${PROJECT_NUMBER}" ]]; then
  COMPUTE_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
  for role in roles/datastore.user roles/firebaseauth.admin; do
    gcloud projects add-iam-policy-binding "${PROJECT_ID}" --project="${PROJECT_ID}" \
      --member="serviceAccount:${COMPUTE_SA}" --role="${role}" --condition=None >/dev/null
  done
  gcloud iam service-accounts add-iam-policy-binding "${FN_SA}" --project="${PROJECT_ID}" \
    --member="serviceAccount:${COMPUTE_SA}" --role=roles/iam.serviceAccountTokenCreator >/dev/null
fi

# 7) Logs: bucket de aplicação 1 dia + sink + exclusões no _Default (sem remoteIp)
APP_FILTER='resource.type="cloud_run_revision" AND resource.labels.service_name=~"^(prepareContribution|completeContribution|deleteContribution|runRetention)$" AND NOT logName:"run.googleapis.com%2Frequests"'
if ! gcloud logging buckets describe "${LOG_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" >/dev/null 2>&1; then
  log "criando bucket de logs ${LOG_BUCKET} (1 dia) em ${REGION}"
  gcloud logging buckets create "${LOG_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" \
    --retention-days=1 --description="Logs de aplicação do piloto de voz (1 dia)" >/dev/null
fi
if ! gcloud logging sinks describe "${LOG_SINK}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  log "criando sink ${LOG_SINK} para o bucket de 1 dia"
  writer="$(gcloud logging sinks create "${LOG_SINK}" \
    "logging.googleapis.com/projects/${PROJECT_ID}/locations/${REGION}/buckets/${LOG_BUCKET}" \
    --project="${PROJECT_ID}" --log-filter="${APP_FILTER}" --format='value(writerIdentity)')"
  if [[ -n "${writer}" ]]; then
    gcloud logging buckets add-iam-policy-binding "${LOG_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" \
      --member="${writer}" --role=roles/logging.bucketWriter >/dev/null 2>&1 || \
      gcloud projects add-iam-policy-binding "${PROJECT_ID}" --member="${writer}" --role=roles/logging.bucketWriter --condition=None >/dev/null 2>&1 || true
  fi
fi
sink_json="$(gcloud logging sinks describe _Default --project="${PROJECT_ID}" --format=json 2>/dev/null || echo '{}')"
if ! printf '%s' "${sink_json}" | grep -q "\"${EXCLUSION_REQUESTS}\""; then
  log "adicionando exclusão ${EXCLUSION_REQUESTS} no sink _Default (request logs do Cloud Run com remoteIp)"
  gcloud logging sinks update _Default --project="${PROJECT_ID}" \
    --add-exclusion="name=${EXCLUSION_REQUESTS},filter=logName:\"run.googleapis.com%2Frequests\"" >/dev/null
fi
if ! printf '%s' "${sink_json}" | grep -q "\"${EXCLUSION_APP_LOGS}\""; then
  log "adicionando exclusão ${EXCLUSION_APP_LOGS} no sink _Default (logs do app só no bucket de 1 dia)"
  gcloud logging sinks update _Default --project="${PROJECT_ID}" \
    --add-exclusion="name=${EXCLUSION_APP_LOGS},filter=${APP_FILTER}" >/dev/null
fi

# 8) Budget alert (US$ 5/mês; requer conta de faturamento; alerta NÃO corta gasto)
if [[ -n "${BILLING_ACCOUNT_ID}" ]]; then
  if ! gcloud billing budgets list --billing-account="${BILLING_ACCOUNT_ID}" --billing-project="${PROJECT_ID}" --format='value(displayName)' 2>/dev/null | grep -qx "lume-voice-pilot-${BUDGET_AMOUNT_USD}"; then
    log "criando budget alert ${BUDGET_AMOUNT_USD} (moeda da conta de faturamento) com avisos 50/90/100%"
    gcloud billing budgets create \
      --billing-account="${BILLING_ACCOUNT_ID}" \
      --display-name="lume-voice-pilot-${BUDGET_AMOUNT_USD}" \
      --budget-amount="${BUDGET_AMOUNT_USD}" \
      --calendar-period=month \
      --filter-projects="projects/${PROJECT_ID}" \
      --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 --billing-project="${PROJECT_ID}" --quiet >/dev/null || \
      log "AVISO: criação do budget falhou; crie o alerta de ${BUDGET_AMOUNT_USD} manualmente no console"
  fi
else
  log "AVISO: conta de faturamento não identificada (defina BILLING_ACCOUNT_ID); crie o budget alert de US$ ${BUDGET_AMOUNT_USD} no console"
fi

# 9) Config de build/runtime das Functions (arquivo local gitignored; sem segredo)
cat > functions/.env <<EOF
VOICE_STORAGE_BUCKET=${BUCKET}
VOICE_UID_SECRET_NAME=VOICE_UID_HMAC_SECRET
VOICE_SERVICE_ACCOUNT=${FN_SA}
EOF
chmod 600 functions/.env 2>/dev/null || true

# 10) Deploy de rules/índices/functions (Scheduler criado pelo on_schedule no deploy)
log "preparando venv local das Functions (gitignored; Python 3.12, runtime do deploy)"
PYTHON_BIN="${PYTHON_BIN:-}"
if [[ -z "${PYTHON_BIN}" ]]; then
  if command -v mise >/dev/null 2>&1; then
    p12="$(mise where python@3.12 2>/dev/null || true)"
    if [[ -n "${p12}" && -x "${p12}/bin/python" ]]; then
      PYTHON_BIN="${p12}/bin/python"
    fi
  fi
  if [[ -z "${PYTHON_BIN}" ]]; then
    PYTHON_BIN="$(command -v python3.12 2>/dev/null || command -v python3)"
  fi
fi
if [[ ! -x functions/venv/bin/python ]] || ! functions/venv/bin/python -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)' >/dev/null 2>&1; then
  rm -rf functions/venv
  "${PYTHON_BIN}" -m venv functions/venv
fi
functions/venv/bin/pip install -q --disable-pip-version-check -r functions/requirements.txt
log "garantindo bucket default do Firebase Storage (regras deny; sem dados do piloto)"
if ! curl -fsS -H "Authorization: Bearer $(gcloud_access_token)" \
  "https://firebasestorage.googleapis.com/v1alpha/projects/${PROJECT_ID}/defaultBucket" >/dev/null 2>&1; then
  curl -fsS -X POST -H "Authorization: Bearer $(gcloud_access_token)" \
    -H "Content-Type: application/json" \
    -d "{\"location\":\"${REGION}\"}" \
    "https://firebasestorage.googleapis.com/v1alpha/projects/${PROJECT_ID}/defaultBucket" >/dev/null && \
    log "bucket default do Firebase Storage criado em ${REGION}" || \
    log "AVISO: crie o Storage no Console (Get Started) antes do deploy de storage rules"
fi
DEFAULT_STORAGE_BUCKET="${PROJECT_ID}.firebasestorage.app"
if gcloud storage buckets describe "gs://${DEFAULT_STORAGE_BUCKET}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets update "gs://${DEFAULT_STORAGE_BUCKET}" --project="${PROJECT_ID}" \
    --uniform-bucket-level-access --public-access-prevention \
    --soft-delete-duration=0s --no-versioning >/dev/null 2>&1 || \
    log "AVISO: não foi possível endurecer o bucket default do Firebase Storage (${DEFAULT_STORAGE_BUCKET})"
fi

log "deploy Firebase (functions/rules; sem app Android)"
export VOICE_SERVICE_ACCOUNT="${FN_SA}"
export VOICE_STORAGE_BUCKET="${BUCKET}"
FB_TOOLS_VERSION="${FB_TOOLS_VERSION:-13.35.1}"
npx --yes "firebase-tools@${FB_TOOLS_VERSION}" deploy \
  --project "${PROJECT_ID}" \
  --only functions,firestore:rules,firestore:indexes,storage \
  --non-interactive --force

# 10b) TTL Firestore (rate_limits e uid_limits expiram via expire_at).
# Fica depois do deploy porque o firebase-tools trata os overrides de TTL como field overrides
# ausentes no firestore.indexes.json (com --force ele os remove; reaplicamos o TTL aqui).
log "configurando TTL Firestore (expire_at)"
gcloud firestore fields ttls update expire_at --collection-group=rate_limits --enable-ttl --project="${PROJECT_ID}" --database='(default)' --async >/dev/null 2>&1 || \
  log "AVISO: TTL rate_limits precisa ser habilitado no console (campo expire_at)"
gcloud firestore fields ttls update expire_at --collection-group=uid_limits --enable-ttl --project="${PROJECT_ID}" --database='(default)' --async >/dev/null 2>&1 || \
  log "AVISO: TTL uid_limits precisa ser habilitado no console (campo expire_at)"

# 11) Config inicial do piloto (enabled=false até validar smoke/convite)
log "inicializando config/pilot (enabled=false, pilot_started_at=${PILOT_STARTED_AT:-agora}, consent=${CONSENT_VERSION})"
python3 scripts/init_config.py --project "${PROJECT_ID}" --started-at "${PILOT_STARTED_AT:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}" || \
  log "AVISO: não foi possível inicializar config/pilot automaticamente; rode scripts/init_config.py"

log "concluído. Passo manual obrigatório: habilite Authentication > Sign-in method > Anonymous no Console Firebase (projeto ${PROJECT_ID}); o deploy.sh NÃO habilita esse provedor e sem ele signInAnonymously falha."
log "Depois rode scripts/verify.sh e admin.py config --enabled true quando o smoke estiver ok."
