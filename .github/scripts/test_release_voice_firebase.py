"""O release.yml não pode sair sem a config Firebase de voz (ADR 0035; mise run release-version-test).

Confere o env do preflight e do build e executa os dois scripts em bash (com um `mise` falso): fora de
dry_run falta de qualquer secret falha; o log do build mostra só presença. Sem dependências.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap

sys.dont_write_bytecode = True
text = (pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "release.yml").read_text()
NAMES = [f"VOICE_FIREBASE_{n}" for n in
         ("PROJECT_ID", "APPLICATION_ID", "API_KEY", "GCM_SENDER_ID", "STORAGE_BUCKET", "REGION")]
errors: list[str] = []


def step(name: str) -> tuple[str, str]:
    """Devolve (bloco do passo, script do run)."""
    m = re.search(rf"^      - name: {re.escape(name)}\n(.*?)(?=^      (?:- |#)|\Z)", text, re.S | re.M)
    if not m:
        sys.exit(f"release.yml: passo '{name}' não encontrado")
    block = m.group(1)
    run = re.search(r"^        run: (?:\|\n(.*)|(.*))", block, re.S | re.M)
    if not run:
        sys.exit(f"release.yml: passo '{name}' sem run")
    return block, textwrap.dedent(run.group(1) or run.group(2))


def bash(script: str, env: dict[str, str]) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as d:
        mise = pathlib.Path(d, "mise")
        mise.write_text('#!/usr/bin/env bash\necho "mise $*"\n')
        mise.chmod(0o755)
        env = {"PATH": f"{d}{os.pathsep}{os.environ['PATH']}", "GITHUB_OUTPUT": str(pathlib.Path(d, "out")), **env}
        res = subprocess.run(["bash", "-c", script], cwd=d, env=env, capture_output=True, text=True)
        return res.returncode, res.stdout + res.stderr


preflight_block, preflight = step("Decide a assinatura e confere os secrets")
build_block, build = step("Build de release (mise run release)")
for name in NAMES:
    if f"HAS_{name}: ${{{{ secrets.{name} != '' }}}}" not in preflight_block:
        errors.append(f"preflight não recebe a presença de {name}")
    if f"          {name}: ${{{{ secrets.{name} }}}}\n" not in build_block:
        errors.append(f"o build não recebe o secret {name}")

base = dict(IN_SIGNING="debug", IN_MODE="adhoc", IN_PLAY_UPLOAD="no", HAS_SENTRY_DSN="true",
            HAS_PLAY="false", HAS_KEYSTORE="false", HAS_KEYSTORE_PASSWORD="false", HAS_KEY_ALIAS="false",
            HAS_KEY_PASSWORD="false", **{f"HAS_{n}": "true" for n in NAMES})
# IN_DRY_RUN vem vazio em push de tag: tem de exigir os secrets.
for dry in ("", "false", "true"):
    rc, log = bash(preflight, dict(base, IN_DRY_RUN=dry))
    if rc != 0:
        errors.append(f"preflight com os seis e dry_run='{dry}' deveria passar: {log}")
    for name in NAMES:
        rc, log = bash(preflight, dict(base, IN_DRY_RUN=dry, **{f"HAS_{name}": "false"}))
        if dry == "true":
            if rc != 0:
                errors.append(f"dry_run sem {name} deveria passar: {log}")
        elif rc == 0 or "::error" not in log or name not in log or "environment release" not in log:
            errors.append(f"sem {name} e dry_run='{dry}' o preflight deveria falhar citando-o: {rc} {log}")

values = {n: f"valor-sigiloso-{i}" for i, n in enumerate(NAMES)}
for env, state in ((values, "presente"), ({n: "" for n in NAMES}, "ausente")):
    rc, log = bash(build, env)
    if rc != 0 or "mise run release" not in log:
        errors.append(f"o passo de build deveria rodar mise run release: {rc} {log}")
    for name in NAMES:
        if f"{name}: {state}\n" not in log.split("mise run release")[0]:
            errors.append(f"o log deveria mostrar '{name}: {state}' antes do build")
    if "valor-sigiloso" in log:
        errors.append("o log do build não pode mostrar valores dos secrets")

if errors:
    print("\n".join(errors), file=sys.stderr)
    sys.exit(1)
print("ok   release.yml exige e repassa a config Firebase de voz; log só com presença")
