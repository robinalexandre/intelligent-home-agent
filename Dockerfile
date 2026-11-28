FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Optional parts of the agent (pyproject.toml): "documents" for PDFs, forms and drawings.
# Add "video" for MP4 animations (some 40 MB more): --build-arg EXTRAS=documents,video.
# Add "subscription" for Claude on a Claude plan (docs/subscription.md; Claude Code
# itself, some 400 MB): EXTRAS=documents,subscription.
# "voice" transcribes the voice messages sent in a chat (docs/chat.md).
# Add "curation" for the nightly review's lessons curated into notes (docs/review.md).
# Empty for the smallest image:
#   --build-arg EXTRAS= --build-arg FONT_PACKAGES= --build-arg PDF_PACKAGES=
ARG EXTRAS=documents
# Fonts for the PDFs and drawings the agent makes: DejaVu covers Latin with accents, Greek,
# Cyrillic and currency signs in 3 MB; Inter is the PDFs' house font, Noto Color Emoji
# their emoji. For other scripts see docs/documents.md.
ARG FONT_PACKAGES="fonts-dejavu-core fonts-inter fonts-noto-color-emoji"
# Pango, which WeasyPrint (the documents extra) lays the PDFs out with.
ARG PDF_PACKAGES="libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0"
# Other Debian packages a feature needs: adb for the TV navigator (docs/home-devices.md).
ARG SYSTEM_PACKAGES=

WORKDIR /app
RUN if [ -n "$FONT_PACKAGES$PDF_PACKAGES$SYSTEM_PACKAGES" ]; then apt-get update \
    && apt-get install -y --no-install-recommends $FONT_PACKAGES $PDF_PACKAGES $SYSTEM_PACKAGES \
    && rm -rf /var/lib/apt/lists/*; fi
COPY pyproject.toml README.md ./
COPY src ./src
# claude-agent-sdk only as a wheel: its source package has no Claude Code in it.
RUN pip install --only-binary=claude-agent-sdk ".[crypt${EXTRAS:+,$EXTRAS}]" && useradd --create-home --uid 10001 agent \
    && mkdir /app/data && chown agent /app/data

USER agent
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"

CMD ["uvicorn", "intelligent_home_agent.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
