# pstack-builds
Release tooling for PStack Gatekeeper and PStack Workshop.

See [Recover a local PStack candidate](BOOTSTRAP.md) for collection, signing, and authenticated offline restore.

Run the recovery tests with Python 3.10 or later and OpenSSL installed.

```sh
python3 -B -m unittest discover -s tests -v
```

The command must report tests run and `OK` with exit zero. An empty test run or nonzero exit fails verification.
