#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Achado:
    linha: int
    severidade: str  # CRITICO | AVISO
    categoria: str
    regra: str
    mensagem: str
    correcao: str


@dataclass
class InfoArquivo:
    caminho: Path
    rel: Path
    tipo: str  # php | htaccess | js | html | css
    texto: str
    sem_comentarios: str
    linhas: list[str]
    includes: list[Path]


IGNORAR_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    "vendor",
    "phpmailer",
    "temp_lotes",
    "dist",
    "build",
    ".next",
}

EXTENSOES_PHP = {".php", ".phtml"}
EXTENSOES_JS = {".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx"}
EXTENSOES_HTML = {".html", ".htm"}
EXTENSOES_CSS = {".css"}

EXTENSOES_BANCO = {".sqlite", ".sqlite3", ".db"}
EXTENSOES_LIXO = {".bak", ".old", ".sql", ".zip", ".rar", ".tar", ".gz"}
NOMES_LIXO = {"teste.php", "test.php", "info.php", "phpinfo.php"}


def suporta_cores() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if not sys.stdout.isatty():
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
                return True
        except Exception:
            return False
    return True


def pintar(texto: str, cor: str, ativo: bool) -> str:
    if not ativo:
        return texto
    codigos = {
        "verde": "\033[92m",
        "amarelo": "\033[93m",
        "vermelho": "\033[91m",
        "ciano": "\033[96m",
        "cinza": "\033[90m",
        "negrito": "\033[1m",
        "branco": "\033[1;97m",
        "reset": "\033[0m",
    }
    return f"{codigos.get(cor, '')}{texto}{codigos['reset']}"


def exibir_banner(cores: bool) -> None:
    banner = r"""
     █████╗ ██╗  ██╗ █████╗ ███╗   ██╗
    ██╔══██╗██║ ██╔╝██╔══██╗████╗  ██║
    ███████║█████╔╝ ███████║██╔██╗ ██║
    ██╔══██║██╔═██╗ ██╔══██║██║╚██╗██║
    ██║  ██║██║  ██╗██║  ██║██║ ╚████║
    ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═══╝
    """
    print("\n")
    for linha in banner.split("\n"):
        if linha.strip():
            print(pintar(linha.center(75), "ciano", cores))

    print(pintar("I N V E S T I G A Ç Õ E S".center(75), "branco", cores))
    print("\n" + pintar("=" * 75, "verde", cores))
    print(pintar(" AUDITOR DE SEGURANÇA & QUALIDADE WEB ".center(75), "branco", cores))
    print(pintar("=" * 75, "verde", cores))
    print(pintar(" Suporte: PHP | JS/TS | HTML | CSS | .htaccess\n".center(75), "cinza", cores))


def desenhar_barra(
    etapa: str,
    atual: int,
    total: int,
    detalhe: str,
    cores: bool,
    cor_final: str = "verde",
) -> None:
    if not sys.stdout.isatty():
        return
    largura = 24
    total = max(total, 1)
    frac = min(1.0, atual / total)
    preenchido = int(largura * frac)
    restante = largura - preenchido
    pct = int(frac * 100)

    cor_traco = cor_final if pct == 100 else "amarelo"
    barra = pintar("─" * preenchido, cor_traco, cores) + pintar("·" * restante, "cinza", cores)
    detalhe_curto = (detalhe[:34] + "...") if len(detalhe) > 37 else detalhe

    linha = (
        f"\r  {pintar(etapa.ljust(28), 'ciano', cores)} "
        f"{pintar('[', 'cinza', cores)}{barra}{pintar(']', 'cinza', cores)} "
        f"{pct:3d}%  {pintar(detalhe_curto.ljust(38), 'cinza' if pct < 100 else cor_final, cores)}"
    )
    sys.stdout.write(linha)
    sys.stdout.flush()
    if atual >= total:
        sys.stdout.write("\n")
        sys.stdout.flush()


def detectar_tipo_arquivo(arq: Path) -> str:
    if arq.name == ".htaccess":
        return "htaccess"
    ext = arq.suffix.lower()
    if ext in EXTENSOES_PHP:
        return "php"
    if ext in EXTENSOES_JS:
        return "js"
    if ext in EXTENSOES_HTML:
        return "html"
    if ext in EXTENSOES_CSS:
        return "css"
    return "outro"


def strip_php_comments(code: str) -> str:
    def replacer(match: re.Match) -> str:
        return "\n" * match.group(0).count("\n")

    pattern = re.compile(r"/\*[\s\S]*?\*/|(?<!:)//[^\r\n]*|#(?![\[])[^\r\n]*", re.MULTILINE)
    return pattern.sub(replacer, code)


def strip_js_css_comments(code: str) -> str:
    def replacer(match: re.Match) -> str:
        return "\n" * match.group(0).count("\n")

    pattern = re.compile(r"/\*[\s\S]*?\*/|(?<!:)//[^\r\n]*", re.MULTILINE)
    return pattern.sub(replacer, code)


def strip_html_comments(code: str) -> str:
    def replacer(match: re.Match) -> str:
        return "\n" * match.group(0).count("\n")

    pattern = re.compile(r"<!--[\s\S]*?-->", re.MULTILINE)
    return pattern.sub(replacer, code)


def strip_htaccess_comments(text: str) -> str:
    linhas = [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]
    return "\n".join(linhas).lower()


def find_line(code: str, pos: int) -> int:
    return code.count("\n", 0, max(0, pos)) + 1


def extrair_includes(arq: Path, sem_comentarios: str, mapa_arquivos: dict[Path, Path]) -> list[Path]:
    resolvidos: list[Path] = []
    padrao = re.compile(
        r"""\b(?:require_once|require|include_once|include)\s*\(?\s*(?:__DIR__\s*\.\s*)?['"]([^'"]+)['"]\s*\)?\s*;""",
        re.IGNORECASE,
    )
    for m in padrao.finditer(sem_comentarios):
        alvo_str = m.group(1).lstrip("/\\")
        candidato = (arq.parent / alvo_str).resolve()
        if candidato in mapa_arquivos:
            resolvidos.append(candidato)
        else:
            for conhecido in mapa_arquivos:
                if conhecido.name == Path(alvo_str).name:
                    resolvidos.append(conhecido)
    return resolvidos


