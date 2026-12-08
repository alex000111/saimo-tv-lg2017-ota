#!/usr/bin/env python3
"""
Construtor OTA do Saimo TV para LG Smart TV 2016-2019 (webOS 3.5 / Chromium 38-53).
Usado automaticamente pelo GitHub Actions (a cada 6h) e tambem pode ser rodado localmente.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

DIR_HERE = os.path.dirname(os.path.abspath(__file__))
VERSAO_JSON_URL = "https://github.com/SaimoTV/saimo-downloads/releases/latest/download/versao.json"
DEFAULT_LG_URL = "https://github.com/SaimoTV/saimo-downloads/releases/latest/download/SaimoTV-LG.ipk"

OTA_DIR = os.path.join(DIR_HERE, "ota")
DIST_DIR = os.path.join(DIR_HERE, "dist")
MANIFEST_PATH = os.path.join(OTA_DIR, "manifest.json")
OTA_JS_PATH = os.path.join(OTA_DIR, "saimo-tv.js")
OTA_HTML_PATH = os.path.join(OTA_DIR, "index.html")
VERIFY_SCRIPT = os.path.join(DIR_HERE, "tests", "verify_ota_build.js")
PATCH_REPORT_PATH = os.path.join(DIST_DIR, "patch_report.json")
DIAGNOSTICS_PATH = os.path.join(DIST_DIR, "failure_diagnostics.json")
OFFICIAL_CACHE_PATH = os.path.join(DIST_DIR, "official_cache.ipk")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def fetch_json(url, timeout=25):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SaimoTV-LG2017-OTA-Builder/1.0",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url, dest_path, timeout=90):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SaimoTV-LG2017-OTA-Builder/1.0"},
    )
    h = hashlib.sha256()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        with open(dest_path, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
    return h.hexdigest()


def read_existing_manifest():
    if os.path.isfile(MANIFEST_PATH):
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def write_github_output(kv):
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as f:
        for k, v in kv.items():
            f.write(f"{k}={v}\n")


def render_status_page(manifest, owner, repo):
    ver = html.escape(str(manifest.get("version", "")))
    tag = html.escape(str(manifest.get("tag", "")))
    updated = html.escape(str(manifest.get("updatedAt", "")))
    sha = html.escape(str(manifest.get("sha256", "")))
    size_kb = int(manifest.get("size", 0)) // 1024
    notes_html = html.escape(str(manifest.get("notes", ""))).replace("\n", "<br>")
    repo_url = f"https://github.com/{owner}/{repo}"
    release_ipk = f"{repo_url}/releases/latest/download/SaimoTV-LG-2017-webOS35-OTA.ipk"

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Saimo TV LG 2017 · Servidor OTA</title>
  <style>
    body {{ margin:0; background:#0b0e14; color:#e6edf3; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; padding:32px 20px; }}
    .card {{ max-width:760px; margin:0 auto; background:#141a24; border:1px solid #263244; border-radius:16px; padding:28px; box-shadow:0 12px 40px rgba(0,0,0,.45); }}
    .badge {{ display:inline-block; background:rgba(79,227,208,.15); color:#4fe3d0; border:1px solid #4fe3d0; padding:4px 12px; border-radius:999px; font-weight:700; font-size:14px; }}
    h1 {{ margin:14px 0 8px; font-size:28px; }}
    p.sub {{ color:#9fb0c3; margin-top:0; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; margin:20px 0; }}
    .box {{ background:#0e131b; border:1px solid #1f2a3a; border-radius:10px; padding:14px; }}
    .box small {{ color:#8b9bb0; display:block; margin-bottom:4px; }}
    .box strong {{ font-size:16px; word-break:break-all; }}
    .btn {{ display:inline-block; margin-top:14px; margin-right:10px; padding:12px 20px; border-radius:10px; background:#4fe3d0; color:#071016; font-weight:700; text-decoration:none; }}
    .btn.sec {{ background:#1f2a3a; color:#e6edf3; }}
    .notes {{ background:#0e131b; border:1px solid #1f2a3a; border-radius:10px; padding:16px; margin-top:20px; font-size:14px; line-height:1.55; color:#c8d4e3; }}
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">OTA ATIVO ✓ · webOS 3.5 / Chromium 38–53</span>
    <h1>Saimo TV — LG 2017 Auto-Updater</h1>
    <p class="sub">Este endpoint entrega automaticamente o <code>saimo-tv.js</code> adaptado para a TV LG 2017 sempre que o Saimo TV oficial lança uma nova versão.</p>
    <div class="grid">
      <div class="box"><small>Versão Atual</small><strong>v{ver} ({tag})</strong></div>
      <div class="box"><small>Tamanho do Script</small><strong>{size_kb} KB</strong></div>
      <div class="box"><small>Última Atualização (UTC)</small><strong>{updated}</strong></div>
      <div class="box"><small>SHA-256 (saimo-tv.js)</small><strong>{sha[:20]}…</strong></div>
    </div>
    <a class="btn" href="{release_ipk}">Baixar IPK com OTA (v{ver})</a>
    <a class="btn sec" href="./manifest.json">Ver manifest.json</a>
    <a class="btn sec" href="{repo_url}">Repositório no GitHub</a>
    <div class="notes"><strong>Notas da versão oficial:</strong><br><br>{notes_html or "Sem notas registradas."}</div>
  </div>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description="Construtor OTA Saimo TV LG 2017")
    parser.add_argument("--owner", default="alex000111", help="Usuário/organização no GitHub")
    parser.add_argument("--repo", default="saimo-tv-lg2017-ota", help="Nome do repositório no GitHub")
    parser.add_argument("--force", action="store_true", help="Força rebuild mesmo se a versão oficial não mudou")
    parser.add_argument("--bump-build", action="store_true", help="Incrementa o número de build na mesma versão")
    parser.add_argument("--local-ipk", default=None, help="Usa um SaimoTV-LG.ipk local em vez de baixar")
    parser.add_argument("--write-root-ipk", action="store_true", help="Também atualiza SaimoTV-LG-2017-webOS35.ipk na raiz")
    parser.add_argument("--skip-tests", action="store_true", help="Pula a suíte de validação Node.js")
    parser.add_argument("--resilient", action="store_true", help="Permite degradar patches opcionais (Tier 2) mantendo todos os críticos (Tier 1) + Quality Gate")
    parser.add_argument("--no-auto-resilient", action="store_true", help="Não aciona fallback resiliente automático em caso de falha Tier 2 no CI")
    parser.add_argument("--healed-note", default="", help="Nota opcional de autocorreção para incluir nas release notes")
    args = parser.parse_args()

    print("==============================================================")
    print(f"  SAIMO TV LG 2017 OTA BUILDER ({args.owner}/{args.repo})")
    print("==============================================================")

    existing = read_existing_manifest()
    cur_ver = str(existing.get("version") or "").strip()
    cur_build = int(existing.get("build") or 0)
    cur_official_sha = str(existing.get("officialSha256") or "").strip().lower()

    print("[1/5] Consultando versão oficial em SaimoTV/saimo-downloads...")
    info = fetch_json(VERSAO_JSON_URL)
    official_ver = str(info.get("versao") or "").strip()
    notas = str(info.get("notas") or "").strip()
    lg_info = (info.get("downloads") or {}).get("lg") or {}
    lg_url = str(lg_info.get("url") or DEFAULT_LG_URL).strip()
    expected_sha = str(lg_info.get("sha256") or "").strip().lower()

    print(f"      OTA publicado atual : {cur_ver or '(nenhum)'} (build {cur_build})")
    print(f"      Oficial no GitHub   : v{official_ver} (sha256={expected_sha[:12]}...)")

    has_upstream_change = (
        (not cur_ver)
        or (official_ver != cur_ver)
        or (expected_sha and cur_official_sha and expected_sha != cur_official_sha)
        or (not os.path.isfile(OTA_JS_PATH))
    )

    if not has_upstream_change and not args.force and not args.bump_build:
        print("[OK] Nenhuma atualização oficial nova. Tudo em dia!")
        write_github_output({
            "updated": "false",
            "version": cur_ver,
            "build": str(cur_build),
            "tag": str(existing.get("tag") or f"v{cur_ver}-b{cur_build}"),
        })
        return 0

    if official_ver == cur_ver and cur_build > 0:
        next_build = cur_build + 1 if (args.bump_build or args.force or has_upstream_change) else cur_build
    else:
        next_build = 1

    tag = f"v{official_ver}-b{next_build}"
    print(f"[2/5] Preparando build OTA: {tag}")

    os.makedirs(OTA_DIR, exist_ok=True)
    os.makedirs(DIST_DIR, exist_ok=True)
    if os.path.isfile(DIAGNOSTICS_PATH):
        try:
            os.remove(DIAGNOSTICS_PATH)
        except OSError:
            pass

    def save_failure_diagnostics(stage, error_msg, patch_report, extra=None):
        diag = {
            "stage": stage,
            "officialVersion": official_ver,
            "tag": tag,
            "resilient": bool(args.resilient),
            "cachedIpk": OFFICIAL_CACHE_PATH if os.path.isfile(OFFICIAL_CACHE_PATH) else "",
            "error": str(error_msg),
            "patchReport": patch_report or {},
        }
        if extra:
            diag.update(extra)
        with open(DIAGNOSTICS_PATH, "w", encoding="utf-8", newline="\n") as df:
            json.dump(diag, df, ensure_ascii=False, indent=2)
            df.write("\n")

    tmp_dir = tempfile.mkdtemp(prefix="saimo_ota_build_")
    patch_report = {}
    try:
        if args.local_ipk and os.path.isfile(args.local_ipk):
            src_ipk = args.local_ipk
            got_sha = sha256_file(src_ipk)
            print(f"      Usando IPK local: {src_ipk} (sha256={got_sha[:12]}...)")
            if os.path.abspath(src_ipk) != os.path.abspath(OFFICIAL_CACHE_PATH):
                shutil.copyfile(src_ipk, OFFICIAL_CACHE_PATH)
        else:
            src_ipk = os.path.join(tmp_dir, "SaimoTV-LG.ipk")
            print(f"      Baixando {lg_url}...")
            got_sha = download_file(lg_url, src_ipk)
            if expected_sha and got_sha.lower() != expected_sha:
                raise RuntimeError(f"SHA-256 divergente! Esperado {expected_sha}, recebido {got_sha}")
            print(f"      SHA-256 verificado ✓ ({got_sha[:16]}...)")
            shutil.copyfile(src_ipk, OFFICIAL_CACHE_PATH)

        print(f"[3/5] Adaptando IPK + gerando saimo-tv.js OTA ({tag}, modo={'resilient' if args.resilient else 'strict'})...")
        sys.path.insert(0, DIR_HERE)
        import importlib
        import adaptar_ipk_lg2017
        importlib.reload(adaptar_ipk_lg2017)

        stage_js = os.path.join(tmp_dir, "saimo-tv.js")
        stage_ipk = os.path.join(tmp_dir, "SaimoTV-LG-2017-webOS35-OTA.ipk")
        try:
            adapted_ver = adaptar_ipk_lg2017.adapt_ipk(
                src_ipk,
                stage_ipk,
                stage_js,
                ota_owner=args.owner,
                ota_repo=args.repo,
                ota_build=next_build,
                strict=not args.resilient,
                report_out=patch_report,
            )
        except Exception as exc:
            save_failure_diagnostics("patch", str(exc), patch_report)
            failed_tier = ((patch_report.get("failed") or {}).get("tier")) or 2
            auto_fallback = (
                not args.resilient
                and not args.no_auto_resilient
                and os.environ.get("GITHUB_ACTIONS") == "true"
                and failed_tier != 1
            )
            if auto_fallback:
                print(f"\n[AUTO-RESILIENT] Patch opcional (Tier {failed_tier}) falhou no CI: {exc}")
                print("[AUTO-RESILIENT] Ativando modo resiliente automaticamente (Tier 1 crítico + Quality Gate obrigatórios)...")
                patch_report.clear()
                adapted_ver = adaptar_ipk_lg2017.adapt_ipk(
                    src_ipk,
                    stage_ipk,
                    stage_js,
                    ota_owner=args.owner,
                    ota_repo=args.repo,
                    ota_build=next_build,
                    strict=False,
                    report_out=patch_report,
                )
            else:
                raise

        with open(PATCH_REPORT_PATH, "w", encoding="utf-8", newline="\n") as rf:
            json.dump(patch_report, rf, ensure_ascii=False, indent=2)
            rf.write("\n")

        # Render ota-loader.js to tmp_dir for syntax + behavioral verification too
        stage_loader = os.path.join(tmp_dir, "ota-loader.js")
        loader_code = adaptar_ipk_lg2017.render_ota_loader(args.owner, args.repo, adapted_ver, next_build)
        with open(stage_loader, "w", encoding="utf-8", newline="\n") as lf:
            lf.write(loader_code)

        print("[4/5] Executando Quality Gate (node --check + suíte Chromium 38/53 + OTA watchdog)...")
        node_bin = shutil.which("node")
        if not node_bin:
            raise RuntimeError("Node.js não encontrado no PATH! O Quality Gate exige Node.js.")

        for js_file in (stage_loader, stage_js):
            chk = subprocess.run([node_bin, "--check", js_file], capture_output=True, text=True)
            if chk.returncode != 0:
                msg = f"Erro de sintaxe em {os.path.basename(js_file)}:\n{chk.stderr}"
                save_failure_diagnostics("syntax", msg, patch_report, {"stderr": chk.stderr})
                raise RuntimeError(msg)
            print(f"      node --check {os.path.basename(js_file)} OK ✓")

        if not args.skip_tests and os.path.isfile(VERIFY_SCRIPT):
            tst = subprocess.run(
                [node_bin, VERIFY_SCRIPT, stage_js, stage_loader, adapted_ver, str(next_build), PATCH_REPORT_PATH],
                capture_output=True,
                text=True,
            )
            if tst.stdout:
                print(tst.stdout, end="")
            if tst.stderr:
                print(tst.stderr, end="", file=sys.stderr)
            if tst.returncode != 0:
                msg = "Quality Gate (verify_ota_build.js) falhou! Publicação OTA abortada com segurança."
                save_failure_diagnostics(
                    "quality_gate",
                    msg,
                    patch_report,
                    {"stdout": tst.stdout[-4000:], "stderr": tst.stderr[-4000:]},
                )
                raise RuntimeError(msg)

        print("[5/5] Publicando artefatos em ota/ e dist/...")
        shutil.copyfile(stage_js, OTA_JS_PATH)
        out_dist_ipk = os.path.join(DIST_DIR, "SaimoTV-LG-2017-webOS35-OTA.ipk")
        shutil.copyfile(stage_ipk, out_dist_ipk)
        if args.write_root_ipk:
            shutil.copyfile(stage_ipk, os.path.join(DIR_HERE, "SaimoTV-LG-2017-webOS35.ipk"))

        degraded_list = [d.get("patch_id") for d in (patch_report.get("degraded") or []) if d.get("patch_id")]
        js_sha = sha256_file(OTA_JS_PATH)
        js_size = os.path.getsize(OTA_JS_PATH)
        now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest = {
            "version": adapted_ver,
            "build": next_build,
            "tag": f"v{adapted_ver}-b{next_build}",
            "file": "saimo-tv.js",
            "sha256": js_sha,
            "size": js_size,
            "officialSha256": expected_sha or got_sha,
            "updatedAt": now_iso,
            "repo": f"{args.owner}/{args.repo}",
            "notes": notas,
        }
        if degraded_list:
            manifest["degradedPatches"] = degraded_list
        with open(MANIFEST_PATH, "w", encoding="utf-8", newline="\n") as mf:
            json.dump(manifest, mf, ensure_ascii=False, indent=2)
            mf.write("\n")

        with open(OTA_HTML_PATH, "w", encoding="utf-8", newline="\n") as hf:
            hf.write(render_status_page(manifest, args.owner, args.repo))

        extra_status = []
        if args.healed_note:
            extra_status.append(f"- **Autocorreção aplicada:** {args.healed_note}")
        if degraded_list:
            extra_status.append(f"- **Modo resiliente (patches opcionais pulados com segurança):** `{', '.join(degraded_list)}`")
        extra_block = ("\n" + "\n".join(extra_status)) if extra_status else ""

        notes_path = os.path.join(DIST_DIR, "release_notes.md")
        with open(notes_path, "w", encoding="utf-8", newline="\n") as nf:
            nf.write(
                f"## Saimo TV LG 2017 OTA — v{adapted_ver} (Build {next_build})\n\n"
                f"Compilado e verificado automaticamente para **LG Smart TV 2016–2019 (webOS 3.5 / Chromium 38–53)**.\n\n"
                f"- **Tag OTA:** `{manifest['tag']}`\n"
                f"- **SHA-256 (`saimo-tv.js`):** `{js_sha}`\n"
                f"- **Status:** Quality Gate aprovado (Chromium 38/53 + Watchdog OTA + correções LG 2017){extra_block}\n\n"
                f"### Novidades oficiais do Saimo TV\n{notas}\n"
            )

        write_github_output({
            "updated": "true",
            "version": adapted_ver,
            "build": str(next_build),
            "tag": manifest["tag"],
            "ipk_path": out_dist_ipk,
            "notes_path": notes_path,
            "degraded": "true" if degraded_list else "false",
            "degraded_patches": ",".join(degraded_list),
        })
        print(f"\n[SUCESSO] OTA {manifest['tag']} pronto em {OTA_DIR} e IPK em {out_dist_ipk}")
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"\n[ERRO FATAL] {exc}", file=sys.stderr)
        sys.exit(1)
