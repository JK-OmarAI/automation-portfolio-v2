# Review exceptions

| Input or operation | Expected handling |
| --- | --- |
| Malformed or non-finite budget | Reject before scoring |
| Duplicate fingerprint | Retain one queue entry |
| HTML in a field | Escape the message preview |
| Repeated final decision | Preserve the first decision |

Run [the regression suite](test_v2.py) from a disposable copy. The in-memory demonstration loses its queue on close. A real system would require a durable store and explicit retention rules.