def fechar_grafo_includes(raiz_arq: Path, infos: dict[Path, InfoArquivo]) -> str:
    visitados: set[Path] = set()
    pilha: list[Path] = [raiz_arq]
    blocos: list[str] = []

    while pilha:
        atual = pilha.pop()
        if atual in visitados or atual not in infos:
            continue
        visitados.add(atual)
        info = infos[atual]
        blocos.append(info.sem_comentarios)
        for inc in info.includes:
            if inc not in visitados:
                pilha.append(inc)

    return "\n".join(blocos)


def checar_sintaxe_php(arq: Path, php_bin: str) -> Achado | None:
    try:
        proc = subprocess.run([php_bin, "-l", str(arq)], capture_output=True, text=True, timeout=5)
    except Exception:
        return None

    if proc.returncode != 0:
        saida = (proc.stderr or proc.stdout or "Erro de sintaxe PHP.").strip().splitlines()
        msg = saida[0] if saida else "Erro de sintaxe PHP."
        m_linha = re.search(r"on line (\d+)", msg)
        linha = int(m_linha.group(1)) if m_linha else 1
        return Achado(
            linha,
            "CRITICO",
            "Sintaxe",
            "PHP_SYNTAX_ERROR",
            f"Erro de sintaxe detectado pelo `php -l`: {msg}",
            "Corrija o erro de sintaxe na linha indicada antes de subir o arquivo.",
        )
    return None


def checar_sintaxe_js(arq: Path, node_bin: str) -> Achado | None:
    if arq.suffix.lower() not in {".js", ".mjs", ".cjs"}:
        return None
    try:
        proc = subprocess.run([node_bin, "--check", str(arq)], capture_output=True, text=True, timeout=5)
    except Exception:
        return None

    if proc.returncode != 0:
        saida = (proc.stderr or proc.stdout or "Erro de sintaxe JS.").strip().splitlines()
        msg = saida[-1] if saida else "Erro de sintaxe JS."
        m_linha = re.search(r":(\d+)\b", saida[0] if saida else "")
        linha = int(m_linha.group(1)) if m_linha else 1
        return Achado(
            linha,
            "CRITICO",
            "Sintaxe",
            "JS_SYNTAX_ERROR",
            f"Erro de sintaxe detectado pelo `node --check`: {msg}",
            "Corrija o erro de sintaxe JavaScript antes de publicar.",
        )
    return None


def htaccess_bloqueia(htaccess_limpo: str, padrao_alvo: str) -> bool:
    if not htaccess_limpo:
        return False
    tem_regra_negacao = bool(re.search(r"require\s+all\s+denied|deny\s+from\s+all|\[[^\]]*f[^\]]*\]", htaccess_limpo))
    tem_alvo = bool(re.search(rf"(?:filesmatch|files|rewriterule)[^\n]*{padrao_alvo}", htaccess_limpo))
    return tem_regra_negacao and tem_alvo


def auditar_autenticacao_acesso(info: InfoArquivo, infos: dict[Path, InfoArquivo]) -> list[Achado]:
    if info.tipo != "php":
        return []

    achados: list[Achado] = []
    sem_comentarios = info.sem_comentarios
    contexto_completo = fechar_grafo_includes(info.caminho, infos)
    nome_lower = info.caminho.name.lower()

    tem_sessao = "$_SESSION" in contexto_completo or "session_start" in contexto_completo
    tem_csrf = bool(re.search(r"csrf|hash_equals|random_bytes|verify_csrf_token", contexto_completo, re.I))

    if "$_POST" in sem_comentarios or "php://input" in sem_comentarios:
        if not tem_sessao:
            achados.append(
                Achado(
                    1,
                    "CRITICO",
                    "Autenticacao",
                    "AUTH_SESSION_MISSING",
                    "Recebe dados POST/JSON sem sessão ativa/validada no arquivo ou nos includes.",
                    "Inclua a checagem de sessão (`session_start()` + validação de `$_SESSION['logado']`) no topo.",
                )
            )

        if not tem_csrf:
            if any(k in nome_lower for k in ("login", "auth", "index")):
                achados.append(
                    Achado(
                        1,
                        "AVISO",
                        "Autenticacao",
                        "LOGIN_CSRF_CHECK",
                        "Endpoint de acesso/login sem token CSRF visível.",
                        "Adicione um token CSRF de sessão validado com `hash_equals()` no formulário de login.",
                    )
                )
            else:
                achados.append(
                    Achado(
                        1,
                        "CRITICO",
                        "Autenticacao",
                        "CSRF_CHECK_MISSING",
                        "Recebe dados sem validação de token CSRF / `hash_equals`.",
                        "Valide `$_POST['csrf_token']` (ou header `X-CSRF-Token`) com `hash_equals($_SESSION['csrf_token'], ...)`.",
                    )
                )

        if any(k in nome_lower for k in ("login", "auth")) and "session_regenerate_id" not in contexto_completo:
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Autenticacao",
                    "SESSION_REGENERATE",
                    "Fluxo de login sem `session_regenerate_id(true)`.",
                    "Chame `session_regenerate_id(true);` imediatamente após validar usuário e senha.",
                )
            )

    escreve_banco = bool(re.search(r"\b(?:INSERT\s+INTO|UPDATE\s+\w+|DELETE\s+FROM)\b", sem_comentarios, re.I))
    exporta_dados = bool(re.search(r"(?:Content-Disposition\s*:\s*attachment|\bfputcsv\s*\()", sem_comentarios, re.I))

    if escreve_banco and not tem_sessao:
        achados.append(
            Achado(
                1,
                "CRITICO",
                "Autenticacao",
                "UNAUTHENTICATED_DB_WRITE",
                "Executa escrita no banco sem checagem de sessão (`$_SESSION`).",
                "Bloqueie o acesso de usuários não autenticados antes de executar `INSERT`/`UPDATE`/`DELETE`.",
            )
        )

    if exporta_dados and not tem_sessao:
        achados.append(
            Achado(
                1,
                "AVISO",
                "Autenticacao",
                "UNAUTHENTICATED_EXPORT",
                "Exporta dados/arquivos sem checagem de sessão (`$_SESSION`).",
                "Exija sessão autenticada antes de liberar o download dos dados.",
            )
        )

    return achados


