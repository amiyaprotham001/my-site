FROM python:3.12-alpine@sha256:f78d4aeebc7903c6a445e7480e2d765dc0f67e6d235564e66f1f556172e60612
WORKDIR /app
COPY proxy.py .
RUN addgroup -S -g 10004 proxy \
    && adduser -S -D -H -u 10004 -G proxy proxy
USER 10004:10004
EXPOSE 3128
CMD ["python", "-u", "proxy.py"]
