FROM debian:13-slim
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends \
      librsvg2-bin imagemagick grub-common fonts-inter fonts-dejavu-core fonts-jetbrains-mono python3 fontconfig >/dev/null \
    && rm -rf /var/lib/apt/lists/*
