# Candidate development/acceptance image. No Portal files, secrets or database.
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /opt/sql-test
COPY agent/pyproject.toml ./pyproject.toml
COPY agent/src/agent3 ./src/agent3
COPY agent/src/dataagent_gateway ./src/dataagent_gateway
RUN python -m pip install --no-cache-dir .
USER 65532:65532
ENTRYPOINT ["python", "-m", "agent3.evaluation.sql_test_cases"]
