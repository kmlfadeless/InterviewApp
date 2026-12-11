# Short commands for local testing with Docker Desktop (compose.yaml). Recipes contain only plain commands,
# so they work with any shell make picks (sh or cmd.exe).
.DEFAULT_GOAL := help
.PHONY: help start stop restart logs check

help:
	@echo make start    - build the image and start the app: http://localhost:8501
	@echo make stop     - stop the app
	@echo make restart  - stop, then start again
	@echo make logs     - follow the app output, Ctrl+C to leave
	@echo make check    - the CI checks in Docker: ruff lint, ruff format, pytest

start:
	docker compose up --detach --build --wait
	@echo App: http://localhost:8501 - code changes reload on save, settings come from .env

stop:
	docker compose --profile "*" down

restart: stop start

logs:
	docker compose logs --follow app

check:
	docker compose run --rm check
