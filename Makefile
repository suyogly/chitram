.PHONY: install dev api web test build seed

install:
	python3 -m pip install -r apps/api/requirements.txt
	cd apps/web && npm install

api:
	PYTHONPATH=src:apps/api python3 -m uvicorn chitram_api.main:app --host 127.0.0.1 --port 8765

web:
	cd apps/web && npm run dev

dev: api

seed:
	PYTHONPATH=src:apps/api python3 -c "from chitram_api.services.seed import seed_demo; import json; print(json.dumps(seed_demo(), indent=1))"

test:
	PYTHONPATH=src:apps/api python3 -m unittest discover -s tests -v
	cd apps/web && npm run typecheck && npm test

build:
	cd apps/web && npm run build
