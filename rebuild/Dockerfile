FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PDM_CHECK_UPDATE=false PDM_VENV_IN_PROJECT=1 PDM_USE_VENV=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libxml2-utils xmlsec1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pdm==2.29.7
COPY pyproject.toml pdm.lock ./
RUN pdm lock --check && pdm sync --prod --no-editable --no-self
COPY . .
RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app
EXPOSE 8100
CMD ["pdm", "run", "python", "manage.py", "runserver", "0.0.0.0:8100", "--noreload"]
