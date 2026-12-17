# BLACK FOX BD — v4 diagnosis & fix

## What the panel showed (screenshots)

| Field | Value |
|---|---|
| Page | `/dashboard` → "My Guilds" |
| Guild name | POOKIE ⚡ CITY (Lv.5) |
| Guild ID | 3098480694 |
| Region | BD |
| Members | 45/45 |
| Clan total glory | 97,226 |
| Weekly | 27,513 · week gain **+0** |
| Squad | `#3098480694 BD · 4 bots` |
| Squad KPI | `4/4` alive, **`0/4 in guild`** |
| Bots | BFBXTYXY, BFB3G7SE, BFBNSQFG, BFB2IV2D — all `Lv.2 · 0 done`, `0 G` |
| Matches | 27 live, **0 completed** |

The in-game guild screen (screenshots 3 & 4) shows the real roster: **41/45**, and none of the four BFB bots are in it.

So the panel was already saying `0/4 in guild` and `0 G` per bot — but the guild card still rendered a full guild header with 97,226 glory and a green "IN MATCH" badge, which reads as "the bot is in the guild and farming". It was not.

## Root cause 1 — false success in `join_clan()`

`app.py` `join_clan()` treated **HTTP 200 from `/RequestJoinClan` as success**:

```python
if resp.status == 200:
    bot_state.log(f"[CLAN] Join Request Sent ...", "success")
    return True, ""
```

But `RequestJoinClan` returns 200 for an **accepted application**, not for membership. The guild's `approvalMethod` is **2** (approval required), so a 200 means "your request is queued for an officer", and the account stays a non-member indefinitely.

Worse, the return value was thrown away at the call site:

```python
asyncio.create_task(join_clan(account_data["token"], clan_id))
```

No result captured, no state written, no error surfaced. The panel had nothing to show, so it fell back to the guild's own numbers.

## Root cause 2 — `in_guild` derived from an empty map

`api_teams()` computed membership as:

```python
in_guild = (gid in member_glory_map) or (auid in member_glory_map)
```

`member_glory_map` comes from `_extract_member_glory()`, which returns `{}` whenever the roster parse fails — and it always fails here, because **Garena returns a 0-byte body from `/GetClanMembers` to a non-member**. An empty map made every bot `in_guild = False`, but nothing recorded *why*, and the guild card still rendered the guild's aggregate glory as if the squad were contributing.

## Root cause 3 — glory was a local counter, not guild glory

`play_game()` called `add_glory(1)` on every UDP idle timeout:

```python
if time.time() - last_activity > MATCH_IDLE_TIMEOUT:
    completed = True
    await add_glory(1)
```

`add_glory()` writes to `glory.json` — a **local file**. It never touches Garena. So the "glory" counter climbed while the guild's real weekly glory stayed at 27,513 (`+0`). The bots also never actually finished a match: `0 completed` against `27 live` means every session died on the 30 s idle timeout, not on a real match end.

## Fixes

1. **`verify_clan_membership()`** — new. After `RequestJoinClan` returns 200, the bot re-reads `/GetClanMembers` and `/GetClanMainPageInfo` and only reports success if the roster proves it. Garena serves the roster **only to members** (non-members get 0 bytes), so a non-empty `/GetClanMembers` body is itself proof; a parsed uid match is checked first.
2. **`join_clan()` returns the verified result** — 200 alone is no longer success. On failure it returns the real reason (`BR_CLAN_CLAN_IS_FULL`, `Not a member on the server (request pending approval or rejected)`, …).
3. **`BotState.set_join_state()`** — records `join_ok`, `join_error`, `join_checked_at` per account. The auto-join task now awaits the result and writes it.
4. **`in_guild` requires a synced roster** — `sync_ok = ch_rec["last_sync_ok"]` must be true *and* the uid must appear in the member map. A stale or empty map can no longer claim membership.
5. **`clan_glory` is 0 without a server member map** — no more falling back to a local counter.
6. **`total_glory` is guild weekly glory only** — `glory.json` is no longer used as a display source. New `glory_source` field says `guild_weekly_sync` or `none`.
7. **`add_glory(1)` removed from the match loop** — a UDP idle timeout is not a completed match and must not increment anything.
8. **Dashboard** — unverified bots show `Not in guild` instead of `0 G`, and a red `Join failed: <reason>` line under the bot tile.

## Verified

| Case | Result |
|---|---|
| Fresh account, never joined, `verify_clan_membership` | `False` — "Not a member on the server" |
| `join_clan` into open guild 3100469366 (21/25) | `True` — "Verified member of Guild 3100469366 (BD)" |
| `join_clan` into full guild 3098480694 (45/45) | `False` — "Guild POOKIE ⚡ CITY is full (45/45)" |

## Why the bots still will not farm glory

The guild is **45/45 full**. No bot can join until a slot frees. Even with a slot, `approvalMethod=2` means an officer must approve each request — the bot can only queue it. And glory only rises when a real match completes; the current UDP session dies on the 30 s idle timeout without a `RUDP_MATCH_END` (CMD 103/107), so `0 completed` is accurate, not a display bug.
