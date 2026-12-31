#!/usr/bin/env bash
# Verifica a configuração de privacidade/infra do piloto (não imprime segredos).
# Uso: PROJECT_ID=... VOICE_BUCKET=... scripts/verify.sh
set -euo pipefail

: "${PROJECT_ID:?defina PROJECT_ID}"
REGION="${REGION:-us-east1}"
BUCKET="${VOICE_BUCKET:-${PROJECT_ID}-voice-pilot-audio-use1}"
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
ok = loc in ("US-EAST1","US_EAST1")
sd=(d.get("softDeletePolicy") or d.get("soft_delete_policy") or {}).get("retentionDurationSeconds")
pap=d.get("publicAccessPrevention") or d.get("public_access_prevention") or d.get("iamConfiguration",{}).get("publicAccessPrevention")
ver=d.get("versioning",{}).get("enabled") if isinstance(d.get("versioning"),dict) else d.get("versioning_enabled",False)
uni=d.get("iamConfiguration",{}).get("uniformBucketLevelAccess",{}).get("enabled") if isinstance(d.get("iamConfiguration"),dict) else d.get("uniform_bucket_level_access",False)
print("bucket location:",loc)
print("bucket soft_delete_seconds:",sd)
print("bucket public_access_prevention:",pap)
print("bucket versioning_enabled:",ver)
print("bucket uniform_bucket_level_access:",uni)
raise SystemExit(0 if (ok and str(sd)=="0" and pap=="enforced" and not ver and uni) else 1)
' || { echo "FALHA bucket (esperado location=${REGION}, softDelete=0, PAP=enforced, uniform=true, versioning=false)"; FAIL=1; }

# Firestore: localização e PITR
fs_json="$(gcloud firestore databases describe --project="${PROJECT_ID}" --database='(default)' --format=json 2>/dev/null || echo '{}')"
printf '%s' "${fs_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
loc=d.get("locationId","")
pitr=d.get("pointInTimeRecoveryEnablement","")
print("firestore location:",loc)
print("firestore pitr:",pitr)
# PITR desligado (off); qualquer estado ENABLED reprova
pitr_off = pitr in ("","POINT_IN_TIME_RECOVERY_DISABLED")
raise SystemExit(0 if loc.lower()=="us-east1" and pitr_off else 1)
' || { echo "FALHA Firestore (localização us-east1 / PITR desligado)"; FAIL=1; }
# Firestore na cota free (freeTier=true)
printf '%s' "${fs_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
ft=d.get("freeTier")
print("firestore freeTier:", ft)
raise SystemExit(0 if ft is True else 1)
' || { echo "FALHA Firestore (freeTier=false; esperado true em us-east1)"; FAIL=1; }

# Exclusões no sink _Default: request logs do Cloud Run (remoteIp) e logs do app
sink_json="$(gcloud logging sinks describe _Default --project="${PROJECT_ID}" --format=json 2>/dev/null || echo '{}')"
printf '%s' "${sink_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
exc={e.get("name"): e for e in d.get("exclusions",[]) if isinstance(e,dict)}
req=exc.get("exclude-run-requests-remote-ip")
app=exc.get("exclude-voice-pilot-app-logs")
req_ok=bool(req and not req.get("disabled") and "run.googleapis.com%2Frequests" in str(req.get("filter","")))
app_ok=bool(app and not app.get("disabled") and "cloud_run_revision" in str(app.get("filter","")) and "prepareContribution" in str(app.get("filter","")))
print("log exclusion request logs:", "ok" if req_ok else "missing/invalid")
print("log exclusion app logs:", "ok" if app_ok else "missing/invalid")
raise SystemExit(0 if (req_ok and app_ok) else 1)
' || { echo "FALHA exclusões de log no sink _Default (remoteIp/request logs e logs do app)"; FAIL=1; }
printf '%s' "${sink_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
exc={e.get("name"): e for e in d.get("exclusions",[]) if isinstance(e,dict)}
req=exc.get("exclude-run-requests-remote-ip"); app=exc.get("exclude-voice-pilot-app-logs")
ok=bool(req and not req.get("disabled") and "run.googleapis.com%2Frequests" in str(req.get("filter","")) and app and not app.get("disabled") and "cloud_run_revision" in str(app.get("filter","")) and "prepareContribution" in str(app.get("filter","")))
raise SystemExit(0 if ok else 1)
' >/dev/null 2>&1 && printf 'OK   exclusões de logs no sink _Default (request logs/remoteIp e logs do app)\n'