def auditar_taint_basico(linhas: list[str], sem_comentarios: str) -> list[Achado]:
    achados: list[Achado] = []
    vars_sujas: set[str] = set()

    padrao_assign = re.compile(r"\$([a-zA-Z_]\w*)\s*=\s*([^;]+);")
    for m in padrao_assign.finditer(sem_comentarios):
        var_nome, expr = m.group(1), m.group(2)
        if re.search(r"\$_(?:GET|POST|REQUEST)\b", expr):
            if not re.search(r"\b(?:intval|floatval|boolval|htmlspecialchars|basename)\s*\(|\(\s*(?:int|float|bool)\s*\)", expr):
                vars_sujas.add(var_nome)

    if not vars_sujas:
        return achados

    regex_vars = r"\$(?:" + "|".join(re.escape(v) for v in sorted(vars_sujas)) + r")\b"
    for idx_linha, linha in enumerate(linhas, start=1):
        if not re.search(regex_vars, linha):
            continue

        if re.search(r"\b(?:fopen|file_get_contents|file_put_contents|unlink|readfile|include|require)\s*\(", linha):
            if "basename" not in linha:
                achados.append(
                    Achado(
                        idx_linha,
                        "CRITICO",
                        "Seguranca",
                        "TAINTED_PATH_TRAVERSAL",
                        "Variável vinda de entrada externa usada em operação de arquivo/include.",
                        "Valide contra uma lista branca ou sanitize o nome com `basename()` antes de acessar o arquivo.",
                    )
                )

        if re.search(r"(?:->query|mysqli_query|->exec)\s*\(", linha):
            achados.append(
                Achado(
                    idx_linha,
                    "CRITICO",
                    "Seguranca",
                    "TAINTED_SQL",
                    "Variável vinda de entrada externa usada diretamente em query SQL.",
                    "Troque por prepared statements (`$pdo->prepare(...)` com `?` ou parâmetros nomeados).",
                )
            )

        if ("<?=" in linha or "echo " in linha) and "<" in linha:
            if not re.search(r"htmlspecialchars|json_encode|intval|\(int\)", linha):
                achados.append(
                    Achado(
                        idx_linha,
                        "AVISO",
                        "Seguranca",
                        "TAINTED_XSS",
                        "Variável vinda de entrada externa impressa em HTML sem escape.",
                        "Envolva a variável com `htmlspecialchars($var, ENT_QUOTES, 'UTF-8')`.",
                    )
                )

    return achados


def auditar_seguranca_js(info: InfoArquivo) -> list[Achado]:
    achados: list[Achado] = []
    sem = info.sem_comentarios

    regras_criticas = [
        (r"\beval\s*\(", "JS_EVAL", "Uso de `eval()` em JavaScript.", "Remova `eval()` e use `JSON.parse()` ou lógica explícita."),
        (r"\bnew\s+Function\s*\(", "JS_NEW_FUNCTION", "Uso de `new Function()` (equivalente a `eval`).", "Reescreva sem compilação dinâmica de strings."),
        (r"\b(?:setTimeout|setInterval)\s*\(\s*['\"`]", "JS_TIMER_STRING", "`setTimeout`/`setInterval` recebendo string.", "Passe uma função/arrow function em vez de string."),
        (r"\bdocument\.write\s*\(", "JS_DOCUMENT_WRITE", "Uso de `document.write()` (risco de XSS e bloqueio de renderização).", "Use `document.createElement()` e `textContent`."),
        (r"['\"]AIza[0-9A-Za-z\-_]{30,}['\"]", "JS_HARDCODED_API_KEY", "Chave de API do Google exposta no front-end/JS.", "Mova a chamada para o back-end PHP e nunca exponha chaves no JS."),
        (r"['\"](?:sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,})['\"]", "JS_HARDCODED_TOKEN", "Token secreto (OpenAI/GitHub) exposto no JS.", "Remova imediatamente do front-end e mova para o back-end."),
        (r"rejectUnauthorized\s*:\s*false", "JS_TLS_DISABLED", "Verificação TLS desabilitada (`rejectUnauthorized: false`).", "Remova ou defina como `true`."),
    ]
    for padrao, regra, msg, corr in regras_criticas:
        for m in re.finditer(padrao, sem):
            achados.append(Achado(find_line(sem, m.start()), "CRITICO", "Seguranca JS", regra, msg, corr))

    regras_aviso = [
        (r"\.(?:innerHTML|outerHTML)\s*=", "JS_INNER_HTML", "Atribuição direta a `innerHTML`/`outerHTML` (risco de DOM XSS).", "Prefira `textContent` ou sanitize o HTML antes de injetar."),
        (r"\.insertAdjacentHTML\s*\(", "JS_INSERT_ADJACENT_HTML", "Uso de `insertAdjacentHTML()` (risco de DOM XSS).", "Sanitize o conteúdo ou monte os nós via DOM API."),
        (r"dangerouslySetInnerHTML", "JS_DANGEROUS_HTML", "Uso de `dangerouslySetInnerHTML`.", "Garanta sanitização (ex: DOMPurify) antes de renderizar."),
        (r"(?:localStorage|sessionStorage)\.setItem\s*\(\s*['\"][^'\"]*(?:pass|senha|secret|jwt|token)[^'\"]*['\"]", "JS_SENSITIVE_STORAGE", "Possível armazenamento de credencial/token em `localStorage`/`sessionStorage`.", "Prefira cookies `HttpOnly` + `Secure` gerenciados pelo servidor."),
    ]
    for padrao, regra, msg, corr in regras_aviso:
        for m in re.finditer(padrao, sem, re.I):
            achados.append(Achado(find_line(sem, m.start()), "AVISO", "Seguranca JS", regra, msg, corr))

    return achados


