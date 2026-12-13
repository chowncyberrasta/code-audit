# Akan Web Security & Quality Auditor

Auditor de segurança e qualidade de código via linha de comando (CLI), desenvolvido para validar projetos web antes do deploy em produção, sem executar código não confiável.

## Tecnologias Suportadas

- **PHP** (`.php`, `.phtml`): sintaxe (`php -l`), grafo de `includes`, autenticação, CSRF, SQLi, XSS, Path Traversal, uploads e boas práticas.
- **JavaScript / TypeScript** (`.js`, `.mjs`, `.cjs`, `.ts`, `.jsx`, `.tsx`): sintaxe (`node --check`), DOM XSS, `eval`, exposição de chaves/tokens, `localStorage` sensível e logs de debug.
- **HTML** (`.html`, `.htm`): URIs `javascript:`, tabnabbing (`target="_blank"` sem `noopener`), chaves expostas e recursos `http://`.
- **CSS** (`.css`): URLs `javascript:` e carregamento inseguro via `http://`.
- **Apache** (`.htaccess`): `Options -Indexes` e bloqueio de arquivos sensíveis (`.env`, `.sqlite`, `.db`, `.log`, `.ini`).

## Requisitos

- **Python 3.10+** (utiliza apenas biblioteca padrão; não requer `pip install`).
- **Opcional (recomendado):**
  - `php` no `PATH` para validação de sintaxe PHP (`php -l`).
  - `node` no `PATH` para validação de sintaxe JavaScript (`node --check`).

## Estrutura Esperada

Coloque os projetos que deseja auditar como subpastas no mesmo diretório do script (ou passe o caminho diretamente por argumento):

```text
auditor/
├── audit.py
└── projeto/
    ├── .htaccess
    ├── index.php
    ├── assets/app.js
    ├── index.html
    └── style.css
```

## Como Usar

Clone o repositório (ou baixe o `audit.py`), abra o terminal na pasta do auditor e execute:

```bash
# Auditar todas as pastas e subpastas de projeto no diretório
python audit.py

# Auditar uma pasta específica
python audit.py projeto

# Auditar um projeto em outro caminho
python audit.py /caminho/para/o/projeto
```

Ao final, o script exibe os alertas por arquivo (`PASSOU`, `WARNING` ou `CRITICO`) com a linha e a sugestão de correção, retornando código `0` (aprovado) ou `1` (reprovado).
