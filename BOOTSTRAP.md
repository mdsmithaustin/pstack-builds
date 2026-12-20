# Recover a local PStack candidate

Use this procedure for PStack Gatekeeper and PStack Workshop trial media. Use synthetic files and temporary test keys for local rehearsals. Only the maintainer can approve a production restore. Get that approval before you restore production data.

Keep a trusted copy of this guide, `tools/restore`, and the maintainer's public verification key independently of the media. The verifier requires Python 3.10 or later and the OpenSSL command line on a trusted Linux or macOS host.

## Collect approved inputs

Stage the approved input files in a private directory. For a complete candidate, include both repositories' tracked source archives, Git bundles with the selected and prior release history, pinned dependency files, licenses, installer, test fixtures, and restorable build environments. Include each required OS library, compiler, SDK, browser, and verification tool for the target. Use a loadable image archive for Linux and a restorable native environment for macOS, subject to redistribution terms.

Prepare a JSON allowlist with `schema` set to `1` and a nonempty `files` array. Each file record has these fields.

| Field | Value |
| --- | --- |
| `name` | Relative file name within the staging directory. Separate segments with a single forward slash. Start each with an ASCII letter or digit. Use only ASCII letters, digits, dots, underscores, and hyphens. Never end a segment with a dot. |
| `size` | Reviewed byte count as an integer. |
| `sha256` | Reviewed SHA-256 as 64 lowercase hexadecimal digits. |
| `origin` | Source revision or exact pinned input reference. |
| `license` | License identifier or recorded license terms. |
| `components` | Array containing `pstack-gatekeeper`, `pstack-workshop`, or both. |

Reserve `tools/restore` and `BOOTSTRAP.md` for the collector. Use unique file names and spell each path segment consistently, including case. For example, `Gate/a` and `gate/b` conflict. A file cannot also be a directory, so `gate` conflicts with `gate/a`. These rules also apply to the reserved names.

Review every allowlisted file before collection. Keep credentials, signing keys, user caches, sessions, and gate databases outside the input directory. Preserve source file modes and links inside the source archives. The collector accepts regular files and rejects symbolic links, missing files, and digest mismatches. It adds the matching verifier and guide to the inventory.

The collector identifies each bootstrap file by its path and content digest in `mdsmithaustin/pstack-builds:<path>@sha256:<digest>`. Compare the digest with the SHA-256 of your trusted copy. The bootstrap license value `NOASSERTION` means license review is pending. It grants no redistribution rights. Keep the media private until the maintainer clears redistribution for every file.

Set `input_dir`, `allowlist`, and `candidate` to the staged directory, approved JSON file, and a new output directory. The output parent must already exist. Collection and unpack require a filesystem that supports exclusive directory renames and a host with Linux `renameat2` or macOS `renamex_np`. Both commands refuse to replace an existing directory.

```sh
python3 -I tools/restore collect --input-dir "$input_dir" --allowlist "$allowlist" --output "$candidate"
```

The collector writes `inventory.json`, `BOOTSTRAP.md`, and `objects/sha256/<digest>`. Multiple names can refer to one object. The inventory limit is 16 MiB. Verification accepts detached signatures up to 16 KiB. A nonzero exit means collection failed. The output directory appears only after all files pass their checks.

## Sign and copy the candidate

Inspect the inventory against the reviewed inputs and keep a copy of the matching verifier in your trusted directory. Only the maintainer approves and signs an inventory. Use a temporary RSA test key outside the staging directory for a rehearsal. Keep the private signing key on the signing host and outside the recovery media.

Set `private_key` to the maintainer-controlled test key path on the signing host.

```sh
openssl dgst -sha256 -sign "$private_key" -out "$candidate/inventory.sig" "$candidate/inventory.json"
```

A nonzero exit means signing failed. Transfer the signed candidate to independent local storage. Verify the copy using the next procedure. Retain promoted release media and all dependencies for rollback. Production signing, off-site certification, and publishing require separate maintainer approval.

## Verify and unpack with networking disabled

On a trusted recovery host, set `trusted_restore` and `public_key` to the independently retained verifier script and public key. Set `media` to the copied recovery directory and `restored` to a new output path on a trusted local filesystem. Use the independently retained bootstrap instructions before reading anything from the media.

```sh
python3 -I "$trusted_restore" verify --media "$media" --public-key "$public_key"
python3 -I "$trusted_restore" unpack --media "$media" --public-key "$public_key" --output "$restored"
```

Each command must exit zero and report the number of verified or restored files. Stop on a nonzero exit. The verifier checks the detached signature against the supplied key before parsing the inventory. It checks the archived verifier against the trusted copy, the guide, and the length and SHA-256 of every referenced object. Unpack repeats these checks while staging the restored files privately, then renames the complete directory into place.

The operations require no GitHub credentials, registry access, or signing key. They restore regular files as data. Load or unpack the retained environment image and run the component recipes only after successful verification. Those build and integration checks qualify a component and target separately. A successful local trial of this recovery format establishes media integrity and restore behavior.