def auditar_seguranca_html(info: InfoArquivo) -> list[Achado]:
    achados: list[Achado] = []
    sem = info.sem_comentarios

    for m in re.finditer(r"['\"]AIza[0-9A-Za-z\-_]{30,}['\"]", sem):
        achados.append(
            Achado(
                find_line(sem, m.start()),
                "CRITICO",
                "Seguranca HTML",
                "HTML_HARDCODED_API_KEY",
                "Chave de API exposta diretamente no HTML.",
                "Mova a chave para o back-end.",
            )
        )

    for m in re.finditer(r"(?:href|src)\s*=\s*['\"]\s*javascript:", sem, re.I):
        achados.append(
            Achado(
                find_line(sem, m.start()),
                "CRITICO",
                "Seguranca HTML",
                "HTML_JAVASCRIPT_URI",
                "Uso de protocolo `javascript:` em atributo HTML.",
                "Substitua por um `addEventListener` em arquivo JS separado.",
            )
        )

    for m in re.finditer(r"<a\b[^>]*target\s*=\s*['\"]_blank['\"][^>]*>", sem, re.I):
        tag = m.group(0)
        if not re.search(r"rel\s*=\s*['\"][^'\"]*noopener", tag, re.I):
            achados.append(
                Achado(
                    find_line(sem, m.start()),
                    "AVISO",
                    "Seguranca HTML",
                    "HTML_TABNABBING",
                    "Link com `target=\"_blank\"` sem `rel=\"noopener noreferrer\"`.",
                    "Adicione `rel=\"noopener noreferrer\"` na tag `<a>`.",
                )
            )

    for m in re.finditer(r"<(?:script|iframe|form)\b[^>]*(?:src|action)\s*=\s*['\"]http://(?!localhost|127\.0\.0\.1)", sem, re.I):
        achados.append(
            Achado(
                find_line(sem, m.start()),
                "AVISO",
                "Seguranca HTML",
                "HTML_INSECURE_HTTP",
                "Recurso externo ou formulário apontando para `http://` inseguro.",
                "Altere para `https://` para evitar conteúdo misto e interceptação.",
            )
        )

    return achados


def auditar_seguranca_css(info: InfoArquivo) -> list[Achado]:
    achados: list[Achado] = []
    sem = info.sem_comentarios

    for m in re.finditer(r"url\s*\(\s*['\"]?\s*javascript:", sem, re.I):
        achados.append(
            Achado(
                find_line(sem, m.start()),
                "CRITICO",
                "Seguranca CSS",
                "CSS_JAVASCRIPT_URL",
                "Uso de `javascript:` dentro de `url()` no CSS.",
                "Remova imediatamente.",
            )
        )

    for m in re.finditer(r"url\s*\(\s*['\"]?http://(?!localhost|127\.0\.0\.1)", sem, re.I):
        achados.append(
            Achado(
                find_line(sem, m.start()),
                "AVISO",
                "Seguranca CSS",
                "CSS_INSECURE_HTTP",
                "Recurso carregado via `http://` no CSS.",
                "Altere para `https://` ou caminho relativo.",
            )
        )

    return achados


