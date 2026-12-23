# shortlink

A small HTTP service that turns long URLs into short codes and redirects visitors.

## Run

    npm install
    npm run build
    npm start

The server listens on port 8080; set `PORT` to change it.
Links expire after the number of days in `LINK_TTL_DAYS` (default 30).

## API

- `POST /links` with a JSON body `{"url": "..."}` returns `{"code": "..."}`.
- `GET /<code>` redirects to the original URL, or answers 404.

Run the tests with `npm test`.
