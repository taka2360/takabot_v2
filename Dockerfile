FROM python:3.12-slim

# ログを即時出力
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATA_FILE=/data/schedules.json

WORKDIR /app

# 依存を先に入れてレイヤキャッシュを効かせる
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ソースをコピー
COPY bot.py storage.py scheduler.py commands.py ./

# JSON 永続化用ボリューム
VOLUME ["/data"]

CMD ["python", "bot.py"]
