# Example scanning pack (source)

This folder is the *source* of a scanning pack with one rule. It can't be imported as it is:
a pack must be built and signed first, on a machine that holds the signing key.

1. Change `pack.json` (`id`, `name`, `version`) and the files in `rules/`. Each rule file is
   called `rules/<id>.json` after the rule's `id`.
2. Make a signing key once, and give its public key to the installation as
   `SCAN_PACK_PUBLIC_KEYS`:

       django-admin language_pack keygen --private-key signing.pem

3. Build and sign the pack:

       django-admin scan_pack build . --private-key signing.pem --output example.zip

4. On the Packages page, choose "import a pack", test the file, and import it.

The file format is described on the Packages page under "How pack files work", and in
`docs/pack-files.md`.
