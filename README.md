# Dashboard Live de NPS — CS Ops Tech Test

**Dashboard ao vivo (Railway):** https://cs-ops-nps-dashboard-production.up.railway.app

Dashboard web em **Python + Flask** (apenas **1 dependência externa: `Flask`**; todo o restante usa a biblioteca padrão do Python) para cálculo e visualização em tempo real de **NPS** a partir do endpoint oficial `/nps` com autenticação Basic.

## Requisitos Atendidos
- **1.1** Integração live com `GET /nps` via Basic Auth no back-end (sem expor credenciais no navegador), consumindo os registros reais da API (com fallback automático apenas caso o endpoint fique temporariamente indisponível).
- **1.1.1** Filtros por período de tempo (`start_date` / `end_date` + atalhos rápidos).
- **1.1.2** Agregação interativa **por mês** (`YYYY-MM`) e **por quarter** (`YYYY-Q1..Q4`), com gráficos, tabela consolidada e exportação CSV.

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
