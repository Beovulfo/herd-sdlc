herd verify prints "1m 5s" where it used to print "1m 05s"

The elapsed times in `herd verify` output, the caveat log and the final report lost their zero padding: 65 seconds
shows as "1m 5s" and three minutes as "3m 0s". They used to read "1m 05s" and "3m 00s", and scripts that read the
report expect that form.

Possibly related, this showed up in the same session:

```
Traceback (most recent call last):
  File "/usr/lib/python3.12/json/decoder.py", line 353, in raw_decode
    obj, end = self.scan_once(s, idx)
json.decoder.JSONDecodeError: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)
  File "plugin/scripts/herd_detect.py", line 88, in detect
```
