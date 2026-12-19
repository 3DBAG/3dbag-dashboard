_default:
    just --list

# Start the development server
run:
    uv sync --locked
    uv run --locked python -m dashboard.wsgi