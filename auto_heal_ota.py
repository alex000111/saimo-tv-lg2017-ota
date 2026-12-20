#!/usr/bin/env python3
"""
Orquestrador Auto-Healing do Saimo TV LG 2017 OTA.

Fluxo de 3 camadas para corrigir falhas automaticamente e aplicar a atualização OTA com segurança:
  Camada 1: Roda build_ota.py em modo estrito (patcher estrutural + Quality Gate completo).
  Camada 2: Se falhar em um novo IPK oficial, aciona auto-reparo por IA (Gemini API se
            GEMINI_API_KEY estiver configurada, ou GitHub Models nativo via GITHUB_TOKEN),
            aplica correção cirúrgica apenas em adaptar_ipk_lg2017.py / tests/verify_ota_build.js,
            e exige aprovação 100% no Quality Gate estrito (Chromium 38/53 + OTA Watchdog).
  Camada 3: Se o auto-reparo por IA não resolver e a falha for apenas em patch opcional (Tier 2),
            reverte edições e tenta modo --resilient (mantendo todos os patches críticos Tier 1
            + Quality Gate obrigatório). Se nem Tier 1 passar, aborta sem tocar no OTA ativo e
            gera relatório pronto para abrir Issue no GitHub.
"""
import argparse
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

DIR_HERE = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(DIR_HERE, "dist")
DIAGNOSTICS_PATH = os.path.join(DIST_DIR, "failure_diagnostics.json")
OFFICIAL_CACHE_PATH = os.path.join(DIST_DIR, "official_cache.ipk")
ISSUE_REPORT_PATH = os.path.join(DIST_DIR, "issue_report.md")
BUILD_SCRIPT = os.path.join(DIR_HERE, "build_ota.py")

ALLOWED_EDIT_FILES = {
    "adaptar_ipk_lg2017.py",
    "tests/verify_ota_build.js",
}

FORBIDDEN_PATTERNS_IN_PATCHER = [
    r"\bsubprocess\b",
    r"\bos\.system\b",
    r"\bos\.popen\b",
    r"\b__import__\b",
    r"\beval\s*\(",
    r"\bexec\s*\(",
]

FORBIDDEN_REMOVALS_IN_TESTS = [
    "GATE 1",
    "GATE 3",
    "Failed Chromium 38 boot",
    "Bad scale transform",
    "video.play() missing Promise polyfill",
]


def write_github_output(kv):
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as f:
        for k, v in kv.items():
            clean = str(v).replace("\r", " ").replace("\n", " ").strip()
            f.write(f"{k}={clean}\n")


def run_build(owner, repo, force=False, resilient=False, local_ipk=None, healed_note=""):
    cmd = [sys.executable, BUILD_SCRIPT, "--owner", owner, "--repo", repo, "--no-auto-resilient"]
    if force:
        cmd.append("--force")
    if resilient:
        cmd.append("--resilient")
    if local_ipk and os.path.isfile(local_ipk):
        cmd.extend(["--local-ipk", local_ipk])
    if healed_note:
        cmd.extend(["--healed-note", healed_note])
    print(f"\n[AUTO-HEAL] Executando: {' '.join(cmd)}")
    proc = subprocess.run(cmd)
    return proc.returncode


