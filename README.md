# Dashboard Live de NPS — CS Ops Tech Test

**Dashboard ao vivo (Railway):** https://cs-ops-nps-dashboard-production.up.railway.app

Dashboard web em **Python + Flask** (apenas **1 dependência externa: `Flask`**; todo o restante usa a biblioteca padrão do Python) para cálculo e visualização de **NPS** a partir do endpoint `/nps` com Basic Auth.

## Nota sobre os Dados Utilizados (`HTTP 503` no Endpoint do Desafio)
Durante os testes de acesso via `curl` e HTTP, o endpoint fornecido pelo desafio (`https://cs-ops-nps-api-ac572aeef45a.herokuapp.com/nps`, assim como a raiz `/`) permaneceu indisponível retornando **`HTTP 503 Service Unavailable` (`Application Error`)** pelo roteador do Heroku.

Pela impossibilidade de utilizar os dados fornecidos pelo desafio no momento da entrega, **utilizei um conjunto de dados simulados gerado por mim** (`360` respostas distribuídas de Jan/2025 a Jun/2026) como fallback automático para validar e demonstrar todas as funcionalidades do dashboard. A integração real com Basic Auth está implementada e ativa (`NPS_DATA_MODE=auto`): a aplicação sempre tenta consultar o endpoint oficial primeiro e passará a exibir os dados reais automaticamente assim que a API voltar a responder `HTTP 200`.

## Requisitos Atendidos
- **1.1** Integração live com `GET /nps` via Basic Auth no back-end (sem expor credenciais no navegador).
- **1.1.1** Filtros por período de tempo (`start_date` / `end_date` + atalhos rápidos).
- **1.1.2** Agregação interativa **por mês** (`YYYY-MM`) e **por quarter** (`YYYY-Q1..Q4`), com gráficos, tabela e exportação CSV.

## Metodologia NPS (RD Station)
- **Promotores:** `9–10` | **Neutros:** `7–8` | **Detratores:** `0–6`
- **Fórmula:** `NPS = % Promotores − % Detratores` (escala `-100` a `+100`)
- **Zonas:** Excelência (`75–100`), Qualidade (`50–74`), Aperfeiçoamento (`0–49`), Crítica (`-100 a -1`)

## Como Executar Localmente
```powershell
Copy-Item .env.example .env          # preencha NPS_API_PASSWORD
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe app.py
```
Abra `http://127.0.0.1:5000` no navegador.
