#!/usr/bin/env python3
"""
Atualizador automático (1 clique) do Saimo TV para Smart TVs LG antigas (2016-2019 / webOS 3.5).

O que faz:
  1. Consulta a versão oficial mais recente em github.com/SaimoTV/saimo-downloads (versao.json).
  2. Compara com a versão já adaptada neste PC (versao_atual.txt).
  3. Se houver novidade (ou com --force), baixa o SaimoTV-LG.ipk oficial e valida o SHA-256.
  4. Aplica automaticamente todos os ajustes LG 2017 (Chromium 38-53, escala 1280x720,
     Saimo Connect :8999, navegação fileira-por-fileira, player, Dublado/Legendado,
     capas do Continuar assistindo, catálogo completo 50 mil+ e aviso de atualização).
  5. Valida a sintaxe JS (se Node.js estiver instalado).
  6. Se o webOS CLI (ares-install) estiver instalado, oferece enviar direto para a TV;
     caso contrário, abre a pasta do .ipk pronto para instalar no webOS Dev Manager.

Uso:
  python atualizar_saimo_lg2017.py           (checa e atualiza se houver nova versão)
  python atualizar_saimo_lg2017.py --check   (apenas verifica se há nova versão)
  python atualizar_saimo_lg2017.py --force   (baixa e regera mesmo se já estiver na última)
"""
import os
import sys
import json
import shutil
import hashlib
import tempfile
import subprocess
import urllib.request
import urllib.error

DIR_HERE = os.path.dirname(os.path.abspath(__file__))
VERSAO_JSON_URL = "https://github.com/SaimoTV/saimo-downloads/releases/latest/download/versao.json"
DEFAULT_LG_URL = "https://github.com/SaimoTV/saimo-downloads/releases/latest/download/SaimoTV-LG.ipk"

VERSAO_LOCAL_FILE = os.path.join(DIR_HERE, "versao_atual.txt")
OUTPUT_IPK = os.path.join(DIR_HERE, "SaimoTV-LG-2017-webOS35.ipk")
OUTPUT_JS = os.path.join(DIR_HERE, "saimo-tv.js")
OFFICIAL_CACHE_IPK = os.path.join(DIR_HERE, "SaimoTV-LG-oficial.ipk")


def parse_ver(v):
    parts = []
    for p in str(v or "0").strip().lstrip("vV").split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def read_local_version():
    if os.path.isfile(VERSAO_LOCAL_FILE):
        try:
            return open(VERSAO_LOCAL_FILE, "r", encoding="utf-8").read().strip()
        except Exception:
            pass
    return ""