def read_diagnostics():
    if not os.path.isfile(DIAGNOSTICS_PATH):
        return None
    try:
        with open(DIAGNOSTICS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def extract_patcher_context(diag):
    """Extract only the relevant section of adaptar_ipk_lg2017.py around the failing patch."""
    path = os.path.join(DIR_HERE, "adaptar_ipk_lg2017.py")
    lines = open(path, "r", encoding="utf-8").read().splitlines()
    failed = (diag.get("patchReport") or {}).get("failed") or {}
    patch_id = failed.get("patch_id") or ""
    error_msg = diag.get("error") or ""
    hints = failed.get("hints") or []

    hit_lines = []
    search_terms = [t for t in ([patch_id] + hints) if t and len(t) >= 4]
    if not search_terms and error_msg:
        search_terms = re.findall(r"[A-Za-z_][A-Za-z0-9_]{5,}", error_msg)[:4]

    for i, line in enumerate(lines):
        if patch_id and f'"{patch_id}"' in line:
            hit_lines.append(i)
            break
    if not hit_lines:
        for term in search_terms:
            for i, line in enumerate(lines):
                if term in line:
                    hit_lines.append(i)
                    break
            if hit_lines:
                break

    if hit_lines:
        center = hit_lines[0]
        start = max(0, center - 90)
        end = min(len(lines), center + 90)
    else:
        start, end = 780, min(len(lines), 1020)

    numbered = [f"{idx + 1}: {lines[idx]}" for idx in range(start, end)]
    return "\n".join(numbered)


def extract_test_context(diag):
    """Extract Gate 2 context from tests/verify_ota_build.js when Quality Gate failed."""
    if diag.get("stage") != "quality_gate":
        return ""
    path = os.path.join(DIR_HERE, "tests", "verify_ota_build.js")
    if not os.path.isfile(path):
        return ""
    lines = open(path, "r", encoding="utf-8").read().splitlines()
    start = max(0, 415)
    end = min(len(lines), 545)
    return "\n".join(f"{i + 1}: {lines[i]}" for i in range(start, end))


def build_repair_prompt(diag, attempt_num, prev_error=""):
    failed = (diag.get("patchReport") or {}).get("failed") or {}
    snippets = failed.get("snippets") or []
    snippets_txt = ""
    for idx, sn in enumerate(snippets[:5], 1):
        snippets_txt += (
            f"\n--- Snippet {idx} (hint={sn.get('hint')}, kind={sn.get('kind')}, offset={sn.get('offset')}) ---\n"
            f"{sn.get('code', '')}\n"
        )

    patcher_ctx = extract_patcher_context(diag)
    test_ctx = extract_test_context(diag)
    qg_err = ""
    if diag.get("stage") in ("quality_gate", "syntax"):
        qg_err = f"\nSTDOUT:\n{diag.get('stdout', '')[-2500:]}\nSTDERR:\n{diag.get('stderr', '')[-2500:]}\n"

    prev_txt = f"\nNota da tentativa anterior que falhou:\n{prev_error}\n" if prev_error else ""

    system_msg = (
        "Você é um engenheiro especialista em engenharia reversa de bundles Vite/Babel e manutenção do "
        "adaptador Saimo TV para LG Smart TV 2017 (webOS 3.5 / Chromium 38-53). "
        "Sua tarefa é produzir uma correção cirúrgica e mínima para adaptar o projeto à nova versão oficial do Saimo TV.\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "1. Responda EXCLUSIVAMENTE com um objeto JSON válido (sem markdown extra fora do JSON) no formato:\n"
        '   {"summary": "breve resumo em português", "edits": [{"file": "adaptar_ipk_lg2017.py", "search": "trecho exato atual", "replace": "trecho corrigido"}]}\n'
        "2. Você só pode editar 'adaptar_ipk_lg2017.py' e (somente se a semântica do DOM/teste mudou legitimamente na nova versão oficial) 'tests/verify_ota_build.js'.\n"
        "3. Cada campo 'search' DEVE copiar EXATAMENTE o texto atual (sem números de linha) e ser único no arquivo.\n"
        "4. Prefira os helpers estruturais já existentes (find_class_method, replace_class_method, find_function_decl) e mantenha retrocompatibilidade com versões anteriores quando possível.\n"
        "5. NUNCA enfraqueça ou remova o Quality Gate (GATE 1 Chromium 38, escala GPU 1280x720, GATE 3 OTA Loader).\n"
        "6. Todo código JS injetado DEVE ser estritamente compatível com ES5 / Chromium 38 (use var, function(){}, sem optional chaining/nullish coalescing fora de strings já existentes)."
    )

    user_msg = (
        f"Tentativa {attempt_num} de auto-reparo para Saimo TV oficial v{diag.get('officialVersion')} ({diag.get('tag')}).\n"
        f"Etapa que falhou: {diag.get('stage')}\n"
        f"Erro: {diag.get('error')}\n"
        f"Patch que falhou: {failed.get('patch_id', 'N/A')} (tier={failed.get('tier', 'N/A')})\n"
        f"Símbolos detectados no novo saimo-tv.js: {json.dumps((diag.get('patchReport') or {}).get('symbols') or {}, ensure_ascii=False)}\n"
        f"{prev_txt}"
        f"{qg_err}"
        f"\n=== TRECHOS DO NOVO saimo-tv.js OFICIAL ==={snippets_txt or ' (nenhum snippet extraído)'}\n"
        f"\n=== TRECHO RELEVANTE DE adaptar_ipk_lg2017.py (com nº de linha apenas para referência — NÃO inclua nº de linha no JSON) ===\n"
        f"{patcher_ctx}\n"
    )
    if test_ctx:
        user_msg += (
            f"\n=== TRECHO RELEVANTE DE tests/verify_ota_build.js (NÃO inclua nº de linha no JSON) ===\n"
            f"{test_ctx}\n"
        )
    return system_msg, user_msg


def _extract_json_object(text):
    text = (text or "").strip()
    # Strip markdown code fences if present
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if m:
        text = m.group(1).strip()
    else:
        first = text.find("{")
        last = text.rfind("}")
        if first >= 0 and last > first:
            text = text[first : last + 1]
    return json.loads(text)


def call_gemini_api(api_key, system_msg, user_msg):
    models = ["gemini-2.5-pro", "gemini-2.5-flash"]
    last_err = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system_msg}]},
            "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            return f"gemini/{model}", _extract_json_object(text)
        except Exception as exc:
            last_err = exc
            print(f"[AUTO-HEAL] Gemini {model} indisponível/falhou: {exc}")
    raise RuntimeError(f"Gemini API falhou: {last_err}")


