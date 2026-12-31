FROM ubuntu@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git openssh-client ca-certificates python3 curl make patch xz-utils unzip build-essential jq libarchive-tools && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:5c063e46bab0fbc1c17cc445d7ff129cbdcd0471be6ed83b6ab864f8143bc864 https://nodejs.org/dist/v26.13.1/node-v26.13.1-linux-x64.tar.xz /tmp/node.tar.xz
RUN bsdtar -xf /tmp/node.tar.xz --strip-components=1 -C /usr/local && rm /tmp/node.tar.xz
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libatomic1 fonts-liberation fonts-noto-color-emoji libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 libcairo2 libcups2t64 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0t64 libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2 libxshmfence1 procps && rm -rf /var/lib/apt/lists/*
USER ubuntu
WORKDIR /home/ubuntu
