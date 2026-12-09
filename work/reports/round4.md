# Round 4: https://github.com/browser-use/sdk/pull/498

I found 1 medium issue and no high issue at e595bc6.
I checked cbb051e..e595bc6 and respected the accepted differences.

## Medium: Python sync reset still has a thread race

Location: `browser-use-python/src/browser_use_sdk/_core/oauth.py:150`.

The identity comparison and cache reset run outside `_thread_lock`.
A thread can stop after the comparison succeeds and before the reset assignment.
Another thread can then replace the token, which the first thread clears.

Concrete failing sequence:

1. Two sync auth flows send token 1.
2. Thread A receives 401 and passes `self._token is sent`.
3. Thread A stops before line 151 assigns the empty SecretStr.
4. Thread B handles its 401 and clears token 1.
5. Another call fetches token 2 and completes successfully.
6. Thread A resumes and clears token 2.
7. The next call must fetch another token.

`round4-proof/thread-reset.py` reproduces this sequence with the actual auth flow.
A Python trace hook controls the thread switch at the reset line.
Events coordinate the threads; the test uses no fixed sleeps.
The test does not replace the auth implementation.
After token 2 succeeds, the delayed reset makes `auth._stale()` return True.

Serialize token comparison and reset with token replacement.
For sync callers, the existing refresh lock can protect the comparison and reset together.
The current regression test sends an old response after refresh, but it does not cover this thread interleaving.

## Verified fixes

- The original delayed-401 proof now passes in TypeScript and Python async calls.
- Both proofs issue only 2 tokens and preserve token 2 after the old response arrives.
- `repr(vars(auth))` no longer contains the cached Python token.
- TypeScript BrowserConnection inspection hides the ticket.
- The connection token and authorization header remain readable for browser clients.
- TypeScript build and type checks pass.
- TypeScript tests: 303 pass, 4 skip.
- Python tests: 313 pass, 26 deselect.

This is review pass 4 overall and the first pass over this change.
The pass finds no new low issue.
The sync thread race remains the only verified medium issue in this round.
I made no source change, push, merge, or publication.
