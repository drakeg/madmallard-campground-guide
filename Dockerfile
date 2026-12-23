FROM python:3.15-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home guide && mkdir /data && chown guide:guide /data
COPY app.py database.py branding.py ./
COPY static static
USER guide
ENV GUIDE_DB=/data/guide.sqlite3
EXPOSE 8000
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","2","app:create_app()"]
