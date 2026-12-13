FROM python:3.12-slim

WORKDIR /app/backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend/apps/api:/app/backend/packages/optimizer/src:/app/backend/packages/forecast/src:/app/backend/packages/simulator/src

RUN pip install --no-cache-dir --upgrade pip

COPY pyproject.toml ./
COPY packages/optimizer/pyproject.toml packages/optimizer/pyproject.toml
COPY packages/forecast/pyproject.toml packages/forecast/pyproject.toml
COPY packages/simulator/pyproject.toml packages/simulator/pyproject.toml

RUN pip install --no-cache-dir \
    fastapi>=0.115.0 \
    "uvicorn[standard]>=0.34.0" \
    pydantic>=2.10.0 \
    pydantic-settings>=2.7.0 \
    firebase-admin>=6.6.0 \
    google-genai>=1.0.0 \
    httpx>=0.28.0 \
    numpy>=2.0.0 \
    scipy>=1.14.0 \
    highspy>=1.8.0 \
    dwave-samplers>=1.4.0 \
    qiskit>=1.3.0 \
    qiskit-aer>=0.15.0 \
    pandas>=2.2.0 \
    scikit-learn>=1.5.0 \
    xgboost>=2.1.0

COPY apps/api apps/api
COPY packages packages
COPY scripts scripts

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
