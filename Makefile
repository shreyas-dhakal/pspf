.PHONY: setup start stop migrate logs health sync-intelligence test lint

setup:
	@test -f .env || cp .env.example .env
	docker compose build

start:
	docker compose up --build -d

stop:
	docker compose down

migrate:
	docker compose run --rm backend alembic upgrade head

logs:
	docker compose logs -f --tail=200

health:
	@curl -fsS http://localhost:8000/api/v1/health && echo
	@docker compose ps

sync-intelligence:
	docker compose run --rm backend python -m app.jobs.sync_intelligence

test:
	cd apps/backend && python -m pytest -q

lint:
	cd apps/backend && ruff check .
