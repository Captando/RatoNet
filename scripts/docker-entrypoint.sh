#!/bin/sh
# Como root (padrão do container): acerta o dono do volume de dados, que em instalações
# antigas foi criado por root, e entrega o processo ao usuário ratonet.
set -e
if [ "$(id -u)" = "0" ]; then
    mkdir -p /app/data
    chown -R ratonet:ratonet /app/data
    exec setpriv --reuid=ratonet --regid=ratonet --init-groups "$@"
fi
exec "$@"
