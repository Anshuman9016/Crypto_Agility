#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CERTS_DIR="${SCRIPT_DIR}/certs"

mkdir -p "${CERTS_DIR}"

# 1. Generate CA configuration
cat <<EOF > "${CERTS_DIR}/ca.cnf"
[req]
distinguished_name = req_distinguished_name
x509_extensions = v3_ca
prompt = no

[req_distinguished_name]
C = US
ST = State
L = City
O = CryptoAgilityLab
OU = CA
CN = LabRootCA

[v3_ca]
basicConstraints = critical, CA:TRUE
keyUsage = critical, digitalSignature, cRLSign, keyCertSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
EOF

echo "Generating Root CA with proper keyUsage and basicConstraints..."
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -config "${CERTS_DIR}/ca.cnf" \
  -keyout "${CERTS_DIR}/ca.key" \
  -out "${CERTS_DIR}/ca.crt"

# 2. Generate Server Certificate
cat <<EOF > "${CERTS_DIR}/san.cnf"
[req]
distinguished_name = req_distinguished_name
req_extensions = v3_req
prompt = no

[req_distinguished_name]
C = US
ST = State
L = City
O = CryptoAgilityLab
OU = Services
CN = localhost

[v3_req]
basicConstraints = CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth, clientAuth
subjectAltName = @alt_names

[alt_names]
DNS.1 = localhost
DNS.2 = *.crypto-testbed.svc.cluster.local
DNS.3 = *.crypto-testbed.svc
DNS.4 = client-service
DNS.5 = service-a
DNS.6 = service-b
DNS.7 = service-c
DNS.8 = host.docker.internal
IP.1 = 127.0.0.1
EOF

echo "Generating Server Key & CSR..."
openssl req -newkey rsa:2048 -nodes \
  -config "${CERTS_DIR}/san.cnf" \
  -keyout "${CERTS_DIR}/server.key" \
  -out "${CERTS_DIR}/server.csr"

echo "Signing Server Certificate with Lab CA..."
openssl x509 -req -in "${CERTS_DIR}/server.csr" \
  -CA "${CERTS_DIR}/ca.crt" \
  -CAkey "${CERTS_DIR}/ca.key" \
  -CAcreateserial \
  -out "${CERTS_DIR}/server.crt" \
  -days 365 \
  -extfile "${CERTS_DIR}/san.cnf" \
  -extensions v3_req

rm -f "${CERTS_DIR}/server.csr" "${CERTS_DIR}/san.cnf" "${CERTS_DIR}/ca.cnf" "${CERTS_DIR}/ca.srl"

echo "Lab certificates successfully generated in ${CERTS_DIR}"
