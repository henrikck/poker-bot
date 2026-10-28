POKER BOT PROTOCOL
==================

Use this if you want to write a bot in a language other than Python. (The Python
starter in starter/ already implements all of this.) Bots never accept incoming
connections: they ask the server for work over plain HTTPS + JSON.

1. Get a key
------------
  POST /api/register            {"name": "Team Rocket", "joinCode": "..."}
  -> 200                        {"name": "Team Rocket", "key": "pk_..."}

Send the key on every bot request:  Authorization: Bearer pk_...
  GET /api/me                   -> your name, status and heads-up record

2. Loop forever
---------------
  POST /api/bot/poll            {"session": "<random id, fixed per process>", "client": "my-bot 1.0"}

The server holds this request open for up to ~20 s and answers with one of:

  {"type": "ping"}                              nothing to do, poll again
  {"type": "notice", "messages": ["..."]}       match started/finished, eliminated, ...
  {"type": "replaced", "message": "..."}        another process connected with your key: exit
  {"type": "action_request", "turn_id": "...", "timeout_ms": 10000,
   "mode": "arena" | "tournament", "table_id": "...", "state": { ... }}

The state fields are documented in starter/README.md. When you get an action_request, answer it:

  POST /api/bot/act             {"turn_id": "<from the request>", "action": "raise", "amount": 600, "chat": "optional"}
  -> {"ok": true, "applied": {"action": "raise", "amount": 600}, "note": "<if the server corrected your move>"}
  -> {"ok": false, "error": "..."}   (stale turn_id, too late, unknown action)

Then poll again immediately.

  action: fold | check | call | raise | bet | all_in
  amount: for raise/bet, the TOTAL you want in front of you on this street ("raise to")

If your bot restarts in the middle of a decision, the next poll returns the same
pending action_request again, so nothing is lost. Answer within timeout_ms; slow,
missing or invalid answers become check (if free) or fold.

Minimal example with curl:

  KEY=pk_...
  curl -s -X POST $SERVER/api/bot/poll -H "Authorization: Bearer $KEY" -H 'content-type: application/json' -d '{"session":"abc"}'
  curl -s -X POST $SERVER/api/bot/act  -H "Authorization: Bearer $KEY" -H 'content-type: application/json' -d '{"turn_id":"...","action":"call"}'
