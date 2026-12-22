# Sentinel AI

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](app/api/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](app/db/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2468B4?logo=docker&logoColor=white)](compose.yaml)
[![OpenTelemetry](https://img.shields.io/badge/Traces-OpenTelemetry-6954A0?logo=opentelemetry&logoColor=white)](docs/adr/0005-observability.md)
[![Licença MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-087F69)](LICENSE)

**Assistente de compras com IA local que consulta políticas internas, mostra as fontes e aguarda aprovação humana antes de registrar uma compra simulada.**

Uma pessoa solicita uma compra de US$ 125,00. Enquanto a proposta aguarda revisão, o processo que executa o assistente é interrompido. A API continua disponível e recebe a mesma aprovação duas vezes. Quando o processo volta, o Sentinel recupera o estado salvo e registra uma única compra. Você pode reproduzir esse cenário no painel local.

[Executar localmente](#executar-localmente) · [Demonstração](#demonstração) · [Arquitetura](#arquitetura) · [API](#api) · [Testes](#testes) · [Decisões técnicas](docs/adr/)

![Painel do Sentinel AI com a linha do tempo, o histórico de aprovação e o trecho da política usado na busca](docs/run-monitor.png)

*Execução local com dados sintéticos, embeddings do MiniLM e gerador de respostas simulado. A linha do tempo mostra a pausa para aprovação e a retomada. Os campos de tokens ficam em branco quando o modelo não informa o consumo.*

## Executar localmente

Você precisa do Git, do Docker com Compose v2 e da porta 8000 disponível. O exemplo inicial usa o gerador simulado e funciona sem baixar um modelo de linguagem.

```sh
git clone https://github.com/GuilhermeMarquesss/sentinel-ai.git
cd sentinel-ai
```

No PowerShell, crie o arquivo local de configuração na primeira execução.

```powershell
@(
  "POSTGRES_PASSWORD=$([guid]::NewGuid().ToString('N'))"
  "BUYER_TOKEN=$([guid]::NewGuid().ToString('N'))"
  "APPROVER_TOKEN=$([guid]::NewGuid().ToString('N'))"
  "APPROVER_ID=reviewer-demo"
) | Set-Content -Encoding ascii .env
```

No Linux ou WSL2, use o equivalente abaixo.

```sh
printf 'POSTGRES_PASSWORD=%s\nBUYER_TOKEN=%s\nAPPROVER_TOKEN=%s\nAPPROVER_ID=reviewer-demo\n' \
  "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > .env
```

Guarde as credenciais em local privado. Mantenha a senha do PostgreSQL enquanto reutilizar o volume. Consulte [o exemplo de configuração](.env.example) para ver as demais opções.

```sh
docker compose build api
docker compose up -d --no-build
docker compose ps -a
```

O serviço `migrate` deve encerrar com código 0. Abra o [painel de execuções](http://127.0.0.1:8000/) ou a [documentação interativa da API](http://127.0.0.1:8000/docs). Para parar os serviços e manter os dados, execute `docker compose down`.

Se o Docker exigir uma autoridade certificadora local, use um arquivo PEM público confiável durante a construção da imagem com `docker build --secret id=roots,src=roots.pem -t sentinel-ai:local .`.

## Demonstração

1. No painel, escolha **New run** e depois **Purchase proposal**.
2. Escreva uma solicitação de teste, selecione o fornecedor `SUP-001`, informe `12500` centavos e cole o valor de `BUYER_TOKEN`. Deixe a busca de políticas desmarcada no primeiro teste.
3. Clique em **Start run**. Quando aparecer **Awaiting approval**, confira os dados da proposta e execute `docker compose stop worker`.
4. Informe o valor de `APPROVER_TOKEN` no painel e clique em **Approve simulation**. A API registra a decisão e coloca a execução na fila.
5. Execute `docker compose start worker`. Acompanhe a retomada até **Completed**. Para testar a rejeição ou o cancelamento, faça outra solicitação.

A aprovação vale por **15 minutos** a partir da apresentação da proposta. O sistema verifica novamente o prazo e os valores antes de registrar a compra. Para testar a repetição de uma decisão pela API, reenvie o mesmo corpo com o mesmo cabeçalho `Idempotency-Key`. O [teste de concorrência](tests/test_approvals.py) automatiza esse cenário.

### Consultar políticas com o MiniLM

Instale o uv e use Python 3.12. Os comandos abaixo baixam a revisão do modelo definida em [encoder.py](app/retrieval/encoder.py). A API e o worker usam essa cópia local em CPU.

```sh
uv sync --locked --system-certs
uv run --locked python -c "from huggingface_hub import snapshot_download; from app.retrieval.encoder import MODEL, REVISION; snapshot_download(MODEL, revision=REVISION, cache_dir='.models', allow_patterns=['*.json','vocab.txt','model.safetensors'])"
docker compose up -d --no-build --force-recreate api worker
```

Se já tiver o modelo, defina `MINILM_CACHE` no `.env` com o caminho absoluto da pasta `models--sentence-transformers--all-MiniLM-L6-v2`. No Windows, use barras normais no caminho.

Carregue as [políticas sintéticas](demo_data/policies.json) pelo PowerShell.

```powershell
$api = 'http://127.0.0.1:8000/v1'
$policies = Get-Content -Raw demo_data/policies.json | ConvertFrom-Json
foreach ($doc in $policies) {
    Invoke-RestMethod "$api/documents" -Method Post -ContentType application/json -Body ($doc | ConvertTo-Json)
}
```

Marque **Search indexed policies** e pergunte *Who approves laptop purchases above USD 1500?* Abra **Sources** para conferir o trecho de `hardware.md`, a posição no texto e a similaridade. As políticas de exemplo estão em inglês. A primeira consulta pode levar mais tempo porque o processo carrega o modelo.

### Usar o Ollama

Escolha um modelo compatível com a memória da máquina e baixe-o pelo Ollama. No `.env`, defina `MODEL_BACKEND=ollama` e preencha `OLLAMA_MODEL` com o nome instalado. O endereço padrão é `http://host.docker.internal:11434`. No Linux, ajuste `OLLAMA_URL` para um endereço privado acessível pelo contêiner. Recrie o worker com `docker compose up -d --no-build --force-recreate worker`.

## Arquitetura

```mermaid
flowchart TD
  UI[Painel local] --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  DB --> Worker
  Worker --> Graph[LangGraph]
  Graph --> Busca[MiniLM e pgvector]
  Busca --> Modelo[Ollama ou gerador simulado]
  Modelo --> Controle[Validação e permissões]
  Controle --> MCP[Ferramentas MCP]
  MCP --> Revisao[Aprovação humana]
  Revisao --> DB
  Worker --> Compra[Registro da compra simulada]
  Compra --> DB
  Graph --> OTel[OpenTelemetry]
  OTel --> DB
  API -->|Eventos SSE| UI
```

- **Recuperação após falhas.** O LangGraph salva o estado no PostgreSQL. O worker retoma a execução pelo identificador, sem manter uma conexão HTTP aberta durante a revisão.
- **Busca e fontes.** A consulta usa similaridade de cosseno e permite filtrar por categoria e origem. Cada citação guarda o documento, o trecho e o hash do conteúdo. A ausência de evidência suficiente interrompe uma busca solicitada.
- **Permissões.** O modelo pode propor uma chamada. A aplicação valida o perfil, a ferramenta e os argumentos contra a solicitação original. Cada execução admite uma chamada MCP, com limite de três segundos.
- **Aprovação.** O hash vincula a decisão à execução, ao fornecedor, ao valor e à moeda. Uma transação grava a compra simulada, o estado final e o evento de auditoria.
- **Observabilidade.** O painel soma o tempo das operações instrumentadas. A espera pela pessoa revisora fica fora dessa soma. O SSE usa `Last-Event-ID` para retomar a transmissão.

## API

| Método e rota | Função |
| --- | --- |
| `POST /v1/documents` | Indexar texto simples ou Markdown com até 32 mil caracteres |
| `POST /v1/runs` | Criar uma execução e receber o identificador com HTTP 202 |
| `GET /v1/runs` | Listar as 30 execuções mais recentes |
| `GET /v1/runs/{id}` | Consultar estado, resultado, evidências e decisões |
| `GET /v1/runs/{id}/events` | Acompanhar eventos em tempo real por SSE |
| `POST /v1/runs/{id}/approval` | Aprovar ou rejeitar com credencial de revisão, hash e chave de idempotência |
| `POST /v1/runs/{id}/cancel` | Cancelar uma execução ativa com credencial de comprador |

Exemplo de consulta de fornecedor pelo PowerShell.

```powershell
$api = 'http://127.0.0.1:8000/v1/runs'
$body = '{"prompt":"Consultar fornecedor","tool_request":{"name":"lookup_supplier","arguments":{"supplier_id":"SUP-001"}}}'
$run = Invoke-RestMethod $api -Method Post -ContentType application/json -Body $body
Invoke-RestMethod "$api/$($run.run_id)" | ConvertTo-Json -Depth 6
```

## Testes

Use um PostgreSQL descartável e separado do banco da demonstração. A suíte aplica migrações e consome a fila. O banco temporário abaixo aceita conexões locais sem senha. Use apenas em uma máquina de desenvolvimento privada.

```powershell
docker run --rm -d --name sentinel-test -e POSTGRES_HOST_AUTH_METHOD=trust -p 127.0.0.1:55439:5432 pgvector/pgvector:pg16
$env:TEST_DATABASE_URL='postgresql://postgres@127.0.0.1:55439/postgres'
uv sync --locked --system-certs
uv run --locked ruff check app tests
uv run --locked ruff format --check app tests
docker exec sentinel-test pg_isready -U postgres
uv run --locked pytest -q
docker stop sentinel-test
```

Aguarde o banco aceitar conexões antes do pytest. Para incluir o teste com o MiniLM real, defina `$env:TEST_MINILM='1'` antes do pytest e, se baixou o modelo em `.models`, use `$env:EMBEDDING_CACHE='.models'`. No Linux, use `export` para definir as variáveis.

| Verificação local | Resultado observado |
| --- | --- |
| Suíte completa com MiniLM | 72 testes passaram em duas execuções consecutivas |
| Busca nas três perguntas de referência | 3 de 3 com a fonte e o trecho esperados na primeira posição |
| Aprovação duplicada com o worker parado | Uma compra simulada após a retomada |
| Painel no Edge com Playwright | Consulta, aprovação, rejeição e cancelamento validados |

A validação usou Windows, Ryzen 5 5500, Python 3.12, PostgreSQL 16 com pgvector, MiniLM em CPU e gerador simulado. As três perguntas verificam a integração. A avaliação ampliada e a validação com o Ollama real continuam pendentes. Os testes são executados localmente.

Para reproduzir a captura, inicie uma pilha descartável com o MiniLM, o gerador simulado e o Edge instalado. Exporte `BUYER_TOKEN` e `APPROVER_TOKEN` no terminal com os mesmos valores usados pelo Compose. Rode `uv run --locked python tests/browser_demo.py`. O script carrega as políticas e atualiza [a imagem do painel](docs/run-monitor.png).

## Limites e segurança

O projeto usa dados sintéticos e registra compras apenas no PostgreSQL. Nenhum pagamento é enviado. As credenciais locais representam dois perfis e não oferecem gestão de contas individuais. A listagem, as evidências e o envio de documentos permanecem acessíveis a quem alcançar a API. Mantenha o serviço em `127.0.0.1`.

O texto dos documentos e as respostas do modelo podem conter instruções maliciosas. Os controles limitam as ferramentas disponíveis, mas não garantem proteção completa contra injeção de prompt. O histórico pode conter entradas e respostas em texto aberto. Não use dados confidenciais.

O arquivo `uv.lock` fixa as dependências Python. Revise as licenças dos modelos e bibliotecas e as imagens de contêiner antes de distribuir uma versão derivada.

[Decisões de arquitetura](docs/adr/) · [Plano de implementação](TASKS.md) · [Licença MIT](LICENSE)
