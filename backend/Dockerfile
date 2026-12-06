# Same Python as the tests run on (audit P11-02: the image used 3.12 while tests ran on 3.13).
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Exact, hash-checked versions (audit P11-02): every build installs what the tests passed with, and a tampered
# package download is refused. Update with: uv pip compile pyproject.toml --python-version 3.13 --generate-hashes
#   -o requirements.lock   (and the same with --extra dev -o requirements-dev.lock), then run the tests.
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY . .
RUN useradd -m app && chown -R app /app
USER app
