# Candidate acceptance image. The gateway, model adapters and Portal are excluded.
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /opt/sql-test
COPY agent/pyproject.toml ./pyproject.toml
COPY agent/src/agent3/evaluation/__init__.py agent/src/agent3/evaluation/sql_test_cases.py agent/src/agent3/evaluation/synthetic_sandbox.py ./src/agent3/evaluation/
# The full agent3 package initializer imports the service layer. The isolated
# evaluator requires only this package marker and the two evaluation modules.
RUN touch src/agent3/__init__.py \
    && python -m pip install --no-cache-dir . \
    && python -c "from agent3.evaluation import sql_test_cases, synthetic_sandbox"
USER 65532:65532
ENTRYPOINT ["python", "-m", "agent3.evaluation.sql_test_cases"]