# Bucket de logs do app com retenção 1 dia
log_json="$(gcloud logging buckets describe "${LOG_BUCKET}" --project="${PROJECT_ID}" --location="${REGION}" --format=json 2>/dev/null || echo '{}')"
printf '%s' "${log_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
rd=d.get("retentionDays")
print("app log bucket retentionDays:",rd)
raise SystemExit(0 if rd==1 else 1)
' || { echo "FALHA bucket de logs ${LOG_BUCKET} com retentionDays=1"; FAIL=1; }

# TTL habilitado no Firestore (estado ENABLED, não "disabled")
for coll in rate_limits uid_limits; do
  ttl_json="$(gcloud firestore fields ttls list --collection-group="${coll}" --project="${PROJECT_ID}" --database='(default)' --format=json 2>/dev/null || echo '[]')"
  printf '%s' "${ttl_json}" | python3 -c '
import json,sys
d=json.load(sys.stdin)
def states(x):
    if isinstance(x,dict):
        cfg=x.get("ttlConfig")
        if isinstance(cfg,dict):
            yield str(cfg.get("state","")).upper()
        for v in x.values():
            yield from states(v)
    elif isinstance(x,list):
        for v in x:
            yield from states(v)
found=bool(set(states(d)) & {"ENABLED","ACTIVE"})
print("ttl", sys.argv[1], "ENABLED" if found else "not enabled")
raise SystemExit(0 if found else 1)
' "${coll}" || { echo "FALHA TTL ${coll}.expire_at (esperado estado ENABLED)"; FAIL=1; }
done

# Budget alert (nome lume-voice-pilot-5)
BILLING_ACCOUNT_ID="${BILLING_ACCOUNT_ID:-$(gcloud billing projects describe "${PROJECT_ID}" --format='value(billingAccountName)' 2>/dev/null | sed 's#^billingAccounts/##' || true)}"
if [[ -n "${BILLING_ACCOUNT_ID}" ]]; then
  if gcloud billing budgets list --billing-account="${BILLING_ACCOUNT_ID}" --billing-project="${PROJECT_ID}" --format='value(displayName)' 2>/dev/null | grep -q '^lume-voice-pilot-'; then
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

# Provedor Anonymous do Firebase Auth (o deploy.sh NÃO habilita; passo manual no Console)
auth_token="${CLOUDSDK_AUTH_ACCESS_TOKEN:-$(gcloud auth print-access-token 2>/dev/null || true)}"
auth_json='{}'
if [[ -n "${auth_token}" ]]; then
  auth_json="$(curl -sS -H "Authorization: Bearer ${auth_token}" \
    "https://identitytoolkit.googleapis.com/admin/v2/projects/${PROJECT_ID}/config" 2>/dev/null || echo '{}')"
fi
printf '%s' "${auth_json}" | python3 -c '
import json,sys
raw=sys.stdin.read()
try:
    d=json.loads(raw) if raw else {}
except Exception:
    print("firebase auth anonymous: resposta ilegivel da API")
    raise SystemExit(2)
if isinstance(d, dict) and d.get("error"):
    print("firebase auth anonymous: API nao permitiu leitura:", d.get("error",{}).get("status","erro"))
    raise SystemExit(2)
en=(((d.get("signIn") or {}).get("anonymous") or {}).get("enabled"))
print("firebase auth anonymous.enabled:", en)
if en is not True:
    print("habilite manualmente: Firebase Console > Authentication > Sign-in method > Anonymous > Enable (deploy.sh nao habilita)")
    raise SystemExit(1)
' || { echo "FALHA provedor Anonymous do Firebase Auth nao habilitado/verificavel (habilite manualmente no Console: Authentication > Sign-in method > Anonymous; sem isso signInAnonymously falha)"; FAIL=1; }
printf '%s' "${auth_json}" | python3 -c '
import json,sys
try: d=json.load(sys.stdin)
except Exception: raise SystemExit(1)
if not isinstance(d,dict) or d.get("error"): raise SystemExit(1)
raise SystemExit(0 if ((d.get("signIn") or {}).get("anonymous") or {}).get("enabled") is True else 1)
' >/dev/null 2>&1 && echo "OK   Firebase Auth Anonymous habilitado"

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
