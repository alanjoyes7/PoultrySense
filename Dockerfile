FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home poultry && mkdir /data && chown poultry /data
COPY app.py model_store.py mongo_store.py cloud_media.py media_types.py PoultrySense_Colab.ipynb ./
COPY static/ static/
COPY models/packaged.onnx models/behaviour.onnx models/
COPY models/trial/*.onnx models/trial/
USER poultry
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/live',timeout=3)"
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8000","--workers","1"]