def auditar_seguranca_vulns(info: InfoArquivo, infos: dict[Path, InfoArquivo]) -> list[Achado]:
    if info.tipo == "htaccess":
        return []
    if info.tipo == "js":
        return auditar_seguranca_js(info)
    if info.tipo == "html":
        return auditar_seguranca_html(info)
    if info.tipo == "css":
        return auditar_seguranca_css(info)

    achados: list[Achado] = []
    linhas = info.linhas
    sem_comentarios = info.sem_comentarios
    contexto_completo = fechar_grafo_includes(info.caminho, infos)

    for m in re.finditer(
        r"ini_set\s*\(\s*['\"]display_errors['\"]\s*,\s*['\"]?(?:1|true|on)['\"]?\s*\)",
        sem_comentarios,
        re.I,
    ):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "DISPLAY_ERRORS_ON",
                "`display_errors` habilitado no código.",
                "Altere para `ini_set('display_errors', '0');` e registre erros apenas em log interno.",
            )
        )

    funcoes_criticas = [
        (r"\b(eval|assert|create_function)\s*\(", "DANGEROUS_EVAL", "Uso de eval/assert/create_function.", "Remova execução dinâmica de código e reescreva com lógica explícita."),
        (r"\b(exec|shell_exec|system|passthru|proc_open|popen)\s*\(", "COMMAND_EXEC", "Execução de comando do sistema operacional.", "Remova chamadas de shell ou substitua por bibliotecas nativas do PHP."),
        (r"\bunserialize\s*\(", "UNSERIALIZE", "Uso de `unserialize()` pode causar Object Injection.", "Substitua por `json_decode()` / `json_encode()`."),
        (r"\bphpinfo\s*\(", "PHPINFO_EXPOSED", "Chamada `phpinfo()` expõe configurações do servidor.", "Remova `phpinfo()` antes de subir para a hospedagem."),
        (r"\bcall_user_func(?:_array)?\s*\([^;]*\$_(?:GET|POST|REQUEST)", "DYNAMIC_CALLBACK", "Callback dinâmico controlado por entrada externa.", "Valide a função permitida contra um mapa/lista branca fixa."),
        (r"\$_(?:GET|POST|REQUEST|COOKIE)\s*\[[^\]]+\]\s*\(", "DYNAMIC_FUNC_EXEC", "Execução direta de função a partir de superglobal.", "Remova imediatamente; padrão típico de backdoor/RCE."),
    ]
    for padrao, regra, msg, corr in funcoes_criticas:
        for m in re.finditer(padrao, sem_comentarios, re.I):
            achados.append(Achado(find_line(sem_comentarios, m.start()), "CRITICO", "Seguranca", regra, msg, corr))

    if re.search(r"\b(?:base64_decode|gzinflate|gzuncompress|str_rot13)\s*\(", sem_comentarios, re.I):
        if re.search(r"\b(?:eval|assert|include|require|system|exec|shell_exec)\b", sem_comentarios, re.I):
            achados.append(
                Achado(
                    1,
                    "CRITICO",
                    "Seguranca",
                    "OBFUSCATED_EXEC",
                    "Combinação suspeita de decodificação/ofuscação com execução de código.",
                    "Revise o arquivo manualmente; remova código ofuscado antes do deploy.",
                )
            )

    for m in re.finditer(r"['\"]AIza[0-9A-Za-z\-_]{30,}['\"]", sem_comentarios):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "HARDCODED_API_KEY",
                "Chave de API do Google exposta diretamente no código.",
                "Mova a chave para o `.env` (protegido pelo `.htaccess`) e leia via `getenv()` ou parser de `.env`.",
            )
        )

    for m in re.finditer(
        r"""(?:\$(?:ADMIN_PASS|DB_PASS|SENHA|PASSWORD|SECRET|API_KEY)|['"](?:password|senha|secret|api_key|akanmaster|zero)['"])\s*(?:=>|=)\s*['"][^'"]{6,}['"]""",
        sem_comentarios,
        re.I,
    ):
        trecho = m.group(0)
        if not re.search(r"getenv|\$_ENV|\$_SERVER|password_hash|\$2[ayb]\$", trecho):
            achados.append(
                Achado(
                    find_line(sem_comentarios, m.start()),
                    "AVISO",
                    "Seguranca",
                    "HARDCODED_SECRET",
                    "Possível senha ou segredo literal hardcoded no código.",
                    "Use `password_hash()` para senhas de login e mova chaves/segredos para o `.env`.",
                )
            )

    sql_concat = re.compile(
        r"""(?:mysqli_query|->query\s*\(|->exec\s*\(|->prepare\s*\()\s*[^;]*?\b(?:SELECT|INSERT|UPDATE|DELETE)\b[^;]*?\$""",
        re.IGNORECASE | re.DOTALL,
    )
    for m in sql_concat.finditer(sem_comentarios):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "SQL_CONCAT",
                "Possível concatenação de variável em query SQL.",
                "Use prepared statements (`prepare` + `execute` com placeholders `?`).",
            )
        )

    if "$_FILES" in sem_comentarios:
        if "is_uploaded_file" not in contexto_completo and "move_uploaded_file" not in contexto_completo:
            achados.append(
                Achado(
                    1,
                    "CRITICO",
                    "Seguranca",
                    "UPLOAD_VALIDATION",
                    "Upload sem `is_uploaded_file()` ou `move_uploaded_file()`.",
                    "Valide o arquivo temporário com `is_uploaded_file()` e mova com `move_uploaded_file()`.",
                )
            )
        if "finfo" not in contexto_completo and "mime_content_type" not in contexto_completo:
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Seguranca",
                    "MIME_CHECK",
                    "Upload sem validação de MIME type real.",
                    "Use `finfo_open(FILEINFO_MIME_TYPE)` / `finfo_file()` além da extensão do arquivo.",
                )
            )

    for m in re.finditer(r"\b(?:mkdir|chmod)\s*\([^;]*\b0?777\b", sem_comentarios):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "CHMOD_777",
                "Permissão `0777` insegura.",
                "Use `0755` para diretórios e `0644` para arquivos.",
            )
        )

    for m in re.finditer(
        r"\b(?:file_get_contents|file_put_contents|fopen|readfile|unlink|include|require)\s*\([^;]*\$_(?:GET|POST|REQUEST|FILES)\b",
        sem_comentarios,
    ):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "PATH_TRAVERSAL",
                "Entrada externa usada diretamente em operação de arquivo/include.",
                "Use lista branca ou `basename()` e valide o diretório de destino com `realpath()`.",
            )
        )

    if "curl_init" in sem_comentarios and re.search(r"CURLOPT_URL\s*,\s*\$", sem_comentarios):
        if "FILTER_FLAG_NO_PRIV_RANGE" not in contexto_completo and "FILTER_FLAG_NO_RES_RANGE" not in contexto_completo:
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Seguranca",
                    "SSRF_RISK",
                    "Requisição cURL com URL dinâmica sem bloqueio de IPs privados/reservados.",
                    "Valide o esquema (`http`/`https`) e bloqueie IPs privados com `FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE`.",
                )
            )

    for m in re.finditer(
        r"(?:CURLOPT_SSL_VERIFYPEER\s*,\s*(?:false|0)|['\"]verify_peer['\"]\s*=>\s*false)",
        sem_comentarios,
        re.I,
    ):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "SSL_VERIFY_DISABLED",
                "Verificação SSL/TLS desabilitada.",
                "Mantenha `CURLOPT_SSL_VERIFYPEER => true` e `CURLOPT_SSL_VERIFYHOST => 2`.",
            )
        )

    for m in re.finditer(r"\b(?:md5|sha1)\s*\(\s*\$[^)]*(?:pass|senha|pwd)", sem_comentarios, re.I):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "CRITICO",
                "Seguranca",
                "WEAK_PASSWORD_HASH",
                "Uso de `md5`/`sha1` para senha.",
                "Substitua por `password_hash($senha, PASSWORD_DEFAULT)` e `password_verify()`.",
            )
        )

    for idx_linha, linha in enumerate(linhas, start=1):
        if "addslashes" in linha and "<script" in "".join(linhas[max(0, idx_linha - 4) : min(len(linhas), idx_linha + 4)]).lower():
            achados.append(
                Achado(
                    idx_linha,
                    "AVISO",
                    "Seguranca",
                    "SCRIPT_CONTEXT_OUTPUT",
                    "Uso de `addslashes` em contexto `<script>`.",
                    "Use `json_encode($valor, JSON_HEX_TAG | JSON_HEX_APOS | JSON_HEX_QUOT | JSON_HEX_AMP)`.",
                )
            )

    for idx_linha, linha in enumerate(linhas, start=1):
        if "json_encode" in linha:
            continue
        if "<" in linha and ("<?=" in linha or "echo " in linha):
            if "$" in linha and "htmlspecialchars" not in linha:
                if re.search(r"<[a-zA-Z][^>]*>", linha) or "<?=" in linha:
                    achados.append(
                        Achado(
                            idx_linha,
                            "AVISO",
                            "Seguranca",
                            "POSSIBLE_XSS",
                            "Saída HTML/`<?=` com variável sem `htmlspecialchars()`.",
                            "Escape a variável com `htmlspecialchars((string)$var, ENT_QUOTES, 'UTF-8')`.",
                        )
                    )

    achados.extend(auditar_taint_basico(linhas, sem_comentarios))
    return achados


