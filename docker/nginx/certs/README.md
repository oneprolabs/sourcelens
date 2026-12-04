# SSL Certificates Directory

This directory contains SSL certificates for HTTPS configuration.

## Development Environment (Self-Signed Certificate)

For local development and testing, use a self-signed certificate:

```bash
# Generate self-signed certificate (valid for 365 days)
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout nginx-selfsigned.key \
  -out nginx-selfsigned.crt \
  -subj "/C=CN/ST=Beijing/L=Beijing/O=DevMind/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,DNS:*.localhost,IP:127.0.0.1"
```

**Generated files:**
- `nginx-selfsigned.crt` - Certificate file
- `nginx-selfsigned.key` - Private key file

**Browser Warning:**
Self-signed certificates will show security warnings in browsers. This is normal for development.

## Production Environment (Real Certificate)

For production deployment, use certificates from a trusted Certificate Authority:

### Option 1: Let's Encrypt (Free, Recommended)

Using Certbot:

```bash
# Install certbot
sudo apt-get install certbot

# Generate certificate
sudo certbot certonly --standalone -d yourdomain.com

# Copy certificates to this directory
sudo cp /etc/letsencrypt/live/yourdomain.com/fullchain.pem ./nginx-selfsigned.crt
sudo cp /etc/letsencrypt/live/yourdomain.com/privkey.pem ./nginx-selfsigned.key
```

**Auto-renewal:**
```bash
# Test renewal
sudo certbot renew --dry-run

# Setup auto-renewal (cron)
0 0 * * * certbot renew --quiet --post-hook "docker restart backend-nginx"
```

### Option 2: Commercial CA (e.g., DigiCert, GeoTrust)

1. Generate CSR (Certificate Signing Request):
   ```bash
   openssl req -new -newkey rsa:2048 -nodes \
     -keyout nginx-selfsigned.key \
     -out domain.csr \
     -subj "/C=CN/ST=Beijing/L=Beijing/O=YourCompany/CN=yourdomain.com"
   ```

2. Submit `domain.csr` to your CA provider

3. Download and save the issued certificate:
   ```bash
   # Save as nginx-selfsigned.crt
   cat your-certificate.crt intermediate.crt > nginx-selfsigned.crt
   ```

### Option 3: Nginx Proxy Manager (External)

Both production Compose modes support an external TLS terminator forwarding to
the SourceLens nginx HTTP listener. The external proxy must preserve the public
`Host` (including an explicit port) and **overwrite** the incoming
`X-Forwarded-Proto` with the original client scheme. For an nginx edge that
terminates the public TLS connection itself, the effective proxy location uses:

```nginx
proxy_set_header Host $http_host;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_intercept_errors off;
```

If TLS terminates at an earlier hop, the last proxy must obtain the scheme
from that trusted hop, and emit one `http` or `https` value to SourceLens.

On the SourceLens host, put the **immediate proxy's socket IP as seen by the
SourceLens nginx container** in a local
`docker/nginx/conf.d/proxy-headers/trusted-peers/edge.conf`. Use exact IPs
with one entry per line; for example:

```nginx
192.0.2.10 1;
```

The file is local to the installation and installers do not overwrite it.
The visitor IP delivered in `X-Real-IP` does not select the trusted peer.
Use a stable proxy address on a private path. Restrict the origin so public
traffic can reach it only through the external proxy; do not allowlist a shared
NAT or bridge gateway that also represents direct or untrusted clients. If the
proxy cannot be distinguished from those clients, fix the network path before
enabling trust. With no entries, SourceLens ignores inbound forwarded scheme
headers; direct HTTP and direct TLS use their own scheme.

Before putting this configuration into service, validate it with
`docker compose exec nginx nginx -t` (select the corresponding production
Compose file), then reload nginx using the normal deployment procedure. With
an authorized test account and enough visible assistants for multiple pages,
request `/api/lens/assistants/?page_size=1` through the public HTTPS endpoint.
Check that its next and previous links keep the public scheme, authority and
path, and that following them returns 200 without a redirect. If direct
HTTP or TLS is also supported, verify those entry points separately.

## File Naming Convention

For consistency, rename your certificates to:
- `nginx-selfsigned.crt` - Certificate (development)
- `nginx-selfsigned.key` - Private key (development)

Or for production:
- `production.crt` - Production certificate
- `production.key` - Production private key

Update `docker/nginx/default.conf` accordingly:
```nginx
ssl_certificate /etc/nginx/certs/production.crt;
ssl_certificate_key /etc/nginx/certs/production.key;
```

## Security Notes

⚠️ **Certificate files are committed to version control for convenience.**

**Note:** These are self-signed certificates for development/testing.
For production, consider using Let's Encrypt or other trusted CA certificates.

## Certificate Validation

Test your certificate:

```bash
# Check certificate expiry
openssl x509 -in nginx-selfsigned.crt -noout -dates

# Verify certificate and key match
openssl x509 -noout -modulus -in nginx-selfsigned.crt | openssl md5
openssl rsa -noout -modulus -in nginx-selfsigned.key | openssl md5
# The two MD5 hashes should match
```

## Quick Start

### Development:
```bash
# Already generated (self-signed)
# Just start services
docker-compose -f docker-compose.dev.yml up -d
```

### Production:
```bash
# 1. Obtain real certificate (Let's Encrypt or CA)
# 2. Copy to this directory
# 3. Ensure files are named correctly
# 4. Restart nginx
docker restart backend-nginx
```
