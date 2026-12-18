# Bellwright admin connection

`admin-exchange.json` holds lines the real Bellwright dedicated server sent on its admin connection
(change `bellwright-driver`, task 4.1). The driver tests replay them from a fake listener; the
driver must not rely on anything that does not appear here or in that change's design.

- Recorded: 2026-12-18, Steam app 4664430, build 27321486, Windows 11. The server ran with
  `MIST_ADMIN_SECRET` and `MIST_ADMIN_PORT` in its environment and listened on `127.0.0.1`.
- Exchange: the client sends `{"secret": "..."}` and a newline; the server answers `hello`. The
  client sends `{"id": 1, "cmd": "<name>", "args": {}}`; the server answers one line from `replies`.
  `unknown` is the answer to a command the server does not have (`save`).
- No personal data: the secret used was a throwaway value, and it is not recorded.
