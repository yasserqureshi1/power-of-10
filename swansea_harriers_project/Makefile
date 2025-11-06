# Makefile for Swansea Harriers Senior Men DB

.PHONY: help install dev scrape test build clean docker-build docker-run

help:
	@echo "Swansea Harriers Senior Men DB - Makefile Commands"
	@echo ""
	@echo "Development:"
	@echo "  make install       - Install Python dependencies"
	@echo "  make dev           - Run Flask development server"
	@echo "  make scrape        - Run full scraper refresh (local)"
	@echo "  make init-db       - Initialize/create database tables"
	@echo ""
	@echo "Testing:"
	@echo "  make test          - Run unit tests"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-build  - Build Docker image"
	@echo "  make docker-run    - Run Docker container locally"
	@echo ""
	@echo "Utilities:"
	@echo "  make clean         - Remove generated files and caches"

install:
	pip install -r requirements.txt

dev:
	@echo "Starting Flask development server..."
	@echo "Make sure you have a .env file (copy from .env.example)"
	python run.py

scrape:
	@echo "Running full scraper refresh..."
	python -m app.scraper

init-db:
	@echo "Initializing database..."
	python -c "from app.database import create_tables; create_tables(); print('Database initialized!')"

test:
	@echo "Running tests..."
	python -m pytest tests/ -v

docker-build:
	docker build -t swansea-harriers-app .

docker-run:
	docker run -p 5000:5000 \
		-e DATABASE_URL=sqlite:///./data/athletes.db \
		-e ACCESS_TOKEN=dev-token \
		-e ADMIN_TOKEN=admin-token \
		swansea-harriers-app

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type f -name ".DS_Store" -delete
	rm -rf .pytest_cache
	rm -rf *.egg-info
	@echo "Cleaned up generated files!"
