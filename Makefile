.PHONY: test run docker-up docker-down install

install:
	./scripts/setup-venv.sh

setup: install

test:
	pytest -v

run-account:
	cd account-service && uvicorn app.main:app --host 0.0.0.0 --port 8001

run-gateway:
	cd gateway && ACCOUNT_SERVICE_URL=http://localhost:8001 uvicorn app.main:app --host 0.0.0.0 --port 8000

docker-up:
	docker compose up --build

docker-down:
	docker compose down
