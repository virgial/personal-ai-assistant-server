FROM python:3.12-slim
# Debian's docker.io package has no compose plugin
COPY --from=docker:29-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker:29-cli /usr/local/libexec/docker/cli-plugins /usr/local/libexec/docker/cli-plugins
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py dns_records.py ./
EXPOSE 8000
CMD ["python", "app.py"]
