DEMO := docker compose -f compose.demo.yaml
TEST_UI := PORT=8180 MAIL_PORT=8125 SITE_URL=http://localhost:8180 $(DEMO) -p prior-auth-e2e

.PHONY: demo demo-stop demo-reset real real-stop check test test-server test-ui

demo: ## Start the demo at http://localhost:8080
	$(DEMO) up -d --build --wait
	@echo "Open http://localhost:8080. Emails land at http://localhost:8025."

demo-stop:
	$(DEMO) down

demo-reset: ## Throw the demo away and start a fresh one
	$(DEMO) down --volumes
	$(MAKE) demo

real: ## Start the real app, empty
	docker compose up -d --build --wait

real-stop:
	docker compose down

check: ## Format, lint and types
	cd server && uv run ruff format --check && uv run ruff check && uv run mypy
	cd ui && npm run lint && npx tsc --noEmit

test: test-server test-ui

test-server:
	docker compose -f compose.test.yaml up -d --wait
	cd server && uv run pytest -q

test-ui: ## Browser tests, always on a fresh demo
	$(TEST_UI) down --volumes
	$(TEST_UI) up -d --build --wait
	cd ui && npx playwright test; result=$$?; cd .. && $(TEST_UI) down --volumes; exit $$result
