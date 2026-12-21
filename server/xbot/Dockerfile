# X bot for the Grand Prix results (docs/xbot.md). Build context: server/ (it needs the monster catalog).
FROM python:3.13-alpine3.22

RUN apk add --no-cache font-noto font-noto-cjk \
    && addgroup -S xbot && adduser -S -G xbot xbot
WORKDIR /app
COPY xbot/requirements.txt .
RUN pip install --no-cache-dir --no-compile -r requirements.txt
COPY xbot/xbot.py ./
COPY dashboard/data/monsters.json ./monsters.json

# The state volume (posted editions, X token) starts as a copy of this folder, so it must be the bot's.
RUN mkdir /state && chown xbot:xbot /state

USER xbot
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    XBOT_CATALOG=/app/monsters.json XBOT_ASSETS=/assets XBOT_STATE=/state/state.json \
    XBOT_API=http://dashboard:8090/api/v1
CMD ["python", "-I", "xbot.py", "run", "--every", "3600"]
