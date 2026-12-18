# Packs the assistant and LaneSure's data into one container (Cloud Run, Render, Fly, or docker run locally).
# Scans and images are read by a vision model through the API, so no Tesseract is needed.
FROM python:3.12-slim
WORKDIR /srv
COPY app/requirements.txt app/requirements-embeddings.txt app/
RUN pip install --no-cache-dir -r app/requirements.txt -r app/requirements-embeddings.txt
COPY . .
ENV PORT=8000 FASTEMBED_CACHE=/srv/.fastembed
EXPOSE 8000
# Pass keys at run time: docker run --env-file app/.env -p 8000:8000 lanesure
CMD ["python", "app/app.py"]
