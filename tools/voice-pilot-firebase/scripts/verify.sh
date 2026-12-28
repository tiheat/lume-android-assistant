#!/usr/bin/env bash
# Verifica a configuração de privacidade/infra do piloto (não imprime segredos).
# Uso: PROJECT_ID=... VOICE_BUCKET=... scripts/verify.sh
set -euo pipefail

: "${PROJECT_ID:?defina PROJECT_ID}"
REGION="${REGION:-southamerica-east1}"
BUCKET="${VOICE_BUCKET:-${PROJECT_ID}-voice-pilot-audio}"
LOG_BUCKET="${LOG_BUCKET:-voice-pilot-app-logs}"
FN_SA="voice-pilot-fn@${PROJECT_ID}.iam.gserviceaccount.com"
FAIL=0

check() { # nome, comando/condição já avaliada
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then
    printf 'OK   %s\n' "$name"
  else
    printf 'FALHA %s\n' "$name"
    FAIL=1
  fi
}

# Bucket: localização, soft delete 0, PAP enforced, uniform access, versionamento off
bucket_json="$(gcloud storage buckets describe "gs://${BUCKET}" --project="${PROJECT_ID}" --format=json 2>/dev/null || echo '{}')"
printf '%s' "${bucket_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
loc=d.get("location","").upper()
ok = loc in ("SOUTHAMERICA-EAST1","SOUTHAMERICA_EAST1")
sd=d.get("softDeletePolicy",{}).get("retentionDurationSeconds")
pap=d.get("publicAccessPrevention") or d.get("iamConfiguration",{}).get("publicAccessPrevention")
ver=d.get("versioning",{}).get("enabled",False)
uni=d.get("iamConfiguration",{}).get("uniformBucketLevelAccess",{}).get("enabled",False)
print("bucket location:",loc)
print("bucket soft_delete_seconds:",sd)
print("bucket public_access_prevention:",pap)
print("bucket versioning_enabled:",ver)
print("bucket uniform_bucket_level_access:",uni)
raise SystemExit(0 if (ok and str(sd)=="0" and pap=="enforced" and not ver and uni) else 1)
' || { echo "FALHA bucket (esperado location=${REGION}, softDelete=0, PAP=enforced, uniform=true, versioning=false)"; FAIL=1; }

# Firestore: localização e PITR
fs_json="$(gcloud firestore databases describe --project="${PROJECT_ID}" --database=default --format=json 2>/dev/null || echo '{}')"
printf '%s' "${fs_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
loc=d.get("locationId","")
pitr=d.get("pointInTimeRecoveryEnablement","")
print("firestore location:",loc)
print("firestore pitr:",pitr)
# PITR pode vir ausente/POINT_IN_TIME_RECOVERY_DISABLED
raise SystemExit(0 if loc.lower()=="southamerica-east1" and pitr in ("","POINT_IN_TIME_RECOVERY_DISABLED") else 1)
' || { echo "FALHA Firestore (localização southamerica-east1 / PITR desligado)"; FAIL=1; }

# Exclusões no sink _Default (request logs com remoteIp e logs do app)
sink_json="$(gcloud logging sinks describe _Default --project="${PROJECT_ID}" --format=json 2>/dev/null || echo '{}')"
printf '%s' "${sink_json}" | grep -q 'exclude-run-requests-remote-ip' || { echo "FALHA exclusão exclude-run-requests-remote-ip no sink _Default"; FAIL=1; }
printf '%s' "${sink_json}" | grep -q 'exclude-voice-pilot-app-logs' || { echo "FALHA exclusão exclude-voice-pilot-app-logs no sink _Default"; FAIL=1; }
printf '%s' "${sink_json}" | grep -q 'exclude-run-requests-remote-ip' && printf 'OK   exclusões de logs no sink _Default\n'

# Bucket de logs do app com retenção 1 dia
log_json="$(gcloud logging buckets describe "${LOG_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" --format=json 2>/dev/null || echo '{}')"
printf '%s' "${log_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
rd=d.get("retentionDays")
print("app log bucket retentionDays:",rd)
raise SystemExit(0 if rd==1 else 1)
' || { echo "FALHA bucket de logs ${LOG_BUCKET} com retentionDays=1"; FAIL=1; }

# TTL habilitado
for coll in rate_limits uid_limits; do
  ttl="$(gcloud firestore fields ttls describe expire_at --collection-group="${coll}" --project="${PROJECT_ID}" --format=json 2>/dev/null || echo '{}')"
  printf '%s' "${ttl}" | grep -qi 'ENABLED\|TTL_CONFIG_STATE_ENABLED\|enabled' || { echo "FALHA TTL ${coll}.expire_at"; FAIL=1; }
done

# Budget alert (nome lume-voice-pilot-5)
BILLING_ACCOUNT_ID="${BILLING_ACCOUNT_ID:-$(gcloud billing projects describe "${PROJECT_ID}" --format='value(billingAccountName)' 2>/dev/null | sed 's#^billingAccounts/##' || true)}"
if [[ -n "${BILLING_ACCOUNT_ID}" ]]; then
  if gcloud billing budgets list --billing-account="${BILLING_ACCOUNT_ID}" --format='value(displayName)' 2>/dev/null | grep -q '^lume-voice-pilot-'; then
    echo "OK   budget alert"
  else
    echo "FALHA budget alert (crie lume-voice-pilot-5 no console)"
    FAIL=1
  fi
fi

# Scheduler criado pelo on_schedule
if gcloud scheduler jobs list --project="${PROJECT_ID}" --location="${REGION}" --format='value(name)' 2>/dev/null | grep -q 'runRetention\|firebase-schedule-runRetention'; then
  echo "OK   Cloud Scheduler runRetention"
else
  echo "AVISO scheduler runRetention não listado (deploy das functions?)"
fi

# Functions/SA/região
if gcloud functions list --project="${PROJECT_ID}" --regions="${REGION}" --format='value(name)' 2>/dev/null | grep -q 'prepareContribution'; then
  echo "OK   functions em ${REGION}"
else
  echo "AVISO functions não listadas em ${REGION} (confira no console)"
fi

# Segredos existem (sem imprimir valores)
for s in VOICE_UID_HMAC_SECRET VOICE_HMAC_SECRET VOICE_INVITE_SHA256; do
  gcloud secrets describe "${s}" --project="${PROJECT_ID}" >/dev/null 2>&1 && echo "OK   secret ${s}" || { echo "FALHA secret ${s}"; FAIL=1; }
done

# Service account dedicada com roles essenciais (amostra)
if gcloud iam service-accounts describe "${FN_SA}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  echo "OK   service account ${FN_SA}"
else
  echo "FALHA service account ${FN_SA}"
  FAIL=1
fi

if [[ "${FAIL}" != "0" ]]; then
  echo "verify: há falhas"
  exit 1
fi
echo "verify: tudo certo"
