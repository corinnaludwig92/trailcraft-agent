.PHONY: install lint typecheck test eval playground tf-validate deploy

install:
	uv sync --extra dev

lint:
	uv run ruff check app tests
	uv run ruff format --check app tests

typecheck:
	uv run mypy app

test:
	uv run pytest tests/unit -v

eval:
	uv run pytest tests/eval -v

eval-cli:
	# Run automated golden-dataset evaluation via Google Agents CLI
	uvx google-agents-cli eval run --config tests/eval/eval_config.yaml

playground:
	# Launch local interactive ADK web playground
	uv run adk web app

tf-validate:
	cd deployment/terraform && terraform init -backend=false && terraform validate

deploy:
	# Deploy TrailCraft to Google Cloud Agent Runtime via Google Agents CLI
	uvx google-agents-cli deploy --source app --terraform-dir deployment/terraform
