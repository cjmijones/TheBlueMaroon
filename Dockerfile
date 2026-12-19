FROM node:20-alpine AS frontend-build
WORKDIR /frontend
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLISHABLE_KEY
ARG VITE_API_DEV_URL
ARG VITE_FACTORY_MAINNET
ARG VITE_FACTORY_SEPOLIA
ARG VITE_NFT_MAINNET
ARG VITE_NFT_SEPOLIA
ARG VITE_VAULT_IMPL_MAINNET
ARG VITE_VAULT_IMPL_SEPOLIA
ARG VITE_ALCHEMY_MAINNET
ARG VITE_ALCHEMY_SEPOLIA
ARG VITE_WC_PROJECT_ID
COPY frontend/package*.json ./
RUN npm install --legacy-peer-deps
COPY frontend/ .
RUN test -n "$VITE_SUPABASE_URL" && test -n "$VITE_SUPABASE_PUBLISHABLE_KEY"
RUN npm run build

FROM python:3.12-slim AS backend-build
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini

COPY --from=frontend-build /frontend/dist ./frontend/dist

ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "debug"]
