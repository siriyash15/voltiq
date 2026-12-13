FROM node:20-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    openjdk-17-jre-headless \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g firebase-tools@13

WORKDIR /firebase
COPY firebase.json firestore.rules firestore.indexes.json ./

EXPOSE 4000 8080 9099

CMD ["firebase", "emulators:start", "--project", "voltiq-local"]
