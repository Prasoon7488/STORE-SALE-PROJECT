FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2
WORKDIR /app
COPY requirements-serving.txt .
RUN pip install --no-cache-dir -r requirements-serving.txt && useradd --system --uid 10001 --no-create-home retail
COPY retail/__init__.py retail/contract.py retail/inference.py retail/passwords.py ./retail/
COPY retail/api/__init__.py retail/api/auth.py retail/api/store.py retail/api/app.py ./retail/api/
COPY retail/api/identities.py ./retail/api/
RUN mkdir -p /app/artifacts
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=3).read()"
CMD ["python","-m","uvicorn","retail.api.app:app","--host","0.0.0.0","--port","8000"]
