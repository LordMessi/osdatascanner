# `adminapp/fixtures/`

The files in this folder define objects that can be loaded into the
OSdatascanner administration system's database using the `loaddata`
management command.

| Fixture | Test? | Prod? | Contents |
| ------- | ----- | ----- | -------- |
| `rules-sbsys` | ✅ | ✅ | | Our collection of SBSYS rules we update and maintain |
| `org-sbsys` | ✅ | ❎ | A test organisation for SBSYS rules |

Since the built-in scanning packs (`adminapp/builtin_scan_packs/`), the CPR rule and the SBSYS
rules come in the "Denmark" and "SBSYS" packs, which `migrate` installs. The two rule fixtures
are kept so older setups and tests can still load them; at the next `migrate` the packs take
the loaded rules over (same primary keys). Change the rules in the packs, not here.

## Reserved primary keys

The following ranges of primary keys are set aside for use by particular files
in this folder:

* `os2datascanner.Rule`, primary keys 9990100 to 9990299 inclusive

  Reserved for `rules-sbsys.json`.
* `os2datascanner.Rule`, primary key 8880100

  Reserved for `rules-cpr-da.json`
