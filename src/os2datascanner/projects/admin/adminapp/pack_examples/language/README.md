# Example language pack (source)

This folder is the *source* of a language pack for Icelandic (`is`) with a few texts. It
can't be imported as it is: a pack must be built and signed first, on a machine that holds
the signing key.

1. Add gettext catalogues as `<catalogue>/<domain>.po`: the catalogue is `admin`, `report`,
   `core`, `grants` or `shared`, and the domain is `django` or `djangojs`. Start from the
   English texts in OSdatascanner's `locale` folders. Texts you don't translate are shown in
   English.
2. Make a signing key once, and give its public key to the installation as
   `LANGUAGE_PACK_PUBLIC_KEYS`:

       django-admin language_pack keygen --private-key signing.pem

3. Build and sign the pack:

       django-admin language_pack build . --language is --name Íslenska --version 1.0 \
           --private-key signing.pem --output is-1.0.zip

4. On the Packages page, choose "import a pack", test the file, and import it.

The file format is described on the Packages page under "How pack files work", and in
`docs/pack-files.md`.
