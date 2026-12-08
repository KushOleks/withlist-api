.PHONY: install run docker-up docker-down test clean

# Install dependencies
# pip install -r requirements.txt
# Run locally
# python run.py
# Run with Docker
# docker-compose up -d
# Stop Docker
# docker-compose down
# View logs
# docker-compose logs -f api
# Clean Docker
# docker-compose down -v
# docker system prune -f
# Create migration
# alembic revision --autogenerate -m "$(name)"
# Apply migrations
# alembic upgrade head
# Check API health
# curl http://localhost:8000/health
.PHONY: k8s-up k8s-down k8s-deploy k8s-gitops
k8s-up:
	./scripts/k8s/up.sh
k8s-down:
	./scripts/k8s/down.sh
k8s-deploy:
	./scripts/k8s/deploy.sh
k8s-gitops:
	./scripts/k8s/gitops.sh

.PHONY: k8s-demo
k8s-demo:
	python3 scripts/k8s/demo.py
