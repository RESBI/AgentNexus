.PHONY: install-backend install-sdk install-frontend run-backend run-frontend test

install-backend:
	pip install -r backend/requirements.txt

install-sdk:
	pip install -e agent_sdk

install-frontend:
	cd frontend && npm install

run-backend:
	PYTHONPATH=backend uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run-frontend:
	cd frontend && npm run dev

test:
	python3 -m pytest -v tests/
