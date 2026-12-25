FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt seed.py ./
RUN pip install --no-cache-dir -r requirements.txt && python seed.py
COPY commerce.py server.py agent.py schemas.py index.html ./
RUN useradd -m genie && mkdir /state && chown genie /state
ENV TWIGGY_DB=/state/twiggy.sqlite3 PORT=8000
USER genie
CMD ["sh","-c","exec python -m uvicorn server:app --host 0.0.0.0 --port \"$PORT\""]
