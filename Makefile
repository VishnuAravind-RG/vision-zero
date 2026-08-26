.PHONY: help install install-dev test cov lint fmt run dashboard sim demo bench kafka kafka-down clean

help:
	@echo "install      Install runtime dependencies"
	@echo "install-dev  Install test/lint dependencies only (fast, no torch)"
	@echo "test         Run the test suite"
	@echo "cov          Run tests with a coverage report"
	@echo "lint         Run ruff"
	@echo "fmt          Auto-fix lint issues"
	@echo "kafka        Start Kafka + Zookeeper"
	@echo "dashboard    Run the live dashboard on :5000"
	@echo "run          Run the edge pipeline (needs a camera)"
	@echo "sim          Run the road simulator (no camera needed)"
	@echo "demo         Fire one valid and one tampered alert"
	@echo "bench        Run benchmarks"

install:
	pip install -r requirements.txt

install-dev:
	pip install -r requirements-dev.txt

test:
	pytest

cov:
	pytest --cov --cov-report=term-missing

lint:
	ruff check .

fmt:
	ruff check --fix .

kafka:
	cd docker && docker compose up -d

kafka-down:
	cd docker && docker compose down

dashboard:
	python src/dashboard_server.py

run:
	python main.py

sim:
	python scripts/road_simulator.py

demo:
	python scripts/demo_fire.py
	python scripts/demo_fire.py --tamper

bench:
	python scripts/benchmark.py --tracker-only

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .coverage htmlcov
