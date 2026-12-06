#!/bin/bash
# throwaway TLS for the R11 broker (SAN: radical.3's public IP)
R=$HOME/dt-r11/run; T=$R/tls; mkdir -p $T; chmod 700 $T
openssl req -x509 -newkey rsa:2048 -nodes -days 3 -subj "/CN=dt-r11" \
    -addext "subjectAltName=IP:95.217.193.116,IP:127.0.0.1,DNS:localhost" \
    -keyout $T/broker_key.pem -out $T/broker_cert.pem 2>/dev/null
$R/ve/bin/python -c "import secrets; print(secrets.token_urlsafe(32))" > $T/broker.token
chmod 600 $T/*
mkdir -p $R/home/.radical/orbit; chmod 700 $R/home/.radical $R/home/.radical/orbit
cp $T/broker_cert.pem $T/broker.token $R/home/.radical/orbit/
ls -l $T
