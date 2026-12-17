# Campus Sports Booking Backend

Backend-ul platformei web de rezervare a terenurilor de sport si a bazinului USV.

## Structura

```text
backend/              Python + FastAPI + SQLAlchemy
docs/                 Documentatie si contractul OpenAPI
.github/workflows/    Pipeline-uri CI (GitHub Actions)
docker-compose.yml    PostgreSQL + backend
```

## Pornire cu Docker

```bash
cp .env.example .env
docker compose up --build
```

API-ul porneste pe `http://localhost:8210/api/v1`, iar documentatia Swagger e la
`http://localhost:8210/docs`.

Doar baza de date:

```bash
docker compose up -d db
```

## Instalare la beneficiar (fara date de test)

`db/init/02_seed.sql` are conturi si rezervari de test. Pentru instalarea reala baza se
porneste doar cu sporturile, terenurile si programul lor (`db/productie/02_date_initiale.sql`):

```bash
cp .env.example .env
# in .env: parola pentru Postgres, JWT_SECRET generat si
# DB_SEED_FILE=./db/productie/02_date_initiale.sql
docker compose up --build -d
docker compose exec backend python -m app.scripts.create_admin admin@usm.ro "parola-lunga" Ion Popescu
```

Datele initiale se incarca doar cand volumul bazei e gol (prima pornire). Pasii completi
sunt in manualul de utilizare din Confluence.

## Pornire locala (fara Docker pentru backend)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # pe Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload
```

## Migrari (Alembic)

Schema initiala vine din `db/init/01_schema.sql` (rulat de postgres la prima pornire a
containerului). Modificarile de dupa sunt migrari Alembic in `backend/alembic/versions/`:
`0001` e baseline-ul (nu face nimic), `0002` adauga rezervarile deschise si lista de asteptare.

```bash
cd backend
alembic upgrade head                       # aplica migrarile (o face si containerul la pornire)
alembic revision -m "descriere"            # migrare noua
```

## De adaugat

- `docs/campus-sports-booking-api.yaml`: contractul exportat din Swagger Editor
- `.github/workflows/`: pipeline-ul CI
