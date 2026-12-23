# The hosted demo: the FastAPI app plus a Java runtime, so HermiT really runs online.
# Local use: docker build -t ai-act-radar . && docker run --rm -p 8000:80 ai-act-radar
FROM python:3.13-slim

COPY --from=eclipse-temurin:21-jre /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH

WORKDIR /srv
RUN pip install --no-cache-dir rdflib==7.6.0 owlready2==0.51 fastapi==0.168.4 uvicorn==0.58.0 pydantic==2.14.4

COPY src/normalize.py src/
COPY app app
COPY ontology ontology
COPY out/kg-inferred.ttl out/inferred-only.ttl out/

# The site is public, so the answer checker keeps to its rules and never calls an LLM.
ENV ARA_CHECKER_LLM=0 PYTHONUNBUFFERED=1
RUN python -m compileall -q app src

EXPOSE 80
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-80}"]
