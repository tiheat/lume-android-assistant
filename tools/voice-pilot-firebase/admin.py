#!/usr/bin/env python3
"""CLI administrativa local do piloto de voz "oi, lume" (#75, ADR 0035).

Roda no computador do responsável com credenciais ADC/SA **fora do repositório**
(nunca no app, nunca em git). Comandos:

  queue                         lista lotes em quarentena (sem áudio/token/IDs crus)
  play <batch_id> [--clip ID]   baixa áudio para arquivo temporário 0600 e toca
  approve <batch_id>            aprova lote em quarentena
  reject <batch_id> --reason R  rejeita lote em quarentena (slug curto)
  snapshot [--version V]        congela aprovados em snapshot imutável sanitizado
  export <snapshot_id> [--out]  exporta snapshot para ~/.cache/lume-wakeword/crowd/
  status                        contadores/estado sem dados privados
  cleanup                       executa a rotina de retenção (mesma do Scheduler)
  withdraw <batch_id> [...]     canal manual LGPD pós-snapshot (apaga áudio/anonimiza)
  prune-local <dir> [--all]     apaga áudio/metadados locais conforme fim efetivo do piloto:
                                áudio >= fim+90d; metadados >= fim+2 anos (--all nunca força)

Nada aqui imprime corpo, áudio, token, URL assinada ou IP. O áudio baixado para
`play` fica fora do repositório, com permissão 0600, e é apagado ao final (ou
pelo operador com --print-path).
"""
from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "functions"))

import core  # noqa: E402
import validate  # noqa: E402
from adapters import (  # noqa: E402
    FirebaseAuthAdmin,
    FirestoreStore,
    GcsBlobStore,
    SecretManagerAdmin,
    project_id,
    storage_bucket_name,
)

DEFAULT_EXPORT_ROOT = Path("~/.cache/lume-wakeword/crowd").expanduser()
MAX_WAV_BYTES = validate.MAX_WAV_BYTES
MAX_CLIP_ID = 32


def _log_safe(line: str) -> None:
    print(line, file=sys.stderr)


def _setup_runtime(args: argparse.Namespace) -> tuple[FirestoreStore, GcsBlobStore]:
    if getattr(args, "project", None):
        os.environ["GCLOUD_PROJECT"] = args.project
    if getattr(args, "bucket", None):
        os.environ["VOICE_STORAGE_BUCKET"] = args.bucket
    import firebase_admin

    if not firebase_admin._apps:
        firebase_admin.initialize_app()
    project = (
        os.environ.get("GCLOUD_PROJECT")
        or os.environ.get("GOOGLE_CLOUD_PROJECT")
        or (firebase_admin.get_app().project_id if firebase_admin._apps else None)
    )
    if project:
        os.environ.setdefault("GCLOUD_PROJECT", project)
    from google.cloud import firestore

    db = firestore.client(project=project or project_id())
    store = FirestoreStore(db)
    blobs = GcsBlobStore(storage_bucket_name())
    return store, blobs


def _safe_json(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=False)


def cmd_queue(args: argparse.Namespace) -> int:
    store, _ = _setup_runtime(args)
    rows: list[dict[str, Any]] = []
    for batch in store.list("batches").values():
        if batch.get("state") != "quarantine" or not batch.get("validated"):
            continue
        manifest = batch.get("manifest_sanitized") or {}
        clips = manifest.get("clips") or []
        ambient = manifest.get("ambient")
        duration_ms = sum(int(c.get("duration_ms", 0)) for c in clips if isinstance(c, dict))
        if isinstance(ambient, dict):
            duration_ms += int(ambient.get("duration_ms", 0))
        rows.append(
            {
                "batch_id": batch.get("batch_id"),
                "received_at": batch.get("received_at"),
                "quarantine_expires_at": batch.get("quarantine_expires_at"),
                "device_model": batch.get("device_model"),
                "android_api": batch.get("android_api"),
                "zip_size": batch.get("zip_size"),
                "clips": len(clips) + (1 if isinstance(ambient, dict) else 0),
                "duration_ms": duration_ms,
                "app": manifest.get("app"),
                "wake_model": (manifest.get("wake_model") or {}).get("name"),
            }
        )
    rows.sort(key=lambda r: (r.get("received_at") or "", r.get("batch_id") or ""))
    if args.json:
        print(_safe_json(rows))
    else:
        for row in rows:
            print(
                f"{row['batch_id']}  {row['received_at']}  {row['device_model']}/API {row['android_api']}  "
                f"{row['clips']} clipes  {row['duration_ms']} ms  {row['zip_size']} B"
            )
        if not rows:
            print("(fila vazia)")
    return 0