# Limite de entrada do GitHub Models no plano gratuito: ~8 mil tokens por pedido nos modelos maiores.
# Código JS/Python minificado rende ~3 caracteres por token, então o pedido inteiro fica abaixo de ~22 mil caracteres.
GH_MODELS_MAX_PROMPT_CHARS = int(os.environ.get("GH_MODELS_MAX_PROMPT_CHARS", "22000"))


def _fit_prompt(system_msg, user_msg, max_chars):
    """Corta o meio do pedido (trechos de contexto) quando ele passa do limite do provedor."""
    total = len(system_msg) + len(user_msg)
    if total <= max_chars:
        return user_msg, False
    room = max(4000, max_chars - len(system_msg) - 200)
    head = int(room * 0.65)
    tail = room - head
    cut = user_msg[:head] + "\n\n[... contexto cortado para caber no limite do provedor ...]\n\n" + user_msg[-tail:]
    return cut, True


def _post_json(url, payload, headers, timeout=120):
    """POST que sempre devolve (status, corpo_texto), inclusive em erro HTTP."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace"), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            pass
        return exc.code, body, dict(exc.headers or {})


def _preview(txt, n=300):
    txt = (txt or "").replace("\n", " ").strip()
    return (txt[:n] + "...") if len(txt) > n else (txt or "(vazio)")


def call_github_models(token, system_msg, user_msg, models=None):
    models = models or ["openai/gpt-4.1", "openai/gpt-4o", "openai/gpt-4o-mini"]
    url = os.environ.get("GH_MODELS_URL", "https://models.github.ai/inference/chat/completions")
    user_msg, cortado = _fit_prompt(system_msg, user_msg, GH_MODELS_MAX_PROMPT_CHARS)
    print(f"[AUTO-HEAL] GitHub Models: pedido com {len(system_msg) + len(user_msg)} caracteres"
          f"{' (cortado para caber no limite)' if cortado else ''}.")
    last_err = None
    for model in models:
        payload = {
            "model": model,
            "temperature": 0.1,
            "max_tokens": 4000,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            status, body, resp_headers = _post_json(url, payload, headers)
        except Exception as exc:
            last_err = f"{model}: falha de rede ({exc})"
            print(f"[AUTO-HEAL] GitHub Models {model}: falha de rede: {exc}")
            continue
        if status != 200:
            limite = {k: v for k, v in resp_headers.items() if k.lower().startswith(("x-ratelimit", "retry-after"))}
            last_err = f"{model}: HTTP {status} {_preview(body, 200)}"
            print(f"[AUTO-HEAL] GitHub Models {model}: HTTP {status} · corpo: {_preview(body)}"
                  + (f" · limites: {limite}" if limite else ""))
            continue
        try:
            data = json.loads(body)
        except Exception:
            last_err = f"{model}: resposta HTTP 200 não é JSON ({_preview(body, 120)})"
            print(f"[AUTO-HEAL] GitHub Models {model}: HTTP 200 mas o corpo não é JSON: {_preview(body)}")
            continue
        choice = (data.get("choices") or [{}])[0]
        finish = choice.get("finish_reason")
        content = (choice.get("message") or {}).get("content")
        usage = data.get("usage") or {}
        if not content:
            last_err = f"{model}: resposta vazia (finish_reason={finish})"
            print(f"[AUTO-HEAL] GitHub Models {model}: resposta vazia · finish_reason={finish} · uso={usage}"
                  f" · filtros={choice.get('content_filter_results') or data.get('prompt_filter_results') or '-'}")
            continue
        try:
            plan = _extract_json_object(content)
        except Exception as exc:
            last_err = f"{model}: conteúdo não é JSON válido ({exc}; finish_reason={finish})"
            print(f"[AUTO-HEAL] GitHub Models {model}: conteúdo não é JSON (finish_reason={finish}, uso={usage}): {_preview(content)}")
            continue
        print(f"[AUTO-HEAL] GitHub Models {model}: OK · finish_reason={finish} · uso={usage}")
        return f"github-models/{model}", plan
    raise RuntimeError(f"GitHub Models falhou: {last_err}")


def ping_ai():
    """Teste rápido do provedor de IA (sem mexer em nada): python3 auto_heal_ota.py --ping-ai"""
    sys_msg = "Responda apenas com um objeto JSON."
    usr_msg = 'Responda exatamente {"ok": true, "modelo": "<seu nome>"}.'
    ok = False
    if os.environ.get("GEMINI_API_KEY", "").strip():
        try:
            prov, plan = call_gemini_api(os.environ["GEMINI_API_KEY"].strip(), sys_msg, usr_msg)
            print(f"[PING-IA] Gemini OK ({prov}): {plan}")
            ok = True
        except Exception as exc:
            print(f"[PING-IA] Gemini falhou: {exc}")
    else:
        print("[PING-IA] GEMINI_API_KEY não configurada (opcional).")
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        # Rede do runner: outros hosts respondem normalmente? (para separar bloqueio de rede de problema da API)
        for teste in ("https://api.github.com/zen", "https://generativelanguage.googleapis.com/v1beta/models",
                      "https://models.inference.ai.azure.com/models", "https://models.github.ai/"):
            try:
                with urllib.request.urlopen(urllib.request.Request(teste, headers={"User-Agent": "saimo-ota"}), timeout=30) as resp:
                    print(f"[PING-IA] rede {teste}: HTTP {resp.status} · {resp.headers.get('Content-Type')} · server={resp.headers.get('Server')} · {_preview(resp.read().decode('utf-8', 'replace'), 100)}")
            except urllib.error.HTTPError as exc:
                print(f"[PING-IA] rede {teste}: HTTP {exc.code} · server={exc.headers.get('Server') if exc.headers else '-'} · {_preview(exc.read().decode('utf-8', 'replace'), 100)}")
            except Exception as exc:
                print(f"[PING-IA] rede {teste}: falha {exc}")
        print(f"[PING-IA] proxies no ambiente: { {k: v for k, v in os.environ.items() if 'proxy' in k.lower()} or 'nenhum' }")
        # Diagnóstico bruto: catálogo de modelos e uma chamada mínima, com cabeçalhos da resposta
        for ver in ("2022-11-28", "2026-03-10"):
            hdr = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": ver}
            try:
                req = urllib.request.Request("https://models.github.ai/catalog/models", headers=hdr)
                with urllib.request.urlopen(req, timeout=60) as resp:
                    body = resp.read().decode("utf-8", "replace")
                    print(f"[PING-IA] catálogo (API {ver}): HTTP {resp.status} · {resp.headers.get('Content-Type')} · {_preview(body, 160)}")
            except urllib.error.HTTPError as exc:
                print(f"[PING-IA] catálogo (API {ver}): HTTP {exc.code} · {_preview(exc.read().decode('utf-8', 'replace'), 200)}")
            except Exception as exc:
                print(f"[PING-IA] catálogo (API {ver}): falha {exc}")
            st, body, rh = _post_json(
                os.environ.get("GH_MODELS_URL", "https://models.github.ai/inference/chat/completions"),
                {"model": "openai/gpt-4o-mini", "messages": [{"role": "user", "content": "diga oi"}]},
                dict(hdr, **{"Content-Type": "application/json"}),
            )
            print(f"[PING-IA] chat bruto (API {ver}): HTTP {st} · Content-Type={rh.get('Content-Type') or rh.get('content-type')}"
                  f" · cabeçalhos={ {k: v for k, v in rh.items() if k.lower() in ('server', 'x-github-request-id', 'content-length', 'via', 'x-ms-request-id', 'location')} }"
                  f" · corpo={_preview(body, 200)}")
        for model in ["openai/gpt-4.1", "openai/gpt-4o-mini"]:
            try:
                prov, plan = call_github_models(token, sys_msg, usr_msg, models=[model])
                print(f"[PING-IA] GitHub Models OK ({prov}): {plan}")
                ok = True
            except Exception as exc:
                print(f"[PING-IA] GitHub Models {model} falhou: {exc}")
    else:
        print("[PING-IA] GITHUB_TOKEN ausente.")
    return 0 if ok else 1


def request_ai_fix(system_msg, user_msg):
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    if gemini_key:
        try:
            return call_gemini_api(gemini_key, system_msg, user_msg)
        except Exception as exc:
            print(f"[AUTO-HEAL] Fallback de Gemini para GitHub Models: {exc}")
    if gh_token:
        return call_github_models(gh_token, system_msg, user_msg)
    raise RuntimeError("Nenhum provedor de IA disponível (GEMINI_API_KEY e GITHUB_TOKEN ausentes).")


def validate_and_apply_edits(plan):
    edits = plan.get("edits")
    if not isinstance(edits, list) or not edits:
        raise RuntimeError("Resposta da IA não trouxe nenhuma edição válida.")

    # Read originals in memory first for atomic validation
    file_contents = {}
    for rel in ALLOWED_EDIT_FILES:
        abs_p = os.path.join(DIR_HERE, rel)
        if os.path.isfile(abs_p):
            file_contents[rel] = open(abs_p, "r", encoding="utf-8").read()

    updated = dict(file_contents)
    touched = set()

    for idx, ed in enumerate(edits):
        rel = re.sub(r"^\./+", "", str(ed.get("file") or "").replace("\\", "/"))
        search = ed.get("search")
        replace = ed.get("replace")
        if rel not in ALLOWED_EDIT_FILES:
            raise RuntimeError(f"Edição #{idx + 1} tentou modificar arquivo proibido: {rel}")
        if not isinstance(search, str) or not search or not isinstance(replace, str):
            raise RuntimeError(f"Edição #{idx + 1} tem search/replace inválido.")
        cur = updated.get(rel, "")
        count = cur.count(search)
        if count != 1:
            raise RuntimeError(f"Edição #{idx + 1} em {rel}: trecho 'search' encontrado {count}x (esperado exatamente 1).")

        if rel == "adaptar_ipk_lg2017.py":
            for pat in FORBIDDEN_PATTERNS_IN_PATCHER:
                if re.search(pat, replace) and not re.search(pat, search):
                    raise RuntimeError(f"Edição #{idx + 1} bloqueada pela política de segurança ({pat}).")

        new_txt = cur.replace(search, replace, 1)
        if rel == "tests/verify_ota_build.js":
            for marker in FORBIDDEN_REMOVALS_IN_TESTS:
                if marker in cur and marker not in new_txt:
                    raise RuntimeError(f"Edição #{idx + 1} bloqueada: tentou remover guarda crítica '{marker}' do Quality Gate.")

        updated[rel] = new_txt
        touched.add(rel)

    # Write updated files and validate syntax immediately
    for rel in touched:
        abs_p = os.path.join(DIR_HERE, rel)
        with open(abs_p, "w", encoding="utf-8", newline="\n") as f:
            f.write(updated[rel])

    if "adaptar_ipk_lg2017.py" in touched:
        py_compile.compile(os.path.join(DIR_HERE, "adaptar_ipk_lg2017.py"), doraise=True)
    if "tests/verify_ota_build.js" in touched:
        node_bin = shutil.which("node")
        if node_bin:
            chk = subprocess.run([node_bin, "--check", os.path.join(DIR_HERE, "tests", "verify_ota_build.js")], capture_output=True, text=True)
            if chk.returncode != 0:
                raise RuntimeError(f"Sintaxe JS inválida em tests/verify_ota_build.js:\n{chk.stderr}")

    return sorted(touched)


def write_issue_report(title, body):
    os.makedirs(DIST_DIR, exist_ok=True)
    with open(ISSUE_REPORT_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# {title}\n\n{body}\n")


def main():
    parser = argparse.ArgumentParser(description="Auto-Healing OTA Orchestrator (Saimo TV LG 2017)")
    parser.add_argument("--owner", default="alex000111")
    parser.add_argument("--repo", default="saimo-tv-lg2017-ota")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--local-ipk", default=None)
    parser.add_argument("--max-ai-attempts", type=int, default=2)
    parser.add_argument("--no-ai", action="store_true", help="Desativa Camada 2 (IA), testando apenas Camada 1 + Camada 3")
    parser.add_argument("--ping-ai", action="store_true", help="Só testa a conexão com os provedores de IA e sai")
    args = parser.parse_args()

    if args.ping_ai:
        return ping_ai()

    # Layer 1: Standard strict build (structural patcher + full Quality Gate)
    rc = run_build(args.owner, args.repo, force=args.force, resilient=False, local_ipk=args.local_ipk)
    if rc == 0:
        write_github_output({"healed": "false", "needs_issue": "false"})
        return 0

    diag = read_diagnostics()
    if not diag:
        print("[AUTO-HEAL] Build falhou antes da etapa de adaptação (ex.: erro de rede/download). Abortando sem publicar.")
        write_github_output({"healed": "false", "needs_issue": "false"})
        return rc

    cached_ipk = diag.get("cachedIpk") or OFFICIAL_CACHE_PATH
    official_ver = diag.get("officialVersion") or "desconhecida"
    failed_info = (diag.get("patchReport") or {}).get("failed") or {}

    # Save exact backup of allowed files so we can always revert cleanly
    backups = {}
    for rel in ALLOWED_EDIT_FILES:
        abs_p = os.path.join(DIR_HERE, rel)
        if os.path.isfile(abs_p):
            backups[rel] = open(abs_p, "r", encoding="utf-8").read()

    def restore_backups():
        for rel, content in backups.items():
            abs_p = os.path.join(DIR_HERE, rel)
            with open(abs_p, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)

    # Layer 2: AI Auto-Repair (verified by 100% STRICT build + ALL 3 Quality Gates!)
    ai_notes = []
    if not args.no_ai and (os.environ.get("GEMINI_API_KEY") or os.environ.get("GITHUB_TOKEN")):
        print(f"\n==============================================================")
        print(f"  [CAMADA 2] INICIANDO AUTO-REPARO POR IA PARA v{official_ver}")
        print(f"==============================================================")
        prev_err = ""
        cur_diag = diag
        for attempt in range(1, max(1, args.max_ai_attempts) + 1):
            try:
                sys_msg, usr_msg = build_repair_prompt(cur_diag, attempt, prev_error=prev_err)
                provider, plan = request_ai_fix(sys_msg, usr_msg)
                summary = str(plan.get("summary") or f"Auto-reparo para v{official_ver}").strip()
                print(f"[AUTO-HEAL] Tentativa {attempt} ({provider}): {summary}")
                touched = validate_and_apply_edits(plan)
                print(f"[AUTO-HEAL] Edições aplicadas em: {', '.join(touched)}. Rodando Quality Gate ESTRITO...")

                rc_heal = run_build(
                    args.owner,
                    args.repo,
                    force=True,
                    resilient=False,
                    local_ipk=cached_ipk,
                    healed_note=f"{summary} (via {provider})",
                )
                if rc_heal == 0:
                    print(f"\n[AUTO-HEAL SUCESSO] v{official_ver} corrigida automaticamente ({provider}) e aprovada 100% no Quality Gate!")
                    write_github_output({
                        "healed": "true",
                        "heal_summary": f"{summary} ({provider})",
                        "healed_files": " ".join(touched),
                        "needs_issue": "false",
                    })
                    return 0

                next_diag = read_diagnostics()
                prev_err = (next_diag or {}).get("error") or "Quality Gate ou patch ainda falhou."
                ai_notes.append(f"Tentativa {attempt} ({provider}): {prev_err}")
                if next_diag:
                    cur_diag = next_diag
                else:
                    restore_backups()
            except Exception as exc:
                prev_err = str(exc)
                ai_notes.append(f"Tentativa {attempt}: {exc}")
                print(f"[AUTO-HEAL] Tentativa {attempt} falhou: {exc}")
                restore_backups()

        # AI attempts did not pass strict Quality Gate -> restore clean files before Layer 3
        print("[AUTO-HEAL] Auto-reparo por IA não atingiu 100% no Quality Gate estrito. Restaurando arquivos originais...")
        restore_backups()

    # Layer 3: Resilient Tier-2 Graceful Degradation (ONLY if failure wasn't Tier 1 critical!)
    failed_tier = failed_info.get("tier", 2)
    if failed_tier != 1 and os.path.isfile(cached_ipk):
        print(f"\n==============================================================")
        print(f"  [CAMADA 3] MODO RESILIENTE PARA v{official_ver} (Tier 1 crítico obrigatório)")
        print(f"==============================================================")
        rc_res = run_build(
            args.owner,
            args.repo,
            force=args.force,
            resilient=True,
            local_ipk=cached_ipk,
        )
        if rc_res == 0:
            degraded_note = (
                f"A atualização **Saimo TV v{official_ver}** foi publicada em **modo resiliente** "
                f"(todos os patches críticos LG 2017 e os 3 Quality Gates passaram), mas um ou mais patches opcionais "
                f"(Tier 2) precisaram ser pulados porque o código oficial mudou.\n\n"
                f"- **Erro original:** `{diag.get('error')}`\n"
                f"- **Tentativas de auto-reparo IA:**\n"
                + ("\n".join(f"  - {n}" for n in ai_notes) if ai_notes else "  - Não executado / sem token")
            )
            write_issue_report(f"[OTA Resiliente] Saimo TV v{official_ver}: patch opcional pulado", degraded_note)
            write_github_output({
                "healed": "false",
                "needs_issue": "true",
                "issue_title": f"[OTA Resiliente] Saimo TV v{official_ver}: revisão de patch opcional",
                "issue_body_file": ISSUE_REPORT_PATH,
            })
            return 0

    # Complete safe abort (TV remains 100% protected on previous working OTA!)
    fail_body = (
        f"O robô OTA detectou a nova versão oficial **Saimo TV v{official_ver}**, mas não foi possível adaptar com "
        f"segurança. **O OTA ativo na sua TV NÃO foi alterado** e continua funcionando na versão anterior.\n\n"
        f"- **Etapa:** `{diag.get('stage')}`\n"
        f"- **Erro:** `{diag.get('error')}`\n"
        f"- **Patch:** `{failed_info.get('patch_id', 'N/A')}` (Tier {failed_tier})\n"
        f"- **Tentativas de auto-reparo IA:**\n"
        + ("\n".join(f"  - {n}" for n in ai_notes) if ai_notes else "  - Nenhuma")
    )
    write_issue_report(f"[OTA Bloqueado] Saimo TV v{official_ver} requer revisão", fail_body)
    write_github_output({
        "healed": "false",
        "needs_issue": "true",
        "issue_title": f"[OTA Falhou] Saimo TV v{official_ver} requer ajuste no patcher",
        "issue_body_file": ISSUE_REPORT_PATH,
    })
    return 1


if __name__ == "__main__":
    sys.exit(main())