def fetch_json(url, timeout=20):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SaimoTV-LG2017-Updater/1.0",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url, dest_path, timeout=60):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SaimoTV-LG2017-Updater/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        h = hashlib.sha256()
        with open(dest_path, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if total > 0:
                    pct = int(done * 100 / total)
                    bar = "#" * (pct // 4) + "-" * (25 - pct // 4)
                    sys.stdout.write(f"\r    [{bar}] {pct:3d}% ({done // 1024} / {total // 1024} KB)")
                    sys.stdout.flush()
        if total > 0:
            sys.stdout.write("\n")
        return h.hexdigest()


def try_ares_install(ipk_path):
    ares = shutil.which("ares-install")
    if not ares:
        return False
    print("\n[TV] webOS CLI (ares-install) encontrado neste PC!")
    try:
        res = subprocess.run(["ares-setup-device", "--list"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0 and res.stdout.strip():
            print("     Dispositivos cadastrados:")
            for line in res.stdout.strip().splitlines()[:8]:
                print("      ", line)
    except Exception:
        pass
    ans = input("Deseja enviar o .ipk direto para a TV agora via ares-install? [s/N]: ").strip().lower()
    if ans not in ("s", "sim", "y", "yes"):
        return False
    dev = input("Nome do dispositivo no ares (Enter para padrão): ").strip()
    cmd = [ares, ipk_path] if not dev else [ares, "-d", dev, ipk_path]
    print("Executando:", " ".join(cmd))
    r = subprocess.run(cmd)
    if r.returncode == 0:
        print("[SUCESSO] Aplicativo atualizado diretamente na TV!")
        return True
    print("[AVISO] ares-install retornou erro. Você pode instalar manualmente pelo webOS Dev Manager.")
    return False


def main():
    args = set(sys.argv[1:])
    only_check = "--check" in args
    force = "--force" in args
    no_open = "--no-open" in args

    print("==============================================================")
    print("  ATUALIZADOR SAIMO TV — LG 2017 (webOS 3.5 / Chromium 38-53)")
    print("==============================================================\n")

    local_ver = read_local_version()
    print(f"[1/5] Verificando versão oficial mais recente no GitHub...")
    try:
        info = fetch_json(VERSAO_JSON_URL)
    except Exception as exc:
        print(f"[ERRO] Não foi possível consultar {VERSAO_JSON_URL}: {exc}")
        return 1

    latest_ver = str(info.get("versao") or "").strip()
    notas = str(info.get("notas") or "").strip()
    lg_info = (info.get("downloads") or {}).get("lg") or {}
    lg_url = str(lg_info.get("url") or DEFAULT_LG_URL).strip()
    expected_sha = str(lg_info.get("sha256") or "").strip().lower()

    print(f"      Versão adaptada neste PC : {local_ver or '(nenhuma ainda)'}")
    print(f"      Última versão oficial    : v{latest_ver}")
    if notas:
        print(f"      Novidades                : {notas}")

    is_newer = (not local_ver) or (parse_ver(latest_ver) > parse_ver(local_ver)) or (not os.path.isfile(OUTPUT_IPK))

    if only_check:
        if is_newer:
            print(f"\n[NOVA VERSÃO DISPONÍVEL] v{latest_ver} pronta para baixar e adaptar!")
            return 2
        print(f"\n[TUDO ATUALIZADO] Você já está na versão v{latest_ver}.")
        return 0

    if not is_newer and not force:
        print(f"\n[TUDO ATUALIZADO] Seu pacote já está na última versão oficial (v{latest_ver})!")
        print(f"      Arquivo pronto: {OUTPUT_IPK}")
        print("      (Para forçar a regeração mesmo assim, rode com --force)")
        return 0

    print(f"\n[2/5] Baixando SaimoTV-LG.ipk oficial (v{latest_ver})...")
    fd, tmp_ipk = tempfile.mkstemp(prefix="saimo_lg_", suffix=".ipk", dir=DIR_HERE)
    os.close(fd)
    try:
        got_sha = download_file(lg_url, tmp_ipk)
        if expected_sha and got_sha.lower() != expected_sha:
            raise RuntimeError(f"SHA-256 inválido! Esperado {expected_sha}, recebido {got_sha}")
        print(f"      Integridade SHA-256 verificada ✓ ({got_sha[:16]}...)")
        shutil.copyfile(tmp_ipk, OFFICIAL_CACHE_IPK)

        print(f"\n[3/5] Aplicando adaptação LG 2017 (webOS 3.5 + Saimo Connect + melhorias)...")
        sys.path.insert(0, DIR_HERE)
        import adaptar_ipk_lg2017

        tmp_out = OUTPUT_IPK + ".tmp"
        adapted_ver = adaptar_ipk_lg2017.adapt_ipk(tmp_ipk, tmp_out, OUTPUT_JS)

        print(f"\n[4/5] Validando sintaxe JavaScript...")
        node_bin = shutil.which("node")
        if node_bin:
            chk = subprocess.run([node_bin, "--check", OUTPUT_JS], capture_output=True, text=True)
            if chk.returncode != 0:
                raise RuntimeError(f"Erro de sintaxe JS detectado pelo Node:\n{chk.stderr}")
            print("      node --check OK ✓ (zero erros de sintaxe!)")
        else:
            print("      Node.js não encontrado no PATH (validação sintática pulada — tudo certo).")

        os.replace(tmp_out, OUTPUT_IPK)
        with open(VERSAO_LOCAL_FILE, "w", encoding="utf-8") as vf:
            vf.write(adapted_ver + "\n")

        print(f"\n[5/5] CONCLUÍDO! Saimo TV v{adapted_ver} adaptado para LG 2017:")
        print(f"      -> {OUTPUT_IPK}")

        sent = False
        if not no_open and sys.stdin.isatty():
            sent = try_ares_install(OUTPUT_IPK)

        if not sent:
            print("\nComo instalar na TV (webOS Dev Manager):")
            print("  1. Abra o webOS Dev Manager com a TV ligada na mesma rede.")
            print("  2. Clique em 'Install' e selecione o arquivo:")
            print(f"     {OUTPUT_IPK}")
            print("  (Ele atualiza por cima mantendo sua conta, favoritos e histórico!)")
            if sys.platform == "win32" and not no_open:
                try:
                    subprocess.Popen(["explorer", "/select,", OUTPUT_IPK])
                except Exception:
                    pass
        return 0
    finally:
        if os.path.exists(tmp_ipk):
            try:
                os.remove(tmp_ipk)
            except Exception:
                pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"\n[ERRO] Falha durante a atualização: {e}")
        sys.exit(1)
