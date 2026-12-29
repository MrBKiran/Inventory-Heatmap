FROM python:3.13-slim

WORKDIR /app

# Install the packages first. Docker remembers this step, so changing our own
# code later does not install everything again.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Do not run as the all-powerful root user.
RUN useradd --create-home stock && chown stock /app
USER stock

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os, urllib.request as r; r.urlopen('http://localhost:' + os.environ.get('PORT', '8501') + '/_stcore/health')"

# Some hosting services choose the port themselves and tell us in PORT.
CMD ["sh", "-c", "exec streamlit run app.py --server.address=0.0.0.0 --server.port=${PORT:-8501} --server.headless=true"]