def auditar_boas_praticas(info: InfoArquivo) -> list[Achado]:
    achados: list[Achado] = []

    if info.tipo == "htaccess":
        conteudo = strip_htaccess_comments(info.texto)
        if "options -indexes" not in conteudo:
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Boas Praticas",
                    "HTACCESS_INDEXES",
                    "Falta `Options -Indexes` para impedir listagem de diretórios.",
                    "Adicione `Options -Indexes` no topo do arquivo `.htaccess`.",
                )
            )
        if not re.search(r"filesmatch|rewriterule.*\.(sqlite|db|log|env|ini)", conteudo):
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Boas Praticas",
                    "HTACCESS_SENSITIVE_FILES",
                    "Sem bloqueio visível para extensões sensíveis (.env, .log, .sqlite, .db, .ini).",
                    "Adicione `<FilesMatch \"(^\\.env|\\.(sqlite|sqlite3|db|log|ini|sql|bak))$\"> Require all denied </FilesMatch>` no `.htaccess`.",
                )
            )
        return achados

    if info.tipo == "js":
        sem = info.sem_comentarios
        for m in re.finditer(r"\bdebugger\s*;", sem):
            achados.append(
                Achado(
                    find_line(sem, m.start()),
                    "AVISO",
                    "Boas Praticas JS",
                    "JS_DEBUGGER",
                    "Instrução `debugger;` deixada no código.",
                    "Remova `debugger;` antes de publicar em produção.",
                )
            )
        for m in re.finditer(r"\bconsole\.(?:log|debug|table)\s*\(", sem):
            achados.append(
                Achado(
                    find_line(sem, m.start()),
                    "AVISO",
                    "Boas Praticas JS",
                    "JS_CONSOLE_LOG",
                    f"`{m.group(0).rstrip('(')}()` deixado no código.",
                    "Remova logs de depuração antes do deploy para não vazar dados no console do navegador.",
                )
            )
        return achados

    if info.tipo in {"html", "css"}:
        return achados

    texto = info.texto
    sem_comentarios = info.sem_comentarios

    if "<?php" in texto:
        if not re.search(r"declare\s*\(\s*strict_types\s*=\s*1\s*\)\s*;", sem_comentarios):
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Boas Praticas",
                    "STRICT_TYPES",
                    "Falta `declare(strict_types=1);` no topo.",
                    "Adicione `declare(strict_types=1);` logo após `<?php`.",
                )
            )
        if re.search(r"<\?(?![=php])", texto):
            achados.append(
                Achado(
                    1,
                    "AVISO",
                    "Boas Praticas",
                    "SHORT_OPEN_TAG",
                    "Uso de short open tag `<?`.",
                    "Substitua `<?` por `<?php` para garantir compatibilidade em qualquer servidor.",
                )
            )

    for m in re.finditer(r"\b(var_dump|print_r|dd)\s*\(", sem_comentarios):
        achados.append(
            Achado(
                find_line(sem_comentarios, m.start()),
                "AVISO",
                "Boas Praticas",
                "DEBUG_LEFT_IN_CODE",
                f"Função de debug `{m.group(1)}()` deixada no código.",
                "Remova chamadas de debug antes de publicar em produção.",
            )
        )

    if "fputcsv" in sem_comentarios and not re.search(r"^[=+\-@\t\r]|str_starts_with|in_array\s*\(\s*\$[^,]+,\s*\[['\"]=", sem_comentarios, re.M):
        achados.append(
            Achado(
                1,
                "AVISO",
                "Boas Praticas",
                "CSV_FORMULA_INJECTION",
                "Geração de CSV sem neutralização de prefixos de fórmula (`=`, `+`, `-`, `@`).",
                "Prefixe com aspa simples (`'`) células que comecem com `=`, `+`, `-` ou `@` antes de chamar `fputcsv()`.",
            )
        )

    for m in re.finditer(r"\bheader\s*\(\s*['\"]Location\s*:", sem_comentarios, re.I):
        pos_fim = sem_comentarios.find(";", m.start())
        trecho_seguinte = sem_comentarios[pos_fim + 1 : pos_fim + 120] if pos_fim != -1 else ""
        if not re.search(r"\b(?:exit|die|return)\b", trecho_seguinte):
            achados.append(
                Achado(
                    find_line(sem_comentarios, m.start()),
                    "AVISO",
                    "Boas Praticas",
                    "REDIRECT_NO_EXIT",
                    "`header('Location: ...')` sem `exit;` logo em seguida.",
                    "Adicione `exit;` imediatamente após o redirecionamento para interromper o script.",
                )
            )

    return achados


def deduplicar(achados: list[Achado]) -> list[Achado]:
    vistos: set[tuple[int, str]] = set()
    unicos: list[Achado] = []
    for a in achados:
        chave = (a.linha, a.regra)
        if chave not in vistos:
            vistos.add(chave)
            unicos.append(a)
    return unicos


def escanear_projeto(raiz: Path) -> tuple[list[Path], list[Path], list[Path], list[Path]]:
    arquivos_codigo: list[Path] = []
    bancos: list[Path] = []
    arquivos_lixo: list[Path] = []
    arquivos_env: list[Path] = []
    extensoes_web = EXTENSOES_PHP | EXTENSOES_JS | EXTENSOES_HTML | EXTENSOES_CSS

    for atual, dirs, files in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in IGNORAR_DIRS and not d.startswith(".")]
        for fname in sorted(files):
            caminho = Path(atual) / fname
            lower = fname.lower()
            ext = caminho.suffix.lower()

            if lower == ".env" or (lower.startswith(".env.") and lower != ".env.example"):
                arquivos_env.append(caminho)
            elif lower in NOMES_LIXO or ext in EXTENSOES_LIXO:
                arquivos_lixo.append(caminho)

            if ext in EXTENSOES_BANCO:
                bancos.append(caminho)

            # Ignora bibliotecas minificadas para evitar falsos positivos
            if lower.endswith((".min.js", ".min.css")):
                continue

            if fname == ".htaccess" or ext in extensoes_web:
                arquivos_codigo.append(caminho.resolve())

    return arquivos_codigo, bancos, arquivos_lixo, arquivos_env


def resolver_pastas_projeto(pasta_validador: Path, argumento: str | None) -> list[Path]:
    if argumento:
        alvo = Path(argumento)
        if not alvo.is_absolute():
            candidato = pasta_validador / alvo
            alvo = candidato if candidato.exists() else alvo
        return [alvo]

    return [
        p for p in sorted(pasta_validador.iterdir())
        if p.is_dir() and p.name not in IGNORAR_DIRS and not p.name.startswith(".")
    ]


def status_cor_etapa(achados: list[Achado]) -> tuple[str, str]:
    crit = sum(1 for a in achados if a.severidade == "CRITICO")
    warn = sum(1 for a in achados if a.severidade == "AVISO")
    if crit > 0:
        return f"{crit} critico(s), {warn} warning(s)", "vermelho"
    if warn > 0:
        return f"{warn} warning(s)", "amarelo"
    return "OK (0 alertas)", "verde"


