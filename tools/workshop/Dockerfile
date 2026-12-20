FROM ubuntu@sha256:b70dd3c4c01054b2d52f59986b17a9b070612a0a8eee1bc8a8dde885bd120e18
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git openssh-client ca-certificates python3 curl make patch xz-utils unzip build-essential jq && rm -rf /var/lib/apt/lists/*
ADD --checksum=sha256:5c063e46bab0fbc1c17cc445d7ff129cbdcd0471be6ed83b6ab864f8143bc864 https://nodejs.org/dist/v26.13.1/node-v26.13.1-linux-x64.tar.xz /tmp/node.tar.xz
RUN tar -xJf /tmp/node.tar.xz --strip-components=1 -C /usr/local && rm /tmp/node.tar.xz
USER ubuntu
WORKDIR /home/ubuntu
