FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY watches.example.toml /app/watches.toml
ENTRYPOINT ["python", "-m", "motix.probe"]
CMD ["--help"]