def main() -> int:
    parser = argparse.ArgumentParser(description="Auditor estático colorido para projetos Web (PHP, JS/TS, HTML, CSS).")
    parser.add_argument("pasta_projeto", nargs="?", default=None, help="Nome ou caminho da subpasta do projeto")
    args = parser.parse_args()

    pasta_validador = Path(__file__).resolve().parent
    cores = suporta_cores()
    exibir_banner(cores)

    php_bin = shutil.which("php")
    node_bin = shutil.which("node")
    pastas = resolver_pastas_projeto(pasta_validador, args.pasta_projeto)

    if not pastas or any(not p.exists() for p in pastas):
        print(pintar("Nenhuma pasta de projeto encontrada dentro da pasta do validador.", "amarelo", cores))
        return 1

    total_ok = 0
    total_avisos = 0
    total_criticos = 0
    projetos_validados = 0

    for base in pastas:
        arquivos, bancos, arquivos_lixo, arquivos_env = escanear_projeto(base)
        if not arquivos and not bancos and not arquivos_lixo and not arquivos_env:
            continue

        projetos_validados += 1
        print(pintar(f"\n==================== PROJETO: {base.name} ====================", "negrito", cores))
        print(
            pintar(
                f"  Escopo: {len(arquivos)} arquivo(s) web | {len(arquivos_env)} .env | "
                f"{len(bancos)} banco(s) | {len(arquivos_lixo)} lixo/temp\n",
                "cinza",
                cores,
            )
        )

        achados_estrutura: list[tuple[str, Achado]] = []
        achados_por_arquivo: dict[Path, list[Achado]] = {arq: [] for arq in arquivos}

        htaccess_path = base / ".htaccess"
        htaccess_limpo = (
            strip_htaccess_comments(htaccess_path.read_text(encoding="utf-8", errors="ignore"))
            if htaccess_path.exists()
            else ""
        )

        # ETAPA 1: Estrutura e Higiene
        itens_higiene = len(arquivos_env) + len(bancos) + len(arquivos_lixo) + 1
        passo = 0
        for env_arq in arquivos_env:
            passo += 1
            desenhar_barra("1/6 Estrutura & Higiene", passo, itens_higiene, env_arq.name, cores)
            if not htaccess_bloqueia(htaccess_limpo, r"\.env"):
                achados_estrutura.append((
                    str(env_arq.relative_to(base)),
                    Achado(
                        1,
                        "CRITICO",
                        "Estrutura",
                        "ENV_EXPOSED",
                        "Arquivo `.env` na pasta pública sem bloqueio no `.htaccess`.",
                        "Adicione `<FilesMatch \"^\\.env\"> Require all denied </FilesMatch>` no `.htaccess` antes de subir via FTP.",
                    ),
                ))

        for b in bancos:
            passo += 1
            desenhar_barra("1/6 Estrutura & Higiene", passo, itens_higiene, b.name, cores)
            if not htaccess_bloqueia(htaccess_limpo, r"(?:sqlite|db)"):
                achados_estrutura.append((
                    str(b.relative_to(base)),
                    Achado(
                        1,
                        "CRITICO",
                        "Estrutura",
                        "SQLITE_EXPOSED",
                        "Arquivo de banco SQLite na pasta pública sem bloqueio no `.htaccess`.",
                        "Adicione `<FilesMatch \"\\.(sqlite|sqlite3|db)$\"> Require all denied </FilesMatch>` no `.htaccess`.",
                    ),
                ))

        for lx in arquivos_lixo:
            passo += 1
            desenhar_barra("1/6 Estrutura & Higiene", passo, itens_higiene, lx.name, cores)
            achados_estrutura.append((
                str(lx.relative_to(base)),
                Achado(
                    1,
                    "AVISO",
                    "Estrutura",
                    "LEFTOVER_FILE",
                    "Arquivo temporário, backup ou de teste encontrado no projeto.",
                    "Remova este arquivo antes de subir o projeto para a hospedagem.",
                ),
            ))

        tem_sensiveis = bool(bancos) or bool(arquivos_env) or any(a.name.lower() == "config.php" for a in arquivos)
        if tem_sensiveis and not htaccess_path.exists():
            achados_estrutura.append((
                ".htaccess",
                Achado(
                    1,
                    "AVISO",
                    "Estrutura",
                    "MISSING_HTACCESS",
                    "Projeto possui arquivos sensíveis (`config.php`, `.env` ou banco) sem `.htaccess` na raiz.",
                    "Crie um `.htaccess` com `Options -Indexes` e bloqueio de arquivos sensíveis.",
                ),
            ))
        msg_e1, cor_e1 = status_cor_etapa([a for _, a in achados_estrutura])
        desenhar_barra("1/6 Estrutura & Higiene", itens_higiene, itens_higiene, msg_e1, cores, cor_e1)

        # ETAPA 2: Sintaxe (PHP e JS)
        arquivos_sintaxe = [
            a for a in arquivos
            if (php_bin and a.suffix.lower() in EXTENSOES_PHP)
            or (node_bin and a.suffix.lower() in {".js", ".mjs", ".cjs"})
        ]
        achados_e2: list[Achado] = []
        if arquivos_sintaxe:
            for idx, arq in enumerate(arquivos_sintaxe, start=1):
                if idx < len(arquivos_sintaxe):
                    desenhar_barra("2/6 Sintaxe (PHP / JS)", idx, len(arquivos_sintaxe), arq.name, cores)
                erro = (
                    checar_sintaxe_php(arq, php_bin)
                    if arq.suffix.lower() in EXTENSOES_PHP and php_bin
                    else checar_sintaxe_js(arq, node_bin) if node_bin else None
                )
                if erro:
                    achados_e2.append(erro)
                    achados_por_arquivo[arq].append(erro)
            msg_e2, cor_e2 = status_cor_etapa(achados_e2)
            desenhar_barra("2/6 Sintaxe (PHP / JS)", len(arquivos_sintaxe), len(arquivos_sintaxe), msg_e2, cores, cor_e2)
        else:
            desenhar_barra("2/6 Sintaxe (PHP / JS)", 1, 1, "Pulado (PHP/Node indisponivel)", cores, "amarelo")

        # ETAPA 3: Mapeamento e Grafo de Includes
        mapa_arquivos = {arq: arq.relative_to(base) for arq in arquivos}
        infos: dict[Path, InfoArquivo] = {}
        total_includes = 0
        for idx, arq in enumerate(arquivos, start=1):
            if idx < len(arquivos):
                desenhar_barra("3/6 Mapeamento & Includes", idx, len(arquivos), arq.name, cores)
            try:
                raw = arq.read_bytes()
                texto = raw.decode("utf-8")
            except UnicodeDecodeError:
                texto = arq.read_bytes().decode("latin-1", errors="replace")
            except OSError:
                texto = ""

            tipo = detectar_tipo_arquivo(arq)
            if tipo == "php":
                sem_comentarios = strip_php_comments(texto)
            elif tipo in {"js", "css"}:
                sem_comentarios = strip_js_css_comments(texto)
            elif tipo == "html":
                sem_comentarios = strip_html_comments(texto)
            else:
                sem_comentarios = texto

            infos[arq] = InfoArquivo(
                caminho=arq,
                rel=mapa_arquivos[arq],
                tipo=tipo,
                texto=texto,
                sem_comentarios=sem_comentarios,
                linhas=texto.splitlines(),
                includes=[],
            )
            if sys.stdout.isatty():
                time.sleep(0.01)

        for arq, info in infos.items():
            if info.tipo == "php":
                info.includes = extrair_includes(arq, info.sem_comentarios, mapa_arquivos)
                total_includes += len(info.includes)

        desenhar_barra(
            "3/6 Mapeamento & Includes",
            len(arquivos),
            len(arquivos),
            f"{len(arquivos)} arq, {total_includes} include(s)",
            cores,
            "verde",
        )

        # ETAPA 4: Autenticacao e Controle de Acesso
        achados_e4: list[Achado] = []
        for idx, arq in enumerate(arquivos, start=1):
            if idx < len(arquivos):
                desenhar_barra("4/6 Autenticacao & Acesso", idx, len(arquivos), arq.name, cores)
            res = auditar_autenticacao_acesso(infos[arq], infos)
            achados_e4.extend(res)
            achados_por_arquivo[arq].extend(res)
            if sys.stdout.isatty():
                time.sleep(0.01)
        msg_e4, cor_e4 = status_cor_etapa(achados_e4)
        desenhar_barra("4/6 Autenticacao & Acesso", len(arquivos), len(arquivos), msg_e4, cores, cor_e4)

        # ETAPA 5: Seguranca e Vulnerabilidades
        achados_e5: list[Achado] = []
        for idx, arq in enumerate(arquivos, start=1):
            if idx < len(arquivos):
                desenhar_barra("5/6 Seguranca & Vulns", idx, len(arquivos), arq.name, cores)
            res = auditar_seguranca_vulns(infos[arq], infos)
            achados_e5.extend(res)
            achados_por_arquivo[arq].extend(res)
            if sys.stdout.isatty():
                time.sleep(0.01)
        msg_e5, cor_e5 = status_cor_etapa(achados_e5)
        desenhar_barra("5/6 Seguranca & Vulns", len(arquivos), len(arquivos), msg_e5, cores, cor_e5)

        # ETAPA 6: Boas Praticas e Padroes
        achados_e6: list[Achado] = []
        for idx, arq in enumerate(arquivos, start=1):
            if idx < len(arquivos):
                desenhar_barra("6/6 Boas Praticas & Padroes", idx, len(arquivos), arq.name, cores)
            res = auditar_boas_praticas(infos[arq])
            achados_e6.extend(res)
            achados_por_arquivo[arq].extend(res)
            if sys.stdout.isatty():
                time.sleep(0.01)
        msg_e6, cor_e6 = status_cor_etapa(achados_e6)
        desenhar_barra("6/6 Boas Praticas & Padroes", len(arquivos), len(arquivos), msg_e6, cores, cor_e6)

        # RELATORIO DETALHADO
        print(pintar("\n  --- RELATORIO DETALHADO ---", "negrito", cores))

        if achados_estrutura:
            print(pintar("\n  [Estrutura & Higiene]", "ciano", cores))
            for nome_rel, ach in achados_estrutura:
                if ach.severidade == "CRITICO":
                    total_criticos += 1
                    print(f"    {pintar('[CRITICO]', 'vermelho', cores)} {nome_rel}")
                    print(f"        {pintar('CRITICO', 'vermelho', cores)} [{ach.regra}]: {ach.mensagem}")
                else:
                    total_avisos += 1
                    print(f"    {pintar('[WARNING]', 'amarelo', cores)} {nome_rel}")
                    print(f"        {pintar('WARNING', 'amarelo', cores)} [{ach.regra}]: {ach.mensagem}")
                print(f"        {pintar('-> Como resolver:', 'ciano', cores)} {ach.correcao}")

        print(pintar("\n  [Arquivos Auditados]", "ciano", cores))
        for arq in arquivos:
            info = infos[arq]
            achados = deduplicar(achados_por_arquivo[arq])
            criticos = [a for a in achados if a.severidade == "CRITICO"]
            avisos = [a for a in achados if a.severidade == "AVISO"]

            total_criticos += len(criticos)
            total_avisos += len(avisos)

            inc_nomes = ", ".join(p.name for p in info.includes)
            meta = f"{info.tipo.upper()} | {len(info.linhas)} linhas" + (f" | includes: {inc_nomes}" if inc_nomes else "")

            if not criticos and not avisos:
                total_ok += 1
                print(f"    {pintar('[PASSOU]', 'verde', cores)}  {str(info.rel).ljust(26)} {pintar(f'({meta})', 'cinza', cores)}")
            else:
                tag = pintar("[CRITICO]", "vermelho", cores) if criticos else pintar("[WARNING]", "amarelo", cores)
                print(
                    f"\n    {tag} {pintar(str(info.rel), 'negrito', cores)} "
                    f"{pintar(f'({meta})', 'cinza', cores)} — {len(criticos)} critico(s), {len(avisos)} warning(s)"
                )
                for a in criticos:
                    print(f"        {pintar('CRITICO', 'vermelho', cores)} L{a.linha} [{a.categoria} / {a.regra}]: {a.mensagem}")
                    print(f"        {pintar('-> Como resolver:', 'ciano', cores)} {a.correcao}")
                for a in avisos:
                    print(f"        {pintar('WARNING', 'amarelo', cores)} L{a.linha} [{a.categoria} / {a.regra}]: {a.mensagem}")
                    print(f"        {pintar('-> Como resolver:', 'ciano', cores)} {a.correcao}")
                print()

    if projetos_validados == 0:
        print(pintar("Nenhum arquivo auditável encontrado nas pastas de projeto.", "amarelo", cores))
        return 0

    print("\n" + "-" * 72)
    veredito = (
        pintar("APROVADO PARA DEPLOY", "verde", cores)
        if total_criticos == 0
        else pintar("REPROVADO (CORRIGIR CRITICOS)", "vermelho", cores)
    )
    print(
        f"Resumo: {veredito} | "
        f"{pintar(f'{total_ok} OK', 'verde', cores)} | "
        f"{pintar(f'{total_avisos} warning(s)', 'amarelo', cores)} | "
        f"{pintar(f'{total_criticos} critico(s)', 'vermelho', cores)}"
    )

    return 1 if total_criticos > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())