def _load_batch_zip(blobs: GcsBlobStore, batch: dict[str, Any]) -> bytes:
    for prefix in ("quarantine", "approved", "rejected"):
        try:
            return blobs.download(prefix, batch["batch_id"])
        except Exception:  # noqa: BLE001 - tenta os prefixos possíveis
            continue
    raise core.CoreError("not-found", "NOT_FOUND", "audio_missing", 404)


def _extract_clip(zip_bytes: bytes, clip_id: str) -> bytes:
    if not isinstance(clip_id, str) or len(clip_id) > MAX_CLIP_ID or "/" in clip_id or "\\" in clip_id or ".." in clip_id:
        raise ValueError("clip_id inválido")
    if len(zip_bytes) > validate.MAX_ZIP_BYTES:
        raise ValueError("zip grande demais")
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        name = f"clips/{clip_id}.wav"
        info = zf.getinfo(name)
        if info.file_size > MAX_WAV_BYTES:
            raise ValueError("clipe grande demais")
        try:
            return zf.read(info)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("clipe inválido") from exc


def cmd_play(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    batch = store.get("batches", args.batch_id)
    if batch is None:
        raise core.CoreError("not-found", "NOT_FOUND", "batch_not_found", 404)
    raw = _load_batch_zip(blobs, batch)
    data = _extract_clip(raw, args.clip) if args.clip else raw
    suffix = ".wav" if args.clip else ".zip"
    fd, path = tempfile.mkstemp(prefix="lume-voice-", suffix=suffix)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    if args.print_path:
        print(path)
        return 0
    try:
        player = shutil.which("afplay") or (shutil.which("paplay") if shutil.which("paplay") else None)
        if player:
            subprocess.run([player, path], check=False, timeout=120)
        else:
            print(path)
            return 0
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    return 0


def cmd_moderate(args: argparse.Namespace, decision: str) -> int:
    store, blobs = _setup_runtime(args)
    reason = getattr(args, "reason", None)
    res = core.moderate_batch(store, blobs, args.batch_id, decision, reason=reason)
    print(_safe_json(res))
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    res = core.create_snapshot(store, blobs, version=args.version)
    print(_safe_json(res))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    out = Path(args.out).expanduser() if args.out else DEFAULT_EXPORT_ROOT / args.snapshot_id
    res = core.export_snapshot(store, blobs, args.snapshot_id, out)
    print(_safe_json(res))
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    store, _ = _setup_runtime(args)
    raw = store.get("config", "pilot")
    if raw is None:
        raise core.CoreError("not-found", "NOT_FOUND", "config_missing", 404)
    cfg = core.apply_config_update(
        raw,
        enabled=(args.enabled.lower() == "true") if args.enabled is not None else None,
        started_at=args.started_at,
        planned_end_at=args.planned_end_at,
        ended_at=args.ended_at,
        global_cap=args.global_cap,
        invite_required=(args.invite_required.lower() == "true") if args.invite_required is not None else None,
    )
    store.set("config", "pilot", cfg)
    print(_safe_json({k: cfg.get(k) for k in ("enabled", "global_cap", "invite_required", "pilot_started_at", "pilot_planned_end_at", "pilot_ended_at")}))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    batches = store.list("batches")
    counts: dict[str, int] = {}
    for b in batches.values():
        state = str(b.get("state") or "unknown")
        counts[state] = counts.get(state, 0) + 1
    config = core.get_pilot_config(store)
    snapshots = store.list("snapshots")
    withdrawals = store.list("withdrawals")
    status = {
        "enabled": bool(config.get("enabled")),
        "pilot_started_at": config.get("pilot_started_at"),
        "pilot_planned_end_at": config.get("pilot_planned_end_at"),
        "pilot_ended_at": config.get("pilot_ended_at"),
        "counters": store.get("config", "counters") or {},
        "batches": counts,
        "snapshots": len(snapshots),
        "withdrawals": len(withdrawals),
        "objects": {prefix: len(blobs.list(prefix)) for prefix in core.PREFIXES},
    }
    if args.json:
        print(_safe_json(status))
    else:
        print(_safe_json(status))
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    summary = core.run_retention(store, blobs, FirebaseAuthAdmin(), SecretManagerAdmin())
    print(_safe_json(summary))
    return 0


def cmd_withdraw(args: argparse.Namespace) -> int:
    store, blobs = _setup_runtime(args)
    export_dir = None
    if args.export_dir:
        export_dir = args.export_dir
    elif args.default_export_dir:
        matches = [p.parent.parent for p in DEFAULT_EXPORT_ROOT.glob(f"*/batches/{args.batch_id}.zip")]
        if len(matches) == 1:
            export_dir = matches[0]
        elif len(matches) > 1:
            raise ValueError("mais de um export local contém o lote; use --export-dir")
    res = core.withdraw_batch(
        store,
        blobs,
        args.batch_id,
        reason=args.reason,
        request_id=args.request_id,
        export_dir=export_dir,
    )
    print(_safe_json(res))
    return 0


def cmd_prune_local(args: argparse.Namespace) -> int:
    started = None
    ended: Any = None
    if args.pilot_ended_at is not None:
        # Permite poda offline usando o fim efetivo informado (sem Firestore)
        ended = args.pilot_ended_at
    else:
        store, _ = _setup_runtime(args)
        cfg = core.get_pilot_config(store)
        started = cfg.get("pilot_started_at")
        ended = cfg.get("pilot_ended_at")
    res = core.prune_local(
        args.dir,
        all_files=args.all,
        pilot_started_at=started,
        pilot_ended_at=ended,
    )
    print(_safe_json(res))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Administração local do piloto de voz 'oi, lume'")
    parser.add_argument("--project", default=None, help="ID do projeto Firebase (padrão: ADC/GCLOUD_PROJECT)")
    parser.add_argument("--bucket", default=None, help="bucket Cloud Storage do piloto (padrão: VOICE_STORAGE_BUCKET)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("queue", help="lista lotes em quarentena")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("play", help="baixa/toca áudio para arquivo temporário 0600")
    p.add_argument("batch_id")
    p.add_argument("--clip", default=None, help="clipe específico (ex.: p1_near); padrão: ZIP inteiro")
    p.add_argument("--print-path", action="store_true", help="mantém o arquivo e imprime o caminho")
    p.set_defaults(func=cmd_play)

    p = sub.add_parser("approve", help="aprova lote em quarentena")
    p.add_argument("batch_id")
    p.set_defaults(func=lambda a: cmd_moderate(a, "approved"))

    p = sub.add_parser("reject", help="rejeita lote em quarentena")
    p.add_argument("batch_id")
    p.add_argument("--reason", default="moderation_rejected")
    p.set_defaults(func=lambda a: cmd_moderate(a, "rejected"))

    p = sub.add_parser("snapshot", help="cria snapshot imutável dos aprovados")
    p.add_argument("--version", default=None)
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("export", help="exporta snapshot para fora do repositório")
    p.add_argument("snapshot_id")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("config", help="ajusta config/pilot (enable, datas, cap, convite)")
    p.add_argument("--enabled", choices=("true", "false"), default=None)
    p.add_argument("--started-at", default=None)
    p.add_argument("--planned-end-at", default=None)
    p.add_argument("--ended-at", default=None, help='ISO UTC; "" limpa pilot_ended_at')
    p.add_argument("--global-cap", type=int, default=None)
    p.add_argument("--invite-required", choices=("true", "false"), default=None)
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("status", help="mostra contadores/estado sem dados privados")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("cleanup", help="executa a rotina de retenção/reconciliação")
    p.set_defaults(func=cmd_cleanup)

    p = sub.add_parser("withdraw", help="retirada manual LGPD (pós-snapshot)")
    p.add_argument("batch_id")
    p.add_argument("--reason", default="owner_request")
    p.add_argument("--request-id", default=None)
    p.add_argument("--export-dir", default=None, help="diretório de export local para remover o lote")
    p.add_argument(
        "--default-export-dir",
        action="store_true",
        help="procura o lote em ~/.cache/lume-wakeword/crowd/<snapshot>/ (se único)",
    )
    p.set_defaults(func=cmd_withdraw)

    p = sub.add_parser(
        "prune-local",
        help="apaga áudio >= fim+90d e metadados >= fim+2a (nunca antes dos prazos)",
    )
    p.add_argument("dir")
    p.add_argument(
        "--all",
        action="store_true",
        help="alias explícito para incluir metadados quando o prazo de 2 anos já chegou (não força prazos)",
    )
    p.add_argument(
        "--pilot-ended-at",
        default=None,
        help="fim do piloto (ISO UTC) para podar sem ler config/pilot do Firestore",
    )
    p.set_defaults(func=cmd_prune_local)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except (core.CoreError, core.SnapshotError, validate.ValidationError) as exc:
        code = getattr(exc, "error", None) or getattr(exc, "code", None) or "ERRO"
        reason = getattr(exc, "reason", None)
        print(f"erro: {code}" + (f" ({reason})" if reason else ""), file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 2
    except Exception:  # noqa: BLE001 - nunca vazar stack/áudio/PII
        print("erro: falha interna", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
